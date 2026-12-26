/* SahiGati viewer. Plain JavaScript, no libraries. Opens from a folder, offline.
   Data comes from tools/export_app.py. Nothing typed here leaves the computer. */
"use strict";
(() => {
const SG = window.SG, M = SG.meta;
const $ = (q, r = document) => r.querySelector(q), $$ = (q, r = document) => [...r.querySelectorAll(q)];
const esc = s => String(s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const num = (v, d = 0) => Number(v).toLocaleString("en-IN", { minimumFractionDigits: d, maximumFractionDigits: d });
const rupees = v => v >= 9.95e6 ? `₹${num(v / 1e7, v >= 1e9 ? 0 : 1)} crore` : v >= 1e5 ? `₹${num(v / 1e5, v >= 1e6 ? 0 : 1)} lakh` : `₹${num(Math.round(v / 100) * 100)}`;
const pct = (v, d = 0) => `${(v * 100).toFixed(d)}%`;
const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
const YEARS = 5;                       // working life used for cost per death prevented
const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;

const KIND = [
  { name: "Village street", many: "Village streets" }, { name: "Side-road junction", many: "Side roads" },
  { name: "Surprise bend", many: "Bends" }, { name: "Bus stop", many: "Bus stops" },
  { name: "School", many: "Schools" }, { name: "Level crossing", many: "Rail crossings" }];
const FIRST = [0, 1, 4, 3, 2, 5];      // which hazard names the site
const CLASS = { NH: "National Highway", SH: "State Highway", MDR: "Major District Road" };
const TIERS = [["#f3a26b", "under 0.8"], ["#e0591b", "0.8 to 2"], ["#8f2d06", "over 2"]];
const tier = s => s.deaths >= 0.2 ? 2 : s.deaths >= 0.08 ? 1 : 0;

const sites = SG.sites.map((r, i) => ({ i, rank: i + 1, x: r[0], y: r[1], kind: r[2], d: r[3], label: SG.labels[r[4]], cls: M.classes[r[5]], near: SG.places[r[6]],
  deaths: r[7] / 1e4, saved: r[8] / 1e4, cost: r[9] * 100, arrive: r[10], safe: r[11], metres: r[12] }));
const has = (s, k) => s.kind >> k & 1;
const mainKind = s => FIRST.find(k => has(s, k));
const title = s => { const e = FIRST.filter(k => has(s, k)); return KIND[e[0]].name + (e.length > 1 ? " with " + KIND[e[1]].name.toLowerCase() : ""); };
const road = s => s.label || CLASS[s.cls];
const latlon = s => [M.lat0 + s.y / M.ky, M.lon0 + s.x / M.kx];
const key = s => latlon(s).map(v => v.toFixed(4)).join(",");

/* ---------- field checks, kept in this browser only ---------- */
let checks = {};
try { checks = JSON.parse(localStorage.getItem("sahigati-checks") || "{}"); } catch (e) { /* private window */ }
const setCheck = (s, v) => { if (v) checks[key(s)] = v; else delete checks[key(s)]; try { localStorage.setItem("sahigati-checks", JSON.stringify(checks)); } catch (e) { /* ignore */ } };
const dropped = s => ["done", "no"].includes(checks[key(s)]);

/* ---------- geometry helpers ---------- */
const add = (p, a, close, s = 0) => { let x = a[s], y = a[s + 1]; p.moveTo(x, y); for (let i = s + 2; i < a.length; i += 2) { x += a[i]; y += a[i + 1]; p.lineTo(x, y); } if (close) p.closePath(); };
const bytes = (b, T) => { const s = atob(b), a = new Uint8Array(s.length); for (let i = 0; i < s.length; i++) a[i] = s.charCodeAt(i); return new T(a.buffer); };
const boxOf = (a, s = 0, b = [1e9, 1e9, -1e9, -1e9]) => { let x = 0, y = 0; for (let i = s; i < a.length; i += 2) { x += a[i]; y += a[i + 1]; if (x < b[0]) b[0] = x; if (y < b[1]) b[1] = y; if (x > b[2]) b[2] = x; if (y > b[3]) b[3] = y; } return b; };
// one drawable shape and the box it fills: shapes outside the view are skipped
const shape = (a, close, s = 0) => { const p = new Path2D(); add(p, a, close, s); return { p, b: boxOf(a, s) }; };
const base = {
  land: SG.districts.map(d => { const p = new Path2D(), b = [1e9, 1e9, -1e9, -1e9]; d.rings.forEach(r => { add(p, r, true); boxOf(r, 0, b); }); d.box = b; return { p, b }; }),
  water: SG.water.map(w => shape(w, true)), river: SG.rivers.map(w => shape(w)), rail: SG.rail.map(w => shape(w)),
  road: [0, 1, 2].map(c => SG.roads.filter(r => r[0] === c).map(r => shape(r[3]))) };
const STATE = SG.districts.reduce((b, d) => [Math.min(b[0], d.box[0]), Math.min(b[1], d.box[1]), Math.max(b[2], d.box[2]), Math.max(b[3], d.box[3])], [1e9, 1e9, -1e9, -1e9]);

/* ---------- district detail, loaded when needed ---------- */
const loaded = {};
function load(d, cb) {
  if (loaded[d]) return cb(loaded[d]);
  const slug = SG.districts[d].slug, done = () => { loaded[d] = loaded[d] || unpack(SG.detail[slug]); delete SG.detail[slug]; cb(loaded[d]); };
  if (SG.detail[slug]) return done();
  const s = document.createElement("script"); s.src = `data/d_${slug}.js`; s.onload = done; s.onerror = () => cb(null); document.head.append(s);
}
function unpack(D) {
  const roads = D.roads.map(r => {
    const dx = bytes(r.dx, Int8Array), dy = bytes(r.dy, Int8Array), x = new Float32Array(r.n), y = new Float32Array(r.n), parts = []; let a = r.x, b = r.y;
    x[0] = a / 10; y[0] = b / 10;
    for (let i = 1; i < r.n; i++) { a += dx[i - 1]; b += dy[i - 1]; x[i] = a / 10; y[i] = b / 10; }
    for (let s = 0; s < r.n - 1; s += 200) { const p = new Path2D(), q = [1e9, 1e9, -1e9, -1e9]; for (let i = s; i <= Math.min(s + 200, r.n - 1); i++) { i === s ? p.moveTo(x[i], y[i]) : p.lineTo(x[i], y[i]); q[0] = Math.min(q[0], x[i]); q[1] = Math.min(q[1], y[i]); q[2] = Math.max(q[2], x[i]); q[3] = Math.max(q[3], y[i]); } parts.push({ p, b: q }); }
    return { c: r.c, label: SG.labels[r.l], divided: !!r.w, n: r.n, x, y, safe: bytes(r.s, Uint8Array), into: bytes(r.a, Uint8Array), houses: bytes(r.h, Uint8Array), risk: bytes(r.r, Uint8Array), parts, sites: [] };
  });
  const byIndex = new Map();
  D.sites.forEach(q => { const o = { i: q[0], road: roads[q[1]], o0: q[2], o1: q[3], houses: q[4], arms: q[5], bus: q[6], school: q[7], rail: q[8], times: q[9], near: q[10], order: q[11],
    bends: q[12].map(b => ({ R: b[0], len: b[1], safe: b[2], gap: b[3], left: !!b[4], road: roads[b[5]], i0: b[6], i1: b[7] })), other: q[13] ? { road: roads[q[13][0]], o0: q[13][1], o1: q[13][2] } : null };
    byIndex.set(o.i, o); o.road.sites.push(o); if (o.other && o.other.road !== o.road) o.other.road.sites.push({ ...o, ...o.other }); });
  roads.forEach(r => r.sites.sort((a, b) => a.o0 - b.o0));
  const laneShapes = [[], [], []], lanes = D.lanes.map(l => { laneShapes[l[0]].push(shape(l, false, 1)); const p = []; let x = 0, y = 0; for (let i = 1; i < l.length; i += 2) { x += l[i]; y += l[i + 1]; p.push([x, y]); } return { k: l[0], p }; });
  const grid = new Map(); { let x = 0, y = 0; for (let i = 0; i < D.houses.length; i += 2) { x += D.houses[i]; y += D.houses[i + 1]; const k = Math.floor(x / 500) + "," + Math.floor(y / 500); (grid.get(k) || grid.set(k, []).get(k)).push(x, y); } }
  return { roads, byIndex, laneShapes, lanes, grid };
}

/* ---------- view: pan, zoom, turn ---------- */
class View {
  constructor(canvas) { this.c = canvas; this.g = canvas.getContext("2d"); this.x = this.y = this.turn = 0; this.k = 0.001; this.ax = this.ay = 0.5; }
  size() { const r = this.c.getBoundingClientRect(), q = devicePixelRatio || 1; if (r.width && (this.W !== r.width || this.H !== r.height || this.q !== q)) { this.W = r.width; this.H = r.height; this.q = q; this.c.width = r.width * q; this.c.height = r.height * q; } return !!r.width; }
  world() { const { q, k } = this, c = Math.cos(this.turn) * k, s = Math.sin(this.turn) * k, ox = this.W * this.ax, oy = this.H * this.ay; this.g.setTransform(q * c, -q * s, -q * s, -q * c, q * (ox - c * this.x + s * this.y), q * (oy + s * this.x + c * this.y)); }
  screen() { this.g.setTransform(this.q, 0, 0, this.q, 0, 0); }
  to(x, y) { const c = Math.cos(this.turn) * this.k, s = Math.sin(this.turn) * this.k, dx = x - this.x, dy = y - this.y; return [this.W * this.ax + c * dx - s * dy, this.H * this.ay - s * dx - c * dy]; }
  from(px, py) { const dx = (px - this.W * this.ax) / this.k, dy = -(py - this.H * this.ay) / this.k; return [this.x + dx, this.y + dy]; }
  fitted(b, pad = 40) { return { x: (b[0] + b[2]) / 2, y: (b[1] + b[3]) / 2, k: Math.min((this.W - 2 * pad) / Math.max(b[2] - b[0], 1), (this.H - 2 * pad) / Math.max(b[3] - b[1], 1)) }; }
  get reach() { return Math.hypot(this.W, this.H) / this.k * 0.75; }
}

/* Background shared by the map and the drive view */
function drawBase(v, D, here) {
  const g = v.g, k = v.k, px = n => n / k;
  v.screen(); g.fillStyle = "#dbe4e8"; g.fillRect(0, 0, v.W, v.H);
  v.world(); g.lineJoin = g.lineCap = "round";
  const R = v.reach, seen = q => q.b[0] < v.x + R && q.b[2] > v.x - R && q.b[1] < v.y + R && q.b[3] > v.y - R;
  const stroke = a => a.forEach(q => { if (seen(q)) g.stroke(q.p); }), fill = a => a.forEach(q => { if (seen(q)) g.fill(q.p); });
  g.fillStyle = g.strokeStyle = "#f4f2ea"; g.lineWidth = px(1); fill(base.land); stroke(base.land);
  if (here >= 0 && k < 0.05) { g.fillStyle = "#fffdf6"; fill([base.land[here]]); }
  g.fillStyle = "#b9d6e4"; fill(base.water); g.strokeStyle = "#b9d6e4"; g.lineWidth = px(clamp(k * 90, 1, 14)); stroke(base.river);
  g.strokeStyle = "#cbc5b6"; g.lineWidth = px(k < 0.02 ? 1 : 1.5); stroke(base.land);
  if (here >= 0) { g.strokeStyle = "#7d8a93"; g.lineWidth = px(1.8); stroke([base.land[here]]); }
  if (k > 0.004) { g.strokeStyle = "#a9a79f"; g.lineWidth = px(1.2); g.setLineDash([px(7), px(4)]); stroke(base.rail); g.setLineDash([]); }
  if (D && k > 0.015) {
    const w = [3, 4, 5.5];
    for (const pass of [0, 1]) D.laneShapes.forEach((a, i) => { g.strokeStyle = pass ? "#fff" : "#cdc7b8"; g.lineWidth = Math.max(w[i] + (pass ? 0 : 2.5), px((pass ? .6 : 1.4) + i * .4)); if (!pass || k > 0.15) stroke(a); });
    if (k > 0.1) {
      g.fillStyle = k > 0.3 ? "#c9b79c" : "#d3c5ae"; const s = Math.max(9, px(2.2));
      for (let a = Math.floor((v.x - R) / 500); a <= (v.x + R) / 500; a++) for (let b = Math.floor((v.y - R) / 500); b <= (v.y + R) / 500; b++) { const h = D.grid.get(a + "," + b); if (h) for (let i = 0; i < h.length; i += 2) g.fillRect(h[i] - s / 2, h[i + 1] - s / 2, s, s); }
    }
  }
  const close = D && k > 0.02;
  [[2, "#aeb6bd", 1], [1, "#8b97a1", 1.5], [0, "#5d6b77", 2.1]].forEach(([c, col, w]) => { g.strokeStyle = col; g.lineWidth = px(clamp(w * (0.7 + k * 60), w * .8, w * 2.2)); if (k < 0.12 || !D) stroke(base.road[c]); });
  if (close) for (const pass of [0, 1]) D.roads.forEach(r => { g.strokeStyle = pass ? "#fff" : ["#4b5964", "#6b7884", "#8b959e"][r.c]; g.lineWidth = pass ? Math.max(r.divided ? 7.5 : 7, px(1.6)) : Math.max(11, px(4)); stroke(r.parts); });
}

/* ---------- Indian road signs, drawn small ---------- */
const sign = {
  tri(g, x, y, s, t) { g.beginPath(); g.moveTo(x, y - s * .62); g.lineTo(x + s * .62, y + s * .46); g.lineTo(x - s * .62, y + s * .46); g.closePath(); g.fillStyle = "#fff"; g.strokeStyle = "#d62f2f"; g.lineWidth = s * .14; g.lineJoin = "round"; g.fill(); g.stroke(); g.fillStyle = "#17212b"; g.strokeStyle = "#17212b"; g.lineWidth = s * .1; glyph(g, t, x, y + s * .13, s * .42); },
  curve(g, x, y, s, t) { sign.tri(g, x, y - s * .22, s, t[0]); g.fillStyle = "#fff"; g.strokeStyle = "#17212b"; g.lineWidth = 1.2; g.beginPath(); g.roundRect(x - s * .42, y + s * .34, s * .84, s * .46, 2); g.fill(); g.stroke(); text(g, t[1], x, y + s * .57, s * .4); },
  limit(g, x, y, s, t) { g.beginPath(); g.arc(x, y, s * .5, 0, 7); g.fillStyle = "#fff"; g.fill(); g.strokeStyle = "#d62f2f"; g.lineWidth = s * .14; g.stroke(); text(g, t, x, y, s * .42); },
  stop(g, x, y, s) { g.beginPath(); for (let i = 0; i < 8; i++) { const a = Math.PI / 8 + i * Math.PI / 4; g.lineTo(x + s * .56 * Math.cos(a), y + s * .56 * Math.sin(a)); } g.closePath(); g.fillStyle = "#d62f2f"; g.fill(); g.strokeStyle = "#fff"; g.lineWidth = 1.5; g.stroke(); text(g, "STOP", x, y, s * .3, "#fff"); },
  board(g, x, y, s, t) { g.font = `700 ${s * .4}px "Segoe UI",sans-serif`; const w = Math.max(g.measureText(t).width + 12, s); g.fillStyle = "#0b6b3a"; g.strokeStyle = "#fff"; g.lineWidth = 1.5; g.beginPath(); g.roundRect(x - w / 2, y - s * .34, w, s * .68, 3); g.fill(); g.stroke(); text(g, t, x, y, s * .4, "#fff"); },
};
const text = (g, t, x, y, s, c = "#17212b") => { g.font = `800 ${s}px "Segoe UI",sans-serif`; g.fillStyle = c; g.textAlign = "center"; g.textBaseline = "middle"; g.fillText(t, x, y + s * .04); };
function glyph(g, t, x, y, s) {
  g.beginPath(); g.lineCap = "round";
  if (t === "side") { g.moveTo(x, y + s * .5); g.lineTo(x, y - s * .55); g.moveTo(x, y); g.lineTo(x + s * .5, y); }
  else if (t === "left" || t === "right") { const d = t === "left" ? -1 : 1; g.moveTo(x - d * s * .25, y + s * .5); g.quadraticCurveTo(x - d * s * .25, y - s * .1, x + d * s * .35, y - s * .35); }
  else if (t === "walk") { g.arc(x, y - s * .45, s * .14, 0, 7); g.moveTo(x, y - s * .2); g.lineTo(x, y + s * .1); g.lineTo(x - s * .25, y + s * .5); g.moveTo(x, y + s * .1); g.lineTo(x + s * .25, y + s * .5); }
  else if (t === "homes") { g.rect(x - s * .45, y - s * .1, s * .35, s * .5); g.rect(x + s * .08, y - s * .35, s * .35, s * .75); }
  else if (t === "rail") { g.moveTo(x - s * .4, y - s * .3); g.lineTo(x + s * .4, y + s * .4); g.moveTo(x + s * .4, y - s * .3); g.lineTo(x - s * .4, y + s * .4); }
  g.stroke();
}

/* ---------- where each ordered item goes ---------- */
const at = (r, i) => { i = clamp(i, 0, r.n - 1); const a = Math.floor(i), b = Math.min(a + 1, r.n - 1), t = i - a; return [r.x[a] + (r.x[b] - r.x[a]) * t, r.y[a] + (r.y[b] - r.y[a]) * t]; };
const dir = (r, i) => { const a = at(r, i - 1.5), b = at(r, i + 1.5), l = Math.hypot(b[0] - a[0], b[1] - a[1]) || 1; return [(b[0] - a[0]) / l, (b[1] - a[1]) / l]; };
const beside = (r, i, left, off) => { const p = at(r, i), u = dir(r, i), s = left ? 1 : -1; return [p[0] - u[1] * s * off, p[1] + u[0] * s * off]; };
const CHEVRON = [[50, 15], [100, 20], [200, 30], [300, 45], [400, 60], [500, 70], [1e9, 80]];
// same speed bands as treatments.py: how far ahead the warning sign and the rumble strips go, in 10 m steps
const BAND = v => v <= 50 ? [4.5, [5]] : v <= 65 ? [8, [5, 8]] : v <= 80 ? [15, [5, 8, 12]] : [21, [5, 8, 12, 18]];
function plan(s, o, D) {
  const r = o.road, items = [], [warn, bars] = BAND(s.arrive), mid = (o.o0 + o.o1) / 2, put = (type, p, t) => items.push({ type, x: p[0], y: p[1], t }), post = (type, r, i, left, t) => { const p = beside(r, i, left, 12), q = at(r, i); items.push({ type, x: p[0], y: p[1], rx: q[0], ry: q[1], t }); };
  const legs = [{ r, a: o.o0, b: o.o1, f: true }];              // f: traffic runs with the point order
  if (!r.divided) legs.push({ r, a: o.o0, b: o.o1, f: false }); else if (o.other) legs.push({ r: o.other.road, a: o.other.o0, b: o.other.o1, f: true });
  const approach = (tri, limit, gate) => legs.forEach(({ r, a, b, f }) => {
    const inset = gate ? 0 : Math.min(3, (b - a) / 2), e = f ? a + inset : b - inset, d = f ? -1 : 1;
    post("tri", r, e + d * warn, f, tri);
    if (gate) { post("board", r, e + d * .5, f, s.near || "Village"); post("limit", r, e + d * .5, !f, limit); } else post("limit", r, e + d * warn * .6, f, limit);
    bars.forEach(q => items.push({ type: "bars", r, i: e + d * q, f }));
  });
  if (has(s, 0)) {
    approach("homes", "40", true);
    const reps = Math.max(Math.floor(s.metres / 250) - 1, 0);      // same rule as treatments.village
    legs.forEach(({ r, a, b, f }) => { for (let j = 1; j <= reps; j++) { const i = a + (b - a) * j / (reps + 1); post("limit", r, i, f, "40"); items.push({ type: "bars", r, i, f }); } });
    if (o.bus + o.school) items.push({ type: "zebra", r, i: mid });
  } else if (has(s, 1)) approach("side", "50");
  if (!has(s, 0) && (has(s, 3) || has(s, 4))) { approach("walk", has(s, 4) ? "30" : "40"); items.push({ type: "zebra", r, i: mid }); }
  if (has(s, 5)) approach("rail", "30");
  o.bends.forEach(b => {
    const [w, sets] = BAND(b.safe + b.gap), step = CHEVRON.find(q => b.R <= q[0])[1] / 10;
    (b.road.divided ? [true] : [true, false]).forEach(f => {
      const e = f ? b.i0 : b.i1, d = f ? -1 : 1;
      post("curve", b.road, e + d * w, f, [(b.left ? f : !f) ? "left" : "right", String(Math.floor(b.safe / 5) * 5)]);
      if (b.gap >= 25) sets.forEach(q => items.push({ type: "bars", r: b.road, i: e + d * q, f }));
    });
    for (let i = b.i0 - 1; i <= b.i1 + 1; i += step) items.push({ type: "chev", r: b.road, i, left: b.left });
  });
  // STOP signs: follow the mapped side roads that touch this site
  const spans = legs.filter((l, i) => !i || l.r !== legs[0].r), seen = [];
  const away = p => { let m = 1e9; spans.forEach(({ r, a, b }) => { for (let i = Math.max(a - 3, 0); i <= Math.min(b + 3, r.n - 1); i++) m = Math.min(m, Math.hypot(r.x[i] - p[0], r.y[i] - p[1])); }); return m; };
  if (o.arms) D.lanes.concat(D.roads.filter(q => q !== r && q.c > r.c).map(q => ({ k: 3, r: q }))).forEach(l => {
    if (!l.k) return;
    const P = l.p || Array.from({ length: Math.ceil(l.r.n / 3) }, (_, i) => [l.r.x[i * 3], l.r.y[i * 3]]);
    for (const [e, n] of [[0, 1], [P.length - 1, -1]]) {
      const p = P[e]; if (!p || Math.abs(p[0] - s.x) > 1500 || Math.abs(p[1] - s.y) > 1500 || away(p) > 14) continue;
      let q = p, w = 0; for (let j = e + n; P[j] && w < 24; j += n) { const L = Math.hypot(P[j][0] - q[0], P[j][1] - q[1]); if (w + L >= 24) { const t = (24 - w) / L; q = [q[0] + (P[j][0] - q[0]) * t, q[1] + (P[j][1] - q[1]) * t]; w = 24; } else { w += L; q = P[j]; } }
      if (w > 8 && away(q) > 9 && !seen.some(z => Math.hypot(z[0] - q[0], z[1] - q[1]) < 18)) { seen.push(q); put("stop", q); }
    }
  });
  return items;
}
function drawPlan(v, items) {
  const g = v.g, k = v.k;
  v.world();
  items.forEach(t => {
    if (!["bars", "zebra", "chev"].includes(t.type)) return;
    const p = at(t.r, t.i), u = dir(t.r, t.i), w = t.r.divided ? 3.7 : 3.5;
    if (t.type === "bars") { g.strokeStyle = "#f2a600"; g.lineCap = "butt"; g.lineWidth = Math.max(.35, 1 / k); const l = t.f ? 1 : -1, a = t.r.divided ? -w : 0; for (let i = 0; i < (k > .8 ? 6 : 3); i++) { const o = (i - 2.5) * (k > .8 ? 1 : 2), x = p[0] + u[0] * o, y = p[1] + u[1] * o; g.beginPath(); g.moveTo(x - u[1] * l * a, y + u[0] * l * a); g.lineTo(x - u[1] * l * w, y + u[0] * l * w); g.stroke(); } }
    if (t.type === "zebra") { g.strokeStyle = "#17212b"; g.lineCap = "butt"; g.lineWidth = 1; for (let i = -3; i <= 3; i++) { const x = p[0] - u[1] * i, y = p[1] + u[0] * i; g.beginPath(); g.moveTo(x - u[0] * 2, y - u[1] * 2); g.lineTo(x + u[0] * 2, y + u[1] * 2); g.stroke(); } }
    if (t.type === "chev") { const q = beside(t.r, t.i, !t.left, 10), s = Math.max(3, 9 / k); g.save(); g.translate(q[0], q[1]); g.fillStyle = "#f7c600"; g.strokeStyle = "#17212b"; g.lineWidth = s * .2; g.beginPath(); g.rect(-s / 2, -s / 2, s, s); g.fill(); g.beginPath(); const d = t.left ? -1 : 1; g.moveTo(-s * .16 * d, s * .32); g.lineTo(s * .18 * d, 0); g.lineTo(-s * .16 * d, -s * .32); g.stroke(); g.restore(); }
  });
  v.screen(); const s = clamp(k * 22, 17, 34);
  items.forEach(t => {
    if (!sign[t.type]) return; let [x, y] = v.to(t.x, t.y); if (x < -60 || y < -60 || x > v.W + 60 || y > v.H + 60) return;
    if (t.rx !== undefined) {
      const [a, b] = v.to(t.rx, t.ry), l = Math.hypot(x - a, y - b) || 1, u = (x - a) / l, w = (y - b) / l; g.font = `700 ${s * .4}px "Segoe UI",sans-serif`;
      const half = t.type === "board" ? Math.abs(u) * Math.max(g.measureText(t.t).width + 12, s) / 2 + Math.abs(w) * s * .34 : s * (t.type === "curve" ? .72 : .6), m = Math.max(l, 5.5 * k + 3 + half); x = a + u * m; y = b + w * m;
    }
    sign[t.type](g, x, y, s, t.t);
  });
}

/* ---------- map tab ---------- */
const map = new View($("#canvas"));
const cur = { d: SG.districts.findIndex(d => d.name === "Ganjam"), kinds: 63, sort: "value", q: "", sel: null, det: null, D: null, plan: [], show: 60 };
const inArea = s => cur.d < 0 || s.d === cur.d;
const visible = s => inArea(s) && (s.kind & cur.kinds);
let queued = false;
const paint = () => { if (!queued) { queued = true; requestAnimationFrame(() => { queued = false; drawMap(); }); } };

function drawMap() {
  if (!map.size()) return;
  const g = map.g, k = map.k, D = cur.D;
  drawBase(map, D, cur.sel ? cur.sel.d : cur.d);
  if (D && k > 0.03) {               // colour the road itself where the speed gap is
    map.world(); g.lineCap = "round";
    D.byIndex.forEach(o => { const s = sites[o.i]; if (!(s.kind & cur.kinds)) return; if (Math.abs(s.x - map.x) > map.reach || Math.abs(s.y - map.y) > map.reach) return;
      g.strokeStyle = TIERS[tier(s)][0]; g.globalAlpha = cur.sel && cur.sel !== s ? .45 : .95; g.lineWidth = Math.max(6, 4 / k); g.beginPath(); [o, o.other].forEach(q => { if (q) for (let i = q.o0; i <= q.o1; i++) i === q.o0 ? g.moveTo(q.road.x[i], q.road.y[i]) : g.lineTo(q.road.x[i], q.road.y[i]); }); g.stroke(); });
    g.globalAlpha = 1;
  }
  map.screen();
  if (k < 0.35) {
    const R = clamp(k * 900, 1.6, 7), order = sites.filter(s => (cur.d < 0 || s.d === cur.d || k > 0.004) && (s.kind & cur.kinds));
    for (let t = 0; t < 3; t++) order.forEach(s => {
      if (tier(s) !== t || s === cur.sel) return; const [x, y] = map.to(s.x, s.y); if (x < -9 || y < -9 || x > map.W + 9 || y > map.H + 9) return;
      const far = !inArea(s), r = R * (1 + t * .28); g.globalAlpha = far ? .3 : 1; g.beginPath(); g.arc(x, y, r + (R > 3 ? 1.5 : .4), 0, 7); g.fillStyle = "#fff"; g.fill(); g.beginPath(); g.arc(x, y, r, 0, 7); g.fillStyle = TIERS[t][0]; g.fill();
    });
    g.globalAlpha = 1;
  }
  g.textAlign = "center"; g.textBaseline = "middle";
  const boxes = [], label = (t, x, y, f, c) => { g.font = f; const w = g.measureText(t).width / 2 + 5; if (x < 0 || y < 0 || x > map.W || y > map.H || boxes.some(b => Math.abs(b[0] - x) < b[2] + w && Math.abs(b[1] - y) < 17 || b[3] === t && Math.hypot(b[0] - x, b[1] - y) < 300)) return; boxes.push([x, y, w, t]); g.lineWidth = 3.5; g.strokeStyle = "rgba(255,255,255,.92)"; g.strokeText(t, x, y); g.fillStyle = c; g.fillText(t, x, y); };
  if (k < 0.006) SG.districts.forEach((d, i) => { if (cur.d < 0 || i === cur.d) label(d.name.toUpperCase(), ...map.to((d.box[0] + d.box[2]) / 2, (d.box[1] + d.box[3]) / 2), `600 ${i === cur.d ? 13 : 11}px "Segoe UI"`, "#5a6570"); });
  SG.towns.filter(t => t[3] || k > 0.0025).sort((a, b) => b[3] - a[3] || b[4] - a[4]).forEach(t => { if (k < 0.2) label(t[0], ...map.to(t[1], t[2]), `${t[3] ? 700 : 600} ${t[3] ? 14 : 12.5}px "Segoe UI"`, "#17212b"); });
  if (D && k > 0.006) D.roads.forEach(r => { if (r.label && r.c < 2) for (let i = 60; i < r.n; i += Math.round(3200 / (k * 100) / 3)) { const p = map.to(r.x[i], r.y[i]); label(r.label, ...p, '700 11.5px "Segoe UI"', "#0d4f5c"); } });
  if (cur.sel) {
    if (k > 0.12) drawPlan(map, cur.plan);
    else { const [x, y] = map.to(cur.sel.x, cur.sel.y); g.beginPath(); g.arc(x, y, 11, 0, 7); g.lineWidth = 4; g.strokeStyle = "#17212b"; g.stroke(); }
  }
  const want = 110 / k, unit = [10, 20, 50, 100, 200, 500, 1e3, 2e3, 5e3, 1e4, 2e4, 5e4, 1e5].filter(u => u <= want).pop() || 10;
  $("#scale span").style.width = unit * k + "px"; $("#scale b").textContent = unit >= 1000 ? unit / 1000 + " km" : unit + " m";
}
let flight = 0;
function fly(t, done) {
  cancelAnimationFrame(flight);
  if (calm || !map.W) { Object.assign(map, t); paint(); return done && done(); }
  const a = { x: map.x, y: map.y, k: map.k }, t0 = performance.now(), far = Math.hypot(t.x - a.x, t.y - a.y) * Math.min(a.k, t.k) / map.W, ms = clamp(500 + far * 500, 500, 1300);
  const dip = Math.min(a.k, t.k) / Math.max(1, far * .7), step = n => {
    const u = clamp((n - t0) / ms, 0, 1), e = u < .5 ? 4 * u ** 3 : 1 - (-2 * u + 2) ** 3 / 2, z = far > 1.2 ? Math.log(dip / Math.sqrt(a.k * t.k)) * Math.sin(Math.PI * e) : 0;
    map.k = Math.exp(Math.log(a.k) * (1 - e) + Math.log(t.k) * e + Math.min(z, 0)); map.x = a.x + (t.x - a.x) * e; map.y = a.y + (t.y - a.y) * e; drawMap();
    if (u < 1) flight = requestAnimationFrame(step); else if (done) done();
  };
  flight = requestAnimationFrame(step);
}
const home = () => fly(map.fitted(cur.d < 0 ? STATE : SG.districts[cur.d].box, 30));

{ // mouse, touch, keys
  const c = map.c, pts = new Map(); let moved = 0, pinch = 0;
  const pick = (x, y) => { let b = null, bd = 14; for (const s of sites) { if (!(s.kind & cur.kinds)) continue; const [px, py] = map.to(s.x, s.y), d = Math.hypot(px - x, py - y) - (inArea(s) ? 1 : 0); if (d < bd) { bd = d; b = s; } } return b; };
  const zoom = (f, x = map.W / 2, y = map.H / 2) => { cancelAnimationFrame(flight); const w = map.from(x, y); map.k = clamp(map.k * f, 0.0008, 6); const n = map.from(x, y); map.x += w[0] - n[0]; map.y += w[1] - n[1]; paint(); };
  const xy = e => { const r = c.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top]; };
  c.addEventListener("wheel", e => { e.preventDefault(); zoom(Math.exp(-e.deltaY * .0016), ...xy(e)); }, { passive: false });
  c.addEventListener("pointerdown", e => { c.setPointerCapture(e.pointerId); pts.set(e.pointerId, xy(e)); moved = 0; pinch = 0; cancelAnimationFrame(flight); });
  c.addEventListener("pointermove", e => {
    const p = xy(e), o = pts.get(e.pointerId), tip = $("#tip");
    if (o) { tip.hidden = true;
      if (pts.size === 1) { map.x -= (p[0] - o[0]) / map.k; map.y += (p[1] - o[1]) / map.k; moved += Math.abs(p[0] - o[0]) + Math.abs(p[1] - o[1]); if (moved > 4) c.classList.add("drag"); }
      pts.set(e.pointerId, p); if (pts.size === 2) { const [a, b] = [...pts.values()], d = Math.hypot(a[0] - b[0], a[1] - b[1]); if (pinch) zoom(d / pinch, (a[0] + b[0]) / 2, (a[1] + b[1]) / 2); pinch = d; moved = 9; } paint(); return; }
    const s = pick(...p); c.classList.toggle("hit", !!s); tip.hidden = !s;
    if (s) { tip.innerHTML = `<b>${esc(title(s))}</b><br>${esc(road(s))}${s.near ? ", near " + esc(s.near) : ""}<br>Arrive ${s.arrive}, safe ${s.safe} km/h`; tip.style.left = clamp(p[0] + 14, 0, map.W - 270) + "px"; tip.style.top = Math.max(p[1] - 20, 4) + "px"; }
  });
  const up = e => { c.classList.remove("drag"); const p = pts.get(e.pointerId); pts.delete(e.pointerId); if (p && moved < 5) { const s = pick(...p); if (s) open(s); } };
  c.addEventListener("pointerup", up); c.addEventListener("pointercancel", e => pts.delete(e.pointerId)); c.addEventListener("pointerleave", () => { $("#tip").hidden = true; });
  c.addEventListener("keydown", e => { const s = 60 / map.k, m = { ArrowLeft: [-s, 0], ArrowRight: [s, 0], ArrowUp: [0, s], ArrowDown: [0, -s] }[e.key]; if (m) { map.x += m[0]; map.y += m[1]; paint(); e.preventDefault(); } else if (e.key === "+" || e.key === "=") zoom(1.4); else if (e.key === "-") zoom(1 / 1.4); else if (e.key === "Escape") close(); });
  $("#zin").onclick = () => zoom(1.6); $("#zout").onclick = () => zoom(1 / 1.6); $("#zfit").onclick = () => { if (cur.sel) close(); else home(); };
}
new ResizeObserver(() => paint()).observe($(".mapwrap"));

function chips() {
  $("#chips").innerHTML = KIND.map((k, i) => `<button data-k="${i}" aria-pressed="${!!(cur.kinds >> i & 1)}">${k.many}</button>`).join("");
  $$("#chips button").forEach(b => b.onclick = () => { const i = +b.dataset.k; cur.kinds = cur.kinds === 63 ? 1 << i : cur.kinds ^ 1 << i; if (!cur.kinds) cur.kinds = 63; chips(); if (!cur.sel) list(); paint(); });
}
function legend(plan) {
  $("#legend").innerHTML = plan ? `<b>Proposed at this site</b><div><i class="bars"></i>rumble strips, 5 mm paint</div><div><i class="chv">&lsaquo;</i>chevron board</div><div><i class="gate"></i>village gate</div><div><i class="house"></i>building (from satellite)</div>` : `<b>Deaths expected at the site in<br>ten years if nothing changes</b>` + TIERS.map(t => `<div><i class="dot" style="background:${t[0]}"></i>${t[1]}</div>`).join("") + `<div><i class="bar" style="background:#5d6b77"></i>National Highway</div><div><i class="bar" style="background:#8b97a1"></i>State Highway</div><div><i class="bar" style="background:#aeb6bd"></i>Major District Road</div>`;
}
legend();

const sorted = () => { const a = sites.filter(visible), q = cur.q.trim().toLowerCase(), f = q ? a.filter(s => (s.near + " " + s.label + " " + title(s)).toLowerCase().includes(q)) : a; return cur.sort === "deaths" ? f.sort((x, y) => y.deaths - x.deaths) : cur.sort === "gap" ? f.sort((x, y) => (y.arrive - y.safe) - (x.arrive - x.safe) || x.rank - y.rank) : f; };
function row(s, n) { return `<button class="site" data-i="${s.i}"><span class="rk">${n}</span><span><span class="nm">${esc(title(s))}</span><br><small>${esc(road(s))}${s.near ? " · near " + esc(s.near) : ""}${checks[key(s)] ? " · " + { ok: "confirmed on site", done: "already treated", no: "not a hazard" }[checks[key(s)]] : ""}</small></span><span class="rt"><b>${s.arrive} → ${s.safe}</b><br><small>${rupees(s.cost)}</small></span></button>`; }
function list() {
  const a = sorted(), sum = k => a.reduce((t, s) => t + s[k], 0), where = cur.d < 0 ? "Odisha" : SG.districts[cur.d].name;
  $("#panel").innerHTML = `<h2>${esc(where)}: ${num(a.length)} places where the road surprises drivers</h2>
    <div class="sum"><div><b>${num(sum("deaths"), a.length < 2000 ? 0 : 0)}</b><small>deaths a year expected at these places</small></div><div><b>${num(sum("saved"), 0)}</b><small>could be prevented a year (cautious estimate)</small></div><div><b>${rupees(sum("cost"))}</b><small>to treat all of them</small></div><div><b>${num(sum("metres") / 1000)} km</b><small>of road, out of ${num(cur.d < 0 ? M.km : SG.districts[cur.d].km)} km</small></div></div>
    <div class="find"><input id="q" type="search" placeholder="Find a village or road" aria-label="Find a village or road" value="${esc(cur.q)}"><select id="sort" aria-label="Sort by"><option value="value">Most lives per rupee</option><option value="deaths">Most deaths expected</option><option value="gap">Biggest speed gap</option></select></div>
    <div id="rows"></div>`;
  const rows = () => { const b = sorted(); $("#rows").innerHTML = b.slice(0, cur.show).map((s, i) => row(s, i + 1)).join("") + (b.length > cur.show ? `<button class="btn more">Show more</button>` : "") || "<p>No match.</p>"; $$("#rows .site").forEach(e => e.onclick = () => open(sites[+e.dataset.i])); const m = $("#rows .more"); if (m) m.onclick = () => { cur.show += 100; rows(); }; };
  $("#sort").value = cur.sort; $("#sort").onchange = e => { cur.sort = e.target.value; rows(); }; $("#q").oninput = e => { cur.q = e.target.value; cur.show = 60; rows(); }; rows(); $("#panel").scrollTop = 0;
}
function close() { cur.sel = cur.det = null; cur.plan = []; legend(); list(); home(); }

function why(s, o) {
  const p = []; const h = Math.round(o.houses);
  if (has(s, 0)) p.push(`Houses open onto the road for ${num(Math.round(s.metres / 10) * 10)} m, about ${h} every 100 m.`);
  if (o.arms) p.push(`${o.arms === 1 ? "A side road joins" : o.arms + " side roads join"} here.`);
  if (o.bus) p.push(`${o.bus === 1 ? "There is a bus stop" : "There are " + o.bus + " bus stops"}.`); if (o.school) p.push(`${o.school === 1 ? "There is a school" : "There are " + o.school + " schools"}.`); if (o.rail) p.push("A railway crosses the road.");
  if (o.bends.length) { const b = o.bends.reduce((a, c) => c.safe < a.safe ? c : a); p.push(`${o.bends.length === 1 ? "The bend has" : `${o.bends.length} bends; the tightest has`} a ${Math.round(b.R)} m radius, safe at about ${Math.round(b.safe)} km/h.`); }
  return p.join(" ");
}
function open(s) {
  tab("map");
  load(s.d, D => {
    if (!D) return; cur.D = D; cur.sel = s; const o = cur.det = D.byIndex.get(s.i);
    if (!o) { list(); return; }
    cur.plan = plan(s, o, D);
    const b = [1e9, 1e9, -1e9, -1e9], w = BAND(s.arrive)[0] + 2; [o, o.other].forEach(q => { if (q) for (let i = Math.max(0, Math.round(q.o0 - w)); i <= Math.min(q.road.n - 1, q.o1 + w); i++) { const x = q.road.x[i], y = q.road.y[i]; b[0] = Math.min(b[0], x); b[1] = Math.min(b[1], y); b[2] = Math.max(b[2], x); b[3] = Math.max(b[3], y); } });
    cur.box = b; card(s, o); legend(true); map.size(); fly(map.fitted(b, 70));
  });
}
function card(s, o) {
  const [la, lo] = latlon(s), lines = o.order.map(q => ({ t: SG.lines[q[0]], n: q[1], c: q[2] })), P = $("#panel"), pub = s.saved / M.caution;
  P.innerHTML = `<button class="back">&larr; All places</button><h2>${esc(title(s))}</h2><small>${esc(road(s))} (${CLASS[s.cls]})${s.near ? ", near " + esc(s.near) : ""}, ${esc(SG.districts[s.d].name)} · ranked ${num(s.rank)} of ${num(sites.length)} in Odisha</small>
    <div class="speeds"><div class="was"><small>Drivers arrive at</small><b>${s.arrive}</b><small>km/h</small></div><span class="arrow">&rarr;</span><div class="sign" title="Safe speed ${s.safe} km/h">${s.safe}</div><p>${esc(why(s, o))}</p></div>
    <figure class="fig"><b>Speed through the site</b><span class="key"><i class="ln s1"></i>speed drivers arrive with <i class="ln s2"></i>safe speed</span><div class="chart" id="profile"></div></figure>
    <div class="nums"><div><b>${num(s.deaths * 10, 1)} deaths</b>expected here in ten years</div><div><b>${num(o.times, 1)}&times;</b>the average ${esc(CLASS[s.cls])} stretch</div><div><b>${num(s.saved * 10, 1)} to ${num(pub * 10, 1)}</b>deaths prevented in ten years</div><div><b>${rupees(s.cost)}</b>one-time cost, 2026 prices</div></div>
    <h3>Work order</h3><table><thead><tr><th>Item</th><th class="n">Qty</th><th class="n">₹</th></tr></thead><tbody>${lines.map(l => `<tr><td>${esc(l.t[0])}<small>${esc(l.t[2])} · ${esc(l.t[3])}</small></td><td class="n">${num(l.n, l.n % 1 && l.t[1] !== "no." ? 1 : 0)} ${esc(l.t[1])}</td><td class="n">${num(l.c)}</td></tr>`).join("")}<tr class="sumrow"><td>Total</td><td></td><td class="n">${num(lines.reduce((a, l) => a + l.c, 0))}</td></tr></tbody></table>
    <div class="row"><button class="btn main" id="doprint">Print work order</button><a class="btn" target="_blank" rel="noopener" href="https://www.google.com/maps/@?api=1&map_action=map&center=${la.toFixed(6)},${lo.toFixed(6)}&zoom=18&basemap=satellite">Satellite view</a><a class="btn" target="_blank" rel="noopener" href="https://www.google.com/maps/@?api=1&map_action=pano&viewpoint=${la.toFixed(6)},${lo.toFixed(6)}">Street view</a></div>
    <div class="check3"><b>Field check</b><br><small>The map cannot see signs that already exist. Someone must stand here before money is spent. Your answer changes the budget plan.</small><div class="row">${[["ok", "Hazard confirmed"], ["done", "Already treated"], ["no", "Not a hazard"]].map(([v, t]) => `<button class="btn" data-v="${v}" aria-pressed="${checks[key(s)] === v}">${t}</button>`).join("")}</div></div>
    <p class="note">${la.toFixed(5)}, ${lo.toFixed(5)}. Rates: Madhya Pradesh schedule 2021, plus 30% for price rise and 18% GST. Use the current Odisha schedule before tendering.</p>`;
  $(".back", P).onclick = close; $("#doprint").onclick = () => printOrder(s, o, lines);
  $$(".check3 .btn", P).forEach(b => b.onclick = () => { setCheck(s, checks[key(s)] === b.dataset.v ? null : b.dataset.v); $$(".check3 .btn", P).forEach(x => x.setAttribute("aria-pressed", checks[key(s)] === x.dataset.v)); });
  profile($("#profile"), o); P.scrollTop = 0;
}
function printOrder(s, o, lines) {
  const [la, lo] = latlon(s);
  cancelAnimationFrame(flight); map.size(); Object.assign(map, map.fitted(cur.box, 70)); drawMap();  // the whole site, even if the map is still moving
  $("#print").innerHTML = `<h1>Work order: ${esc(title(s))}</h1><p>${esc(road(s))} (${CLASS[s.cls]})${s.near ? ", near " + esc(s.near) : ""}, ${esc(SG.districts[s.d].name)}, Odisha. Location ${la.toFixed(5)}, ${lo.toFixed(5)}.</p><p>Drivers arrive at ${s.arrive} km/h. Safe speed here is ${s.safe} km/h. ${esc(why(s, o))}</p><img alt="Plan of the site" src="${map.c.toDataURL("image/jpeg", .9)}"><table><thead><tr><th>Item</th><th>Where</th><th>Code</th><th class="n">Qty</th><th class="n">Amount, ₹</th></tr></thead><tbody>${lines.map(l => `<tr><td>${esc(l.t[0])}</td><td>${esc(l.t[2])}</td><td>${esc(l.t[3])}</td><td class="n">${num(l.n, l.n % 1 && l.t[1] !== "no." ? 1 : 0)} ${esc(l.t[1])}</td><td class="n">${num(l.c)}</td></tr>`).join("")}<tr class="sumrow"><td colspan="4">Total at 2026 prices including GST</td><td class="n">${num(lines.reduce((a, l) => a + l.c, 0))}</td></tr></tbody></table><p>Estimate from maps, not a survey. Check on site: existing signs, sight lines, drainage, utilities. Checked by: ______________________ Date: ____________</p><p>Made with SahiGati. Map data © OpenStreetMap contributors (ODbL). Buildings: Google Open Buildings (CC BY 4.0).</p>`;
  setTimeout(() => window.print(), 60);
}

/* ---------- charts ---------- */
const svg = (w, h, body) => `<svg viewBox="0 0 ${w} ${h}" role="img">${body}</svg><div class="tip" hidden></div>`;
function hover(el, W, at) {         // crosshair and tooltip for a chart
  const s = $("svg", el), tip = $(".tip", el), line = document.createElementNS("http://www.w3.org/2000/svg", "line"); line.setAttribute("stroke", "#5a6570"); line.setAttribute("visibility", "hidden"); s.append(line);
  s.onpointermove = e => { const r = s.getBoundingClientRect(), x = (e.clientX - r.left) / r.width * W, q = at(x); if (!q) return s.onpointerleave(); line.setAttribute("x1", q.x); line.setAttribute("x2", q.x); line.setAttribute("y1", q.y0); line.setAttribute("y2", q.y1); line.setAttribute("visibility", "visible"); tip.hidden = false; tip.innerHTML = q.html; tip.style.left = clamp(q.x / W * r.width + 12, 0, r.width - 190) + "px"; tip.style.top = "6px"; };
  s.onpointerleave = () => { line.setAttribute("visibility", "hidden"); tip.hidden = true; };
}
function profile(el, o) {
  const r = o.road, a = Math.max(0, o.o0 - 40), b = Math.min(r.n - 1, o.o1 + 40), W = 400, H = 168, L = 30, T = 8, B = 26, top = r.divided ? 110 : 80, X = i => L + (i - a) / (b - a) * (W - L - 6), Y = v => T + (1 - v / top) * (H - T - B);
  const line = f => { let d = ""; for (let i = a; i <= b; i++) d += (i === a ? "M" : "L") + X(i).toFixed(1) + " " + Y(f(i)).toFixed(1); return d; }, safe = i => r.safe[i], into = i => Math.max(r.into[i], r.safe[i]);
  let gap = line(into); for (let i = b; i >= a; i--) gap += "L" + X(i).toFixed(1) + " " + Y(safe(i)).toFixed(1);
  const km = i => Math.round((i - (o.o0 + o.o1) / 2) * 10);
  el.innerHTML = svg(W, H, [0, 20, 40, 60, 80, 100].filter(v => v <= top).map(v => `<line class="${v ? "g" : "ax"}" x1="${L}" x2="${W - 6}" y1="${Y(v)}" y2="${Y(v)}"/><text x="${L - 6}" y="${Y(v) + 4}" text-anchor="end">${v}</text>`).join("") + `<path d="${gap}Z" fill="#f47230" opacity=".16"/><path d="${line(safe)}" fill="none" stroke="#f47230" stroke-width="2" stroke-linejoin="round"/><path d="${line(into)}" fill="none" stroke="#257de0" stroke-width="2" stroke-linejoin="round"/><text x="${X(o.o0)}" y="${H - 8}" text-anchor="middle">site starts</text>${X(o.o1) - X(o.o0) > 95 ? `<text x="${X(o.o1)}" y="${H - 8}" text-anchor="middle">site ends</text>` : ""}`);
  hover(el, W, x => { const i = Math.round(a + (x - L) / (W - L - 6) * (b - a)); if (i < a || i > b) return null; return { x: X(i), y0: T, y1: H - B, html: `Arrive ${into(i)} km/h<br>Safe ${safe(i)} km/h<br>${r.houses[i]} houses per 100 m<br><small style="color:#c4ccd3">${Math.abs(km(i))} m ${km(i) < 0 ? "before" : "after"} the middle</small>` }; });
}

/* ---------- budget tab ---------- */
const plansites = () => sites.filter(s => inArea(s) && !dropped(s));
function budget() {
  const a = plansites(), n = a.length, C = new Float64Array(n + 1), S = new Float64Array(n + 1), E = new Float64Array(n + 1); a.forEach((s, i) => { C[i + 1] = C[i] + s.cost; S[i + 1] = S[i] + s.saved; E[i + 1] = E[i] + s.deaths; });
  const min = 5e5, max = C[n], money = min * (max / min) ** (+$("#b-range").value / 1000), m = Math.max(1, C.findLastIndex(c => c <= money)), where = cur.d < 0 ? "Odisha" : SG.districts[cur.d].name;
  $("#b-title").textContent = `Where should ${where} spend first?`; $("#b-out").textContent = rupees(money); const per = C[m] / (S[m] * YEARS), rand = S[n] * C[m] / C[n];
  $("#b-tiles").innerHTML = [[num(m), `places treated, of ${num(n)}`], [num(S[m], S[m] < 20 ? 1 : 0), `deaths prevented a year (cautious; ${num(S[m] / M.caution, S[m] < 10 ? 1 : 0)} if treatments work as published)`], [rupees(per), `for each death prevented, over ${YEARS} years`], [`${num(S[m] / rand, 1)}×`, "the lives saved by the same money spent in no particular order"]].map(t => `<div class="tile"><b>${t[0]}</b><span>${t[1]}</span></div>`).join("");
  const W = 540, H = 320, L = 44, B = 40, T = 12, R = 14, X = c => L + c / max * (W - L - R), top = S[n] * 1.04, Y = s => T + (1 - s / top) * (H - T - B), nice = t => { const p = 10 ** Math.floor(Math.log10(t / 4)), q = [1, 2, 5, 10].map(z => z * p).find(z => t / z <= 5); return Array.from({ length: Math.floor(t / q) + 1 }, (_, i) => +(i * q).toFixed(6)); };
  let d = "M" + X(0) + " " + Y(0); const st = Math.max(1, Math.floor(n / 220)); for (let i = st; i <= n; i += st) d += "L" + X(C[i]).toFixed(1) + " " + Y(S[i]).toFixed(1); d += "L" + X(C[n]) + " " + Y(S[n]);
  // keep the label off both lines: beside the dot, under the grey line when the dot is near it, or under the dot where the curve is flat
  const grey = y => X(top * (1 - (y - T) / (H - T - B)) / S[n] * max), mid = C[m] > max * .4, near = !mid && grey(Y(S[m])) < X(C[m]) + 155;
  const ly = mid ? Y(S[m]) + 24 : near ? Math.min(Y(S[m]) + 21, H - B - 6) : Y(S[m]) + 5, lx = mid ? clamp(X(C[m]), L + 80, W - 80) : near ? grey(ly - 12) + 8 : X(C[m]) + 11;
  $("#b-chart").innerHTML = svg(W, H, nice(top).map(v => `<line class="${v ? "g" : "ax"}" x1="${L}" x2="${W - R}" y1="${Y(v)}" y2="${Y(v)}"/><text x="${L - 7}" y="${Y(v) + 4}" text-anchor="end">${num(v, v % 1 ? 1 : 0)}</text>`).join("") + nice(max / 1e7).map(v => `<text x="${X(v * 1e7)}" y="${H - 20}" text-anchor="middle">${num(v, v % 1 ? 1 : 0)}</text>`).join("") + `<text x="${(L + W) / 2}" y="${H - 3}" text-anchor="middle">money spent, ₹ crore</text><path d="M${X(0)} ${Y(0)}L${X(max)} ${Y(S[n])}" stroke="#8d959c" stroke-width="2" fill="none"/><path d="${d}" stroke="#257de0" stroke-width="2" fill="none" stroke-linejoin="round"/><circle cx="${X(C[m])}" cy="${Y(S[m])}" r="6" fill="#257de0" stroke="#fff" stroke-width="2"/><text class="k" x="${lx}" y="${ly}" text-anchor="${mid ? "middle" : "start"}">${num(S[m], S[m] < 20 ? 1 : 0)} a year for ${rupees(C[m])}</text>`);
  hover($("#b-chart"), W, x => { const c = (x - L) / (W - L - R) * max; if (c < 0 || c > max) return null; const i = Math.max(0, C.findLastIndex(q => q <= c)); return { x: X(C[i]), y0: T, y1: H - B, html: `${rupees(C[i])}<br>${num(i)} places<br>${num(S[i], 1)} deaths prevented a year` }; });
  $("#b-count").textContent = `The ${num(m)} places to treat`;
  $("#b-table").innerHTML = `<table><thead><tr><th>Place</th><th class="n">Speed</th><th class="n">Deaths / 10 yr</th><th class="n">Cost</th></tr></thead><tbody>${a.slice(0, Math.min(m, 150)).map(s => `<tr><td><a href="#site-${s.i}">${esc(title(s))}</a><small>${esc(road(s))}${s.near ? " · near " + esc(s.near) : ""}</small></td><td class="n">${s.arrive} → ${s.safe}</td><td class="n">${num(s.deaths * 10, 1)}</td><td class="n">${rupees(s.cost)}</td></tr>`).join("")}</tbody></table>${m > 150 ? `<p class="note">First 150 shown. The CSV has all ${num(m)}.</p>` : ""}`;
  $("#b-note").textContent = `Deaths prevented use half of the effect published by the World Bank for each treatment. Cost per death assumes a ${YEARS}-year life; painted strips need renewal after about three years, which is not included. ${Object.values(checks).filter(v => v !== "ok").length ? "Places marked as treated or not a hazard are left out." : ""}`;
  $("#b-csv").onclick = () => { const q = v => `"${String(v).replace(/"/g, '""')}"`, rows = [["order", "district", "road", "class", "type", "near", "latitude", "longitude", "arrive_kmh", "safe_kmh", "length_m", "expected_deaths_per_year", "deaths_prevented_per_year_cautious", "cost_rupees", "field_check"], ...a.slice(0, m).map((s, i) => { const [la, lo] = latlon(s); return [i + 1, SG.districts[s.d].name, s.label, s.cls, title(s), s.near, la.toFixed(5), lo.toFixed(5), s.arrive, s.safe, s.metres, s.deaths.toFixed(4), s.saved.toFixed(4), s.cost, checks[key(s)] || ""]; })]; const l = document.createElement("a"); l.href = URL.createObjectURL(new Blob(["\ufeff" + rows.map(r => r.map(q).join(",")).join("\r\n")], { type: "text/csv" })); l.download = `sahigati_${where.toLowerCase().replace(/\W+/g, "_")}_plan.csv`; l.click(); setTimeout(() => URL.revokeObjectURL(l.href), 2000); };
}
$("#b-range").oninput = budget;

/* ---------- drive tab ---------- */
const SAY = {
  en: ["Village ahead. Slow to {v}.", "Side road joins ahead. Slow to {v}.", "Sharp bend ahead. Slow to {v}.", "Bus stop ahead. Slow to {v}.", "School ahead. Slow to {v}.", "Railway crossing ahead. Slow to {v}."],
  hi: ["आगे गाँव है। गति {v} करें।", "आगे साइड रोड मिलती है। गति {v} करें।", "आगे तीखा मोड़ है। गति {v} करें।", "आगे बस स्टॉप है। गति {v} करें।", "आगे स्कूल है। गति {v} करें।", "आगे रेलवे फाटक है। गति {v} करें।"],
  or: ["ଆଗରେ ଗାଁ ଅଛି। ଗତି {v} କରନ୍ତୁ।", "ଆଗରେ ପାର୍ଶ୍ୱ ରାସ୍ତା ମିଶୁଛି। ଗତି {v} କରନ୍ତୁ।", "ଆଗରେ ତୀକ୍ଷ୍ଣ ମୋଡ଼ ଅଛି। ଗତି {v} କରନ୍ତୁ।", "ଆଗରେ ବସ୍ ଷ୍ଟପ୍ ଅଛି। ଗତି {v} କରନ୍ତୁ।", "ଆଗରେ ସ୍କୁଲ୍ ଅଛି। ଗତି {v} କରନ୍ତୁ।", "ଆଗରେ ରେଳ ଫାଟକ ଅଛି। ଗତି {v} କରନ୍ତୁ।"] };
const ride = new View($("#road")), car = { on: false, i: 0, v: 0, r: null, D: null, next: null, n: 0, fast: 0, gps: null, t: 0 };
ride.ax = .5; ride.ay = .66; ride.k = 1.35;
function driveSetup() {
  const d = cur.d < 0 ? SG.districts.findIndex(q => q.name === "Ganjam") : cur.d;
  load(d, D => { if (!D) return; car.D = D; car.roads = D.roads.filter(r => r.n > 400 && r.sites.length > 3).sort((a, b) => b.sites.length - a.sites.length).slice(0, 60);
    $("#d-road").innerHTML = car.roads.map((r, i) => `<option value="${i}">${esc(r.label || CLASS[M.classes[r.c]])}, ${num(r.n / 100)} km, ${r.sites.length} places</option>`).join(""); pickRoad(); });
}
function pickRoad() { car.r = car.roads[+$("#d-road").value || 0]; car.i = +$("#d-start").value / 1000 * (car.r.n - 60); car.v = car.r.divided ? 100 : 70; car.next = null; car.back = false; car.n = car.fast = 0; car.last = null; $("#d-log").innerHTML = ""; $("#d-say").innerHTML = ""; $("#d-limit").classList.add("off"); drawRide(); }
$("#d-road").onchange = () => { $("#d-start").value = 0; pickRoad(); }; $("#d-start").oninput = () => { stopRide(); pickRoad(); };
const slowBy = (v, s) => v * 2.5 / 3.6 + Math.max(0, v * v - s * s) / (2 * 1.5 * 12.96) + 25;   // thinking distance, gentle braking, margin
function announce() {
  const r = car.r, legal = r.divided ? 100 : 70, back = car.back, o = back ? r.sites.filter(q => q.o0 <= car.i).pop() : r.sites.find(q => q.o1 >= car.i);
  if (!o) return; const s = sites[o.i], gap = (back ? car.i - o.o1 : o.o0 - car.i) * 10;
  if (car.next !== o && gap < slowBy(Math.max(car.v, legal), s.safe)) {
    car.next = o; car.n++; const lang = $("#d-lang").value, k = mainKind(s), t = SAY[lang][k].replace("{v}", s.safe);
    $("#d-say").innerHTML = `${t}<small>${gap > 15 ? `in ${Math.round(gap / 10) * 10} m` : "now"} · ${esc(title(s))}${s.near ? ", " + esc(s.near) : ""}</small>`; $("#d-limit b").textContent = s.safe; $("#d-limit").classList.remove("off");
    $("#d-log").insertAdjacentHTML("afterbegin", `<p><b>${esc(title(s))}</b>${s.near ? ", " + esc(s.near) : ""}: ${s.arrive} → ${s.safe} km/h</p>`);
    if ($("#d-voice").checked && window.speechSynthesis) { const u = new SpeechSynthesisUtterance(t); u.lang = { en: "en-IN", hi: "hi-IN", or: "or-IN" }[lang]; speechSynthesis.cancel(); speechSynthesis.speak(u); }
  }
  if (car.next && (back ? car.i < car.next.o0 - 1 : car.i > car.next.o1 + 1)) { car.next = null; $("#d-say").innerHTML = ""; $("#d-limit").classList.add("off"); }
}
function drawRide() {
  if (!ride.size() || !car.r) return; const r = car.r, p = at(r, car.i), u = dir(r, car.i), h = Math.PI / 2 - Math.atan2(u[1], u[0]) + (car.back ? Math.PI : 0); let d = h - (car.turn ?? h); while (d > Math.PI) d -= 2 * Math.PI; while (d < -Math.PI) d += 2 * Math.PI;
  car.turn = (car.turn ?? h) + (car.on ? d * .12 : d); ride.turn = car.turn; [ride.x, ride.y] = p; const g = ride.g; drawBase(ride, car.D, -1); ride.world(); g.lineCap = "round";
  r.sites.forEach(o => { if (o.o1 < car.i - 80 || o.o0 > car.i + 120) return; g.strokeStyle = "#f47230"; g.globalAlpha = .55; g.lineWidth = 8; g.beginPath(); for (let i = o.o0; i <= o.o1; i++) i === o.o0 ? g.moveTo(r.x[i], r.y[i]) : g.lineTo(r.x[i], r.y[i]); g.stroke(); }); g.globalAlpha = 1;
  if ($("#d-signs").checked) r.sites.forEach(o => { if (o.o1 < car.i - 45 || o.o0 > car.i + 75) return; const q = car.D.byIndex.get(o.i); q.plan = q.plan || plan(sites[o.i], q, car.D); drawPlan(ride, q.plan); });
  ride.screen(); const lane = r.divided ? 0 : 2.6 * ride.k, x = ride.W * ride.ax - lane, y = ride.H * ride.ay; g.fillStyle = "#0d4f5c"; g.strokeStyle = "#fff"; g.lineWidth = 2; g.beginPath(); g.roundRect(x - 8, y - 15, 16, 30, 5); g.fill(); g.stroke(); g.fillStyle = "#cfe6ea"; g.fillRect(x - 5, y - 8, 10, 7);
  $("#d-speed").textContent = Math.round(car.v); const near = r.sites.filter(o => o.o0 <= car.i + 30).pop(), nm = near && sites[near.i].near; $("#d-where").textContent = `${r.label || CLASS[M.classes[r.c]]}${nm ? " · near " + nm : ""} · km ${(car.i / 100).toFixed(1)}${car.on ? " · shown at 3× speed" : ""}`;
}
function step(t) {
  if (!car.on) return; const dt = Math.min((t - car.t) / 1000, .1) * 3; car.t = t; const r = car.r, i = Math.floor(car.i), legal = r.divided ? 100 : 70; let target = legal;
  for (let j = i; j < Math.min(i + 45, r.n); j++) { const lim = $("#d-obey").checked ? r.safe[j] : Math.max(r.safe[j], r.into[j]); if (lim < 200) target = Math.min(target, Math.sqrt(lim * lim + 2 * 1.5 * 12.96 * Math.max(0, j - car.i) * 10)); }
  car.v += clamp(target - car.v, -9 * dt, 4 * dt); car.i += car.v / 3.6 * dt / 10; announce(); drawRide();
  if (car.i > r.n - 8) return stopRide(); requestAnimationFrame(step);
}
function stopRide() { car.on = false; $("#d-go").textContent = "Start"; }
$("#d-signs").onchange = () => drawRide();
$("#d-go").onclick = () => { if (car.on) return stopRide(); if (!car.r) return; if (car.i > car.r.n - 20) pickRoad(); car.on = true; car.t = performance.now(); $("#d-go").textContent = "Stop"; requestAnimationFrame(step); };
$("#d-gps").onclick = () => {
  const say = t => { $("#d-log").innerHTML = `<p>${t}</p>`; };
  if (!navigator.geolocation || !isSecureContext || location.protocol === "file:") return say("Browsers share GPS only with pages opened from a web address (https). Put this folder on any web host and open it on a phone to use live GPS.");
  stopRide(); if (car.gps !== null) { navigator.geolocation.clearWatch(car.gps); car.gps = null; return say("GPS stopped."); }
  say("Waiting for GPS…"); let fix = false;
  car.gps = navigator.geolocation.watchPosition(p => { const x = (p.coords.longitude - M.lon0) * M.kx, y = (p.coords.latitude - M.lat0) * M.ky; let b = 1e9, br = null, bi = 0; car.D.roads.forEach(r => { for (let i = 0; i < r.n; i += 3) { const d = Math.abs(r.x[i] - x) + Math.abs(r.y[i] - y); if (d < b) { b = d; br = r; bi = i; } } }); if (b > 200) return say("You are not on a mapped highway in this district.");
    if (!fix) { fix = true; say("GPS on. Fix the phone to the dashboard and turn on spoken warnings."); }
    if (car.r !== br) { car.next = null; car.back = false; } else if (Math.abs(bi - car.i) >= 2) car.back = bi < car.i;   // which way are we going?
    car.r = br; car.i = bi; car.v = (p.coords.speed || 0) * 3.6; announce(); drawRide(); }, e => { if (e.code === 1) say("GPS is blocked. Allow location for this page and try again."); else if (!fix) say("No GPS signal yet. Still trying."); }, { enableHighAccuracy: true, maximumAge: 1000 });
};

/* ---------- proof tab ---------- */
function proof() {
  const R = SG.ranking, T = Object.fromEntries(SG.same_road.table.map(t => [t.key, t])), m = R.methods, g = q => T[q], A = SG.anchor;
  const rows = ["site_any", "side_district", "bus_stop", "side_major", "side_village", "front_16", "front_6_15", "bend_15", "side_lane", "front_1_5", "front_0"].map(g).filter(Boolean);
  $("#proof").innerHTML = `<h1>Does it work? We checked against ${num(SG.same_road.fatal)} deadly crashes.</h1><p class="lead">Odisha does not publish crash locations. Karnataka police records do carry them, so we scored Karnataka from maps alone and then looked at where people had died.</p>
  <div class="tiles"><div class="tile"><b>${pct(T.site_any.fatal_share)}</b><span>of deadly crashes were at the ${pct(T.site_any.road_share)} of road SahiGati flags</span></div><div class="tile"><b>${pct(R.later_deadly_where_record_was_clean)}</b><span>of deadly crashes in 2022-23 were on stretches with a clean record in 2019&#8209;21</span></div><div class="tile"><b>${pct(R.black_spot_rule["5"].later_deadly)}</b><span>were at places that met a black-spot rule (5 fatal or serious crashes in 500 m in 3 years)</span></div><div class="tile"><b>${num(SG.same_road.road_km)} km</b><span>of rural highway in ${R.districts} districts tested</span></div></div>
  <div class="two"><figure class="card"><figcaption><b>How much deadlier than the rest of the same road?</b><span class="key"><i class="ln s1"></i>measured, with 95% range <i class="ln s0"></i>placebo</span></figcaption><div class="chart" id="c-ratio"></div><p class="note">Each crash is compared only with road within 3 km on the same highway, so traffic and policing cancel out. The placebo moves every crash 500 m along the road. If the finding were a fluke, the placebo would look the same. It does not.</p></figure>
  <figure class="card"><figcaption><b>Share of later deadly crashes found, by share of road checked</b><span class="key"><i class="ln s3"></i>map + past crashes <i class="ln s1"></i>map only <i class="ln s2"></i>past crashes only <i class="ln s0"></i>road class only</span></figcaption><div class="chart" id="c-capture"></div><p class="note">Ten rounds. In each, three districts were hidden from the model and then ranked. The map alone does as well as three years of crash records at the top 5 to 10% of road, and better after that. Using both is best.</p></figure></div>
  <details><summary>Show the numbers</summary><div class="two"><table><thead><tr><th>Place</th><th class="n">Deadly crashes</th><th class="n">Times deadlier</th><th class="n">95% range</th><th class="n">Placebo</th></tr></thead><tbody>${SG.same_road.table.map(t => `<tr><td>${esc(t.label)}</td><td class="n">${num(t.fatal)}</td><td class="n">${t.ratio.toFixed(2)}</td><td class="n">${t.lo.toFixed(2)} to ${t.hi.toFixed(2)}</td><td class="n">${((t.placebo_500m + t.placebo_1km) / 2).toFixed(2)}</td></tr>`).join("")}</tbody></table>
  <table><thead><tr><th>Road checked</th>${R.shares.map(s => `<th class="n">${pct(s)}</th>`).join("")}</tr></thead><tbody>${[["map", "Map only"], ["past", "Past crashes only"], ["blend", "Map + past crashes"], ["class", "Road class only"]].map(([k, t]) => `<tr><td>${t}</td>${R.shares.map(s => `<td class="n">${pct(m[k].top[String(s)], 1)}</td>`).join("")}</tr>`).join("")}</tbody></table></div></details>
  <h2>Does it hold in rain, and for people on foot?</h2><table><thead><tr><th>Deadly crashes where</th><th>Flagged places</th><th class="n">Crashes there</th><th class="n">Times deadlier</th><th class="n">95% range</th><th class="n">Placebo</th></tr></thead><tbody>${SG.same_road.conditions.filter(t => t.key !== "wet_bend").map(t => `<tr><td>${esc(t.label.split(", ").filter(q => !["village streets", "bends"].includes(q)).join(", "))}</td><td>${{ site_any: "all", site_village: "village streets", site_bend: "bends" }[t.zone]}</td><td class="n">${num(t.at_sites)} of ${num(t.crashes)}</td><td class="n">${t.ratio.toFixed(2)}</td><td class="n">${t.lo.toFixed(2)} to ${t.hi.toFixed(2)}</td><td class="n">${t.placebo.toFixed(2)}</td></tr>`).join("")}</tbody></table>
  <h2>Does it carry over to Odisha?</h2><p>We fixed only the state totals for each road class (${num(A.deaths.NH)} rural deaths a year on National Highways, ${num(A.deaths.SH)} on State Highways). We then let it predict ${SG.check.district}, a district it was never tuned to: ${num(SG.check.expected.NH)} deaths a year on rural National Highways and ${num(SG.check.expected.SH)} on State Highways. The official 2024 count points to about ${num(SG.check.official_rural.NH)} and ${num(SG.check.official_rural.SH)}.</p>
  <h2>Where it falls short</h2><div class="limits"><ul>
  <li><b>It cannot see signs.</b> A place may already be treated. Every site needs a field check first.</li>
  <li><b>Within one road class, crash records still win at the very top.</b> On the top 5% of National Highways, past crashes find ${pct(R.by_class.NH.past["0.05"])} of later deadly crashes and the map finds ${pct(R.by_class.NH.map["0.05"])}. Where records exist, use both (${pct(R.by_class.NH.blend["0.05"])}).</li>
  <li><b>Schools and level crossings are listed, not scored.</b> Their extra risk was not proven with our data (school ${SG.model.unproven.school.ratio.toFixed(1)}×, range ${SG.model.unproven.school.lo.toFixed(1)} to ${SG.model.unproven.school.hi.toFixed(1)}).</li>
  <li><b>About half of 2019-23 police reports carry a location.</b> Officers may also pin a crash to the nearest landmark, which would flatter junctions and bus stops.</li>
  <li><b>Night is not tested.</b> The crash file has no time of day. Rain is tested above. Fog had too few crashes to judge.</li>
  <li><b>Map lines are drawn by hand.</b> With 3 m of drawing error, a true 60 m bend reads as 37 to 68 m, so its safe speed of 41 km/h can come out between 32 and 44.</li>
  <li><b>No one has built these yet.</b> Deaths prevented are estimates from published studies, cut in half.</li></ul></div>`;
  { const W = 540, rh = 30, L = 218, H = rows.length * rh + 46, X = v => L + v / 3.25 * (W - L - 34);
    $("#c-ratio").innerHTML = svg(W, H, [0, 1, 2, 3].map(v => `<line x1="${X(v)}" x2="${X(v)}" y1="6" y2="${H - 34}" ${v === 1 ? 'stroke="#5a6570" stroke-width="1.5" stroke-dasharray="6 4"' : 'class="g"'}/><text x="${X(v)}" y="${H - 18}" text-anchor="middle">${v}×</text>`).join("") + `<text x="${X(1)}" y="${H - 3}" text-anchor="middle">1× = same as the rest of the road</text>` + rows.map((t, i) => { const y = 20 + i * rh, p = (t.placebo_500m + t.placebo_1km) / 2; return `<g><title>${esc(t.label)}: ${t.ratio.toFixed(2)}×, ${num(t.fatal)} deadly crashes</title><text class="k" x="${L - 12}" y="${y + 4}" text-anchor="end">${esc(t.key === "site_any" ? "All flagged places" : t.label.replace("Bend that needs a sign under IRC:67 cl. 15.4 (15 km/h)", "Bend that needs a sign (IRC:67)").replace("Side road: ", "").replace("NH, SH or MDR joins", "Highway joins").replace("district road joins", "District road joins").replace("village road joins", "Village road joins").replace("lane or track joins", "Lane or track joins").replace("Mapped bus stop within 60 m", "Bus stop"))}</text><circle cx="${X(p)}" cy="${y}" r="4" fill="#fff" stroke="#8d959c" stroke-width="2"/><line x1="${X(t.lo)}" x2="${X(t.hi)}" y1="${y}" y2="${y}" stroke="#257de0" stroke-width="2"/><circle cx="${X(t.ratio)}" cy="${y}" r="5" fill="#257de0" stroke="#fff" stroke-width="2"/>${t.ratio < 1 ? `<text x="${X(t.lo) - 8}" y="${y + 4}" text-anchor="end">` : `<text x="${X(t.hi) + 8}" y="${y + 4}">`}${t.ratio.toFixed(2)}×</text></g>`; }).join("")); }
  { const W = 540, H = 346, L = 44, T = 10, B = 42, Rr = 14, X = v => L + v / .4 * (W - L - Rr), Y = v => T + (1 - v / .8) * (H - T - B), at0 = R.curve_at.filter(v => v <= .401), ln = c => "M" + X(0) + " " + Y(0) + at0.map((v, i) => `L${X(v).toFixed(1)} ${Y(c[i]).toFixed(1)}`).join("");
    const S = [["class", "#8d959c", "Road class only"], ["past", "#f47230", "Past crashes only"], ["map", "#257de0", "Map only"], ["blend", "#00b894", "Map + past crashes"]];
    $("#c-capture").innerHTML = svg(W, H, [0, .2, .4, .6, .8].map(v => `<line class="${v ? "g" : "ax"}" x1="${L}" x2="${W - Rr}" y1="${Y(v)}" y2="${Y(v)}"/><text x="${L - 7}" y="${Y(v) + 4}" text-anchor="end">${pct(v)}</text>`).join("") + [0, .1, .2, .3, .4].map(v => `<text x="${X(v)}" y="${H - 22}" text-anchor="middle">${pct(v)}</text>`).join("") + `<text x="${(L + W) / 2}" y="${H - 4}" text-anchor="middle">share of rural highway checked, riskiest first</text>` + S.map(s => `<path d="${ln(m[s[0]].curve)}" fill="none" stroke="${s[1]}" stroke-width="2" stroke-linejoin="round"/>`).join(""));
    hover($("#c-capture"), W, x => { const v = (x - L) / (W - L - Rr) * .4; if (v < 0 || v > .4) return null; let i = 0; at0.forEach((q, j) => { if (Math.abs(q - v) < Math.abs(at0[i] - v)) i = j; }); return { x: X(at0[i]), y0: T, y1: H - B, html: `Top ${pct(at0[i], at0[i] < .1 ? 1 : 0)} of road<br>` + S.slice().reverse().map(s => `${s[2]}: ${pct(m[s[0]].curve[i])}`).join("<br>") }; }); }
}
function about() {
  const c = M.kinds_count, L = SG.model.local;
  $("#about").innerHTML = `<h1>How SahiGati works</h1><p class="lead">India marks a black spot after 5 fatal or serious crashes, or 10 deaths, in 3 years on 500 m of highway. SahiGati reads the map and finds the same kind of place before that.</p>
  <ol><li><b>Read the road.</b> Every National Highway, State Highway and Major District Road in Odisha, ${num(M.km)} km, cut into 10 m steps. It takes ${M.seconds} seconds on a laptop.</li>
  <li><b>Find the safe speed from Indian codes.</b> Bends: IRC:73 run in reverse, from radius to speed. Side roads: 50 km/h. Villages: 40. Schools and level crossings: 30 (IRC:99-2018).</li>
  <li><b>Find the speed drivers arrive with.</b> The legal limit, 70 km/h (100 on divided roads), unless a bend has just slowed them.</li>
  <li><b>Flag the gap.</b> ${num(M.sites)} places: ${num(c.village)} village streets, ${num(c.junction)} junctions, ${num(c.bend)} with a bend that needs a sign.</li>
  <li><b>Rank by lives per rupee.</b> The ranking uses how much deadlier each kind of place proved to be in Karnataka, scaled to Odisha's official deaths for 2024.</li>
  <li><b>Write the work order.</b> Signs, rumble strips and speed breakers with quantity, position, IRC clause and cost.</li></ol>
  <h2>What each feature adds to the risk</h2><p>Compared with other stretches of the same road within 6 km: ${[["side_district", "district road joins"], ["bus_stop", "bus stop"], ["side_major", "highway joins"], ["side_village", "village road joins"], ["side_lane", "lane joins"], ["bend", "surprise bend"]].map(([k, t]) => `${t} ${L[k].ratio.toFixed(1)}×`).join(", ")}. More houses facing the road also raise it.</p>
  <h2>Use it responsibly</h2><ul><li>It ranks roads, not people. It holds no names, vehicle numbers or crash records.</li><li>It is a first list for engineers. A field check comes before any spending.</li><li>Warning signs lose their force when overused (IRC:67). That is why sites are ranked.</li><li>Hindi and Odia warnings need a check by a native speaker before public use.</li></ul>
  <h2>Sources</h2><ul><li>Roads, places and water: © OpenStreetMap contributors, ODbL 1.0, via Geofabrik, 25 December 2026.</li><li>Buildings: Google Open Buildings v3, CC BY 4.0.</li><li>District outlines: geoBoundaries (ODbL). State outline: geoBoundaries / DataMeet (CC BY 2.5 IN).</li><li>Crash test: Karnataka State Police accident reports 2016-2023, shared for the KSP Datathon 2024. Only totals are shown.</li><li>Deaths: Road Accidents in India 2024, MoRTH.</li><li>Codes: IRC:67-2012, IRC:73, IRC:99-2018. Effects: World Bank GRSF guide, 2021. Rates: Government of Madhya Pradesh ISSR Vol. III, 2021.</li></ul>
  <p class="note">Built ${esc(M.built)}. Everything runs on this computer. Only the "Satellite view" and "Street view" links open the internet.</p>`;
}

/* ---------- tabs, area, start ---------- */
function tab(t) {
  $$(".tabs button").forEach(b => b.setAttribute("aria-selected", b.dataset.tab === t)); $$(".tab").forEach(s => s.classList.toggle("on", s.id === "tab-" + t)); if (t !== "drive") stopRide();
  if (t === "map") paint(); if (t === "budget") budget(); if (t === "drive") driveSetup();
}
$$(".tabs button").forEach(b => b.onclick = () => { tab(b.dataset.tab); history.replaceState(null, "", "#" + b.dataset.tab); });
const sel = $("#district"); sel.innerHTML = `<option value="-1">All Odisha</option>` + SG.districts.map((d, i) => `<option value="${i}">${esc(d.name)}</option>`).join(""); sel.value = cur.d;
function area(d, quiet) { legend(); cur.d = d; cur.sel = cur.det = null; cur.plan = []; cur.show = 60; sel.value = d; if (d < 0) { cur.D = null; } else load(d, D => { cur.D = D; paint(); }); list(); if (!quiet) home(); const t = $(".tabs [aria-selected=true]").dataset.tab; if (t === "budget") budget(); if (t === "drive") { stopRide(); driveSetup(); } }
sel.onchange = () => area(+sel.value);
addEventListener("resize", () => { paint(); drawRide(); });
const go = () => { const h = location.hash.slice(1), s = h.match(/^site-(\d+)$/); if (s && sites[+s[1]]) open(sites[+s[1]]); else if (["map", "budget", "drive", "proof", "about"].includes(h)) tab(h); };
addEventListener("hashchange", go);
chips(); proof(); about(); area(cur.d, true); map.size(); Object.assign(map, map.fitted(SG.districts[cur.d].box, 30)); drawMap(); go();
window.SahiGati = { open: i => open(sites[i]), sites, area, car, map, detail: () => cur.det };
})();
