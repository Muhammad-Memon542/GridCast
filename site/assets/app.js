// GridCast site: loads the public forecast log and the results file, then draws everything.
import { CONFIG } from "../config.js";

const preview = ["localhost", "127.0.0.1", "[::1]"].includes(location.hostname);
const LOG = preview ? CONFIG.previewLogBase : CONFIG.logBase;
const TZ = "America/Toronto";
const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)").matches;
const $ = (id) => document.getElementById(id);
const NS = "http://www.w3.org/2000/svg";

// ------------------------------------------------------------------ helpers
async function getJSON(url) {
  try {
    const res = await fetch(url, { cache: "no-store" });
    return res.ok ? await res.json() : null;
  } catch {
    return null;
  }
}
const set = (id, v) => { const n = $(id); if (n) n.textContent = v; };
const money = (v, d = 1) => (v == null || Number.isNaN(v) ? "–" : `$${v.toFixed(d)}`);
const pct = (v, d = 1) => (v == null ? "–" : `${(v * 100).toFixed(d)}%`);
const mean = (xs) => xs.reduce((a, b) => a + b, 0) / xs.length;
const clock = (iso) => new Intl.DateTimeFormat("en-CA", { timeZone: TZ, hour: "2-digit", minute: "2-digit", hour12: false }).format(new Date(iso));
const dayName = (d, o = { weekday: "long", month: "long", day: "numeric" }) =>
  new Date(`${d}T12:00:00Z`).toLocaleDateString("en-CA", { ...o, timeZone: "UTC" });
// IESO hour-ending 1 of day D starts at D 00:00 EST = D 05:00 UTC.
const estParts = (ts) => {
  const t = new Date(new Date(ts).getTime() - 5 * 3600e3);
  return { day: t.toISOString().slice(0, 10), he: t.getUTCHours() + 1 };
};
function el(tag, attrs = {}, parent) {
  const n = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v);
  if (parent) parent.appendChild(n);
  return n;
}
function linear([d0, d1], [r0, r1]) {
  const f = (v) => r0 + ((v - d0) / (d1 - d0 || 1)) * (r1 - r0);
  f.invert = (y) => d0 + ((y - r0) / (r1 - r0)) * (d1 - d0);
  return f;
}
function niceStep(span, target = 5) {
  const raw = span / target;
  const mag = 10 ** Math.floor(Math.log10(raw));
  return [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= raw) || raw;
}
function svgFor(container) {
  container.replaceChildren();
  const w = container.clientWidth || 640;
  const h = container.clientHeight || 300;
  const svg = el("svg", { viewBox: `0 0 ${w} ${h}`, preserveAspectRatio: "none" }, container);
  return { svg, w, h };
}
function tipFor(container) {
  const tip = document.createElement("div");
  tip.className = "chart-tip";
  tip.hidden = true;
  container.appendChild(tip);
  return tip;
}
function onResize(container, draw) {
  let last = container.clientWidth;
  new ResizeObserver(() => {
    if (Math.abs(container.clientWidth - last) > 4) { last = container.clientWidth; draw(); }
  }).observe(container);
}

// ---------------------------------------------------------- forecast chart
function quantile(hour, levels, tau) {
  return hour.quantiles[levels.indexOf(tau)];
}

