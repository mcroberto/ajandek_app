# Mozi szavazó

Közös moziidőpont keresése a **Dűne – Harmadik rész** és a **Bosszúállók: Doctor Doom ébredése** budapesti
vetítéseire. Cím: https://mozi.it-varazslo.pro

- Belépés 4 jegyű PIN-kóddal (alapból `6328`, a `MOZI_PIN` környezeti változóval állítható), IP-nként 8 hibás próbálkozás / 15 perc.
- "Ki vagy?": Gábor, Viktor, Róbert (a lista az `app/app.py` `PEOPLE` változójában van).
- Moziként csoportosítva az időpontok, több is bejelölhető. Minden időponton látszik, ki jelölte,
  felül, hogy ki szavazott már, alul a **közös időpont** (mindenkinek jó) és egy nap × napszak hőtérkép.
- Asztali nézetben bal oldalt metrótérkép (M1–M4) a mozikkal, jobb oldalt burger, pizza, streetfood helyek 1 km-en belül (OpenStreetMap, hetente frissül).
- Csak a **magyar szinkronos** vetítések, a budapesti Cinema City mozik (Allee, Aréna, Westend, Mammut, Campona, Duna Pláza…, VIP termekkel együtt) műsorából.

## Műsor

A konténer 3 óránként letölti a Cinema City nyilvános műsor API-ját (`app/cinemacity.py`), és a két filmre szűr.
Amíg az első letöltés nem sikerül, egy induló (2026-11-30-i) szinkronos műsor látszik; az első sikeres frissítés
lecseréli, a rá adott szavazatokat átviszi. Beállítások:

| Változó | Alap | Jelentés |
|---|---|---|
| `MOZI_CINEMAS` | `allee\|arena\|westend\|mammut\|…` | mozinév szűrő (regex, ékezet nélkül, kisbetűvel) |
| `MOZI_ONLY_DUBBED` | `1` | `0`: a feliratos vetítések is látszanak |
| `MOZI_REFRESH_MINUTES` | `180` | frissítési gyakoriság |

Kézi frissítés: `docker compose exec mozi python -c "import app; app.refresh()"`
Napló: `docker compose logs --tail 50 mozi`

## Telepítés

```bash
cd ~/mozi             # a repó mozi/ mappája
mkdir -p data && sudo chown 10001:10001 data
docker compose up -d --build
```

Caddy: a `Caddyfile.example` blokkja a Caddyfile-ba, majd `caddy reload`. Cloudflare: `mozi` A rekord a VPS IP-jére, Proxied.

## Tesztek

`python tests/test_mozi.py`
