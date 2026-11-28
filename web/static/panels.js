"use strict";
// The website panels around the game screen. They draw what the server sends;
// every number (odds, damage ranges, catch chance) is computed by the engine.

(function () {
  const P = { view: null, tab: "map", userTab: false, dexPick: null, mapLoc: null, mapPicks: {}, log: [], verify: null, save: null, saveBefore: null, saveFor: -1, saveErr: null, saveOpen: {} };
  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
  const ticon = (t) => (t === null || t === undefined ? "" : `<img class="ticon" src="assets/types/${t}.png" alt="" style="width:14px;height:14px;image-rendering:pixelated;vertical-align:-2px">`);
  const inBattle = (v) => v.phase === "battle" || v.phase === "battle_forced_switch";
  const num = (n) => Number(n).toLocaleString();
  // ppm as a percentage with one decimal, rounded the way cli/render.py's pct() does it.
  const pctOf = (ppm) => { const t = Math.floor((ppm + 500) / 1000); return `${Math.floor(t / 10)}.${t % 10}%`; };

  function tbar(value, max, cls = "") {
    const w = max ? Math.max(0, Math.min(100, (value * 100) / max)) : 0;
    let tone = cls;
    if (!cls) tone = value * 5 <= max ? "lo" : value * 2 <= max ? "mid" : "";
    return `<div class="tbar ${tone}"><i style="width:${w}%"></i></div>`;
  }

  function tagList(c) {
    const t = [];
    if (c.shiny) t.push(`<span class="tag shiny">shiny</span>`);
    if (c.catcher) t.push(`<span class="tag catcher">catcher</span>`);
    if (c.stunned) t.push(`<span class="tag stun">stun</span>`);
    if (c.bleed) t.push(`<span class="tag bleed">bleed ${c.bleed}</span>`);
    return t.join("");
  }

  // ---------------------------------------------------------------- left column

  function drawTrainer(v) {
    const t = v.tools.trainer;
    const dex = v.tools.dex;
    const owned = dex.filter((d) => d.status === "owned").length;
    const seen = dex.filter((d) => d.status !== "unknown").length;
    $("trainerCard").querySelector("h2").textContent = v.account;
    $("trainerCard").querySelector(".body").innerHTML = `
      ${v.avatar && window.Avatar ? `<a href="account.html#avatar" title="Change your avatar" class="trainer-avatar"><img src="${window.Avatar.url(v.avatar)}" alt="Your avatar"></a>` : ""}
      <div class="stat-grid">
        <div><span class="muted">Banked</span><b>${t.banked}</b></div>
        <div><span class="muted">Dex</span><b>${owned}/${dex.length}</b></div>
        <div><span class="muted">Battles</span><b>${t.battles}</b></div>
        <div><span class="muted">Seen</span><b>${seen}/${dex.length}</b></div>
        <div><span class="muted">Wins</span><b>${t.wins}</b></div>
        <div><span class="muted">Catches</span><b>${t.catches}</b></div>
        <div><span class="muted">Losses</span><b>${t.losses}</b></div>
        <div><span class="muted">Shinies</span><b>${t.shinies_owned}</b></div>
        <div><span class="muted">Deepest</span><b>${t.deepest}</b></div>
        <div><span class="muted">Best chain</span><b>${t.best_chain}</b></div>
      </div>`;
  }

  function monCard(c, { active = false } = {}) {
    const xpSpan = c.xp_next_level ? c.xp_next_level - c.xp_this_level : 0;
    const moves = c.known.filter((m) => c.prepared.includes(m.id))
      .map((m) => `<span class="chip">${ticon(m.type)}${esc(m.name)}</span>`).join("");
    return `<div class="mon ${active ? "active" : ""} ${c.fainted ? "fainted" : ""}" title="ATK ${c.atk} · DEF ${c.def} · SPD ${c.spd}">
      <img src="${c.sprite}" alt="">
      <div class="name"><span>${ticon(c.type)} ${esc(c.name)}</span><span>Lv${c.level}</span></div>
      <div>${tbar(c.hp, c.max_hp)}<div class="nums"><span>HP ${c.hp}/${c.max_hp}</span><span>${c.pool}/${c.pool_max} ch</span></div></div>
      <div>${xpSpan ? tbar(c.xp - c.xp_this_level, xpSpan, "xp") : ""}${tagList(c) ? `<div>${tagList(c)}</div>` : ""}</div>
      <div class="moves">${moves}</div>
    </div>`;
  }

  function drawParty(v) {
    const body = $("partyCard").querySelector(".body");
    if (!v.party.length) { body.innerHTML = `<p class="muted">Choose a starter to begin.</p>`; return; }
    const active = inBattle(v) ? v.battle.active : -1;
    body.innerHTML = v.party.map((c, k) => monCard(c, { active: k === active })).join("");
    $("partyCard").querySelector("h2").textContent = `Party ${v.party.length}/${v.fighter_slots}`;
  }

  function drawCarry(v) {
    let html = `<div class="carry-grid">`;
    for (let k = 0; k < v.carry_slots; k++) {
      const c = v.carry[k];
      html += c ? `<div class="slot" title="${esc(c.name)} Lv${c.level}${c.shiny ? " (shiny)" : ""}"><img src="${c.sprite}" alt=""><span class="lv">${c.level}</span></div>` : `<div class="slot"></div>`;
    }
    html += `</div>`;
    if (v.carry.length && v.phase !== "town") html += `<p class="small muted" style="margin:8px 0 0">Lost if your whole party faints. Bank at depth 0 to keep them.</p>`;
    if (v.has_items) {
      html += `<h3 style="margin:10px 0 4px">Items</h3>` + (v.items.length
        ? v.items.map((it) => `<div class="kv" title="${esc(it.summary)}"><span><img src="${it.icon}" alt="" style="width:20px;height:20px;image-rendering:pixelated;vertical-align:middle"> ${esc(it.name)}</span><b>x${it.count}</b></div>`).join("")
        : `<p class="small muted" style="margin:0">None yet. Beating a trainer can give one. Items are kept through a loss.</p>`);
    }
    $("carryCard").querySelector("h2").textContent = `Carrying ${v.carry.length}/${v.carry_slots}`;
    $("carryCard").querySelector(".body").innerHTML = html;
  }

  function drawTop(v) {
    // Same shape as the other stats: a label, then the value in the bold font.
    const where = v.phase === "setup" ? "<b>New game</b>" : v.phase === "town" ? "<b>Town</b>"
      : `${inBattle(v) ? "Battle · depth" : "Depth"}<b>${v.depth}</b>`;
    $("topStats").innerHTML = `
      <span>${where}</span>
      <span>Chain<b>${v.chain}</b></span>
      <span>Timestamps<b>${num(v.timestamps)}</b></span>
      <span>Actions<b>${num(v.log_len)}</b></span>`;
    $("foot").innerHTML = `Every result is an integer formula plus public dice. Ruleset <span class="mono">${esc(v.ruleset.slice(0, 16))}…</span>`;
  }

  // ---------------------------------------------------------------- tools

  const dexById = () => Object.fromEntries((P.view?.tools.dex || []).map((d) => [d.id, d]));

  function speciesIcon(id) {
    const d = dexById()[id];
    if (!d || d.status === "unknown") return `<span title="Not seen yet">?</span>`;
    return `<img src="${d.sprite}" alt="" title="${esc(d.name)}${d.status === "seen" ? " (seen)" : ""}" style="${d.status === "seen" ? "filter:brightness(0);opacity:.55" : ""}">`;
  }

  // ---------------------------------------------------------------- map

  // How a depth's wild level compares with your strongest fighter. Public
  // numbers only; this is a reading aid, not a rule.
  function danger(v, level) {
    if (!v.party.length) return { cls: "", text: "" };
    const best = Math.max(...v.party.map((c) => c.level));
    const d = level - best;
    if (d >= 3) return { cls: "hard", text: `${d} above your best` };
    if (d >= 0) return { cls: "even", text: d ? `${d} above your best` : "level with your best" };
    return { cls: "easy", text: `${-d} below your best` };
  }

  function tierRows(m, row) {
    return m.tiers.map((t) => ({ ...t, ...row.tiers[t.tier] })).filter((t) => t.ppm > 0).map((t) => `
      <div class="tier r${t.tier}">
        <div class="row"><span class="label">${esc(t.name)}</span>${tbar(t.ppm, 1000000, " ")}<span class="pct">${t.pct}</span></div>
        <div class="who">${t.species.map(speciesIcon).join("")}</div>
      </div>`).join("");
  }

  function goButton(v, m, lm, pick) {
    const g = window.game;
    const here = lm.id === m.current ? m.here : null;
    let label, off = true, note = "";
    if (inBattle(v)) label = "Finish the battle first";
    else if (g && g.travelTarget !== null) label = `Walking… B on the game stops`;
    else if (v.phase === "town") {
      label = `Travel to ${lm.name}${pick ? ` and walk to depth ${pick}` : ""}`;
      off = false;
    } else if (here === null) {
      const cur = m.locations.find((x) => x.id === m.current);
      label = `Leave for ${lm.name}${pick ? `, depth ${pick}` : ""}`;
      off = false;
      const steps = [m.here ? `climb ${m.here} step${m.here === 1 ? "" : "s"} to the entrance` : "",
        v.carry.length ? `bank ${v.carry.length} carried` : "", "exit to town"].filter(Boolean).join(", ");
      note = `This will ${steps}, then enter ${esc(lm.name)}.${m.chain ? ` Leaving ${esc(cur.name)} ends your chain of ${m.chain}.` : ""}`;
    } else if (pick === here) label = "You're here";
    else {
      const n = Math.abs(pick - here);
      label = `${pick > here ? "Walk down" : "Climb up"} ${n} step${n === 1 ? "" : "s"} to depth ${pick}`;
      off = false;
    }
    if (!off && !note && (v.phase === "town" ? pick > 0 : Math.abs(pick - (here ?? 0)) > 1)) {
      note = "Each step is a move in the log and can find a wild creature on the way.";
    }
    return `<button class="go" id="goBtn" data-loc="${lm.id}" data-go="${pick}" ${off ? "disabled" : ""}>${esc(label)}</button>
      ${note ? `<p class="small muted" style="margin:4px 0 0">${note}</p>` : ""}`;
  }

  // What's left to find in a place: "1 epic, 1 legendary", or "" when you own them all.
  function leftText(lm) {
    return lm.missing.map((x) => `${x.count} ${esc(x.name)}`).join(", ");
  }

  // Another place with better odds of something new, at a depth-0 level your
  // best fighter can handle. Its odds are for a fresh chain, as every visit starts.
  function betterPlace(m, lm, here) {
    const at = lm.rows.find((r) => r.depth === Math.min(here, lm.useful_depth)) || lm.rows[0];
    let best = null;
    for (const x of m.locations) {
      if (x.id === lm.id || x.rows[0].level > m.best_level) continue;
      if (x.rows[0].new_ppm > at.new_ppm * 2 && (!best || x.rows[0].new_ppm > best.rows[0].new_ppm)) best = x;
    }
    return best;
  }

  function locChips(v, m, lm) {
    return `<div class="locs">${m.locations.map((x) => `
      <button class="loc ${x.id === lm.id ? "on" : ""}" data-loc-pick="${x.id}" title="Wild level ${x.base_level} at depth 0. You own ${x.found} of its ${x.total} species.">
        <b>${esc(x.name)}</b><span>Lv${x.base_level}+ · <span class="${x.found === x.total ? "done" : ""}" title="Species you own from here">${x.found}/${x.total}</span>${x.id === m.current ? ` · <i>you</i>` : ""}</span></button>`).join("")}</div>`;
  }

  function mapTab(v) {
    const m = v.tools.map;
    if (!m) return `<p class="muted">Choose a starter, then pick a place and a depth here to see what lives there.</p>`;
    if (P.mapLoc === null || !m.locations.some((x) => x.id === P.mapLoc)) P.mapLoc = m.current ?? m.locations[0].id;
    const lm = m.locations.find((x) => x.id === P.mapLoc);
    const rows = lm.rows;
    const isHere = lm.id === m.current;
    const here = isHere ? m.here : null;
    if (!rows.some((r) => r.depth === P.mapPicks[lm.id])) P.mapPicks[lm.id] = here ?? 0;
    const pick = P.mapPicks[lm.id];
    const row = rows.find((r) => r.depth === pick);
    const dg = danger(v, row.level);
    let html = `<div class="map-pick">
      ${locChips(v, m, lm)}
      <h3>${esc(lm.name)}, depth ${pick}${pick === here ? ` <span class="muted small">(you're here)</span>` : ""}${pick === lm.max_depth && pick > lm.useful_depth ? ` <span class="muted small">(the bottom)</span>` : ""}</h3>
      <div class="kv"><span>Wild level</span><b class="lv ${dg.cls}">${row.level}${dg.text ? ` <span class="small">· ${dg.text}</span>` : ""}</b></div>
      <div class="kv"><span>Encounter chance per search or step</span><b>${lm.encounter}</b></div>
      <div class="kv" title="The chance an encounter here is a wild species you don't own yet. Trainers take some encounters from their depth down."><span>New to you, per encounter</span><b>${row.new}</b></div>
      <div class="kv"><span>Still to find here</span><b>${leftText(lm) || `nothing, all ${lm.total} owned`}</b></div>
      <div class="kv"><span>Shiny${isHere ? "" : " (fresh chain)"}</span><b>1 in ${num(isHere ? m.shiny_one_in : m.fresh_shiny_one_in)}</b></div>
      ${tierRows(lm, row)}
      ${goButton(v, m, lm, pick)}
    </div>
    <div class="cave" role="list">`;
    for (const r of rows) {
      if (r.depth === lm.max_depth && lm.max_depth > lm.useful_depth + 1) {
        html += `<div class="crow gap"><span class="d">⋮</span><span class="muted small">${lm.useful_depth + 1}–${lm.max_depth - 1}: same as ${lm.useful_depth}</span></div>`;
      }
      const dr = danger(v, r.level);
      const mix = r.tiers.map((t, k) => t.ppm ? `<i class="t${k}" style="width:${t.ppm / 10000}%"></i>` : "").join("");
      const marks = [r.depth === here && `<span class="you">you</span>`, r.depth === lm.deepest && lm.deepest > 0 && `<span class="flag" title="Deepest you've been here">deepest</span>`].filter(Boolean).join("");
      html += `<button class="crow loc${lm.id % 3} b${r.band} ${r.depth === pick ? "on" : ""} ${r.depth === here ? "here" : ""}" data-depth="${r.depth}" role="listitem"
          title="Depth ${r.depth}: wild Lv ${r.level}, new to you ${r.new}">
        <span class="d">${r.depth}</span><span class="mix">${mix}</span><span class="lv ${dr.cls}">Lv${r.level}</span><span class="marks">${marks}</span></button>`;
    }
    html += `</div>`;
    html += isHere
      ? `<div class="callout small">Your chain is ${m.chain}. Wild creatures gain a level at chain ${m.next_level_at_chain}; a longer chain also raises rare and shiny odds. Banking at depth 0 keeps it; leaving ${esc(lm.name)} ends it.</div>`
      : `<div class="callout small">These are the odds with a fresh chain, which is how every visit starts. Each place has its own levels, creatures and depth curve.</div>`;
    if (v.carry.length && v.phase !== "town") {
      html += `<div class="callout warn small">At risk if you lose: ${v.carry.length} carried creature${v.carry.length === 1 ? "" : "s"} and a chain of ${v.chain}.</div>`;
    }
    return html;
  }

  function effCell(m) {
    if (!m.effect) return `<td></td>`;
    const cls = m.effect === "2x" ? "x2" : m.effect === "1/2x" ? "half" : "";
    return `<td class="eff ${cls}">${m.effect}</td>`;
  }

  function moveRows(list, showUsable) {
    return list.map((m) => {
      const dmg = m.min !== undefined
        ? `${m.min}–${m.max} <span class="muted">(${m.crit})</span>${m.ko ? `<span class="ko">KO</span>` : m.ko_possible ? `<span class="ko maybe">KO?</span>` : ""}`
        : m.heal ? `heal ${m.heal}` : [m.stun && `stun ${m.stun}`, m.bleed && `bleed ${m.bleed}`].filter(Boolean).join(", ") || "—";
      const pctHp = m.min !== undefined ? `${m.min_pct}–${m.max_pct}%` : "";
      const off = showUsable && !m.usable;
      return `<tr class="${off ? "off" : ""}" title="${off ? (m.kind === "basic" ? "Only when no prepared move can be used" : "Not enough charges") : ""}">
        <td>${ticon(m.type)} ${esc(m.name)}</td>${effCell(m)}<td>${dmg}</td><td>${pctHp}</td><td>${m.accuracy}</td><td>${m.cost}</td></tr>`;
    }).join("");
  }

  function battleTab(v) {
    const b = v.tools.battle;
    if (!b) return `<p class="muted">No battle right now. When one starts, this shows the damage each move can do, who moves first, and the catch odds.</p>`;
    if (b.active_fainted) return `<p>Your fighter fainted. Choose who goes in next; the switch is free.</p>`;
    const w = v.battle.wild, me = v.party[v.battle.active], tr = v.battle.trainer;
    const foe = tr ? `${esc(tr.name)}'s` : "Wild";
    const head = `<tr><th>Move</th><th></th><th>Damage (crit)</th><th>% HP</th><th>Acc</th><th>Cost</th></tr>`;
    return `
      <div class="kv"><span>${b.you_first ? `${esc(me.name)} moves first` : `${foe} ${esc(w.name)} moves first`}</span><b class="muted">SPD ${b.speed[0]} vs ${b.speed[1]}</b></div>
      ${tr ? `<div class="kv"><span>Trainer battle</span><b>${tr.left} more to come</b></div><p class="small muted" style="margin:0 0 6px">No catching. A win keeps your chain as it is and may give an item.</p>`
        : `<div class="kv"><span>Catch chance</span><b class="${b.catch ? "" : "muted"}">${b.catch || "carry full"}</b></div>`}
      ${b.catch ? tbar(parseFloat(b.catch), 100, "xp") : ""}
      <h3>Your ${esc(me.name)} → ${tr ? foe : "wild"} ${esc(w.name)}${window.game.dexMark(w)} (${b.wild_hp[0]} HP)</h3>
      <table class="calc">${head}${moveRows(b.yours, true)}</table>
      <h3>${foe} ${esc(w.name)} → ${esc(me.name)} (${b.your_hp[0]} HP)</h3>
      <table class="calc">${head}${moveRows(b.theirs, false)}</table>
      <p class="small muted">Damage is the full range of the spread roll, before accuracy. A crit is 1 in 16. Which move the wild creature picks is its own roll.</p>`;
  }

  function dexTab(v) {
    const dex = v.tools.dex;
    if (P.dexPick === null) P.dexPick = dex[0].id;
    const owned = dex.filter((d) => d.status === "owned").length, seen = dex.filter((d) => d.status !== "unknown").length;
    let html = `<div class="kv"><span>Owned <b>${owned}</b> · Seen <b>${seen}</b></span><span class="muted">of ${dex.length}</span></div>
      <div class="dex-grid">`;
    for (const d of dex) {
      const inner = d.status === "unknown" ? `<span class="unknown">?</span>` : `<img src="${d.sprite}" alt="">`;
      const mark = d.status === "owned" ? window.game.dexMark({ dex: "caught" }) : d.status === "seen" ? window.game.dexMark({ dex: "seen" }) : "";
      html += `<button class="${d.status} ${d.id === P.dexPick ? "on" : ""}" data-dex="${d.id}" title="${d.status === "unknown" ? "Not seen yet" : esc(d.name) + (d.status === "owned" ? " (caught)" : " (seen)")}"><span class="num">${d.id}</span>${inner}${mark}</button>`;
    }
    html += `</div>`;
    const d = dex.find((x) => x.id === P.dexPick);
    if (d.status === "unknown") {
      html += `<h3>#${d.id} ???</h3><p class="muted">Not seen yet. It's ${esc(d.rarity_name)}; search deeper or build a chain to find rarer creatures.</p>`;
    } else {
      const maxBase = 100;
      html += `<h3>#${d.id} ${esc(d.name)} ${d.status === "seen" ? `<span class="muted small">(seen)</span>` : ""}</h3>
        <div class="small">${ticon(d.type)} ${esc(d.type_name)} <span class="tag r${d.rarity}">${esc(d.rarity_name)}</span>${d.catcher ? `<span class="tag catcher">catcher</span>` : ""}</div>
        <div class="base-bars" style="margin-top:6px">
          ${["hp", "atk", "def", "spd"].map((k) => `<div class="kv small"><span style="width:28px">${k.toUpperCase()}</span>${tbar(d.base[k], maxBase, "ch")}<b>${d.base[k]}</b></div>`).join("")}
        </div>
        <h3>Learns</h3>
        ${d.learnset.map((e) => `<div class="kv small"><span>Lv ${e.level}</span><b>${esc(e.move)}</b></div>`).join("")}`;
    }
    return html;
  }

  function typesTab(v) {
    const t = v.tools.types;
    let html = `<p class="small muted">Attacking type down the side, defending type across the top.</p><table class="types"><tr><th></th>`;
    t.names.forEach((n, j) => { html += `<th title="${esc(n)}"><img src="assets/types/${j}.png" alt="${esc(n)}"></th>`; });
    html += `</tr>`;
    t.ppm.forEach((row, i) => {
      html += `<tr><th title="${esc(t.names[i])}"><img src="assets/types/${i}.png" alt="${esc(t.names[i])}"></th>`;
      row.forEach((p) => {
        const cls = p > 1000000 ? "x2" : p < 1000000 ? "half" : "x1";
        html += `<td class="${cls}">${p === 2000000 ? "2×" : p === 500000 ? "½×" : p === 1000000 ? "1×" : (p / 1000000) + "×"}</td>`;
      });
      html += `</tr>`;
    });
    html += `</table><p class="small muted">${t.names.map((n, i) => `${ticon(i)} ${esc(n)}`).join(" · ")}</p>`;
    return html;
  }

  function proofTab(v) {
    const p = v.tools.proof;
    const r = P.verify;
    const result = r ? (r.error ? `<p class="result bad">${esc(r.error)}</p>`
      : r.ok ? `<p class="result ok">✓ Replayed ${num(r.replayed)} actions from the save file. The log head and the state hash match.</p>`
        : `<p class="result bad">✗ The replay doesn't match. Head ${esc(r.head.slice(0, 16))}…</p>`) : "";
    return `<div class="proof">
      <p class="small muted">Your save is this log of actions. Anyone with the ruleset can replay it and get the same state, roll for roll.</p>
      <div class="kv small"><span>Ruleset</span><span class="mono" title="${p.ruleset}">${p.ruleset.slice(0, 24)}…</span></div>
      <div class="kv small"><span>Seed</span><span class="mono" title="${p.seed}">${p.seed.slice(0, 24)}…</span></div>
      <div class="kv small"><span>Log head</span><span class="mono" title="${p.head}">${p.head.slice(0, 24)}…</span></div>
      <div class="kv small"><span>State hash</span><span class="mono" title="${p.state_hash}">${p.state_hash.slice(0, 24)}…</span></div>
      <div class="kv small"><span>Actions</span><b>${num(p.log_len)}</b></div>
      <div class="kv small"><span>Random actions (timestamps)</span><b>${num(p.random_actions)}</b></div>
      <button class="verify" id="verifyBtn">Replay the save and verify</button>${result}
      <h3>Latest log entries</h3>
      <ul class="entries">${p.recent.map((e) => `<li><span class="muted">#${e.index}</span><span class="mono">${esc(e.action)}</span><span class="${e.dice_round === null ? "muted" : "dice"}" title="entry hash ${e.hash}">${e.dice_round === null ? "no dice" : `dice r${e.dice_round}`}</span></li>`).join("")}</ul>
    </div>`;
  }

  // The save file's own log entries, read from disk by the server. Each is
  // the canonical JSON its hash covers; nothing here is reconstructed.
  async function loadSave(v) {
    P.saveFor = v.log_len;
    const q = P.saveBefore === null ? "" : `?before=${P.saveBefore}`;
    try {
      const r = await window.game.api("/api/log" + q);
      if (!r.ok) { P.saveErr = r.error || "Couldn't read the save."; P.save = null; }
      else { P.save = r.log; P.saveErr = null; }
    } catch (e) {
      P.saveErr = "Can't reach the game server."; P.save = null;
    }
    if (P.tab === "save") drawTools(P.view);
  }

  const short = (h) => (h ? `<span class="mono" title="${esc(h)}">${esc(h.slice(0, 12))}…</span>` : `<span class="muted">none</span>`);

  function saveTab(v) {
    // Refetch when the game moves on, but only while you're looking at the newest page.
    if (P.saveFor !== v.log_len && (P.saveBefore === null || P.saveFor === -1)) loadSave(v);
    if (P.saveErr) return `<p class="result bad">${esc(P.saveErr)}</p>`;
    const s = P.save;
    if (!s) return `<p class="muted">Reading the save file…</p>`;
    const rows = s.entries.map((e) => {
      const open = P.saveOpen[e.index];
      return `<li class="${e.links ? "" : "broken"}">
        <button class="ehead" data-entry="${e.index}" aria-expanded="${open ? "true" : "false"}">
          <span class="muted">#${e.index}</span>
          <span class="gloss">${esc(e.gloss)}</span>
          <span class="${e.dice_round === null || e.dice_round === undefined ? "muted" : "dice"}">${e.dice_round === null || e.dice_round === undefined ? "no dice" : `dice r${e.dice_round}`}</span>
        </button>
        ${open ? `<pre class="raw">${esc(e.json)}</pre>` : ""}
        <div class="hashline small"><span class="muted">sha256</span> ${short(e.hash)}
          ${e.links ? `<span class="link-ok" title="prev_hash matches the entry before it">linked ✓</span>` : `<span class="link-bad" title="prev_hash doesn't match the entry before it">link broken ✗</span>`}</div>
      </li>`;
    }).join("");
    const newer = s.end < s.total;
    const older = s.start > 0;
    return `<div class="savelog">
      <p class="small muted">This is <span class="mono">saves/${esc(s.file)}</span>, read from disk. Each entry stores only the action you chose, its place in the log, the hash of the entry before it (<span class="mono">prev_hash</span>) and, for actions that roll, which dice result it uses. No outcomes are stored: they come from replaying these actions. Click an entry to see its exact JSON, the bytes its hash covers.</p>
      <div class="kv small"><span>Ruleset</span>${short(s.ruleset_hash)}</div>
      <div class="kv small"><span>Seed</span>${short(s.seed)}</div>
      <div class="kv small"><span>Genesis (entry #0's prev_hash)</span>${short(s.genesis)}</div>
      <div class="kv small"><span>Head (newest entry's hash)</span>${short(s.head)}</div>
      <div class="kv small"><span>Entries</span><b>${num(s.total)}</b></div>
      <div class="pager small">
        <button class="pg" data-page="newest" ${newer ? "" : "disabled"}>« Newest</button>
        <button class="pg" data-page="newer" ${newer ? "" : "disabled"}>‹ Newer</button>
        <span class="muted">${s.total ? `#${s.start}–#${s.end - 1}` : "empty"}</span>
        <button class="pg" data-page="older" ${older ? "" : "disabled"}>Older ›</button>
      </div>
      <ul class="entries savelist">${rows || `<li class="muted">No actions yet.</li>`}</ul>
    </div>`;
  }

  const TABS = { map: mapTab, battle: battleTab, dex: dexTab, types: typesTab, proof: proofTab, save: saveTab };

  function drawTools(v) {
    // Follow the game between Map and Battle unless the player picked another tab.
    if (!P.userTab || P.tab === "map" || P.tab === "battle") P.tab = inBattle(v) ? "battle" : "map";
    document.querySelectorAll("#tabs button").forEach((b) => {
      b.classList.toggle("on", b.dataset.tab === P.tab);
      b.innerHTML = (b.dataset.label || b.dataset.tab[0].toUpperCase() + b.dataset.tab.slice(1)) + (b.dataset.tab === "battle" && inBattle(v) && P.tab !== "battle" ? `<span class="dot"></span>` : "");
    });
    const body = $("toolBody");
    const keep = body.scrollTop;
    body.innerHTML = TABS[P.tab](v);
    body.scrollTop = keep;
  }

  // ---------------------------------------------------------------- depth rail

  // The column beside the screen: every depth of the place you're in, with the
  // rarity mix and the wild level, and your turnaround depth: the deepest depth
  // your party gets back from on a round trip at your chosen risk. The server
  // works it out from practice trips (sim/turnaround.py); this lays it out.
  const RISKS = [1, 2, 5, 10, 20];

  function turnFor(v, lm) {
    const ta = window.game && window.game.turnaround;
    const t = ta && ta.data;
    return t && t.location === lm.id && t.depth !== undefined ? t : null;
  }

  function railGuide(v, lm, here) {
    const ta = window.game && window.game.turnaround;
    const t = turnFor(v, lm);
    const steps = (n) => `${n} step${n === 1 ? "" : "s"}`;
    const pick = `<select id="riskPick" title="How often a round trip to your turnaround may end in a loss. Saved in this browser.">${
      RISKS.map((r) => `<option value="${r}" ${ta && ta.risk === r ? "selected" : ""}>${100 - r}% get home</option>`).join("")}</select>`;
    let big;
    if (!t) big = `<div class="big muted">Working out your turnaround…</div>`;
    else if (t.capped) big = `<div class="big">Safe down to <b>${t.depth}</b>, where the changes stop</div>`;
    else if (t.depth === 0) big = `<div class="big up">Even one step down is over your risk</div>`;
    else if (here < t.depth) big = `<div class="big">Turn back at depth <b>${t.depth}</b> · ${steps(t.depth - here)} down</div>`;
    else if (here === t.depth) big = `<div class="big">Turn back here, at depth <b>${t.depth}</b></div>`;
    else big = `<div class="big up">${steps(here - t.depth)} past your turnaround, <b>${t.depth}</b></div>`;
    const home = t && here > 0 && t.home_pct !== undefined && t.home_pct !== null ? ` · straight home from here: ${t.home_pct}%` : "";
    return `${big}<div class="sub">${pick}${ta && ta.working ? " · updating…" : ""}${home}</div>`;
  }

  function railFinds(m, lm, here, rows, turn) {
    const at = rows.find((r) => r.depth === Math.min(here, lm.useful_depth));
    const tiers = lm.missing.map((x) => esc(x.name)).join(", ");
    let html = tiers ? `<b>${lm.found}/${lm.total}</b> found · left: ${tiers}` : `All <b>${lm.total}</b> found here`;
    if (tiers) {
      const tr = turn && !turn.capped ? rows.find((r) => r.depth === turn.depth) : null;
      html += `<br>New: <b>${at.new}</b> here${tr && tr.depth !== at.depth ? ` → <b>${tr.new}</b> at ${tr.depth}`
        : !at.new_ppm && lm.new_from !== null ? ` · from depth ${lm.new_from}` : ""}`;
    }
    const other = betterPlace(m, lm, here);
    if (other) html += `<br><span class="go">Try ${esc(other.name)}: <b>${other.rows[0].new}</b> new</span>`;
    return `<div class="finds" title="New: the chance an encounter is a wild species you don't own yet.${
      tiers ? ` Left here: ${esc(leftText(lm))}.` : ""}${other ? ` ${esc(other.name)} is Lv ${other.rows[0].level} at depth 0, with a fresh chain.` : ""}">${html}</div>`;
  }

  function drawRail(v) {
    const el = document.querySelector("#depthRail .rail-in");
    if (!el) return;
    const m = v.tools && v.tools.map;
    const lm = m && m.current !== null ? m.locations.find((x) => x.id === m.current) : null;
    if (!lm) {
      el.innerHTML = `<p class="muted small">${v.phase === "setup" ? "Choose a starter first." : "In town. Head out and this shows every depth of where you are."}</p>`;
      P.railKey = null;
      return;
    }
    const here = m.here;
    const rows = lm.rows.filter((r) => r.depth <= lm.useful_depth);
    const at = rows.find((r) => r.depth === Math.min(here, lm.useful_depth));
    const next = here < lm.useful_depth ? rows.find((r) => r.depth === here + 1) : null;
    const rare = (r) => r.tiers.slice(2).reduce((a, t) => a + t.ppm, 0);
    const go = !inBattle(v) && window.game && window.game.travelReady && window.game.travelTarget === null;
    const turn = turnFor(v, lm);
    let html = `<div class="head">${railGuide(v, lm, here)}
      ${railFinds(m, lm, here, rows, turn)}
      <div class="sub">Wild Lv ${at.level} here · your best Lv ${m.best_level}<br>${next
        ? `Next step: Lv ${next.level}, rare+ ${pctOf(rare(at))} → ${pctOf(rare(next))}`
        : `Same from here to the bottom, ${lm.max_depth}`}</div></div><div class="rows" role="list">`;
    for (const r of rows) {
      const mix = r.tiers.map((t, k) => t.ppm ? `<i class="t${k}" style="width:${t.ppm / 10000}%"></i>` : "").join("");
      const isHere = r.depth === Math.min(here, lm.useful_depth);
      html += `<button class="rrow ${isHere ? "here" : ""} ${turn && r.depth === turn.depth && !turn.capped ? "turn" : ""}" data-rail="${r.depth}" role="listitem" ${go && !isHere ? "" : "disabled"}
          title="Depth ${r.depth}: wild Lv ${r.level}, rare or better ${pctOf(rare(r))}${go && !isHere ? `. Click to walk there.` : ""}">
        <span class="n">${r.depth}</span><span class="mix">${mix}</span><span class="lv ${danger(v, r.level).cls}">${r.level}</span></button>`;
    }
    html += `</div><div class="bottom" title="${lm.useful_depth + 1}–${lm.max_depth - 1} are the same as ${lm.useful_depth}. The bottom, ${lm.max_depth}, has a rarity bonus.">${
      here > lm.useful_depth ? `you: ${here} · ` : ""}${lm.useful_depth + 1}+ same · ${lm.max_depth} bonus</div>
      <div class="legend">${lm.tiers.map((t) => `<span title="${esc(t.name)}"><i class="t${t.tier}"></i>${esc(t.name.slice(0, 3).toLowerCase())}</span>`).join("")}</div>`;
    el.innerHTML = html;
    // Keep your row in view when you move, without fighting the player's own scrolling.
    const key = `${lm.id}/${here}`;
    if (P.railKey !== key) {
      P.railKey = key;
      const list = el.querySelector(".rows"), row = el.querySelector(".rrow.here");
      if (list && row && list.scrollHeight > list.clientHeight) list.scrollTop = row.offsetTop - list.offsetTop - list.clientHeight / 2;
    }
  }

  function drawAll() {
    const v = P.view;
    if (!v) return;
    drawRail(v);
    drawTop(v);
    drawTrainer(v);
    drawParty(v);
    drawCarry(v);
    drawTools(v);
  }

  // ---------------------------------------------------------------- event log

  function logLine(text) {
    let cls = "";
    if (/appears!/.test(text)) cls = "find big-event";
    else if (/^Caught|You win|reaches level|learning/.test(text)) cls = "good big-event";
    else if (/whole party fainted|fainted!/.test(text)) cls = "bad";
    const now = window.game?.view || P.view;
    P.log.push({ text, cls, n: now ? now.log_len : 0 });
    if (P.log.length > 300) P.log.shift();
    renderLog();
    try { sessionStorage.setItem("cd-log", JSON.stringify(P.log.slice(-150))); } catch (e) {}
  }

  function renderLog() {
    const el = $("eventLog");
    el.innerHTML = P.log.slice().reverse().map((l) => `<li class="${l.cls}"><span class="t">#${l.n}</span>${esc(l.text)}</li>`).join("")
      || `<li class="muted">What happens in the game shows up here.</li>`;
  }

  // ---------------------------------------------------------------- wiring

  document.getElementById("tabs").addEventListener("click", (e) => {
    const b = e.target.closest("button[data-tab]");
    if (!b) return;
    P.tab = b.dataset.tab;
    P.userTab = P.tab !== "map" && P.tab !== "battle";
    drawTools(P.view);
  });

  $("toolBody").addEventListener("click", async (e) => {
    const d = e.target.closest("[data-dex]");
    if (d) { P.dexPick = Number(d.dataset.dex); drawTools(P.view); return; }
    const chip = e.target.closest("[data-loc-pick]");
    if (chip) { P.mapLoc = Number(chip.dataset.locPick); drawTools(P.view); return; }
    const row = e.target.closest("[data-depth]");
    if (row) { P.mapPicks[P.mapLoc] = Number(row.dataset.depth); drawTools(P.view); return; }
    const ent = e.target.closest("[data-entry]");
    if (ent) { const i = Number(ent.dataset.entry); P.saveOpen[i] = !P.saveOpen[i]; drawTools(P.view); return; }
    const pg = e.target.closest("[data-page]");
    if (pg && !pg.disabled && P.save) {
      const s = P.save, n = s.end - s.start || 25;
      if (pg.dataset.page === "older") P.saveBefore = s.start;
      else if (pg.dataset.page === "newer") P.saveBefore = s.end + n >= s.total ? null : s.end + n;
      else P.saveBefore = null;
      P.saveFor = -1;
      loadSave(P.view);
      return;
    }
    const go = e.target.closest("#goBtn");
    if (go && !go.disabled) {
      go.disabled = true;
      const ok = await window.game.travel(Number(go.dataset.loc), Number(go.dataset.go));
      if (!ok) drawTools(P.view);
      return;
    }
    if (e.target.id === "verifyBtn") {
      e.target.textContent = "Replaying…";
      try {
        const r = await window.game.api("/api/verify", {});
        P.verify = !r.ok ? { error: r.error || "Verify failed" } : r.verify.error ? { error: r.verify.error } : r.verify;
      } catch (err) {
        P.verify = { error: "Can't reach the game server." };
      }
      drawTools(P.view);
    }
  });

  $("depthRail")?.addEventListener("change", (e) => {
    if (e.target.id === "riskPick") window.game?.setRisk(Number(e.target.value));
  });
  $("depthRail")?.addEventListener("click", (e) => {
    const row = e.target.closest("[data-rail]");
    const m = P.view && P.view.tools.map;
    if (row && !row.disabled && m && m.current !== null) {
      row.disabled = true;
      window.game.travel(m.current, Number(row.dataset.rail));
    }
  });

  $("clearLog").addEventListener("click", () => { P.log = []; renderLog(); try { sessionStorage.removeItem("cd-log"); } catch (e) {} });

  $("soundBtn").addEventListener("pointerdown", () => setTimeout(() => {
    let on = true;
    try { on = localStorage.getItem("cd-sound") !== "0"; } catch (e) {}
    $("soundBtn").classList.toggle("off", !on);
  }, 0));

  try { P.log = JSON.parse(sessionStorage.getItem("cd-log") || "[]"); } catch (e) { P.log = []; }
  renderLog();
  try { $("soundBtn").classList.toggle("off", localStorage.getItem("cd-sound") === "0"); } catch (e) {}

  $("waitBtn")?.addEventListener("click", () => window.game?.setHideWait(!window.game.hideWait));

  window.gameHooks = {
    hideWait(on) { $("waitBtn")?.classList.toggle("off", !on); },
    turnaround() { if (P.view) drawRail(P.view); },
    view(v) {
      // A shorter log than the last line we wrote means another save (a new game): start a fresh log.
      if (P.log.length && v.log_len < P.log[P.log.length - 1].n) { P.log = []; renderLog(); try { sessionStorage.removeItem("cd-log"); } catch (e) {} }
      P.view = v; P.verify = null; drawAll();
    },
    note(text) { logLine(text); },
  };
})();
