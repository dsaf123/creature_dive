"use strict";
// The handheld front end. It draws the view the server sends and sends back
// the index of a legal action. It never computes a rule itself.

const $ = (id) => document.getElementById(id);
// Pages can listen in: hooks.view(view) once the screen settles after an action,
// hooks.note(text) for each message as it is shown. The handheld page sets none.
const hooks = window.gameHooks || {};
const screenEl = $("screen"), bgEl = $("bg"), sceneEl = $("scene"), overlayEl = $("overlay"), boxEl = $("box"), flashEl = $("flash");

const S = {
  view: null,      // the truth, from the server
  scene: null,     // what the scene shows; lags the view while an outcome plays out
  mode: "title",
  cursor: 0,
  stack: [],       // [{mode, cursor, data}] to return to with B
  data: {},        // per-mode data (selection, target)
  queue: [],       // messages still to show
  after: null,     // run when the queue empties
  typing: null,
  busy: false,
  sound: true,
  hideWait: true,  // play the action out while its timestamp and dice arrive, instead of a bare wait
  bars: {},        // last drawn bar widths, so changes animate
};

// ------------------------------------------------------------------ helpers

const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const ticon = (t) => (t === null || t === undefined ? "" : `<img class="ticon" src="assets/types/${t}.png" alt="">`);
const rarityTag = (c) => `<span class="tag r${c.rarity}">${esc(c.rarity_name)}</span>`;

function hpClass(hp, max) {
  if (hp * 5 <= max) return "lo";
  if (hp * 2 <= max) return "mid";
  return "";
}

function bar(key, value, max, cls = "") {
  const w = max ? Math.max(0, Math.min(100, (value * 100) / max)) : 0;
  return `<div class="bar ${cls}" data-key="${key}" data-w="${w}"><i style="width:${w}%"></i></div>`;
}

function hpBar(key, c) {
  return bar(key, c.hp, c.max_hp, hpClass(c.hp, c.max_hp));
}

function tags(c) {
  let t = "";
  if (c.shiny) t += `<span class="tag shiny">shiny</span>`;
  if (c.stunned) t += `<span class="tag stun">stun</span>`;
  else if (c.stun_guard) t += `<span class="tag immune">guard</span>`;
  if (c.bleed) t += `<span class="tag bleed">bleed ${c.bleed}</span>`;
  return t;
}

// The wild creature's dex mark: caught (you own one), first sighting, or seen before.
function dexMark(w) {
  if (w.dex === "caught") return `<span class="dexmark dm-caught" title="Caught: you own one">✓</span>`;
  if (w.dex === "new") return `<span class="dexmark dm-new" title="First time you've seen it">★ NEW</span>`;
  if (w.dex === "seen") return `<span class="dexmark dm-seen" title="Seen before, not caught yet"><svg viewBox="0 0 16 10" width="16" height="10" aria-hidden="true"><path d="M1 5C3 1.5 5.5 0.5 8 0.5S13 1.5 15 5C13 8.5 10.5 9.5 8 9.5S3 8.5 1 5Z" fill="none" stroke="currentColor" stroke-width="1.5"/><circle cx="8" cy="5" r="2.3" fill="currentColor"/></svg></span>`;
  return "";
}

function sprite(c, { x, y, size, mirror = false, cls = "", id = "" }) {
  const style = `left:${x}px;top:${y}px;width:${size}px;height:${size}px;${c.fainted ? "filter:grayscale(1) brightness(.7);opacity:.6;" : ""}`;
  return `<img ${id ? `id="${id}"` : ""} class="sprite ${mirror ? "mirror" : ""} ${cls}" src="${c.sprite}" style="${style}" alt="">`;
}

// The player's avatar (web/static/avatar.js), facing right into the scene.
function avatarImg(a, { x, y, size, cls = "" }) {
  return `<img id="avatar" class="sprite ${cls}" src="${window.Avatar.url(a, true)}" style="left:${x}px;top:${y}px;width:${size}px;height:${size}px" alt="">`;
}

function band(v) { return v.band; }

// The turnaround depth: the deepest depth your party gets back from at least
// (100 - risk)% of the time on a round trip from a bank. The server works it
// out in the background by playing practice trips through the engine; this
// asks for it after every action and polls while it's working. The risk is a
// per-viewer setting (default 5%, so 95% get home), kept in localStorage.
const TA = { risk: 5, key: null, data: null, working: false, timer: null };
try { const r = parseInt(localStorage.getItem("cd-risk"), 10); if (r >= 1 && r <= 50) TA.risk = r; } catch (e) {}

function wantTurnaround() {
  const v = S.view;
  if (!v || v.location === null || !v.party.length) { TA.key = null; TA.data = null; return; }
  const key = `${v.log_len}/${v.location}/${TA.risk}`;
  if (TA.key === key) return;
  TA.key = key;
  if (TA.data && TA.data.location !== v.location) TA.data = null;
  clearTimeout(TA.timer);
  pollTurnaround(key);
}

async function pollTurnaround(key) {
  let r;
  try { r = await api(`/api/turnaround?risk=${TA.risk}`); } catch (e) { return; }
  if (TA.key !== key || !r.ok) return;
  TA.working = r.status === "working";
  if (r.depth !== undefined || r.status === "none" || r.status === "error") TA.data = r;
  else if (TA.data) TA.data = { ...TA.data, home_pct: r.home_pct ?? TA.data.home_pct };
  if (TA.working) TA.timer = setTimeout(() => pollTurnaround(key), 600);
  const el = $("turnNote");
  if (el) el.innerHTML = turnNote(S.scene || S.view);
  hooks.turnaround?.(TA);
}

function setRisk(r) {
  if (!(r >= 1 && r <= 50)) return;
  TA.risk = r; TA.key = null;
  try { localStorage.setItem("cd-risk", String(r)); } catch (e) {}
  wantTurnaround();
}

// For the depth box: how far you are from your turnaround, and your odds of
// getting home if you head straight up now.
function turnNote(v) {
  const t = TA.data;
  if (!t || t.location !== v.location || t.depth === undefined) return TA.working ? ` <span class="fit muted">· working out your turnaround…</span>` : "";
  const home = v.depth > 0 && t.home_pct !== undefined && t.home_pct !== null ? ` · home ${t.home_pct}%` : "";
  if (v.depth < t.depth) return ` <span class="fit">· ↓${t.depth - v.depth} to turn${home}</span>`;
  if (v.depth === t.depth) return ` <span class="fit">· turn back here${home}</span>`;
  return ` <span class="fit up">· ${v.depth - t.depth} past your turn${home}</span>`;
}

// ------------------------------------------------------------------ sound

let audio = null;
function tone(freq, dur = 0.05, type = "square", vol = 0.04, slide = 0, delay = 0) {
  if (!S.sound) return;
  try {
    audio = audio || new (window.AudioContext || window.webkitAudioContext)();
    const t0 = audio.currentTime + delay;
    const o = audio.createOscillator(), g = audio.createGain();
    o.type = type;
    o.frequency.setValueAtTime(freq, t0);
    if (slide) o.frequency.linearRampToValueAtTime(freq + slide, t0 + dur);
    g.gain.setValueAtTime(vol, t0);
    g.gain.exponentialRampToValueAtTime(0.0001, t0 + dur);
    o.connect(g).connect(audio.destination);
    o.start(t0);
    o.stop(t0 + dur + 0.02);
  } catch (e) { /* sound is optional */ }
}
const sfx = {
  move: () => tone(740, 0.025),
  ok: () => tone(988, 0.05),
  back: () => tone(392, 0.05),
  bump: () => tone(110, 0.06, "square", 0.03),
  hit: () => tone(180, 0.12, "sawtooth", 0.05, -120),
  encounter: () => { for (let k = 0; k < 4; k++) tone(520 + k * 140, 0.07, "square", 0.04, 0, k * 0.07); },
  win: () => [523, 659, 784, 1046].forEach((f, k) => tone(f, 0.1, "square", 0.04, 0, k * 0.09)),
  catch: () => [784, 988, 1175, 1568].forEach((f, k) => tone(f, 0.08, "triangle", 0.06, 0, k * 0.08)),
  lose: () => [392, 330, 262, 196].forEach((f, k) => tone(f, 0.16, "triangle", 0.06, 0, k * 0.14)),
  step: () => tone(220, 0.04, "triangle", 0.05, -60),
};

// ------------------------------------------------------------------ server

async function api(path, body) {
  const opts = body ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : {};
  const r = await fetch(path, opts);
  if (r.status === 401) {  // signed out (hosted server): go to the sign-in page and come back here
    location.href = "/login?next=" + encodeURIComponent(location.pathname + location.search);
    return new Promise(() => {});
  }
  return r.json();
}

// ------------------------------------------------------------------ the wait

// A random action waits for its timestamp and then its dice round, about two
// seconds. With hideWait the action plays out while it waits: a step down or
// up is a short trip (the scenery drifts past, the party walks, a gauge moves
// toward the next depth), a search rustles the grass, a move charges up and a
// catch pulses. When the result lands the animation finishes its last beat
// and the outcome plays. Without hideWait you see the bare wait with a timer.
// Either way the side log gets the measured times.
const W = { timer: null, started: 0, kind: "", shown: false, fx: null };

const fxEl = (() => {
  const el = document.createElement("div");
  el.className = "fx";
  sceneEl.after(el);
  return el;
})();

const rand = (a, b) => a + Math.random() * (b - a);
const pick = (xs) => xs[Math.floor(Math.random() * xs.length)];

// Scenery colours by depth: leaves and bark near the top, stone below, glints deep down.
function motePalette(depth) {
  if (depth <= 0) return ["#6f9b46", "#8bb35a", "#a57b45", "#c9a464"];
  if (depth < 4) return ["#5c8a3c", "#7a6a3e", "#8f7a52", "#4d6b35"];
  if (depth < 16) return ["#6d6a7a", "#57546a", "#8a8597", "#4a4760"];
  return ["#3d3560", "#5a4b8c", "#8e7fd0", "#2c2748"];
}

