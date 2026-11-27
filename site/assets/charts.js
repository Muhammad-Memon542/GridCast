// Small, dependency-free SVG charts for the GridCast site.
// Rules followed (dataviz method): 2px lines, recessive hairline grid, one y-axis, bands
// as a one-hue sequential ramp, crosshair + tooltip on line/area, per-mark tooltips on bars
// and dots, text in ink tokens (never the series colour), a table view next to each chart.

const NS = "http://www.w3.org/2000/svg";
const TZ = "America/Toronto";

function el(name, attrs = {}, parent) {
  const node = document.createElementNS(NS, name);
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
  if (parent) parent.appendChild(node);
  return node;
}

export function fmtPrice(v) {
  if (v === null || v === undefined || Number.isNaN(v)) return "–";
  return `$${v.toLocaleString("en-CA", { maximumFractionDigits: v >= 100 ? 0 : 1 })}`;
}

export function torontoHour(iso, opts = {}) {
  return new Date(iso).toLocaleTimeString("en-CA", { hour: "numeric", timeZone: TZ, ...opts });
}

export function torontoDay(iso) {
  return new Date(iso).toLocaleDateString("en-CA", { weekday: "short", month: "short", day: "numeric", timeZone: TZ });
}

function niceTicks(lo, hi, count = 5) {
  const span = hi - lo || 1;
  const raw = span / count;
  const pow = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * pow).find((s) => span / s <= count) || 10 * pow;
  const start = Math.floor(lo / step) * step;
  const ticks = [];
  // the last tick always reaches hi, so no mark can fall outside the axis
  for (let t = start; ; t += step) {
    ticks.push(Math.round(t * 1e6) / 1e6);
    if (t >= hi - step * 1e-9) break;
  }
  return ticks;
}

function makeTooltip(container) {
  const tip = document.createElement("div");
  tip.className = "tooltip";
  tip.hidden = true;
  tip.setAttribute("role", "status");
  container.appendChild(tip);
  return tip;
}

function setTooltip(tip, head, rows) {
  tip.replaceChildren();
  const h = document.createElement("div");
  h.className = "t-head";
  h.textContent = head;
  tip.appendChild(h);
  for (const r of rows) {
    const row = document.createElement("div");
    row.className = "t-row";
    if (r.color) {
      const key = document.createElement("span");
      key.className = "t-key";
      key.style.background = r.color;
      if (r.band) key.style.height = "8px";
      row.appendChild(key);
    }
    const strong = document.createElement("strong");
    strong.textContent = r.value;
    row.appendChild(strong);
    const label = document.createElement("span");
    label.textContent = ` ${r.label}`;
    row.appendChild(label);
    tip.appendChild(row);
  }
}

function placeTooltip(container, tip, x, y) {
  const w = container.clientWidth;
  tip.hidden = false;
  const tw = tip.offsetWidth;
  const left = x + 14 + tw > w ? x - tw - 14 : x + 14;
  tip.style.left = `${Math.max(0, left)}px`;
  tip.style.top = `${Math.max(0, y - 10)}px`;
}

function css(name) {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}

/** Draw now and on every resize; a later chart in the same container replaces this one. */
function observe(container, draw) {
  container._gcObserver?.disconnect();
  draw();
  const ro = new ResizeObserver(() => draw());
  ro.observe(container);
  container._gcObserver = ro;
}

/**
 * Band chart: nested quantile bands + median line, optional actual line.
 * points: [{ts, bands: {key: [lo, hi]}, median, actual}]
 * bands: [{key, label, color}] outermost first.
 */
