"use strict";
(() => {
  // ---- PIN oldal
  const pinForm = document.getElementById("pin-form");
  if (pinForm) {
    const input = document.getElementById("pin"), dots = document.getElementById("dots");
    const paint = () => [...dots.children].forEach((s, i) => s.classList.toggle("on", i < input.value.length));
    if (document.querySelector(".flash")) dots.classList.add("err");
    const press = (k) => {
      dots.classList.remove("err");
      if (k === "del") input.value = input.value.slice(0, -1);
      else if (input.value.length < 4) input.value += k;
      paint();
      if (input.value.length === 4) setTimeout(() => pinForm.submit(), 120);
    };
    document.getElementById("pad").addEventListener("click", (e) => {
      const b = e.target.closest("button[data-k]");
      if (b) press(b.dataset.k);
    });
    document.addEventListener("keydown", (e) => {
      if (/^[0-9]$/.test(e.key)) press(e.key);
      else if (e.key === "Backspace") press("del");
    });
    return;
  }

  // ---- Szavazó oldal
  const root = document.getElementById("app");
  if (!root) return;
  const CSRF = root.dataset.csrf, ME = root.dataset.me;
  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
  const WD = ["vas", "hét", "kedd", "sze", "csüt", "pén", "szo"];
  const dayInfo = (d) => { const x = new Date(d + "T12:00:00"); return {w: WD[x.getDay()], n: x.getDate(), m: x.getMonth() + 1}; };
  const short = (name) => name.replace(/^Cinema City\s*/i, "");
  let S = null, film = null, day = null, busy = false;
  try { film = localStorage.getItem("film"); } catch (_) {}

  async function api(path, body) {
    const r = await fetch(path, body === undefined ? {credentials: "same-origin"} : {
      method: "POST", credentials: "same-origin",
      headers: {"Content-Type": "application/json", "X-CSRF": CSRF}, body: JSON.stringify(body)});
    if (r.status === 403) { location.reload(); throw new Error("403"); }
    if (!r.ok) throw new Error("HTTP " + r.status);
    return r.json();
  }
  const voters = (k) => (S.votes[k] || []).map((id) => S.people.find((p) => p.id === id)).filter(Boolean);
  const N = () => S.people.length;

  function toast(msg) { $("toast").textContent = msg; clearTimeout(toast.t); toast.t = setTimeout(() => $("toast").textContent = "", 2800); }

  function render() {
    // státusz
    $("status").innerHTML = S.people.map((p) => {
      const txt = p.done ? `kész · ${p.count} időpont` : p.count ? `${p.count} időpont` : "még nem";
      return `<span class="pill c-${p.id} ${p.done ? "ok" : p.count ? "" : "no"}"><i>${esc(p.name[0])}</i>${esc(p.name)}<b>${txt}</b></span>`;
    }).join("");
    // filmek
    if (!S.films.some((f) => f.id === film)) film = (S.films.find((f) => !f.booked) || S.films[0]).id;
    $("tabs").innerHTML = S.films.map((f) => {
      const n = S.shows.filter((s) => s.film === f.id).length;
      return `<button class="tab" role="tab" aria-selected="${f.id === film}" data-f="${f.id}"><strong>${esc(f.title)}</strong><span>${esc(f.sub)} · ${f.booked ? "megvannak a jegyek ✓" : n ? n + " vetítés" : "még nincs műsor"}</span></button>`;
    }).join("");
    // napok
    const fs = S.shows.filter((s) => s.film === film);
    const days = [...new Set(fs.map((s) => s.day))];
    if (!days.includes(day)) day = days.find((d) => fs.some((s) => s.day === d && (S.votes[s.key] || []).includes(ME))) || days[0];
    $("days").innerHTML = days.map((d) => {
      const i = dayInfo(d), ds = fs.filter((s) => s.day === d);
      const all = ds.filter((s) => voters(s.key).length === N()).length;
      const mine = ds.some((s) => (S.votes[s.key] || []).includes(ME));
      return `<button class="day c-${ME}" role="tab" aria-selected="${d === day}" data-d="${d}"><small>${i.w}</small><b>${i.m}/${i.n}</b>${all ? `<span class="star">★${all}</span>` : ""}${mine ? '<span class="mine"></span>' : ""}</button>`;
    }).join("");
    // mozik
    const ds = fs.filter((s) => s.day === day);
    const cins = [...new Set(ds.map((s) => s.cinema_name))].sort((a, b) => (/vip/i.test(b) - /vip/i.test(a)) || a.localeCompare(b, "hu"));
    const rel = S.films.find((f) => f.id === film);
    $("cinemas").innerHTML = rel.booked ? `<div class="card empty">Erre már megvannak a jegyek, itt nincs mit szavazni. A visszaszámlálót fent látod.</div>` : cins.length ? cins.map((c) => {
      const list = ds.filter((s) => s.cinema_name === c);
      const tags = [...new Set(list.flatMap((s) => s.tags))];
      return `<section class="card cinema"><div class="cinema-head"><h3>${esc(c)}</h3><div class="tags">${tags.map((t) => `<span class="tag ${t === "VIP" ? "vip" : ""}">${esc(t)}</span>`).join("")}</div></div>
        <div class="chips">${list.map((s) => {
          const v = voters(s.key), mine = v.some((p) => p.id === ME);
          return `<button class="chip c-${ME} ${mine ? "mine" : ""} ${v.length === N() ? "all" : ""} ${s.sold_out ? "sold" : ""}" data-k="${esc(s.key)}" aria-pressed="${mine}">
            <span class="t"><span class="box"></span>${esc(s.time)}</span>
            <span class="aud">${esc([s.tags.filter((t) => t !== "VIP").join(" "), s.lang].filter(Boolean).join(" · "))}${s.sold_out ? " · telt ház" : ""}</span>
            <span class="dots">${v.map((p) => `<i class="c-${p.id}" title="${esc(p.name)}"></i>`).join("")}</span></button>`;
        }).join("")}</div>
        ${list[0].link ? `<a class="buy" href="${esc(list[0].link)}" target="_blank" rel="noopener">Jegyvásárlás ↗</a>` : ""}</section>`;
    }).join("") : `<div class="card empty">A ${esc(rel.title)} VIP és IMAX termes szinkronos vetítései még nincsenek meghirdetve (bemutató: ${rel.release.slice(5).replace("-", "/")}).<br>Amint a mozik kiteszik őket, itt megjelennek.</div>`;
    // eredmény
    const rows = [];
    S.shows.forEach((s) => { const v = voters(s.key); if (v.length >= 2) rows.push({s, v}); });
    rows.sort((a, b) => b.v.length - a.v.length || (a.s.day + a.s.time).localeCompare(b.s.day + b.s.time));
    const full = rows.filter((r) => r.v.length === N()).length;
    $("result-sub").textContent = full ? `${full} időpont jó mindenkinek.` : rows.length ? "Még nincs olyan időpont, ami mindenkinek jó. A legközelebbiek:" : "Ha legalább ketten ugyanazt jelölitek, itt megjelenik.";
    $("matches").innerHTML = rows.slice(0, 8).map(({s, v}) => {
      const i = dayInfo(s.day), f = S.films.find((x) => x.id === s.film);
      return `<div class="match"><span class="when">${i.w} ${i.m}/${i.n} ${esc(s.time)}</span><span class="where">${esc(f.title)}<br><span>${esc(short(s.cinema_name))}</span></span><span class="n ${v.length === N() ? "" : "part"}">${v.length === N() ? "★ mind" : v.map((p) => esc(p.name)).join(" + ")}</span></div>`;
    }).join("");
    // hőtérkép: napok × idősáv, mindkét film
    const allDays = [...new Set(S.shows.map((s) => s.day))].slice(0, 14);
    const slots = [["délután", "00:00", "17:59"], ["este", "18:00", "20:59"], ["késő", "21:00", "23:59"]];
    let h = "<table><tr><th></th>" + allDays.map((d) => { const i = dayInfo(d); return `<th>${i.w}<br>${i.m}/${i.n}</th>`; }).join("") + "</tr>";
    slots.forEach(([lab, a, b]) => {
      h += `<tr><th class="row">${lab}</th>` + allDays.map((d) => {
        let best = 0;
        S.shows.forEach((s) => { if (s.day === d && s.time >= a && s.time <= b) best = Math.max(best, voters(s.key).length); });
        const lvl = Math.min(3, Math.round(best * 3 / N()));
        return `<td class="l${lvl}">${best === N() ? "★" : ""}</td>`;
      }).join("") + "</tr>";
    });
    $("heat").innerHTML = h + "</table>";
    const upd = S.updated_at ? new Date(S.updated_at * 1000).toLocaleString("hu-HU", {month: "short", day: "numeric", hour: "2-digit", minute: "2-digit"}) : null;
    $("note").textContent = "Magyar szinkronos vetítések: VIP, IMAX és Etele Relax/Recliner termek, plusz a Westend és az Etele sima 2D vetítései. " +
      (upd ? `Műsor frissítve: ${upd}.` : "A műsort pár óránként automatikusan frissítjük.");
    renderMap();
    renderFood();
    renderCountdown();
  }


  // ---- Metrótérkép (saját sématérkép, nem interaktív)
  const METRO = {
    m1: [[47.4970,19.0510],[47.4977,19.0545],[47.5027,19.0586],[47.5055,19.0635],[47.5092,19.0680],[47.5143,19.0777],[47.5185,19.0820],[47.5245,19.0915]],
    m2: [[47.5003,19.0240],[47.5075,19.0245],[47.5065,19.0390],[47.5075,19.0458],[47.4977,19.0545],[47.4935,19.0605],[47.4965,19.0705],[47.5003,19.0830],[47.5017,19.0985],[47.5040,19.1120],[47.5040,19.1365]],
    m3: [[47.5600,19.0910],[47.5450,19.0690],[47.5340,19.0630],[47.5180,19.0635],[47.5110,19.0565],[47.4977,19.0545],[47.4895,19.0620],[47.4860,19.0710],[47.4760,19.0965],[47.4630,19.1490]],
    m4: [[47.4640,19.0200],[47.4690,19.0290],[47.4740,19.0460],[47.4775,19.0470],[47.4840,19.0530],[47.4870,19.0590],[47.4895,19.0620],[47.4935,19.0720],[47.4965,19.0790],[47.5003,19.0830]],
  };
  const LABELS = [["Deák tér",47.4977,19.0545,"r"],["Keleti",47.5003,19.0830,"r"],["Örs vezér tere",47.5040,19.1365,"b"],
    ["Újpest-központ",47.5600,19.0910,"r"],["Kőbánya-Kispest",47.4630,19.1490,"l"],["Kálvin tér",47.4895,19.0620,"r"]];
  const RIVER = [[47.600,19.062],[47.570,19.066],[47.548,19.058],[47.533,19.052],[47.518,19.046],[47.506,19.044],[47.497,19.047],[47.486,19.055],[47.475,19.064],[47.458,19.070],[47.440,19.066],[47.420,19.055],[47.395,19.040]];
  const B = {n: 47.566, s: 47.452, w: 18.998, e: 19.158}, W = 400, K = W / ((B.e - B.w) * Math.cos(47.48 * Math.PI / 180));
  const H = Math.round((B.n - B.s) * K);
  const P = ([la, lo]) => [((lo - B.w) * Math.cos(47.48 * Math.PI / 180) * K).toFixed(1), ((B.n - la) * K).toFixed(1)];
  const path = (pts) => "M" + pts.map((p) => P(p).join(",")).join("L");
  function renderMap() {
    const active = new Set(S.shows.filter((s) => s.film === film).map((s) => s.cinema));
    const full = new Set(S.shows.filter((s) => voters(s.key).length === N()).map((s) => s.cinema));
    let svg = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Budapest metróvonalai és a mozik">`;
    svg += `<text class="buda" x="14" y="${H * 0.22}">BUDA</text><text class="pest" x="${W - 84}" y="${H * 0.30}">PEST</text>`;
    svg += `<path class="river" d="${path(RIVER)}"/>`;
    Object.entries(METRO).forEach(([k, pts]) => { svg += `<path class="line" stroke="var(--${k})" d="${path(pts)}"/>`; });
    Object.entries(METRO).forEach(([k, pts]) => pts.forEach((p) => { const [x, y] = P(p); svg += `<circle class="st" stroke="var(--${k})" cx="${x}" cy="${y}" r="3"/>`; }));
    LABELS.forEach(([t, la, lo, pos]) => { const [x, y] = P([la, lo]).map(Number);
      const dx = pos === "l" ? -7 : pos === "b" ? 0 : 7, dy = pos === "b" ? 15 : 3.5, anchor = pos === "l" ? "end" : pos === "b" ? "middle" : "start";
      svg += `<text class="st-label" x="${x + dx}" y="${y + dy}" text-anchor="${anchor}">${esc(t)}</text>`; });
    S.cinemas.forEach((c) => { const off = c.lat < B.s + 0.004; let [x, y] = P([Math.max(c.lat, B.s + 0.006), c.lon]).map(Number); const left = c.lon < 19.04 && !off;
      if (off) { y = H - 12; x = Math.max(x, 14); }
      const label = off ? `${c.name} ↓ (délen, a térképen kívül)` : c.name;
      svg += `<g class="cin ${active.has(c.key) ? "" : "dim"}"><circle cx="${x}" cy="${y}" r="${full.has(c.key) ? 10 : 8}"/>${full.has(c.key) ? `<text class="star" x="${x}" y="${y + 3.5}" text-anchor="middle">★</text>` : ""}<text x="${left ? x - 13 : x + 13}" y="${y + 4.5}" text-anchor="${left ? "end" : "start"}">${esc(label)}</text></g>`; });
    $("map").innerHTML = svg + "</svg>";
    $("cinema-list").innerHTML = S.cinemas.filter((c) => active.has(c.key)).map((c) => `<li><b>${esc(c.name)}</b><span>${esc(c.metro)}</span></li>`).join("");
  }

  // ---- Kaja a mozi körül
  let foodCin = null;
  const KIND = {burger: ["B", "Burger"], pizza: ["P", "Pizza"], streetfood: ["S", "Streetfood"]};
  function renderFood() {
    const cins = S.cinemas.filter((c) => S.shows.some((s) => s.film === film && s.cinema === c.key));
    if (!cins.length) { $("food-tabs").innerHTML = ""; $("food").innerHTML = '<p class="muted small">Ehhez a filmhez még nincs műsor.</p>'; return; }
    if (!cins.some((c) => c.key === foodCin)) {
      const today = S.shows.find((s) => s.film === film && s.day === day);
      foodCin = (today && today.cinema) || cins[0].key;
    }
    $("food-tabs").innerHTML = cins.map((c) => `<button type="button" data-fc="${c.key}" aria-selected="${c.key === foodCin}">${esc(c.name)}</button>`).join("");
    const c = cins.find((x) => x.key === foodCin);
    if (!c.food.length) { $("food").innerHTML = '<p class="muted small">A környékbeli helyeket most töltjük be, pár perc múlva itt lesznek.</p>'; return; }
    $("food").innerHTML = Object.entries(KIND).map(([k, [ic, lab]]) => {
      const list = c.food.filter((p) => p.kind === k);
      if (!list.length) return "";
      return `<div class="food-group"><h3>${lab}</h3>${list.map((p) => `<a class="place" href="https://www.google.com/maps/search/?api=1&query=${p.lat},${p.lon}" target="_blank" rel="noopener">
        <span class="ico ${k}">${ic}</span><span class="pi"><span class="pn">${esc(p.name)}</span><span class="pm">${p.hours ? esc(p.hours) : "Megnyitás a térképen ↗"}</span></span>
        <span class="pd">${p.dist < 120 ? "a plázában" : p.dist + " m"}</span></a>`).join("")}</div>`;
    }).join("");
  }
  document.addEventListener("click", (e) => { const b = e.target.closest("[data-fc]"); if (b) { foodCin = b.dataset.fc; renderFood(); } });


  // ---- Visszaszámláló a lefoglalt filmekhez
  function renderCountdown() {
    const f = S.films.find((x) => x.booked);
    const box = $("countdown");
    if (!f) { box.hidden = true; return; }
    box.hidden = false;
    const target = new Date(f.booked), ms = target - Date.now();
    const when = target.toLocaleString("hu-HU", {timeZone: "Europe/Budapest", month: "long", day: "numeric", weekday: "long", hour: "2-digit", minute: "2-digit"});
    if (ms <= 0) { box.innerHTML = `<span class="label">${esc(f.title)} · ${esc(f.sub)}</span><div class="cd-done">Jó szórakozást! 🍿</div><span class="muted small">${esc(when)}</span>`; return; }
    const sec = Math.floor(ms / 1000), parts = [[Math.floor(sec / 86400), "nap"], [Math.floor(sec % 86400 / 3600), "óra"], [Math.floor(sec % 3600 / 60), "perc"], [sec % 60, "mp"]];
    box.innerHTML = `<span class="label">Megvannak a jegyek · ${esc(f.title)} – ${esc(f.sub)}</span>
      <div class="cd">${parts.map(([v, l]) => `<div><b>${String(v).padStart(2, "0")}</b><small>${l}</small></div>`).join("")}</div>
      <span class="muted small">${esc(when)}</span>`;
  }
  setInterval(() => { if (S && !document.hidden) renderCountdown(); }, 1000);

  async function load() { S = await api("/api/state"); render(); }

  root.addEventListener("click", async (e) => {
    const t = e.target.closest("[data-f],[data-d],[data-k]");
    if (!t) return;
    if (t.dataset.f) { film = t.dataset.f; day = null; try { localStorage.setItem("film", film); } catch (_) {} render(); return; }
    if (t.dataset.d) { day = t.dataset.d; render(); return; }
    if (busy) return;
    busy = true; t.disabled = true;
    const on = t.getAttribute("aria-pressed") !== "true";
    try { S = await api("/api/vote", {key: t.dataset.k, on}); render(); }
    catch (_) { toast("Nem sikerült menteni, próbáld újra."); t.disabled = false; }
    finally { busy = false; }
  });
  $("done").addEventListener("click", async () => {
    try { S = await api("/api/done", {}); render(); toast("Elmentve. A többiek is látják, hogy végeztél."); }
    catch (_) { toast("Nem sikerült menteni, próbáld újra."); }
  });
  load().catch(() => toast("Nem sikerült betölteni, frissítsd az oldalt."));
  setInterval(() => { if (!document.hidden && !busy) load().catch(() => {}); }, 30000);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) load().catch(() => {}); });
})();