function dimFor(depth) { return Math.min(0.42, depth * 0.013); }

// The depth gauge on the right edge: the whole trip, with a marker for where you are.
function gauge(trip) {
  let el = fxEl.querySelector(".gauge");
  if (!el) {
    el = document.createElement("div");
    el.className = "gauge";
    el.innerHTML = `<span class="g-top"></span><div class="g-track"><div class="g-fill"></div><div class="g-mark"></div></div><span class="g-bottom"></span>`;
    fxEl.appendChild(el);
  }
  const lo = Math.min(trip.from, trip.to), hi = Math.max(trip.from, trip.to);
  el.querySelector(".g-top").textContent = lo;
  el.querySelector(".g-bottom").textContent = hi;
  return { el, at: (d) => (hi === lo ? 1 : (d - lo) / (hi - lo)) };
}

function setMark(g, frac, ms) {
  const pct = `${(frac * 100).toFixed(1)}%`;
  for (const [sel, prop] of [[".g-mark", "top"], [".g-fill", "height"]]) {
    const el = g.el.querySelector(sel);
    el.style.transition = ms ? `${prop} ${ms}ms cubic-bezier(.2,.7,.3,1)` : "none";
    el.style[prop] = pct;
  }
}

function spawnMote(colors, fromY, toY, life) {
  const m = document.createElement("i");
  const size = pick([3, 4, 4, 6, 8]);
  m.className = "mote";
  m.style.cssText = `left:${rand(0, 470)}px;top:${fromY}px;width:${size}px;height:${size}px;background:${pick(colors)}`;
  fxEl.appendChild(m);
  const drift = rand(-14, 14);
  m.animate([{ transform: "translate(0,0)", opacity: 0.95 }, { transform: `translate(${drift}px,${toY - fromY}px)`, opacity: 0.7 }],
    { duration: life, easing: "linear" }).onfinish = () => m.remove();
}

// One step between depths. trip: {from, to} for the whole walk (the gauge's range).
function walkFx(from, to, trip) {
  const down = to > from;
  const g = gauge(trip);
  setMark(g, g.at(from), 0);
  requestAnimationFrame(() => setMark(g, g.at(from) + 0.88 * (g.at(to) - g.at(from)), 2200));
  let dim = fxEl.querySelector(".dim");
  if (!dim) { dim = document.createElement("div"); dim.className = "dim"; fxEl.prepend(dim); }
  dim.style.transition = "none"; dim.style.opacity = dimFor(from);
  requestAnimationFrame(() => { dim.style.transition = "opacity 2s ease-out"; dim.style.opacity = dimFor(to); });
  sceneEl.classList.add("walking");
  const bg = bgEl.animate([{ transform: "scale(1) translateY(0)" }, { transform: `scale(1.07) translateY(${down ? -6 : 6}px)` }],
    { duration: 2400, easing: "ease-out", fill: "forwards" });
  const colors = motePalette(to);
  // Scenery passes the other way to the walk: up past you going down, down past you climbing.
  const spawn = setInterval(() => {
    for (let k = 0; k < 2; k++) spawnMote(colors, down ? 330 : -10, down ? -10 : 330, rand(700, 1200));
  }, 110);
  let foot = 0;
  const steps = setInterval(() => { if (foot++ % 2 === 0) sfx.step(); }, 260);
  return {
    async end() {
      clearInterval(spawn); clearInterval(steps);
      setMark(g, g.at(to), 220);
      bg.reverse();  // settle back into the new place's picture
      sceneEl.classList.remove("walking");
      sceneEl.animate([{ transform: "translateY(0)" }, { transform: "translateY(3px)" }, { transform: "translateY(0)" }], { duration: 180 });
      await sleep(240);
    },
  };
}

function searchFx() {
  const colors = motePalette(S.view.depth);
  sceneEl.classList.add("walking");
  const spawn = setInterval(() => {
    const m = document.createElement("i");
    m.className = "mote";
    const x = rand(60, 420), y = rand(205, 235), size = pick([3, 4, 6]);
    m.style.cssText = `left:${x}px;top:${y}px;width:${size}px;height:${size}px;background:${pick(colors)}`;
    fxEl.appendChild(m);
    m.animate([{ transform: "translate(0,0)", opacity: 1 }, { transform: `translate(${rand(-20, 20)}px,${rand(-36, -18)}px)`, opacity: 0 }],
      { duration: rand(500, 900), easing: "ease-out" }).onfinish = () => m.remove();
  }, 70);
  return { async end() { clearInterval(spawn); sceneEl.classList.remove("walking"); } };
}

function chargeFx(type) {
  const me = $("me"), wild = $("wild");
  me?.classList.add("charging");
  const spark = setInterval(() => {
    const img = document.createElement("img");
    img.className = "spark";
    img.src = `assets/types/${type ?? 0}.png`;
    const cx = 128, cy = 150, a = rand(0, Math.PI * 2), r = rand(60, 90);
    img.style.cssText = `left:${cx + Math.cos(a) * r - 8}px;top:${cy + Math.sin(a) * r - 8}px`;
    fxEl.appendChild(img);
    img.animate([{ transform: "translate(0,0) scale(1)", opacity: 0 }, { opacity: 1, offset: 0.3 },
      { transform: `translate(${-Math.cos(a) * r}px,${-Math.sin(a) * r}px) scale(.4)`, opacity: 0 }],
      { duration: 650, easing: "ease-in" }).onfinish = () => img.remove();
  }, 120);
  const brace = setInterval(() => wild?.animate([{ translate: "0 0" }, { translate: "2px 0" }, { translate: "-2px 0" }, { translate: "0 0" }], { duration: 200 }), 900);
  return { async end() { clearInterval(spark); clearInterval(brace); me?.classList.remove("charging"); } };
}

function catchFx() {
  const wild = $("wild");
  wild?.classList.add("wobble");
  const pulse = setInterval(() => {
    const ring = document.createElement("div");
    ring.className = "ring";
    ring.style.cssText = `left:${304 - 8}px;top:${40 - 8}px;width:112px;height:112px`;
    fxEl.appendChild(ring);
    setTimeout(() => ring.remove(), 1000);
  }, 450);
  return { async end() { clearInterval(pulse); wild?.classList.remove("wobble"); } };
}

function genericFx() {
  sceneEl.classList.add("searching");
  return { async end() { sceneEl.classList.remove("searching"); } };
}

// action: the legal action being sent (its kind, and its move for a move).
// trip: {from, to} while walking to a chosen depth, so the gauge spans the walk.
function startWait(action, trip = null) {
  const kind = action.kind;
  W.started = performance.now(); W.kind = kind; W.shown = false; W.fx = null;
  clearTimeout(W.timer); clearInterval(W.tick);
  const walking = kind === "step_down" || kind === "step_up";
  const begin = () => {
    W.shown = true;
    if (!trip) { S.mode = "pending"; render(); }
    if (S.hideWait) {
      const d = S.view.depth, to = d + (kind === "step_down" ? 1 : -1);
      W.fx = walking ? walkFx(d, to, trip || { from: d, to })
        : kind === "search" ? searchFx()
        : kind === "use_move" ? chargeFx(action.move?.type)
        : kind === "catch" ? catchFx()
        : genericFx();
    }
    W.tick = setInterval(drawWait, 100);
    drawWait();
  };
  // A step starts walking at once; anything else waits a moment, since mock dice and
  // non-random actions come back before the animation would show.
  if (walking && S.hideWait) begin(); else W.timer = setTimeout(begin, 150);
}

function drawWait() {
  const el = $("waitText");
  if (!el) return;
  const secs = ((performance.now() - W.started) / 1000).toFixed(1);
  if (!S.hideWait) { el.textContent = `${S.mode === "travel" ? "This step: " : "Waiting for the timestamp and the dice… "}${secs} s`; return; }
  const k = W.kind, d = S.view.depth;
  el.textContent = k === "use_move" ? "Rolling the dice…" : k === "catch" ? "Will it hold?…"
    : k === "step_down" ? `Heading down to depth ${d + 1}…` : k === "step_up" ? `Climbing up to depth ${d - 1}…` : "Searching the undergrowth…";
}

// Ends the wait's animation (a step finishes its last stride). Returns whether it showed.
async function stopWait() {
  clearTimeout(W.timer); clearInterval(W.tick);
  const fx = W.fx; W.fx = null;
  if (fx) await fx.end();
  const was = W.shown; W.shown = false;
  return was;
}

// After a walk, or a single step: take the gauge and the dimming away.
function endTrip() {
  for (const el of fxEl.querySelectorAll(".gauge, .dim")) {
    el.animate([{ opacity: getComputedStyle(el).opacity }, { opacity: 0 }], { duration: 300 }).onfinish = () => el.remove();
  }
}

// One line on where a random action's time went.
function timingLine(t) {
  const s = (ms) => (ms / 1000).toFixed(1);
  return `⏱ ${s(t.total_ms)} s: timestamp ${s(t.posting_ms)} s, then dice round ${t.dice_round} (k = ${t.k}) ${s(t.dice_ms)} s.`;
}

function setHideWait(on) {
  S.hideWait = !!on;
  try { localStorage.setItem("cd-hide-wait", S.hideWait ? "1" : "0"); } catch (e) {}
  hooks.hideWait?.(S.hideWait);
}

