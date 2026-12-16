"""
Comprobaciones de coherencia sobre el mundo verdadero (antes de ensuciar).

Si alguna falla, es un bug del simulador, no un caso de prueba: los casos de
prueba se provocan solo al publicar y quedan en ground truth. Se ejecuta al
final de cada ciclo y el resultado va a out/validation.jsonl.
"""
from __future__ import annotations

from collections import defaultdict

from .world import IVA, World


def validate_cycle(w: World) -> dict:
    errors = defaultdict(list)
    fichados = {(f["empleado_id"], f["fecha"]) for f in w.out.get("fichaje", [])}
    fichados |= getattr(w, "_fichados_hist", set())
    w._fichados_hist = fichados

    # 1. OT: asesor y mecánicos del taller, fichados ese día
    for l in w.out.get("orden_trabajo_linea", []):
        ot = w.ots[l["ot_id"]]
        d = ot["fecha_apertura"].date()
        e = w.empleados[l["mecanico_id"]]
        if e["rol"] != "mecanico":
            errors["linea_no_mecanico"].append(l["ot_id"])
        if (l["mecanico_id"], d) not in fichados:
            errors["mecanico_sin_fichaje"].append(l["ot_id"])
        op = w.operaciones[l["operacion_id"]]
        v = w.vehiculos[ot["vehiculo_id"]]
        if v["combustible"] not in op["combustibles"]:
            errors["operacion_incompatible_combustible"].append((l["ot_id"], l["operacion_id"], v["combustible"]))
    for ot_id in w.changed.get("orden_trabajo", ()):
        ot = w.ots[ot_id]
        if ot["asesor_id"] and (ot["asesor_id"], ot["fecha_apertura"].date()) not in fichados:
            errors["asesor_sin_fichaje"].append(ot_id)
        if ot["cita_id"]:
            cita = w.citas[ot["cita_id"]]
            if cita["vehiculo_id"] != ot["vehiculo_id"] or cita["taller_id"] != ot["taller_id"]:
                errors["ot_no_cuadra_con_cita"].append(ot_id)

    # 2. Facturas: total = base + IVA; líneas suman la base; cobros no superan el total
    lineas = defaultdict(float)
    for l in w.out.get("factura_linea", []):
        lineas[l["factura_id"]] += l["base_imponible"]
    for f in w.out.get("factura", []):
        if abs(f["base_imponible"] - round(lineas[f["factura_id"]], 2)) > 0.02:
            errors["factura_base_no_suma_lineas"].append(f["factura_id"])
        if abs(f["total"] - round(f["base_imponible"] * (1 + IVA), 2)) > 0.02:
            errors["factura_total_mal"].append(f["factura_id"])
        ot = w.ots[f["ot_id"]]
        if f["fecha_factura"] < ot["fecha_entrega"].date():
            errors["factura_antes_de_entrega"].append(f["factura_id"])
    cobrado = getattr(w, "_cobrado", defaultdict(float))
    for c in w.out.get("cobro", []):
        cobrado[c["factura_id"]] += c["importe"]
    w._cobrado = cobrado
    for fid, imp in cobrado.items():
        if imp - w.facturas[fid]["total"] > 0.05:
            errors["cobro_supera_total"].append(fid)

    # 3. Stock nunca negativo
    for sku, p in w.piezas.items():
        for t, q in p["stock"].items():
            if q < 0:
                errors["stock_negativo"].append((sku, t, q))

    # 4. Citas: el cliente es titular del vehículo al pedirla
    for r in w.out.get("cita", []):
        if r["event_type"] == "solicitada" and r["_vehiculo_id"] not in w.clientes[r["_cliente_id"]]["vehiculos"] \
                and w.vehiculos[r["_vehiculo_id"]]["titular"] != r["_cliente_id"]:
            errors["cita_vehiculo_no_titular"].append(r["cita_id"])

    # 5. Telemetría: odómetro no decreciente por dispositivo
    last = getattr(w, "_odo", {})
    for r in sorted(w.out.get("lectura_telemetria", []), key=lambda x: (x["device_id"], x["ts"])):
        if r["odometro_km"] + 0.05 < last.get(r["device_id"], 0):
            errors["odometro_decreciente"].append(r["device_id"])
        last[r["device_id"]] = r["odometro_km"]
    w._odo = last

    # 6. Movimientos de salida de OT = líneas de pieza (o la pieza sigue pendiente de recibir)
    mov = getattr(w, "_mov_ot", defaultdict(int))
    for m in w.out.get("movimiento_stock", []):
        if m["ot_id"]:
            mov[(m["ot_id"], m["ot_linea"])] -= m["cantidad"]
    w._mov_ot = mov
    for l in w.out.get("orden_trabajo_linea", []):
        if l["tipo_linea"] == "pieza":
            ot = w.ots[l["ot_id"]]
            got = mov.get((l["ot_id"], l["linea"]), 0)
            if got != l["cantidad"] and (l["sku"], l["linea"]) not in ot["waiting"]:
                errors["consumo_no_cuadra_con_linea"].append((l["ot_id"], l["linea"], got, l["cantidad"]))

    # 7. Empleados: no trabajan fuera de su periodo de alta
    for f in w.out.get("fichaje", []):
        e = w.empleados[f["empleado_id"]]
        if f["fecha"] < e["fecha_alta"] or (e["fecha_baja"] and f["fecha"] >= e["fecha_baja"]):
            errors["fichaje_fuera_de_alta"].append(f["empleado_id"])

    return {k: v[:10] for k, v in errors.items()} | {"_n_errors": sum(len(v) for v in errors.values())}
