#!/usr/bin/env python3
"""
Generador de datos simulados — red de talleres mecánicos (v2).

Simula un "mundo verdadero" (talleres, plantilla, clientes, vehículos, citas,
órdenes de trabajo, stock, compras, facturas, telemetría) que avanza día a
día, y en cada ciclo cada uno de los 8 sistemas origen publica SU vista de
ese mundo, con sus ids, formatos y errores:

  crm  CRM del taller           -> Postgres / dump CSV     (out/db/crm/...)
  dms  Gestión de taller (OTs)  -> Postgres / dump CSV     (out/db/dms/...)
  app  App de citas             -> Kafka / JSONL           (out/stream/app/...)
  tel  Telemática OBD           -> Kafka / JSONL           (out/stream/tel/...)
  inv  Recambios y compras      -> API JSON paginada       (out/api/inv/...)
  erp  ERP / facturación        -> CSV en SFTP (; latin-1) (out/sftp/erp/in/...)
  hr   RRHH y turnos            -> CSV en SFTP             (out/sftp/hr/in/...)
  ref  Maestro corporativo      -> CSV en SFTP, full       (out/sftp/ref/in/...)

Uso:
    python simulator.py run --cycles 4                 # 4 semanas, todo a fichero
    python simulator.py run --cycles 1 --outage dms    # el DMS no entrega este ciclo
    python simulator.py catalog                        # exporta el catálogo (semilla de CONTROL_ENTITY)
    python simulator.py reset                          # borra estado y salida

Cada ciclo añade a out/ground_truth.jsonl los casos provocados y lo que tu
pipeline debería observar, y a out/validation.jsonl el resultado de las
comprobaciones de coherencia del mundo (deben dar 0 errores).
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import pickle
import random
import shutil
import sys
import time
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from generator import sinks  # noqa: E402
from generator.catalog import ENTITIES, entity_rows  # noqa: E402
from generator.publish import Publisher  # noqa: E402
from generator.validate import validate_cycle  # noqa: E402
from generator.world import World  # noqa: E402

DEFAULT_OUT = "out"


@dataclass
class CycleConfig:
    # casos de identidad de cliente (heredados de la v1)
    n_new_both: int = 2
    n_new_crm_only: int = 2
    n_new_app_only: int = 2
    n_name_correction: int = 3
    n_email_change: int = 2
    n_type0_violation: int = 1
    n_status_change: int = 2
    n_type0_vehiculo: int = 1
    # comportamiento del mundo
    churn_factor: float = 1.0
    failure_factor: float = 1.0
    p_soft_delete: float = 0.05
    # suciedad al publicar
    p_late_event: float = 0.05
    p_duplicate_event: float = 0.01
    p_km_typo: float = 0.005
    p_bad_nif: float = 0.01
    p_total_mismatch: float = 0.01
    p_orphan_factura: float = 0.01
    p_fichaje_sin_salida: float = 0.01
    p_sensor_zero: float = 0.0005
    p_empty_file: float = 0.05
    outages_this_cycle: list = field(default_factory=list)


def make_batch_id(dt: datetime) -> str:
    return f"b_{dt.strftime('%Y%m%d_%H%M')}"


def state_path(out_dir):
    return os.path.join(out_dir, "state.pkl")


def load_world(args) -> World:
    p = state_path(args.out_dir)
    if os.path.exists(p):
        with open(p, "rb") as f:
            return pickle.load(f)
    print(f"Creando mundo inicial (seed={args.seed}, scale={args.scale}, talleres={args.talleres})...")
    return World(seed=args.seed, start=args.start_date.date(), scale=args.scale, n_talleres=args.talleres)


def parse_outages(specs, run_index):
    out = []
    for s in specs or []:
        sys_, _, cyc = s.partition(":")
        if not cyc or int(cyc) == run_index:
            out.append(sys_)
    return out


def cmd_run(args):
    w = load_world(args)
    keys = {t: k for t, _, _, _, k, *_ in ENTITIES}
    system_of = {t: s for t, s, *_ in ENTITIES}
    for i in range(1, args.cycles + 1):
        t0 = time.time()
        cycle = w.cycle + 1
        batch_dt = args.start_date + timedelta(days=args.days_per_cycle * (cycle - 1))
        batch_id = make_batch_id(batch_dt)
        days = [(batch_dt - timedelta(days=args.days_per_cycle - k)).date() for k in range(args.days_per_cycle)]
        outages = parse_outages(args.outage, i) + (["crm"] if args.crm_outage else [])
        cfg = CycleConfig(**{k: getattr(args, k) for k in CycleConfig.__dataclass_fields__ if hasattr(args, k)},
                          outages_this_cycle=outages)

        w.run_cycle(cfg, days)
        validation = validate_cycle(w)
        tables = Publisher(w, cfg, batch_dt).publish()

        rng = random.Random(w.seed * 17 + w.cycle)
        empty = None
        if rng.random() < cfg.p_empty_file:
            cand = [t for t in ("cobro", "fichaje", "factura_proveedor") if tables.get(t)]
            if cand:
                empty = rng.choice(cand)
                w.carry[empty].extend(w.out[empty])
                w.gt.append(dict(type="fichero_vacio", table=empty,
                                 expect="el fichero llega solo con cabecera: min_rows bloquea la entidad; "
                                        "los datos llegan en el ciclo siguiente"))

        print(f"--- ciclo {w.cycle}  batch_id={batch_id}  días {days[0]}..{days[-1]}"
              f"{'  caída: ' + ','.join(outages) if outages else ''} ---")
        for table, rows in tables.items():
            system = system_of[table]
            if table == empty:
                sep = ";" if system == "erp" else ","
                path = os.path.join(args.out_dir, "sftp", system, "in", f"{table}_{batch_id}.csv")
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(path, "w", encoding="utf-8") as f:  # solo cabecera
                    f.write(sep.join(rows[0].keys()) + "\n")
                print(f"  {system}.{table:<22} {0:>7} filas  -> {path} (VACÍO)")
                continue
            dest = sinks.write_table(args, system, table, batch_id, rows, keys[table])
            if args.verbose or rows:
                print(f"  {system}.{table:<22} {len(rows):>7} filas  -> {dest}")
        sinks.append_ground_truth(args.out_dir, w.cycle, batch_id, w.gt)
        with open(os.path.join(args.out_dir, "validation.jsonl"), "a", encoding="utf-8") as f:
            f.write(json.dumps(dict(cycle=w.cycle, batch_id=batch_id, **validation), default=str) + "\n")
        gt_types = Counter(e["type"] for e in w.gt)
        print(f"  validación: {validation['_n_errors']} errores de coherencia"
              f"{'  ' + json.dumps({k: v for k, v in validation.items() if k != '_n_errors'}, default=str)[:400] if validation['_n_errors'] else ''}")
        print(f"  ground truth: {dict(gt_types)}")
        print(f"  ({time.time() - t0:.1f}s)")
        os.makedirs(args.out_dir, exist_ok=True)
        with open(state_path(args.out_dir) + ".tmp", "wb") as f:
            pickle.dump(w, f)
        os.replace(state_path(args.out_dir) + ".tmp", state_path(args.out_dir))
    print(f"\nEstado en {state_path(args.out_dir)}: ciclo {w.cycle}, {len(w.clientes)} clientes, "
          f"{len(w.vehiculos)} vehículos, {len(w.ots)} OTs.")


def cmd_catalog(args):
    os.makedirs("catalog", exist_ok=True)
    rows = list(entity_rows())
    with open("catalog/control_entity_seed.csv", "w", newline="", encoding="utf-8") as f:
        wr = csv.DictWriter(f, fieldnames=list(rows[0]))
        wr.writeheader()
        wr.writerows(rows)
    print(f"catalog/control_entity_seed.csv: {len(rows)} entidades")


def cmd_reset(args):
    if os.path.isdir(args.out_dir):
        shutil.rmtree(args.out_dir)
        print(f"Borrado {args.out_dir}/")
    else:
        print("No había nada que borrar.")


def build_parser():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="command", required=True)

    r = sub.add_parser("run", help="Ejecuta N ciclos de simulación")
    r.add_argument("--cycles", type=int, default=1)
    r.add_argument("--out-dir", default=DEFAULT_OUT)
    r.add_argument("--seed", type=int, default=42, help="Solo al crear el mundo")
    r.add_argument("--scale", type=float, default=1.0, help="Multiplica clientes, plantilla y stock (solo al crear)")
    r.add_argument("--talleres", type=int, default=3, help="Número de talleres, 1-5 (solo al crear)")
    r.add_argument("--start-date", type=datetime.fromisoformat, default=datetime(2026, 6, 25, 6, 0))
    r.add_argument("--days-per-cycle", type=int, default=7)
    r.add_argument("--verbose", action="store_true")

    r.add_argument("--sink", choices=["csv", "live"], default="csv",
                   help="csv: todo a fichero. live: crm/dms a Postgres, app/tel a Kafka (api y sftp siempre fichero)")
    r.add_argument("--postgres-dsn", default=os.environ.get("SIM_POSTGRES_DSN", ""))
    r.add_argument("--kafka-bootstrap", default=os.environ.get("SIM_KAFKA_BOOTSTRAP", "localhost:9092"))

    r.add_argument("--outage", action="append", metavar="SISTEMA[:N]",
                   help="Caída de un origen (crm, dms, app, tel, inv, erp, hr, ref) en el ciclo N de esta ejecución "
                        "(sin N: en todos). Repetible.")
    r.add_argument("--crm-outage", action="store_true", help="Atajo de --outage crm (compatibilidad v1)")
    for name, default in CycleConfig.__dataclass_fields__.items():
        if name == "outages_this_cycle":
            continue
        typ = type(default.default)
        r.add_argument("--" + name.replace("_", "-"), type=typ, default=default.default)
    r.set_defaults(func=cmd_run)

    c = sub.add_parser("catalog", help="Exporta el catálogo de entidades (semilla de CONTROL_ENTITY)")
    c.set_defaults(func=cmd_catalog)

    z = sub.add_parser("reset", help="Borra el estado y toda la salida")
    z.add_argument("--out-dir", default=DEFAULT_OUT)
    z.set_defaults(func=cmd_reset)
    return p


def main():
    args = build_parser().parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
