import { CONFIG } from "../config.js";
import { bandChart, barChart, columnChart, dayGrid, fmtPrice, raceChart, reliabilityChart, stripPlot, torontoDay, torontoHour } from "./charts.js";

const preview = ["localhost", "127.0.0.1", "[::1]"].includes(location.hostname);
const logBase = preview ? CONFIG.previewLogBase : CONFIG.logBase;

// ---------------------------------------------------------------- theme toggle
function initTheme() {
  const btn = document.querySelector(".theme-toggle");
  const order = ["system", "light", "dark"];
  let mode = "system";
  try { mode = localStorage.getItem("gridcast-theme") || "system"; } catch { /* storage blocked */ }
  const apply = () => {
    if (mode === "system") document.documentElement.removeAttribute("data-theme");
    else document.documentElement.setAttribute("data-theme", mode);
    if (btn) btn.textContent = `Theme: ${mode}`;
  };
  apply();
  btn?.addEventListener("click", () => {
    mode = order[(order.indexOf(mode) + 1) % order.length];
    try { localStorage.setItem("gridcast-theme", mode); } catch { /* storage blocked */ }
    apply();
    location.reload(); // charts read colour tokens at draw time
  });
}

async function getJSON(url) {
  const res = await fetch(url, { cache: "no-store" });
  if (!res.ok) throw new Error(`${url}: ${res.status}`);
  return res.json();
}

function text(id, value) {
  const node = document.getElementById(id);
  if (node) node.textContent = value;
}

function table(container, headers, rows) {
  const t = document.createElement("table");
  const head = t.createTHead().insertRow();
  for (const h of headers) {
    const th = document.createElement("th");
    th.textContent = h;
    head.appendChild(th);
  }
  const body = t.createTBody();
  for (const r of rows) {
    const tr = body.insertRow();
    for (const cell of r) tr.insertCell().textContent = cell;
  }
  container.replaceChildren(t);
}

function css(name) {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}

// ------------------------------------------------------------------ home page
const BANDS = () => [
  { key: "b98", label: "98% range", color: css("--band-98") },
  { key: "b90", label: "90% range", color: css("--band-90") },
  { key: "b50", label: "50% range", color: css("--band-50") },
];
const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)").matches;
const mean = (xs) => xs.reduce((a, b) => a + b, 0) / xs.length;
const dayText = (d, opts = { weekday: "short", month: "short", day: "numeric" }) =>
  new Date(`${d}T12:00:00Z`).toLocaleDateString("en-CA", { ...opts, timeZone: "UTC" });

async function getOptional(url) {
  try { return await getJSON(url); } catch { return null; }
}

async function homePage() {
  if (preview) document.getElementById("preview-flag").hidden = false;
  const [latest, sc, site] = await Promise.all([
    getOptional(`${logBase}latest.json`), getOptional(`${logBase}scorecard.json`), getOptional("data/site.json"),
  ]);
  if (latest) {
    renderHero(latest);
    renderForecast(latest, sc);
  } else {
    document.getElementById("forecast-body").replaceChildren(Object.assign(document.createElement("div"), {
      className: "empty", textContent: "The first public forecast has not been published yet.",
    }));
    text("hero-caption", "The first forecast appears here after 9:00 a.m. Toronto time.");
  }
  renderStats(latest, sc, site);
  renderTrackRecord(sc, latest);
  renderFindings(site, sc);
  startCountdown();
  initReveal();
}

/** Actual prices for the forecast's hours, keyed by ts_utc, from the scorecard's hourly rows. */
function actualsFor(f, sc) {
  const byTs = new Map();
  for (const h of sc?.recent_hours || []) {
    if (h.actual !== null && h.actual !== undefined) byTs.set(new Date(h.ts_utc).getTime(), h.actual);
  }
  return f.hours.map((h) => byTs.get(new Date(h.ts_utc).getTime()) ?? null);
}