function fanChart(container, fc, actuals) {
  const draw = () => {
    const { svg, w, h } = svgFor(container);
    const m = { t: 12, r: 14, b: 30, l: 48 };
    const L = fc.quantile_levels;
    const H = fc.hours;
    const lo = Math.min(...H.map((x) => quantile(x, L, 0.01)), ...actuals.filter(Boolean));
    const hi = Math.max(...H.map((x) => quantile(x, L, 0.99)), ...actuals.filter(Boolean));
    const step = niceStep(hi - lo, 5);
    const y0 = Math.floor(lo / step) * step;
    const y1 = Math.ceil(hi / step) * step;
    const x = linear([1, 24], [m.l, w - m.r]);
    const y = linear([y0, y1], [h - m.b, m.t]);
    const ax = el("g", { class: "axis" }, svg);
    for (let v = y0; v <= y1 + 1e-9; v += step) {
      el("line", { x1: m.l, x2: w - m.r, y1: y(v), y2: y(v), class: "gridline" }, ax);
      el("text", { x: m.l - 8, y: y(v) + 4, "text-anchor": "end" }, ax).textContent = `$${Math.round(v)}`;
    }
    for (const he of [1, 4, 8, 12, 16, 20, 24]) {
      el("text", { x: x(he), y: h - 9, "text-anchor": "middle" }, ax).textContent = `${he}:00`;
    }
    const band = (a, b, color) => {
      const top = H.map((hr, i) => `${x(i + 1)},${y(quantile(hr, L, b))}`);
      const bot = H.map((hr, i) => `${x(i + 1)},${y(quantile(hr, L, a))}`).reverse();
      el("polygon", { points: [...top, ...bot].join(" "), fill: color }, svg);
    };
    const css = (n) => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
    band(0.01, 0.99, css("--band-98"));
    band(0.05, 0.95, css("--band-90"));
    band(0.25, 0.75, css("--band-50"));
    el("polyline", {
      points: H.map((hr, i) => `${x(i + 1)},${y(quantile(hr, L, 0.5))}`).join(" "),
      fill: "none", stroke: css("--gold"), "stroke-width": 2.2, "stroke-linejoin": "round",
    }, svg);
    const act = actuals.map((v, i) => (v == null ? null : [x(i + 1), y(v)])).filter(Boolean);
    if (act.length) {
      el("polyline", { points: act.map((p) => p.join(",")).join(" "), fill: "none", stroke: "rgba(230,237,246,.45)", "stroke-width": 1 }, svg);
      for (const [px, py] of act) el("circle", { cx: px, cy: py, r: 3.2, fill: "#e6edf6" }, svg);
    }
    // Hover readout, snapped to the hour.
    const cross = el("line", { y1: m.t, y2: h - m.b, stroke: "rgba(230,237,246,.35)", "stroke-dasharray": "3 3", visibility: "hidden" }, svg);
    const tip = tipFor(container);
    const hit = el("rect", { x: m.l, y: m.t, width: w - m.l - m.r, height: h - m.t - m.b, fill: "transparent" }, svg);
    const show = (evt) => {
      const r = container.getBoundingClientRect();
      const he = Math.max(1, Math.min(24, Math.round(x.invert(((evt.clientX - r.left) / r.width) * w))));
      const hr = H[he - 1];
      cross.setAttribute("x1", x(he)); cross.setAttribute("x2", x(he)); cross.setAttribute("visibility", "visible");
      const a = actuals[he - 1];
      tip.innerHTML = `Hour ending ${he}:00 EST<br>Median <b>${money(quantile(hr, L, 0.5))}</b><br>90%: ${money(quantile(hr, L, 0.05))} – ${money(quantile(hr, L, 0.95))}${a == null ? "" : `<br>Actual ${money(a)}`}`;
      tip.style.left = `${(x(he) / w) * 100}%`;
      tip.style.top = `${(y(quantile(hr, L, 0.95)) / h) * 100}%`;
      tip.hidden = false;
    };
    hit.addEventListener("pointermove", show);
    hit.addEventListener("pointerleave", () => { tip.hidden = true; cross.setAttribute("visibility", "hidden"); });
  };
  draw();
  onResize(container, draw);
}

