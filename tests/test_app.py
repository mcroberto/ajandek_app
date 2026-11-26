"""Alapvető viselkedés- és adatvédelmi tesztek. Futtatás: python tests/test_app.py"""
import os
import re
import sys
import tempfile
from pathlib import Path

tmp = tempfile.mkdtemp()
os.environ.update(DATA_DIR=tmp, COOKIE_SECURE="0")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))

from app import app, get_db  # noqa: E402
from werkzeug.security import generate_password_hash  # noqa: E402

with app.app_context():
    db = get_db()
    for u, n in [("robi", "Robi"), ("anett", "Anett")]:
        db.execute("INSERT INTO users(username, password_hash, display_name, created_at) VALUES (?,?,?,0)",
                   (u, generate_password_hash("jelszo-123456"), n))
    db.commit()


def client(user):
    c = app.test_client()
    page = c.get("/login").get_data(as_text=True)
    tok = re.search(r'name="csrf" value="([^"]+)"', page).group(1)
    r = c.post("/login", data={"csrf": tok, "username": user, "password": "jelszo-123456"})
    assert r.status_code == 302, r.status_code
    c.tok = re.search(r'name="csrf" value="([^"]+)"', c.get("/").get_data(as_text=True)).group(1)
    return c


def text(c, url):
    r = c.get(url)
    assert r.status_code == 200, (url, r.status_code)
    return r.get_data(as_text=True)


robi, anett = client("robi"), client("anett")

# Robi titkos ötlete Annának és Robi kívánsága
robi.post("/uj", data={"csrf": robi.tok, "recipient": "Anett", "gift": "TITKOS-nyaklanc"})
robi.post("/uj", data={"csrf": robi.tok, "is_wish": "1", "gift": "ROBI-KIVANSAG-fejhallgato", "recipient": "hack"})
anett.post("/uj", data={"csrf": anett.tok, "is_wish": "1", "gift": "ANETT-KIVANSAG-konyv"})

with app.app_context():
    ids = {r["gift"]: r["id"] for r in get_db().execute("SELECT id, gift FROM ideas")}
    wish_recipient = get_db().execute("SELECT recipient FROM ideas WHERE id=?",
                                      (ids["ROBI-KIVANSAG-fejhallgato"],)).fetchone()[0]
assert wish_recipient == "Robi", "a kívánság címzettje mindig a tulajdonos"

# Anett sehol nem látja Robi privát ötletét
for url in ["/", "/kivansagaim", "/kivansagok", "/kivansagok?megvett=1"]:
    assert "TITKOS" not in text(anett, url), url
assert anett.get(f"/otlet/{ids['TITKOS-nyaklanc']}").status_code == 404
assert anett.post(f"/otlet/{ids['TITKOS-nyaklanc']}/megvett", data={"csrf": anett.tok}).status_code == 404
assert anett.post(f"/otlet/{ids['TITKOS-nyaklanc']}/torles", data={"csrf": anett.tok}).status_code == 404

# Anett látja Robi kívánságát és kipipálja, Robi ezt nem látja
assert "ROBI-KIVANSAG" in text(anett, "/kivansagok")
assert anett.post(f"/otlet/{ids['ROBI-KIVANSAG-fejhallgato']}/megvett",
                 data={"csrf": anett.tok, "next": "/kivansagok"}).status_code == 302
assert "megvette: Anett" in text(anett, "/kivansagok?megvett=1")
assert "ROBI-KIVANSAG" not in text(anett, "/kivansagok"), "a megvett tétel alapból rejtve"
robi_wishes = text(robi, "/kivansagaim")
assert "ROBI-KIVANSAG" in robi_wishes and "megvette:" not in robi_wishes and 'class="idea done' not in robi_wishes
# Robi nem pipálhatja/szerkesztheti át a saját kívánsága állapotát, Anett nem szerkesztheti
assert robi.post(f"/otlet/{ids['ROBI-KIVANSAG-fejhallgato']}/megvett", data={"csrf": robi.tok}).status_code == 404
assert anett.get(f"/otlet/{ids['ROBI-KIVANSAG-fejhallgato']}").status_code == 404
# Robi a saját privát ötletét kipipálhatja
assert robi.post(f"/otlet/{ids['TITKOS-nyaklanc']}/megvett", data={"csrf": robi.tok}).status_code == 302

# Lapcímkék
assert "Anett kívánságai" in text(robi, "/") and "Robi kívánságai" in text(anett, "/")

# CSRF nélkül nem megy
assert robi.post("/uj", data={"recipient": "x", "gift": "y"}).status_code == 400
# Nyílt átirányítás ellen
r = anett.post(f"/otlet/{ids['ANETT-KIVANSAG-konyv']}/megvett", data={"csrf": anett.tok})
assert r.status_code == 404  # saját kívánság
r = robi.post(f"/otlet/{ids['ANETT-KIVANSAG-konyv']}/megvett", data={"csrf": robi.tok, "next": "//evil.com"})
assert r.headers["Location"].endswith("/") and "evil" not in r.headers["Location"]
# Kijelentkezés nélkül átirányít
assert app.test_client().get("/kivansagok").status_code == 302
print("Minden teszt rendben.")