function forecastPoints(f, sc) {
  const lv = f.quantile_levels;
  const at = (q) => lv.findIndex((v) => Math.abs(v - q) < 1e-9);
  const idx = { q01: at(0.01), q05: at(0.05), q25: at(0.25), q50: at(0.5), q75: at(0.75), q95: at(0.95), q99: at(0.99) };
  const actuals = actualsFor(f, sc);
  return f.hours.map((h, i) => ({
    ts: h.ts_utc,
    he: h.hour_ending,
    median: h.quantiles[idx.q50],
    actual: actuals[i],
    bands: { b98: [h.quantiles[idx.q01], h.quantiles[idx.q99]], b90: [h.quantiles[idx.q05], h.quantiles[idx.q95]], b50: [h.quantiles[idx.q25], h.quantiles[idx.q75]] },
  }));
}

function renderHero(f) {
  // the forecast alone: the comparison with actual prices has its own section
  const points = forecastPoints(f, null);
  bandChart(document.getElementById("hero-chart"), { points, bands: BANDS(), height: 250 });
  const published = new Date(f.published_at_utc || f.issued_at_utc).toLocaleTimeString("en-CA", { hour: "numeric", minute: "2-digit", timeZone: "America/Toronto" });
  text("hero-caption", `Forecast for ${torontoDay(`${f.target_day}T12:00:00Z`)}: 24 hourly prices with 50%, 90% and 98% ranges, published at ${published} Toronto time. Hover or use the arrow keys to read it.`);
}

function renderForecast(f, sc) {
  const points = forecastPoints(f, sc);
  const avg = mean(points.map((p) => p.median));
  const peak = points.reduce((a, b) => (b.median > a.median ? b : a));
  const low = points.reduce((a, b) => (b.median < a.median ? b : a));
  text("fc-day", torontoDay(`${f.target_day}T12:00:00Z`));
  text("fc-avg", fmtPrice(avg));
  text("fc-peak", fmtPrice(peak.median));
  text("fc-peak-note", `${torontoHour(peak.ts, { minute: "2-digit" })} · 90% range ${fmtPrice(peak.bands.b90[0])}–${fmtPrice(peak.bands.b90[1])}`);
  text("fc-low", fmtPrice(low.median));
  text("fc-low-note", `${torontoHour(low.ts, { minute: "2-digit" })} · 90% range ${fmtPrice(low.bands.b90[0])}–${fmtPrice(low.bands.b90[1])}`);
  text("fc-issued", new Date(f.issued_at_utc).toLocaleString("en-CA", { dateStyle: "medium", timeStyle: "short", timeZone: "America/Toronto" }));
  const record = document.getElementById("fc-record");
  if (record) {
    const [y, mo] = f.target_day.split("-");
    record.href = preview ? "#" : `${CONFIG.logRepo}/commits/main/forecasts/${y}/${mo}/${f.target_day}.json`;
  }
  bandChart(document.getElementById("fc-chart"), { points, bands: BANDS() });
  const scored = points.filter((p) => p.actual !== null);
  const headers = ["Hour (Toronto)", "HE (EST)", "Median", "50% range", "90% range", "98% range"];
  if (scored.length) headers.push("Actual");
  table(document.getElementById("fc-table"), headers,
    points.map((p) => {
      const row = [torontoHour(p.ts, { minute: "2-digit" }), String(p.he), fmtPrice(p.median),
        `${fmtPrice(p.bands.b50[0])}–${fmtPrice(p.bands.b50[1])}`, `${fmtPrice(p.bands.b90[0])}–${fmtPrice(p.bands.b90[1])}`,
        `${fmtPrice(p.bands.b98[0])}–${fmtPrice(p.bands.b98[1])}`];
      if (scored.length) row.push(p.actual === null ? "–" : fmtPrice(p.actual));
      return row;
    }));
  if (scored.length) {
    document.getElementById("fc-actual-key").hidden = false;
    const result = document.getElementById("fc-result");
    result.textContent = dayVerdict(points, scored.length < points.length ? ` (${scored.length} of ${points.length} hours published so far)` : "");
    result.hidden = false;
  }
}

