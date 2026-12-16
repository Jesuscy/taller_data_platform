"""
Catálogo de entidades bronze: una entrada por tabla que publica algún origen.

Es la fuente de verdad del simulador (qué se escribe, dónde y con qué clave)
y, a la vez, la semilla de CONTROL_ENTITY de la plataforma: el comando
`python simulator.py catalog` lo exporta a catalog/control_entity_seed.csv.

source_kind -> cómo lo escribe el simulador (y qué rama de bronze lo leerá):
  db      Postgres / dump CSV      -> source_type DB,     incremental_watermark
  stream  Kafka / JSONL            -> source_type STREAM, por offset / fichero
  api     páginas JSON con cursor  -> source_type API,    incremental por cursor
  sftp    ficheros CSV en /in      -> source_type SFTP,   por ficheros (processed/)
"""
from __future__ import annotations

SYSTEMS = {
    "crm": dict(name="CRM del taller", kind="db"),
    "app": dict(name="App de citas", kind="stream"),
    "dms": dict(name="Gestión de taller (órdenes de trabajo)", kind="db"),
    "erp": dict(name="ERP / facturación", kind="sftp", sep=";", encoding="latin-1"),
    "inv": dict(name="Recambios y compras (SaaS)", kind="api"),
    "hr": dict(name="RRHH y turnos", kind="sftp", sep=",", encoding="utf-8"),
    "tel": dict(name="Telemática de vehículos", kind="stream"),
    "ref": dict(name="Maestro corporativo", kind="sftp", sep=",", encoding="utf-8"),
}