export function bandChart(container, { points, bands, actualLabel = "Actual price", dayDividers = false, height = 300 }) {
  const draw = () => {
    container.replaceChildren();
    const width = Math.max(container.clientWidth, 280);
    const m = { top: 12, right: 14, bottom: 30, left: 48 };
    const values = points.flatMap((p) => [...Object.values(p.bands).flat(), p.median, p.actual]).filter((v) => v !== null && v !== undefined);
    const ticks = niceTicks(Math.min(...values), Math.max(...values));
    const y0 = ticks[0];
    const y1 = ticks[ticks.length - 1];
    const x = (i) => m.left + (points.length === 1 ? 0 : (i / (points.length - 1)) * (width - m.left - m.right));
    const y = (v) => m.top + (1 - (v - y0) / (y1 - y0 || 1)) * (height - m.top - m.bottom);
    const svg = el("svg", { viewBox: `0 0 ${width} ${height}`, role: "img", tabindex: "0" }, container);
    el("title", {}, svg).textContent = container.dataset.title || "Forecast chart";

    for (const t of ticks) {
      el("line", { class: t === y0 ? "baseline" : "grid", x1: m.left, x2: width - m.right, y1: y(t), y2: y(t) }, svg);
      el("text", { x: m.left - 8, y: y(t) + 4, "text-anchor": "end" }, svg).textContent = `$${t}`;
    }
    // x ticks: hours (every 3, or 6 on narrow screens), or day boundaries for multi-day
    // views, thinned so labels never collide
    const plotW = width - m.left - m.right;
    const hourEvery = plotW < 460 ? 6 : 3;
    const midnights = points.map((p, i) => [p, i]).filter(([p]) =>
      Number(new Date(p.ts).toLocaleString("en-CA", { hour: "numeric", hour12: false, timeZone: TZ })) % 24 === 0);
    const dayEvery = Math.max(1, Math.ceil((midnights.length * 84) / plotW));
    if (dayDividers) {
      midnights.forEach(([p, i], k) => {
        el("line", { class: "grid", x1: x(i), x2: x(i), y1: m.top, y2: height - m.bottom }, svg);
        if (k % dayEvery === 0) el("text", { x: x(i), y: height - 10, "text-anchor": "middle" }, svg).textContent = torontoDay(p.ts);
      });
    } else {
      points.forEach((p, i) => {
        if (i % hourEvery === 0) el("text", { x: x(i), y: height - 10, "text-anchor": "middle" }, svg).textContent = torontoHour(p.ts);
      });
    }

    const area = (key) => {
      const top = points.map((p, i) => `${i ? "L" : "M"}${x(i)},${y(p.bands[key][1])}`).join("");
      const bottom = points.map((p, i) => [i, p]).reverse().map(([i, p]) => `L${x(i)},${y(p.bands[key][0])}`).join("");
      return `${top}${bottom}Z`;
    };
    for (const b of bands) el("path", { d: area(b.key), fill: b.color, class: "band" }, svg);
    const line = (acc) => {
      let d = "";
      let pen = false;
      points.forEach((p, i) => {
        const v = acc(p);
        if (v === null || v === undefined) { pen = false; return; }
        d += `${pen ? "L" : "M"}${x(i)},${y(v)}`;
        pen = true;
      });
      return d;
    };
    el("path", { d: line((p) => p.median), fill: "none", stroke: css("--median"), "stroke-width": 2, "stroke-linejoin": "round", "stroke-linecap": "round", class: "median-line", pathLength: 1 }, svg);
    const hasActual = points.some((p) => p.actual !== null && p.actual !== undefined);
    if (hasActual) el("path", { d: line((p) => p.actual), fill: "none", stroke: css("--actual"), "stroke-width": 2, "stroke-linejoin": "round", "stroke-linecap": "round", class: "actual-line", pathLength: 1 }, svg);

    // hover layer
    const cross = el("line", { class: "crosshair", y1: m.top, y2: height - m.bottom, visibility: "hidden" }, svg);
    const dotMedian = el("circle", { r: 4, fill: css("--median"), stroke: css("--surface"), "stroke-width": 2, visibility: "hidden" }, svg);
    const dotActual = el("circle", { r: 4, fill: css("--actual"), stroke: css("--surface"), "stroke-width": 2, visibility: "hidden" }, svg);
    const tip = makeTooltip(container);
    let current = points.length - 1;
    const show = (i) => {
      current = Math.max(0, Math.min(points.length - 1, i));
      const p = points[current];
      cross.setAttribute("x1", x(current));
      cross.setAttribute("x2", x(current));
      cross.setAttribute("visibility", "visible");
      dotMedian.setAttribute("cx", x(current));
      dotMedian.setAttribute("cy", y(p.median));
      dotMedian.setAttribute("visibility", "visible");
      const rows = [{ value: fmtPrice(p.median), label: "median forecast", color: css("--median") }];
      for (const b of [...bands].reverse()) {
        rows.push({ value: `${fmtPrice(p.bands[b.key][0])}–${fmtPrice(p.bands[b.key][1])}`, label: b.label, color: b.color, band: true });
      }
      if (p.actual !== null && p.actual !== undefined) {
        dotActual.setAttribute("cx", x(current));
        dotActual.setAttribute("cy", y(p.actual));
        dotActual.setAttribute("visibility", "visible");
        rows.unshift({ value: fmtPrice(p.actual), label: actualLabel.toLowerCase(), color: css("--actual") });
      } else {
        dotActual.setAttribute("visibility", "hidden");
      }
      const start = torontoHour(p.ts, { minute: "2-digit" });
      const head = `${torontoDay(p.ts)} · ${start} Toronto${p.he ? ` · HE ${p.he} (EST)` : ""}`;
      setTooltip(tip, head, rows);
      const scale = container.clientWidth / width;
      placeTooltip(container, tip, x(current) * scale, y(p.median) * scale);
    };
    const hide = () => {
      cross.setAttribute("visibility", "hidden");
      dotMedian.setAttribute("visibility", "hidden");
      dotActual.setAttribute("visibility", "hidden");
      tip.hidden = true;
    };
    const hit = el("rect", { x: m.left, y: m.top, width: width - m.left - m.right, height: height - m.top - m.bottom, fill: "transparent" }, svg);
    hit.addEventListener("pointermove", (ev) => {
      const box = svg.getBoundingClientRect();
      const px = ((ev.clientX - box.left) / box.width) * width;
      show(Math.round(((px - m.left) / (width - m.left - m.right)) * (points.length - 1)));
    });
    hit.addEventListener("pointerleave", hide);
    svg.addEventListener("focus", () => show(current));
    svg.addEventListener("blur", hide);
    svg.addEventListener("keydown", (ev) => {
      if (ev.key === "ArrowLeft") { show(current - 1); ev.preventDefault(); }
      if (ev.key === "ArrowRight") { show(current + 1); ev.preventDefault(); }
    });
  };
  observe(container, draw);
}