/** One sentence on how a day's forecast did against the actual prices. */
function dayVerdict(points, partial = "") {
  const scored = points.filter((p) => p.actual !== null);
  const inside = scored.filter((p) => p.actual >= p.bands.b90[0] && p.actual <= p.bands.b90[1]).length;
  const mae = mean(scored.map((p) => Math.abs(p.actual - p.median)));
  return `Actual prices are in${partial}: average ${fmtPrice(mean(scored.map((p) => p.actual)))} against a forecast of ${fmtPrice(mean(scored.map((p) => p.median)))}. `
    + `${inside} of ${scored.length} hours landed inside the 90% range, and the median was off by ${fmtPrice(mae)} per hour on average.`;
}

// --------------------------------------------------------------- headline stats
function countUp(node, to, format) {
  if (!node) return;
  if (reducedMotion) { node.textContent = format(to); return; }
  const run = () => {
    const t0 = performance.now();
    const step = (t) => {
      const k = Math.min(1, (t - t0) / 1100);
      node.textContent = format(to * (1 - (1 - k) ** 3));
      if (k < 1) requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  };
  const io = new IntersectionObserver((entries) => {
    if (entries.some((e) => e.isIntersecting)) { io.disconnect(); run(); }
  });
  io.observe(node);
}

function renderStats(latest, sc, site) {
  const daily = sc?.daily || [];
  if (sc?.published_days) {
    // "in a row, none missed" only if published days run unbroken to the latest forecast
    const first = daily.length ? new Date(`${daily[0].target_day}T00:00:00Z`) : null;
    const last = latest ? new Date(`${latest.target_day}T00:00:00Z`) : null;
    const span = first && last ? Math.round((last - first) / 864e5) + 1 : null;
    countUp(document.getElementById("st-days"), sc.published_days, (v) => String(Math.round(v)));
    text("st-days-label", span === sc.published_days ? "daily forecasts in a row, none missed" : "daily forecasts published and scored");
  }
  const t = site?.rq2_test;
  const pick = (models, champLabel) => {
    const champ = models.find((m) => m.label === champLabel) || models[0];
    const naive = models.find((m) => m.label === "Yesterday's price");
    return champ && naive ? 1 - champ.crps / naive.crps : null;
  };
  let gain = null;
  let label = "";
  if (t?.models?.length) {
    gain = pick(t.models, t.champion);
    label = `lower forecast error (CRPS) than reusing yesterday's prices, over the ${t.window.days}-day test year`;
  } else if (site?.validation?.models?.length) {
    gain = pick(site.validation.models, "LightGBM + CQR");
    label = "lower forecast error (CRPS) than reusing yesterday's prices, on held-out months";
  }
  if (gain !== null) {
    countUp(document.getElementById("st-skill"), gain * 100, (v) => `${Math.round(v)}%`);
    text("st-skill-label", label);
  }
  if (sc?.since_start?.coverage_90 !== undefined) {
    countUp(document.getElementById("st-cov"), sc.since_start.coverage_90 * 100, (v) => `${Math.round(v)}%`);
  }
}

// ------------------------------------------------------------------- countdown
function startCountdown() {
  const node = document.getElementById("countdown");
  if (!node) return;
  const tick = () => {
    // Toronto wall clock now, and the UTC offset that applies today
    const now = new Date();
    const parts = Object.fromEntries(new Intl.DateTimeFormat("en-CA", {
      timeZone: "America/Toronto", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23",
    }).formatToParts(now).map((p) => [p.type, p.value]));
    const wall = Date.UTC(+parts.year, +parts.month - 1, +parts.day, +parts.hour, +parts.minute, +parts.second);
    const offset = wall - now.getTime();
    const nine = Date.UTC(+parts.year, +parts.month - 1, +parts.day, 9, 0, 0);
    const next = wall < nine ? nine : nine + 864e5;
    const mins = Math.max(0, Math.round((next - offset - now.getTime()) / 6e4));
    node.textContent = `Next forecast in ${Math.floor(mins / 60)} h ${String(mins % 60).padStart(2, "0")} min`;
  };
  tick();
  setInterval(tick, 30000);
}

// ---------------------------------------------------------------- track record
const CRPS_BINS = [2, 3, 4.5, 6.5];

function renderTrackRecord(sc, latest) {
  const body = document.getElementById("track-body");
  const scored = sc?.since_start?.days || 0;
  text("tr-published", sc ? String(sc.published_days) : "0");
  if (!sc || scored === 0) {
    text("tr-crps", "–"); text("tr-mae", "–"); text("tr-cov", "–");
    body.replaceChildren(Object.assign(document.createElement("div"), {
      className: "empty",
      textContent: "The track record starts with the first public forecast. Each day is scored once IESO publishes the actual day-ahead prices, roughly 13:30 Toronto time the day before delivery.",
    }));
    return;
  }
  const w = sc.last_30_days.days ? sc.last_30_days : sc.since_start;
  text("tr-crps", w.crps.toFixed(2));
  text("tr-mae", fmtPrice(w.mae));
  text("tr-cov", `${(w.coverage_90 * 100).toFixed(0)}%`);
  text("tr-notice", sc.notice || "");
  const daily = sc.daily || [];
  if (daily.length) {
    table(document.getElementById("tr-table"), ["Delivery day", "CRPS", "Average error of the median", "Hours inside the 90% range"],
      [...daily].reverse().slice(0, 30).map((d) => [dayText(d.target_day), d.crps.toFixed(2), fmtPrice(d.mae), `${(d.coverage_90 * 100).toFixed(0)}%`]));
    document.getElementById("tr-days").hidden = false;
  }
  if ((sc.recent_hours || []).length) renderExplorer(sc, latest);
  renderDiagnostics(sc);
}

function renderExplorer(sc, latest) {
  const explorer = document.getElementById("explorer");
  const daily = sc.daily || [];
  const byDay = new Map(daily.map((d) => [d.target_day, d]));
  const days = daily.map((d) => ({
    day: d.target_day, value: d.crps,
    extra: [{ value: fmtPrice(d.mae), label: "average error" }, { value: `${Math.round(d.coverage_90 * 24)} of 24`, label: "hours inside 90% range" }],
  }));
  if (latest && !byDay.has(latest.target_day)) days.push({ day: latest.target_day, value: null });
  const cache = new Map();
  const chart = document.getElementById("explorer-chart");
  const summary = document.getElementById("explorer-summary");
  let selected = daily.length ? daily[daily.length - 1].target_day : latest?.target_day;
  let view = "day";

  const showDay = async (day) => {
    selected = day;
    if (view !== "day") return;
    const [y, mo] = day.split("-");
    if (!cache.has(day)) cache.set(day, await getOptional(`${logBase}forecasts/${y}/${mo}/${day}.json`));
    const f = cache.get(day);
    if (!f || selected !== day || view !== "day") return;
    const points = forecastPoints(f, sc);
    bandChart(chart, { points, bands: BANDS().slice(1) });
    const d = byDay.get(day);
    const rank = d ? [...daily].sort((a, b) => a.crps - b.crps).findIndex((x) => x.target_day === day) + 1 : null;
    const long = dayText(day, { weekday: "long", month: "long", day: "numeric" });
    const rankText = rank ? ` CRPS ${d.crps.toFixed(2)}: day ${rank} of ${daily.length} from best to worst.` : "";
    if (points.some((p) => p.actual !== null)) summary.textContent = `${long}. ${dayVerdict(points)}${rankText}`;
    else if (d) summary.textContent = `${long}. Scored: the median was off by ${fmtPrice(d.mae)} per hour on average and ${Math.round(d.coverage_90 * 24)} of 24 hours landed inside the 90% range.${rankText} (Hourly actual prices for this day are outside the published window.)`;
    else summary.textContent = `${long}: actual prices are not published yet.`;
  };
  const showRecent = () => {
    const hours = sc.recent_hours.slice(-30 * 24);
    const points = hours.map((h) => ({ ts: h.ts_utc, median: h.q50, actual: h.actual, bands: { b90: [h.q05, h.q95] } }));
    bandChart(chart, { points, bands: [{ key: "b90", label: "90% range", color: css("--band-90") }], dayDividers: true });
    summary.textContent = `The last ${Math.round(points.length / 24)} days, hour by hour: orange is what prices actually did, the blue band is the forecast's 90% range.`;
  };
  dayGrid(document.getElementById("day-grid"), {
    days, bins: CRPS_BINS, binLabel: "CRPS", selected,
    onSelect: (day) => {
      if (view !== "day") setView("day");
      showDay(day);
    },
  });
  const buttons = explorer.querySelectorAll(".segmented button");
  const setView = (v) => {
    view = v;
    for (const b of buttons) b.setAttribute("aria-pressed", String(b.dataset.view === v));
    if (v === "day") showDay(selected); else showRecent();
  };
  for (const b of buttons) b.addEventListener("click", () => setView(b.dataset.view));
  explorer.hidden = false;
  showDay(selected);
}

function renderDiagnostics(sc) {
  const cal = sc.calibration || [];
  const hours = sc.by_hour || [];
  if (!cal.length || !hours.length) return;
  document.getElementById("diagnostics").hidden = false;
  reliabilityChart(document.getElementById("cal-chart"), { points: cal });
  columnChart(document.getElementById("hour-chart"), {
    rows: hours.map((h) => ({
      label: `Hour ending ${h.hour_ending} (EST)`, tick: String(h.hour_ending), value: h.mae,
      detail: [{ value: `${Math.round(h.coverage_90 * 100)}%`, label: "inside 90% range" }, { value: String(h.n), label: "hours scored" }],
    })),
    unit: "$",
  });
  const worst = [...hours].sort((a, b) => b.mae - a.mae).slice(0, 2).map((h) => h.hour_ending).sort((a, b) => a - b);
  const best = [...hours].sort((a, b) => a.mae - b.mae)[0];
  text("hour-note", `So far the hardest hours are hour-ending ${worst.join(" and ")}, ${worst[0] <= 11 ? "the morning ramp" : "the evening peak"}; the easiest is hour-ending ${best.hour_ending}, overnight.`);
}

// ------------------------------------------------------------- research teaser
function finding(rq, big, title, body, tag) {
  const card = document.createElement("article");
  card.className = "finding";
  const parts = [["rq", rq], ["big", big], ["h3", title], ["p", body]];
  for (const [kind, value] of parts) {
    const node = document.createElement(kind === "h3" || kind === "p" ? kind : "div");
    if (kind !== "h3" && kind !== "p") node.className = kind;
    node.textContent = value;
    card.appendChild(node);
  }
  if (tag) card.appendChild(Object.assign(document.createElement("span"), { className: "tag", textContent: tag }));
  return card;
}

function renderFindings(site, sc) {
  const box = document.getElementById("findings");
  if (!box) return;
  const cards = [];
  if (site?.rq1?.p_values) {
    const p = site.rq1.p_values;
    cards.push(finding("RQ1 · Did the 2025 redesign change prices?", "≈3×",
      "Price swings within the day roughly tripled",
      `The volatility shift is larger than at any of 48 comparison dates in the old market (p = ${p.chow_f_log_sd.toFixed(3)}). The higher average price is within normal year-to-year swings (p = ${p.chow_f_mean.toFixed(2)}), so the pre-registered "break" hypothesis is not supported.`,
      "Result, pre-registered test"));
  }
  const t = site?.rq2_test;
  if (t?.models?.length) {
    const champ = t.models.find((m) => m.label === t.champion);
    const naive = t.models.find((m) => m.label === "Yesterday's price");
    const rank = t.models.findIndex((m) => m.label === t.champion) + 1;
    cards.push(finding("RQ2 · Which models forecast best?",
      naive && champ ? `−${Math.round((1 - champ.crps / naive.crps) * 100)}%` : `#${rank}`,
      rank === 1 ? `${t.champion} beat every baseline on the test year` : `${t.champion} ranked #${rank} of ${t.models.length} on the test year`,
      `CRPS ${champ.crps.toFixed(2)} over ${t.window.days} sealed test days${naive ? ` against ${naive.crps.toFixed(2)} for reusing yesterday's prices` : ""}. Foundation models (Chronos and others) join the comparison next.`,
      "Result, frozen models"));
    const o3 = t.o3?.["DA OZP"];
    if (o3?.days) {
      cards.push(finding("Against the grid operator", `${o3.mae_ours.toFixed(1)} vs ${o3.mae_operator.toFixed(1)}`,
        o3.mae_ours < o3.mae_operator ? "Lower error than the operator's own projection" : "The operator's own projection was more accurate",
        `Average error in $/MWh on ${o3.days} days, even though the operator publishes about 11 hours later with more information. ${o3.supported ? "The difference is statistically significant." : "Not a significant difference by the pre-registered test."}`,
        "Result, reference comparison"));
    }
  } else if (site?.validation?.models?.length) {
    const v = site.validation.models;
    cards.push(finding("RQ2 · Which models forecast best?", `−${Math.round((1 - v[0].crps / v.find((m) => m.label === "Yesterday's price").crps) * 100)}%`,
      `${v[0].label} led on held-out validation months`, "Test-year results follow from the sealed backtest.", "Validation"));
  }
  if (sc?.since_start?.days) {
    const s = sc.since_start;
    cards.push(finding("Live since October 2026", `${Math.round(s.coverage_90 * 100)}%`,
      "of live hours inside the stated 90% range",
      `${s.days} forecasts scored in public: CRPS ${s.crps.toFixed(2)}, average error ${fmtPrice(s.mae)} per MWh.`, "Live record"));
  }
  cards.push(finding("Next", "RQ3 · RQ4", "Foundation models and a battery that trades on the forecasts",
    "Can pre-trained AI forecasters adapt to a redesigned market faster, and does honest uncertainty earn a battery more money? In progress.", "In progress"));
  box.replaceChildren(...cards);
}

function initReveal() {
  const targets = document.querySelectorAll(".reveal, .pipeline");
  if (reducedMotion || !("IntersectionObserver" in window)) {
    for (const t of targets) t.classList.add("in");
    return;
  }
  const io = new IntersectionObserver((entries) => {
    for (const e of entries) if (e.isIntersecting) { e.target.classList.add("in"); io.unobserve(e.target); }
  }, { rootMargin: "0px 0px -8% 0px" });
  for (const t of targets) io.observe(t);
}

// ------------------------------------------------------------------ research page
async function researchPage() {
  const data = await getJSON("data/site.json");
  const pr = data.preregistration;
  text("pr-date", pr.registered);
  text("pr-commit", pr.commit.slice(0, 7));
  text("pr-sha", pr.sha256);
  document.getElementById("pr-link").href = pr.url;
  for (const [k, v] of Object.entries(data.status)) text(`status-${k}`, v);

  const t = data.rq2_test;
  if (t?.models?.length) {
    const w = t.window;
    text("test-sub", `${w.days} delivery days, ${w.start} to ${w.end}, with every model frozen before the test data was unsealed. Lower CRPS is better. ${t.champion} was chosen as the champion on validation, before any test result existed.`);
    barChart(document.getElementById("test-chart"), {
      rows: t.models.map((m) => ({ label: m.label, value: m.crps, detail: [
        { value: fmtPrice(m.mae), label: "mean absolute error" },
        { value: `${(m.coverage_90 * 100).toFixed(1)}%`, label: "inside 90% range" },
      ] })),
      format: (v) => v.toFixed(2),
    });
    table(document.getElementById("test-table"), ["Model", "CRPS", "MAE ($/MWh)", "rMAE", "80% coverage", "90% coverage", "90% width"],
      t.models.map((m) => [m.label, m.crps.toFixed(3), m.mae.toFixed(2), m.rmae.toFixed(3), `${(m.coverage_80 * 100).toFixed(1)}%`,
        `${(m.coverage_90 * 100).toFixed(1)}%`, fmtPrice(m.width_90)]));
    const race = t.race;
    if (race?.dates?.length) {
      const series = Object.entries(race.daily_crps).map(([name, vals]) => {
        let sum = 0;
        let n = 0;
        const running = vals.map((v) => {
          if (v === null || v === undefined) return n ? sum / n : null;
          sum += v; n += 1;
          return sum / n;
        });
        return { name, values: running, highlight: name === t.champion };
      });
      raceChart(document.getElementById("race-chart"), { series, dates: race.dates });
      document.getElementById("race-box").hidden = false;
    }
    const o3 = Object.entries(t.o3 || {}).filter(([, r]) => r.days);
    table(document.getElementById("o3-table"), ["Scored against", "Days", "GridCast error ($/MWh)", "Operator error ($/MWh)", "DM p-value", "GridCast better?"],
      o3.map(([target, r]) => [target, String(r.days), r.mae_ours.toFixed(2), r.mae_operator.toFixed(2),
        r.p_value < 0.001 ? "< 0.001" : r.p_value.toFixed(3), r.supported ? "Yes" : "No"]));
    document.getElementById("test-section").hidden = false;
  }
  if (data.rq1?.p_values) {
    const p = data.rq1.p_values;
    const v = document.getElementById("rq1-verdict");
    v.textContent = `Verdict: the redesign's shift in average price level is ordinary for this market (p = ${p.chow_f_mean.toFixed(2)}), `
      + `but its shift in day-to-day volatility is larger than at every placebo date (p = ${p.chow_f_log_sd.toFixed(3)}). `
      + "The pre-registered hypothesis needed both, so it is not supported. Volatility is the real change.";
    v.hidden = false;
  }

  const models = data.validation.models;
  barChart(document.getElementById("val-chart"), {
    rows: models.map((m) => ({ label: m.label, value: m.crps, detail: [
      { value: fmtPrice(m.mae), label: "mean absolute error" },
      { value: `${(m.coverage_90 * 100).toFixed(1)}%`, label: "inside 90% range" },
    ] })),
    format: (v) => v.toFixed(2),
  });
  table(document.getElementById("val-table"), ["Model", "CRPS", "MAE ($/MWh)", "rMAE", "80% coverage", "90% coverage", "90% width"],
    models.map((m) => [m.label, m.crps.toFixed(3), m.mae.toFixed(2), m.rmae.toFixed(3), `${(m.coverage_80 * 100).toFixed(1)}%`,
      `${(m.coverage_90 * 100).toFixed(1)}%`, fmtPrice(m.width_90)]));

  const stats = data.rq1_placebo.statistics || [];
  const q = data.rq1_placebo.quantiles_50_90_95 || {};
  const specs = [
    ["chow_f_mean", "Shift in average price (Chow F)", (v) => v.toFixed(0)],
    ["chow_f_log_sd", "Shift in volatility (Chow F)", (v) => v.toFixed(0)],
    ["ks_d", "Change in price distribution (KS distance)", (v) => v.toFixed(2)],
    ["abs_log_tail_ratio", "Change in spike tail (log tail-index ratio)", (v) => v.toFixed(2)],
  ];
  const grid = document.getElementById("placebo-grid");
  for (const [key, title, fmt] of specs) {
    const box = document.createElement("div");
    const h = document.createElement("h4");
    h.textContent = title;
    const chart = document.createElement("div");
    chart.className = "chart";
    chart.dataset.title = `${title}: 48 placebo dates`;
    box.append(h, chart);
    grid.appendChild(box);
    const obs = data.rq1?.observed?.[key];
    const p = data.rq1?.p_values?.[key];
    stripPlot(chart, {
      items: stats.map((s) => ({ label: String(s.placebo).slice(0, 7), value: s[key] })),
      threshold: q[key]?.[2] ?? 0,
      thresholdLabel: `95th pct ${fmt(q[key]?.[2] ?? 0)}`,
      observed: obs ?? null,
      observedLabel: obs === undefined ? "" : `Go-live ${fmt(obs)} (p = ${p < 0.05 ? p.toFixed(3) : p.toFixed(2)})`,
      format: fmt,
    });
  }
  table(document.getElementById("placebo-table"), ["Placebo date", ...specs.map((s) => s[1])],
    stats.map((s) => [String(s.placebo).slice(0, 10), ...specs.map(([k, , f]) => f(s[k]))]));
}

document.documentElement.classList.add("js");
initTheme();
const page = document.body.dataset.page;
if (page === "home") homePage();
if (page === "research") researchPage();
if (page !== "home") initReveal();
