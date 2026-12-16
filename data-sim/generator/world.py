"""
El "mundo verdadero" de la red de talleres y su simulación día a día.

Aquí no hay suciedad: el mundo guarda los valores correctos y garantiza la
integridad relacional (un mecánico solo trabaja en su taller y el día que ha
fichado, una pieza consumida sale del stock de ese taller, una factura suma
sus líneas, etc.). Cada sistema origen publica después SU vista de este mundo
(ver publish.py), con sus propios ids, formatos y errores.

Durante un ciclo el mundo escribe:
  - self.out[tabla]      -> filas "limpias" de tablas de hechos/eventos
  - self.changed[tabla]  -> ids de maestros que han cambiado (se publican como
                            fila completa al final del ciclo)
  - self.gt              -> ground truth: qué caso de prueba se ha provocado
"""
from __future__ import annotations

import math
import random
import unicodedata
import uuid
from collections import defaultdict
from datetime import date, datetime, timedelta

from faker import Faker

from . import reference as R

IVA = 0.21
HORA_APERTURA, HORA_CIERRE = 8.0, 19.0


def strip_accents(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))


def at(d: date, hour: float) -> datetime:
    h = max(0.0, min(23.99, hour))
    return datetime(d.year, d.month, d.day) + timedelta(seconds=int(h * 3600))


def iso(x) -> str | None:
    if x is None:
        return None
    if isinstance(x, datetime):
        return x.isoformat(sep=" ", timespec="seconds")
    return x.isoformat()


def is_workday(d: date) -> bool:
    return d.weekday() < 6  # lunes a sábado


def next_workday(d: date) -> date:
    d = d + timedelta(days=1)
    while not is_workday(d):
        d += timedelta(days=1)
    return d


