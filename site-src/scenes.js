// GridCast 3D scenes. Bundled into site/assets/scenes.js by `make site-3d` (esbuild + three.js).
//   mountLandscape: tomorrow's forecast as a probability landscape (hour x price x density).
//   mountRidges: the last 14 scored days as stacked forecast bands, with the actual prices.
import {
  AmbientLight, BufferAttribute, BufferGeometry, CanvasTexture, Color, DirectionalLight, DoubleSide,
  Float32BufferAttribute, FogExp2, Group, InstancedMesh, Line, LineBasicMaterial, LineSegments, Mesh,
  MeshBasicMaterial, MeshStandardMaterial, Object3D, PerspectiveCamera, Raycaster, Scene, SphereGeometry,
  Sprite, SpriteMaterial, SRGBColorSpace, Vector2, Vector3, WebGLRenderer, AdditiveBlending,
} from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";

const COLORS = {
  bg: 0x070b12,
  grid: 0x1c2a3d,
  ridge: 0x7dd3fc,
  median: 0xfbbf24,
  label: "#8a9bb0",
  inside: 0xe6edf6,
  outside: 0xf87171,
  band: 0x38bdf8,
};

export function webglAvailable() {
  try {
    const c = document.createElement("canvas");
    return !!(window.WebGLRenderingContext && (c.getContext("webgl2") || c.getContext("webgl")));
  } catch {
    return false;
  }
}

const reducedMotion = () => matchMedia("(prefers-reduced-motion: reduce)").matches;

// ------------------------------------------------------------------ shared stage
function stage(el, { camera: camPos, target, radius, autoRotate = true, fov = 38 }) {
  const renderer = new WebGLRenderer({ antialias: true, alpha: true, powerPreference: "high-performance" });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.outputColorSpace = SRGBColorSpace;
  renderer.setClearColor(0x000000, 0);
  el.appendChild(renderer.domElement);
  renderer.domElement.setAttribute("aria-hidden", "true");

  const scene = new Scene();
  scene.fog = new FogExp2(COLORS.bg, 0.018);
  const camera = new PerspectiveCamera(fov, 1, 0.1, 200);
  camera.position.set(...camPos);

  const controls = new OrbitControls(camera, renderer.domElement);
  controls.target.set(...target);
  controls.enableDamping = true;
  controls.dampingFactor = 0.06;
  controls.enableZoom = false;
  controls.enablePan = false;
  controls.minPolarAngle = 0.35;
  controls.maxPolarAngle = 1.38;
  controls.autoRotate = autoRotate && !reducedMotion();
  controls.autoRotateSpeed = 0.45;
  controls.update();

  scene.add(new AmbientLight(0xffffff, 0.55));
  const key = new DirectionalLight(0xbfe6ff, 1.6);
  key.position.set(6, 14, 8);
  scene.add(key);
  const rim = new DirectionalLight(0xffc977, 0.7);
  rim.position.set(-10, 6, -12);
  scene.add(rim);

  let visible = true;
  let raf = 0;
  let fitted = false;
  controls.addEventListener("start", () => { fitted = true; });
  const hooks = [];
  const resize = () => {
    const w = el.clientWidth;
    const h = el.clientHeight;
    if (!w || !h) return;
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
    if (radius && !fitted) {
      // Frame the whole scene: distance so a sphere of `radius` fits the narrower field of view.
      const v = (camera.fov * Math.PI) / 180;
      const hf = 2 * Math.atan(Math.tan(v / 2) * camera.aspect);
      const d = radius / Math.sin(Math.min(v, hf) / 2);
      const dir = new Vector3(...camPos).sub(controls.target).normalize();
      camera.position.copy(controls.target).addScaledVector(dir, d);
      controls.update();
    }
  };
  const ro = new ResizeObserver(resize);
  ro.observe(el);
  resize();
  const io = new IntersectionObserver(([e]) => {
    visible = e.isIntersecting;
    if (visible && !raf) loop();
  });
  io.observe(el);
  // Stop auto-rotation for good once the visitor grabs the scene.
  controls.addEventListener("start", () => { controls.autoRotate = false; });

  function loop() {
    raf = 0;
    if (!visible || document.hidden) return;
    controls.update();
    for (const h of hooks) h();
    renderer.render(scene, camera);
    raf = requestAnimationFrame(loop);
  }
  document.addEventListener("visibilitychange", () => { if (!document.hidden && !raf) loop(); });
  loop();

  return {
    renderer, scene, camera, controls, onFrame: (f) => hooks.push(f),
    dispose() {
      cancelAnimationFrame(raf);
      ro.disconnect();
      io.disconnect();
      controls.dispose();
      renderer.dispose();
      renderer.domElement.remove();
    },
  };
}