/** Horizontal bars, one series (no legend: the title names it). rows: [{label, value, detail}] */
export function barChart(container, { rows, format = (v) => v.toFixed(2), unitLabel = "" }) {
  const draw = () => {
    container.replaceChildren();
    const width = Math.max(container.clientWidth, 280);
    const labelW = Math.min(170, width * 0.38);
    const rowH = 34;
    const barH = 20;
    const m = { top: 4, right: 56, bottom: 26, left: labelW };
    const height = m.top + rows.length * rowH + m.bottom;
    const max = Math.max(...rows.map((r) => r.value));
    const ticks = niceTicks(0, max, 4);
    const xMax = ticks[ticks.length - 1];
    const x = (v) => m.left + (v / xMax) * (width - m.left - m.right);
    const svg = el("svg", { viewBox: `0 0 ${width} ${height}`, role: "img" }, container);
    el("title", {}, svg).textContent = container.dataset.title || "Bar chart";
    for (const t of ticks) {
      el("line", { class: t === 0 ? "baseline" : "grid", x1: x(t), x2: x(t), y1: m.top, y2: height - m.bottom }, svg);
      el("text", { x: x(t), y: height - 8, "text-anchor": "middle" }, svg).textContent = `${t}${unitLabel}`;
    }
    const tip = makeTooltip(container);
    rows.forEach((r, i) => {
      const cy = m.top + i * rowH + rowH / 2;
      el("text", { x: m.left - 10, y: cy + 4, "text-anchor": "end", class: "label-strong" }, svg).textContent = r.label;
      const x0 = x(0);
      const x1 = x(r.value);
      const top = cy - barH / 2;
      const rad = Math.min(4, (x1 - x0) / 2);
      const d = `M${x0},${top}H${x1 - rad}Q${x1},${top} ${x1},${top + rad}V${top + barH - rad}Q${x1},${top + barH} ${x1 - rad},${top + barH}H${x0}Z`;
      const bar = el("path", { d, fill: css("--bar"), tabindex: "0" }, svg);
      el("text", { x: x1 + 6, y: cy + 4, class: "label-strong" }, svg).textContent = format(r.value);
      const hitbox = el("rect", { x: 0, y: cy - rowH / 2, width, height: rowH, fill: "transparent" }, svg);
      const on = () => {
        bar.setAttribute("fill", css("--bar-hover"));
        setTooltip(tip, r.label, [{ value: format(r.value), label: unitLabel || "" }, ...(r.detail || []).map((d2) => ({ value: d2.value, label: d2.label }))]);
        const scale = container.clientWidth / width;
        placeTooltip(container, tip, x1 * scale, cy * scale);
      };
      const off = () => { bar.setAttribute("fill", css("--bar")); tip.hidden = true; };
      hitbox.addEventListener("pointerenter", on);
      hitbox.addEventListener("pointerleave", off);
      bar.addEventListener("focus", on);
      bar.addEventListener("blur", off);
    });
  };
  observe(container, draw);
}