// --------------------------------------------------------- daily CRPS bars
function dailyBars(container, daily, reference) {
  const draw = () => {
    const { svg, w, h } = svgFor(container);
    const m = { t: 10, r: 8, b: 26, l: 34 };
    const ymax = Math.ceil(Math.max(reference * 1.2, ...daily.map((d) => d.crps)));
    const x = linear([0, daily.length], [m.l, w - m.r]);
    const y = linear([0, ymax], [h - m.b, m.t]);
    const ax = el("g", { class: "axis" }, svg);
    for (let v = 0; v <= ymax; v += ymax > 8 ? 4 : 2) {
      el("line", { x1: m.l, x2: w - m.r, y1: y(v), y2: y(v), class: "gridline" }, ax);
      el("text", { x: m.l - 6, y: y(v) + 4, "text-anchor": "end" }, ax).textContent = v;
    }
    const first = daily[0]?.target_day;
    const last = daily[daily.length - 1]?.target_day;
    if (first) el("text", { x: m.l, y: h - 8 }, ax).textContent = dayName(first, { month: "short", day: "numeric" });
    if (last) el("text", { x: w - m.r, y: h - 8, "text-anchor": "end" }, ax).textContent = dayName(last, { month: "short", day: "numeric" });
    const bw = Math.max(1.5, (w - m.l - m.r) / daily.length - 2);
    const tip = tipFor(container);
    daily.forEach((d, i) => {
      const r = el("rect", {
        x: x(i) + 1, y: y(d.crps), width: bw, height: y(0) - y(d.crps), rx: 1.5,
        fill: d.coverage_90 < 0.75 ? "rgba(248,113,113,.85)" : "rgba(56,189,248,.8)",
      }, svg);
      r.addEventListener("pointerenter", () => {
        tip.innerHTML = `${dayName(d.target_day, { weekday: "short", month: "short", day: "numeric" })}<br>CRPS <b>${d.crps.toFixed(2)}</b> · MAE ${money(d.mae)}<br>${Math.round(d.coverage_90 * 24)}/24 inside 90%`;
        tip.style.left = `${((x(i) + bw / 2) / w) * 100}%`;
        tip.style.top = `${(y(d.crps) / h) * 100}%`;
        tip.hidden = false;
      });
      r.addEventListener("pointerleave", () => { tip.hidden = true; });
    });
    el("line", { x1: m.l, x2: w - m.r, y1: y(reference), y2: y(reference), stroke: "#fbbf24", "stroke-dasharray": "5 4", "stroke-width": 1.4 }, svg);
  };
  draw();
  onResize(container, draw);
}

// --------------------------------------------------------- RQ1 placebo strips
function placeboStrips(container, site) {
  const rows = [
    { key: "chow_f_mean", label: "Price level" },
    { key: "chow_f_log_sd", label: "Within-day volatility" },
  ];
  const draw = () => {
    const { svg, w, h } = svgFor(container);
    const m = { l: 6, r: 10 };
    const rowH = h / rows.length;
    rows.forEach((row, k) => {
      const vals = site.rq1_placebo.statistics.map((s) => s[row.key]);
      const obs = site.rq1.observed[row.key];
      const p = site.rq1.p_values[row.key];
      const x = linear([0, Math.max(obs, ...vals) * 1.04], [m.l, w - m.r]);
      const cy = k * rowH + rowH * 0.58;
      el("text", { x: m.l, y: k * rowH + 16, fill: "#8a9bb0", "font-size": 12, "font-family": "Inter, sans-serif" }, svg).textContent = row.label;
      el("text", { x: w - m.r, y: k * rowH + 16, fill: p < 0.05 ? "#fbbf24" : "#8a9bb0", "font-size": 11.5, "font-family": "JetBrains Mono, monospace", "text-anchor": "end" }, svg).textContent = `p = ${p.toFixed(p < 0.05 ? 3 : 2)}`;
      el("line", { x1: m.l, x2: w - m.r, y1: cy, y2: cy, stroke: "rgba(148,163,184,.2)" }, svg);
      vals.forEach((v, i) => el("circle", { cx: x(v), cy: cy + ((i % 5) - 2) * 3.2, r: 3, fill: "rgba(148,163,184,.55)" }, svg));
      el("line", { x1: x(obs), x2: x(obs), y1: cy - 18, y2: cy + 18, stroke: "#fbbf24", "stroke-width": 2.5 }, svg);
      el("text", { x: x(obs), y: cy + 32, fill: "#fbbf24", "font-size": 10.5, "font-family": "JetBrains Mono, monospace", "text-anchor": x(obs) > w * 0.85 ? "end" : "middle" }, svg).textContent = "go-live";
    });
  };
  draw();
  onResize(container, draw);
}