function textSprite(text, { size = 0.55, color = COLORS.label, weight = 500 } = {}) {
  const pad = 8;
  const font = `${weight} 44px Inter, system-ui, sans-serif`;
  const c = document.createElement("canvas");
  const ctx = c.getContext("2d");
  ctx.font = font;
  const w = Math.ceil(ctx.measureText(text).width) + pad * 2;
  c.width = w;
  c.height = 60;
  ctx.font = font;
  ctx.fillStyle = color;
  ctx.textBaseline = "middle";
  ctx.fillText(text, pad, 31);
  const tex = new CanvasTexture(c);
  tex.colorSpace = SRGBColorSpace;
  const s = new Sprite(new SpriteMaterial({ map: tex, transparent: true, depthWrite: false, fog: false }));
  s.scale.set((size * w) / 60, size, 1);
  return s;
}

function pointerTracker(el, onMove) {
  const ndc = new Vector2();
  const move = (e) => {
    const r = el.getBoundingClientRect();
    ndc.set(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
    onMove(ndc, e);
  };
  el.addEventListener("pointermove", move);
  el.addEventListener("pointerleave", () => onMove(null));
}

// -------------------------------------------------- 1. tomorrow's probability landscape
// Density of each hour's forecast distribution, from its 21 quantiles: the CDF is interpolated
// linearly between quantiles (tails stretched to 1.5x the outer gap), differenced on a price grid
// and lightly smoothed. Narrow, confident hours become tall ridges; uncertain hours low, wide hills.
function densities(hours, levels, grid) {
  // A smooth density per hour from its 21 quantiles: each gap between neighbouring quantiles
  // carries its probability mass as a normal bump centred in the gap, with a width set by the gap.
  // The two tails (1% each) sit one gap beyond the outer quantiles.
  const span = grid[grid.length - 1] - grid[0];
  const minSd = span / 70;
  return hours.map((h) => {
    const q = h.quantiles;
    const parts = [];
    for (let i = 0; i + 1 < q.length; i++) {
      const gap = Math.max(q[i + 1] - q[i], 0);
      parts.push([levels[i + 1] - levels[i], (q[i] + q[i + 1]) / 2, Math.max(gap * 0.55, minSd)]);
    }
    const g0 = Math.max(q[1] - q[0], minSd);
    const g1 = Math.max(q[q.length - 1] - q[q.length - 2], minSd);
    parts.push([levels[0], q[0] - g0, g0], [1 - levels[levels.length - 1], q[q.length - 1] + g1, g1]);
    return grid.map((x) => parts.reduce((acc, [m, c, sd]) => acc + (m / sd) * Math.exp(-0.5 * ((x - c) / sd) ** 2), 0));
  });
}

const RAMP = [
  [0.0, new Color(0x0b1626)],
  [0.25, new Color(0x0f3a5f)],
  [0.55, new Color(0x1d8fcf)],
  [0.8, new Color(0x67e8f9)],
  [1.0, new Color(0xf8fafc)],
];
function ramp(t) {
  for (let i = 1; i < RAMP.length; i++) {
    if (t <= RAMP[i][0]) {
      const [a, ca] = RAMP[i - 1];
      const [b, cb] = RAMP[i];
      return ca.clone().lerp(cb, (t - a) / (b - a));
    }
  }
  return RAMP[RAMP.length - 1][1].clone();
}

export function mountLandscape(el, forecast, { onHover } = {}) {
  const hours = forecast.hours;
  const levels = forecast.quantile_levels;
  const H = hours.length;
  const lo = Math.min(...hours.map((h) => h.quantiles[0]));
  const hi = Math.max(...hours.map((h) => h.quantiles[h.quantiles.length - 1]));
  const pMin = Math.max(-100, Math.floor((lo - 0.08 * (hi - lo)) / 10) * 10);
  const pMax = Math.ceil((hi + 0.08 * (hi - lo)) / 10) * 10;
  const N = 150;
  const grid = Array.from({ length: N }, (_, i) => pMin + ((pMax - pMin) * i) / (N - 1));
  const dens = densities(hours, levels, grid);
  const peak = Math.max(...dens.flat());

  const X0 = -12, X1 = 12, Z0 = 8, Z1 = -8, HMAX = 5;
  const hx = (i) => X0 + ((X1 - X0) * i) / (H - 1);
  const pz = (p) => Z0 + ((Z1 - Z0) * (p - pMin)) / (pMax - pMin);

  const st = stage(el, { camera: [12, 13, 16], target: [0.4, 1.4, 0.6], radius: 11.2 });
  const root = new Group();
  st.scene.add(root);

  // Surface: interpolate 4 columns per hour so the landscape is smooth between hours.
  const SUB = 4;
  const C = (H - 1) * SUB + 1;
  const pos = new Float32Array(C * N * 3);
  const col = new Float32Array(C * N * 3);
  for (let c = 0; c < C; c++) {
    const f = c / SUB;
    const i0 = Math.floor(f);
    const i1 = Math.min(i0 + 1, H - 1);
    const t = f - i0;
    const tt = t * t * (3 - 2 * t);
    for (let r = 0; r < N; r++) {
      const v = (dens[i0][r] * (1 - tt) + dens[i1][r] * tt) / peak;
      const k = (c * N + r) * 3;
      pos[k] = X0 + ((X1 - X0) * c) / (C - 1);
      pos[k + 1] = v * HMAX;
      pos[k + 2] = pz(grid[r]);
      const cc = ramp(Math.min(1, Math.pow(v, 0.8)));
      col[k] = cc.r; col[k + 1] = cc.g; col[k + 2] = cc.b;
    }
  }
  const idx = [];
  for (let c = 0; c < C - 1; c++) {
    for (let r = 0; r < N - 1; r++) {
      const a = c * N + r, b = (c + 1) * N + r;
      idx.push(a, b, a + 1, b, b + 1, a + 1);
    }
  }
  const geo = new BufferGeometry();
  geo.setAttribute("position", new BufferAttribute(pos, 3));
  geo.setAttribute("color", new BufferAttribute(col, 3));
  geo.setIndex(idx);
  geo.computeVertexNormals();
  const surface = new Mesh(geo, new MeshStandardMaterial({
    vertexColors: true, roughness: 0.55, metalness: 0.15, side: DoubleSide, transparent: true, opacity: 0.94,
  }));
  root.add(surface);

  // One glowing ridge line per delivery hour.
  const ridgeMat = () => new LineBasicMaterial({ color: COLORS.ridge, transparent: true, opacity: 0.35, blending: AdditiveBlending, depthWrite: false });
  const ridges = hours.map((_, i) => {
    const pts = grid.map((p, r) => new Vector3(hx(i), (dens[i][r] / peak) * HMAX + 0.02, pz(p)));
    const line = new Line(new BufferGeometry().setFromPoints(pts), ridgeMat());
    root.add(line);
    return line;
  });

  // Median path: where each hour's median sits on its own ridge, lifted slightly.
  const medIdx = levels.indexOf(0.5);
  const medPts = hours.map((h, i) => {
    const m = h.quantiles[medIdx];
    const r = Math.round(((m - pMin) / (pMax - pMin)) * (N - 1));
    return new Vector3(hx(i), (dens[i][Math.max(0, Math.min(N - 1, r))] / peak) * HMAX + 0.12, pz(m));
  });
  root.add(new Line(new BufferGeometry().setFromPoints(medPts),
    new LineBasicMaterial({ color: COLORS.median, transparent: true, opacity: 0.95 })));
  const dotGeo = new SphereGeometry(0.11, 12, 8);
  const dotMat = new MeshBasicMaterial({ color: COLORS.median });
  for (const p of medPts) {
    const d = new Mesh(dotGeo, dotMat);
    d.position.copy(p);
    root.add(d);
  }

  // Floor grid and axis labels.
  const g = [];
  for (let i = 0; i < H; i += 1) g.push(hx(i), 0, Z0, hx(i), 0, Z1);
  const step = (pMax - pMin) > 160 ? 40 : 20;
  for (let p = Math.ceil(pMin / step) * step; p <= pMax; p += step) g.push(X0, 0, pz(p), X1, 0, pz(p));
  root.add(new LineSegments(new BufferGeometry().setAttribute("position", new Float32BufferAttribute(g, 3)),
    new LineBasicMaterial({ color: COLORS.grid, transparent: true, opacity: 0.8 })));
  for (let p = Math.ceil(pMin / step) * step; p <= pMax; p += step) {
    const s = textSprite(`$${p}`);
    s.position.set(X1 + 1.3, 0.05, pz(p));
    root.add(s);
  }
  for (const he of [1, 6, 12, 18, 24]) {
    const s = textSprite(`${he}:00`);
    s.position.set(hx(he - 1), 0.05, Z0 + 1.1);
    root.add(s);
  }
  const ax1 = textSprite("hour ending (EST)", { size: 0.5 });
  ax1.position.set(0, 0.05, Z0 + 2.3);
  root.add(ax1);
  const ax2 = textSprite("price, $/MWh", { size: 0.5 });
  ax2.position.set(X1 + 1.6, 0.05, Z1 - 1.2);
  root.add(ax2);

  // Hover: the nearest delivery hour under the pointer.
  const ray = new Raycaster();
  let hot = -1;
  const setHot = (i) => {
    if (i === hot) return;
    if (hot >= 0) { ridges[hot].material.opacity = 0.35; ridges[hot].material.color.set(COLORS.ridge); }
    hot = i;
    if (hot >= 0) { ridges[hot].material.opacity = 1; ridges[hot].material.color.set(0xffffff); }
    onHover?.(hot >= 0 ? hot : null);
  };
  pointerTracker(st.renderer.domElement, (ndc) => {
    if (!ndc) return setHot(-1);
    ray.setFromCamera(ndc, st.camera);
    const hit = ray.intersectObject(surface)[0];
    if (!hit) return setHot(-1);
    setHot(Math.max(0, Math.min(H - 1, Math.round(((hit.point.x - X0) / (X1 - X0)) * (H - 1)))));
  });

  return { dispose: st.dispose, range: [pMin, pMax], highlight: setHot };
}

// ------------------------------------------- 2. the last 14 days, forecast against actual
export function mountRidges(el, days, { onHover } = {}) {
  // days: [{ day, hours: [{he, q05, q50, q95, actual}] }], oldest first.
  const D = days.length;
  const all = days.flatMap((d) => d.hours.flatMap((h) => [h.q05, h.q95, h.actual ?? h.q50]));
  const pMax = Math.ceil(Math.max(...all) / 20) * 20;
  const pMin = Math.min(0, Math.floor(Math.min(...all) / 20) * 20);
  const X0 = -11, X1 = 11, Y1 = 7.5;
  const hx = (he) => X0 + ((X1 - X0) * (he - 1)) / 23;
  const py = (p) => (Y1 * (p - pMin)) / (pMax - pMin);
  const dz = (i) => (D - 1 - i) * -1.15 + 7; // newest day at the front

  const st = stage(el, { camera: [9, 8, 24], target: [0, 3.4, -1], fov: 34, radius: 9.6 });
  const root = new Group();
  st.scene.add(root);

  const slices = [];
  const pointsIn = [];
  const pointsOut = [];
  days.forEach((d, i) => {
    const z = dz(i);
    const hs = d.hours;
    const verts = [];
    const ids = [];
    hs.forEach((h, k) => {
      verts.push(hx(h.he), py(h.q05), z, hx(h.he), py(h.q95), z);
      if (k) ids.push(2 * k - 2, 2 * k - 1, 2 * k, 2 * k - 1, 2 * k + 1, 2 * k);
    });
    const bg = new BufferGeometry();
    bg.setAttribute("position", new Float32BufferAttribute(verts, 3));
    bg.setIndex(ids);
    const band = new Mesh(bg, new MeshBasicMaterial({
      color: COLORS.band, transparent: true, opacity: 0.16, side: DoubleSide, depthWrite: false,
    }));
    band.userData.day = i;
    root.add(band);
    const edge = (key, op, color = COLORS.band) => new Line(
      new BufferGeometry().setFromPoints(hs.map((h) => new Vector3(hx(h.he), py(h[key]), z))),
      new LineBasicMaterial({ color, transparent: true, opacity: op }),
    );
    const top = edge("q95", 0.45);
    const bot = edge("q05", 0.45);
    const med = edge("q50", 0.9, COLORS.median);
    root.add(top, bot, med);
    slices.push({ band, lines: [top, bot, med] });
    for (const h of hs) {
      if (h.actual == null) continue;
      const inside = h.actual >= h.q05 && h.actual <= h.q95;
      (inside ? pointsIn : pointsOut).push(new Vector3(hx(h.he), py(h.actual), z));
    }
    if ((D - 1 - i) % 2 === 0) {
      const lab = textSprite(d.label, { size: 0.5 });
      lab.position.set(X1 + 2.1, 0.1, z);
      root.add(lab);
    }
  });

  const dummy = new Object3D();
  const sphere = new SphereGeometry(0.075, 10, 8);
  for (const [pts, color] of [[pointsIn, COLORS.inside], [pointsOut, COLORS.outside]]) {
    if (!pts.length) continue;
    const inst = new InstancedMesh(sphere, new MeshBasicMaterial({ color }), pts.length);
    pts.forEach((p, k) => { dummy.position.copy(p); dummy.updateMatrix(); inst.setMatrixAt(k, dummy.matrix); });
    root.add(inst);
  }

  // Back wall and floor guides.
  const g = [];
  const zBack = dz(0) - 1, zFront = dz(D - 1) + 1;
  for (let p = pMin; p <= pMax; p += 20) g.push(X0, py(p), zBack, X1, py(p), zBack);
  for (const he of [1, 6, 12, 18, 24]) g.push(hx(he), 0, zBack, hx(he), 0, zFront);
  root.add(new LineSegments(new BufferGeometry().setAttribute("position", new Float32BufferAttribute(g, 3)),
    new LineBasicMaterial({ color: COLORS.grid })));
  for (let p = pMin; p <= pMax; p += 40) {
    const s = textSprite(`$${p}`, { size: 0.5 });
    s.position.set(X0 - 1.4, py(p), zBack);
    root.add(s);
  }
  for (const he of [1, 6, 12, 18, 24]) {
    const s = textSprite(`${he}:00`, { size: 0.5 });
    s.position.set(hx(he), -0.6, zFront + 0.4);
    root.add(s);
  }

  const ray = new Raycaster();
  let hot = -1;
  const setHot = (i) => {
    if (i === hot) return;
    slices.forEach((s, k) => {
      const on = i < 0 || k === i;
      s.band.material.opacity = i < 0 ? 0.16 : on ? 0.42 : 0.06;
      for (const l of s.lines) l.material.opacity = on ? (l === s.lines[2] ? 0.95 : 0.6) : 0.12;
    });
    hot = i;
    onHover?.(hot >= 0 ? hot : null);
  };
  pointerTracker(st.renderer.domElement, (ndc) => {
    if (!ndc) return setHot(-1);
    ray.setFromCamera(ndc, st.camera);
    const hit = ray.intersectObjects(slices.map((s) => s.band))[0];
    setHot(hit ? hit.object.userData.day : -1);
  });

  return { dispose: st.dispose, highlight: setHot };
}
