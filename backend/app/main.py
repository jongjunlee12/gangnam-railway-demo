import json
import os
import urllib.parse
import urllib.request
from contextlib import contextmanager
from typing import Any

import psycopg
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from psycopg.rows import dict_row


DATABASE_URL = os.environ.get("DATABASE_URL")
MAPBOX_TOKEN = os.environ.get("MAPBOX_TOKEN", "")
MAX_FEATURES = int(os.environ.get("MAX_FEATURES", "8000"))

if not DATABASE_URL:
    raise RuntimeError("DATABASE_URL environment variable is required")

app = FastAPI(title="Gangnam Location Dashboard API")

origins = [
    o.strip()
    for o in os.environ.get("ALLOWED_ORIGINS", "*").split(",")
    if o.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)


@contextmanager
def db():
    with psycopg.connect(DATABASE_URL) as conn:
        yield conn


def feature_collection(rows: list[dict[str, Any]]) -> dict[str, Any]:
    features = []
    for row in rows:
        props = row.get("properties") or {}
        if isinstance(props, str):
            props = json.loads(props)
        geom = row["geometry"]
        if isinstance(geom, str):
            geom = json.loads(geom)
        features.append({"type": "Feature", "geometry": geom, "properties": props})
    return {"type": "FeatureCollection", "features": features}


def polygon_sql_geometry(payload: dict[str, Any]) -> str:
    geometry = payload.get("geometry")
    if not geometry and payload.get("type") == "Feature":
        geometry = payload.get("geometry")
    if not geometry:
        raise HTTPException(status_code=400, detail="GeoJSON geometry is required")
    if geometry.get("type") not in {"Polygon", "MultiPolygon"}:
        raise HTTPException(status_code=400, detail="Only Polygon/MultiPolygon is supported")
    return json.dumps(geometry, ensure_ascii=False)


@app.get("/health")
def health() -> dict[str, Any]:
    with db() as conn:
        with conn.cursor() as cur:
            cur.execute("select 1")
            cur.fetchone()
    return {"ok": True}


@app.get("/api/stores/near")
def stores_near(
    lng: float = Query(..., ge=126.8, le=127.3),
    lat: float = Query(..., ge=37.3, le=37.8),
    radius: int = Query(500, ge=50, le=3000),
) -> dict[str, Any]:
    sql = """
        select
          properties,
          ST_AsGeoJSON(geom)::text as geometry
        from stores
        where ST_DWithin(
          geom::geography,
          ST_SetSRID(ST_MakePoint(%s, %s), 4326)::geography,
          %s
        )
        limit %s
    """
    with db() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(sql, (lng, lat, radius, MAX_FEATURES))
            rows = cur.fetchall()
    fc = feature_collection(rows)
    return {"features": fc, "summary": summarize_store_features(fc["features"])}


@app.post("/api/stores/in-polygon")
async def stores_in_polygon(request: Request) -> dict[str, Any]:
    body = await request.json()
    geom = polygon_sql_geometry(body)
    sql = """
        with poly as (
          select ST_SetSRID(ST_GeomFromGeoJSON(%s), 4326) as geom
        )
        select s.properties, ST_AsGeoJSON(s.geom)::text as geometry
        from stores s, poly
        where ST_Contains(poly.geom, s.geom)
        limit %s
    """
    with db() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(sql, (geom, MAX_FEATURES))
            rows = cur.fetchall()
    fc = feature_collection(rows)
    return {"features": fc, "summary": summarize_store_features(fc["features"])}


@app.post("/api/buildings/in-polygon")
async def buildings_in_polygon(request: Request) -> dict[str, Any]:
    body = await request.json()
    geom = polygon_sql_geometry(body)
    sql = """
        with poly as (
          select ST_SetSRID(ST_GeomFromGeoJSON(%s), 4326) as geom
        )
        select b.properties, ST_AsGeoJSON(b.geom)::text as geometry
        from buildings b, poly
        where ST_Intersects(b.geom, poly.geom)
          and ST_Contains(poly.geom, ST_PointOnSurface(b.geom))
        limit %s
    """
    with db() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(sql, (geom, MAX_FEATURES))
            rows = cur.fetchall()
    return feature_collection(rows)


