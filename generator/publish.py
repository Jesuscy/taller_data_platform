"""
Cada sistema origen publica SU vista del mundo verdadero.

Para cada tabla del catálogo hay un renderer que:
  1. traduce los ids internos (cliente_id, vehiculo_id...) a los ids de negocio
     de ese sistema (crm_id, app_client_id, NIF, matrícula, VIN...),
  2. aplica el estilo de suciedad del sistema (formatos de fecha, decimales,
     tildes, mayúsculas, matrículas mal tecleadas...),
  3. y provoca, con probabilidad configurable, los casos de calidad que el
     pipeline debe detectar (anotándolos en ground truth).

El mundo nunca se modifica aquí, salvo para retener filas que llegan tarde
o que no se entregan por una caída del origen.
"""
from __future__ import annotations

import random
from datetime import datetime, timedelta

from . import reference as R
from .catalog import ENTITIES
from .world import World, iso, strip_accents

FUEL_EN = {"gasolina": "petrol", "diesel": "diesel", "hibrido": "hybrid", "electrico": "electric", "glp": "lpg"}
FUEL_CRM = {"gasolina": "G", "diesel": "D", "hibrido": "H", "electrico": "E", "glp": "L"}


# ------------------------------------------------------------- formatos --
def dmy(d) -> str | None:
    if d is None:
        return None
    if isinstance(d, datetime):
        return d.strftime("%d/%m/%Y %H:%M:%S")
    return d.strftime("%d/%m/%Y")


def hhmm(ts) -> str:
    return ts.strftime("%H:%M")


def eur(x: float, rng, p_symbol=0.0) -> str:
    s = f"{x:.2f}".replace(".", ",")
    return s + " €" if rng.random() < p_symbol else s


def dirty_matricula(m: str, rng) -> str:
    if "-" in m and not m[0].isdigit():
        return m if rng.random() < 0.7 else m.replace("-", "")  # formato provincial antiguo
    num, let = m[:4], m[4:]
    return rng.choices([f"{num}{let}", f"{num}-{let}", f"{num} {let}", f"{num}{let}".lower(), f"{num} {let.lower()}"],
                       [55, 20, 15, 5, 5])[0]


def crm_name(name: str, rng) -> str:
    n = name.lower()
    if rng.random() < 0.5:
        n = "  " + n + " "
    if rng.random() < 0.3:
        n = n.replace(" ", "  ", 1)
    return n


def crm_email(email: str, rng) -> str:
    local, dom = email.split("@")
    local = local[:1].upper() + local[1:]
    if rng.random() < 0.6:
        local += "+taller"
    return f"{local}@{dom[:1].upper() + dom[1:]}"


def phone_local(e164: str) -> str:
    n = e164.replace("+34", "")
    return f"{n[0:3]} {n[3:6]} {n[6:9]}"


def bad_nif(nif: str, rng) -> str:
    if nif[0].isdigit():
        return nif[:-1] if rng.random() < 0.5 else nif[:-1] + rng.choice([c for c in R.NIF_LETTERS if c != nif[-1]])
    return nif.lower()