// ------------------------------------------------------------------- sections
function renderHero(fc) {
  set("hero-day", `Forecast for ${dayName(fc.target_day, { weekday: "short", month: "short", day: "numeric" })}`);
  const host = $("scene-hero");
  const L = fc.quantile_levels;
  const readout = $("hero-readout");
  const showHour = (i) => {
    if (i == null) { readout.hidden = true; return; }
    const hr = fc.hours[i];
    readout.innerHTML = `Hour ending ${hr.hour_ending}:00 EST<br>Median <b>${money(quantile(hr, L, 0.5))}</b> · 90%: ${money(quantile(hr, L, 0.05), 0)}–${money(quantile(hr, L, 0.95), 0)}`;
    readout.hidden = false;
  };
  mount3D(host, (m) => m.mountLandscape(host, fc, { onHover: showHour }), () => {
    $("hero-hint").hidden = true;
    const box = document.createElement("div");
    box.className = "scene-fallback";
    const chart = document.createElement("div");
    chart.className = "chart";
    box.appendChild(chart);
    host.appendChild(box);
    fanChart(chart, fc, []);
  });
}

let scenesModule;
function mount3D(host, mount, fallback) {
  const ok = (() => {
    try {
      const c = document.createElement("canvas");
      return !!(c.getContext("webgl2") || c.getContext("webgl"));
    } catch { return false; }
  })();
  if (!ok) return fallback();
  // Load three.js only when the scene is near the viewport.
  const io = new IntersectionObserver(async ([e]) => {
    if (!e.isIntersecting) return;
    io.disconnect();
    try {
      scenesModule ||= await import("./scenes.js");
      mount(scenesModule);
    } catch (err) {
      console.warn("3D scene unavailable", err);
      fallback();
    }
  }, { rootMargin: "300px" });
  io.observe(host);
}

function renderForecast(fc, sc) {
  const L = fc.quantile_levels;
  const med = fc.hours.map((h) => quantile(h, L, 0.5));
  set("fc-day", dayName(fc.target_day));
  set("fc-issued", clock(fc.issued_at_utc));
  set("fc-published", fc.published_at_utc ? clock(fc.published_at_utc) : "–");
  const path = fc.target_day.replaceAll("-", "/").slice(0, 7);
  $("fc-record").href = `${CONFIG.logRepo}/blob/main/forecasts/${path}/${fc.target_day}.json`;
  set("fc-avg", money(mean(med)));
  const iMax = med.indexOf(Math.max(...med));
  const iMin = med.indexOf(Math.min(...med));
  set("fc-peak", money(med[iMax]));
  set("fc-peak-note", `hour ending ${iMax + 1}:00`);
  set("fc-low", money(med[iMin]));
  set("fc-low-note", `hour ending ${iMin + 1}:00`);

  // Actual prices for this day, if it has been scored.
  const actuals = Array(24).fill(null);
  for (const h of sc?.recent_hours || []) {
    const { day, he } = estParts(h.ts_utc);
    if (day === fc.target_day && h.actual != null) actuals[he - 1] = h.actual;
  }
  const have = actuals.filter((v) => v != null).length;
  const scoredDay = (sc?.daily || []).find((d) => d.target_day === fc.target_day);
  if (have && scoredDay) {
    $("fc-actual-key").hidden = false;
    set("fc-status-label", "Result");
    set("fc-status", `CRPS ${scoredDay.crps.toFixed(2)}`);
    set("fc-status-note", `${Math.round(scoredDay.coverage_90 * 24)}/24 hours inside the 90% interval`);
  } else {
    set("fc-status-label", "Scoring");
    set("fc-status", "≈14:20");
    set("fc-status-note", "after IESO publishes prices");
  }
  fanChart($("fc-chart"), fc, actuals);

  const t = document.createElement("table");
  t.className = "table";
  t.innerHTML = `<thead><tr><th>Hour ending</th><th>5%</th><th>25%</th><th>Median</th><th>75%</th><th>95%</th>${have ? "<th>Actual</th>" : ""}</tr></thead>`;
  const tb = t.createTBody();
  fc.hours.forEach((h, i) => {
    const r = tb.insertRow();
    const cells = [`${h.hour_ending}:00`, ...[0.05, 0.25, 0.5, 0.75, 0.95].map((q) => money(quantile(h, L, q))), ...(have ? [money(actuals[i])] : [])];
    for (const c of cells) r.insertCell().textContent = c;
  });
  $("fc-table").replaceChildren(t);
}

