"""Ajándékötletek - kis, biztonságos webapp ajándékötletek gyűjtésére."""
import os
import secrets
import sqlite3
import time
from collections import defaultdict, deque
from functools import wraps
from pathlib import Path

import click
from flask import (Flask, abort, flash, g, redirect, render_template, request,
                   session, url_for)
from werkzeug.middleware.proxy_fix import ProxyFix
from werkzeug.security import check_password_hash, generate_password_hash

DATA_DIR = Path(os.environ.get("DATA_DIR", Path(__file__).parent / "data"))
DB_PATH = DATA_DIR / "ajandek.db"
DEFAULT_OCCASIONS = ["Karácsony", "Születésnap", "Évforduló", "Névnap"]


def load_secret_key() -> str:
    """SECRET_KEY környezeti változóból, különben a data mappában tárolt, generált kulcs."""
    if os.environ.get("SECRET_KEY"):
        return os.environ["SECRET_KEY"]
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    key_file = DATA_DIR / "secret_key"
    if not key_file.exists():
        key_file.write_text(secrets.token_hex(32))
        key_file.chmod(0o600)
    return key_file.read_text().strip()


app = Flask(__name__)
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
app.config.update(
    SECRET_KEY=load_secret_key(),
    SESSION_COOKIE_NAME="__Host-ajandek" if os.environ.get("COOKIE_SECURE", "1") == "1" else "ajandek",
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SECURE=os.environ.get("COOKIE_SECURE", "1") == "1",
    SESSION_COOKIE_SAMESITE="Lax",
    PERMANENT_SESSION_LIFETIME=60 * 60 * 24 * 30,  # 30 nap
    MAX_CONTENT_LENGTH=64 * 1024,
)

