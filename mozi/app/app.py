"""Mozi szavazó: közös mozis időpont keresése (Dűne 3, Bosszúállók) PIN-es belépéssel."""
import json
import logging
import os
import secrets
import sqlite3
import threading
import time
from collections import defaultdict, deque
from datetime import date, datetime, timedelta
from pathlib import Path

from flask import (Flask, abort, flash, g, jsonify, redirect, render_template,
                   request, session, url_for)
from werkzeug.middleware.proxy_fix import ProxyFix

import cinemacity
import etele
import places

log = logging.getLogger("mozi")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

DATA_DIR = Path(os.environ.get("DATA_DIR", Path(__file__).parent / "data"))
DB_PATH = DATA_DIR / "mozi.db"
PIN = os.environ.get("MOZI_PIN", "6328")
ONLY_VIP = os.environ.get("MOZI_ONLY_VIP", "1") == "1"  # Robert: csak a VIP termek szinkronos vetítései
# Robert (2026-12-05): ezekből a mozikból a sima 2D szinkronos vetítések is látszanak
PLAIN_2D_CINEMAS = {c for c in os.environ.get("MOZI_PLAIN_2D", "westend,etele").split(",") if c}
NOT_2D = {"3D", "4DX", "ScreenX", "IMAX", "VIP"}
# Robert (2026-12-05 21:27): VIP/IMAX nem kell, csak a sima 2D szinkronos
PREMIUM = os.environ.get("MOZI_PREMIUM", "0") == "1"
EXTRA_TAGS = {t for t in os.environ.get("MOZI_EXTRA_TAGS", "IMAX").split(",") if t}  # pl. "IMAX"
REFRESH_EVERY = int(os.environ.get("MOZI_REFRESH_MINUTES", "180")) * 60

PEOPLE = [
    {"id": "gabor", "name": "Gábor"},
    {"id": "viktor", "name": "Viktor"},
    {"id": "robert", "name": "Róbert"},
]
PEOPLE_IDS = {p["id"] for p in PEOPLE}
FILMS = [
    # booked: megvannak a jegyek, szavazás helyett visszaszámláló (Robert, 2026-12-02)
    {"id": "dune", "title": "Dűne", "sub": "Harmadik rész", "release": "2026-12-17", "booked": "2026-12-16T18:45:00+01:00"},
    {"id": "doom", "title": "Bosszúállók", "sub": "Doctor Doom ébredése", "release": "2026-12-18"},
]

# Induló műsor, amíg a Cinema City API először nem válaszol (szinkronos vetítések, MoziBP / Cinema City elővétel,
# 2026-11-30). Az első sikeres frissítés lecseréli, a rájuk adott szavazatokat átviszi.
SEED = (
    [("dune", "Cinema City Aréna", "IMAX terem", d, t, ["IMAX"]) for d, ts in [
        ("2026-12-17", ["19:15"]), ("2026-12-18", ["16:10", "22:20"]),
        ("2026-12-19", ["13:00", "19:15"]), ("2026-12-20", ["10:00", "16:10", "22:20"])] for t in ts]
    + [("dune", "Cinema City Allee", "4. terem", d, t, []) for d in
       ["2026-12-17", "2026-12-18", "2026-12-19", "2026-12-20"] for t in ["13:15", "16:30", "19:45"]]
)


def load_secret_key() -> str:
    if os.environ.get("SECRET_KEY"):
        return os.environ["SECRET_KEY"]
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    key_file = DATA_DIR / "secret_key"
    if not key_file.exists():
        key_file.write_text(secrets.token_hex(32))
        key_file.chmod(0o600)
    return key_file.read_text().strip()


SECURE = os.environ.get("COOKIE_SECURE", "1") == "1"
app = Flask(__name__)
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
app.config.update(
    SECRET_KEY=load_secret_key(),
    SESSION_COOKIE_NAME="__Host-mozi" if SECURE else "mozi",
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SECURE=SECURE,
    SESSION_COOKIE_SAMESITE="Lax",
    PERMANENT_SESSION_LIFETIME=60 * 60 * 24 * 60,
    MAX_CONTENT_LENGTH=16 * 1024,
)

# ---------------------------------------------------------------- adatbázis