async function send(path, body, kind = "") {
  if (S.busy) return;
  S.busy = true;
  $("led")?.classList.add("on");
  const before = S.view;
  const action = path === "/api/act" ? before.actions[body.i] : null;
  const random = !!action?.random;
  if (random) startWait(action);
  let res;
  try {
    res = await api(path, { ...body, log_len: before.log_len });
  } catch (e) {
    res = { ok: false, error: "Can't reach the game server. Is python -m web running?" };
  }
  $("led")?.classList.remove("on");
  const waited = random && await stopWait();
  if (random) endTrip();
  if (res.ok && res.timing) {
    if (S.hideWait) hooks.note?.(timingLine(res.timing));
    else res.notes = [timingLine(res.timing), ...res.notes];  // say() logs it too
  }
  S.charged = waited && S.hideWait && kind === "use_move";  // the lunge has started already
  if (!res.ok) {
    S.busy = false;
    if (res.view) { S.view = res.view; S.scene = res.view; }
    sfx.bump();
    say([res.error], () => toMain());
    return;
  }
  try {
    await transition(before, res.view, res.notes, kind, res.outcome);
  } catch (e) {
    console.error(e);
    S.scene = S.view;
    say([res.notes.join(" ") || "Done."], toMain);
  } finally {
    S.busy = false;
  }
}

// ------------------------------------------------------------------ travel

// The map beside the screen picks a depth. Travel sends the same legal
// actions the menu would (enter, then one step at a time), so every step can
// still find a wild creature. An encounter, an error or B stops the walk.
const T = { target: null, stop: false };

function travelReady() {
  const v = S.view;
  return !!v && !S.busy && T.target === null && (v.phase === "town" || v.phase === "dive_idle")
    && (S.mode === "main" || S.mode === "message" || S.mode === "title");
}

// Skip the rest of the messages on screen, still logging them.
function settleMessages() {
  if (S.mode !== "message") return;
  clearInterval(S.typing); S.typing = null;
  S.queue.slice(1).forEach((line) => hooks.note?.(line));
  S.queue = [];
  const after = S.after; S.after = null;
  (after || toMain)();
}

// The next legal action toward {location, depth}. Leaving a location means
// climbing to depth 0, banking what you carry and exiting to town; that ends
// the chain, which the map says before you go.
function nextStep(v, target) {
  if (v.phase === "town") return v.actions.find((a) => a.kind === "enter" && a.location.id === target.location);
  if (v.phase !== "dive_idle") return null;
  if (v.location !== target.location) {
    if (v.depth > 0) return actionsOf("step_up")[0];
    return actionsOf(v.carry.length ? "bank" : "exit")[0];
  }
  if (v.depth === target.depth) return null;
  return actionsOf(v.depth < target.depth ? "step_down" : "step_up")[0];
}

async function travel(location, depth) {
  if (!travelReady() || !Number.isInteger(location) || !Number.isInteger(depth) || depth < 0) return false;
  settleMessages();
  const target = { location, depth };
  T.target = target; T.stop = false;
  S.busy = true; S.mode = "travel"; S.stack = []; S.data = {};
  render();
  hooks.view?.(S.view);
  let end = [];
  let told = [], moved = 0;  // bank, exit and enter notes are shown at the end, with the rest
  let seg = null;  // the run of steps the depth gauge spans: one direction, one place
  try {
    for (;;) {
      const before = S.view;
      const a = nextStep(before, target);
      if (!a) {
        if (moved && before.phase === "dive_idle" && before.location === location && before.depth === depth) end = [`You reach depth ${depth}.`];
        break;
      }
      if (T.stop) { end = [`You stop at depth ${before.depth}.`]; break; }
      $("led")?.classList.add("on");
      let trip = null;
      if (a.kind === "step_down" || a.kind === "step_up") {
        if (!seg || seg.location !== before.location || seg.kind !== a.kind) {
          if (seg) endTrip();
          const here = before.location === target.location;
          seg = { location: before.location, kind: a.kind, from: before.depth,
                  to: a.kind === "step_down" ? (here ? target.depth : before.depth + 1) : (here ? target.depth : 0) };
        }
        trip = { from: seg.from, to: seg.to };
      }
      if (a.random) startWait(a, trip || { from: before.depth, to: before.depth });
      let res;
      try {
        res = await api("/api/act", { i: a.i, log_len: before.log_len });
      } catch (e) {
        res = { ok: false, error: "Can't reach the game server. Is python -m web running?" };
      }
      $("led")?.classList.remove("on");
      if (a.random) await stopWait();
      if (res.ok && res.timing) hooks.note?.(timingLine(res.timing));
      if (!res.ok) {
        if (res.view) { S.view = res.view; S.scene = res.view; }
        sfx.bump();
        end = [res.error];
        break;
      }
      if (inBattle(res.view)) {
        T.target = null;
        told.forEach((line) => hooks.note?.(line));
        await transition(before, res.view, res.notes, a.kind, res.outcome);
        hooks.view?.(S.view);  // the battle is on screen; stop showing the walk beside it
        return true;
      }
      S.view = res.view; S.scene = res.view;
      const notes = res.notes.length ? res.notes : [fallbackNote(before, res.view, a.kind)];
      const walking = a.kind === "step_down" || a.kind === "step_up";
      if (walking) { notes.forEach((line) => hooks.note?.(line)); moved++; sfx.step(); } else { told.push(...notes); sfx.ok(); }
      render();
      hooks.view?.(S.view);
      await sleep(walking ? (S.hideWait ? 0 : 240) : 450);
    }
  } finally {
    T.target = null;
    S.busy = false;
    endTrip();
  }
  end = [...told, ...end];
  if (end.length) say(end, toMain); else toMain();
  return true;
}

// ------------------------------------------------------------------ transitions

const inBattle = (v) => v.phase === "battle" || v.phase === "battle_forced_switch";

async function transition(before, after, notes, kind, outcome) {
  S.view = after;
  S.mode = "wait";  // no menu while the old scene plays out
  S.stack = [];
  S.data = {};
  // An encounter: flash, then the battle.
  if (!inBattle(before) && inBattle(after)) {
    sfx.encounter();
    flashEl.classList.remove("go"); void flashEl.offsetWidth; flashEl.classList.add("go");
    await sleep(560);
    S.scene = after;
    say(notes, toMain);
    return;
  }
  // A battle turn that keeps the battle going.
  if (inBattle(before) && inBattle(after)) {
    const me = $("me"), wild = $("wild");
    if (kind === "use_move" && me && !S.charged) { me.classList.add("lunge-r"); await sleep(260); }
    S.scene = after;
    say(notes, toMain);
    hitEffects(before, after);
    return;
  }
  // The battle ended: play the outcome on the old scene, then move on.
  if (inBattle(before) && !inBattle(after)) {
    const me = $("me");
    if (kind === "use_move" && me && !S.charged) { me.classList.add("lunge-r"); await sleep(260); }
    const scene = structuredClone(before);
    if (outcome === "caught") {
      scene.phase = "battle";
      S.scene = scene; render();
      catchEffect();
      sfx.catch();
    } else if (outcome === "win") {
      scene.battle.wild.hp = 0;
      S.scene = scene; render();
      $("wild")?.classList.add("hit");
      sfx.hit();
      setTimeout(() => { $("wild")?.classList.add("faint"); sfx.win(); }, 450);
    } else {
      scene.party = scene.party.map((c) => ({ ...c, hp: 0, fainted: true }));
      S.scene = scene; render();
      $("me")?.classList.add("faint");
      sfx.lose();
      setTimeout(() => bgEl.style.filter = "brightness(.3)", 300);
    }
    say(notes, () => { bgEl.style.filter = ""; S.scene = after; toMain(); });
    return;
  }
  // Walking, searching, town.
  if (after.phase === "dive_idle" && before.phase === "dive_idle" && after.depth !== before.depth) sfx.step();
  if (kind === "bank" || kind === "party" || kind === "prepare") sfx.ok();
  S.scene = after;
  if (!notes.length) notes = [fallbackNote(before, after, kind)];
  say(notes, toMain);
}

function fallbackNote(before, after, kind) {
  switch (kind) {
    case "choose_starter": return `${after.party[0].name} joins you! Build a party, then head out.`;
    case "enter": return `You step into ${after.location_name}. Your party is fresh.`;
    case "exit": return "You head back to town.";
    case "use_item": return "Done.";
    case "bank": {
      const n = before.carry.length;
      return n ? `Banked ${n} creature${n === 1 ? "" : "s"}. Your party is restored.` : "Your party is restored.";
    }
    default: return "Done.";
  }
}

function hitEffects(before, after) {
  const bw = before.battle.wild, aw = after.battle.wild;
  const bm = before.party[before.battle.active], am = after.party[before.battle.active];
  if (aw.hp < bw.hp) { $("wild")?.classList.add("hit"); sfx.hit(); }
  setTimeout(() => {
    const wild = $("wild");
    if (wild) wild.classList.add("lunge-l");
    if (am && bm && am.hp < bm.hp) setTimeout(() => { $("me")?.classList.add("hit"); sfx.hit(); }, 220);
  }, 420);
}

function catchEffect() {
  const w = $("wild");
  if (!w) return;
  for (let k = 0; k < 3; k++) {
    const ring = document.createElement("div");
    ring.className = "ring";
    ring.style.cssText = `left:${304 - 8}px;top:${40 - 8}px;width:112px;height:112px;animation-delay:${k * 0.25}s`;
    sceneEl.appendChild(ring);
  }
  setTimeout(() => w.classList.add("caught"), 500);
}

// ------------------------------------------------------------------ messages

function say(lines, after) {
  S.queue = lines.slice();
  S.after = after;
  S.mode = "message";
  render();
  typeNext();
}

function typeNext() {
  const line = S.queue[0];
  const el = boxEl.querySelector(".text span");
  if (!el || line === undefined) return;
  hooks.note?.(line);
  let n = 0;
  clearInterval(S.typing);
  S.typing = setInterval(() => {
    n += 2;
    el.textContent = line.slice(0, n);
    if (n >= line.length) { clearInterval(S.typing); S.typing = null; boxEl.querySelector(".more").style.visibility = "visible"; }
  }, 16);
}