# ============================================================== publisher ==
class Publisher:
    def __init__(self, world: World, cfg, batch_dt: datetime):
        self.w = world
        self.cfg = cfg
        self.batch_dt = batch_dt
        self.rng = random.Random(world.seed * 31 + world.cycle)
        self.gt = world.gt

    def note(self, **kw):
        self.gt.append(kw)

    # ------------------------------------------------------------------
    def publish(self) -> dict:
        """Devuelve {tabla: [filas sucias]} para las tablas cuyo sistema entrega este ciclo."""
        w = self.w
        result = {}
        outages = set(self.cfg.outages_this_cycle)
        for sys in sorted(outages):
            self.note(type="source_outage", system=sys,
                      expect=f"todas las entidades de {sys} fallan en bronze este ciclo; watermark/cursor NO avanza; "
                             f"lo pendiente llega en el ciclo siguiente")
        for table, system, *_ in ENTITIES:
            if system in outages:
                w.carry[table].extend(w.out.get(table, []))
                w.carry_changed[table] |= w.changed.get(table, set())
                continue
            rows = getattr(self, f"r_{table}")()
            result[table] = rows
        return result

    # ================================================================ REF ==
    def r_taller(self):
        return [dict(taller_id=t["taller_id"], nombre=t["nombre"], ciudad=t["ciudad"], cp=t["cp"], latitud=t["lat"],
                     longitud=t["lon"], tarifa_hora=t["tarifa_hora"], fecha_apertura=t["fecha_apertura"],
                     activo=int(t["activo"])) for t in self.w.talleres.values()]

    def r_modelo_vehiculo(self):
        return [dict(modelo_id=m["modelo_id"], marca=m["marca"], modelo=m["modelo"], combustible=m["combustible"],
                     segmento=m["segmento"], anio_desde=m["anio_desde"]) for m in self.w.modelos.values()]

    def r_catalogo_operacion(self):
        return [dict(operacion_id=o["operacion_id"], descripcion=o["descripcion"], familia=o["familia"],
                     tipo=o["tipo"], horas_baremo=o["horas_baremo"], intervalo_km=o["intervalo_km"] or "",
                     intervalo_meses=o["intervalo_meses"] or "",
                     piezas="|".join(f"{c}:{q}" for c, q in o["piezas"]),
                     combustibles="|".join(o["combustibles"])) for o in self.w.operaciones.values()]

    def r_codigo_dtc(self):
        return [dict(dtc=x["dtc"], descripcion=x["descripcion"], severidad=x["severidad"],
                     operacion_sugerida=x["operacion_id"], combustibles="|".join(x["combustibles"]))
                for x in self.w.dtcs.values()]

    # ================================================================ CRM ==
    def r_cliente_crm(self):
        w, rng = self.w, self.rng
        rows = []
        for cid in sorted(w.changed.get("cliente_crm", ())):
            c = w.clientes[cid]
            birth = c.get("_crm_birth_override") or c["birth_date"]
            tel = c["telefono"]
            rows.append(dict(
                crm_id=c["crm_id"], nombre=crm_name(c["nombre"], rng), fec_nac=dmy(birth) if birth else "",
                email=crm_email(c["email"], rng), estado={"active": "A", "suspended": "S", "churned": "B"}[c["status"]],
                taller=c["taller_id"], updated_at=iso(c["_upd"]["crm"]),
                nif=c["nif"] if c["crm_tiene_nif"] else "", tipo_cliente="E" if c["tipo"] == "empresa" else "P",
                telefono=rng.choice([tel.replace("+34", ""), phone_local(tel), "+34 " + tel[3:]]),
                direccion=c["direccion"].upper(), cp=c["cp"],
                deleted_at=iso(c.get("deleted_at")) if c["deleted"] else ""))
        return rows

    def r_vehiculo_crm(self):
        w, rng = self.w, self.rng
        rows = []
        for vid in sorted(w.changed.get("vehiculo_crm", ())):
            v = w.vehiculos[vid]
            m = w.modelos[v["modelo_id"]]
            if "crm_vin" not in v:
                v["crm_vin"] = v["vin"]
                if rng.random() < 0.02:
                    i = rng.randint(3, 16)
                    v["crm_vin"] = v["vin"][:i] + rng.choice([x for x in R.VIN_CHARS if x != v["vin"][i]]) + v["vin"][i + 1:]
                    self.note(type="vin_typo_crm", vehiculo_id=vid, crm_vehiculo_id=v["crm_vehiculo_id"],
                              expect="matching de vehiculo cae a la regla de matrícula normalizada")
            fmat = v.get("_crm_fmat_override") or v["fecha_matriculacion"]
            rows.append(dict(
                crm_vehiculo_id=v["crm_vehiculo_id"], crm_id=w.clientes[v["titular"]]["crm_id"],
                matricula=dirty_matricula(v["matricula"], rng), bastidor=v["crm_vin"],
                marca_modelo=f"{m['marca']} {m['modelo']}".upper(), combustible=FUEL_CRM[v["combustible"]],
                fecha_matriculacion=dmy(fmat), color=v["color"].upper(), updated_at=iso(v["_upd"]["crm"])))
        return rows

    def r_interaccion_crm(self):
        w = self.w
        rows = []
        for r in w.out.get("interaccion_crm", []):
            c = w.clientes[r["_cliente_id"]]
            v = w.vehiculos.get(r["_vehiculo_id"]) if r["_vehiculo_id"] else None
            rows.append(dict(interaccion_id=r["interaccion_id"], crm_id=c["crm_id"],
                             crm_vehiculo_id=(v or {}).get("crm_vehiculo_id") or "", ts=iso(r["ts"]), tipo=r["tipo"],
                             canal=r["canal"], direccion=r["direccion"], empleado_id=r["empleado_id"],
                             resultado=r["resultado"], ot_id=r["ot_id"] or ""))
        return rows

    # ================================================================ APP ==
    def r_cliente_app(self):
        rows = [dict(app_client_id=r["app_client_id"], full_name=strip_accents(r["nombre"]), email=r["email"].lower(),
                     phone=phone_local(r["telefono"]), status=r["status"], event_type=r["event_type"],
                     event_ts=r["event_ts"].isoformat()) for r in self.w.out.get("cliente_app", [])]
        return rows

    def r_vehiculo_app(self):
        w, rng = self.w, self.rng
        rows = []
        for r in w.out.get("vehiculo_app", []):
            v = w.vehiculos[r["_vehiculo_id"]]
            m = w.modelos[v["modelo_id"]]
            plate = v["matricula"]
            rows.append(dict(app_vehicle_id=r["app_vehicle_id"], app_client_id=r["app_client_id"],
                             plate=rng.choice([plate, plate.lower(), plate[:4] + "-" + plate[4:]]) if plate[0].isdigit() else plate,
                             brand=m["marca"], model=m["modelo"], fuel_type=FUEL_EN[v["combustible"]],
                             year=v["fecha_matriculacion"].year, event_type=r["event_type"],
                             event_ts=r["event_ts"].isoformat()))
        return rows

    def r_cita(self):
        w, rng = self.w, self.rng
        rows = []
        late = []
        for r in w.out.get("cita", []):
            v = w.vehiculos[r["_vehiculo_id"]]
            row = dict(appointment_id=r["cita_id"], event_seq=r["event_seq"], event_type=r["event_type"],
                       event_ts=r["event_ts"].isoformat(), app_client_id=r["app_client_id"], crm_id=r["crm_id"],
                       plate=dirty_matricula(v["matricula"], rng), app_vehicle_id=r["app_vehicle_id"],
                       workshop_code=r["taller_id"], appointment_date=r["fecha_cita"].isoformat(),
                       appointment_time=f"{int(r['hora_cita']):02d}:{int(r['hora_cita'] % 1 * 60):02d}",
                       requested_services=r["operaciones_solicitadas"], channel=r["canal"], status=r["estado"])
            if r["event_type"] == "presentada" and r["event_ts"].date() >= (self.batch_dt - timedelta(days=2)).date() \
                    and rng.random() < self.cfg.p_late_event and not r.get("_was_late"):
                late.append(dict(r, _was_late=True))
                self.note(type="late_arriving_cita", cita_id=r["cita_id"],
                          expect="la OT de esta cita llega antes que el evento 'presentada': la FK a cita se resuelve "
                                 "en el ciclo siguiente (fct con -1 hasta entonces)")
                continue
            rows.append(row)
            if rng.random() < self.cfg.p_duplicate_event:
                rows.append(dict(row))
                self.note(type="duplicate_event", entity="cita", key=[r["cita_id"], r["event_seq"]],
                          expect="dedup por (appointment_id, event_seq)")
        w.carry["cita"].extend(late)
        # Kafka no garantiza orden entre particiones: barajamos un poco
        for i in range(len(rows) - 1):
            if rng.random() < 0.05:
                rows[i], rows[i + 1] = rows[i + 1], rows[i]
        return rows

    def r_valoracion(self):
        w = self.w
        return [dict(review_id=r["valoracion_id"], appointment_id=r["cita_id"], work_order_ref=r["ot_id"],
                     app_client_id=w.clientes[r["_cliente_id"]]["app_client_id"], rating=r["puntuacion"],
                     comment=r["comentario"], created_at=r["ts"].isoformat()) for r in w.out.get("valoracion", [])]

    # ================================================================ DMS ==
    def r_orden_trabajo(self):
        w, rng = self.w, self.rng
        rows = []
        for ot_id in sorted(w.changed.get("orden_trabajo", ())):
            ot = w.ots[ot_id]
            v = w.vehiculos[ot["vehiculo_id"]]
            km = ot["km_entrada"]
            if "_km_pub" not in ot:
                ot["_km_pub"] = km
                if rng.random() < self.cfg.p_km_typo:
                    ot["_km_pub"] = int(str(km)[:-1] or "0")  # se comen un dígito al teclear
                    self.note(type="km_entrada_regresion", ot_id=ot_id, km_real=km, km_publicado=ot["_km_pub"],
                              expect="regla de km no decreciente por vehículo -> quarantine.qua_orden_trabajo")
            rows.append(dict(
                ot_id=ot_id, taller=ot["taller_id"], cita_id=ot["cita_id"] or "",
                crm_id=w.clientes[ot["cliente_id"]]["crm_id"], matricula=dirty_matricula(v["matricula"], rng),
                bastidor=v["vin"] if rng.random() < 0.7 else "", km_entrada=ot["_km_pub"],
                fecha_apertura=iso(ot["fecha_apertura"]), asesor_id=ot["asesor_id"], estado=ot["estado"],
                tipo_ot=ot["tipo"], ot_garantia_ref=ot.get("garantia_de") or "",
                fecha_cierre=iso(ot["fecha_cierre"]) or "", fecha_entrega=iso(ot["fecha_entrega"]) or "",
                fecha_modificacion=iso(ot["_upd"])))
        return rows

    def r_orden_trabajo_linea(self):
        return [dict(ot_id=l["ot_id"], linea=l["linea"], tipo=l["tipo_linea"], cod_operacion=l["operacion_id"],
                     sku=l["sku"] or "", cantidad=l["cantidad"], horas_baremo=l["horas_baremo"] or "",
                     horas_reales=l["horas_reales"] or "", mecanico_id=l["mecanico_id"],
                     fecha_modificacion=iso(l["_ts"])) for l in self.w.out.get("orden_trabajo_linea", [])]

    def r_orden_trabajo_estado(self):
        return [dict(ot_id=r["ot_id"], estado=r["estado"], ts=iso(r["ts"]), empleado_id=r["empleado_id"])
                for r in self.w.out.get("orden_trabajo_estado", [])]

    # ================================================================ ERP ==
    def r_cliente_erp(self):
        w, rng = self.w, self.rng
        rows = []
        for cid in sorted(w.changed.get("cliente_erp", ())):
            c = w.clientes[cid]
            nif = c["nif"]
            if rng.random() < self.cfg.p_bad_nif:
                nif = bad_nif(nif, rng)
                self.note(type="nif_invalido", cliente_id=cid, nif_publicado=nif, nif_real=c["nif"],
                          expect="regex/dígito de control de NIF falla -> quarantine.qua_cliente (origen erp)")
            rows.append(dict(nif=nif, razon_social=strip_accents(c["nombre"]).upper(), email=c["email"],
                             telefono=c["telefono"], direccion=c["direccion"], cp=c["cp"],
                             fecha_modificacion=dmy(c["_upd"]["erp"])))
        return rows

    def r_proveedor_erp(self):
        w = self.w
        rows = []
        for pid in sorted(w.changed.get("proveedor", ())):
            p = w.proveedores[pid]
            rows.append(dict(cif=p["cif"], razon_social=strip_accents(p["razon_social"]).upper().replace("S.L.", "SL"),
                             forma_pago="transferencia 30 dias", fecha_modificacion=dmy(p["_upd"])))
        return rows

    def r_factura(self):
        w, rng = self.w, self.rng
        rows = []
        for f in w.out.get("factura", []):
            total = f["total"]
            if rng.random() < self.cfg.p_total_mismatch:
                total = round(total + rng.choice([-1, 1]) * rng.uniform(0.5, 25), 2)
                self.note(type="factura_total_incoherente", factura_id=f["factura_id"], total_real=f["total"],
                          total_publicado=total, expect="regla total = base + iva -> quarantine.qua_factura")
            rows.append(dict(num_factura=f["factura_id"], ot_ref=f["ot_id"], nif_cliente=w.clientes[f["_cliente_id"]]["nif"],
                             cod_taller=f["taller_id"], fecha=dmy(f["fecha_factura"]),
                             base_imponible=eur(f["base_imponible"], rng), iva=eur(f["iva"], rng),
                             total=eur(total, rng, p_symbol=0.3), pagador=f["pagador"].upper(),
                             aseguradora=f["aseguradora"] or "", estado=f["estado"]))
        # facturas manuales con referencia a una OT que no existe (FK huérfana)
        for _ in range(sum(1 for _ in range(len(rows)) if rng.random() < self.cfg.p_orphan_factura)):
            t = rng.choice(list(w.talleres))
            fid = f"F{self.batch_dt.year}-{t}-M{rng.randint(100, 999)}"
            base = round(rng.uniform(20, 200), 2)
            c = rng.choice([c for c in w.clientes.values() if c["in_erp"]])
            rows.append(dict(num_factura=fid, ot_ref=f"OT-{t}-9{rng.randint(10000, 99999)}", nif_cliente=c["nif"],
                             cod_taller=t, fecha=dmy(self.batch_dt.date() - timedelta(days=1)),
                             base_imponible=eur(base, rng), iva=eur(round(base * 0.21, 2), rng),
                             total=eur(round(base * 1.21, 2), rng), pagador="CLIENTE", aseguradora="", estado="emitida"))
            self.note(type="factura_orphan_fk", factura_id=fid, expect="fk_exists(ot_ref) falla -> quarantine.qua_factura")
        return rows

    def r_factura_linea(self):
        rng = self.rng
        return [dict(num_factura=l["factura_id"], linea=l["linea"], tipo=l["tipo_linea"],
                     cod_operacion=l["operacion_id"] or "", sku=l["sku"] or "", descripcion=l["descripcion"],
                     cantidad=eur(l["cantidad"], rng), precio_unitario=eur(l["precio_unitario"], rng),
                     descuento_pct=eur(l["descuento_pct"], rng), base_imponible=eur(l["base_imponible"], rng))
                for l in self.w.out.get("factura_linea", [])]

    def r_cobro(self):
        rng = self.rng
        return [dict(id_cobro=r["cobro_id"], num_factura=r["factura_id"], fecha=dmy(r["fecha_cobro"]),
                     importe=eur(r["importe"], rng, 0.2), metodo=r["metodo"].upper())
                for r in self.w.out.get("cobro", [])]

    def r_factura_proveedor(self):
        w, rng = self.w, self.rng
        return [dict(id_factura_prov=r["factura_prov_id"], numero_proveedor=r["numero_proveedor"],
                     cif_proveedor=w.proveedores[r["proveedor_id"]]["cif"], pedido_ref=r["pedido_id"],
                     cod_taller=r["taller_id"], fecha=dmy(r["fecha"]), base_imponible=eur(r["base_imponible"], rng),
                     iva=eur(r["iva"], rng), total=eur(r["total"], rng)) for r in w.out.get("factura_proveedor", [])]

    # ================================================================ INV ==
    def _blank(self, x):
        return "" if x is None and self.rng.random() < 0.5 else x

    def r_pieza(self):
        w = self.w
        drift = w.cycle >= w.schema_drift_from_cycle
        rows = []
        for sku in sorted(w.changed.get("pieza", ())):
            p = w.piezas[sku]
            row = dict(sku=sku, description=p["descripcion"], category=p["categoria"], brand=p["marca"],
                       manufacturer_ref=p["referencia_fabricante"], cost_price=p["precio_coste"], retail_price=p["pvp"],
                       default_supplier_id=p["proveedor_id"], min_stock=p["stock_min"], max_stock=p["stock_max"],
                       active=p["activo"], updated_at=iso(p["_upd"]))
            if drift:
                row["eco_label"] = self._blank(p["eco_label"])
            rows.append(row)
        return rows

    def r_proveedor_inv(self):
        w, rng = self.w, self.rng
        return [dict(supplier_id=p["proveedor_id"], name=p["razon_social"],
                     tax_id=("ES" + p["cif"]) if rng.random() < 0.5 else p["cif"], lead_time_days=p["plazo_dias"],
                     categories=p["categorias"], active=p["activo"], updated_at=iso(p["_upd"]))
                for pid, p in sorted(w.proveedores.items()) if pid in w.changed.get("proveedor", ())]

    def r_pedido_compra(self):
        w = self.w
        return [dict(order_id=p["pedido_id"], supplier_id=p["proveedor_id"], workshop_id=p["taller_id"],
                     ordered_at=iso(p["fecha_pedido"]), expected_date=p["fecha_prevista"].isoformat(),
                     received_at=self._blank(iso(p.get("fecha_recepcion"))), urgent=p["urgente"],
                     work_order_ref=self._blank(p["ot_id"]), status=p["estado"], updated_at=iso(p["_upd"]))
                for pid, p in sorted(w.pedidos.items()) if pid in w.changed.get("pedido_compra", ())]

    def r_pedido_compra_linea(self):
        w = self.w
        return [dict(order_id=l["pedido_id"], line=l["linea"], sku=l["sku"], qty=l["cantidad"],
                     unit_cost=l["precio_coste"], created_at=iso(w.pedidos[l["pedido_id"]]["fecha_pedido"]))
                for l in w.out.get("pedido_compra_linea", [])]

    def r_movimiento_stock(self):
        return [dict(movement_id=m["mov_id"], sku=m["sku"], workshop_id=m["taller_id"], qty=m["cantidad"],
                     movement_type=m["tipo"], ts=iso(m["ts"]), work_order_ref=self._blank(m["ot_id"]),
                     work_order_line=self._blank(m["ot_linea"]), order_ref=self._blank(m["pedido_id"]),
                     resulting_stock=m["stock_resultante"]) for m in self.w.out.get("movimiento_stock", [])]

    # ================================================================= HR ==
    def r_empleado(self):
        rng = self.rng
        return [dict(empleado_id=e["empleado_id"], dni=e["dni"], nombre=e["nombre"], apellidos=e["apellidos"],
                     puesto=e["rol"].upper(), centro=e["taller_id"], categoria=e["categoria"],
                     fecha_alta=dmy(e["fecha_alta"]), fecha_baja=dmy(e["fecha_baja"]) or "",
                     coste_hora=eur(e["coste_hora"], rng), trabaja_sabados="S" if e["sabado"] else "N")
                for e in self.w.empleados.values()]

    def r_fichaje(self):
        rng = self.rng
        rows = []
        for f in self.w.out.get("fichaje", []):
            salida = hhmm(f["hora_salida"])
            if rng.random() < self.cfg.p_fichaje_sin_salida:
                salida = ""
                self.note(type="fichaje_sin_salida", empleado_id=f["empleado_id"], fecha=iso(f["fecha"]),
                          expect="not_null(hora_salida) -> quarantine.qua_fichaje")
            rows.append(dict(empleado_id=f["empleado_id"], centro=f["taller_id"], fecha=dmy(f["fecha"]),
                             hora_entrada=hhmm(f["hora_entrada"]), hora_salida=salida))
        return rows

    def r_ausencia(self):
        return [dict(id_ausencia=a["ausencia_id"], empleado_id=a["empleado_id"], tipo=a["tipo"].upper(),
                     fecha_inicio=dmy(a["fecha_inicio"]), fecha_fin=dmy(a["fecha_fin"]),
                     fecha_registro=dmy(a["registrada"])) for a in self.w.out.get("ausencia", [])]

    # ================================================================ TEL ==
    def r_dispositivo(self):
        w = self.w
        return [dict(device_id=r["_device_id"], vin=w.dispositivos[r["_device_id"]]["vin"],
                     model=w.dispositivos[r["_device_id"]]["modelo_dispositivo"],
                     firmware=w.dispositivos[r["_device_id"]]["firmware"], event_type=r["event_type"],
                     event_ts=r["event_ts"].isoformat()) for r in w.out.get("dispositivo", [])]

    def r_lectura_telemetria(self):
        rng, cfg = self.rng, self.cfg
        rows = []
        for r in self.w.out.get("lectura_telemetria", []):
            row = dict(device_id=r["device_id"], vin=r["vin"], ts=r["ts"].isoformat(timespec="seconds"),
                       odometer_km=r["odometro_km"], speed_kmh=r["velocidad_kmh"], rpm=r["rpm"],
                       coolant_temp_c=r["temp_refrigerante_c"], battery_v=r["tension_bateria_v"],
                       energy_level_pct=r["nivel_energia_pct"], lat=r["lat"], lon=r["lon"], dtc_active=r["dtc_activos"])
            x = rng.random()
            if x < cfg.p_sensor_zero:
                row.update(odometer_km=0, battery_v=0)
                self.note(type="telemetria_sensor_cero", device_id=r["device_id"], ts=row["ts"],
                          expect="range(odometer_km>0) -> quarantine.qua_lectura_telemetria")
            elif x < cfg.p_sensor_zero * 2:
                row["ts"] = (r["ts"] + timedelta(days=365)).isoformat(timespec="seconds")
                self.note(type="telemetria_ts_futuro", device_id=r["device_id"],
                          expect="freshness/range(ts <= batch) -> cuarentena")
            rows.append(row)
            if rng.random() < cfg.p_duplicate_event / 2:
                rows.append(dict(row))
        rng.shuffle(rows) if rng.random() < 0.3 else None
        return rows

    def r_alerta_dtc(self):
        return [dict(alert_id=a["alerta_id"], device_id=a["device_id"], dtc=a["dtc"], severity=a["severidad"],
                     ts=a["ts"].isoformat(timespec="seconds"), odometer_km=a["odometro_km"])
                for a in self.w.out.get("alerta_dtc", [])]