class World:
    # ------------------------------------------------------------------ init --
    def __init__(self, seed: int, start: date, scale: float = 1.0, n_talleres: int = 3):
        self.seed = seed
        self.cycle = 0
        self.scale = scale
        self.start = start
        self.seq = defaultdict(int)
        self.rng = random.Random(seed)
        self.fake = Faker("es_ES")
        self.fake.seed_instance(seed)

        self.talleres: dict = {}
        self.modelos: dict = {}
        self.operaciones: dict = {}
        self.dtcs: dict = {}
        self.proveedores: dict = {}
        self.piezas: dict = {}
        self.piezas_por_cat: dict = defaultdict(list)
        self.empleados: dict = {}
        self.clientes: dict = {}
        self.vehiculos: dict = {}
        self.dispositivos: dict = {}
        self.citas: dict = {}
        self.ots: dict = {}
        self.open_ots: set = set()
        self.pedidos: dict = {}
        self.open_pedidos: set = set()
        self.facturas: dict = {}
        self.matriculas: set = set()
        self.agenda = defaultdict(float)          # (taller, fecha) -> horas reservadas
        self.schedule = defaultdict(list)          # fecha -> [(tipo, payload)]
        self.ausencias = defaultdict(list)         # empleado_id -> [(desde, hasta)]
        self.present = {}                          # (taller, fecha) -> [empleado_id] que han fichado
        self.mech_load = defaultdict(float)        # (empleado, fecha) -> horas asignadas
        self.carry = defaultdict(list)             # tabla -> filas retenidas para el ciclo siguiente
        self.carry_changed = defaultdict(set)
        self.schema_drift_from_cycle = 4
        self._reset_cycle_buffers()

        self._init_reference(n_talleres)
        self._init_plantilla()
        self._init_clientes()

    def _reset_cycle_buffers(self):
        self.out = defaultdict(list)
        self.changed = defaultdict(set)
        self.gt = []

    def next_id(self, key: str) -> int:
        self.seq[key] += 1
        return self.seq[key]

    def uuid(self) -> str:
        return str(uuid.UUID(int=self.rng.getrandbits(128), version=4))

    # ---------------------------------------------------------- reference --
    def _init_reference(self, n_talleres):
        d0 = self.start - timedelta(days=1)
        for t in R.TALLERES[:n_talleres]:
            tid, nombre, ciudad, cp, lat, lon, tarifa, apertura = t
            self.talleres[tid] = dict(taller_id=tid, nombre=nombre, ciudad=ciudad, cp=cp, lat=lat, lon=lon,
                                      tarifa_hora=tarifa, fecha_apertura=apertura, activo=True)
            self.changed["taller"].add(tid)
        n = 0
        for marca, modelo, combs, seg, desde, wmi in R.MODELOS_BASE:
            for comb in combs:
                n += 1
                mid = f"MOD-{n:04d}"
                self.modelos[mid] = dict(modelo_id=mid, marca=marca, modelo=modelo, combustible=comb,
                                         segmento=seg, anio_desde=desde, wmi=wmi)
        for op in R.OPERACIONES:
            oid, desc, fam, horas, ikm, imes, piezas, combs, tipo = op
            self.operaciones[oid] = dict(operacion_id=oid, descripcion=desc, familia=fam, horas_baremo=horas,
                                         intervalo_km=ikm, intervalo_meses=imes, piezas=piezas,
                                         combustibles=combs, tipo=tipo)
        for code, desc, sev, op, combs in R.CODIGOS_DTC:
            self.dtcs[code] = dict(dtc=code, descripcion=desc, severidad=sev, operacion_id=op, combustibles=combs)
        for pid, razon, cif, plazo, cats in R.PROVEEDORES:
            self.proveedores[pid] = dict(proveedor_id=pid, razon_social=razon, cif=cif, plazo_dias=plazo,
                                         categorias=cats, activo=True, _upd=at(d0, 7))
            self.changed["proveedor"].add(pid)
        # Proveedor habitual por categoría: el primero que la sirve (los demás son alternativos)
        habitual = {}
        for pid, _, _, _, cats in R.PROVEEDORES:
            for c in cats:
                habitual.setdefault(c, pid)
        rng = self.rng
        for cat, ((lo, hi), margen, marcas, smin, smax) in R.CATEGORIAS_PIEZA.items():
            for marca in marcas:
                for _ in range(rng.randint(2, 4)):
                    sku = f"REC-{self.next_id('sku'):06d}"
                    coste = round(rng.uniform(lo, hi), 2)
                    ref = f"{marca[:3].upper()}-{rng.randint(10000, 99999)}"
                    self.piezas[sku] = dict(
                        sku=sku, descripcion=f"{cat.replace('_', ' ').capitalize()} {marca} {ref}",
                        categoria=cat, marca=marca, referencia_fabricante=ref,
                        precio_coste=coste, pvp=round(coste * margen, 2), proveedor_id=habitual[cat],
                        stock={}, pendiente={}, stock_min=0, stock_max=0, activo=True, _upd=at(d0, 7),
                        eco_label=rng.choice(["A", "B", "C", None]),
                    )
                    self.piezas_por_cat[cat].append(sku)
                    self.changed["pieza"].add(sku)
            # el stock por taller se reparte entre las referencias de la categoría
            skus = self.piezas_por_cat[cat]
            for sku in skus:
                p = self.piezas[sku]
                p["stock_min"] = max(0, round(smin * self.scale / len(skus)))
                p["stock_max"] = max(1, round(smax * self.scale / len(skus)) + 1)
                for tid in self.talleres:
                    p["stock"][tid] = p["stock_max"]
                    p["pendiente"][tid] = 0

    # ---------------------------------------------------------- plantilla --
    def _new_empleado(self, tid: str, rol: str, coste: float, fecha_alta: date) -> dict:
        rng, fake = self.rng, self.fake
        eid = f"E{self.next_id('empleado'):04d}"
        e = dict(empleado_id=eid, dni=self._dni(), nombre=fake.first_name(), apellidos=f"{fake.last_name()} {fake.last_name()}",
                 rol=rol, taller_id=tid, fecha_alta=fecha_alta, fecha_baja=None,
                 coste_hora=round(coste * rng.uniform(0.9, 1.25), 2),
                 categoria={"mecanico": rng.choice(["oficial_1", "oficial_2", "oficial_3"])}.get(rol, "tecnico"),
                 eficiencia=min(1.35, max(0.75, rng.gauss(1.0, 0.12))) if rol == "mecanico" else 1.0,
                 sabado=rng.random() < 0.5, _upd=at(fecha_alta, 9))
        self.empleados[eid] = e
        self.changed["empleado"].add(eid)
        return e

    def _init_plantilla(self):
        for tid, t in self.talleres.items():
            apertura = date.fromisoformat(t["fecha_apertura"])
            for rol, n, coste in R.ROLES_PLANTILLA:
                k = max(1, round(n * self.scale)) if rol in ("mecanico", "asesor") else n
                for _ in range(k):
                    alta = apertura + timedelta(days=self.rng.randint(0, max(1, (self.start - apertura).days - 30)))
                    e = self._new_empleado(tid, rol, coste, alta)
                # al menos un mecánico y un asesor trabajan los sábados
            for rol in ("mecanico", "asesor"):
                staff = [e for e in self.empleados.values() if e["taller_id"] == tid and e["rol"] == rol]
                staff[0]["sabado"] = True

    # ------------------------------------------------------------ clientes --
    def _dni(self) -> str:
        n = self.rng.randint(10_000_000, 79_999_999)
        return f"{n:08d}{R.NIF_LETTERS[n % 23]}"

    def _cif(self) -> str:
        return f"B{self.rng.randint(10_000_000, 99_999_999)}"

    def _email(self, nombre: str, empresa: bool) -> str:
        rng = self.rng
        base = strip_accents(nombre.lower()).replace(",", "").replace(".", "")
        parts = [p for p in base.split() if p not in ("s", "l", "sl", "sa", "y")]
        if empresa:
            dom = "".join(parts[:2])[:18] + rng.choice([".es", ".com"])
            return f"{rng.choice(['info', 'administracion', 'flota', 'contacto'])}@{dom}"
        local = rng.choice([
            f"{parts[0]}.{parts[-1]}", f"{parts[0][0]}{parts[-1]}", f"{parts[0]}{parts[-1]}{rng.randint(1, 99)}",
            f"{parts[0]}_{parts[1] if len(parts) > 1 else parts[0]}",
        ])
        return f"{local}@{rng.choice(['gmail.com', 'hotmail.com', 'yahoo.es', 'outlook.es', 'telefonica.net'])}"

    def new_cliente(self, d: date, *, in_crm: bool, in_app: bool, in_erp: bool = False,
                    empresa: bool | None = None, taller_id: str | None = None, with_vehicles: bool = True) -> dict:
        rng, fake = self.rng, self.fake
        if empresa is None:
            empresa = rng.random() < 0.06
        cid = f"CL{self.next_id('cliente'):06d}"
        if empresa:
            nombre = fake.company()
            nif = self._cif()
            birth = None
        else:
            nombre = f"{fake.first_name()} {fake.last_name()} {fake.last_name()}" if rng.random() < 0.7 \
                else f"{fake.first_name()} {fake.last_name()}"
            nif = self._dni()
            birth = fake.date_of_birth(minimum_age=18, maximum_age=82)
        c = dict(
            cliente_id=cid, tipo="empresa" if empresa else "particular", nombre=nombre, nif=nif, birth_date=birth,
            email=self._email(nombre, empresa), telefono="+34" + rng.choice("67") + f"{rng.randint(0, 99_999_999):08d}",
            direccion=fake.street_address(), cp=fake.postcode(), taller_id=taller_id or rng.choice(list(self.talleres)),
            status="active", deleted=False, in_crm=False, in_app=False, in_erp=False,
            crm_id=None, app_client_id=None, crm_tiene_nif=rng.random() < 0.75, created=d,
            # latentes (nunca viajan a los orígenes): explican el comportamiento
            noshow=min(0.6, rng.betavariate(1.2, 18)), sensibilidad_precio=rng.random(),
            satisfaccion=min(1.0, max(0.05, rng.gauss(0.72, 0.15))), diligencia=rng.uniform(0.4, 1.6),
            n_noshow=0, last_visit=None, vehiculos=set(), _upd={},
        )
        self.clientes[cid] = c
        if in_crm:
            self.alta_crm(c, d)
        if in_app:
            self.alta_app(c, d)
        if in_erp:
            self.alta_erp(c, d)
        if with_vehicles:
            n = rng.choices([1, 2, 3], [60, 30, 10])[0] if not empresa else rng.randint(3, 12)
            for _ in range(n):
                self.new_vehiculo(c, d, nuevo=False)
        return c

    def alta_crm(self, c, d, hour=9.0):
        c["in_crm"] = True
        c["crm_id"] = f"C-CRM-{self.next_id('crm')}"
        self.touch_cliente(c, "crm", at(d, hour))
        for vid in c["vehiculos"]:
            v = self.vehiculos[vid]
            if not v["in_crm"]:
                self.alta_vehiculo_crm(v, d, hour)

    def alta_app(self, c, d, hour=20.0):
        c["in_app"] = True
        c["app_client_id"] = str(4000 + self.next_id("app"))
        self.touch_cliente(c, "app", at(d, hour), event="created")

    def alta_erp(self, c, d, hour=10.0):
        c["in_erp"] = True
        self.touch_cliente(c, "erp", at(d, hour))

    def touch_cliente(self, c, system: str, ts: datetime, event: str = "updated"):
        """Marca que el registro del cliente en `system` ha cambiado en `ts`."""
        if system == "crm" and c["in_crm"]:
            c["_upd"]["crm"] = ts
            self.changed["cliente_crm"].add(c["cliente_id"])
        elif system == "app" and c["in_app"]:
            c["_upd"]["app"] = ts
            self.out["cliente_app"].append(dict(_cliente_id=c["cliente_id"], event_type=event, event_ts=ts,
                                                app_client_id=c["app_client_id"], nombre=c["nombre"],
                                                email=c["email"], telefono=c["telefono"], status=c["status"]))
        elif system == "erp" and c["in_erp"]:
            c["_upd"]["erp"] = ts
            self.changed["cliente_erp"].add(c["cliente_id"])

    # ----------------------------------------------------------- vehículos --
    def _matricula(self, fmat: date) -> str:
        rng = self.rng
        while True:
            if fmat.year < 2000:
                m = f"{rng.choice(['M', 'M', 'M', 'TO', 'GU', 'B', 'V'])}-{rng.randint(1000, 9999)}-" \
                    f"{''.join(rng.choice('ABCDEFGHJKLMNPRSTUVWXYZ') for _ in range(2))}"
            else:
                # serie nacional: avanza unas 20^3 combinaciones en ~26 años
                months = (fmat.year - 2000) * 12 + fmat.month
                idx = min(7999, int(months * 25.5) + rng.randint(0, 20))
                L = R.MATRICULA_LETTERS
                letters = L[idx // 400 % 20] + L[idx // 20 % 20] + L[idx % 20]
                m = f"{rng.randint(0, 9999):04d}{letters}"
            if m not in self.matriculas:
                self.matriculas.add(m)
                return m

    def _vin(self, wmi: str, anio: int) -> str:
        rng = self.rng
        year_code = "ABCDEFGHJKLMNPRSTVWXY123456789"[(anio - 2010) % 30]
        return wmi + "".join(rng.choice(R.VIN_CHARS) for _ in range(6)) + year_code + \
            rng.choice(R.VIN_CHARS) + "".join(rng.choice("0123456789") for _ in range(6))

    def new_vehiculo(self, c: dict, d: date, nuevo: bool) -> dict:
        rng = self.rng
        modelo = self.modelos[rng.choice(list(self.modelos))]
        if nuevo:
            fmat = d - timedelta(days=rng.randint(0, 20))
        else:
            y = rng.randint(max(modelo["anio_desde"], 1998), d.year)
            fmat = date(y, rng.randint(1, 12), rng.randint(1, 28))
            if fmat > d:
                fmat = d - timedelta(days=rng.randint(30, 300))
        age_y = max(0.05, (d - fmat).days / 365.25)
        base = {"furgoneta": 26000, "D": 17000}.get(modelo["segmento"], 12500)
        if modelo["combustible"] == "electrico":
            base *= 0.85
        km_year = base * math.exp(rng.gauss(0, 0.35))
        vid = f"VH{self.next_id('vehiculo'):06d}"
        v = dict(vehiculo_id=vid, vin=self._vin(modelo["wmi"], fmat.year), matricula=self._matricula(fmat),
                 modelo_id=modelo["modelo_id"], combustible=modelo["combustible"], fecha_matriculacion=fmat,
                 color=rng.choice(["blanco", "gris", "negro", "rojo", "azul", "plata"]),
                 titular=c["cliente_id"], km=km_year * age_y * rng.uniform(0.85, 1.1), km_dia=km_year / 365.0,
                 in_crm=False, in_app=False, crm_vehiculo_id=None, app_vehicle_id=None, device_id=None,
                 last_ops={}, next_due=None, issue=None, busy=None, reminded=False, vin_typo=None, _upd={})
        v["aplicables"] = [o for o, op in self.operaciones.items()
                           if v["combustible"] in op["combustibles"] and (op["intervalo_km"] or op["intervalo_meses"])]
        # histórico de mantenimiento: cada operación periódica se hizo "hace un rato" -> vencimientos escalonados
        for oid in v["aplicables"]:
            op = self.operaciones[oid]
            frac = rng.random()
            months = op["intervalo_meses"] or (op["intervalo_km"] / max(1.0, v["km_dia"] * 30.4))
            back_days = int(frac * months * 30.4)
            if (d - timedelta(days=back_days)) < fmat:
                last_d, last_km = fmat, 0.0
            else:
                last_d, last_km = d - timedelta(days=back_days), max(0.0, v["km"] - back_days * v["km_dia"])
            v["last_ops"][oid] = (last_d, last_km)
        self._recompute_due(v)
        self.vehiculos[vid] = v
        c["vehiculos"].add(vid)
        if c["in_crm"]:
            self.alta_vehiculo_crm(v, d)
        if c["in_app"] and rng.random() < 0.8:
            self.alta_vehiculo_app(v, d)
        if rng.random() < 0.06 * (1.5 if age_y < 6 else 0.6):
            self.alta_dispositivo(v, d)
        return v

    def alta_vehiculo_crm(self, v, d, hour=9.5):
        v["in_crm"] = True
        v["crm_vehiculo_id"] = f"V-CRM-{self.next_id('crm_veh')}"
        self.touch_vehiculo(v, "crm", at(d, hour))

    def alta_vehiculo_app(self, v, d, hour=20.5):
        v["in_app"] = True
        v["app_vehicle_id"] = str(900000 + self.next_id("app_veh"))
        self.touch_vehiculo(v, "app", at(d, hour), event="created")

    def touch_vehiculo(self, v, system, ts, event="updated"):
        if system == "crm" and v["in_crm"]:
            v["_upd"]["crm"] = ts
            self.changed["vehiculo_crm"].add(v["vehiculo_id"])
        elif system == "app" and v["in_app"]:
            v["_upd"]["app"] = ts
            self.out["vehiculo_app"].append(dict(_vehiculo_id=v["vehiculo_id"], event_type=event, event_ts=ts,
                                                 app_vehicle_id=v["app_vehicle_id"],
                                                 app_client_id=self.clientes[v["titular"]]["app_client_id"]))

    def alta_dispositivo(self, v, d):
        did = f"DEV-{self.rng.getrandbits(40):010x}"
        v["device_id"] = did
        typo = None
        if self.rng.random() < 0.03:  # el dongle se dio de alta con un carácter del VIN mal tecleado
            i = self.rng.randint(3, 16)
            typo = v["vin"][:i] + self.rng.choice([c for c in R.VIN_CHARS if c != v["vin"][i]]) + v["vin"][i + 1:]
            self.gt.append(dict(type="vin_typo_dispositivo", vehiculo_id=v["vehiculo_id"], device_id=did,
                                expect="matching de vehiculo no resuelve por VIN; el dispositivo queda sin FK "
                                       "(-1) hasta corregir, o se resuelve por regla secundaria"))
        self.dispositivos[did] = dict(device_id=did, vin=typo or v["vin"], vehiculo_id=v["vehiculo_id"],
                                      fecha_activacion=d, modelo_dispositivo=self.rng.choice(["OBD-LINK 3", "CarSense X2", "TeleBox Mini"]),
                                      firmware=self.rng.choice(["2.4.1", "2.5.0", "3.0.2"]), activo=True)
        self.out["dispositivo"].append(dict(_device_id=did, event_type="activated", event_ts=at(d, 12)))

    def _recompute_due(self, v):
        best = None
        for oid in v["aplicables"]:
            op = self.operaciones[oid]
            last_d, last_km = v["last_ops"].get(oid, (v["fecha_matriculacion"], 0.0))
            cands = []
            if op["intervalo_meses"]:
                cands.append(last_d + timedelta(days=int(op["intervalo_meses"] * 30.4)))
            if op["intervalo_km"]:
                km_left = last_km + op["intervalo_km"] - v["km"]
                cands.append(self._today + timedelta(days=int(max(0, km_left) / max(1.0, v["km_dia"]))))
            due = min(cands)
            if best is None or due < best:
                best = due
        v["next_due"] = best

    def _due_ops(self, v, d: date, horizon_days=45) -> list:
        ops = []
        for oid in v["aplicables"]:
            op = self.operaciones[oid]
            last_d, last_km = v["last_ops"].get(oid, (v["fecha_matriculacion"], 0.0))
            due = False
            if op["intervalo_meses"] and (d - last_d).days >= op["intervalo_meses"] * 30.4 - horizon_days:
                due = True
            if op["intervalo_km"] and v["km"] + v["km_dia"] * horizon_days >= last_km + op["intervalo_km"]:
                due = True
            if due:
                ops.append(oid)
        return ops

    # ----------------------------------------------------- inicialización --
    _today: date = None

    def _init_clientes(self):
        d0 = self.start - timedelta(days=8)
        self._today = d0
        n = int(1000 * self.scale * len(self.talleres))
        for _ in range(n):
            c = self.new_cliente(d0, in_crm=False, in_app=False, with_vehicles=False)
            # los clientes existentes ya llevan tiempo: alta en sistemas antes del primer ciclo
            past = d0 - timedelta(days=self.rng.randint(30, 3000))
            c["created"] = past
            r = self.rng.random()
            if r < 0.55:
                self.alta_crm(c, past)
                self.alta_app(c, past)
            elif r < 0.85:
                self.alta_crm(c, past)
            else:
                self.alta_app(c, past)
            if c["in_crm"] and self.rng.random() < 0.8:
                self.alta_erp(c, past)
            nveh = self.rng.choices([1, 2, 3], [60, 30, 10])[0] if c["tipo"] == "particular" else self.rng.randint(3, 12)
            for _ in range(nveh):
                self.new_vehiculo(c, d0, nuevo=False)
            c["last_visit"] = d0 - timedelta(days=self.rng.randint(10, 500))
        # la carga inicial de los eventos de la app se publica como 'created'
        for row in self.out["cliente_app"]:
            row["event_type"] = "created"

    # =============================================================== ciclo ==
    def run_cycle(self, cfg, days: list[date]):
        self.cycle += 1
        self.rng = random.Random(self.seed * 100_003 + self.cycle)
        self.fake.seed_instance(self.seed * 7919 + self.cycle)
        if self.cycle > 1:
            self._reset_cycle_buffers()
        # lo retenido en el ciclo anterior (caídas, eventos tardíos) sale ahora
        for t, rows in self.carry.items():
            self.out[t].extend(rows)
        for t, ids in self.carry_changed.items():
            self.changed[t] |= ids
        self.carry = defaultdict(list)
        self.carry_changed = defaultdict(set)
        self._today = days[0]

        self._cycle_events(cfg, days[0])
        for d in days:
            self._today = d
            self._day(cfg, d)

    # ----------------------------------------------- eventos de nivel ciclo --
    def _cycle_events(self, cfg, d):
        rng = self.rng
        activos = [c for c in self.clientes.values() if c["status"] == "active" and not c["deleted"]]

        # Altas nuevas (casos de identidad de cliente)
        for _ in range(cfg.n_new_both):
            c = self.new_cliente(d, in_crm=True, in_app=True)
            c["_crm_and_app_same_cycle"] = True
            self.gt.append(dict(type="new_both_same_cycle", cliente_id=c["cliente_id"], crm_id=c["crm_id"],
                                app_client_id=c["app_client_id"],
                                expect="un solo _mk (dedup intra-batch); dos filas de xref"))
        for _ in range(cfg.n_new_crm_only):
            c = self.new_cliente(d, in_crm=True, in_app=False)
            self.gt.append(dict(type="new_crm_only", cliente_id=c["cliente_id"], crm_id=c["crm_id"],
                                expect="_mk nuevo, xref con un solo origen (crm)"))
        for _ in range(cfg.n_new_app_only):
            c = self.new_cliente(d, in_crm=False, in_app=True)
            self.gt.append(dict(type="new_app_only", cliente_id=c["cliente_id"], app_client_id=c["app_client_id"],
                                expect="_mk nuevo, xref con un solo origen (app); si luego va al taller, "
                                       "el alta en CRM debe casar con este _mk por email/teléfono"))
        # Captación orgánica: clientes nuevos que llegan por la app o por teléfono
        for _ in range(int(rng.gauss(6, 2) * self.scale * len(self.talleres) / 3)):
            self.new_cliente(d, in_crm=rng.random() < 0.5, in_app=rng.random() < 0.6 or True)

        crm_clientes = [c for c in activos if c["in_crm"]]
        app_clientes = [c for c in activos if c["in_app"]]

        for c in rng.sample(crm_clientes, min(cfg.n_name_correction, len(crm_clientes))):
            parts = c["nombre"].split(" ")
            if c["tipo"] == "empresa" or len(parts) >= 3:
                # corrección ortográfica: se recupera una tilde o se corrige una letra
                old = c["nombre"]
                c["nombre"] = old.replace("Gonzalez", "González").replace("Martinez", "Martínez") if "ez" in old \
                    else old.rstrip(".") + ("" if old.endswith("S.L.") else "")
                if c["nombre"] == old:
                    c["nombre"] = old.upper() if c["tipo"] == "empresa" else old.title()
            else:
                c["nombre"] = c["nombre"] + " " + rng.choice(["Pérez", "Gómez", "Martín", "Ruiz", "Molina", "Torres"])
            self.touch_cliente(c, "crm", at(d, 10.5))
            self.gt.append(dict(type="type1_name_correction", cliente_id=c["cliente_id"], crm_id=c["crm_id"],
                                expect="se propaga a TODAS las versiones de dim_cliente.name"))

        for c in rng.sample(activos, min(cfg.n_email_change, len(activos))):
            local, dom = c["email"].split("@")
            c["email"] = f"{local}.{rng.randint(1, 99)}@{dom}"
            self.touch_cliente(c, "crm", at(d, 11))
            self.touch_cliente(c, "app", at(d, 21))
            self.touch_cliente(c, "erp", at(d, 12))
            self.gt.append(dict(type="type1_email_change", cliente_id=c["cliente_id"],
                                expect="UPDATE en sitio sobre todas las versiones (email es type1)"))

        candidatos_t0 = [c for c in crm_clientes if c["birth_date"]]
        for c in rng.sample(candidatos_t0, min(cfg.n_type0_violation, len(candidatos_t0))):
            old = c["birth_date"]
            c["_crm_birth_override"] = old.replace(day=1 if old.day != 1 else 2)
            self.touch_cliente(c, "crm", at(d, 11.5))
            self.gt.append(dict(type="type0_violation", cliente_id=c["cliente_id"], crm_id=c["crm_id"],
                                old_birth_date=iso(old), new_birth_date=iso(c["_crm_birth_override"]),
                                expect="fila a quarantine.dim_cliente, la versión publicada NO cambia"))

        for c in rng.sample(app_clientes, min(cfg.n_status_change, len(app_clientes))):
            old = c["status"]
            c["status"] = "suspended"
            self._status_changed(c, d, old, motivo="impago")
        suspended = [c for c in self.clientes.values() if c["status"] == "suspended"]
        for c in suspended:
            if rng.random() < 0.3:
                self._status_changed(c, d, "suspended", nuevo="active", motivo="regularizado")

        # Abandono: depende de satisfacción y de cuánto hace de la última visita (señal para el modelo de churn)
        for c in activos:
            if c["status"] != "active":
                continue
            dias = (d - (c["last_visit"] or c["created"])).days
            p = 0.0015 + 0.04 * max(0.0, 0.45 - c["satisfaccion"]) + (0.006 if dias > 540 else 0.0)
            if rng.random() < p * cfg.churn_factor:
                self._status_changed(c, d, "active", nuevo="churned", motivo="abandono")
        # Borrado lógico en CRM de algunos clientes dados de baja
        for c in self.clientes.values():
            if c["status"] == "churned" and c["in_crm"] and not c["deleted"] and rng.random() < cfg.p_soft_delete:
                c["deleted"] = True
                c["deleted_at"] = at(d, 13)
                self.touch_cliente(c, "crm", at(d, 13))
                self.gt.append(dict(type="soft_delete_cliente", cliente_id=c["cliente_id"], crm_id=c["crm_id"],
                                    expect="silver aplica borrado lógico (is_deleted) sin perder histórico"))

        # Vehículos: compraventas entre clientes, coches nuevos, violación type0 de fecha de matriculación
        vehs = [v for v in self.vehiculos.values() if not v["busy"]]
        for v in rng.sample(vehs, min(len(vehs), max(0, int(len(vehs) * 0.0015)))):
            old = self.clientes[v["titular"]]
            nuevo = rng.choice(activos)
            if nuevo is old:
                continue
            self._transfer_vehicle(v, old, nuevo, d)
        for c in rng.sample(activos, min(len(activos), int(len(activos) * 0.002) + 1)):
            v = self.new_vehiculo(c, d, nuevo=True)
            self.gt.append(dict(type="vehiculo_nuevo", vehiculo_id=v["vehiculo_id"], cliente_id=c["cliente_id"],
                                expect="nuevo _mk de vehiculo enlazado al _mk del cliente"))
        crm_vehs = [v for v in self.vehiculos.values() if v["in_crm"]]
        for v in rng.sample(crm_vehs, min(cfg.n_type0_vehiculo, len(crm_vehs))):
            v["_crm_fmat_override"] = v["fecha_matriculacion"] + timedelta(days=rng.choice([-365, 365, 31]))
            self.touch_vehiculo(v, "crm", at(d, 12))
            self.gt.append(dict(type="type0_violation_vehiculo", vehiculo_id=v["vehiculo_id"],
                                crm_vehiculo_id=v["crm_vehiculo_id"],
                                expect="fecha_matriculacion es type0 -> quarantine.dim_vehiculo"))

        # Precios de piezas (type2 en dim_pieza)
        for sku in rng.sample(list(self.piezas), max(1, int(len(self.piezas) * 0.02))):
            p = self.piezas[sku]
            factor = rng.uniform(1.03, 1.09)
            p["precio_coste"] = round(p["precio_coste"] * factor, 2)
            p["pvp"] = round(p["pvp"] * factor, 2)
            p["_upd"] = at(d, 6)
            self.changed["pieza"].add(sku)
            self.gt.append(dict(type="type2_precio_pieza", sku=sku, expect="nueva versión SCD2 en dim_pieza"))
        if self.cycle == self.schema_drift_from_cycle:
            self.changed["pieza"] |= set(self.piezas)  # la API reenvía todo el catálogo con el campo nuevo
            self.gt.append(dict(type="schema_drift_api", entity="pieza", new_column="eco_label",
                                expect="schema_match avisa; gold autorregistra eco_label como type1 no declarada"))

        # Plantilla: ausencias, bajas, altas, cambios de taller
        for e in list(self.empleados.values()):
            if e["fecha_baja"]:
                continue
            if rng.random() < 0.04:
                start = d + timedelta(days=rng.randint(0, 6))
                tipo = rng.choices(["vacaciones", "baja_medica", "asuntos_propios", "formacion"], [50, 25, 15, 10])[0]
                dur = {"vacaciones": rng.randint(3, 10), "baja_medica": rng.randint(1, 12)}.get(tipo, 1)
                self.ausencias[e["empleado_id"]].append((start, start + timedelta(days=dur - 1)))
                self.out["ausencia"].append(dict(ausencia_id=f"AUS-{self.next_id('aus'):05d}", empleado_id=e["empleado_id"],
                                                 tipo=tipo, fecha_inicio=start, fecha_fin=start + timedelta(days=dur - 1),
                                                 registrada=at(d, 9)))
        if rng.random() < 0.08:
            mecs = [e for e in self.empleados.values() if e["rol"] == "mecanico" and not e["fecha_baja"]]
            e = rng.choice(mecs)
            if sum(1 for x in mecs if x["taller_id"] == e["taller_id"]) > 3:
                e["fecha_baja"] = d + timedelta(days=rng.randint(3, 6))
                e["_upd"] = at(d, 9)
                self.changed["empleado"].add(e["empleado_id"])
                nuevo = self._new_empleado(e["taller_id"], "mecanico", 18.0, e["fecha_baja"] + timedelta(days=1))
                self.gt.append(dict(type="rotacion_mecanico", baja=e["empleado_id"], alta=nuevo["empleado_id"],
                                    expect="baja cierra vigencia; no hay OTs del empleado tras fecha_baja"))
        if rng.random() < 0.05 and len(self.talleres) > 1:
            mecs = [e for e in self.empleados.values() if e["rol"] == "mecanico" and not e["fecha_baja"]]
            e = rng.choice(mecs)
            old = e["taller_id"]
            e["taller_id"] = rng.choice([t for t in self.talleres if t != old])
            e["_upd"] = at(d, 8)
            self.changed["empleado"].add(e["empleado_id"])
            self.gt.append(dict(type="type2_empleado_taller", empleado_id=e["empleado_id"], de=old, a=e["taller_id"],
                                expect="nueva versión SCD2 en dim_empleado; OTs anteriores siguen en la versión vieja"))

    def _status_changed(self, c, d, old, nuevo=None, motivo=""):
        if nuevo:
            c["status"] = nuevo
        self.touch_cliente(c, "app", at(d, 22))
        self.touch_cliente(c, "crm", at(d, 14))
        self.gt.append(dict(type="type2_status_change", cliente_id=c["cliente_id"], **{"from": old, "to": c["status"]},
                            motivo=motivo, expect="cierra versión SCD2 y abre una nueva en dim_cliente"))

    def _transfer_vehicle(self, v, old, nuevo, d):
        old["vehiculos"].discard(v["vehiculo_id"])
        nuevo["vehiculos"].add(v["vehiculo_id"])
        if v["in_app"]:
            self.touch_vehiculo(v, "app", at(d, 19), event="deleted")  # el antiguo dueño lo quita de su app
            v["in_app"] = False
            v["app_vehicle_id"] = None
        v["titular"] = nuevo["cliente_id"]
        if nuevo["in_crm"]:
            if v["in_crm"]:
                self.touch_vehiculo(v, "crm", at(d, 10))
            else:
                self.alta_vehiculo_crm(v, d)
        elif v["in_crm"]:
            # el CRM conoce el coche pero no al nuevo dueño: lo crea al gestionar el cambio
            self.alta_crm(nuevo, d)
        if nuevo["in_app"] and self.rng.random() < 0.7:
            self.alta_vehiculo_app(v, d)
        self.gt.append(dict(type="type2_cambio_titular", vehiculo_id=v["vehiculo_id"], de=old["cliente_id"],
                            a=nuevo["cliente_id"], expect="nueva versión SCD2 en dim_vehiculo (titular)"))

    # =================================================================== día ==
    def _day(self, cfg, d: date):
        rng = self.rng
        work = is_workday(d)
        if work:
            self._fichajes(cfg, d)
            self._recepciones(d)
        for kind, payload in self.schedule.pop(d, []):
            getattr(self, f"_sched_{kind}")(d, payload)
        if work:
            self._progress_ots(d)
            self._citas_del_dia(d)
            self._walk_ins(d)
            self._recordatorios(d)
        self._vehiculos_dia(cfg, d)
        if work:
            self._reponer_stock(d)

    # ------------------------------------------------------------- personal --
    def _ausente(self, eid, d):
        return any(a <= d <= b for a, b in self.ausencias.get(eid, []))

    def _activo(self, e, d):
        return e["fecha_alta"] <= d and (e["fecha_baja"] is None or d < e["fecha_baja"])

    def _fichajes(self, cfg, d):
        rng = self.rng
        for tid in self.talleres:
            self.present[(tid, d)] = []
        for e in self.empleados.values():
            if not self._activo(e, d) or self._ausente(e["empleado_id"], d):
                continue
            if d.weekday() == 5 and not e["sabado"]:
                continue
            entrada = (8.0 if d.weekday() < 5 else 8.5) + rng.gauss(0, 0.12)
            salida = (17.5 if d.weekday() < 5 else 14.0) + abs(rng.gauss(0.2, 0.3))
            self.present[(e["taller_id"], d)].append(e["empleado_id"])
            self.out["fichaje"].append(dict(empleado_id=e["empleado_id"], taller_id=e["taller_id"], fecha=d,
                                            hora_entrada=at(d, entrada), hora_salida=at(d, salida)))

    def _staff(self, tid, d, rol):
        return [eid for eid in self.present.get((tid, d), []) if self.empleados[eid]["rol"] == rol]

    def _capacidad_horas(self, tid, d):
        mecs = [e for e in self.empleados.values() if e["taller_id"] == tid and e["rol"] == "mecanico"
                and self._activo(e, d) and (d.weekday() < 5 or e["sabado"])]
        horas = 8.0 if d.weekday() < 5 else 5.0
        return len(mecs) * horas * 0.8

    # ---------------------------------------------------------------- citas --
    def _vehiculos_dia(self, cfg, d):
        rng = self.rng
        invierno = d.month in (12, 1, 2)
        verano = d.month in (6, 7, 8)
        for v in self.vehiculos.values():
            km_hoy = v["km_dia"] * (0.3 if d.weekday() == 6 else 1.0) * rng.uniform(0.2, 1.8)
            km_ini = v["km"]
            v["km"] += km_hoy
            c = self.clientes[v["titular"]]
            # Averías latentes (con o sin telemetría): explican citas de reparación
            if v["issue"] is None:
                age = (d - v["fecha_matriculacion"]).days / 365.25
                p_fail = 0.00010 * (1 + age / 6) * (1 + v["km"] / 120000) * cfg.failure_factor
                if invierno:
                    p_fail *= 1.3
                if rng.random() < p_fail:
                    opts = [x for x in self.dtcs.values() if v["combustible"] in x["combustibles"]]
                    dtc = rng.choice(opts)
                    v["issue"] = dict(op=dtc["operacion_id"], dtc=dtc["dtc"], severidad=dtc["severidad"], since=d,
                                      alerted=False, tipo="reparacion")
                    if v["device_id"]:
                        v["issue"]["alerted"] = True
                        self.out["alerta_dtc"].append(dict(
                            alerta_id=f"AL-{self.next_id('alerta'):07d}", device_id=v["device_id"], dtc=dtc["dtc"],
                            severidad=dtc["severidad"], ts=at(d, rng.uniform(7, 21)), odometro_km=round(v["km"], 1)))
                elif rng.random() < 0.00006:
                    op = rng.choice(["OP-CHA-01", "OP-LUN-01"])
                    v["issue"] = dict(op=op, dtc=None, severidad="alta", since=d, alerted=False, tipo="aseguradora")
            if v["device_id"]:
                self._telemetria(v, d, km_ini, km_hoy)
            if v["busy"] or c["status"] != "active" or c["deleted"]:
                continue
            # Demanda: mantenimiento vencido, avería, recordatorio
            p = 0.0
            reason = None
            if v["issue"] and d >= v["issue"]["since"]:
                p = {"alta": 0.30, "media": 0.12, "baja": 0.04}[v["issue"]["severidad"]]
                if v["issue"]["alerted"]:
                    p *= 1.5
                reason = "averia"
            elif v["next_due"] and d >= v["next_due"] - timedelta(days=20):
                p = 0.018 * c["diligencia"] * (2.5 if v["reminded"] else 1.0)
                reason = "mantenimiento"
            if not p or rng.random() >= p:
                continue
            ops = self._due_ops(v, d) if reason == "mantenimiento" else [v["issue"]["op"]]
            if reason == "averia":
                ops += [o for o in self._due_ops(v, d, 20) if o not in ops][:2]
            if invierno and "OP-BAT-01" not in ops and "OP-BAT-01" in v["aplicables"] and rng.random() < 0.05:
                ops.append("OP-BAT-01")
            if verano and "OP-AAC-01" in v["aplicables"] and "OP-AAC-01" not in ops and rng.random() < 0.08:
                ops.append("OP-AAC-01")
            if not ops:
                v["next_due"] = d + timedelta(days=30)
                continue
            canal = "app" if c["in_app"] and v["in_app"] and rng.random() < 0.85 else "telefono"
            if canal == "telefono" and not is_workday(d):
                continue
            self._crear_cita(c, v, d, ops[:4], canal)

    def _crear_cita(self, c, v, d, ops, canal, hour=None):
        rng = self.rng
        tid = c["taller_id"]
        if canal == "telefono" and not c["in_crm"]:
            self.alta_crm(c, d, hour=9.0)  # recepción da de alta a quien llama
        horas = sum(self.operaciones[o]["horas_baremo"] for o in ops)
        lead = 1 + min(20, int(rng.expovariate(1 / 4.0)))
        if v["issue"] and v["issue"]["severidad"] == "alta":
            lead = rng.randint(1, 3)
        fecha = d + timedelta(days=lead)
        for _ in range(30):
            if is_workday(fecha) and self.agenda[(tid, fecha)] + horas <= self._capacidad_horas(tid, fecha):
                break
            fecha += timedelta(days=1)
        self.agenda[(tid, fecha)] += horas
        cita_id = self.uuid()
        hora_cita = rng.choice([8.0, 8.5, 9.0, 9.5, 10.0, 11.0, 12.0, 15.5, 16.0] if fecha.weekday() < 5 else [8.5, 9.0, 10.0, 11.0])
        cita = dict(cita_id=cita_id, cliente_id=c["cliente_id"], vehiculo_id=v["vehiculo_id"], taller_id=tid,
                    fecha=fecha, hora=hora_cita, operaciones=ops, canal=canal, estado="solicitada",
                    solicitada=d, seq=0, horas=horas, tipo=(v["issue"] or {}).get("tipo", "cliente"),
                    garantia_de=(v["issue"] or {}).get("garantia_de"))
        self.citas[cita_id] = cita
        v["busy"] = cita_id
        v["reminded"] = False
        ts = at(d, hour if hour is not None else rng.uniform(8, 22) if canal == "app" else rng.uniform(9, 18))
        self._cita_event(cita, "solicitada", ts)
        if rng.random() < 0.92:
            self._cita_event(cita, "confirmada", ts + timedelta(minutes=rng.randint(2, 240)))
        else:
            self.schedule[next_workday(d)].append(("confirmar_cita", cita_id))
        # cancelaciones y reprogramaciones antes de la fecha
        if lead > 1 and rng.random() < 0.07:
            when = d + timedelta(days=rng.randint(1, lead - 1))
            self.schedule[when].append(("cancelar_cita", cita_id))
        elif lead > 2 and rng.random() < 0.08:
            when = d + timedelta(days=rng.randint(1, lead - 1))
            self.schedule[when].append(("reprogramar_cita", cita_id))
        return cita

    def _cita_event(self, cita, event, ts):
        cita["seq"] += 1
        if event not in ("solicitada",):
            cita["estado"] = event
        self.out["cita"].append(dict(
            cita_id=cita["cita_id"], event_seq=cita["seq"], event_type=event, event_ts=ts,
            _cliente_id=cita["cliente_id"], _vehiculo_id=cita["vehiculo_id"], taller_id=cita["taller_id"],
            fecha_cita=cita["fecha"], hora_cita=cita["hora"], operaciones_solicitadas=list(cita["operaciones"]),
            canal=cita["canal"], estado=cita["estado"] if event != "solicitada" else "solicitada",
            app_client_id=self.clientes[cita["cliente_id"]]["app_client_id"] if cita["canal"] == "app" else None,
            crm_id=self.clientes[cita["cliente_id"]]["crm_id"] if cita["canal"] == "telefono" else None,
            app_vehicle_id=self.vehiculos[cita["vehiculo_id"]]["app_vehicle_id"] if cita["canal"] == "app" else None))

    def _sched_confirmar_cita(self, d, cita_id):
        cita = self.citas[cita_id]
        if cita["estado"] == "solicitada":
            self._cita_event(cita, "confirmada", at(d, self.rng.uniform(9, 13)))

    def _sched_cancelar_cita(self, d, cita_id):
        cita = self.citas[cita_id]
        if cita["estado"] in ("solicitada", "confirmada", "reprogramada") and cita["fecha"] > d:
            self._cita_event(cita, "cancelada", at(d, self.rng.uniform(8, 22)))
            self.agenda[(cita["taller_id"], cita["fecha"])] -= cita["horas"]
            self.vehiculos[cita["vehiculo_id"]]["busy"] = None

    def _sched_reprogramar_cita(self, d, cita_id):
        cita = self.citas[cita_id]
        if cita["estado"] not in ("solicitada", "confirmada", "reprogramada") or cita["fecha"] <= d:
            return
        tid = cita["taller_id"]
        self.agenda[(tid, cita["fecha"])] -= cita["horas"]
        nueva = cita["fecha"] + timedelta(days=self.rng.randint(1, 7))
        while not is_workday(nueva) or self.agenda[(tid, nueva)] + cita["horas"] > self._capacidad_horas(tid, nueva):
            nueva += timedelta(days=1)
        self.agenda[(tid, nueva)] += cita["horas"]
        cita["fecha"] = nueva
        self._cita_event(cita, "reprogramada", at(d, self.rng.uniform(8, 22)))

    def _citas_del_dia(self, d):
        rng = self.rng
        hoy = [c for c in self.citas.values() if c["fecha"] == d and c["estado"] in ("confirmada", "reprogramada", "solicitada")]
        for cita in hoy:
            c = self.clientes[cita["cliente_id"]]
            v = self.vehiculos[cita["vehiculo_id"]]
            lead = (d - cita["solicitada"]).days
            p_ns = c["noshow"] * (1.6 if lead > 7 else 1.0) * (1.3 if d.weekday() in (0, 5) else 1.0) \
                * (1 + 0.5 * c["n_noshow"]) * (0.6 if cita["tipo"] != "cliente" else 1.0)
            if cita["estado"] == "solicitada":
                p_ns *= 2
            ts = at(d, cita["hora"] + rng.uniform(-0.2, 0.4))
            if rng.random() < min(0.8, p_ns):
                c["n_noshow"] += 1
                self._cita_event(cita, "no_show", at(d, cita["hora"] + 1.0))
                v["busy"] = None
                v["next_due"] = d + timedelta(days=rng.randint(7, 30))  # lo volverá a intentar más adelante
                continue
            if not self._staff(cita["taller_id"], d, "mecanico") or not self._asesor(cita["taller_id"], d):
                # sin personal ese día: el taller llama y la mueve al siguiente día laborable
                cita["fecha"] = next_workday(d)
                self._cita_event(cita, "reprogramada", at(d, 8.0))
                continue
            self._cita_event(cita, "presentada", ts)
            self._abrir_ot(c, v, d, cita["operaciones"], cita=cita, ts=ts)

    def _asesor(self, tid, d):
        a = self._staff(tid, d, "asesor") or self._staff(tid, d, "jefe_taller")
        return self.rng.choice(a) if a else None

    def _walk_ins(self, d):
        rng = self.rng
        for tid in self.talleres:
            mecs = self._staff(tid, d, "mecanico")
            if not mecs:
                continue
            n = sum(1 for _ in range(len(mecs)) if rng.random() < 0.10)
            clientes_t = None
            for _ in range(n):
                if clientes_t is None:
                    clientes_t = [c for c in self.clientes.values() if c["taller_id"] == tid and c["status"] == "active"
                                  and not c["deleted"] and c["vehiculos"]]
                if rng.random() < 0.15:
                    c = self.new_cliente(d, in_crm=False, in_app=False, taller_id=tid)
                    self.gt.append(dict(type="cliente_nuevo_en_mostrador", cliente_id=c["cliente_id"],
                                        expect="alta en CRM el mismo día; _mk nuevo"))
                else:
                    c = rng.choice(clientes_t)
                free = [self.vehiculos[x] for x in c["vehiculos"] if not self.vehiculos[x]["busy"]]
                if not free:
                    continue
                v = rng.choice(free)
                ops = [v["issue"]["op"]] if v["issue"] else (self._due_ops(v, d)[:3] or [rng.choice(["OP-PRE-ITV", "OP-DIA-01", "OP-ESC-01"])])
                ops = [o for o in ops if v["combustible"] in self.operaciones[o]["combustibles"]] or ["OP-DIA-01"]
                self._abrir_ot(c, v, d, ops, cita=None, ts=at(d, rng.uniform(8.2, 13)))

    def _recordatorios(self, d):
        """Llamadas de recepción a clientes con mantenimiento vencido (interaccion_crm)."""
        rng = self.rng
        for tid in self.talleres:
            rec = self._staff(tid, d, "recepcion")
            if not rec:
                continue
            due = [v for v in rng.sample(list(self.vehiculos.values()), min(400, len(self.vehiculos)))
                   if not v["busy"] and v["next_due"] and v["next_due"] <= d
                   and self.clientes[v["titular"]]["taller_id"] == tid and self.clientes[v["titular"]]["in_crm"]
                   and self.clientes[v["titular"]]["status"] == "active"]
            for v in due[:rng.randint(1, 4)]:
                c = self.clientes[v["titular"]]
                res = rng.choices(["cita_concertada", "no_contesta", "lo_pensara", "no_interesado"], [30, 35, 25, 10])[0]
                ts = at(d, rng.uniform(10, 18))
                self._interaccion(c, d, ts, "recordatorio_mantenimiento", "saliente", rec[0], res,
                                  vehiculo=v)
                if res == "cita_concertada":
                    ops = self._due_ops(v, d)
                    if ops:
                        self._crear_cita(c, v, d, ops[:4], "telefono", hour=(ts - at(d, 0)).seconds / 3600 + 0.05)
                elif res == "lo_pensara":
                    v["reminded"] = True

    def _interaccion(self, c, d, ts, tipo, direccion, empleado_id, resultado, vehiculo=None, ot_id=None):
        if not c["in_crm"]:
            return
        self.out["interaccion_crm"].append(dict(
            interaccion_id=f"INT-{self.next_id('int'):07d}", _cliente_id=c["cliente_id"], ts=ts, tipo=tipo,
            canal="telefono", direccion=direccion, empleado_id=empleado_id, resultado=resultado,
            _vehiculo_id=vehiculo["vehiculo_id"] if vehiculo else None, ot_id=ot_id))

    # ------------------------------------------------------------------- OT --
    def _abrir_ot(self, c, v, d, ops, cita, ts):
        rng = self.rng
        tid = cita["taller_id"] if cita else c["taller_id"]
        if not c["in_crm"]:
            self.alta_crm(c, d, hour=(ts - at(d, 0)).seconds / 3600)
            self.gt.append(dict(type="crm_alta_en_taller", cliente_id=c["cliente_id"], crm_id=c["crm_id"],
                                app_client_id=c["app_client_id"],
                                expect="si ya existía en la app, el matching (email/teléfono) debe asignar "
                                       "el MISMO _mk; si no, _mk nuevo"))
        if not v["in_crm"]:
            self.alta_vehiculo_crm(v, d)
        asesor = self._asesor(tid, d)
        mecs = self._staff(tid, d, "mecanico")
        seq = self.next_id(f"ot_{tid}")
        ot_id = f"OT-{tid}-{seq:06d}"
        tipo = cita["tipo"] if cita else ((v["issue"] or {}).get("tipo", "cliente"))
        # hallazgos adicionales al revisar el coche
        ops = list(dict.fromkeys(ops))
        if rng.random() < 0.25:
            extra = [o for o in ("OP-PFD-01", "OP-ESC-01", "OP-BAT-01", "OP-AMO-01", "OP-NEU-02", "OP-ALI-01")
                     if o not in ops and v["combustible"] in self.operaciones[o]["combustibles"]]
            if extra:
                ops.append(rng.choice(extra))
        ot = dict(ot_id=ot_id, taller_id=tid, cita_id=cita["cita_id"] if cita else None, cliente_id=c["cliente_id"],
                  vehiculo_id=v["vehiculo_id"], km_entrada=int(v["km"]), fecha_apertura=ts, asesor_id=asesor,
                  estado=None, tipo=tipo, lineas=[], waiting=defaultdict(int), remaining=0.0, fecha_cierre=None,
                  fecha_entrega=None, garantia_de=(cita or {}).get("garantia_de") or (v["issue"] or {}).get("garantia_de"),
                  overrun=0.0, waited=False, _upd=ts)
        self.ots[ot_id] = ot
        self.open_ots.add(ot_id)
        v["busy"] = ot_id
        self._ot_estado(ot, "abierta", ts, asesor)
        n = 0
        for oid in ops:
            op = self.operaciones[oid]
            mec = min(mecs, key=lambda m: self.mech_load[(m, d)])
            real = op["horas_baremo"] * self.empleados[mec]["eficiencia"] * math.exp(rng.gauss(0, 0.15))
            self.mech_load[(mec, d)] += real
            n += 1
            ot["lineas"].append(dict(ot_id=ot_id, linea=n, tipo_linea="mano_obra", operacion_id=oid, sku=None,
                                     cantidad=1, horas_baremo=op["horas_baremo"], horas_reales=round(real, 2),
                                     mecanico_id=mec))
            ot["remaining"] += real
            for cat, qty in op["piezas"]:
                sku = rng.choice(self.piezas_por_cat[cat])
                n += 1
                ot["lineas"].append(dict(ot_id=ot_id, linea=n, tipo_linea="pieza", operacion_id=oid, sku=sku,
                                         cantidad=qty, horas_baremo=None, horas_reales=None, mecanico_id=mec))
                self._consumir_o_pedir(ot, sku, qty, d, n)
        ot["overrun"] = ot["remaining"] / max(0.1, sum(l["horas_baremo"] or 0 for l in ot["lineas"]))
        for l in ot["lineas"]:
            self.out["orden_trabajo_linea"].append(dict(l, _ts=ts))
        self.changed["orden_trabajo"].add(ot_id)
        self._ot_estado(ot, "esperando_pieza" if ot["waiting"] else "en_curso", ts + timedelta(minutes=rng.randint(20, 90)), mecs[0])
        ot["remaining"] -= max(0.0, (HORA_CIERRE - 1 - (ts - at(d, 0)).seconds / 3600)) if not ot["waiting"] else 0
        if not ot["waiting"]:
            self._maybe_terminar(ot, d)
        return ot

    def _ot_estado(self, ot, estado, ts, empleado_id):
        ot["estado"] = estado
        ot["_upd"] = ts
        self.changed["orden_trabajo"].add(ot["ot_id"])
        self.out["orden_trabajo_estado"].append(dict(ot_id=ot["ot_id"], estado=estado, ts=ts, empleado_id=empleado_id))

    def _consumir_o_pedir(self, ot, sku, qty, d, linea):
        p = self.piezas[sku]
        tid = ot["taller_id"]
        if p["stock"][tid] >= qty:
            p["stock"][tid] -= qty
            self._mov(sku, tid, -qty, "salida_ot", at(d, 12), ot_id=ot["ot_id"], linea=linea)
        else:
            ot["waiting"][(sku, linea)] += qty
            ot["waited"] = True
            falta = qty - p["stock"][tid] + p["stock_min"]
            self._pedido(tid, p["proveedor_id"], {sku: max(qty, falta)}, d, urgente=True, ot_id=ot["ot_id"])

    def _mov(self, sku, tid, qty, tipo, ts, ot_id=None, linea=None, pedido_id=None):
        self.out["movimiento_stock"].append(dict(
            mov_id=f"MS-{self.next_id('mov'):08d}", sku=sku, taller_id=tid, cantidad=qty, tipo=tipo, ts=ts,
            ot_id=ot_id, ot_linea=linea, pedido_id=pedido_id, stock_resultante=self.piezas[sku]["stock"][tid]))

    def _progress_ots(self, d):
        rng = self.rng
        for ot_id in sorted(self.open_ots):
            ot = self.ots[ot_id]
            if ot["fecha_apertura"].date() == d:
                continue
            if ot["estado"] == "terminada":
                self._entregar(ot, d)
                continue
            if ot["estado"] in ("en_curso",):
                mecs = self._staff(ot["taller_id"], d, "mecanico")
                if not mecs:
                    continue
                ot["remaining"] -= 6.5
                self._maybe_terminar(ot, d)

    def _maybe_terminar(self, ot, d):
        if ot["remaining"] <= 0 and ot["estado"] == "en_curso":
            mecs = self._staff(ot["taller_id"], d, "mecanico")
            ts = at(d, self.rng.uniform(12, 18))
            self._ot_estado(ot, "terminada", ts, mecs[0] if mecs else ot["asesor_id"])
            ot["fecha_cierre"] = ts
            if self.rng.random() < 0.55:
                self._entregar(ot, d, ts + timedelta(minutes=self.rng.randint(30, 120)))

    def _entregar(self, ot, d, ts=None):
        rng = self.rng
        ts = ts or at(d, rng.uniform(9, 13))
        asesor = self._asesor(ot["taller_id"], d) or ot["asesor_id"]
        self._ot_estado(ot, "entregada", ts, asesor)
        ot["fecha_entrega"] = ts
        self.open_ots.discard(ot["ot_id"])
        v = self.vehiculos[ot["vehiculo_id"]]
        c = self.clientes[ot["cliente_id"]]
        v["busy"] = None
        c["last_visit"] = d
        hechas = {l["operacion_id"] for l in ot["lineas"]}
        for oid in hechas:
            if oid in v["aplicables"]:
                v["last_ops"][oid] = (d, ot["km_entrada"])
        if v["issue"] and v["issue"]["op"] in hechas:
            v["issue"] = None
        self._recompute_due(v)
        # comebacks: a veces la reparación no queda bien -> vuelve en garantía
        reps = [o for o in hechas if self.operaciones[o]["tipo"] in ("reparacion", "desgaste")]
        if reps and ot["tipo"] != "garantia" and rng.random() < 0.04:
            v["issue"] = dict(op=reps[0], dtc=None, severidad="media", since=d + timedelta(days=rng.randint(5, 60)),
                              alerted=False, tipo="garantia", garantia_de=ot["ot_id"])
        if ot["tipo"] != "garantia":
            fd = d if rng.random() < 0.9 else next_workday(d)
            if fd == d:
                self._facturar(ot, d)
            else:
                self.schedule[fd].append(("facturar", ot["ot_id"]))
        else:
            self.gt.append(dict(type="ot_garantia", ot_id=ot["ot_id"], garantia_de=ot["garantia_de"],
                                expect="OT sin factura: fct_orden_trabajo con importe 0 y flag de garantía"))
        if c["in_app"] and rng.random() < 0.4:
            self.schedule[d + timedelta(days=rng.randint(0, 7))].append(("valorar", ot["ot_id"]))

    # ------------------------------------------------------------ facturas --
    def _sched_facturar(self, d, ot_id):
        self._facturar(self.ots[ot_id], d)

    def _facturar(self, ot, d):
        rng = self.rng
        c = self.clientes[ot["cliente_id"]]
        if not c["in_erp"]:
            self.alta_erp(c, d, hour=17)
        tid = ot["taller_id"]
        tarifa = self.talleres[tid]["tarifa_hora"]
        fid = f"F{d.year}-{tid}-{self.next_id(f'fac_{tid}_{d.year}'):05d}"
        lineas = []
        for l in ot["lineas"]:
            if l["tipo_linea"] == "mano_obra":
                desc, qty, pu = self.operaciones[l["operacion_id"]]["descripcion"], l["horas_baremo"], tarifa
            else:
                p = self.piezas[l["sku"]]
                desc, qty, pu = p["descripcion"], l["cantidad"], p["pvp"]
            dto = 0.10 if c["tipo"] == "empresa" else 0.0
            base = round(qty * pu * (1 - dto), 2)
            lineas.append(dict(factura_id=fid, linea=len(lineas) + 1, tipo_linea=l["tipo_linea"],
                               operacion_id=l["operacion_id"] if l["tipo_linea"] == "mano_obra" else None,
                               sku=l["sku"], descripcion=desc, cantidad=qty, precio_unitario=pu, descuento_pct=dto * 100,
                               base_imponible=base, ot_linea=l["linea"]))
        base = round(sum(x["base_imponible"] for x in lineas), 2)
        iva = round(base * IVA, 2)
        total = round(base + iva, 2)
        pagador = "aseguradora" if ot["tipo"] == "aseguradora" else "cliente"
        f = dict(factura_id=fid, ot_id=ot["ot_id"], _cliente_id=c["cliente_id"], taller_id=tid,
                 fecha_factura=d, base_imponible=base, iva=iva, total=total, pagador=pagador,
                 aseguradora=rng.choice(["Mapfre", "Línea Directa", "Mutua Madrileña", "AXA", "Allianz"]) if pagador == "aseguradora" else None,
                 estado="emitida")
        self.facturas[fid] = f
        self.out["factura"].append(f)
        self.out["factura_linea"].extend(lineas)
        # cobros
        if pagador == "aseguradora":
            self.schedule[d + timedelta(days=rng.randint(30, 60))].append(("cobrar", (fid, total, "transferencia_aseguradora")))
        elif total > 600 and rng.random() < 0.35:
            plazo = round(total / 3, 2)
            importes = [plazo, plazo, round(total - 2 * plazo, 2)]
            for i, imp in enumerate(importes):
                self.schedule[d + timedelta(days=30 * i)].append(("cobrar", (fid, imp, "financiado")))
        else:
            metodo = rng.choices(["tarjeta", "efectivo", "bizum", "transferencia"], [70, 12, 10, 8])[0]
            if metodo == "transferencia":
                self.schedule[d + timedelta(days=rng.randint(1, 10))].append(("cobrar", (fid, total, metodo)))
            else:
                self._cobro(fid, total, metodo, d)
        ot["factura_id"] = fid

    def _sched_cobrar(self, d, payload):
        fid, imp, metodo = payload
        self._cobro(fid, imp, metodo, d)

    def _cobro(self, fid, importe, metodo, d):
        self.out["cobro"].append(dict(cobro_id=f"COB-{self.next_id('cobro'):07d}", factura_id=fid,
                                      fecha_cobro=d, importe=importe, metodo=metodo))

    # ---------------------------------------------------- después del taller --
    def _sched_valorar(self, d, ot_id):
        rng = self.rng
        ot = self.ots[ot_id]
        c = self.clientes[ot["cliente_id"]]
        f = self.facturas.get(ot.get("factura_id"))
        mean = 1.6 + 3.2 * c["satisfaccion"] - (0.9 if ot["waited"] else 0) - 0.8 * max(0.0, ot["overrun"] - 1.15) \
            - (0.7 * c["sensibilidad_precio"] if f and f["total"] > 450 else 0) - (0.6 if ot["tipo"] == "garantia" else 0)
        score = int(min(5, max(1, round(rng.gauss(mean, 0.7)))))
        c["satisfaccion"] = 0.7 * c["satisfaccion"] + 0.3 * (score - 1) / 4
        comentarios = {1: ["Muy mal servicio", "Me cobraron de más", "Tardaron muchísimo"],
                       2: ["Tardaron más de lo previsto", "Caro para lo que es"],
                       3: ["Correcto", "Sin más"], 4: ["Buen trato", "Rápidos"],
                       5: ["Excelente", "Muy profesionales, repetiré"]}
        self.out["valoracion"].append(dict(valoracion_id=f"VAL-{self.next_id('val'):06d}", cita_id=ot["cita_id"],
                                           ot_id=ot_id, _cliente_id=c["cliente_id"], puntuacion=score,
                                           comentario=rng.choice(comentarios[score]) if rng.random() < 0.6 else None,
                                           ts=at(d, rng.uniform(9, 23))))
        if score <= 2 and rng.random() < 0.6:
            self.schedule[d + timedelta(days=rng.randint(1, 3))].append(("queja", ot_id))

    def _sched_queja(self, d, ot_id):
        ot = self.ots[ot_id]
        c = self.clientes[ot["cliente_id"]]
        tid = ot["taller_id"]
        emp = (self._staff(tid, d, "recepcion") or self._staff(tid, d, "jefe_taller") or [ot["asesor_id"]])[0]
        self._interaccion(c, d, at(d, self.rng.uniform(9, 18)), "queja", "entrante", emp,
                          self.rng.choice(["escalada", "compensacion_descuento", "cerrada"]),
                          vehiculo=self.vehiculos[ot["vehiculo_id"]], ot_id=ot_id)

    # --------------------------------------------------------------- stock --
    def _pedido(self, tid, prov, lines: dict, d, urgente=False, ot_id=None):
        rng = self.rng
        pid = f"PC-{self.next_id('pedido'):06d}"
        plazo = self.proveedores[prov]["plazo_dias"]
        prevista = d + timedelta(days=plazo if not urgente else max(1, plazo - 1))
        while not is_workday(prevista):
            prevista += timedelta(days=1)
        ped = dict(pedido_id=pid, proveedor_id=prov, taller_id=tid, fecha_pedido=at(d, rng.uniform(13, 19)),
                   fecha_prevista=prevista, urgente=urgente, ot_id=ot_id, estado="enviado", lineas=[], _upd=at(d, 19))
        for i, (sku, q) in enumerate(lines.items(), start=1):
            ped["lineas"].append(dict(pedido_id=pid, linea=i, sku=sku, cantidad=q,
                                      precio_coste=self.piezas[sku]["precio_coste"]))
            self.piezas[sku]["pendiente"][tid] += q
        self.pedidos[pid] = ped
        self.open_pedidos.add(pid)
        self.changed["pedido_compra"].add(pid)
        self.out["pedido_compra_linea"].extend(ped["lineas"])
        return ped

    def _recepciones(self, d):
        rng = self.rng
        for pid in sorted(self.open_pedidos):
            ped = self.pedidos[pid]
            if ped["fecha_prevista"] > d:
                continue
            tid = ped["taller_id"]
            ts = at(d, rng.uniform(8.5, 11))
            for l in ped["lineas"]:
                p = self.piezas[l["sku"]]
                p["stock"][tid] += l["cantidad"]
                p["pendiente"][tid] -= l["cantidad"]
                self._mov(l["sku"], tid, l["cantidad"], "entrada_compra", ts, pedido_id=pid)
            ped["estado"] = "recibido"
            ped["fecha_recepcion"] = ts
            ped["_upd"] = ts
            self.changed["pedido_compra"].add(pid)
            self.open_pedidos.discard(pid)
            self.schedule[d + timedelta(days=rng.randint(0, 15))].append(("factura_proveedor", pid))
            # reanudar OTs que esperaban estas piezas
            for ot_id in sorted(self.open_ots):
                ot = self.ots[ot_id]
                if ot["taller_id"] != tid or not ot["waiting"]:
                    continue
                for (sku, linea) in list(ot["waiting"]):
                    q = ot["waiting"][(sku, linea)]
                    if self.piezas[sku]["stock"][tid] >= q:
                        self.piezas[sku]["stock"][tid] -= q
                        self._mov(sku, tid, -q, "salida_ot", ts + timedelta(minutes=20), ot_id=ot_id, linea=linea)
                        del ot["waiting"][(sku, linea)]
                if not ot["waiting"] and ot["estado"] == "esperando_pieza":
                    mecs = self._staff(tid, d, "mecanico")
                    self._ot_estado(ot, "en_curso", ts + timedelta(minutes=30), mecs[0] if mecs else ot["asesor_id"])

    def _reponer_stock(self, d):
        for tid in self.talleres:
            por_prov = defaultdict(dict)
            for sku, p in self.piezas.items():
                disp = p["stock"][tid] + p["pendiente"][tid]
                if disp <= p["stock_min"] and p["stock_max"] > disp:
                    por_prov[p["proveedor_id"]][sku] = p["stock_max"] - disp
            for prov, lines in sorted(por_prov.items()):
                self._pedido(tid, prov, lines, d)

    def _sched_factura_proveedor(self, d, pid):
        ped = self.pedidos[pid]
        base = round(sum(l["cantidad"] * l["precio_coste"] for l in ped["lineas"]), 2)
        prov = self.proveedores[ped["proveedor_id"]]
        self.out["factura_proveedor"].append(dict(
            factura_prov_id=f"FP-{self.next_id('fprov'):06d}", numero_proveedor=f"{prov['cif'][-4:]}/{self.rng.randint(1000, 99999)}",
            proveedor_id=ped["proveedor_id"], pedido_id=pid, taller_id=ped["taller_id"], fecha=d,
            base_imponible=base, iva=round(base * IVA, 2), total=round(base * (1 + IVA), 2)))

    # ----------------------------------------------------------- telemetría --
    def _telemetria(self, v, d, km_ini, km_hoy):
        rng = self.rng
        if km_hoy < 1:
            return
        dev = self.dispositivos[v["device_id"]]
        t = self.talleres[self.clientes[v["titular"]]["taller_id"]]
        trips = max(1, min(4, int(rng.expovariate(1 / 2.0)) + 1))
        ev = v["combustible"] == "electrico"
        dtcs = [v["issue"]["dtc"]] if v["issue"] and v["issue"]["alerted"] and v["issue"]["dtc"] else []
        km = km_ini
        s = rng.uniform(7, 9.5)
        for _ in range(trips):
            dist = km_hoy / trips
            dur_min = max(10, dist / 35 * 60)
            s += rng.uniform(0.2, 4.0)  # los viajes no se solapan: cada uno empieza después del anterior
            n = max(2, min(8, int(dur_min / 10)))
            for i in range(n):
                km_r = km + dist * i / (n - 1)
                volt = 14.1 if not ev else 13.8
                if v["issue"] and v["issue"]["dtc"] in ("P0562", "B1325", "P0620"):
                    volt -= rng.uniform(1.2, 2.2)
                self.out["lectura_telemetria"].append(dict(
                    device_id=dev["device_id"], vin=dev["vin"], ts=at(d, s + i * dur_min / 60 / (n - 1)),
                    odometro_km=round(km_r, 1), velocidad_kmh=0 if i in (0, n - 1) else round(rng.uniform(15, 110), 0),
                    rpm=0 if ev or i in (0, n - 1) else int(rng.uniform(900, 3200)),
                    temp_refrigerante_c=None if ev else round(min(105, 40 + 50 * i / (n - 1) + rng.gauss(0, 2)), 1),
                    tension_bateria_v=round(volt + rng.gauss(0, 0.15), 2),
                    nivel_energia_pct=round(rng.uniform(10, 100), 0),
                    lat=round(t["lat"] + rng.gauss(0, 0.05), 5), lon=round(t["lon"] + rng.gauss(0, 0.05), 5),
                    dtc_activos=dtcs))
            km += dist
            s += dur_min / 60

    # -------------------------------------------------- consulta de ids --
    def cliente_ref(self, cliente_id):
        return self.clientes[cliente_id]
