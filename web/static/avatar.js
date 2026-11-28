"use strict";
// The player's avatar: a 16x16 figure in the same style as the trainers
// (skin/make_assets.py), built from parts and doubled when drawn. Presentation
// only: the avatar is a few small numbers kept in the account's profile
// (web/profile.py), never in the save, and the parts here must match its
// FIELDS in number and order.

window.Avatar = (() => {
  // colorsys.hls_to_rgb, as skin/make_assets.py's rgb() uses it.
  function hls(h, l, s) {
    const v = (m1, m2, hue) => {
      hue = ((hue % 1) + 1) % 1;
      if (hue < 1 / 6) return m1 + (m2 - m1) * hue * 6;
      if (hue < 0.5) return m2;
      if (hue < 2 / 3) return m1 + (m2 - m1) * (2 / 3 - hue) * 6;
      return m1;
    };
    if (s === 0) return [l, l, l].map((x) => Math.round(x * 255));
    const m2 = l <= 0.5 ? l * (1 + s) : l + s - l * s, m1 = 2 * l - m2;
    return [v(m1, m2, h + 1 / 3), v(m1, m2, h), v(m1, m2, h - 1 / 3)].map((x) => Math.round(x * 255));
  }

  const SKIN = [[255, 224, 189], [241, 194, 150], [224, 172, 105], [198, 134, 66], [141, 85, 36], [92, 56, 30]];
  const HAIR = [[34, 30, 36], [74, 48, 30], [120, 78, 44], [150, 64, 36], [220, 186, 110], [160, 160, 168], [70, 100, 190], [220, 110, 160]];
  // Cloth: nine hues and a grey, each with a light and a dark shade.
  const CLOTH_HUES = [0.0, 0.06, 0.13, 0.29, 0.45, 0.58, 0.72, 0.83, 0.93, null];
  const cloth = (k, light) => (CLOTH_HUES[k] === null ? hls(0, light, 0) : hls(CLOTH_HUES[k], light, 0.55));
  const TROUSERS = [[50, 56, 96], [40, 40, 48], [70, 96, 140], [150, 128, 90], [96, 70, 48], [110, 110, 120]];

  const BASE = [
    "................",
    "................",
    "................",
    "......SSSS......",
    "......SESS......",
    "......SSSS......",
    ".......SS.......",
    ".....CCCCCC.....",
    "....CCCCCCCC....",
    "....CCKCCKCC....",
    "....SCCCCCCS....",
    ".....BBBBBB.....",
    ".....PP..PP.....",
    ".....PP..PP.....",
    ".....PP..PP.....",
    "....FFF..FFF....",
  ];
  // Overlays: {row: pattern}; a "." leaves what's under it.
  const HAIRSTYLES = [
    { name: "Short", rows: { 2: "......HHHH......", 3: ".....HHHHHH.....", 4: ".....H....H....." } },
    { name: "Long", rows: { 2: "......HHHH......", 3: ".....HHHHHH.....", 4: ".....H....H.....", 5: ".....H....H.....", 6: ".....H....H.....", 7: ".....H....H....." } },
    { name: "Spiky", rows: { 1: ".....H.H.H.H....", 2: ".....HHHHHHH....", 3: ".....HHHHHH.....", 4: ".....H....H....." } },
    { name: "Swept", rows: { 2: "......HHHH......", 3: ".....HHHHHH.....", 4: ".....HH...H.....", 5: ".....HH..HH....." } },
    { name: "Ponytail", rows: { 2: "......HHHH......", 3: ".....HHHHHHH....", 4: "..........HH....", 5: "...........H....", 6: "...........H...." } },
    { name: "Shaved", rows: { 3: "......hhhh......" } },
  ];
  const HATS = [
    { name: "None", rows: {} },
    { name: "Cap", rows: { 1: "......TTTT......", 2: ".....TTTTTttt..." } },
    { name: "Brim hat", rows: { 1: ".....TTTTTT.....", 2: "...tttttttttt..." } },
    { name: "Beanie", rows: { 0: ".......TT.......", 1: ".....TTTTTT.....", 2: ".....tttttt....." } },
  ];
  const EXTRAS = [
    { name: "None", rows: {} },
    { name: "Scarf", rows: { 6: "......XXXX......", 7: "......X........." } },
    { name: "Backpack", rows: { 7: "..XX............", 8: "..XX............", 9: "..xx............", 10: "..XX............" } },
  ];

  // The parts, in web/profile.py's order, with a name for each option.
  const PARTS = [
    { key: "skin", label: "Skin", options: SKIN.map((_, k) => `Tone ${k + 1}`) },
    { key: "hair", label: "Hair", options: HAIRSTYLES.map((h) => h.name) },
    { key: "hair_colour", label: "Hair colour", options: ["Black", "Dark brown", "Brown", "Auburn", "Blonde", "Grey", "Blue", "Pink"] },
    { key: "hat", label: "Hat", options: HATS.map((h) => h.name) },
    { key: "hat_colour", label: "Hat colour", options: ["Red", "Orange", "Yellow", "Green", "Teal", "Blue", "Indigo", "Purple", "Pink", "Grey"] },
    { key: "jacket", label: "Jacket", options: ["Red", "Orange", "Yellow", "Green", "Teal", "Blue", "Indigo", "Purple", "Pink", "Grey"] },
    { key: "trousers", label: "Trousers", options: ["Navy", "Black", "Denim", "Khaki", "Brown", "Grey"] },
    { key: "extra", label: "Extra", options: EXTRAS.map((e) => e.name) },
    { key: "extra_colour", label: "Extra colour", options: ["Red", "Orange", "Yellow", "Green", "Teal", "Blue", "Indigo", "Purple", "Pink", "Grey"] },
  ];

  const OUTLINE = [24, 20, 28];

  // The 16x16 figure as rows of [r, g, b] or null, facing left like the trainers.
  function pixels(a) {
    const grid = BASE.map((r) => r.split(""));
    const lay = (rows) => {
      for (const [y, pat] of Object.entries(rows)) [...pat].forEach((ch, x) => { if (ch !== ".") grid[y][x] = ch; });
    };
    if (a.extra === 2) lay(EXTRAS[2].rows);  // a backpack sits behind
    lay(HAIRSTYLES[a.hair].rows);
    lay(HATS[a.hat].rows);
    if (a.extra === 1) lay(EXTRAS[1].rows);  // a scarf sits in front
    const hair = HAIR[a.hair_colour];
    const colours = {
      S: SKIN[a.skin], E: [30, 24, 30],
      H: hair, h: hair.map((c) => Math.round(c * 0.75)),
      T: cloth(a.hat_colour, 0.45), t: cloth(a.hat_colour, 0.3),
      C: cloth(a.jacket, 0.45), K: cloth(a.jacket, 0.22),
      X: cloth(a.extra_colour, 0.5), x: cloth(a.extra_colour, 0.3),
      B: [90, 64, 40], P: TROUSERS[a.trousers], F: [40, 32, 36],
    };
    const out = grid.map((row) => row.map((ch) => colours[ch] || null));
    const on = (x, y) => y >= 0 && y < 16 && x >= 0 && x < 16 && grid[y][x] !== ".";
    for (let y = 0; y < 16; y++) {
      for (let x = 0; x < 16; x++) {
        if (!on(x, y) && (on(x + 1, y) || on(x - 1, y) || on(x, y + 1) || on(x, y - 1))) out[y][x] = OUTLINE;
      }
    }
    return out;
  }

  // Draw at `scale` pixels per figure pixel; mirror to face right.
  function draw(canvas, a, scale = 2, mirror = false) {
    canvas.width = canvas.height = 16 * scale;
    const ctx = canvas.getContext("2d");
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    pixels(a).forEach((row, y) => row.forEach((c, x) => {
      if (!c) return;
      ctx.fillStyle = `rgb(${c[0]},${c[1]},${c[2]})`;
      ctx.fillRect((mirror ? 15 - x : x) * scale, y * scale, scale, scale);
    }));
    return canvas;
  }

  const cache = new Map();
  // An image URL for <img> tags: drawn at 2x and scaled up crisply by CSS.
  function url(a, mirror = false) {
    const key = JSON.stringify(a) + mirror;
    if (!cache.has(key)) cache.set(key, draw(document.createElement("canvas"), a, 2, mirror).toDataURL());
    return cache.get(key);
  }

  return { PARTS, draw, url, pixels };
})();