SCHEMA = """
CREATE TABLE IF NOT EXISTS shows (
    key TEXT PRIMARY KEY,
    film TEXT NOT NULL,
    cinema_id TEXT,
    cinema_name TEXT NOT NULL,
    day TEXT NOT NULL,
    time TEXT NOT NULL,
    auditorium TEXT,
    lang TEXT NOT NULL DEFAULT 'szinkronos',
    tags TEXT NOT NULL DEFAULT '[]',
    link TEXT,
    sold_out INTEGER NOT NULL DEFAULT 0,
    source TEXT NOT NULL,
    seen_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS votes (
    person TEXT NOT NULL,
    show_key TEXT NOT NULL,
    created_at INTEGER NOT NULL,
    PRIMARY KEY (person, show_key)
);
CREATE TABLE IF NOT EXISTS done (person TEXT PRIMARY KEY, done_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS places (cinema TEXT PRIMARY KEY, data TEXT NOT NULL, updated_at INTEGER NOT NULL);
"""


def connect() -> sqlite3.Connection:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DB_PATH, timeout=15)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA journal_mode = WAL")
    return db


def get_db() -> sqlite3.Connection:
    if "db" not in g:
        g.db = connect()
    return g.db


@app.teardown_appcontext
def close_db(_exc):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    db = connect()
    db.executescript(SCHEMA)
    if not db.execute("SELECT 1 FROM shows LIMIT 1").fetchone():
        now = int(time.time())
        for film, cin, aud, d, t, tags in SEED:
            db.execute("INSERT OR IGNORE INTO shows(key, film, cinema_name, day, time, auditorium, tags, source, seen_at)"
                       " VALUES (?,?,?,?,?,?,?, 'seed', ?)",
                       (f"seed-{film}-{cin}-{d}-{t}", film, cin, d, t, aud, json.dumps(tags), now))
    db.commit()
    db.close()


init_db()

# ---------------------------------------------------------------- műsorfrissítés

_refresh_lock = threading.Lock()


def store_shows(shows: list[dict], source: str = "api") -> int:
    """Az API-ból jött vetítések mentése. Seed sorok cseréje, eltűnt jövőbeli vetítések törlése."""
    db = connect()
    now = int(time.time())
    with db:
        for s in shows:
            db.execute(
                "INSERT INTO shows(key, film, cinema_id, cinema_name, day, time, auditorium, lang, tags, link, sold_out,"
                " source, seen_at) VALUES (?,?,?,?,?,?,?,?,?,?,?, ?, ?) ON CONFLICT(key) DO UPDATE SET"
                " film=excluded.film, cinema_id=excluded.cinema_id, cinema_name=excluded.cinema_name, day=excluded.day,"
                " time=excluded.time, auditorium=excluded.auditorium, lang=excluded.lang, tags=excluded.tags,"
                " link=excluded.link, sold_out=excluded.sold_out, source=excluded.source, seen_at=excluded.seen_at",
                (s["key"], s["film"], s["cinema_id"], s["cinema_name"], s["day"], s["time"], s["auditorium"],
                 s["lang"], json.dumps(s["tags"]), s["link"], int(s["sold_out"]), source, now))
        if shows and source == "api":
            # seed sorok: a szavazatok átvitele a megfelelő valós vetítésre, aztán törlés
            for seed in db.execute("SELECT * FROM shows WHERE source='seed'").fetchall():
                token = cinemacity.norm(seed["cinema_name"]).replace("cinema city", "").strip()
                match = next((r for r in db.execute(
                    "SELECT key, cinema_name FROM shows WHERE source='api' AND film=? AND day=? AND time=?",
                    (seed["film"], seed["day"], seed["time"])) if token in cinemacity.norm(r["cinema_name"])), None)
                if match:
                    db.execute("UPDATE OR IGNORE votes SET show_key=? WHERE show_key=?", (match["key"], seed["key"]))
                db.execute("DELETE FROM votes WHERE show_key=?", (seed["key"],))
                db.execute("DELETE FROM shows WHERE key=?", (seed["key"],))
            # a Cinema City-nél már nem szereplő jövőbeli vetítések
        if shows:
            db.execute("DELETE FROM shows WHERE source=? AND seen_at < ? AND day >= ?", (source, now, date.today().isoformat()))
        db.execute("INSERT OR REPLACE INTO meta(k, v) VALUES ('updated_at', ?)", (str(now),))
    db.close()
    return len(shows)


