# Ajándékötletek

Kis, mobilbarát webapp ajándékötletek gyűjtésére (Kinek, Mit, Mikorra + link, ár, megjegyzés, "megvettem" pipa).
Flask + SQLite, egyetlen Docker konténer, a Caddy mögött. Telepíthető a telefon kezdőképernyőjére (PWA).

<p>
  <img src="docs/otleteim.png" width="200" alt="Ötleteim">
  <img src="docs/kivansaglistam.png" width="200" alt="Kívánságlistám">
  <img src="docs/anett-kivansagai.png" width="200" alt="A párod kívánságai">
  <img src="docs/belepes-sotet.png" width="200" alt="Belépés sötét módban">
</p>

## Hogyan működik

Három lap van:

- **Ötleteim**: ajándékötletek másoknak (bárkinek). Ezeket csak te látod, itt pipálod ki, ha megvetted.
- **Kívánságlistám**: amit te szeretnél kapni. A párod is látja, de azt nem látod, hogy megvette-e.
- **Anett kívánságai** (a másik felhasználó neve): az ő kívánságlistája. Kipipálhatod, ha megvetted, ő ezt nem látja.

## Biztonság röviden

- Jelszavas belépés (scrypt hash), 30 napos munkamenet, `__Host-` prefixes, `Secure`, `HttpOnly`, `SameSite=Lax` süti.
- CSRF token minden POST kérésen, IP-nként 8 hibás belépés / 15 perc korlát (Cloudflare mögött a `CF-Connecting-IP` alapján).
- Szigorú CSP (csak saját szkript és stílus), `X-Frame-Options: DENY`, `noindex`.
- A privát ötleteket csak a szerzőjük látja, a kívánság "megvette" állapotát a tulajdonosa nem látja (tesztek: `tests/test_app.py`).
- Regisztráció nincs, felhasználót csak a szerveren lehet felvenni.
- A konténer nem rootként, csak olvasható fájlrendszerrel, minden capability nélkül fut; csak a `127.0.0.1:8081`-en hallgat.

## Telepítés a VPS-re

### 1. Cloudflare DNS rekord

1. Lépj be a https://dash.cloudflare.com oldalra, válaszd az `example.com` domaint.
2. Bal oldalt: **DNS → Records → Add record**.
3. Töltsd ki:
   - **Type:** `A`
   - **Name:** `ajandek`
   - **IPv4 address:** a VPS IP címe (ugyanaz, amire a `www` rekord mutat; a listában látod)
   - **Proxy status:** bekapcsolva (narancs felhő, "Proxied")
   - **TTL:** Auto
4. **Save**.
5. Ellenőrizd: **SSL/TLS → Overview** alatt a mód legyen **Full (strict)**. (Ha a `www` már működik a Caddy-vel, valószínűleg már az.)

Tipp: ha a `www` rekord nem `A`, hanem `CNAME`, akkor az `ajandek` lehet `CNAME` is, célnak `example.com`-val.

### 2. Konténer indítása

```bash
# a kód felmásolása, pl. /opt/ajandek (WinSCP-vel vagy scp-vel a csomagból)
cd /opt/ajandek
mkdir -p data && sudo chown 10001:10001 data
docker compose up -d --build
docker compose ps          # "healthy" állapotot kell mutatnia egy percen belül

# felhasználók (jelszót kér, min. 10 karakter)
docker compose exec ajandek flask user-add robi --nev Robi
docker compose exec ajandek flask user-add anett --nev Anett
```

### 3. Caddy

Add hozzá a `Caddyfile.example` blokkját a Caddyfile-hoz, majd töltsd újra:

```bash
caddy reload --config /etc/caddy/Caddyfile        # ha a Caddy a hoszton fut
docker exec <caddy-konténer> caddy reload --config /etc/caddy/Caddyfile   # ha konténerben fut
```

Ha a Caddy is konténerben fut, a `127.0.0.1:8081` onnan nem érhető el. Ilyenkor a `docker-compose.yml`-ben
a `ports` helyett csatlakoztasd az `ajandek` konténert a Caddy hálózatához, és a Caddyfile-ban
`reverse_proxy ajandek:8000` legyen.

Ha a tanúsítvány nem jön létre (Caddy log: ACME hiba), állítsd a DNS rekordot átmenetileg "DNS only"-ra
(szürke felhő), várd meg, amíg a Caddy megszerzi, majd kapcsold vissza "Proxied"-ra.

### 4. Ellenőrzés

Nyisd meg a https://ajandek.example.com oldalt, lépj be, majd telefonon: Safari → Megosztás → "Főképernyőhöz adás"
(Androidon Chrome → ⋮ → "Hozzáadás a kezdőképernyőhöz").

Mentés: elég a `data/` mappát menteni (`ajandek.db` + `secret_key`).

## Helyi fejlesztés

```bash
python -m venv .venv && .venv/Scripts/pip install Flask
cd app
COOKIE_SECURE=0 DATA_DIR=../devdata AJANDEK_PASSWORD=teszt-jelszo-123 ../.venv/Scripts/python -m flask --app app user-add robi --nev Robi
COOKIE_SECURE=0 DATA_DIR=../devdata ../.venv/Scripts/python -m flask --app app run --port 5077
```

Tesztek: `python tests/test_app.py`. Ikonok újragenerálása: `python tools/make_icons.py` (Pillow kell hozzá).
