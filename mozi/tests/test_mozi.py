"""Mozi szavazó tesztek. Futtatás: python tests/test_mozi.py"""
import os
import re
import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path

os.environ.update(DATA_DIR=tempfile.mkdtemp(), COOKIE_SECURE="0", MOZI_UPDATER="0", MOZI_ONLY_VIP="0", MOZI_LANG="dub")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))

import app as mozi  # noqa: E402
import cinemacity  # noqa: E402

app = mozi.app
BOOKED = mozi.FILMS[0].pop("booked")  # a tesztek elején a Dűne még szavazható


def tok(c):
    return re.search(r'name="csrf" value="([^"]+)"', c.get("/").get_data(as_text=True)).group(1)


def login(person):
    c = app.test_client()
    assert c.post("/pin", data={"csrf": tok(c), "pin": "6328"}).status_code == 302
    assert c.post("/who", data={"csrf": tok(c), "person": person}).status_code == 302
    c.tok = tok(c)
    return c


# hibás PIN, CSRF nélkül
c = app.test_client()
assert c.post("/pin", data={"csrf": tok(c), "pin": "1111"}).status_code == 401
assert c.post("/pin", data={"pin": "6328"}).status_code == 400
assert c.get("/api/state").status_code == 403

g, v, r = login("gabor"), login("viktor"), login("robert")
st = g.get("/api/state").get_json()
assert [p["name"] for p in st["people"]] == ["Gábor", "Viktor", "Róbert"]
assert st["shows"], "induló műsor hiányzik"
assert all(s["film"] == "dune" for s in st["shows"])
key = st["shows"][0]["key"]


def vote(c, k, on=True):
    return c.post("/api/vote", json={"key": k, "on": on}, headers={"X-CSRF": c.tok})


assert vote(g, key).status_code == 200
assert g.post("/api/vote", json={"key": key, "on": True}).status_code == 400  # CSRF fejléc nélkül
assert vote(g, "nincs-ilyen").status_code == 404
vote(v, key)
st = vote(r, key).get_json()
assert sorted(st["votes"][key]) == ["gabor", "robert", "viktor"]
st = vote(r, key, False).get_json()
assert "robert" not in st["votes"][key]
st = g.post("/api/done", headers={"X-CSRF": g.tok}).get_json()
assert next(p for p in st["people"] if p["id"] == "gabor")["done"]

# Cinema City frissítés: a seed vetítésre adott szavazat átkerül a valós vetítésre
seed = next(s for s in st["shows"] if s["key"] == key)
api_show = {"key": "cc-123", "film": "dune", "cinema_id": "1", "cinema_name": "Aréna" if "Aréna" in seed["cinema_name"] else "Allee",
            "day": seed["day"], "time": seed["time"], "auditorium": "IMAX", "lang": "szinkronos", "tags": ["IMAX"],
            "link": "https://www.cinemacity.hu/x", "sold_out": False}
doom = dict(api_show, key="cc-456", film="doom", time="21:00", tags=["VIP"])
assert mozi.store_shows([api_show, doom]) == 2
st = g.get("/api/state").get_json()
assert {s["key"] for s in st["shows"]} == {"cc-123", "cc-456"}, st["shows"]
assert sorted(st["votes"]["cc-123"]) == ["gabor", "viktor"]

# filmcím felismerés
assert cinemacity.film_key("Dűne – Harmadik rész") == "dune"
assert cinemacity.film_key("Bosszúállók: Doctor Doom ébredése") == "doom"
assert cinemacity.film_key("Avengers: Doomsday") == "doom"
assert cinemacity.film_key("Dűne") is None
assert cinemacity.tags_for(["2d", "dubbed", "vip"], "", "Allee") == ["VIP"]
assert cinemacity.tags_for(["dubbed"], "22 - ScreenX", "Aréna") == ["ScreenX"]

# kajáldák, mozik
import json, time as _t  # noqa: E402
import places  # noqa: E402
assert places.kind_of({"amenity": "fast_food", "cuisine": "burger"}) == "burger"
assert places.kind_of({"amenity": "restaurant", "cuisine": "italian;pizza"}) == "pizza"
assert places.kind_of({"amenity": "fast_food", "cuisine": "kebab"}) == "streetfood"
assert places.kind_of({"amenity": "restaurant", "cuisine": "hungarian"}) is None
assert places.cinema_for("Duna Pláza")["key"] == "dunaplaza"
with app.app_context():
    db = mozi.get_db()
    db.execute("INSERT INTO places VALUES ('arena', ?, ?)", (json.dumps([{"name": "Burger Bár", "kind": "burger", "dist": 300,
               "lat": 47.5, "lon": 19.09, "hours": ""}]), int(_t.time())))
    db.commit()