function nextIssueText() {
  const parts = Object.fromEntries(new Intl.DateTimeFormat("en-CA", { timeZone: TZ, hour: "2-digit", minute: "2-digit", hour12: false })
    .formatToParts(new Date()).map((p) => [p.type, p.value]));
  const now = (+parts.hour % 24) * 60 + +parts.minute;
  let mins = 9 * 60 - now;
  if (mins <= 0) mins += 24 * 60;
  return `next forecast in ${Math.floor(mins / 60)}h ${String(mins % 60).padStart(2, "0")}m`;
}

function renderTrack(sc) {
  const show = (win) => {
    const s = sc[win];
    set("tr-crps", s ? s.crps.toFixed(2) : "–");
    set("tr-mae", s ? money(s.mae, 2) : "–");
    set("tr-c80", s ? pct(s.coverage_80) : "–");
    set("tr-c90", s ? pct(s.coverage_90) : "–");
  };
  for (const b of document.querySelectorAll(".seg button")) {
    b.addEventListener("click", () => {
      for (const o of document.querySelectorAll(".seg button")) o.setAttribute("aria-selected", String(o === b));
      show(b.dataset.win);
    });
  }
  show("since_start");
  dailyBars($("tr-daily"), sc.daily || [], 3.82);

  // Group the scorecard's recent hours into the last 14 complete days.
  const byDay = new Map();
  for (const h of sc.recent_hours || []) {
    const { day, he } = estParts(h.ts_utc);
    if (!byDay.has(day)) byDay.set(day, []);
    byDay.get(day).push({ he, q05: h.q05, q50: h.q50, q95: h.q95, actual: h.actual });
  }
  const crpsBy = new Map((sc.daily || []).map((d) => [d.target_day, d]));
  const days = [...byDay.entries()]
    .filter(([, hs]) => hs.length === 24 && hs.every((h) => h.actual != null))
    .sort(([a], [b]) => (a < b ? -1 : 1))
    .slice(-14)
    .map(([day, hours]) => ({ day, label: dayName(day, { month: "short", day: "numeric" }), hours: hours.sort((a, b) => a.he - b.he) }));
  const host = $("scene-ridges");
  if (!days.length) { host.hidden = true; return; }
  const readout = $("ridge-readout");
  const onHover = (i) => {
    if (i == null) { readout.hidden = true; return; }
    const d = days[i];
    const inside = d.hours.filter((h) => h.actual >= h.q05 && h.actual <= h.q95).length;
    const s = crpsBy.get(d.day);
    readout.innerHTML = `${dayName(d.day, { weekday: "long", month: "short", day: "numeric" })}<br>${s ? `CRPS <b>${s.crps.toFixed(2)}</b> · ` : ""}${inside}/24 inside 90% · avg ${money(mean(d.hours.map((h) => h.actual)))}`;
    readout.hidden = false;
  };
  mount3D(host, (m) => m.mountRidges(host, days, { onHover }), () => {
    host.querySelector(".scene-hud").hidden = true;
    const p = document.createElement("p");
    p.className = "scene-fallback";
    p.textContent = "This 3D view needs WebGL. The daily scores are shown alongside.";
    host.appendChild(p);
  });
}