/** One-dimensional dot strip with a reference line (placebo distributions). */
export function stripPlot(container, { items, threshold, thresholdLabel, observed = null, observedLabel = "", format = (v) => v.toFixed(2) }) {
  const draw = () => {
    container.replaceChildren();
    const width = Math.max(container.clientWidth, 220);
    const hasObs = observed !== null && observed !== undefined;
    // two label rows when there is a go-live marker, so its label never sits on the threshold's
    const m = { top: hasObs ? 34 : 18, right: 14, bottom: 26, left: 14 };
    const values = items.map((d) => d.value);
    const ticks = niceTicks(0, Math.max(...values, threshold, hasObs ? observed : 0), 4);
    const xMax = ticks[ticks.length - 1];
    const x = (v) => m.left + (v / xMax) * (width - m.left - m.right);
    // dot stacking: each dot keeps its exact x and takes the lowest row where it clears
    // the previous dot by a full diameter, so no two dots overlap
    const step = 12; // 10px dots plus a 2px surface ring
    const rowEnd = [];
    const placed = [...items].sort((a, b) => a.value - b.value).map((d) => {
      const cx = x(d.value);
      let level = rowEnd.findIndex((end) => cx - end >= step);
      if (level === -1) level = rowEnd.length;
      rowEnd[level] = cx;
      return { ...d, cx, level };
    });
    const levels = Math.max(...placed.map((p) => p.level)) + 1;
    const height = m.top + levels * step + 12 + m.bottom;
    const base = height - m.bottom - 8;
    const svg = el("svg", { viewBox: `0 0 ${width} ${height}`, role: "img" }, container);
    el("title", {}, svg).textContent = container.dataset.title || "Distribution";
    el("line", { class: "baseline", x1: m.left, x2: width - m.right, y1: height - m.bottom, y2: height - m.bottom }, svg);
    for (const t of ticks) el("text", { x: x(t), y: height - 8, "text-anchor": "middle" }, svg).textContent = format(t);
    const tx = x(threshold);
    el("line", { x1: tx, x2: tx, y1: m.top - 6, y2: height - m.bottom, stroke: css("--ink-2"), "stroke-width": 1 }, svg);
    el("text", { x: Math.min(tx + 4, width - m.right), y: m.top - 8, "text-anchor": tx > width * 0.7 ? "end" : "start", class: "label-strong" }, svg).textContent = thresholdLabel;
    const tip = makeTooltip(container);
    if (hasObs) {
      // the go-live value: an orange rule and diamond on the baseline, labelled on the top row
      const ox = x(observed);
      el("line", { x1: ox, x2: ox, y1: 14, y2: height - m.bottom, stroke: css("--actual"), "stroke-width": 2 }, svg);
      el("path", { d: `M${ox},${base - 7} l6,7 l-6,7 l-6,-7 Z`, fill: css("--actual"), stroke: css("--surface"), "stroke-width": 2 }, svg);
      el("text", { x: Math.min(Math.max(ox, m.left), width - m.right), y: 10, "text-anchor": ox > width * 0.6 ? "end" : "start", class: "label-strong" }, svg).textContent = observedLabel;
    }
    for (const p of placed) {
      const cy = base - p.level * step;
      el("circle", { cx: p.cx, cy, r: 5, fill: css("--dot"), stroke: css("--surface"), "stroke-width": 2 }, svg);
      const hit = el("circle", { cx: p.cx, cy, r: 12, fill: "transparent", tabindex: "0" }, svg);
      const on = () => {
        setTooltip(tip, `Placebo date ${p.label}`, [{ value: format(p.value), label: "" }]);
        const scale = container.clientWidth / width;
        placeTooltip(container, tip, p.cx * scale, cy * scale);
      };
      hit.addEventListener("pointerenter", on);
      hit.addEventListener("pointerleave", () => { tip.hidden = true; });
      hit.addEventListener("focus", on);
      hit.addEventListener("blur", () => { tip.hidden = true; });
    }
  };
  observe(container, draw);
}

