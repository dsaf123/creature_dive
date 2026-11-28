// Full-screen "emulator" mode for the handheld page. Presentation only: the
// screen fills the viewport (app.js fit() does the scaling) and the controls in
// #emuPad float over it. Their buttons carry data-key, so app.js already sends
// their presses to the game; this file only switches the mode on and off.
//
// Where the browser allows it (Android, desktop) the mode also asks for real
// full screen. Where it doesn't (iPhone Safari), the fixed full-viewport layout
// is the whole mode. The choice is remembered, and on the next visit the layout
// comes back at once; real full screen needs a tap, so the first press of an
// overlay button asks for it again. If real full screen ends (Esc, the back
// gesture) the layout stays and only the ✕ button leaves it; real full screen
// is not asked for again until the mode is next switched on.
(() => {
  const body = document.body;
  const root = document.documentElement;
  const link = document.getElementById("emuLink");
  const pad = document.getElementById("emuPad");
  const KEY = "cd-emu";

  const canFull = !!(document.fullscreenEnabled || document.webkitFullscreenEnabled);
  const fullEl = () => document.fullscreenElement || document.webkitFullscreenElement || null;
  let asked = false;  // real full screen was asked for since the mode was switched on

  function remember(on) { try { localStorage.setItem(KEY, on ? "1" : "0"); } catch (e) {} }
  function refit() { window.game?.fit?.(); }

  function requestFull() {
    if (!canFull || asked || fullEl()) return;
    asked = true;
    const req = root.requestFullscreen || root.webkitRequestFullscreen;
    try { const p = req.call(root, { navigationUI: "hide" }); if (p && p.catch) p.catch(() => {}); } catch (e) {}
  }

  function enter(withGesture) {
    body.classList.add("emu");
    asked = false;
    remember(true);
    if (withGesture) requestFull();
    refit();
  }

  function leave() {
    body.classList.remove("emu");
    remember(false);
    if (fullEl()) {
      const exit = document.exitFullscreen || document.webkitExitFullscreen;
      try { const p = exit.call(document); if (p && p.catch) p.catch(() => {}); } catch (e) {}
    }
    refit();
  }

  link.addEventListener("click", (e) => { e.preventDefault(); enter(true); });
  document.getElementById("emuExit").addEventListener("pointerdown", (e) => { e.preventDefault(); leave(); });

  document.addEventListener("fullscreenchange", refit);
  document.addEventListener("webkitfullscreenchange", refit);

  // Brighter while held. Pointer capture is not used, so sliding off releases.
  pad.querySelectorAll("button[data-key]").forEach((b) => {
    b.addEventListener("pointerdown", () => {
      b.classList.add("held");
      if (body.classList.contains("emu")) requestFull();
    });
    const up = () => b.classList.remove("held");
    b.addEventListener("pointerup", up);
    b.addEventListener("pointercancel", up);
    b.addEventListener("pointerleave", up);
  });

  // No long-press menu, pinch or double-tap zoom while in the mode.
  ["contextmenu", "gesturestart", "dblclick"].forEach((t) =>
    document.addEventListener(t, (e) => { if (body.classList.contains("emu")) e.preventDefault(); }));

  let saved = false;
  try { saved = localStorage.getItem(KEY) === "1"; } catch (e) {}
  if (saved) enter(false);
})();