function renderBattery(b) {
  if (!b || !b.strategies) return;
  const s = b.strategies;
  const rows = [
    ["Perfect foresight (the ceiling)", s.perfect_foresight, "ceiling"],
    ["Full forecast, 48-hour plan", s[b.best], "us"],
    ["Rule of thumb on our forecast", s.rule_of_thumb, ""],
    ["Median forecast, 24-hour plan", s.median, ""],
    ["Yesterday's prices, 24-hour plan", b.naive_forecast_24h, ""],
  ];
  const top = s.perfect_foresight.revenue_per_mw_year;
  const list = $("fi-bat-bars");
  list.replaceChildren(...rows.map(([label, v, kind]) => {
    const li = document.createElement("li");
    if (kind) li.className = kind;
    const name = document.createElement("span");
    name.className = "bars-label";
    name.textContent = label;
    const track = document.createElement("span");
    track.className = "bars-track";
    const bar = document.createElement("span");
    bar.className = "bars-fill";
    bar.style.width = `${(100 * v.revenue_per_mw_year) / top}%`;
    track.appendChild(bar);
    const value = document.createElement("span");
    value.className = "bars-value mono";
    value.textContent = `$${(v.revenue_per_mw_year / 1000).toFixed(1)}k`;
    li.append(name, track, value);
    return li;
  }));
  const dollars = (v) => `$${Math.round(v).toLocaleString("en-CA")}`;
  set("fi-bat-pf", pct(s[b.best].share_of_perfect_foresight, 0));
  set("fi-bat-gain", dollars(b.vs_median.per_day));
  set("fi-bat-hor", pct(b.horizon.per_day / b.vs_median.per_day, 0));
  set("fi-bat-dist", dollars(b.distribution.per_day));
  set("fi-bat-ci", b.distribution.ci95.map(dollars).join(" to "));
  set("fi-bat-naive", dollars(b.forecast.per_day));
  $("fi-battery").hidden = false;
}

function renderFindings(site) {
  placeboStrips($("fi-placebo"), site);
  set("fi-p-vol", `p = ${site.rq1.p_values.chow_f_log_sd.toFixed(3)}`);
  set("fi-p-lvl", `p = ${site.rq1.p_values.chow_f_mean.toFixed(2)}`);
  set("fi-before", money(site.rq1.daily_mean.before));
  set("fi-after", money(site.rq1.daily_mean.after));

  const test = site.rq2_test && site.rq2_test.models ? site.rq2_test : null;
  const models = (test ? test.models : site.validation.models).map((m) => ({ ...m, model: m.model.replace("+cqr", "") }));
  // the headline numbers below compare the specialists only; the table also shows RQ2's other side
  const shown = test && site.rq2_tsfm && site.rq2_tsfm.models ? [...models, ...site.rq2_tsfm.models] : models;
  const best = Math.min(...shown.map((m) => m.crps));
  const worst = Math.max(...shown.map((m) => m.crps));
  const t = $("fi-val");
  t.innerHTML = "<thead><tr><th>Model</th><th>CRPS</th><th>MAE</th><th title=\"Share of prices inside the 90% interval\">Cov.</th><th title=\"Mean width of the 90% interval, $/MWh\">Width</th></tr></thead>";
  const tb = t.createTBody();
  for (const m of [...shown].sort((a, b) => a.crps - b.crps)) {
    const r = tb.insertRow();
    if (m.crps === best) r.className = "best";
    r.insertCell().textContent = m.label;
    const c = r.insertCell();
    c.textContent = m.crps.toFixed(2);
    const bar = document.createElement("span");
    bar.className = "bar";
    bar.style.width = `${(m.crps / worst) * 26}px`;
    if (m.crps !== best) bar.style.background = "rgba(148,163,184,.5)";
    c.appendChild(bar);
    r.insertCell().textContent = m.mae.toFixed(2);
    r.insertCell().textContent = pct(m.coverage_90);
    r.insertCell().textContent = m.width_90.toFixed(1);
  }
  const by = Object.fromEntries(models.map((m) => [m.model, m.crps]));
  if (shown.length > models.length) {
    const [ts, mix] = site.rq2_tsfm.models;
    set("fi-ts-gain", pct(1 - ts.crps / by[site.rq2_tsfm.specialist], 0));
    set("fi-ts-p", site.rq2_tsfm.versus[site.rq2_tsfm.specialist].holm_p.toFixed(4));
    set("fi-ts-cov", pct(ts.coverage_90, 0));
    set("fi-ts-blend", pct(mix.coverage_90, 0));
  }
  const gains = ["sarimax", "lear", "naive_d1"].filter((k) => by[k]).map((k) => 1 - by.lgbm / by[k]);
  if (test) {
    const w = test.window;
    const fmt = (d) => new Date(d + "T12:00:00Z").toLocaleDateString("en-CA", { month: "long", year: "numeric", timeZone: "UTC" });
    set("fi-window", `${w.days} days, ${fmt(w.start)} to ${fmt(w.end)}`);
    const fair = test.o3 && test.o3["published DA as RT forecast"];
    if (fair) {
      set("fi-o3-us", money(fair.mae_ours));
      set("fi-o3-op", money(fair.mae_operator));
      set("fi-o3-da", money(fair.mae_published_da));
    }
    const width = Object.fromEntries(models.map((m) => [m.model.replace("+cqr", ""), m.width_90]));
    const sharper = ["sarimax", "lear", "naive_d1"].filter((k) => width[k]).map((k) => 1 - width.lgbm / width[k]);
    if (sharper.length) set("k-sharp", `${Math.round(Math.min(...sharper) * 100)}–${Math.round(Math.max(...sharper) * 100)}%`);
  }
  if (gains.length) set("k-skill", `${Math.round(Math.min(...gains) * 100)}–${Math.round(Math.max(...gains) * 100)}%`);

  renderBattery(site.rq4);

  const pr = site.preregistration;
  if (pr) {
    set("pr-date", pr.registered);
    set("pr-tag", pr.tag);
    set("pr-commit", pr.commit.slice(0, 7));
    set("pr-sha", pr.sha256);
  }
}