function advance() {
  if (S.typing) {
    clearInterval(S.typing); S.typing = null;
    boxEl.querySelector(".text span").textContent = S.queue[0];
    boxEl.querySelector(".more").style.visibility = "visible";
    return;
  }
  S.queue.shift();
  sfx.move();
  if (S.queue.length) { render(); typeNext(); return; }
  const after = S.after; S.after = null;
  if (after) after(); else toMain();
}

// ------------------------------------------------------------------ modes and menus

function toMain() {
  hooks.view?.(S.view);
  S.stack = [];
  S.data = {};
  S.draft = null;
  S.mode = S.view.phase === "setup" ? "starter" : "main";
  S.cursor = 0;
  render();
}

function push(mode, data = {}) {
  S.stack.push({ mode: S.mode, cursor: S.cursor, data: S.data });
  S.mode = mode; S.cursor = 0; S.data = data;
  sfx.ok();
  render();
}

function pop() {
  const prev = S.stack.pop();
  if (!prev) return;
  S.mode = prev.mode; S.cursor = prev.cursor; S.data = prev.data;
  sfx.back();
  render();
}

const actionsOf = (kind) => S.view.actions.filter((a) => a.kind === kind);
const play = (a) => send("/api/act", { i: a.i }, a.kind);

// Back down the stack to `mode` (the party editor, say), with the cursor there.
function popTo(mode, cursor) {
  while (S.stack.length && S.mode !== mode) {
    const p = S.stack.pop();
    S.mode = p.mode; S.cursor = p.cursor; S.data = p.data;
  }
  if (cursor !== undefined) S.cursor = cursor;
  clampCursor();
  render();
}

function clampCursor() {
  const n = menu().items.length;
  S.cursor = Math.max(0, Math.min(S.cursor, n - 1));
}

// ------------------------------------------------------------------ your creatures: sort, filter, group

// How lists of your creatures are ordered and narrowed. A per-browser choice
// (localStorage), never sent to the server and never part of the game.
const SORTS = [
  ["level", "Level, high first", (a, b) => b.level - a.level || a.species - b.species || a.id - b.id],
  ["level_up", "Level, low first", (a, b) => a.level - b.level || a.species - b.species || a.id - b.id],
  ["dex", "Dex number", (a, b) => a.species - b.species || b.level - a.level || a.id - b.id],
  ["type", "Type", (a, b) => a.type - b.type || a.species - b.species || b.level - a.level || a.id - b.id],
  ["rarity", "Rarest first", (a, b) => b.rarity - a.rarity || a.species - b.species || b.level - a.level || a.id - b.id],
  ["newest", "Newest first", (a, b) => b.id - a.id],
  ["oldest", "Oldest first", (a, b) => a.id - b.id],
  ["name", "Name", (a, b) => a.name.localeCompare(b.name) || b.level - a.level || a.id - b.id],
];
const SHOWS = [["all", "Everyone"], ["fav", "Favourites"], ["shiny", "Shiny"], ["out", "Not in party"], ["in", "In party"]];
const SORT0 = { by: "level", show: "all", type: null, rarity: null, group: false };
S.sort = { ...SORT0 };
try { Object.assign(S.sort, JSON.parse(localStorage.getItem("cd-sort") || "{}")); } catch (e) {}
if (!SORTS.some((s) => s[0] === S.sort.by)) S.sort.by = SORT0.by;
if (!SHOWS.some((s) => s[0] === S.sort.show)) S.sort.show = SORT0.show;

function saveSort() {
  try { localStorage.setItem("cd-sort", JSON.stringify(S.sort)); } catch (e) {}
}

const isFav = (id) => (S.view.favourites || []).includes(id);
const byId = (id) => S.view.bank.find((c) => c.id === id);
const sameIds = (a, b) => a.length === b.length && a.every((x, k) => x === b[k]);
const sortBy = (list) => list.slice().sort(SORTS.find((s) => s[0] === S.sort.by)[2]);
const typeNames = () => S.view.tools?.types?.names || [];
const rarityName = (r) => ([...S.view.bank, ...S.view.party].find((c) => c.rarity === r) || {}).rarity_name || `Tier ${r}`;

// The creatures that pass the filter, in the chosen order. `party` is the
// party being judged (the draft, while you edit one).
function arrange(list, party) {
  const o = S.sort, inParty = new Set(party);
  const keep = (c) => (o.type === null || c.type === o.type) && (o.rarity === null || c.rarity === o.rarity) &&
    (o.show === "all" || (o.show === "fav" && isFav(c.id)) || (o.show === "shiny" && c.shiny) ||
     (o.show === "out" && !inParty.has(c.id)) || (o.show === "in" && inParty.has(c.id)));
  return sortBy(list.filter(keep));
}

// One group per species, in the order its first member comes.
function bySpecies(list) {
  const m = new Map();
  for (const c of list) (m.get(c.species) || m.set(c.species, []).get(c.species)).push(c);
  return [...m.values()];
}

function sortSummary() {
  const o = S.sort, bits = [SORTS.find((s) => s[0] === o.by)[1]];
  if (o.show !== "all") bits.push(SHOWS.find((s) => s[0] === o.show)[1]);
  if (o.type !== null) bits.push(typeNames()[o.type] || `Type ${o.type}`);
  if (o.rarity !== null) bits.push(rarityName(o.rarity));
  return bits.join(", ");
}

const sortRow = (shown, total) => ({ label: `Sort: ${sortSummary()}`, right: shown < total ? `${shown}/${total}` : "", sortrow: true, a: () => push("sortfilter") });

const creatureLabel = (c) => c.name + (c.shiny ? " *" : "") + (isFav(c.id) ? " ★" : "");

function creatureRow(c, party, a) {
  const k = party.indexOf(c.id);
  return { label: creatureLabel(c), mark: k >= 0 ? String(k + 1) : "", right: `Lv${c.level}`, creature: c, a };
}

function sortDetail(shown, total) {
  return `<p>Showing ${shown} of ${total}.</p><p class="small">${esc(sortSummary())}${S.sort.group ? ", grouped by species" : ""}.</p>
    <p class="small muted">A number on the left is a party slot. ★ is a favourite, * a shiny.</p>`;
}

// ------------------------------------------------------------------ the party draft

// The party editor changes a draft. Saving it plays one set_party action, the
// same as any party change; until then nothing is sent.
function startDraft() {
  const ids = S.view.party.map((c) => c.id);
  S.draft = { sel: ids.slice(), orig: ids };
}
const draftChanged = () => !!S.draft && !sameIds(S.draft.sel, S.draft.orig);
const saveDraft = () => S.draft.sel.length && send("/api/party", { ids: S.draft.sel }, "party");

// Put creature `id` in party slot k: into an empty slot at the end, swapped
// with another party slot, or replacing whoever is there. Returns its slot.
function placeAt(k, id) {
  const sel = S.draft.sel, j = sel.indexOf(id);
  if (j === k) return k;
  if (k >= sel.length) { if (j >= 0) sel.splice(j, 1); sel.push(id); }
  else if (j >= 0) [sel[j], sel[k]] = [sel[k], sel[j]];
  else sel[k] = id;
  sfx.move();
  return sel.indexOf(id);
}

function partySummary(ids) {
  const cs = ids.map(byId).filter(Boolean);
  if (!cs.length) return `<p>Your party is empty. Add a fighter.</p>`;
  const names = typeNames(), have = [...new Set(cs.map((c) => c.type))].sort((a, b) => a - b);
  const missing = names.map((_, t) => t).filter((t) => !have.includes(t));
  const lv = cs.map((c) => c.level), avg = Math.floor(lv.reduce((a, b) => a + b, 0) / lv.length);
  const catchers = cs.filter((c) => c.catcher).length;
  return `<div><b>This party</b></div>
    <div class="statline"><span>Fighters</span><span>${cs.length}/${S.view.fighter_slots}</span></div>
    <div class="statline"><span>Levels</span><span>${Math.min(...lv)} to ${Math.max(...lv)}, avg ${avg}</span></div>
    <div class="statline"><span>Catchers</span><span>${catchers}</span></div>
    <div class="statline"><span>Types</span><span>${have.map(ticon).join(" ")}</span></div>
    ${missing.length ? `<div class="small muted">No ${missing.map((t) => esc(names[t])).join(", ")}</div>` : ""}
    <p class="small muted" style="margin-top:6px">Slot 1 leads. Save plays one party action; START also saves.</p>`;
}

function teamDetail(t) {
  const cs = t.ids.map(byId), gone = cs.filter((c) => !c).length;
  return `<div><b>${esc(t.name)}</b></div>` +
    cs.filter(Boolean).map((c, k) => `<div class="statline small"><span>${k + 1}. ${ticon(c.type)} ${esc(c.name)}</span><span>Lv${c.level}</span></div>`).join("") +
    (gone ? `<p class="small muted">${gone} of them aren't in your collection now.</p>` : "");
}

function groupDetail(g) {
  const c = g[0];
  return `<div class="list-row"><img src="${c.sprite.replace("_shiny", "")}" style="width:64px;height:64px" alt="">
      <div><div><b>${esc(c.name)}</b> x${g.length}</div><div class="small">${ticon(c.type)} ${esc(c.type_name)} ${rarityTag(c)}${c.catcher ? '<span class="tag catcher">catcher</span>' : ""}</div></div></div>` +
    g.slice(0, 9).map((x) => `<div class="statline small"><span>Lv${x.level}${x.shiny ? " shiny" : ""}${isFav(x.id) ? " ★" : ""}</span><span>${S.view.party.some((p) => p.id === x.id) ? "in party" : ""}</span></div>`).join("") +
    (g.length > 9 ? `<div class="small muted">and ${g.length - 9} more</div>` : "");
}

// ------------------------------------------------------------------ the profile: favourites and teams