def refresh():
    if not _refresh_lock.acquire(blocking=False):
        return
    try:
        for name, source, fetcher in (("Cinema City", "api", cinemacity.fetch), ("Etele Cinema", "etele", etele.fetch)):
            try:
                n = store_shows(fetcher(), source)
                log.info("%s frissítés kész: %d szinkronos vetítés", name, n)
            except Exception as exc:  # hálózati / formátumhiba: marad a régi műsor
                log.warning("%s frissítés sikertelen: %r", name, exc)
                db = connect()
                with db:
                    db.execute("INSERT OR REPLACE INTO meta(k, v) VALUES ('last_error', ?)", (f"{int(time.time())} {name} {exc!r}"[:300],))
                db.close()
    finally:
        _refresh_lock.release()


def refresh_places(max_age: int = 7 * 24 * 3600):
    """Környékbeli kajáldák (OSM) hetente."""
    db = connect()
    fresh = {r["cinema"] for r in db.execute("SELECT cinema FROM places WHERE updated_at > ?", (int(time.time()) - max_age,))}
    db.close()
    todo = [c for c in places.CINEMAS if c["key"] not in fresh]
    for c in todo:
        try:
            data = places.fetch_cinema(c)
        except Exception as exc:
            log.warning("OSM kajáldák (%s) sikertelen: %r", c["key"], exc)
            continue
        db = connect()
        with db:
            db.execute("INSERT OR REPLACE INTO places(cinema, data, updated_at) VALUES (?,?,?)",
                       (c["key"], json.dumps(data, ensure_ascii=False), int(time.time())))
        db.close()
        log.info("OSM kajáldák (%s): %d hely", c["key"], len(data))
        time.sleep(3)


# Extra frissítések: a Bosszúállók jegyértékesítése 2026-12-04 10:00-kor indul (Cinema City bejelentés).
# Aznap 10:00 után sűrűn, utána óránként nézzük a műsort. Felülírható: MOZI_EXTRA_REFRESH (vesszővel, ISO idők).
def _extra_times():
    env = os.environ.get("MOZI_EXTRA_REFRESH")
    if env is not None:
        return sorted(datetime.fromisoformat(t.strip()).timestamp() for t in env.split(",") if t.strip())
    start = datetime.fromisoformat("2026-12-04T10:00:30+01:00")
    offsets = [0, 2, 5, 10, 15, 20, 30, 45, 60, 90] + [120 + 60 * i for i in range(10)]
    return [(start + timedelta(minutes=m)).timestamp() for m in offsets]


EXTRA_TIMES = _extra_times()


def next_due(last: float, now: float) -> float:
    """A következő frissítés ideje: a rendes ütem vagy a legközelebbi, még le nem futott extra időpont."""
    extra = [t for t in EXTRA_TIMES if t > last]
    return min([last + REFRESH_EVERY] + extra)


def _updater():
    time.sleep(5)
    while True:
        last = time.time()
        refresh()
        refresh_places()
        while time.time() < next_due(last, time.time()):
            time.sleep(min(30, max(1, next_due(last, time.time()) - time.time())))


if os.environ.get("MOZI_UPDATER", "1") == "1":
    threading.Thread(target=_updater, daemon=True, name="cinemacity-updater").start()

# ---------------------------------------------------------------- biztonság