/**
 * Day grid: one square per delivery day, columns are weeks and rows weekdays. Squares are
 * buttons, shaded by a one-hue ramp (s1 low .. s5 high). days: [{day, value, label}]
 */
export function dayGrid(container, { days, bins, binLabel, selected, onSelect, format = (v) => v.toFixed(2) }) {
  container.replaceChildren();
  const grid = document.createElement("div");
  grid.className = "day-grid";
  grid.setAttribute("role", "group");
  const first = new Date(`${days[0].day}T12:00:00Z`);
  const lead = (first.getUTCDay() + 6) % 7; // Monday = 0
  for (let i = 0; i < lead; i++) grid.appendChild(Object.assign(document.createElement("span"), { className: "day-pad" }));
  const tip = makeTooltip(container);
  const buttons = [];
  for (const d of days) {
    const b = document.createElement("button");
    b.type = "button";
    const level = d.value === null ? 0 : 1 + bins.filter((t) => d.value > t).length;
    b.className = `day s${level}`;
    const dateText = new Date(`${d.day}T12:00:00Z`).toLocaleDateString("en-CA", { weekday: "short", month: "short", day: "numeric", timeZone: "UTC" });
    b.setAttribute("aria-label", `${dateText}: ${d.value === null ? "not scored yet" : `${binLabel} ${format(d.value)}`}`);
    b.setAttribute("aria-pressed", String(d.day === selected));
    const on = () => {
      setTooltip(tip, dateText, d.value === null ? [{ value: "Not scored yet", label: "" }] : [{ value: format(d.value), label: binLabel }, ...(d.extra || [])]);
      const box = b.getBoundingClientRect();
      const host = container.getBoundingClientRect();
      placeTooltip(container, tip, box.left - host.left + box.width, box.top - host.top);
    };
    b.addEventListener("pointerenter", on);
    b.addEventListener("pointerleave", () => { tip.hidden = true; });
    b.addEventListener("focus", on);
    b.addEventListener("blur", () => { tip.hidden = true; });
    b.addEventListener("click", () => {
      for (const o of buttons) o.setAttribute("aria-pressed", String(o === b));
      onSelect(d.day);
    });
    buttons.push(b);
    grid.appendChild(b);
  }
  container.appendChild(grid);
}