// Favourites and teams live in the account's profile beside the avatar
// (web/profile.py), not in the save: changing them plays no action.
async function saveProfile(part) {
  if (S.busy) return false;
  S.busy = true;
  let res;
  try { res = await api("/api/profile", part); } catch (e) { res = { ok: false, error: "Can't reach the game server." }; }
  S.busy = false;
  if (!res.ok) {
    sfx.bump();
    const keep = { mode: S.mode, cursor: S.cursor, data: S.data };
    say([res.error], () => { Object.assign(S, keep); render(); });
    return false;
  }
  for (const k of ["avatar", "teams", "favourites"]) S.view[k] = res[k];
  sfx.ok();
  hooks.view?.(S.view);
  render();
  return true;
}

// Ids that are no longer yours (after a ruleset change starts a new save) are
// left out of what's sent; the server refuses them.
const owned = () => new Set(S.view.bank.map((c) => c.id));

function toggleFav(id) {
  const mine = owned(), on = isFav(id);
  const f = S.view.favourites.filter((x) => x !== id && mine.has(x));
  if (!on) f.push(id);
  return saveProfile({ favourites: f });
}

function setTeams(teams) {
  const mine = owned();
  return saveProfile({ teams: teams.map((t) => ({ name: t.name, ids: t.ids.filter((i) => mine.has(i)) })).filter((t) => t.ids.length) });
}

function askName(start) {
  const most = S.view.profile_limits?.team_name || 24;
  const raw = window.prompt(`Name this team (up to ${most} characters)`, start);
  if (raw === null) return null;
  return raw.trim() || null;
}