@app.get("/api/buildings/bbox")
def buildings_bbox(
    min_lng: float,
    min_lat: float,
    max_lng: float,
    max_lat: float,
) -> dict[str, Any]:
    sql = """
        select properties, ST_AsGeoJSON(geom)::text as geometry
        from buildings
        where geom && ST_MakeEnvelope(%s, %s, %s, %s, 4326)
        limit %s
    """
    with db() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(sql, (min_lng, min_lat, max_lng, max_lat, MAX_FEATURES))
            rows = cur.fetchall()
    return feature_collection(rows)


@app.get("/api/bus/all")
def bus_all() -> list[dict[str, Any]]:
    sql = """
        select stop_id, stop_name, lng, lat, board_on as "on", board_off as "off", total
        from bus_stops
        order by total desc nulls last
    """
    with db() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(sql)
            return cur.fetchall()


@app.get("/api/candidate/raw")
def candidate_raw(
    lng: float = Query(..., ge=126.8, le=127.3),
    lat: float = Query(..., ge=37.3, le=37.8),
    radius: int = Query(500, ge=50, le=3000),
) -> dict[str, Any]:
    stores_sql = """
        select coalesce(properties->>'cat1', '기타') as cat1, count(*)::int as n
        from stores
        where ST_DWithin(
          geom::geography,
          ST_SetSRID(ST_MakePoint(%s, %s), 4326)::geography,
          %s
        )
        group by 1
    """
    bus_sql = """
        select count(*)::int as stops, coalesce(sum(total), 0)::bigint as total
        from bus_stops
        where ST_DWithin(
          geom::geography,
          ST_SetSRID(ST_MakePoint(%s, %s), 4326)::geography,
          %s
        )
    """
    with db() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(stores_sql, (lng, lat, radius))
            cat_rows = cur.fetchall()
            cur.execute(bus_sql, (lng, lat, radius))
            bus = cur.fetchone()
    counts = {r["cat1"]: r["n"] for r in cat_rows}
    total = sum(counts.values())
    entropy = 0.0
    for n in counts.values():
        if total:
            p = n / total
            entropy -= p * __import__("math").log2(p)
    return {
        "stores_count": total,
        "cat_counts": counts,
        "vitality": entropy,
        "bus_stops": bus["stops"],
        "bus_board": int(bus["total"]),
    }


@app.get("/api/isochrone")
def isochrone(
    profile: str = Query("walking", pattern="^(walking|cycling|driving)$"),
    lng: float = Query(..., ge=126.8, le=127.3),
    lat: float = Query(..., ge=37.3, le=37.8),
    minutes: str = Query("5,10,15"),
) -> dict[str, Any]:
    if not MAPBOX_TOKEN:
        raise HTTPException(status_code=503, detail="MAPBOX_TOKEN is not configured")
    raw_minutes = [m.strip() for m in minutes.split(",") if m.strip()]
    if not raw_minutes or len(raw_minutes) > 4:
        raise HTTPException(status_code=400, detail="minutes must contain 1 to 4 values")
    try:
        minute_values = [int(m) for m in raw_minutes]
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="minutes must be integers") from exc
    if any(m < 1 or m > 60 for m in minute_values):
        raise HTTPException(status_code=400, detail="minutes must be between 1 and 60")

    params = urllib.parse.urlencode(
        {
            "contours_minutes": ",".join(str(m) for m in minute_values),
            "polygons": "true",
            "access_token": MAPBOX_TOKEN,
        }
    )
    url = f"https://api.mapbox.com/isochrone/v1/mapbox/{profile}/{lng},{lat}?{params}"
    try:
        with urllib.request.urlopen(url, timeout=20) as response:
            return json.loads(response.read().decode("utf-8"))
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Mapbox isochrone failed: {exc}") from exc


def summarize_store_features(features: list[dict[str, Any]]) -> dict[str, Any]:
    counts: dict[str, int] = {}
    for feature in features:
        cat = (feature.get("properties") or {}).get("cat1") or "기타"
        counts[cat] = counts.get(cat, 0) + 1
    return {"total": len(features), "cat_counts": counts}