/** Reliability diagram: nominal quantile level vs observed share below it, with the diagonal. */
export function reliabilityChart(container, { points }) {
  const draw = () => {
    container.replaceChildren();
    const width = Math.max(container.clientWidth, 240);
    const height = Math.min(width, 320);
    const m = { top: 12, right: 14, bottom: 34, left: 44 };
    const x = (v) => m.left + v * (width - m.left - m.right);
    const y = (v) => m.top + (1 - v) * (height - m.top - m.bottom);
    const svg = el("svg", { viewBox: `0 0 ${width} ${height}`, role: "img" }, container);
    el("title", {}, svg).textContent = container.dataset.title || "Calibration";
    for (const t of [0, 0.25, 0.5, 0.75, 1]) {
      el("line", { class: t === 0 ? "baseline" : "grid", x1: m.left, x2: width - m.right, y1: y(t), y2: y(t) }, svg);
      el("text", { x: m.left - 8, y: y(t) + 4, "text-anchor": "end" }, svg).textContent = `${t * 100}%`;
      el("text", { x: x(t), y: height - 16, "text-anchor": "middle" }, svg).textContent = `${t * 100}%`;
    }
    el("text", { x: (m.left + width - m.right) / 2, y: height - 2, "text-anchor": "middle" }, svg).textContent = "Forecast quantile level";
    el("line", { x1: x(0), y1: y(0), x2: x(1), y2: y(1), stroke: css("--ink-2"), "stroke-width": 1, "stroke-dasharray": "4 4" }, svg);
    // label just below the diagonal, where the (usually close) data line does not run over it
    const ang = -Math.atan2(y(0) - y(1), x(1) - x(0)) * 180 / Math.PI;
    el("text", { x: x(0.7), y: y(0.7) + 16, "text-anchor": "middle", transform: `rotate(${ang} ${x(0.7)} ${y(0.7) + 16})` }, svg).textContent = "perfectly calibrated";
    el("path", { d: points.map((p, i) => `${i ? "L" : "M"}${x(p.level)},${y(p.observed)}`).join(""), fill: "none", stroke: css("--bar"), "stroke-width": 2 }, svg);
    const tip = makeTooltip(container);
    for (const p of points) {
      el("circle", { cx: x(p.level), cy: y(p.observed), r: 4.5, fill: css("--bar"), stroke: css("--surface"), "stroke-width": 2 }, svg);
      const hit = el("circle", { cx: x(p.level), cy: y(p.observed), r: 11, fill: "transparent", tabindex: "0" }, svg);
      const on = () => {
        setTooltip(tip, `${Math.round(p.level * 100)}% quantile`, [
          { value: `${(p.observed * 100).toFixed(1)}%`, label: "of actual prices fell below it" },
          { value: `${Math.round(p.level * 100)}%`, label: "would be perfect" },
        ]);
        const scale = container.clientWidth / width;
        placeTooltip(container, tip, x(p.level) * scale, y(p.observed) * scale);
      };
      hit.addEventListener("pointerenter", on);
      hit.addEventListener("pointerleave", () => { tip.hidden = true; });
      hit.addEventListener("focus", on);
      hit.addEventListener("blur", () => { tip.hidden = true; });
    }
  };
  observe(container, draw);
}