function menu() {
  const v = S.view;
  const active = inBattle(v) ? v.party[v.battle.active] : null;
  switch (S.mode) {
    case "starter":
      return {
        layout: "starter",
        items: v.actions.map((a) => ({ label: a.label, species: a.species, a: () => push("confirm", { action: a }) })),
      };
    case "confirm":
      return {
        layout: "box",
        prompt: `Choose ${S.data.action.label} as your starter? It stays with you for good.`,
        items: [{ label: "Yes", a: () => play(S.data.action) }, { label: "No", a: pop }],
      };
    case "main":
      if (v.phase === "town") {
        const enters = actionsOf("enter");
        return {
          layout: "box", grid: true,
          prompt: `Town. ${v.banked} creature${v.banked === 1 ? "" : "s"} banked, ${v.party.length} in your party.`,
          items: [
            { label: "Travel", off: !enters.length, a: () => push("travel_pick") },
            { label: "Party", a: () => { startDraft(); push("party"); } },
            { label: "Moves", a: () => push("moves_pick") },
            { label: "Collection", a: () => push("collection") },
          ],
        };
      }
      if (v.phase === "dive_idle") {
        const items = v.actions.filter((a) => a.kind !== "use_item").map((a) => ({ label: a.label, a: () => play(a) }));
        if (v.has_items) items.push({ label: "Items", right: v.items.length ? String(v.items.reduce((n, it) => n + it.count, 0)) : "", off: !actionsOf("use_item").length, a: () => push("items") });
        items.push({ label: "Moves", a: () => push("moves_pick") });
        items.push({ label: "Party", a: () => push("roster") });
        return { layout: "box", grid: true, prompt: v.depth === 0 ? `${v.location_name}, at the entrance. Bank here to keep your catches.` : `${v.location_name}, depth ${v.depth}. What next?`, items };
      }
      if (v.phase === "battle") {
        const moves = actionsOf("use_move"), switches = actionsOf("switch"), c = actionsOf("catch")[0];
        const tr = v.battle.trainer;
        const items = [
          { label: "Fight", off: !moves.length, a: () => push("fight") },
          { label: "Switch", off: !switches.length, a: () => push("switch") },
          { label: "Catch", right: tr ? "no" : c ? c.chance : "", off: !c, a: () => c && play(c) },
          { label: "Check", a: () => push("check") },
        ];
        if (v.has_items) items.splice(3, 0, { label: "Items", off: !actionsOf("use_item").length, a: () => push("items") });
        return { layout: "box", grid: true, prompt: `What will ${active.name} do?`, items };
      }
      if (v.phase === "battle_forced_switch") {
        return {
          layout: "full", title: `${active.name} fainted. Who goes in? (free)`,
          items: actionsOf("switch").map((a) => ({ label: a.label, right: `Lv${a.creature.level}`, creature: a.creature, a: () => play(a) })),
          detail: (it) => creatureDetail(it.creature),
        };
      }
      return { layout: "box", items: [] };
    case "fight":
      return {
        layout: "full", title: `${active.name}: charges ${active.pool}/${active.pool_max}`,
        items: actionsOf("use_move").map((a) => ({ label: a.label, right: a.move.cost ? `${a.move.cost}c` : "free", move: a.move, effect: a.effect, a: () => play(a) })),
        detail: (it) => moveDetail(it.move) + (it.effect ? `<div class="statline" style="margin-top:6px"><span>vs ${esc(v.battle.wild.name)}</span><b>${esc(it.effect)}</b></div>` : ""),
      };
    case "items":
      return {
        layout: "full", title: inBattle(v) ? "Use an item (uses your turn)" : "Use an item",
        items: actionsOf("use_item").map((a) => ({ label: a.label, right: `x${(v.items.find((it) => it.id === a.item.id) || {}).count || 0}`, act: a, a: () => play(a) })),
        detail: (it) => `<div class="statline"><span><img src="${it.act.item.icon}" alt="" style="width:20px;height:20px;image-rendering:pixelated;vertical-align:middle"> <b>${esc(it.act.item.name)}</b></span></div><p class="small">${esc(it.act.item.summary)}.</p>` + creatureDetail(it.act.creature, false),
      };
    case "travel_pick":
      return {
        layout: "full", title: "Where to? You start at depth 0 with a fresh chain.",
        items: actionsOf("enter").map((a) => ({ label: a.label, right: `Lv${a.location.base_level}+`, loc: a.location, a: () => play(a) })),
        detail: (it) => locationDetail(it.loc),
      };
    case "switch":
      return {
        layout: "full", title: "Switch fighter (uses your turn)",
        items: actionsOf("switch").map((a) => ({ label: a.label, right: `Lv${a.creature.level}`, creature: a.creature, a: () => play(a) })),
        detail: (it) => creatureDetail(it.creature),
      };
    case "check":
      return {
        layout: "full", title: "Check",
        items: [{ label: `${v.battle.trainer ? v.battle.trainer.name + "'s" : "Wild"} ${v.battle.wild.name}`, creature: v.battle.wild }].concat(v.party.map((c) => ({ label: c.name, right: `Lv${c.level}`, creature: c }))),
        detail: (it) => creatureDetail(it.creature, true),
      };
    case "roster":
      return {
        layout: "full", title: `Party, and ${v.carry.length}/${v.carry_slots} carried`,
        items: v.party.map((c, k) => ({ label: creatureLabel(c), mark: String(k + 1), right: `Lv${c.level}`, creature: c }))
          .concat(v.carry.map((c) => ({ label: `${c.name} (carried)`, right: `Lv${c.level}`, creature: c }))),
        detail: (it) => creatureDetail(it.creature),
      };
    case "collection": {
      const party = v.party.map((c) => c.id), list = arrange(v.bank, party);
      const open = (c) => () => push("creature", { id: c.id });
      const rows = S.sort.group
        ? bySpecies(list).map((g) => (g.length === 1 ? creatureRow(g[0], party, open(g[0]))
          : { label: `${g[0].name} x${g.length}`, mark: "", right: `Lv${g[0].level}`, group: g, a: () => push("species", { species: g[0].species }) }))
        : list.map((c) => creatureRow(c, party, open(c)));
      return {
        layout: "full", title: `Collection: ${v.bank.length} banked, ${bySpecies(v.bank).length} species`,
        items: [sortRow(list.length, v.bank.length)].concat(rows),
        detail: (it) => (it.group ? groupDetail(it.group) : it.creature ? creatureDetail(it.creature) : sortDetail(list.length, v.bank.length)),
      };
    }
    case "species": {
      const party = v.party.map((c) => c.id), list = arrange(v.bank.filter((c) => c.species === S.data.species), party);
      return {
        layout: "full", title: `${list[0] ? list[0].name : "Species"}: ${list.length} banked`,
        items: list.map((c) => creatureRow(c, party, () => push("creature", { id: c.id }))),
        detail: (it) => creatureDetail(it.creature),
      };
    }
    case "creature": {
      const c = byId(S.data.id), k = v.party.findIndex((p) => p.id === c.id);
      return {
        layout: "full", title: `${creatureLabel(c)}, Lv${c.level}${k >= 0 ? `, party slot ${k + 1}` : ""}`,
        items: [
          { label: isFav(c.id) ? "Unfavourite" : "Favourite", right: isFav(c.id) ? "★" : "", a: () => toggleFav(c.id) },
          { label: k >= 0 ? "Move in party…" : "Put in party…", a: () => { startDraft(); push("place", { id: c.id }); } },
          { label: "Prepare moves", a: () => push("moves_edit", { creature: c, sel: c.prepared.slice() }) },
        ],
        detail: () => creatureDetail(c),
      };
    }
    case "place": {
      const d = S.draft, c = byId(S.data.id), j = d.sel.indexOf(c.id), rows = [];
      for (let k = 0; k < Math.min(v.fighter_slots, d.sel.length + 1); k++) {
        const o = k < d.sel.length ? byId(d.sel[k]) : null;
        rows.push({
          label: o ? creatureLabel(o) : "Empty slot", mark: String(k + 1), right: o ? `Lv${o.level}` : "", creature: o, off: k === j,
          a: () => { const at = placeAt(k, c.id); S.mode = "party"; S.data = {}; S.cursor = at; render(); },
        });
      }
      return {
        layout: "full", title: `Put ${c.name} in which slot?`, items: rows,
        detail: (it) => (it.creature ? `<p class="small">${j >= 0 ? "Trade places with" : "Replaces"}:</p>` + creatureDetail(it.creature, false) : `<p>Adds ${esc(c.name)} at the end of your party.</p>`),
      };
    }
    case "party": {
      const d = S.draft, changed = draftChanged(), rows = [];
      for (let k = 0; k < v.fighter_slots; k++) {
        const c = k < d.sel.length ? byId(d.sel[k]) : null;
        rows.push(c
          ? { label: creatureLabel(c), mark: String(k + 1), right: `Lv${c.level}`, creature: c, a: () => push("slot", { k }) }
          : { label: k === d.sel.length ? "+ Add a fighter" : "-", mark: String(k + 1), off: k > d.sel.length, a: () => push("pick", { k }) });
      }
      rows.push({ label: changed ? "Save party" : "Saved", off: !changed || !d.sel.length, a: saveDraft });
      rows.push({ label: "Teams", right: v.teams.length ? String(v.teams.length) : "", a: () => push("teams") });
      return {
        layout: "full", title: `Party ${d.sel.length}/${v.fighter_slots}${changed ? " (not saved yet)" : ""}`,
        items: rows,
        detail: (it) => (it.creature ? creatureDetail(it.creature) : partySummary(d.sel)),
        start: () => changed && saveDraft(),
        back: () => (changed ? push("discard") : pop()),
      };
    }
    case "discard":
      return {
        layout: "box", prompt: "Your party changes aren't saved yet.",
        items: [
          { label: "Save", off: !S.draft.sel.length, a: saveDraft },
          { label: "Discard", a: () => { S.draft = null; S.stack.pop(); pop(); } },
          { label: "Keep editing", a: pop },
        ],
      };
    case "slot": {
      const d = S.draft, k = S.data.k, c = byId(d.sel[k]), last = d.sel.length - 1;
      const move = (to) => { const [x] = d.sel.splice(k, 1); d.sel.splice(to, 0, x); sfx.move(); popTo("party", to); };
      return {
        layout: "full", title: `Slot ${k + 1}: ${c.name}`,
        items: [
          { label: "Swap with…", a: () => push("pick", { k }) },
          { label: "Move up", off: k === 0, a: () => move(k - 1) },
          { label: "Move down", off: k === last, a: () => move(k + 1) },
          { label: "Make leader", off: k === 0, a: () => move(0) },
          { label: "Take out", off: d.sel.length === 1, a: () => { d.sel.splice(k, 1); sfx.move(); popTo("party", Math.min(k, d.sel.length - 1)); } },
          { label: isFav(c.id) ? "Unfavourite" : "Favourite", right: isFav(c.id) ? "★" : "", a: () => toggleFav(c.id) },
        ],
        detail: () => creatureDetail(c),
      };
    }
    case "pick": {
      const d = S.draft, k = S.data.k, list = arrange(v.bank, d.sel), here = k < d.sel.length ? byId(d.sel[k]) : null;
      return {
        layout: "full", title: here ? `Swap slot ${k + 1} (${here.name}) with…` : `Add to slot ${k + 1}`,
        items: [sortRow(list.length, v.bank.length)].concat(list.map((c) => creatureRow(c, d.sel, () => popTo("party", placeAt(k, c.id))))),
        detail: (it) => (it.creature ? creatureDetail(it.creature) : sortDetail(list.length, v.bank.length)),
      };
    }
    case "sortfilter": {
      const o = S.sort, names = typeNames();
      const rars = [...new Set(v.bank.map((c) => c.rarity))].sort((a, b) => a - b);
      if (o.rarity !== null && !rars.includes(o.rarity)) rars.push(o.rarity);
      const row = (label, key, opts, name) => {
        const cycle = (dir) => { const i = opts.indexOf(o[key]); o[key] = opts[(i + dir + opts.length) % opts.length]; saveSort(); sfx.move(); render(); };
        return { label: `${label}: ${name(o[key])}`, lr: cycle, a: () => cycle(1) };
      };
      const shown = arrange(v.bank, S.draft ? S.draft.sel : v.party.map((c) => c.id)).length;
      return {
        layout: "full", title: "Sort and filter",
        items: [
          row("Sort", "by", SORTS.map((x) => x[0]), (x) => SORTS.find((y) => y[0] === x)[1]),
          row("Show", "show", SHOWS.map((x) => x[0]), (x) => SHOWS.find((y) => y[0] === x)[1]),
          row("Type", "type", [null, ...names.map((_, t) => t)], (t) => (t === null ? "Any" : names[t])),
          row("Rarity", "rarity", [null, ...rars], (r) => (r === null ? "Any" : rarityName(r))),
          row("Group by species", "group", [false, true], (g) => (g ? "On" : "Off")),
          { label: "Reset", a: () => { S.sort = { ...SORT0 }; saveSort(); sfx.move(); render(); } },
          { label: "Done", a: pop },
        ],
        detail: () => `<p>◀ ▶ or A to change a row.</p><p>Showing ${shown} of ${v.bank.length}.</p>
          <p class="small muted">Group by species folds your collection into one row per species. These choices are kept in this browser only.</p>`,
      };
    }
    case "teams": {
      const d = S.draft, ts = v.teams, most = v.profile_limits?.teams || 8;
      const rows = ts.map((t, k) => ({ label: t.name, right: String(t.ids.length), team: t, a: () => push("team", { k }) }));
      const saveNew = async () => {
        const name = askName(`Team ${ts.length + 1}`);
        if (name && await setTeams([...ts, { name, ids: d.sel.slice() }])) { S.cursor = S.view.teams.length - 1; render(); }
      };
      rows.push({ label: "Save as a team", off: ts.length >= most || !d.sel.length, a: saveNew });
      return {
        layout: "full", title: `Teams ${ts.length}/${most}`, items: rows,
        detail: (it) => (it.team ? teamDetail(it.team)
          : `<p>Keep a party line-up under a name, and load it back later in one go.</p><p class="small muted">Teams live in your profile, beside your avatar, not in your save. Loading one fills the party editor; saving the party plays one party action as usual.</p>`),
      };
    }
    case "team": {
      const k = S.data.k, t = v.teams[k], d = S.draft;
      if (!t) return { layout: "full", title: "Team", items: [{ label: "Back", a: pop }] };
      const ready = t.ids.filter((id) => byId(id));
      const swap = async (to) => { const ts = v.teams.slice(); [ts[k], ts[to]] = [ts[to], ts[k]]; if (await setTeams(ts)) { S.data.k = to; render(); } };
      return {
        layout: "full", title: `Team: ${t.name}`,
        items: [
          { label: "Load into party", off: !ready.length, a: () => { d.sel = ready.slice(0, v.fighter_slots); sfx.ok(); popTo("party", 0); } },
          { label: "Replace with this party", off: !d.sel.length || sameIds(d.sel, t.ids), a: () => setTeams(v.teams.map((x, j) => (j === k ? { name: x.name, ids: d.sel.slice() } : x))) },
          { label: "Rename", a: () => { const name = askName(t.name); if (name) setTeams(v.teams.map((x, j) => (j === k ? { ...x, name } : x))); } },
          { label: "Move up", off: k === 0, a: () => swap(k - 1) },
          { label: "Move down", off: k === v.teams.length - 1, a: () => swap(k + 1) },
          { label: "Delete", a: () => push("team_delete", { k }) },
        ],
        detail: () => teamDetail(t),
      };
    }
    case "team_delete": {
      const t = v.teams[S.data.k];
      return {
        layout: "box", prompt: `Delete the team ${t ? t.name : ""}? Your creatures stay.`,
        items: [
          { label: "Delete", a: async () => { if (await setTeams(v.teams.filter((_, j) => j !== S.data.k))) popTo("teams"); } },
          { label: "Keep it", a: pop },
        ],
      };
    }
    case "moves_pick": {
      // In town, your party first (in order), then everyone else in your sort order.
      const party = v.party.map((c) => c.id);
      const pool = v.phase === "town" ? v.party.concat(sortBy(v.bank.filter((c) => !party.includes(c.id)))) : v.party;
      return {
        layout: "full", title: "Prepare moves: whose?",
        items: pool.map((c) => creatureRow(c, party, () => push("moves_edit", { creature: c, sel: c.prepared.slice() }))),
        detail: (it) => creatureDetail(it.creature),
      };
    }
    case "moves_edit": {
      const c = S.data.creature, sel = S.data.sel;
      const done = { label: `Done (${sel.length}/${v.prepared_moves})`, off: !sel.length, a: () => send("/api/prepare", { creature: c.id, moves: sel }, "prepare") };
      return {
        layout: "full", title: `${c.name}: prepare up to ${v.prepared_moves}`,
        items: [done].concat(c.known.map((m) => {
          const k = sel.indexOf(m.id);
          return {
            label: m.name, mark: k >= 0 ? "✓" : "", right: m.cost ? `${m.cost}c` : "free", move: m,
            a: () => {
              if (k >= 0) sel.splice(k, 1);
              else if (sel.length < v.prepared_moves) sel.push(m.id);
              else { sfx.bump(); return; }
              sfx.move(); render();
            },
          };
        })),
        detail: (it) => (it.move ? moveDetail(it.move) : `<p>Only prepared moves can be used in battle.</p><p class="small muted">Charges: ${c.pool}/${c.pool_max}</p>`),
        start: () => sel.length && send("/api/prepare", { creature: c.id, moves: sel }, "prepare"),
      };
    }
  }
  return { layout: "none", items: [] };
}

