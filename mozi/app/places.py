"""Mozik helye és a környékbeli burgerezők, pizzázók, streetfood helyek (OpenStreetMap / Overpass API)."""
import json
import math
import os
import time
import urllib.parse
import urllib.request

from cinemacity import norm

OVERPASS = os.environ.get("MOZI_OVERPASS", "https://overpass-api.de/api/interpreter")
RADIUS = int(os.environ.get("MOZI_FOOD_RADIUS", "1000"))
UA = "Mozi-szavazo/1.0 (+https://mozi.it-varazslo.pro)"

# kulcs, a Cinema City mozinévben keresett szó, megjelenített név, cím, koordináta, legközelebbi metró
CINEMAS = [
    {"key": "allee", "match": "allee", "name": "Allee", "addr": "XI., Október huszonharmadika u. 8–10.",
     "lat": 47.4752, "lon": 19.0490, "metro": "M4 Újbuda-központ"},
    {"key": "arena", "match": "arena", "name": "Aréna", "addr": "VIII., Kerepesi út 9.",
     "lat": 47.4990, "lon": 19.0905, "metro": "M2/M4 Keleti pályaudvar"},
    {"key": "westend", "match": "westend", "name": "Westend", "addr": "VI., Váci út 1–3.",
     "lat": 47.5128, "lon": 19.0593, "metro": "M3 Nyugati pályaudvar"},
    {"key": "mammut", "match": "mammut", "name": "Mammut", "addr": "II., Lövőház u. 2–6.",
     "lat": 47.5085, "lon": 19.0255, "metro": "M2 Széll Kálmán tér"},
    {"key": "etele", "match": "etele", "name": "Etele", "addr": "XI., Hadak útja 1. (Etele Pláza)",
     "lat": 47.4637, "lon": 19.0222, "metro": "M4 Kelenföld vasútállomás"},
    {"key": "dunaplaza", "match": "duna", "name": "Duna Pláza", "addr": "XIII., Váci út 178.",
     "lat": 47.5466, "lon": 19.0712, "metro": "M3 Gyöngyösi utca"},
]


def cinema_for(cinema_name: str):
    n = norm(cinema_name)
    return next((c for c in CINEMAS if c["match"] in n), None)


def dist_m(lat1, lon1, lat2, lon2) -> int:
    r = 6371000
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    return int(2 * r * math.asin(math.sqrt(a)))


def kind_of(tags: dict):
    cuisine = norm(tags.get("cuisine", ""))
    name = norm(tags.get("name", ""))
    if "pizza" in cuisine or "pizz" in name:
        return "pizza"
    if "burger" in cuisine or "burger" in name:
        return "burger"
    if tags.get("amenity") == "fast_food" or any(x in cuisine for x in
                                                ("kebab", "hot_dog", "street", "sandwich", "gyros", "lang", "taco", "noodle")):
        return "streetfood"
    return None


def _query(c) -> str:
    a = f"(around:{RADIUS},{c['lat']},{c['lon']})"
    return (f'[out:json][timeout:40];('
            f'nwr{a}["amenity"="fast_food"];'
            f'nwr{a}["amenity"="restaurant"]["cuisine"~"pizza|burger|kebab|street",i];'
            f'nwr{a}["amenity"="restaurant"]["name"~"pizz|burger",i];'
            f');out center tags;')


def fetch_cinema(c, per_kind: int = 6):
    data = urllib.parse.urlencode({"data": _query(c)}).encode()
    req = urllib.request.Request(OVERPASS, data=data, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60) as r:
        elements = json.load(r)["elements"]
    seen, out = set(), []
    for e in elements:
        tags = e.get("tags", {})
        name = tags.get("name")
        kind = kind_of(tags)
        lat = e.get("lat") or (e.get("center") or {}).get("lat")
        lon = e.get("lon") or (e.get("center") or {}).get("lon")
        if not name or not kind or lat is None:
            continue
        if (norm(name), kind) in seen:
            continue
        seen.add((norm(name), kind))
        out.append({"name": name, "kind": kind, "dist": dist_m(c["lat"], c["lon"], lat, lon),
                    "lat": round(lat, 6), "lon": round(lon, 6),
                    "hours": tags.get("opening_hours", "")[:80]})
    out.sort(key=lambda p: p["dist"])
    result = []
    for kind in ("burger", "pizza", "streetfood"):
        result += [p for p in out if p["kind"] == kind][:per_kind]
    return result


def fetch_all(pause: float = 2.0) -> dict:
    res = {}
    for c in CINEMAS:
        try:
            res[c["key"]] = fetch_cinema(c)
        except Exception:
            res[c["key"]] = None  # marad a régi
        time.sleep(pause)
    return res