/** Vertical bars, one series. rows: [{label, value, tick, detail}] — tick is the axis text. */
export function columnChart(container, { rows, format = (v) => v.toFixed(1), unit = "", height = 220 }) {
  const draw = () => {
    container.replaceChildren();
    const width = Math.max(container.clientWidth, 260);
    const m = { top: 10, right: 8, bottom: 26, left: 40 };
    const ticks = niceTicks(0, Math.max(...rows.map((r) => r.value)), 4);
    const yMax = ticks[ticks.length - 1];
    const plotW = width - m.left - m.right;
    const slot = plotW / rows.length;
    const barW = Math.max(3, slot - 2);
    const y = (v) => m.top + (1 - v / yMax) * (height - m.top - m.bottom);
    const svg = el("svg", { viewBox: `0 0 ${width} ${height}`, role: "img" }, container);
    el("title", {}, svg).textContent = container.dataset.title || "Column chart";
    for (const t of ticks) {
      el("line", { class: t === 0 ? "baseline" : "grid", x1: m.left, x2: width - m.right, y1: y(t), y2: y(t) }, svg);
      el("text", { x: m.left - 6, y: y(t) + 4, "text-anchor": "end" }, svg).textContent = `${unit}${t}`;
    }
    const every = slot < 18 ? 6 : 3;
    const tip = makeTooltip(container);
    rows.forEach((r, i) => {
      const x0 = m.left + i * slot + (slot - barW) / 2;
      const top = y(r.value);
      const rad = Math.min(3, barW / 2, (y(0) - top) / 2);
      const d = `M${x0},${y(0)}V${top + rad}Q${x0},${top} ${x0 + rad},${top}H${x0 + barW - rad}Q${x0 + barW},${top} ${x0 + barW},${top + rad}V${y(0)}Z`;
      const bar = el("path", { d, fill: css("--bar"), tabindex: "0" }, svg);
      if (i % every === 0) el("text", { x: x0 + barW / 2, y: height - 8, "text-anchor": "middle" }, svg).textContent = r.tick ?? r.label;
      const hit = el("rect", { x: m.left + i * slot, y: m.top, width: slot, height: height - m.top - m.bottom, fill: "transparent" }, svg);
      const on = () => {
        bar.setAttribute("fill", css("--bar-hover"));
        setTooltip(tip, r.label, [{ value: `${unit}${format(r.value)}`, label: "" }, ...(r.detail || [])]);
        const scale = container.clientWidth / width;
        placeTooltip(container, tip, (x0 + barW) * scale, top * scale);
      };
      const off = () => { bar.setAttribute("fill", css("--bar")); tip.hidden = true; };
      hit.addEventListener("pointerenter", on);
      hit.addEventListener("pointerleave", off);
      bar.addEventListener("focus", on);
      bar.addEventListener("blur", off);
    });
  };
  observe(container, draw);
}

/**
 * Line race: one highlighted series against grey context series, direct labels at the right
 * end (no legend box needed), crosshair tooltip listing every series at the hovered date.
 * series: [{name, values: [number|null], highlight}], dates: ['YYYY-MM-DD', ...]
 */