# table, system, role, silver_entity, key_columns, load_type, watermark_column, load_level, fks
ENTITIES = [
    ("taller", "ref", "master", "taller", ["taller_id"], "full", None, 0, {}),
    ("modelo_vehiculo", "ref", "master", "modelo_vehiculo", ["modelo_id"], "full", None, 0, {}),
    ("catalogo_operacion", "ref", "master", "catalogo_operacion", ["operacion_id"], "full", None, 0, {}),
    ("codigo_dtc", "ref", "master", "codigo_dtc", ["dtc"], "full", None, 0, {"operacion_sugerida": "catalogo_operacion"}),
    ("cliente_crm", "crm", "master", "cliente", ["crm_id"], "incremental_watermark", "updated_at", 0, {"taller": "taller"}),
    ("cliente_app", "app", "master", "cliente", ["app_client_id", "event_ts"], "incremental_watermark", "event_ts", 0, {}),
    ("cliente_erp", "erp", "master", "cliente", ["nif"], "incremental_files", None, 0, {}),
    ("proveedor_inv", "inv", "master", "proveedor", ["supplier_id"], "incremental_watermark", "updated_at", 0, {}),
    ("proveedor_erp", "erp", "master", "proveedor", ["cif"], "incremental_files", None, 0, {}),
    ("vehiculo_crm", "crm", "master", "vehiculo", ["crm_vehiculo_id"], "incremental_watermark", "updated_at", 1,
     {"crm_id": "cliente", "modelo": "modelo_vehiculo"}),
    ("vehiculo_app", "app", "master", "vehiculo", ["app_vehicle_id", "event_ts"], "incremental_watermark", "event_ts", 1,
     {"app_client_id": "cliente"}),
    ("empleado", "hr", "master", "empleado", ["empleado_id"], "full", None, 1, {"centro": "taller"}),
    ("pieza", "inv", "master", "pieza", ["sku"], "incremental_watermark", "updated_at", 1, {"default_supplier_id": "proveedor"}),
    ("dispositivo", "tel", "master", "dispositivo", ["device_id", "event_ts"], "incremental_watermark", "event_ts", 2,
     {"vin": "vehiculo"}),
    ("cita", "app", "fact", "cita", ["appointment_id", "event_seq"], "incremental_watermark", "event_ts", None,
     {"app_client_id|crm_id": "cliente", "plate|app_vehicle_id": "vehiculo", "workshop_code": "taller",
      "requested_services": "catalogo_operacion"}),
    ("valoracion", "app", "fact", "valoracion", ["review_id"], "incremental_watermark", "created_at", None,
     {"appointment_id": "cita", "work_order_ref": "orden_trabajo", "app_client_id": "cliente"}),
    ("interaccion_crm", "crm", "fact", "interaccion", ["interaccion_id"], "incremental_watermark", "ts", None,
     {"crm_id": "cliente", "crm_vehiculo_id": "vehiculo", "empleado_id": "empleado", "ot_id": "orden_trabajo"}),
    ("orden_trabajo", "dms", "fact", "orden_trabajo", ["ot_id"], "incremental_watermark", "fecha_modificacion", None,
     {"crm_id": "cliente", "matricula|bastidor": "vehiculo", "taller": "taller", "asesor_id": "empleado", "cita_id": "cita"}),
    ("orden_trabajo_linea", "dms", "fact", "orden_trabajo_linea", ["ot_id", "linea"], "incremental_watermark",
     "fecha_modificacion", None, {"ot_id": "orden_trabajo", "cod_operacion": "catalogo_operacion", "sku": "pieza",
                                  "mecanico_id": "empleado"}),
    ("orden_trabajo_estado", "dms", "fact", "orden_trabajo_estado", ["ot_id", "ts"], "incremental_watermark", "ts", None,
     {"ot_id": "orden_trabajo", "empleado_id": "empleado"}),
    ("factura", "erp", "fact", "factura", ["num_factura"], "incremental_files", None, None,
     {"ot_ref": "orden_trabajo", "nif_cliente": "cliente", "cod_taller": "taller"}),
    ("factura_linea", "erp", "fact", "factura_linea", ["num_factura", "linea"], "incremental_files", None, None,
     {"num_factura": "factura", "cod_operacion": "catalogo_operacion", "sku": "pieza"}),
    ("cobro", "erp", "fact", "cobro", ["id_cobro"], "incremental_files", None, None, {"num_factura": "factura"}),
    ("factura_proveedor", "erp", "fact", "factura_proveedor", ["id_factura_prov"], "incremental_files", None, None,
     {"cif_proveedor": "proveedor", "pedido_ref": "pedido_compra", "cod_taller": "taller"}),
    ("pedido_compra", "inv", "fact", "pedido_compra", ["order_id"], "incremental_watermark", "updated_at", None,
     {"supplier_id": "proveedor", "workshop_id": "taller", "work_order_ref": "orden_trabajo"}),
    ("pedido_compra_linea", "inv", "fact", "pedido_compra_linea", ["order_id", "line"], "incremental_watermark",
     "created_at", None, {"order_id": "pedido_compra", "sku": "pieza"}),
    ("movimiento_stock", "inv", "fact", "movimiento_stock", ["movement_id"], "incremental_watermark", "ts", None,
     {"sku": "pieza", "workshop_id": "taller", "work_order_ref": "orden_trabajo", "order_ref": "pedido_compra"}),
    ("fichaje", "hr", "fact", "fichaje", ["empleado_id", "fecha"], "incremental_files", None, None,
     {"empleado_id": "empleado", "centro": "taller"}),
    ("ausencia", "hr", "fact", "ausencia", ["id_ausencia"], "incremental_files", None, None, {"empleado_id": "empleado"}),
    ("lectura_telemetria", "tel", "fact", "lectura_telemetria", ["device_id", "ts"], "incremental_watermark", "ts", None,
     {"device_id": "dispositivo"}),
    ("alerta_dtc", "tel", "fact", "alerta_dtc", ["alert_id"], "incremental_watermark", "ts", None,
     {"device_id": "dispositivo", "dtc": "codigo_dtc"}),
]


def entity_rows():
    for table, system, role, silver, keys, load_type, wm, level, fks in ENTITIES:
        kind = SYSTEMS[system]["kind"]
        yield dict(
            entity_id=f"{system}_{table}",
            source_system=system,
            source_type={"db": "DB", "stream": "STREAM", "api": "API", "sftp": "SFTP"}[kind],
            source_object=source_object(system, table),
            target_table=f"brz_{system}_{table}",
            load_type=load_type,
            watermark_column=wm or "",
            key_columns=",".join(keys),
            entity_role=role,
            feeds_entity=silver,
            load_level="" if level is None else level,
            fk_map=";".join(f"{k}->{v}" for k, v in fks.items()),
        )


def source_object(system: str, table: str) -> str:
    kind = SYSTEMS[system]["kind"]
    if kind == "db":
        return f"{system}.public.{table}"
    if kind == "stream":
        return f"topic:{system}.{table}"
    if kind == "api":
        return f"/v1/{table}?cursor={{watermark}}"
    return f"/sftp/{system}/in/{table}_*.csv"
