import json
import os
from pathlib import Path

import psycopg


DATABASE_URL = os.environ["DATABASE_URL"]
SOURCE_DIR = Path(os.environ.get("SOURCE_DATA_DIR", Path(__file__).resolve().parents[3]))
BATCH_SIZE = int(os.environ.get("BATCH_SIZE", "1000"))


def batches(items, size):
    batch = []
    for item in items:
        batch.append(item)
        if len(batch) >= size:
            yield batch
            batch = []
    if batch:
        yield batch


def load_geojson(path: Path):
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)["features"]


def reset_schema(conn):
    with conn.cursor() as cur:
        cur.execute("CREATE EXTENSION IF NOT EXISTS postgis")
        cur.execute("DROP TABLE IF EXISTS buildings")
        cur.execute("DROP TABLE IF EXISTS stores")
        cur.execute("DROP TABLE IF EXISTS bus_stops")
        cur.execute(
            """
            CREATE TABLE buildings (
              id bigserial PRIMARY KEY,
              properties jsonb NOT NULL,
              geom geometry(Geometry, 4326) NOT NULL
            )
            """
        )
        cur.execute(
            """
            CREATE TABLE stores (
              id bigserial PRIMARY KEY,
              properties jsonb NOT NULL,
              geom geometry(Point, 4326) NOT NULL
            )
            """
        )
        cur.execute(
            """
            CREATE TABLE bus_stops (
              id bigserial PRIMARY KEY,
              stop_id text,
              stop_name text,
              lng double precision NOT NULL,
              lat double precision NOT NULL,
              board_on bigint DEFAULT 0,
              board_off bigint DEFAULT 0,
              total bigint DEFAULT 0,
              routes jsonb,
              geom geometry(Point, 4326) NOT NULL
            )
            """
        )
    conn.commit()


def import_buildings(conn):
    path = SOURCE_DIR / "gangnam_buildings.geojson"
    features = load_geojson(path)
    sql = """
        INSERT INTO buildings (properties, geom)
        VALUES (%s::jsonb, ST_SetSRID(ST_GeomFromGeoJSON(%s), 4326))
    """
    with conn.cursor() as cur:
        for i, batch in enumerate(batches(features, BATCH_SIZE), start=1):
            rows = [
                (
                    json.dumps(f.get("properties") or {}, ensure_ascii=False),
                    json.dumps(f["geometry"], ensure_ascii=False),
                )
                for f in batch
                if f.get("geometry")
            ]
            cur.executemany(sql, rows)
            conn.commit()
            print(f"buildings batch {i}: +{len(rows)}")


def import_stores(conn):
    path = SOURCE_DIR / "gangnam_stores.geojson"
    features = load_geojson(path)
    sql = """
        INSERT INTO stores (properties, geom)
        VALUES (%s::jsonb, ST_SetSRID(ST_GeomFromGeoJSON(%s), 4326))
    """
    with conn.cursor() as cur:
        for i, batch in enumerate(batches(features, BATCH_SIZE), start=1):
            rows = [
                (
                    json.dumps(f.get("properties") or {}, ensure_ascii=False),
                    json.dumps(f["geometry"], ensure_ascii=False),
                )
                for f in batch
                if f.get("geometry", {}).get("type") == "Point"
            ]
            cur.executemany(sql, rows)
            conn.commit()
            print(f"stores batch {i}: +{len(rows)}")


def import_bus(conn):
    path = SOURCE_DIR / "gangnam_bus_with_coords.json"
    with path.open("r", encoding="utf-8") as f:
        rows = json.load(f)
    sql = """
        INSERT INTO bus_stops
          (stop_id, stop_name, lng, lat, board_on, board_off, total, routes, geom)
        VALUES
          (%s, %s, %s, %s, %s, %s, %s, %s::jsonb, ST_SetSRID(ST_MakePoint(%s, %s), 4326))
    """
    with conn.cursor() as cur:
        for i, batch in enumerate(batches(rows, BATCH_SIZE), start=1):
            values = [
                (
                    str(b.get("stop_id", "")),
                    b.get("stop_name", ""),
                    b["lng"],
                    b["lat"],
                    b.get("on", 0),
                    b.get("off", 0),
                    b.get("total", 0),
                    json.dumps(b.get("routes") or [], ensure_ascii=False),
                    b["lng"],
                    b["lat"],
                )
                for b in batch
                if b.get("lng") is not None and b.get("lat") is not None
            ]
            cur.executemany(sql, values)
            conn.commit()
            print(f"bus batch {i}: +{len(values)}")


def create_indexes(conn):
    with conn.cursor() as cur:
        cur.execute("CREATE INDEX idx_buildings_geom ON buildings USING gist (geom)")
        cur.execute("CREATE INDEX idx_stores_geom ON stores USING gist (geom)")
        cur.execute("CREATE INDEX idx_bus_geom ON bus_stops USING gist (geom)")
        cur.execute("ANALYZE buildings")
        cur.execute("ANALYZE stores")
        cur.execute("ANALYZE bus_stops")
    conn.commit()


def main():
    print(f"source data: {SOURCE_DIR}")
    with psycopg.connect(DATABASE_URL) as conn:
        reset_schema(conn)
        import_buildings(conn)
        import_stores(conn)
        import_bus(conn)
        create_indexes(conn)
    print("done")


if __name__ == "__main__":
    main()
