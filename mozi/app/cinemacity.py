"""Cinema City (HU) műsor letöltése a nyilvános quickbook API-ból.

Csak a figyelt filmeket, a figyelt mozikat (alapból Allee és Aréna, VIP-pel együtt)
és alapból csak a magyar szinkronos vetítéseket adja vissza.
"""
import json
import os
import re
import time
import unicodedata
import urllib.request
from datetime import date, timedelta

BASE = "https://www.cinemacity.hu/hu/data-api-service/v1/quickbook/10102"
UA = "Mozi-szavazo/1.0 (+https://mozi.it-varazslo.pro)"
CINEMA_FILTER = os.environ.get(
    "MOZI_CINEMAS", "allee|arena|westend|mammut|duna ?plaza")
# "dub": szinkronos (Robert: a Bosszúállókat szinkronosan), "sub": eredeti hang + felirat, "all": mind
LANG = os.environ.get("MOZI_LANG", "dub")
DAYS_AHEAD = int(os.environ.get("MOZI_DAYS_AHEAD", "45"))


def norm(s: str) -> str:
    """Kisbetűs, ékezet nélküli változat az összehasonlításhoz."""
    return "".join(c for c in unicodedata.normalize("NFKD", s or "").lower() if not unicodedata.combining(c))


# film kulcs -> a filmcímre illesztett feltétel (ékezet nélkül)
FILMS = {
    "dune": lambda n: ("dune" in n) and ("harmadik" in n or "part three" in n or re.search(r"\b3\b", n)),
    "doom": lambda n: ("bosszuallok" in n and "doom" in n) or "doomsday" in n,
}


def film_key(name: str):
    n = norm(name)
    for key, match in FILMS.items():
        if match(n):
            return key
    return None


def _get(path: str):
    sep = "&" if "?" in path else "?"
    req = urllib.request.Request(f"{BASE}{path}{sep}attr=&lang=hu_HU",
                                 headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=25) as r:
        return json.load(r)["body"]


def tags_for(attrs, auditorium: str, cinema_name: str):
    a = {x.lower() for x in attrs}
    tags = []
    if any("vip" in x for x in a) or "vip" in norm(cinema_name) or "vip" in norm(auditorium):
        tags.append("VIP")
    for t, label in [("imax", "IMAX"), ("4dx", "4DX"), ("screenx", "ScreenX"), ("3d", "3D")]:
        if t in a or (t == "imax" and "imax" in norm(auditorium)):
            tags.append(label)
    return tags


def fetch(today: date | None = None, pause: float = 0.3):
    """Visszaadja a talált vetítéseket (dict lista). Hálózati hibánál kivételt dob."""
    today = today or date.today()
    until = (today + timedelta(days=DAYS_AHEAD)).isoformat()
    cin_re = re.compile(CINEMA_FILTER)
    cinemas = [c for c in _get(f"/cinemas/with-event/until/{until}")["cinemas"]
               if cin_re.search(norm(c.get("displayName", "")))]
    shows = []
    for c in cinemas:
        cid, cname = str(c["id"]), c.get("displayName", "")
        try:
            dates = _get(f"/dates/in-cinema/{cid}/until/{until}")["dates"]
        except Exception:
            dates = [(today + timedelta(days=i)).isoformat() for i in range(DAYS_AHEAD + 1)]
        for d in dates:
            d = d[:10]
            if d < today.isoformat():
                continue
            time.sleep(pause)
            body = _get(f"/film-events/in-cinema/{cid}/at-date/{d}")
            films = {f["id"]: f for f in body.get("films", [])}
            for e in body.get("events", []):
                f = films.get(e.get("filmId"))
                key = film_key(f["name"]) if f else None
                if not key:
                    continue
                attrs = e.get("attributeIds", []) or []
                dubbed = any(x.lower().startswith("dubbed") for x in attrs)
                if (LANG == "sub" and dubbed) or (LANG == "dub" and not dubbed):
                    continue
                dt = e.get("eventDateTime", "")  # pl. 2026-12-17T19:15:00
                aud = e.get("auditoriumTinyName") or e.get("auditorium") or ""
                shows.append({
                    "key": f"cc-{e['id']}",
                    "film": key,
                    "cinema_id": cid,
                    "cinema_name": cname,
                    "day": dt[:10] or d,
                    "time": dt[11:16],
                    "auditorium": aud,
                    "lang": "szinkronos" if dubbed else "feliratos",
                    "tags": tags_for(attrs, aud, cname),
                    "link": e.get("bookingLink") or "",
                    "sold_out": bool(e.get("soldOut")),
                })
    return shows
