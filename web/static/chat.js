"use strict";
// Chat: one room for town and one per place, joined and left as you move,
// like IRC channels (web/chat.py). The server decides your room from where
// your game is; this page only shows what it says and sends your lines.
//
// Chat.mount(el, {collapsible}) fills `el` with the room's lines and an input.
// While the page is visible it long-polls GET /api/chat, which also keeps you
// listed in the room; a hidden page stops asking and leaves after a minute.
//
// Joins and leaves are hidden unless the player turns them on (kept in this
// browser, "cd-chat-joins"). Instead "N here" opens a list of who's in the
// room, your friends first. A friend is a private star: the server keeps it
// in your profile and nobody is told.

window.Chat = (() => {
  const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
  const C = { el: null, room: null, roomName: "", since: 0, members: [], name: null, owner: false, muted: false,
              gen: 0, ctl: null, open: true, collapsible: false, unread: 0, told: false,
              friends: [], joins: false, panel: false };
  const PRESENCE = ["join", "part"];
  const isFriend = (n) => C.friends.some((f) => f.toLowerCase() === n.toLowerCase());
  const byName = (a, b) => a.toLowerCase().localeCompare(b.toLowerCase());

  const who = (e) => `<b class="nick${e.op ? " op" : ""}">${e.op ? "@" : ""}${esc(e.name)}</b>`;
  const clock = (t) => new Date(t * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });

  function lineHtml(e) {
    switch (e.kind) {
      case "say": return `&lt;${who(e)}&gt; ${esc(e.text)}`;
      case "me": return `<i>* ${who(e)} ${esc(e.text)}</i>`;
      case "join": return `<span class="ev">→ ${who(e)} joined</span>`;
      case "part": return `<span class="ev">← ${who(e)} ${e.why === "moved" ? "moved on" : e.why === "idle" ? "drifted off" : "left"}</span>`;
      case "nick": return `<span class="ev">${who(e)} is now <b class="nick">${esc(e.text)}</b></span>`;
      case "mute": return `<span class="ev">${who(e)} muted ${esc(e.text)}</span>`;
      case "unmute": return `<span class="ev">${who(e)} unmuted ${esc(e.text)}</span>`;
    }
    return "";
  }

  function add(html, cls = "") {
    const log = C.el.querySelector(".chat-log");
    const stick = log.scrollTop + log.clientHeight >= log.scrollHeight - 8;
    const li = document.createElement("li");
    if (cls) li.className = cls;
    li.innerHTML = html;
    log.appendChild(li);
    while (log.children.length > 200) log.firstElementChild.remove();
    if (stick) log.scrollTop = log.scrollHeight;
  }

  const note = (text, cls = "note") => add(esc(text), cls);

  // Who's here: your friends first, then everyone else, each by name.
  function sortMembers() {
    C.members.sort((a, b) => (isFriend(b) - isFriend(a)) || byName(a, b));
  }

  function person(name, starred) {
    const you = C.name && name.toLowerCase() === C.name.toLowerCase();
    const star = you ? `<span class="star none"></span>`
      : `<button class="star${starred ? " on" : ""}" data-name="${esc(name)}" aria-pressed="${starred}"
           aria-label="${starred ? "Unstar" : "Star"} ${esc(name)}">${starred ? "★" : "☆"}</button>`;
    return `<li>${star}<b class="nick">${esc(name)}</b>${you ? ` <span class="you">(you)</span>` : ""}</li>`;
  }

  function panel() {
    const el = C.el.querySelector(".chat-people");
    C.el.classList.toggle("people-open", C.panel);
    if (!C.panel) return;
    const here = new Set(C.members.map((m) => m.toLowerCase()));
    const away = C.friends.filter((f) => !here.has(f.toLowerCase())).sort(byName);
    el.innerHTML = `<p class="label">Here in ${esc(C.roomName || "this room")}</p>
      <ul>${C.members.length ? C.members.map((m) => person(m, isFriend(m))).join("") : `<li class="none">Nobody with a name is here.</li>`}</ul>
      ${away.length ? `<p class="label">Friends elsewhere</p><ul>${away.map((f) => person(f, true)).join("")}</ul>` : ""}
      <p class="small">Star a name to keep them at the top. Stars are private: only you see them.</p>
      <label class="small"><input type="checkbox" class="joins"${C.joins ? " checked" : ""}> Show joins and leaves in chat</label>`;
  }

  async function star(name, on) {
    const r = await fetch("/api/chat/friend", { method: "POST", headers: { "Content-Type": "application/json" }, credentials: "same-origin", body: JSON.stringify({ name, on }) });
    const out = await r.json().catch(() => ({ ok: false, error: "Couldn't reach the server." }));
    if (!out.ok) { note(out.error, "note bad"); return; }
    C.friends = out.friends;
    sortMembers();
    if (!C.panel) note(on ? `Starred ${name}. Only you see it.` : `Unstarred ${name}.`);
    header(); panel();
  }

  function setJoins(on) {
    C.joins = on;
    C.el.querySelector(".chat-log").classList.toggle("joins", on);
    try { localStorage.setItem("cd-chat-joins", on ? "1" : "0"); } catch (e) {}
  }

  function header() {
    const h = C.el.querySelector(".chat-head");
    const people = C.members.length;
    h.innerHTML = `<span class="room">${esc(C.roomName || "Chat")}</span>
      <button class="people${C.panel ? " on" : ""}" aria-expanded="${C.panel}">${people} here ${C.panel ? "▴" : "▾"}</button>
      <span class="gap"></span>
      ${C.collapsible ? `<span class="toggle">${C.open ? "▾" : `▸${C.unread ? ` <b class="unread">${C.unread}</b>` : ""}`}</span>` : ""}`;
    const input = C.el.querySelector("input");
    input.placeholder = C.muted ? "You've been muted" : C.name ? `Say something as ${C.name}…` : "Pick a name: /nick YourName";
  }

  function take(out) {
    if (out.room !== C.room) {
      C.el.querySelector(".chat-log").innerHTML = "";
      C.room = out.room;
      C.unread = 0;
      note(`You're in ${out.room_name}. Moving to another place moves you to its room.`);
    }
    C.roomName = out.room_name; C.members = out.members; C.name = out.name; C.owner = out.owner; C.muted = out.muted;
    C.friends = out.friends || [];
    if (!C.name && !C.told) { C.told = true; note("Pick a name to chat: type /nick and a name. You can read without one."); }
    for (const e of out.events) {
      const quiet = e.kind === "say" || e.kind === "me" ? "" : PRESENCE.includes(e.kind) ? "quiet presence" : "quiet";
      add(`<span class="t">${clock(e.time)}</span>${lineHtml(e)}`, quiet);
      if (!C.open && (e.kind === "say" || e.kind === "me")) C.unread++;
    }
    C.since = out.seq;
    header(); panel();
  }

  // One poll loop at a time: starting a new one (or stopping) retires the old.
  async function loop() {
    const gen = ++C.gen;
    C.ctl?.abort();
    let wait = 0;
    while (gen === C.gen && !document.hidden) {
      C.ctl = new AbortController();
      try {
        const r = await fetch(`/api/chat?room=${encodeURIComponent(C.room || "")}&since=${C.since}&wait=${wait}`, { signal: C.ctl.signal, credentials: "same-origin" });
        if (r.status === 401) { note("Sign in to chat."); break; }
        const out = await r.json();
        if (!out.ok) throw new Error(out.error);
        if (gen !== C.gen) break;
        take(out);
        wait = 25;
      } catch (e) {
        if (gen !== C.gen || e.name === "AbortError") break;
        await new Promise((ok) => setTimeout(ok, 3000));
        wait = 0;
      }
    }
  }

  function stop() {
    C.gen++;
    C.ctl?.abort();
  }

  async function send(text) {
    const [cmd] = text.split(" ");
    if (cmd === "/who") {
      note(C.members.length ? `Here: ${C.members.map((m) => (isFriend(m) ? "★" : "") + m).join(", ")}` : "Nobody with a name is here.");
      return;
    }
    if (cmd === "/friend" || cmd === "/unfriend") {
      const name = text.slice(cmd.length).trim();
      if (!name) { note(`Who? ${cmd} NAME`, "note bad"); return; }
      star(name, cmd === "/friend");
      return;
    }
    if (cmd === "/joins") {
      setJoins(!C.joins);
      note(C.joins ? "Showing joins and leaves." : "Hiding joins and leaves.");
      panel();
      return;
    }
    if (cmd === "/help") {
      note("/nick NAME picks your name · /me waves · /who lists who's here · /friend NAME, /unfriend NAME star a name"
        + " · /joins shows or hides joins and leaves" + (C.owner ? " · /mute NAME, /unmute NAME" : ""));
      return;
    }
    const r = await fetch("/api/chat", { method: "POST", headers: { "Content-Type": "application/json" }, credentials: "same-origin", body: JSON.stringify({ text }) });
    const out = await r.json().catch(() => ({ ok: false, error: "Couldn't reach the server." }));
    if (!out.ok) { note(out.error, "note bad"); return; }
    if (out.name) { C.name = out.name; note(`You're ${out.name} in chat now.`); header(); }
  }

  function mount(el, { collapsible = false } = {}) {
    C.el = el; C.collapsible = collapsible;
    try { if (collapsible) C.open = localStorage.getItem("cd-chat-open") === "1"; } catch (e) {}
    try { C.joins = localStorage.getItem("cd-chat-joins") === "1"; } catch (e) {}
    el.classList.add("chat");
    el.classList.toggle("closed", !C.open);
    el.innerHTML = `<div class="chat-head"></div>
      <ol class="chat-log${C.joins ? " joins" : ""}" aria-live="polite"></ol>
      <div class="chat-people"></div>
      <form class="chat-form"><input maxlength="200" autocomplete="off" enterkeyhint="send" aria-label="Chat message"><button>Send</button></form>`;
    header();
    // "N here" opens and closes the list of who's here (opening a closed dock too).
    el.querySelector(".chat-head").addEventListener("click", (e) => {
      if (!e.target.closest(".people")) return;
      e.stopPropagation();
      const shut = collapsible && !C.open;
      C.panel = shut || !C.panel;  // a collapsed dock always opens to the list
      if (shut) {
        C.open = true;
        el.classList.remove("closed");
        try { localStorage.setItem("cd-chat-open", "1"); } catch (err) {}
      }
      header(); panel();
    }, true);
    el.querySelector(".chat-people").addEventListener("click", (e) => {
      const b = e.target.closest("button.star");
      if (b) star(b.dataset.name, !b.classList.contains("on"));
    });
    el.querySelector(".chat-people").addEventListener("change", (e) => {
      if (e.target.classList.contains("joins")) setJoins(e.target.checked);
    });
    if (collapsible) {
      el.querySelector(".chat-head").addEventListener("click", (e) => {
        if (e.target.closest(".people")) return;
        C.open = !C.open; C.unread = 0;
        el.classList.toggle("closed", !C.open);
        try { localStorage.setItem("cd-chat-open", C.open ? "1" : "0"); } catch (e) {}
        header();
        const log = el.querySelector(".chat-log"); log.scrollTop = log.scrollHeight;
      });
    }
    el.querySelector("form").addEventListener("submit", (e) => {
      e.preventDefault();
      const input = el.querySelector("input"), text = input.value.trim();
      if (!text) return;
      input.value = "";
      send(text);
    });
    document.addEventListener("visibilitychange", () => (document.hidden ? stop() : loop()));
    window.addEventListener("pagehide", () => {
      try { navigator.sendBeacon("/api/chat/leave", new Blob(["{}"], { type: "application/json" })); } catch (e) {}
    });
    loop();
  }

  return { mount };
})();