function creatureDetail(c, showMoves = true) {
  if (!c) return "";
  const xpSpan = c.xp_next_level ? c.xp_next_level - c.xp_this_level : 1;
  const moves = c.known.filter((m) => c.prepared.includes(m.id)).map((m) => `<div class="small">${ticon(m.type)} ${esc(m.name)}</div>`).join("");
  return `
    <div class="list-row"><img src="${c.sprite}" style="width:64px;height:64px" alt="">
      <div><div><b>${esc(c.name)}</b> Lv${c.level}</div><div class="small">${ticon(c.type)} ${esc(c.type_name)} ${rarityTag(c)}${c.catcher ? '<span class="tag catcher">catcher</span>' : ""}</div><div class="small">${tags(c)}</div></div>
    </div>
    <div class="statline"><span>HP</span><span>${c.hp}/${c.max_hp}</span></div>${hpBar(`d-hp-${c.id}`, c)}
    <div class="statline"><span>Charges</span><span>${c.pool}/${c.pool_max}</span></div>${bar(`d-pool-${c.id}`, c.pool, c.pool_max, "charge")}
    <div class="statline" style="margin-top:3px"><span>ATK ${c.atk}</span><span>DEF ${c.def}</span><span>SPD ${c.spd}</span></div>
    ${c.xp_next_level ? `<div class="statline"><span>XP</span><span>${c.xp - c.xp_this_level}/${xpSpan}</span></div>${bar(`d-xp-${c.id}`, c.xp - c.xp_this_level, xpSpan, "xp")}` : ""}
    ${showMoves && moves ? `<div style="margin-top:3px">${moves}</div>` : ""}`;
}

function locationDetail(l) {
  const party = S.view.party;
  const best = party.length ? Math.max(...party.map((c) => c.level)) : 0;
  return `<div><b>${esc(l.name)}</b></div>
    <div class="statline"><span>Wild level at depth 0</span><b>${l.base_level}</b></div>
    <div class="statline"><span>Your best fighter</span><b>Lv${best}</b></div>
    <div class="statline"><span>Encounters per search</span><b>${esc(l.encounter)}</b></div>
    <div class="statline"><span>Gets harder down to</span><b>depth ${l.useful_depth}</b></div>
    <div class="statline"><span>The bottom</span><b>depth ${l.max_depth}</b></div>`;
}

function moveDetail(m) {
  if (!m) return "";
  const kind = { damage: "Damage", status: "Status", heal: "Heal", revive: "Revive", basic: "Basic strike" }[m.kind] || m.kind;
  return `
    <div><b>${esc(m.name)}</b></div>
    <div class="small">${m.type === null ? "typeless" : `${ticon(m.type)} ${esc(m.type_name)}`} · ${kind}</div>
    ${m.power ? `<div class="statline"><span>Power</span><span>${m.power}</span></div>` : ""}
    <div class="statline"><span>Accuracy</span><span>${m.accuracy}</span></div>
    <div class="statline"><span>Cost</span><span>${m.cost} charge${m.cost === 1 ? "" : "s"}</span></div>
    <p class="small muted" style="white-space:normal;margin:6px 0 0">${esc(m.summary)}</p>`;
}

// ------------------------------------------------------------------ drawing

function render() {
  if (!S.view) return;
  const v = S.scene || S.view;
  drawBg(v);
  drawScene(v);
  drawOverlay();
  drawBox();
  animateBars();
  wantTurnaround();
}

function drawBg(v) {
  let src = "assets/bg/town.png";
  if (S.mode !== "title" && v.phase !== "setup" && v.phase !== "town") {
    src = `assets/bg/${v.location}/${inBattle(v) ? "battle" : "explore"}_${band(v)}.png`;
  }
  const css = `url("${src}")`;
  if (bgEl.dataset.src !== src) { bgEl.style.backgroundImage = css; bgEl.dataset.src = src; }
}

function drawScene(v) {
  let html = "";
  if (S.mode === "title" || v.phase === "setup") {
    sceneEl.innerHTML = "";
    return;
  }
  if (inBattle(v)) {
    const w = v.battle.wild, me = v.party[v.battle.active], tr = v.battle.trainer;
    if (tr) html += `<img src="${tr.sprite}" alt="" style="position:absolute;left:404px;top:56px;width:64px;height:64px;image-rendering:pixelated">`;
    if (v.avatar && window.Avatar) html += avatarImg(v.avatar, { x: 4, y: 148, size: 64 });
    html += sprite(w, { x: 304, y: 40, size: 96, id: "wild", cls: "bob" });
    html += sprite(me, { x: 64, y: 84, size: 128, mirror: true, id: "me" });
    // The top row is laid out by flexbox, so the place tag shrinks (and cuts
    // the place name short) rather than covering the wild creature's level.
    html += `<div class="topbar"><div class="panel hud fixed" style="width:230px">
      <div><b>${esc(w.name)}</b>${dexMark(w)} <span style="float:right">Lv${w.level}</span></div>
      <div class="small">${tr ? `${esc(tr.name)} · ${tr.left} more ` : `${ticon(w.type)} ${rarityTag(w)}`}${tags(w)}</div>
      ${hpBar(`w-hp-${w.id}-${tr ? tr.left : "w"}`, w)}</div>
      <div class="panel dark hud small shrink" title="${esc(v.location_name)}"><div>Depth ${v.depth} · chain ${v.chain}</div><div class="muted">${esc(v.location_name)}</div></div></div>`;
    html += `<div class="panel hud" style="left:238px;top:132px;width:234px">
      <div><b>${esc(me.name)}</b> <span style="float:right">Lv${me.level}</span></div>
      <div class="small">${ticon(me.type)}${tags(me)}</div>
      ${hpBar(`p-hp-${me.id}`, me)}
      <div class="statline"><span>HP ${me.hp}/${me.max_hp}</span><span>charges ${me.pool}/${me.pool_max}</span></div></div>`;
  } else {
    // Town or diving: the party stands in a row, led by your avatar.
    const lead = v.avatar && window.Avatar ? 1 : 0;
    const n = v.party.length + lead;
    const step = Math.min(56, Math.floor(440 / Math.max(1, n)));
    const x0 = Math.floor((480 - step * n) / 2) + Math.floor((step - 64) / 2);
    if (lead) html += avatarImg(v.avatar, { x: x0, y: 158, size: 64, cls: "bob" });
    v.party.forEach((c, k) => {
      const x = x0 + (k + lead) * step;
      html += sprite(c, { x, y: 158, size: 64, cls: c.fainted ? "" : "bob" });
      html += `<div style="position:absolute;left:${x + 12}px;top:150px;width:40px">${hpBar(`row-hp-${c.id}`, c)}</div>`;
    });
    if (v.phase === "town") {
      html += `<div class="panel hud" style="left:8px;top:8px">
        <b>Town</b><div class="small">banked ${v.banked} · timestamps ${v.timestamps}</div></div>`;
    } else {
      html += `<div class="topbar"><div class="panel dark hud shrink" title="${esc(v.location_name)}">
        <div><b>Depth ${v.depth}</b> <span class="small muted">/ ${v.max_depth}</span><span class="small" id="turnNote">${turnNote(v)}</span></div>
        <div class="small">${esc(v.location_name)} · chain ${v.chain}</div></div>`;
      let carry = "";
      for (let k = 0; k < v.carry_slots; k++) {
        const c = v.carry[k];
        carry += c ? `<img src="${c.sprite}" style="width:24px;height:24px;image-rendering:pixelated" alt="">`
          : `<span style="display:inline-block;width:24px;height:24px;border:2px dashed #555;border-radius:4px;vertical-align:top;margin:0"></span>`;
      }
      // Up to four slots to a row, so a big bag grows down instead of across.
      html += `<div class="panel dark hud fixed">
        <div class="small">carrying ${v.carry.length}/${v.carry_slots}</div><div class="carry-grid" style="grid-template-columns:repeat(${Math.min(4, Math.max(1, v.carry_slots))}, 24px)">${carry}</div></div></div>`;
    }
  }
  sceneEl.innerHTML = html;
}

function visibleWindow(count, rows) {
  let start = Math.max(0, S.cursor - Math.floor(rows / 2));
  start = Math.min(start, Math.max(0, count - rows));
  return [start, Math.min(count, start + rows)];
}

function menuHtml(m, rows) {
  const [a, b] = visibleWindow(m.items.length, rows);
  let html = `<ul class="menu ${m.grid ? "grid" : ""}">`;
  for (let i = a; i < b; i++) {
    const it = m.items[i];
    const mark = it.mark !== undefined ? `<span class="check">${esc(it.mark)}</span>` : "";
    html += `<li data-i="${i}" class="${i === S.cursor ? "sel" : ""} ${it.off ? "off" : ""}">${mark}<span class="l">${esc(it.label)}</span>${it.right ? `<span class="r">${esc(it.right)}</span>` : ""}</li>`;
  }
  html += "</ul>";
  if (a > 0) html += `<span class="scroll-hint" style="top:2px">▲</span>`;
  if (b < m.items.length) html += `<span class="scroll-hint" style="bottom:2px">▼</span>`;
  return html;
}