st = g.get("/api/state").get_json()
arena = next(c for c in st["cinemas"] if c["key"] == "arena")
assert arena["food"][0]["name"] == "Burger Bár"
assert next(s for s in st["shows"] if s["key"] == "cc-123")["cinema"] in ("arena", "allee")

# Etele Cinema API feldolgozás
import etele  # noqa: E402
body = {"data": {"m1": {"movie": {"translations": [{"locale": "hu", "title": "Dűne: Harmadik rész"}]}, "screenings": {"2026-12-17": {"10:45": {
    "a1": {"id": "a1", "screening_time_day": "2026-12-17", "screening_time_time": "10:45", "print_type": "2D", "speaking_type": "DUB",
           "screen": {"feature": "Pixel Room", "number": 5}},
    "a2": {"id": "a2", "screening_time_day": "2026-12-17", "screening_time_time": "10:45", "speaking_type": "ORG", "screen": {}}}}}},
    "m2": {"movie": {"translations": [{"locale": "hu", "title": "Bosszúállók: Végjáték ráadás"}]}, "screenings": {}}}}
es = etele.parse(body)
assert [(e["key"], e["tags"], e["link"]) for e in es] == [("etele-a1", ["Pixel Room"], "https://etelecinema.hu/jegyvasarlas/a1")], es
assert mozi.store_shows(es, "etele") == 1
st = g.get("/api/state").get_json()
assert {"cc-123", "cc-456", "etele-a1"} <= {s["key"] for s in st["shows"]}  # a CC sorok megmaradnak
assert next(s for s in st["shows"] if s["key"] == "etele-a1")["cinema"] == "etele"

# csak VIP mód: a doom (VIP) vetítés marad, a többi rejtve
mozi.ONLY_VIP = True
mozi.PREMIUM = True
mozi.PLAIN_2D_CINEMAS = set()
st = g.get("/api/state").get_json()
assert {s["key"] for s in st["shows"]} == {"cc-123", "cc-456"}, [s["key"] for s in st["shows"]]  # IMAX + VIP; etele-a1 (Pixel Room) rejtve
mozi.ONLY_VIP = False
assert etele.parse({"data": {"m": {"movie": {"translations": [{"locale": "hu", "title": "Dűne: Harmadik rész"}]}, "screenings": {"2026-12-17": {"19:00": {
    "v": {"id": "v", "speaking_type": "DUB", "screen": {"translations": [{"locale": "hu", "name": "VIP terem"}]}}}}}}}})[0]["tags"] == ["VIP"]

# nyelv: "sub" módban csak az eredeti nyelvű marad
etele.LANG = "sub"
sub = etele.parse(body)
assert [(e["key"], e["lang"]) for e in sub] == [("etele-a2", "eredeti nyelvű")], sub
etele.LANG = "dub"

# lefoglalt film: a Dűne vetítései eltűnnek, a visszaszámláló adata ott van
mozi.FILMS[0]["booked"] = BOOKED
st = g.get("/api/state").get_json()
assert not [s for s in st["shows"] if s["film"] == "dune"]
assert st["films"][0]["booked"] == "2026-12-16T18:45:00+01:00"

# extra frissítési időpontok (Bosszúállók jegyértékesítés, péntek 10:00)
from datetime import datetime  # noqa: E402
t10 = datetime.fromisoformat("2026-12-04T10:00:00+01:00").timestamp()
assert mozi.next_due(t10 - 3600, t10 - 3600) == t10 + 30  # nem várja ki a 3 órát
assert mozi.next_due(t10 + 31, t10 + 31) == t10 + 30 + 120  # utána 2 perc múlva újra
assert mozi.next_due(t10 + 86400 * 2, 0) == t10 + 86400 * 2 + mozi.REFRESH_EVERY

# sima 2D a Westendből és az Eteléből
mozi.store_shows([dict(api_show, key="cc-w2d", film="doom", cinema_name="Westend", tags=[]),
                  dict(api_show, key="cc-w3d", film="doom", cinema_name="Westend", tags=["3D"]),
                  dict(api_show, key="cc-a2d", film="doom", cinema_name="Allee", tags=[])], "api2")
mozi.ONLY_VIP, mozi.PLAIN_2D_CINEMAS = True, {"westend", "etele"}
keys = {s["key"] for s in g.get("/api/state").get_json()["shows"]}
assert "cc-w2d" in keys and "cc-w3d" not in keys and "cc-a2d" not in keys, keys
mozi.PREMIUM = False
keys = {s["key"] for s in g.get("/api/state").get_json()["shows"]}
assert keys == {"cc-w2d"}, keys  # VIP (cc-456) és IMAX (cc-123) sem
mozi.ONLY_VIP = False

# fejlécek
resp = g.get("/")
assert "script-src 'self'" in resp.headers["Content-Security-Policy"]
assert "Szia, Gábor" in resp.get_data(as_text=True)
print("OK")
