"""HTML/CSS/JS templates for the Photo-to-Motion 30fps Canvas video engine.

Kept separate from ``video3d_template.py`` so the pure-code ``editorial`` 3D Studio Motion
engine remains completely isolated and untouched.
"""

from __future__ import annotations

PHOTO_MOTION_HTML = """<!doctype html>
<html>
<head>
  <meta charset="utf-8">
  <style>
    __FONTS__
    * { box-sizing: border-box; margin: 0; padding: 0; }
    html, body {
      width: 100%; height: 100%; overflow: hidden;
      background: #090a0d; color: #f3f4f6;
      font-family: 'InterVar', 'Liberation Sans', 'DejaVu Sans', system-ui, -apple-system, sans-serif;
      -webkit-font-smoothing: antialiased;
    }
    canvas#stage-canvas {
      display: block;
      width: 100vw;
      height: 100vh;
      height: 100dvh;
    }
  </style>
</head>
<body>
  <canvas id="stage-canvas"></canvas>
  <script type="module" src="./host.js"></script>
</body>
</html>
"""

PHOTO_MOTION_JS_TEMPLATE = """const settings = __SETTINGS__;
const scenes = __SCENES__;
const assetManifest = __ASSETS__;
const { width, height, fps, frames } = settings;
const duration = frames / Math.max(1, fps);
const showHud = Boolean(settings.hud);

const canvas = document.getElementById('stage-canvas');
const ctx = canvas.getContext('2d');
const dpr = Math.min(1.5, Math.max(1, window.devicePixelRatio || 1));
canvas.width = Math.round(width * dpr);
canvas.height = Math.round(height * dpr);
canvas.style.width = width + 'px';
canvas.style.height = height + 'px';
ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

const clamp = (x) => Math.max(0, Math.min(1, x));
const lerp = (a, b, t) => a + (b - a) * clamp(t);
const seg = (t, s, d) => clamp((t - s) / Math.max(0.05, d));
const easeOutQuint = (x) => 1 - Math.pow(1 - clamp(x), 5);
const easeInOut = (x) => {
  const t = clamp(x);
  return t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;
};
const easeSpring = (x) => {
  const t = clamp(x);
  if (t === 0 || t === 1) return t;
  return 1 - Math.pow(2, -8.5 * t) * Math.cos(t * Math.PI * 2.0);
};

// Preload all manifest images once so headless Chromium frame 0.0 is never blank.
const imagesById = new Map();
const imagesByKey = new Map();
const orderedImages = [];

function loadOne(entry) {
  return new Promise((resolve) => {
    const img = new Image();
    img.crossOrigin = 'anonymous';
    const done = (ok) => {
      if (ok && img.naturalWidth > 0) {
        if (entry.id) imagesById.set(entry.id, img);
        if (entry.key) imagesByKey.set(entry.key, img);
        orderedImages.push(img);
      }
      resolve();
    };
    img.onload = () => {
      if (typeof img.decode === 'function') {
        img.decode().then(() => done(true)).catch(() => done(true));
      } else {
        done(true);
      }
    };
    img.onerror = () => done(false);
    img.src = entry.url;
  });
}

const assetsReady = Promise.all((Array.isArray(assetManifest) ? assetManifest : []).map(loadOne));

function resolveSceneImage(sc, idx) {
  if (sc && sc.imageAssetId && imagesById.has(sc.imageAssetId)) {
    return imagesById.get(sc.imageAssetId);
  }
  if (sc && sc.imageAssetId && imagesByKey.has(sc.imageAssetId)) {
    return imagesByKey.get(sc.imageAssetId);
  }
  if (orderedImages.length > 0) {
    return orderedImages[idx % orderedImages.length];
  }
  return null;
}

function drawCover(targetCtx, img, dx, dy, dw, dh, scale, panX, panY, rotRad) {
  const iw = img.naturalWidth || 1;
  const ih = img.naturalHeight || 1;
  const imgRatio = iw / ih;
  const boxRatio = dw / Math.max(1, dh);
  let drawW = dw;
  let drawH = dh;
  if (imgRatio > boxRatio) {
    drawH = dh;
    drawW = dh * imgRatio;
  } else {
    drawW = dw;
    drawH = dw / imgRatio;
  }
  targetCtx.save();
  targetCtx.beginPath();
  targetCtx.rect(dx, dy, dw, dh);
  targetCtx.clip();
  targetCtx.translate(dx + dw / 2 + panX, dy + dh / 2 + panY);
  if (rotRad) targetCtx.rotate(rotRad);
  targetCtx.scale(scale, scale);
  targetCtx.drawImage(img, -drawW / 2, -drawH / 2, drawW, drawH);
  targetCtx.restore();
}

function drawRoundedImage(targetCtx, img, x, y, w, h, radius) {
  const iw = img.naturalWidth || 1;
  const ih = img.naturalHeight || 1;
  const imgRatio = iw / ih;
  const boxRatio = w / Math.max(1, h);
  let drawW = w;
  let drawH = h;
  if (imgRatio > boxRatio) {
    drawH = h;
    drawW = h * imgRatio;
  } else {
    drawW = w;
    drawH = w / imgRatio;
  }
  const r = Math.min(radius, w / 2, h / 2);
  targetCtx.save();
  targetCtx.beginPath();
  targetCtx.roundRect(x, y, w, h, r);
  targetCtx.clip();
  targetCtx.drawImage(img, x + (w - drawW) / 2, y + (h - drawH) / 2, drawW, drawH);
  targetCtx.restore();
}

function drawStudioFallback(targetCtx, sc, idx, globalT) {
  const palettes = [
    ['#111827', '#1e293b', '#1d4ed8'],
    ['#0f172a', '#1e1b4b', '#4338ca'],
    ['#0b1120', '#162436', '#0f766e'],
    ['#121218', '#231f2e', '#2563eb'],
  ];
  const pal = palettes[idx % palettes.length];
  const grad = targetCtx.createLinearGradient(0, 0, width, height);
  grad.addColorStop(0, pal[0]);
  grad.addColorStop(0.58, pal[1]);
  grad.addColorStop(1, '#090a0d');
  targetCtx.fillStyle = grad;
  targetCtx.fillRect(0, 0, width, height);

  const glowX = width * (0.5 + 0.14 * Math.sin(globalT * 0.8 + idx));
  const glowY = height * (0.38 + 0.08 * Math.cos(globalT * 0.65 + idx));
  const rad = targetCtx.createRadialGradient(glowX, glowY, 10, glowX, glowY, Math.max(width, height) * 0.62);
  rad.addColorStop(0, 'rgba(59,130,246,0.34)');
  rad.addColorStop(0.5, 'rgba(37,99,235,0.10)');
  rad.addColorStop(1, 'rgba(9,10,13,0)');
  targetCtx.fillStyle = rad;
  targetCtx.fillRect(0, 0, width, height);

  // Subtle architectural grid
  targetCtx.save();
  targetCtx.strokeStyle = 'rgba(255,255,255,0.04)';
  targetCtx.lineWidth = 1;
  const step = 48;
  for (let gx = 0; gx < width; gx += step) {
    targetCtx.beginPath();
    targetCtx.moveTo(gx, 0);
    targetCtx.lineTo(gx, height);
    targetCtx.stroke();
  }
  for (let gy = 0; gy < height; gy += step) {
    targetCtx.beginPath();
    targetCtx.moveTo(0, gy);
    targetCtx.lineTo(width, gy);
    targetCtx.stroke();
  }
  targetCtx.restore();

  // Center placeholder card
  const roleLabel = String((sc && (sc.sceneRole || sc.eyebrow || sc.title)) || ('SCENE ' + (idx + 1))).toUpperCase().slice(0, 26);
  targetCtx.save();
  targetCtx.fillStyle = 'rgba(255,255,255,0.06)';
  targetCtx.strokeStyle = 'rgba(255,255,255,0.14)';
  targetCtx.lineWidth = 1.5;
  const cw = Math.min(width * 0.72, 420);
  const ch = 120;
  const cx = (width - cw) / 2;
  const cy = height * 0.34 - ch / 2;
  targetCtx.beginPath();
  targetCtx.roundRect(cx, cy, cw, ch, 20);
  targetCtx.fill();
  targetCtx.stroke();
  targetCtx.fillStyle = '#e5e7eb';
  targetCtx.font = '700 ' + Math.round(Math.min(width, height) * 0.036) + 'px InterVar, sans-serif';
  targetCtx.textAlign = 'center';
  targetCtx.textBaseline = 'middle';
  targetCtx.fillText(roleLabel, width / 2, cy + ch / 2);
  targetCtx.restore();
}

function wrapLines(targetCtx, text, maxWidth, maxLines) {
  const words = String(text || '').trim().split(/\\s+/).filter(Boolean);
  if (!words.length) return [];
  const lines = [];
  let line = '';
  for (let i = 0; i < words.length; i++) {
    const next = line ? line + ' ' + words[i] : words[i];
    if (targetCtx.measureText(next).width > maxWidth && line) {
      lines.push(line);
      line = words[i];
      if (lines.length === maxLines - 1) {
        const rest = words.slice(i).join(' ');
        line = rest;
        break;
      }
    } else {
      line = next;
    }
  }
  if (line) lines.push(line);
  if (lines.length > maxLines) lines.length = maxLines;
  const last = lines[lines.length - 1];
  if (last && targetCtx.measureText(last).width > maxWidth) {
    let trimmed = last;
    while (trimmed.length > 3 && targetCtx.measureText(trimmed + '…').width > maxWidth) {
      trimmed = trimmed.slice(0, -1);
    }
    lines[lines.length - 1] = trimmed + '…';
  }
  return lines;
}

function drawSceneVisual(targetCtx, sc, idx, localT, sceneDur, globalT) {
  const ratio = clamp(localT / Math.max(0.25, sceneDur));
  const e = easeInOut(ratio);
  const motion = String((sc && sc.cameraMotion) || 'push').toLowerCase();
  const img = resolveSceneImage(sc, idx);

  targetCtx.fillStyle = '#090a0d';
  targetCtx.fillRect(0, 0, width, height);

  if (!img) {
    drawStudioFallback(targetCtx, sc, idx, globalT);
    return;
  }

  if (motion === 'parallax') {
    // Blurred atmospheric background moving opposite to foreground card.
    targetCtx.save();
    targetCtx.filter = 'blur(18px) brightness(0.42) saturate(1.15)';
    drawCover(targetCtx, img, -24, -24, width + 48, height + 48, 1.16, lerp(16, -16, e), lerp(-8, 10, e), 0);
    targetCtx.restore();

    const vig = targetCtx.createRadialGradient(width / 2, height * 0.44, Math.min(width, height) * 0.16, width / 2, height * 0.48, Math.max(width, height) * 0.78);
    vig.addColorStop(0, 'rgba(9,10,13,0.05)');
    vig.addColorStop(1, 'rgba(9,10,13,0.58)');
    targetCtx.fillStyle = vig;
    targetCtx.fillRect(0, 0, width, height);

    const cardScale = lerp(0.95, 1.03, e);
    const padX = width * 0.085;
    const cardW = (width - padX * 2) * cardScale;
    const maxCardH = height * (height > width ? 0.56 : 0.68);
    const imgAspect = (img.naturalWidth || 1) / (img.naturalHeight || 1);
    let boxW = cardW;
    let boxH = boxW / Math.max(0.45, Math.min(2.2, imgAspect));
    if (boxH > maxCardH) {
      boxH = maxCardH;
      boxW = boxH * Math.max(0.45, Math.min(2.2, imgAspect));
    }
    const bx = (width - boxW) / 2 + lerp(-14, 14, e);
    const by = (height * (height > width ? 0.40 : 0.46)) - boxH / 2 + Math.sin(globalT * 1.4 + idx) * 6;
    const radius = Math.round(Math.min(width, height) * 0.036);

    targetCtx.save();
    targetCtx.shadowColor = 'rgba(0,0,0,0.52)';
    targetCtx.shadowBlur = 42;
    targetCtx.shadowOffsetY = 20;
    targetCtx.fillStyle = '#111318';
    targetCtx.beginPath();
    targetCtx.roundRect(bx, by, boxW, boxH, radius);
    targetCtx.fill();
    targetCtx.restore();

    drawRoundedImage(targetCtx, img, bx, by, boxW, boxH, radius);

    // Subtle specular rim highlight
    targetCtx.save();
    targetCtx.strokeStyle = 'rgba(255,255,255,0.22)';
    targetCtx.lineWidth = 1.5;
    targetCtx.beginPath();
    targetCtx.roundRect(bx, by, boxW, boxH, radius);
    targetCtx.stroke();
    targetCtx.restore();
    return;
  }

  let scale = 1.0;
  let panX = 0;
  let panY = 0;
  let rotRad = 0;
  if (motion === 'orbit') {
    scale = 1.11 + 0.02 * Math.sin(globalT * 0.9);
    panX = lerp(-width * 0.036, width * 0.036, e);
    panY = Math.sin(ratio * Math.PI) * height * -0.014;
    rotRad = lerp(-0.022, 0.022, e);
  } else if (motion === 'handheld') {
    scale = 1.09 + 0.016 * Math.sin(globalT * 1.15);
    panX = Math.sin(globalT * 1.6 + idx * 1.7) * width * 0.014 + Math.cos(globalT * 0.95) * width * 0.008;
    panY = Math.cos(globalT * 1.1 + idx) * height * 0.012 + Math.sin(globalT * 1.9) * height * 0.005;
    rotRad = Math.sin(globalT * 1.35 + idx) * 0.011;
  } else {
    // Default smooth push-in dolly (starts at 1.04 so panY never leaves a dark edge gap)
    scale = lerp(1.04, 1.15, e);
    panY = lerp(height * 0.015, -height * 0.015, e);
  }
  drawCover(targetCtx, img, 0, 0, width, height, scale, panX, panY, rotRad);
}

function drawOverlays(targetCtx, sc, idx, localT, sceneDur) {
  const isPortrait = height > width;
  const minDim = Math.min(width, height);
  const padX = Math.round(width * 0.065);

  // Top & bottom scrims for crisp readability
  const topGrad = targetCtx.createLinearGradient(0, 0, 0, height * 0.22);
  topGrad.addColorStop(0, 'rgba(9,10,13,0.52)');
  topGrad.addColorStop(1, 'rgba(9,10,13,0)');
  targetCtx.fillStyle = topGrad;
  targetCtx.fillRect(0, 0, width, height * 0.22);

  const botStart = height * (isPortrait ? 0.44 : 0.48);
  const botGrad = targetCtx.createLinearGradient(0, botStart, 0, height);
  botGrad.addColorStop(0, 'rgba(9,10,13,0)');
  botGrad.addColorStop(0.55, 'rgba(9,10,13,0.56)');
  botGrad.addColorStop(1, 'rgba(9,10,13,0.88)');
  targetCtx.fillStyle = botGrad;
  targetCtx.fillRect(0, botStart, width, height - botStart);

  const isLast = idx === scenes.length - 1;
  // Gentle entrance (first frame crisp at t=0 for scene 0; last scene stays crisp for CTA readability)
  const enter = idx === 0 ? 1 : easeOutQuint(seg(localT, 0, 0.34));
  const exit = isLast || localT <= sceneDur - 0.22 ? 1 : clamp((sceneDur - localT) / 0.22);
  const alpha = Math.min(enter, exit);

  // Subtle eyebrow pill when HUD is enabled
  if (showHud) {
    const tag = String((sc && (sc.sceneRole || sc.eyebrow || sc.title)) || ('PHÂN CẢNH ' + (idx + 1))).trim().toUpperCase().slice(0, 28);
    if (tag) {
      targetCtx.save();
      targetCtx.globalAlpha = 0.92 * alpha;
      const fs = Math.round(Math.max(13, minDim * 0.022));
      targetCtx.font = '700 ' + fs + 'px InterVar, sans-serif';
      const tw = targetCtx.measureText(tag).width;
      const pw = tw + 24;
      const ph = fs + 16;
      const px = padX;
      const py = Math.round(height * (isPortrait ? 0.095 : 0.06));
      targetCtx.fillStyle = 'rgba(17,19,24,0.68)';
      targetCtx.strokeStyle = 'rgba(255,255,255,0.22)';
      targetCtx.lineWidth = 1;
      targetCtx.beginPath();
      targetCtx.roundRect(px, py, pw, ph, ph / 2);
      targetCtx.fill();
      targetCtx.stroke();
      targetCtx.fillStyle = '#f3f4f6';
      targetCtx.textBaseline = 'middle';
      targetCtx.fillText(tag, px + 12, py + ph / 2 + 0.5);
      targetCtx.restore();
    }
  }

  // Keep caption & CTA strictly inside TikTok / Reels / Shorts safe zone
  const bottomSafe = Math.round(height * (isPortrait ? 0.225 : 0.085));
  const ctaText = String((sc && sc.ctaText) || '').trim();
  const captionText = String((sc && sc.caption) || '').trim();
  let cursorY = height - bottomSafe;

  if (ctaText) {
    const ctaEnter = idx === 0 ? easeSpring(seg(localT, 0.06, 0.48)) : easeSpring(seg(localT, 0.1, 0.48));
    const fs = Math.round(Math.max(15, minDim * 0.028));
    targetCtx.save();
    targetCtx.globalAlpha = alpha * clamp(ctaEnter * 1.4);
    targetCtx.font = '700 ' + fs + 'px InterVar, sans-serif';
    const tw = Math.min(width - padX * 2 - 36, targetCtx.measureText(ctaText).width);
    const pw = tw + 34;
    const ph = fs + 20;
    const py = cursorY - ph + (1 - ctaEnter) * 14;
    const px = padX;
    targetCtx.fillStyle = '#2563eb';
    targetCtx.beginPath();
    targetCtx.roundRect(px, py, pw, ph, 12);
    targetCtx.fill();
    targetCtx.strokeStyle = 'rgba(255,255,255,0.28)';
    targetCtx.lineWidth = 1;
    targetCtx.stroke();
    targetCtx.fillStyle = '#ffffff';
    targetCtx.textBaseline = 'middle';
    targetCtx.fillText(ctaText, px + 17, py + ph / 2 + 0.5, tw);
    targetCtx.restore();
    cursorY = py - 14;
  }

  if (captionText) {
    const fs = Math.round(Math.max(24, minDim * (isPortrait ? 0.056 : 0.048)));
    const maxTextW = width - padX * 2 - (isPortrait ? 52 : 0);
    targetCtx.save();
    targetCtx.globalAlpha = alpha;
    targetCtx.font = '800 ' + fs + 'px InterVar, sans-serif';
    const lines = wrapLines(targetCtx, captionText, maxTextW, 3);
    const lh = Math.round(fs * 1.18);
    const shiftY = (1 - enter) * 18;
    const startY = cursorY - lines.length * lh + shiftY;
    targetCtx.textBaseline = 'top';
    targetCtx.shadowColor = 'rgba(0,0,0,0.65)';
    targetCtx.shadowBlur = 14;
    targetCtx.shadowOffsetY = 3;
    targetCtx.fillStyle = '#ffffff';
    for (let i = 0; i < lines.length; i++) {
      targetCtx.fillText(lines[i], padX, startY + i * lh);
    }
    targetCtx.restore();
  }
}

// Offscreen buffer only used during short 0.32s scene transitions.
const offscreen = document.createElement('canvas');
offscreen.width = canvas.width;
offscreen.height = canvas.height;
const offCtx = offscreen.getContext('2d');
offCtx.setTransform(dpr, 0, 0, dpr, 0, 0);

let time = 0;
let playing = false;
let rafId = 0;
let lastNow = 0;
let lastSceneIdx = 0;

function renderFrame(t) {
  time = Math.max(0, Math.min(duration, Number(t) || 0));
  if (!Array.isArray(scenes) || !scenes.length) {
    drawStudioFallback(ctx, null, 0, time);
    return;
  }
  let idx = 0;
  for (let i = 0; i < scenes.length; i++) {
    if (time >= (Number(scenes[i].start) || 0)) idx = i;
  }
  const sc = scenes[idx];
  const sStart = Number(sc.start) || 0;
  const sEnd = Math.max(sStart + 0.25, Number(sc.end) || duration);
  const sceneDur = Math.max(0.25, sEnd - sStart);
  const localT = Math.max(0, time - sStart);
  const transDur = 0.32;
  const trans = String(sc.transition || 'fade').toLowerCase();

  ctx.clearRect(0, 0, width, height);
  if (idx > 0 && localT < transDur && trans !== 'cut') {
    const prev = scenes[idx - 1];
    const pStart = Number(prev.start) || 0;
    const pEnd = Math.max(pStart + 0.25, Number(prev.end) || sStart);
    const pDur = Math.max(0.25, pEnd - pStart);
    const p = easeOutQuint(localT / transDur);

    drawSceneVisual(ctx, prev, idx - 1, pDur, pDur, time);

    offCtx.clearRect(0, 0, width, height);
    drawSceneVisual(offCtx, sc, idx, localT, sceneDur, time);

    ctx.save();
    if (trans === 'slide') {
      ctx.globalAlpha = 1;
      const dx = (1 - p) * width;
      ctx.drawImage(offscreen, 0, 0, offscreen.width, offscreen.height, dx, 0, width, height);
    } else if (trans === 'zoom') {
      ctx.globalAlpha = p;
      const s = lerp(1.12, 1.0, p);
      ctx.translate(width / 2, height / 2);
      ctx.scale(s, s);
      ctx.drawImage(offscreen, 0, 0, offscreen.width, offscreen.height, -width / 2, -height / 2, width, height);
    } else {
      ctx.globalAlpha = p;
      ctx.drawImage(offscreen, 0, 0, offscreen.width, offscreen.height, 0, 0, width, height);
    }
    ctx.restore();
  } else {
    drawSceneVisual(ctx, sc, idx, localT, sceneDur, time);
  }

  drawOverlays(ctx, sc, idx, localT, sceneDur);
  lastSceneIdx = idx;
}

async function seek(t) {
  await assetsReady;
  renderFrame(t);
}

function stopLoop() {
  playing = false;
  if (rafId) {
    cancelAnimationFrame(rafId);
    rafId = 0;
  }
}

let lastPosted = 0;
function tick(now) {
  rafId = 0;
  if (!playing || document.hidden) return;
  const dt = (now - lastNow) / 1000;
  const next = (time + Math.max(0, dt)) % Math.max(0.001, duration);
  renderFrame(next);
  if (window.parent && window.parent !== window && now - lastPosted > 50) {
    lastPosted = now;
    window.parent.postMessage({ type: 'video3d:time', time }, '*');
  }
  lastNow = now;
  rafId = requestAnimationFrame(tick);
}

function startLoop() {
  if (playing) return;
  playing = true;
  lastNow = performance.now();
  assetsReady.then(() => {
    if (playing && !document.hidden && !rafId) {
      lastNow = performance.now();
      rafId = requestAnimationFrame(tick);
    }
  });
}

window.reconstruction = {
  pause() { stopLoop(); },
  play() { startLoop(); },
  seek,
  getCameraState() {
    return { position: [0, 0, 5], quaternion: [0, 0, 0, 1], fov: 44 };
  },
  getMeta() {
    return { width, height, fps, frames, duration, time, playing, sceneIndex: lastSceneIdx };
  },
};

window.addEventListener('message', (event) => {
  const msg = event.data;
  if (!msg || typeof msg !== 'object') return;
  if (msg.type === 'seek') { stopLoop(); void seek(msg.time); }
  else if (msg.type === 'play') { startLoop(); }
  else if (msg.type === 'pause') { stopLoop(); }
});

document.addEventListener('visibilitychange', () => {
  if (document.hidden && rafId) {
    cancelAnimationFrame(rafId);
    rafId = 0;
  } else if (!document.hidden && playing && !rafId) {
    lastNow = performance.now();
    rafId = requestAnimationFrame(tick);
  }
});

void seek(0);
"""
