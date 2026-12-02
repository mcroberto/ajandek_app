"""Etele Cinema (Etele Pláza) műsora a nyilvános api.etelecinema.hu JSON API-ból."""
import json
import re
import os
import urllib.request
from datetime import date

from cinemacity import film_key, norm

API = "https://api.etelecinema.hu/api/v1/screenings?filters[screening_day_from]={day}"
UA = "Mozi-szavazo/1.0 (+https://mozi.it-varazslo.pro)"
LANG = os.environ.get("MOZI_LANG", "dub")  # lásd cinemacity.LANG
CINEMA_NAME = "Etele Cinema"
# Robert döntése szerint ezek az Etele prémium termek VIP-nek számítanak (üres = egyik sem)
VIP_SCREENS = os.environ.get("MOZI_ETELE_VIP", "relax|recliner")


def _title(movie: dict) -> str:
    tr = movie.get("translations") or []
    hu = next((t for t in tr if t.get("locale") == "hu"), tr[0] if tr else {})
    return hu.get("title") or movie.get("title") or ""


def parse(body: dict) -> list[dict]:
    shows = []
    data = body.get("data") or {}
    items = data.values() if isinstance(data, dict) else data
    for item in items:
        key = film_key(_title(item.get("movie") or {}))
        if not key:
            continue
        for day, times in (item.get("screenings") or {}).items():
            for t, by_id in (times or {}).items():
                for sid, s in (by_id or {}).items():
                    dubbed = s.get("speaking_type") == "DUB"
                    if (LANG == "sub" and dubbed) or (LANG == "dub" and not dubbed):
                        continue
                    screen = s.get("screen") or {}
                    feature = (screen.get("feature") or "").strip()
                    tags = []
                    screen_text = norm(" ".join([feature, str(screen.get("type") or "")] +
                                                [t.get("name") or "" for t in screen.get("translations") or []]))
                    if "vip" in screen_text or (VIP_SCREENS and re.search(VIP_SCREENS, screen_text)):
                        tags.append("VIP")
                    if feature and "vip" not in norm(feature) and "VIP" not in tags:
                        tags.append(feature)
                    if s.get("print_type") == "3D":
                        tags.append("3D")
                    shows.append({
                        "key": f"etele-{s.get('id') or sid}",
                        "film": key,
                        "cinema_id": "etele",
                        "cinema_name": CINEMA_NAME,
                        "day": s.get("screening_time_day") or day,
                        "time": (s.get("screening_time_time") or t)[:5],
                        "auditorium": "",
                        "lang": "szinkronos" if dubbed else ("feliratos" if s.get("subtitles") else "eredeti nyelvű"),
                        "tags": tags,
                        "link": f"https://etelecinema.hu/jegyvasarlas/{s.get('id') or sid}",
                        "sold_out": False,
                    })
    return shows


def fetch(today: date | None = None) -> list[dict]:
    today = today or date.today()
    req = urllib.request.Request(API.format(day=today.isoformat()),
                                 headers={"User-Agent": UA, "Accept": "application/json", "Accept-Language": "hu"})
    with urllib.request.urlopen(req, timeout=40) as r:
        return parse(json.load(r))