function renderKpis(sc) {
  if (!sc) return;
  set("k-days", String(sc.published_days));
  if (sc.published_days !== (sc.daily || []).length) set("k-days-label", "daily forecasts published and scored");
  set("k-cov", pct(sc.since_start.coverage_90));
}

function bibtex() {
  const bib = `@techreport{memon2026gridcast,
  author      = {Memon, Muhammad},
  title       = {Probabilistic Forecasting of Ontario Day-Ahead Electricity Prices after Market Renewal: A Pre-registered Study},
  institution = {Department of Statistical Sciences, University of Toronto},
  type        = {Technical report},
  number      = {Version 4.0},
  year        = {2026},
  month       = dec,
  url         = {https://gridcast.muhammadmemon.ca/report/GridCast_Technical_Report.pdf}
}`;
  const pre = $("bibtex");
  pre.textContent = bib;
  $("cite-btn").addEventListener("click", async () => {
    pre.hidden = false;
    try {
      await navigator.clipboard.writeText(bib);
      $("cite-btn").textContent = "Copied";
    } catch {
      $("cite-btn").textContent = "Select and copy below";
    }
    setTimeout(() => { $("cite-btn").textContent = "Copy BibTeX"; }, 2500);
  });
}

function reveal() {
  const nodes = document.querySelectorAll(".panel, .finding, .report, .pipeline, .prereg");
  if (reducedMotion || !("IntersectionObserver" in window)) return;
  const io = new IntersectionObserver((es) => {
    for (const e of es) if (e.isIntersecting) { e.target.classList.add("in"); io.unobserve(e.target); }
  }, { threshold: 0.08 });
  for (const n of nodes) { n.classList.add("reveal"); io.observe(n); }
}

// ------------------------------------------------------------------- main
async function main() {
  if (preview) $("preview-flag").hidden = false;
  reveal();
  bibtex();
  const [latest, sc, site] = await Promise.all([
    getJSON(`${LOG}latest.json`), getJSON(`${LOG}scorecard.json`), getJSON("data/site.json"),
  ]);
  if (latest) {
    renderHero(latest);
    renderForecast(latest, sc);
    if (latest.attribution) $("n-gs").textContent = latest.attribution;
  } else {
    set("hero-day", "The forecast log could not be reached");
    set("fc-day", "–");
  }
  if (sc) {
    renderKpis(sc);
    renderTrack(sc);
    if (sc.notice) set("n-ieso", sc.notice);
    const status = $("fc-status-note");
    if ($("fc-status-label").textContent === "Result") {
      const tick = () => { status.textContent = `${status.dataset.base} · ${nextIssueText()}`; };
      status.dataset.base = status.textContent;
      tick();
      setInterval(tick, 30_000);
    }
  }
  if (site) renderFindings(site);
}

main();
