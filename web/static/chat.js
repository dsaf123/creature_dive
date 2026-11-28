"use strict";
// Chat: one room for town and one per place, joined and left as you move,
// like IRC channels (web/chat.py). The server decides your room from where
// your game is; this page only shows what it says and sends your lines.
//
// Chat.mount(el, {collapsible}) fills `el` with the room's lines and an input.
// While the page is visible it long-polls GET /api/chat, which also keeps you
// listed in the room; a hidden page stops asking and leaves after a minute.

window.Chat = (() => {
  const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
  const C = { el: null, room: null, roomName: "", since: 0, members: [], name: null, owner: false, muted: false,
              gen: 0, ctl: null, open: true, collapsible: false, unread: 0, told: false };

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

  function header() {
    const h = C.el.querySelector(".chat-head");
    const people = C.members.length;
    h.innerHTML = `<span class="room">${esc(C.roomName || "Chat")}</span>
      <span class="people" title="${esc(C.members.join(", "))}">${people} here</span>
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
    if (!C.name && !C.told) { C.told = true; note("Pick a name to chat: type /nick and a name. You can read without one."); }
    for (const e of out.events) {
      add(`<span class="t">${clock(e.time)}</span>${lineHtml(e)}`, e.kind === "say" || e.kind === "me" ? "" : "quiet");
      if (!C.open && (e.kind === "say" || e.kind === "me")) C.unread++;
    }
    C.since = out.seq;
    header();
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
    if (cmd === "/who") { note(C.members.length ? `Here: ${C.members.join(", ")}` : "Nobody with a name is here."); return; }
    if (cmd === "/help") {
      note("/nick NAME picks your name · /me waves · /who lists who's here" + (C.owner ? " · /mute NAME, /unmute NAME" : ""));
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
    el.classList.add("chat");
    el.classList.toggle("closed", !C.open);
    el.innerHTML = `<div class="chat-head"></div>
      <ol class="chat-log" aria-live="polite"></ol>
      <form class="chat-form"><input maxlength="200" autocomplete="off" enterkeyhint="send" aria-label="Chat message"><button>Send</button></form>`;
    header();
    if (collapsible) {
      el.querySelector(".chat-head").addEventListener("click", () => {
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