export function raceChart(container, { series, dates, format = (v) => v.toFixed(2), height = 320 }) {
  const draw = () => {
    container.replaceChildren();
    const width = Math.max(container.clientWidth, 300);
    const narrow = width < 520;
    const m = { top: 14, right: narrow ? 14 : 132, bottom: 28, left: 44 };
    const all = series.flatMap((s) => s.values).filter((v) => v !== null && Number.isFinite(v));
    const ticks = niceTicks(Math.min(0, ...all), Math.max(...all), 4);
    const y0 = ticks[0];
    const y1 = ticks[ticks.length - 1];
    const x = (i) => m.left + (i / Math.max(1, dates.length - 1)) * (width - m.left - m.right);
    const y = (v) => m.top + (1 - (v - y0) / (y1 - y0 || 1)) * (height - m.top - m.bottom);
    const svg = el("svg", { viewBox: `0 0 ${width} ${height}`, role: "img", tabindex: "0" }, container);
    el("title", {}, svg).textContent = container.dataset.title || "Model comparison over time";
    for (const t of ticks) {
      el("line", { class: t === y0 ? "baseline" : "grid", x1: m.left, x2: width - m.right, y1: y(t), y2: y(t) }, svg);
      el("text", { x: m.left - 8, y: y(t) + 4, "text-anchor": "end" }, svg).textContent = format(t);
    }
    let lastMonth = "";
    dates.forEach((d, i) => {
      const mo = d.slice(0, 7);
      if (mo !== lastMonth && d.slice(8) <= "07" && (Number(mo.slice(5)) % (narrow ? 3 : 2) === 1)) {
        el("text", { x: x(i), y: height - 8, "text-anchor": "middle" }, svg).textContent = new Date(`${d}T12:00:00Z`).toLocaleDateString("en-CA", { month: "short", year: "2-digit", timeZone: "UTC" });
      }
      lastMonth = mo;
    });
    const path = (vals) => {
      let d = "";
      let pen = false;
      vals.forEach((v, i) => {
        if (v === null || !Number.isFinite(v)) { pen = false; return; }
        d += `${pen ? "L" : "M"}${x(i)},${y(v)}`;
        pen = true;
      });
      return d;
    };
    const ordered = [...series].sort((a, b) => Number(a.highlight) - Number(b.highlight));
    const ends = [];
    for (const s of ordered) {
      el("path", { d: path(s.values), fill: "none", stroke: s.highlight ? css("--bar") : css("--axis"), "stroke-width": s.highlight ? 2.5 : 1.5, "stroke-linejoin": "round", class: s.highlight ? "median-line" : "", pathLength: 1 }, svg);
      const lastIdx = s.values.map((v, i) => [v, i]).filter(([v]) => v !== null && Number.isFinite(v)).pop();
      if (lastIdx) ends.push({ s, yv: y(lastIdx[0]) });
    }
    if (!narrow) {
      // direct labels, nudged apart so they never overlap
      ends.sort((a, b) => a.yv - b.yv);
      for (let i = 1; i < ends.length; i++) if (ends[i].yv - ends[i - 1].yv < 14) ends[i].yv = ends[i - 1].yv + 14;
      for (const e of ends) el("text", { x: width - m.right + 8, y: e.yv + 4, class: e.s.highlight ? "label-strong" : "" }, svg).textContent = e.s.name;
    }
    const cross = el("line", { class: "crosshair", y1: m.top, y2: height - m.bottom, visibility: "hidden" }, svg);
    const tip = makeTooltip(container);
    let current = dates.length - 1;
    const show = (i) => {
      current = Math.max(0, Math.min(dates.length - 1, i));
      cross.setAttribute("x1", x(current));
      cross.setAttribute("x2", x(current));
      cross.setAttribute("visibility", "visible");
      const rows = [...series]
        .map((s) => ({ s, v: s.values[current] }))
        .filter((r) => r.v !== null && Number.isFinite(r.v))
        .sort((a, b) => a.v - b.v)
        .map((r) => ({ value: format(r.v), label: r.s.name, color: r.s.highlight ? css("--bar") : css("--axis") }));
      setTooltip(tip, new Date(`${dates[current]}T12:00:00Z`).toLocaleDateString("en-CA", { month: "short", day: "numeric", year: "numeric", timeZone: "UTC" }), rows);
      const scale = container.clientWidth / width;
      placeTooltip(container, tip, x(current) * scale, m.top * scale + 20);
    };
    const hide = () => { cross.setAttribute("visibility", "hidden"); tip.hidden = true; };
    const hit = el("rect", { x: m.left, y: m.top, width: width - m.left - m.right, height: height - m.top - m.bottom, fill: "transparent" }, svg);
    hit.addEventListener("pointermove", (ev) => {
      const box = svg.getBoundingClientRect();
      const px = ((ev.clientX - box.left) / box.width) * width;
      show(Math.round(((px - m.left) / (width - m.left - m.right)) * (dates.length - 1)));
    });
    hit.addEventListener("pointerleave", hide);
    svg.addEventListener("focus", () => show(current));
    svg.addEventListener("blur", hide);
    svg.addEventListener("keydown", (ev) => {
      if (ev.key === "ArrowLeft") { show(current - 1); ev.preventDefault(); }
      if (ev.key === "ArrowRight") { show(current + 1); ev.preventDefault(); }
    });
  };
  observe(container, draw);
}