function drawOverlay() {
  const v = S.view;
  if (S.mode === "title") {
    overlayEl.innerHTML = `<div class="title-card"><h1>CREATURE <b>DIVE</b></h1>
      <p>a creature-collecting game whose rules can be proven</p>
      <p class="small">ruleset ${esc(v.ruleset.slice(0, 16))}</p>
      <p class="press">PRESS A</p></div>`;
    return;
  }
  if (S.mode === "starter" || (S.mode === "confirm" && v.phase === "setup")) {
    const m = S.mode === "starter" ? menu() : { items: v.actions.map((a) => ({ species: a.species })) };
    const cur = S.mode === "starter" ? S.cursor : v.actions.indexOf(S.data.action);
    let html = `<div class="title-card" style="justify-content:flex-start;padding-top:14px;background:rgba(10,10,30,.45)"><p>Choose your starter</p></div>`;
    m.items.forEach((it, k) => {
      const sp = it.species;
      const x = 40 + k * 140;
      const sel = k === cur;
      html += `<div class="panel ${sel ? "" : "dark"}" data-i="${k}" style="left:${x}px;top:48px;width:120px;height:160px;text-align:center;cursor:pointer;${sel ? "transform:translateY(-4px)" : "opacity:.85"}">
        <img src="${sp.sprite}" class="${sel ? "bob" : ""}" style="width:96px;height:96px;image-rendering:pixelated" alt="">
        <div><b>${esc(sp.name)}</b></div><div class="small">${ticon(sp.type)} ${esc(sp.type_name)}</div></div>`;
    });
    overlayEl.innerHTML = html;
    return;
  }
  const m = S.mode === "message" || S.mode === "wait" || S.mode === "travel" || S.mode === "pending" ? null : menu();
  if (m && m.layout === "full") {
    const it = m.items[S.cursor] || {};
    overlayEl.innerHTML = `<div class="panel" style="left:6px;top:6px;right:6px;bottom:6px;padding:0">
      <div style="padding:5px 10px;border-bottom:2px solid var(--ink)"><b>${esc(m.title || "")}</b></div>
      <div style="position:absolute;left:0;top:30px;bottom:0;width:236px;padding:6px 6px;border-right:2px solid var(--paper-lo)">${menuHtml(m, 12)}</div>
      <div style="position:absolute;left:240px;right:0;top:30px;bottom:0;padding:6px 10px">${m.detail ? m.detail(it) : ""}</div>
      <div class="small muted" style="position:absolute;right:10px;bottom:4px">${S.stack.length ? "A select · B back" : "A select"}</div></div>`;
    return;
  }
  overlayEl.innerHTML = "";
}

function drawBox() {
  const v = S.view;
  if (S.mode === "title") { boxEl.innerHTML = ""; return; }
  boxEl.style.height = "96px";
  if (S.mode === "pending") {
    boxEl.innerHTML = `<div class="panel text"><span id="waitText"></span></div>`;
    drawWait();
    return;
  }
  if (S.mode === "message" || S.mode === "wait") {
    boxEl.innerHTML = `<div class="panel text"><span></span><span class="more" style="visibility:hidden">▼</span></div>`;
    return;
  }
  if (S.mode === "travel") {
    const t = T.target;
    const dest = v.actions.find((a) => a.kind === "enter" && a.location.id === t.location)?.label;
    let line;
    if (v.phase === "town") line = `Setting out for ${esc(dest || "the next place")}…`;
    else if (v.location !== t.location) line = `Leaving ${esc(v.location_name)}… <b>depth ${v.depth}</b>`;
    else line = `${v.depth > t.depth ? "Climbing up" : "Heading down"} to depth ${t.depth}… <b>depth ${v.depth}</b>`;
    boxEl.innerHTML = `<div class="panel text" style="font-size:16px;white-space:normal">
      <div>${line}</div>
      <div class="small muted" style="margin-top:6px">Every step can find a wild creature. ${T.stop ? "Stopping…" : "B to stop."}</div>
      ${S.hideWait ? "" : `<div class="small muted" id="waitText"></div>`}</div>`;
    return;
  }
  const m = menu();
  if (m.layout === "starter") {
    const sp = m.items[S.cursor].species;
    boxEl.innerHTML = `<div class="panel text" style="font-size:15px">
      <div>${ticon(sp.type)} <b>${esc(sp.name)}</b> · ${esc(sp.type_name)}${sp.catcher ? '<span class="tag catcher">catcher</span>' : ""}</div>
      <div>HP ${sp.hp} · ATK ${sp.atk} · DEF ${sp.def} · SPD ${sp.spd}</div>
      <div class="small muted">◀ ▶ to look, A to choose. Starters are never random.</div></div>`;
    return;
  }
  if (m.layout === "box") {
    const menuW = m.grid ? 250 : 150;
    boxEl.innerHTML = `<div class="panel text" style="right:${menuW + 4}px;font-size:16px;white-space:normal">${esc(m.prompt || "")}</div>
      <div class="panel" style="right:0;top:0;bottom:0;width:${menuW}px;font-size:15px;line-height:18px;padding:6px 4px">${menuHtml(m, m.grid ? 8 : 4)}</div>`;
    return;
  }
  boxEl.innerHTML = "";
}

// Bars in the scene animate from the last width drawn, so a change (HP dropping
// in battle) plays out. A detail pane ("d-" keys) only shows a creature's
// numbers as they are now, so its bars never animate: their last width could
// be from long ago, before charges were used or refilled.
function animateBars() {
  screenEl.querySelectorAll(".bar[data-key]").forEach((el) => {
    const key = el.dataset.key, w = el.dataset.w, i = el.firstElementChild;
    if (key.startsWith("d-")) return;
    const prev = S.bars[key];
    if (prev !== undefined && prev !== w) {
      i.style.transition = "none";
      i.style.width = prev + "%";
      void i.offsetWidth;
      i.style.transition = "";
      i.style.width = w + "%";
    }
    S.bars[key] = w;
  });
}

// ------------------------------------------------------------------ input

function press(key) {
  if (key === "select") {
    S.sound = !S.sound;
    if (S.sound) sfx.ok();
    try { localStorage.setItem("cd-sound", S.sound ? "1" : "0"); } catch (e) {}
    return;
  }
  if (S.mode === "travel") {
    if (key === "b" && !T.stop) { T.stop = true; sfx.back(); render(); }
    return;
  }
  if (S.busy || !S.view) return;
  if (S.mode === "title") {
    if (key === "a" || key === "start") { sfx.ok(); toMain(); }
    return;
  }
  if (S.mode === "message") {
    if (key === "a" || key === "b" || key === "start") advance();
    return;
  }
  const m = menu();
  const n = m.items.length;
  if (!n) return;
  const cols = m.grid ? 2 : 1;
  const horizontal = m.layout === "starter";
  let c = S.cursor;
  if (key === "up") c -= horizontal ? 0 : cols;
  if (key === "down") c += horizontal ? 0 : cols;
  if (key === "left") c -= horizontal || cols === 2 ? 1 : 0;
  if (key === "right") c += horizontal || cols === 2 ? 1 : 0;
  const lr = !m.grid && !horizontal && m.items[S.cursor]?.lr;
  if (lr && (key === "left" || key === "right")) { lr(key === "left" ? -1 : 1); return; }
  if (["up", "down", "left", "right"].includes(key)) {
    if (c >= 0 && c < n && c !== S.cursor) { S.cursor = c; sfx.move(); render(); }
    return;
  }
  if (key === "b") { if (m.back) m.back(); else if (S.stack.length) pop(); return; }
  if (key === "start" && m.start) { m.start(); return; }
  if (key === "a" || key === "start") {
    const it = m.items[S.cursor];
    if (!it || it.off) { sfx.bump(); return; }
    if (it.a) it.a();
  }
}

const KEYS = {
  ArrowUp: "up", ArrowDown: "down", ArrowLeft: "left", ArrowRight: "right",
  z: "a", Z: "a", Enter: "a", " ": "a",
  x: "b", X: "b", Backspace: "b", Escape: "b",
  Shift: "select", s: "start", S: "start",
};

function flashButton(key) {
  // Every button for this key (the handheld has the console's and the full-screen overlay's).
  document.querySelectorAll(`button[data-key="${key}"]`).forEach((el) => {
    el.classList.add("pressed");
    setTimeout(() => el.classList.remove("pressed"), 110);
  });
}

document.addEventListener("keydown", (e) => {
  const key = KEYS[e.key];
  if (!key || e.metaKey || e.ctrlKey || e.altKey) return;
  if (e.target.closest?.("input, textarea, select, [contenteditable]")) return;
  e.preventDefault();
  flashButton(key);
  press(key);
});

document.querySelectorAll("[data-key]").forEach((el) => {
  el.addEventListener("pointerdown", (e) => { e.preventDefault(); press(el.dataset.key); });
});

// Clicking a menu row or a starter card moves the cursor there and presses A.
screenEl.addEventListener("click", (e) => {
  const row = e.target.closest("[data-i]");
  if (S.mode === "message" || S.mode === "title") { press("a"); return; }
  if (!row) return;
  const i = Number(row.dataset.i);
  if (S.mode === "confirm" && !row.closest(".box")) return;
  if (i !== S.cursor) { S.cursor = i; render(); }
  press("a");
});

// The screen is 480 x 320 and scaled to fit its frame. Normally the frame is as
// wide as the bezel and keeps the 3:2 shape, so only the width matters. In the
// handheld's full-screen mode (body.emu) the frame is the whole viewport: the
// screen takes the largest size that fits both ways, centred across and, in
// portrait, placed high so the controls get the space below it.
function fit() {
  const wrap = $("screenWrap");
  const w = wrap.clientWidth;
  if (!document.body.classList.contains("emu")) {
    screenEl.style.transform = `scale(${w / 480})`;
    return;
  }
  const h = wrap.clientHeight;
  const s = Math.min(w / 480, h / 320);
  const x = Math.floor((w - 480 * s) / 2);
  const y = Math.floor((h - 320 * s) * (h > w ? 0.12 : 0.5));
  screenEl.style.transform = `translate(${x}px, ${y}px) scale(${s})`;
}
window.addEventListener("resize", fit);

async function boot() {
  fit();
  try { S.sound = localStorage.getItem("cd-sound") !== "0"; } catch (e) {}
  try { S.hideWait = localStorage.getItem("cd-hide-wait") !== "0"; } catch (e) {}
  hooks.hideWait?.(S.hideWait);
  try {
    S.view = await api("/api/view");
  } catch (e) {
    boxEl.innerHTML = `<div class="panel text">Can't reach the game server. Start it with python -m web.</div>`;
    return;
  }
  S.scene = S.view;
  hooks.view?.(S.view);
  render();
}

window.game = {
  press, api, travel, dexMark, setRisk, setHideWait, fit,
  get hideWait() { return S.hideWait; },
  get turnaround() { return TA; },
  get view() { return S.view; },
  get travelReady() { return travelReady(); },
  get travelTarget() { return T.target; },
};
boot();