# ---------------------------------------------------------------- adatbázis

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY,
    username TEXT NOT NULL UNIQUE COLLATE NOCASE,
    password_hash TEXT NOT NULL,
    display_name TEXT,
    created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS occasions (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE COLLATE NOCASE,
    sort INTEGER NOT NULL DEFAULT 100
);
CREATE TABLE IF NOT EXISTS ideas (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    recipient TEXT NOT NULL,
    gift TEXT NOT NULL,
    occasion_id INTEGER REFERENCES occasions(id) ON DELETE SET NULL,
    link TEXT,
    price TEXT,
    note TEXT,
    is_wish INTEGER NOT NULL DEFAULT 0,
    purchased INTEGER NOT NULL DEFAULT 0,
    purchased_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS ideas_user ON ideas(user_id, is_wish, purchased, recipient);
"""


def get_db() -> sqlite3.Connection:
    if "db" not in g:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
        g.db.execute("PRAGMA journal_mode = WAL")
    return g.db


@app.teardown_appcontext
def close_db(_exc):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    db = get_db()
    # Régebbi adatbázis frissítése az új oszlopokkal (az indexek előtt).
    cols = {r[1] for r in db.execute("PRAGMA table_info(ideas)")}
    if cols:
        for col, ddl in [("is_wish", "INTEGER NOT NULL DEFAULT 0"), ("purchased_by", "INTEGER REFERENCES users(id)")]:
            if col not in cols:
                db.execute(f"ALTER TABLE ideas ADD COLUMN {col} {ddl}")
        if "display_name" not in {r[1] for r in db.execute("PRAGMA table_info(users)")}:
            db.execute("ALTER TABLE users ADD COLUMN display_name TEXT")
        db.execute("DROP INDEX IF EXISTS ideas_user")
    db.executescript(SCHEMA)
    for i, name in enumerate(DEFAULT_OCCASIONS):
        db.execute("INSERT OR IGNORE INTO occasions(name, sort) VALUES (?, ?)", (name, i))
    db.commit()


with app.app_context():
    init_db()

# ---------------------------------------------------------------- biztonság

@app.after_request
def security_headers(resp):
    resp.headers["Content-Security-Policy"] = (
        "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; "
        "manifest-src 'self'; worker-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
    )
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["Referrer-Policy"] = "no-referrer"
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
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
        token = request.form.get("csrf", "")
        if not token or not secrets.compare_digest(token, session.get("csrf", "")):
            abort(400, "Érvénytelen űrlap, töltsd újra az oldalt.")


# Egyszerű, memóriában tartott belépési korlát: IP-nként 8 hibás próbálkozás / 15 perc.
_FAILS: dict[str, deque] = defaultdict(deque)
FAIL_LIMIT, FAIL_WINDOW = 8, 15 * 60


def too_many_fails(ip: str) -> bool:
    q = _FAILS[ip]
    now = time.time()
    while q and now - q[0] > FAIL_WINDOW:
        q.popleft()
    return len(q) >= FAIL_LIMIT


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if "uid" not in session:
            return redirect(url_for("login"))
        g.user = get_db().execute("SELECT * FROM users WHERE id = ?", (session["uid"],)).fetchone()
        if g.user is None:
            session.clear()
            return redirect(url_for("login"))
        return view(*args, **kwargs)
    return wrapped


# Egy előre kiszámolt hash, hogy nem létező felhasználónál is ugyanannyi ideig tartson az ellenőrzés.
_DUMMY_HASH = generate_password_hash(secrets.token_hex(16))

# ---------------------------------------------------------------- nézetek

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        # Cloudflare mögött a valódi kliens IP a CF-Connecting-IP fejlécben van.
        ip = request.headers.get("CF-Connecting-IP") or request.remote_addr or "?"
        if too_many_fails(ip):
            flash("Túl sok sikertelen próbálkozás. Próbáld újra 15 perc múlva.", "error")
            return render_template("login.html"), 429
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        user = get_db().execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
        if check_password_hash(user["password_hash"] if user else _DUMMY_HASH, password) and user:
            session.clear()
            session.permanent = True
            session["uid"] = user["id"]
            csrf_token()
            return redirect(url_for("index"))
        _FAILS[ip].append(time.time())
        flash("Hibás felhasználónév vagy jelszó.", "error")
    return render_template("login.html")


@app.post("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


def occasions():
    return get_db().execute("SELECT * FROM occasions ORDER BY sort, name").fetchall()


def display(user) -> str:
    return user["display_name"] or user["username"]


def partner_label() -> str:
    """A többi felhasználó neve a menühöz, pl. „Anett kívánságai”."""
    others = get_db().execute("SELECT * FROM users WHERE id != ? ORDER BY username", (g.user["id"],)).fetchall()
    if len(others) == 1:
        return f"{display(others[0])} kívánságai"
    return "Mások kívánságai"


@app.context_processor
def inject_nav():
    if g.get("user") is not None:
        return {"partner_label": partner_label(), "me_name": display(g.user)}
    return {}


# Nézetek (lapok):
#   ötletek    – a saját, privát ajándékötleteim másoknak; csak én látom
#   kívánságok – amit én szeretnék kapni; a párom is látja, de azt nem, hogy megvette-e
#   párom      – a többiek kívánságai; itt lehet kipipálni, hogy megvettem (ezt ők nem látják)
MODES = {
    "otletek": "ideas",
    "kivansagaim": "my_wishes",
    "kivansagok": "partner_wishes",
}


def list_ideas(mode: str):
    db = get_db()
    occ = request.args.get("alkalom", type=int)
    q = request.args.get("q", "").strip()
    show_done = request.args.get("megvett") == "1"
    sql = ("SELECT i.*, o.name AS occasion, b.display_name AS buyer_name, b.username AS buyer_user "
           "FROM ideas i LEFT JOIN occasions o ON o.id = i.occasion_id "
           "LEFT JOIN users b ON b.id = i.purchased_by WHERE ")
    params: list = [g.user["id"]]
    if mode == "ideas":
        sql += "i.user_id = ? AND i.is_wish = 0"
    elif mode == "my_wishes":
        sql += "i.user_id = ? AND i.is_wish = 1"
        show_done = True  # a saját kívánságaimnál nincs vásárlási állapot
    else:
        sql += "i.user_id != ? AND i.is_wish = 1"
    if occ:
        sql += " AND i.occasion_id = ?"
        params.append(occ)
    if q:
        sql += " AND (i.recipient LIKE ? OR i.gift LIKE ? OR i.note LIKE ?)"
        params += [f"%{q}%"] * 3
    if not show_done:
        sql += " AND i.purchased = 0"
    order = "i.created_at DESC" if mode == "my_wishes" else "i.purchased, i.recipient COLLATE NOCASE, i.created_at DESC"
    ideas = db.execute(sql + " ORDER BY " + order, params).fetchall()

    grouped: dict[str, list] = {}
    for idea in ideas:
        grouped.setdefault(idea["recipient"], []).append(idea)
    return grouped, occ, q, show_done


def recipients():
    return [r[0] for r in get_db().execute(
        "SELECT DISTINCT recipient FROM ideas WHERE user_id = ? AND is_wish = 0 ORDER BY recipient COLLATE NOCASE",
        (g.user["id"],))]


def render_list(view: str):
    mode = MODES[view]
    grouped, occ, q, show_done = list_ideas(mode)
    return render_template("index.html", view=view, mode=mode, grouped=grouped, occasions=occasions(),
                           recipients=recipients(), active_occ=occ, q=q, show_done=show_done)


@app.get("/")
@login_required
def index():
    return render_list("otletek")


@app.get("/kivansagaim")
@login_required
def my_wishes():
    return render_list("kivansagaim")


@app.get("/kivansagok")
@login_required
def partner_wishes():
    return render_list("kivansagok")


def clean(field: str, maxlen: int) -> str:
    return request.form.get(field, "").strip()[:maxlen]


def form_values(is_wish: bool):
    link = clean("link", 500)
    if link and not link.lower().startswith(("http://", "https://")):
        link = "https://" + link
    occ = request.form.get("occasion_id", type=int)
    new_occ = clean("new_occasion", 40)
    db = get_db()
    if new_occ:
        db.execute("INSERT OR IGNORE INTO occasions(name) VALUES (?)", (new_occ,))
        occ = db.execute("SELECT id FROM occasions WHERE name = ?", (new_occ,)).fetchone()["id"]
    elif occ and not db.execute("SELECT 1 FROM occasions WHERE id = ?", (occ,)).fetchone():
        occ = None
    recipient = display(g.user) if is_wish else clean("recipient", 80)
    return dict(recipient=recipient, gift=clean("gift", 200), occasion_id=occ or None,
                link=link or None, price=clean("price", 40) or None, note=clean("note", 1000) or None)


def back_to(idea_or_wish) -> str:
    return url_for("my_wishes") if idea_or_wish else url_for("index")


@app.post("/uj")
@login_required
def create():
    is_wish = request.form.get("is_wish") == "1"
    v = form_values(is_wish)
    if not v["recipient"] or not v["gift"]:
        flash("A „Kinek” és a „Mit” mező kötelező.", "error")
        return redirect(back_to(is_wish))
    now = int(time.time())
    db = get_db()
    db.execute("INSERT INTO ideas(user_id, recipient, gift, occasion_id, link, price, note, is_wish, created_at, updated_at) "
               "VALUES (:uid, :recipient, :gift, :occasion_id, :link, :price, :note, :is_wish, :now, :now)",
               {**v, "uid": g.user["id"], "now": now, "is_wish": int(is_wish)})
    db.commit()
    flash(f"Elmentve: {v['gift']}" + ("" if is_wish else f" – {v['recipient']}"), "ok")
    return redirect(back_to(is_wish))


def own_idea(idea_id: int):
    idea = get_db().execute("SELECT * FROM ideas WHERE id = ? AND user_id = ?",
                            (idea_id, g.user["id"])).fetchone()
    if idea is None:
        abort(404)
    return idea


@app.route("/otlet/<int:idea_id>", methods=["GET", "POST"])
@login_required
def edit(idea_id):
    idea = own_idea(idea_id)
    if request.method == "POST":
        v = form_values(bool(idea["is_wish"]))
        if not v["recipient"] or not v["gift"]:
            flash("A „Kinek” és a „Mit” mező kötelező.", "error")
            return redirect(url_for("edit", idea_id=idea_id))
        db = get_db()
        db.execute("UPDATE ideas SET recipient=:recipient, gift=:gift, occasion_id=:occasion_id, link=:link, "
                   "price=:price, note=:note, updated_at=:now WHERE id=:id",
                   {**v, "now": int(time.time()), "id": idea_id})
        db.commit()
        flash("Módosítva.", "ok")
        return redirect(back_to(idea["is_wish"]))
    return render_template("edit.html", idea=idea, occasions=occasions(), recipients=recipients())


@app.post("/otlet/<int:idea_id>/megvett")
@login_required
def toggle(idea_id):
    """Kipipálni a saját privát ötletet, vagy a másik ember kívánságát lehet – a sajátomat soha."""
    idea = get_db().execute("SELECT * FROM ideas WHERE id = ?", (idea_id,)).fetchone()
    mine = idea is not None and idea["user_id"] == g.user["id"]
    if idea is None or (mine and idea["is_wish"]) or (not mine and not idea["is_wish"]):
        abort(404)
    db = get_db()
    if idea["purchased"]:
        db.execute("UPDATE ideas SET purchased = 0, purchased_by = NULL, updated_at = ? WHERE id = ?",
                   (int(time.time()), idea_id))
    else:
        db.execute("UPDATE ideas SET purchased = 1, purchased_by = ?, updated_at = ? WHERE id = ?",
                   (g.user["id"], int(time.time()), idea_id))
    db.commit()
    nxt = request.form.get("next", "")
    if not nxt.startswith("/") or nxt.startswith("//") or "\\" in nxt:
        nxt = url_for("index")
    return redirect(nxt)


@app.post("/otlet/<int:idea_id>/torles")
@login_required
def delete(idea_id):
    idea = own_idea(idea_id)
    db = get_db()
    db.execute("DELETE FROM ideas WHERE id = ?", (idea_id,))
    db.commit()
    flash(f"Törölve: {idea['gift']}", "ok")
    return redirect(back_to(idea["is_wish"]))


@app.get("/healthz")
def healthz():
    return "ok"


@app.errorhandler(400)
@app.errorhandler(404)
def error_page(e):
    return render_template("error.html", error=e), e.code


@app.route("/manifest.webmanifest")
def manifest():
    return app.send_static_file("manifest.webmanifest"), 200, {"Content-Type": "application/manifest+json"}


@app.route("/sw.js")
def service_worker():
    resp = app.send_static_file("sw.js")
    resp.headers["Service-Worker-Allowed"] = "/"
    resp.headers["Cache-Control"] = "no-cache"
    return resp


@app.route("/favicon.ico")
def favicon():
    return app.send_static_file("icons/favicon.ico")


@app.route("/apple-touch-icon.png")
@app.route("/apple-touch-icon-precomposed.png")
def apple_icon():
    return app.send_static_file("icons/apple-touch-icon.png")


# ---------------------------------------------------------------- CLI

@app.cli.command("user-add")
@click.argument("username")
@click.option("--nev", "display_name", help="Megjelenő név, pl. Robi vagy Anett")
@click.password_option(envvar="AJANDEK_PASSWORD")
def user_add(username, display_name, password):
    """Új felhasználó létrehozása (vagy jelszócsere, ha már létezik)."""
    if len(password) < 10:
        raise click.UsageError("A jelszó legalább 10 karakter legyen.")
    db = get_db()
    h = generate_password_hash(password)
    if db.execute("SELECT 1 FROM users WHERE username = ?", (username,)).fetchone():
        db.execute("UPDATE users SET password_hash = ?, display_name = COALESCE(?, display_name) WHERE username = ?",
                   (h, display_name, username))
        click.echo(f"Jelszó frissítve: {username}")
    else:
        db.execute("INSERT INTO users(username, password_hash, display_name, created_at) VALUES (?, ?, ?, ?)",
                   (username, h, display_name, int(time.time())))
        click.echo(f"Felhasználó létrehozva: {username}")
    db.commit()


@app.cli.command("user-list")
def user_list():
    for row in get_db().execute("SELECT username, display_name FROM users ORDER BY username"):
        click.echo(f"{row['username']}	{row['display_name'] or ''}")