@app.after_request
def security_headers(resp):
    resp.headers["Content-Security-Policy"] = (
        "default-src 'self'; img-src 'self' data:; style-src 'self' https://fonts.googleapis.com; "
        "font-src https://fonts.gstatic.com; script-src 'self'; connect-src 'self'; "
        "frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["Referrer-Policy"] = "no-referrer"
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["X-Robots-Tag"] = "noindex, nofollow"
    if request.endpoint != "static":
        resp.headers["Cache-Control"] = "no-store"
    return resp


def csrf_token() -> str:
    if "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe(32)
    return session["csrf"]


app.jinja_env.globals["csrf_token"] = csrf_token


@app.before_request
def check_csrf():
    if request.method == "POST":
        token = request.headers.get("X-CSRF") or request.form.get("csrf", "")
        if not token or not secrets.compare_digest(token, session.get("csrf", "")):
            abort(400, "Érvénytelen kérés, töltsd újra az oldalt.")


_FAILS: dict[str, deque] = defaultdict(deque)
FAIL_LIMIT, FAIL_WINDOW = 8, 15 * 60


def too_many_fails(ip: str) -> bool:
    q = _FAILS[ip]
    now = time.time()
    while q and now - q[0] > FAIL_WINDOW:
        q.popleft()
    return len(q) >= FAIL_LIMIT


def me():
    return session.get("who") if session.get("ok") and session.get("who") in PEOPLE_IDS else None

# ---------------------------------------------------------------- nézetek


@app.get("/")
def index():
    if not session.get("ok"):
        return render_template("pin.html")
    if not me():
        return render_template("who.html", people=PEOPLE, done=done_people())
    return render_template("index.html", me=next(p for p in PEOPLE if p["id"] == me()))


@app.post("/pin")
def pin():
    ip = request.headers.get("CF-Connecting-IP") or request.remote_addr or "?"
    if too_many_fails(ip):
        flash("Túl sok hibás próbálkozás. Próbáld újra 15 perc múlva.")
        return render_template("pin.html"), 429
    if secrets.compare_digest(request.form.get("pin", ""), PIN):
        session.clear()
        session.permanent = True
        session["ok"] = True
        csrf_token()
        return redirect(url_for("index"))
    _FAILS[ip].append(time.time())
    flash("Hibás PIN-kód.")
    return render_template("pin.html"), 401


@app.post("/who")
def who():
    if not session.get("ok"):
        abort(403)
    pid = request.form.get("person", "")
    if pid not in PEOPLE_IDS:
        abort(400)
    session["who"] = pid
    return redirect(url_for("index"))


@app.post("/valtas")
def switch():
    session.pop("who", None)
    return redirect(url_for("index"))


def done_people() -> set:
    return {r["person"] for r in get_db().execute("SELECT person FROM done")}


@app.get("/api/state")
def state():
    if not me():
        abort(403)
    db = get_db()
    today = date.today().isoformat()
    shows = [dict(r) | {"tags": json.loads(r["tags"])} for r in db.execute(
        "SELECT key, film, cinema_name, day, time, auditorium, lang, tags, link, sold_out, source FROM shows"
        " WHERE day >= ? ORDER BY day, time", (today,))]
    if ONLY_VIP:
        def visible(s):
            tags = set(s["tags"])
            if PREMIUM and ("VIP" in tags or EXTRA_TAGS & tags):
                return True
            c = places.cinema_for(s["cinema_name"])
            return bool(c and c["key"] in PLAIN_2D_CINEMAS and not tags & NOT_2D)
        shows = [s for s in shows if visible(s)]
    booked = {f["id"] for f in FILMS if f.get("booked")}
    shows = [s for s in shows if s["film"] not in booked]
    keys = {s["key"] for s in shows}
    votes: dict[str, list] = defaultdict(list)
    counts = defaultdict(int)
    for r in db.execute("SELECT person, show_key FROM votes ORDER BY created_at"):
        if r["show_key"] in keys:
            votes[r["show_key"]].append(r["person"])
            counts[r["person"]] += 1
    done = done_people()
    meta = dict(db.execute("SELECT k, v FROM meta").fetchall())
    for s in shows:
        c = places.cinema_for(s["cinema_name"])
        s["cinema"] = c["key"] if c else None
    food = {r["cinema"]: json.loads(r["data"]) for r in db.execute("SELECT cinema, data FROM places")}
    cinemas = [{k: c[k] for k in ("key", "name", "addr", "lat", "lon", "metro")} | {"food": food.get(c["key"], [])}
               for c in places.CINEMAS]
    return jsonify(
        me=me(),
        people=[p | {"count": counts[p["id"]], "done": p["id"] in done} for p in PEOPLE],
        films=FILMS,
        shows=shows,
        votes=votes,
        cinemas=cinemas,
        updated_at=int(meta["updated_at"]) if meta.get("updated_at") else None,
    )


@app.post("/api/vote")
def vote():
    pid = me()
    if not pid:
        abort(403)
    data = request.get_json(silent=True) or {}
    key, on = str(data.get("key", "")), bool(data.get("on"))
    db = get_db()
    if not db.execute("SELECT 1 FROM shows WHERE key=?", (key,)).fetchone():
        abort(404)
    with db:
        if on:
            db.execute("INSERT OR IGNORE INTO votes(person, show_key, created_at) VALUES (?,?,?)", (pid, key, int(time.time())))
        else:
            db.execute("DELETE FROM votes WHERE person=? AND show_key=?", (pid, key))
    return state()


@app.post("/api/done")
def mark_done():
    pid = me()
    if not pid:
        abort(403)
    with get_db() as db:
        db.execute("INSERT OR REPLACE INTO done(person, done_at) VALUES (?,?)", (pid, int(time.time())))
    return state()


@app.get("/healthz")
def healthz():
    return "ok"


@app.errorhandler(400)
@app.errorhandler(403)
@app.errorhandler(404)
def err(e):
    if request.path.startswith("/api/"):
        return jsonify(error=e.description), e.code
    return render_template("error.html", error=e.description), e.code
