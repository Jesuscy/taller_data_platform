"""
Destinos: cómo deja cada tipo de origen sus datos para que bronze los lea.

  db     -> Postgres real (sink live) o dump CSV por tabla y batch
            out/db/<sistema>/<tabla>/<tabla>_<batch>.csv
  stream -> Kafka real (sink live, topic <sistema>.<tabla>) o JSONL
            out/stream/<sistema>/<tabla>/<tabla>_<batch>.jsonl
  api    -> páginas JSON con cursor, como las devolvería la API
            out/api/<sistema>/<tabla>/batch=<batch>/page_0001.json
  sftp   -> CSV en el buzón de entrada del SFTP (con el separador y la
            codificación de cada sistema)
            out/sftp/<sistema>/in/<tabla>_<batch>.csv
"""
from __future__ import annotations

import csv
import hashlib
import json
import os

from .catalog import SYSTEMS


def _fields(rows):
    seen = {}
    for r in rows:
        for k in r:
            seen.setdefault(k, None)
    return list(seen)


def _cell(v):
    if v is None:
        return ""
    if isinstance(v, (list, dict)):
        return json.dumps(v, ensure_ascii=False)
    if isinstance(v, bool):
        return "1" if v else "0"
    return v


def write_csv(path, rows, sep=",", encoding="utf-8"):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fields = _fields(rows)
    with open(path, "w", newline="", encoding=encoding, errors="replace") as f:
        w = csv.writer(f, delimiter=sep)
        w.writerow(fields)
        for r in rows:
            w.writerow([_cell(r.get(k)) for k in fields])
    return path


def write_jsonl(path, rows):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False, default=str) + "\n")
    return path


def write_api_pages(dir_, table, batch_id, rows, page_size=200):
    """Simula la respuesta paginada de la API: cada página trae next_cursor hasta la última."""
    os.makedirs(dir_, exist_ok=True)
    pages = [rows[i:i + page_size] for i in range(0, len(rows), page_size)] or [[]]
    paths = []
    for i, data in enumerate(pages, start=1):
        last = i == len(pages)
        cursor = None if last else hashlib.sha1(f"{table}:{batch_id}:{i}".encode()).hexdigest()[:16]
        body = dict(endpoint=f"/v1/{table}", page=i, page_size=page_size, count=len(data),
                    next_cursor=cursor, data=data)
        p = os.path.join(dir_, f"page_{i:04d}.json")
        with open(p, "w", encoding="utf-8") as f:
            json.dump(body, f, ensure_ascii=False, indent=1, default=str)
        paths.append(p)
    return paths


# ---------------------------------------------------------------- live --
def write_postgres(dsn, system, table, rows, key_columns):
    import psycopg2  # import perezoso: solo con --sink live

    if not rows:
        return
    fields = _fields(rows)
    cols = ", ".join(f'"{c}" TEXT' for c in fields)
    pk = ", ".join(f'"{k}"' for k in key_columns)
    upd = ", ".join(f'"{c}" = EXCLUDED."{c}"' for c in fields if c not in key_columns)
    with psycopg2.connect(dsn) as conn, conn.cursor() as cur:
        cur.execute(f'CREATE SCHEMA IF NOT EXISTS {system}')
        cur.execute(f'CREATE TABLE IF NOT EXISTS {system}.{table} ({cols}, PRIMARY KEY ({pk}))')
        for c in fields:
            cur.execute(f'ALTER TABLE {system}.{table} ADD COLUMN IF NOT EXISTS "{c}" TEXT')
        sql = (f'INSERT INTO {system}.{table} ({", ".join(chr(34) + c + chr(34) for c in fields)}) '
               f'VALUES ({", ".join(["%s"] * len(fields))}) ON CONFLICT ({pk}) DO UPDATE SET {upd}')
        for r in rows:
            cur.execute(sql, [None if r.get(c) is None else str(_cell(r.get(c))) for c in fields])
        conn.commit()


def write_kafka(bootstrap, topic, rows, key_field):
    from kafka import KafkaProducer  # import perezoso

    prod = KafkaProducer(bootstrap_servers=bootstrap,
                         value_serializer=lambda v: json.dumps(v, ensure_ascii=False, default=str).encode("utf-8"),
                         key_serializer=lambda k: k.encode("utf-8") if k else None)
    for r in rows:
        prod.send(topic, key=str(r.get(key_field, "")), value=r)
    prod.flush()
    prod.close()


# ------------------------------------------------------------- dispatcher --
def write_table(args, system, table, batch_id, rows, key_columns):
    kind = SYSTEMS[system]["kind"]
    out = args.out_dir
    if kind == "db":
        if args.sink == "live":
            write_postgres(args.postgres_dsn, system, table, rows, key_columns)
            return f"postgres {system}.{table}"
        if not rows:
            return None
        return write_csv(os.path.join(out, "db", system, table, f"{table}_{batch_id}.csv"), rows)
    if kind == "stream":
        if args.sink == "live":
            write_kafka(args.kafka_bootstrap, f"{system}.{table}", rows, key_columns[0])
            return f"kafka {system}.{table}"
        if not rows:
            return None
        return write_jsonl(os.path.join(out, "stream", system, table, f"{table}_{batch_id}.jsonl"), rows)
    if kind == "api":
        paths = write_api_pages(os.path.join(out, "api", system, table, f"batch={batch_id}"), table, batch_id, rows)
        return f"{os.path.dirname(paths[0])} ({len(paths)} pág.)"
    if kind == "sftp":
        s = SYSTEMS[system]
        # el SFTP deja fichero aunque esté vacío (solo cabecera): bronze debe aplicar min_rows
        if not rows:
            return None
        return write_csv(os.path.join(out, "sftp", system, "in", f"{table}_{batch_id}.csv"), rows,
                         sep=s.get("sep", ","), encoding=s.get("encoding", "utf-8"))
    raise ValueError(kind)


def append_ground_truth(out_dir, cycle, batch_id, events):
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, "ground_truth.jsonl")
    with open(path, "a", encoding="utf-8") as f:
        for ev in events:
            f.write(json.dumps({"cycle": cycle, "batch_id": batch_id, **ev}, ensure_ascii=False, default=str) + "\n")
    return path
