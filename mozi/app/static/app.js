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
  const room = (a) => /^\d+$/.test(a || "") ? a + ". terem" : (a || "");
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
    if (!S.films.some((f) => f.id === film)) film = S.films[0].id;
    $("tabs").innerHTML = S.films.map((f) => {
      const n = S.shows.filter((s) => s.film === f.id).length;
      return `<button class="tab" role="tab" aria-selected="${f.id === film}" data-f="${f.id}"><strong>${esc(f.title)}</strong><span>${esc(f.sub)} · ${n ? n + " vetítés" : "még nincs műsor"}</span></button>`;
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
    $("cinemas").innerHTML = cins.length ? cins.map((c) => {
      const list = ds.filter((s) => s.cinema_name === c);
      const tags = [...new Set(list.flatMap((s) => s.tags))];
      return `<section class="card cinema"><div class="cinema-head"><h3>${esc(c)}</h3><div class="tags">${tags.map((t) => `<span class="tag ${t === "VIP" ? "vip" : ""}">${esc(t)}</span>`).join("")}</div></div>
        <div class="chips">${list.map((s) => {
          const v = voters(s.key), mine = v.some((p) => p.id === ME);
          return `<button class="chip c-${ME} ${mine ? "mine" : ""} ${v.length === N() ? "all" : ""} ${s.sold_out ? "sold" : ""}" data-k="${esc(s.key)}" aria-pressed="${mine}">
            <span class="t"><span class="box"></span>${esc(s.time)}</span>
            <span class="aud">${esc(room(s.auditorium) || s.tags.filter((t) => t !== "VIP").join(" ") || "szinkronos")}${s.sold_out ? " · telt ház" : ""}</span>
            <span class="dots">${v.map((p) => `<i class="c-${p.id}" title="${esc(p.name)}"></i>`).join("")}</span></button>`;
        }).join("")}</div>
        ${list[0].link ? `<a class="buy" href="${esc(list[0].link)}" target="_blank" rel="noopener">Jegyvásárlás a Cinema City oldalán ↗</a>` : ""}</section>`;
    }).join("") : `<div class="card empty">A ${esc(rel.title)} szinkronos vetítései még nincsenek meghirdetve (bemutató: ${rel.release.slice(5).replace("-", "/")}).<br>Amint a Cinema City kiteszi őket, itt megjelennek.</div>`;
    // eredmény
    const rows = [];
    S.shows.forEach((s) => { const v = voters(s.key); if (v.length >= 2) rows.push({s, v}); });
    rows.sort((a, b) => b.v.length - a.v.length || (a.s.day + a.s.time).localeCompare(b.s.day + b.s.time));
    const full = rows.filter((r) => r.v.length === N()).length;
    $("result-sub").textContent = full ? `${full} időpont jó mindenkinek.` : rows.length ? "Még nincs olyan időpont, ami mindenkinek jó. A legközelebbiek:" : "Ha legalább ketten ugyanazt jelölitek, itt megjelenik.";
    $("matches").innerHTML = rows.slice(0, 8).map(({s, v}) => {
      const i = dayInfo(s.day), f = S.films.find((x) => x.id === s.film);
      return `<div class="match"><span class="when">${i.w} ${i.m}/${i.n} ${esc(s.time)}</span><span class="where">${esc(f.title)}<br><span>${esc(short(s.cinema_name))}${s.auditorium ? " · " + esc(room(s.auditorium)) : ""}</span></span><span class="n ${v.length === N() ? "" : "part"}">${v.length === N() ? "★ mind" : v.map((p) => esc(p.name)).join(" + ")}</span></div>`;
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
    $("note").textContent = "Csak a magyar szinkronos vetítések, a Cinema City Allee és Aréna (VIP termekkel együtt) műsorából. " +
      (upd ? `Műsor frissítve: ${upd}.` : "A műsort pár óránként automatikusan frissítjük.");
  }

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
