/* Canvas 2D visual engine for Season Review ("Wrapped") V2:
   - 6 art-directed animated visual worlds (midnight, eras, gold, crimson, pitch, holo, club)
   - Brushed metallic crime-dossier scratch-off foil
   - Upgraded high-DPI 9:16 & 1:1 PNG poster studio
   All top-level identifiers are prefixed with review / REVIEW_. */

const REVIEW_WORLD_BG = {
  midnight: '#060d1c',
  cobalt: '#0d2bb8',
  paper: '#f5f0e6',
  teal: '#05232b',
  eras: '#04141e',
  gold: '#120e04',
  crimson: '#1e050b',
  pitch: '#041e15',
  holo: '#180830',
  cardyellow: '#facc15',
  club: '#070b14',
};

function reviewCreateBackdrop(canvas, { accent = '#1f5eff', world = 'midnight', reducedMotion = false } = {}) {
  const ctx = canvas.getContext('2d');
  let raf = null;
  let destroyed = false;
  let t = 0;
  let activeWorld = world;
  let curAccent = reviewHexToRgb(accent);
  let tgtAccent = { ...curAccent };
  let curBg = reviewHexToRgb(REVIEW_WORLD_BG[world] || REVIEW_WORLD_BG.midnight);
  let tgtBg = { ...curBg };

  const particles = Array.from({ length: 34 }, (_, i) => ({
    x: ((i * 73) % 100) / 100,
    y: ((i * 41) % 100) / 100,
    r: 1.0 + (i % 3) * 0.75,
    vy: 0.00016 + (i % 5) * 0.00008,
    alpha: 0.14 + (i % 4) * 0.09,
  }));

  const confetti = [];

  function resize() {
    if (!canvas.parentElement) return;
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const w = Math.max(1, canvas.parentElement.clientWidth);
    const h = Math.max(1, canvas.parentElement.clientHeight);
    canvas.width = Math.round(w * dpr);
    canvas.height = Math.round(h * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    if (reducedMotion) drawFrame();
  }

  function drawFrame() {
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const w = canvas.width / dpr;
    const h = canvas.height / dpr;
    if (w <= 0 || h <= 0) return;

    const lerp = reducedMotion ? 1 : 0.07;
    curAccent.r += (tgtAccent.r - curAccent.r) * lerp;
    curAccent.g += (tgtAccent.g - curAccent.g) * lerp;
    curAccent.b += (tgtAccent.b - curAccent.b) * lerp;
    curBg.r += (tgtBg.r - curBg.r) * lerp;
    curBg.g += (tgtBg.g - curBg.g) * lerp;
    curBg.b += (tgtBg.b - curBg.b) * lerp;

    const ar = Math.round(curAccent.r);
    const ag = Math.round(curAccent.g);
    const ab = Math.round(curAccent.b);
    const br = Math.round(curBg.r);
    const bg = Math.round(curBg.g);
    const bb = Math.round(curBg.b);

    ctx.fillStyle = `rgb(${br}, ${bg}, ${bb})`;
    ctx.fillRect(0, 0, w, h);

    // Primary volumetric glow
    const isLight = activeWorld === 'paper' || activeWorld === 'cardyellow';
    const g1 = ctx.createRadialGradient(w * 0.2, h * 0.15, 10, w * 0.2, h * 0.15, Math.max(w, h) * 0.8);
    g1.addColorStop(0, `rgba(${ar}, ${ag}, ${ab}, ${isLight ? 0.14 : 0.36})`);
    g1.addColorStop(0.55, `rgba(${ar}, ${ag}, ${ab}, ${isLight ? 0.04 : 0.09})`);
    g1.addColorStop(1, 'rgba(0, 0, 0, 0)');
    ctx.fillStyle = g1;
    ctx.fillRect(0, 0, w, h);

    const g2 = ctx.createRadialGradient(w * 0.85, h * 0.88, 10, w * 0.85, h * 0.88, Math.max(w, h) * 0.65);
    g2.addColorStop(0, `rgba(${ar}, ${ag}, ${ab}, ${isLight ? 0.1 : 0.24})`);
    g2.addColorStop(1, 'rgba(0, 0, 0, 0)');
    ctx.fillStyle = g2;
    ctx.fillRect(0, 0, w, h);

    // World-specific bespoke background art
    ctx.save();
    if (activeWorld === 'gold') {
      // Rotating volumetric golden sunburst rays
      const cx = w * 0.5;
      const cy = h * 0.34;
      const maxR = Math.max(w, h) * 0.9;
      ctx.translate(cx, cy);
      ctx.rotate(t * 0.08);
      for (let i = 0; i < 12; i += 1) {
        const a0 = (i / 12) * Math.PI * 2;
        const a1 = a0 + 0.13;
        ctx.beginPath();
        ctx.moveTo(0, 0);
        ctx.arc(0, 0, maxR, a0, a1);
        ctx.closePath();
        const rayG = ctx.createRadialGradient(0, 0, 12, 0, 0, maxR);
        rayG.addColorStop(0, 'rgba(245, 197, 24, 0.20)');
        rayG.addColorStop(0.6, 'rgba(245, 197, 24, 0.04)');
        rayG.addColorStop(1, 'rgba(245, 197, 24, 0)');
        ctx.fillStyle = rayG;
        ctx.fill();
      }
    } else if (activeWorld === 'crimson') {
      // Noir dossier diagonal tactical lines
      ctx.strokeStyle = `rgba(${ar}, ${ag}, ${ab}, 0.11)`;
      ctx.lineWidth = 1;
      const step = 36;
      const shift = (t * 14) % step;
      for (let x = -h; x < w + h; x += step) {
        ctx.beginPath();
        ctx.moveTo(x + shift, 0);
        ctx.lineTo(x + shift - h * 0.45, h);
        ctx.stroke();
      }
    } else if (activeWorld === 'pitch') {
      // Glowing football pitch geometry
      ctx.strokeStyle = 'rgba(16, 185, 129, 0.16)';
      ctx.lineWidth = 1.4;
      const pad = 26;
      ctx.strokeRect(pad, pad, w - pad * 2, h - pad * 2);
      ctx.beginPath();
      ctx.moveTo(pad, h * 0.5);
      ctx.lineTo(w - pad, h * 0.5);
      ctx.stroke();
      ctx.beginPath();
      ctx.arc(w * 0.5, h * 0.5, Math.min(w, h) * 0.16, 0, Math.PI * 2);
      ctx.stroke();
      ctx.strokeRect(w * 0.25, pad, w * 0.5, h * 0.12);
      ctx.strokeRect(w * 0.25, h - pad - h * 0.12, w * 0.5, h * 0.12);
    } else if (activeWorld === 'holo') {
      // Drifting iridescent aurora blobs
      const blobs = [
        [0.25 + Math.sin(t * 0.4) * 0.12, 0.28 + Math.cos(t * 0.3) * 0.08, 'rgba(168, 85, 247, 0.22)'],
        [0.75 + Math.cos(t * 0.35) * 0.1, 0.65 + Math.sin(t * 0.45) * 0.09, 'rgba(34, 211, 238, 0.18)'],
        [0.5 + Math.sin(t * 0.25) * 0.14, 0.48, 'rgba(250, 204, 21, 0.12)'],
      ];
      for (const [bx, by, col] of blobs) {
        const bgGrad = ctx.createRadialGradient(w * bx, h * by, 8, w * bx, h * by, Math.max(w, h) * 0.42);
        bgGrad.addColorStop(0, col);
        bgGrad.addColorStop(1, 'rgba(0,0,0,0)');
        ctx.fillStyle = bgGrad;
        ctx.fillRect(0, 0, w, h);
      }
    } else if (activeWorld === 'club') {
      // Dual angled stadium floodlight beams
      for (const side of [0, 1]) {
        const ox = side === 0 ? -w * 0.05 : w * 1.05;
        const sweep = Math.sin(t * 0.5 + side * 2) * w * 0.08;
        ctx.beginPath();
        ctx.moveTo(ox, -10);
        ctx.lineTo(w * (side === 0 ? 0.38 : 0.62) + sweep, h * 1.05);
        ctx.lineTo(w * (side === 0 ? 0.68 : 0.32) + sweep, h * 1.05);
        ctx.closePath();
        const beam = ctx.createLinearGradient(ox, 0, w * 0.5, h);
        beam.addColorStop(0, `rgba(${ar}, ${ag}, ${ab}, 0.24)`);
        beam.addColorStop(0.75, `rgba(${ar}, ${ag}, ${ab}, 0.04)`);
        beam.addColorStop(1, 'rgba(0,0,0,0)');
        ctx.fillStyle = beam;
        ctx.fill();
      }
    }

    // Signature topographic contour lines
    const contourAlpha = (activeWorld === 'midnight' || activeWorld === 'cobalt' || activeWorld === 'teal' || activeWorld === 'paper' || activeWorld === 'cardyellow' || activeWorld === 'club') ? 0.18 : 0.08;
    for (let k = 0; k < 8; k += 1) {
      const baseY = h * (0.1 + k * 0.115);
      const amp = 14 + (k % 3) * 8;
      const phase = t * (0.42 + k * 0.06) + k * 1.1;
      ctx.beginPath();
      for (let x = -16; x <= w + 16; x += 24) {
        const nx = x / Math.max(1, w);
        const y = baseY
          + Math.sin(nx * 5.0 + phase) * amp
          + Math.cos(nx * 8.6 - phase * 0.6) * (amp * 0.42);
        if (x === -16) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
      }
      ctx.strokeStyle = isLight
        ? `rgba(12, 18, 32, ${k % 2 === 0 ? 0.11 : 0.06})`
        : (k % 2 === 0 ? `rgba(${ar}, ${ag}, ${ab}, ${contourAlpha})` : `rgba(242, 245, 251, ${contourAlpha * 0.4})`);
      ctx.lineWidth = k === 3 ? 1.5 : 1;
      ctx.stroke();
    }
    ctx.restore();

    // Ambient dust particles
    for (const p of particles) {
      if (!reducedMotion) {
        p.y -= p.vy;
        if (p.y < -0.02) p.y = 1.02;
      }
      ctx.fillStyle = `rgba(242, 245, 251, ${p.alpha})`;
      ctx.beginPath();
      ctx.arc(p.x * w, p.y * h, p.r, 0, Math.PI * 2);
      ctx.fill();
    }

    // Confetti ribbons
    for (let i = confetti.length - 1; i >= 0; i -= 1) {
      const c = confetti[i];
      c.x += c.vx;
      c.y += c.vy;
      c.vy += 0.18;
      c.vx *= 0.992;
      c.rot += c.vrot;
      c.life -= 0.013;
      if (c.life <= 0) {
        confetti.splice(i, 1);
        continue;
      }
      ctx.save();
      ctx.globalAlpha = Math.max(0, Math.min(1, c.life));
      ctx.translate(c.x, c.y);
      ctx.rotate(c.rot);
      ctx.fillStyle = c.color;
      ctx.fillRect(-c.w / 2, -c.h / 2, c.w, c.h);
      ctx.restore();
    }
  }

  function loop() {
    if (destroyed) return;
    t += 0.016;
    drawFrame();
    raf = requestAnimationFrame(loop);
  }

  resize();
  if (!reducedMotion) loop();

  return {
    setWorld(nextWorld, nextAccent) {
      activeWorld = nextWorld || 'midnight';
      tgtBg = reviewHexToRgb(REVIEW_WORLD_BG[activeWorld] || REVIEW_WORLD_BG.midnight);
      if (nextAccent) tgtAccent = reviewHexToRgb(nextAccent);
      if (reducedMotion) {
        curBg = { ...tgtBg };
        curAccent = { ...tgtAccent };
        drawFrame();
      }
    },
    setAccent(hex) {
      tgtAccent = reviewHexToRgb(hex);
      if (reducedMotion) {
        curAccent = { ...tgtAccent };
        drawFrame();
      }
    },
    burstConfetti(colors = ['#f5c518', '#1f5eff', '#22d3ee', '#ffffff']) {
      if (reducedMotion) return;
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      const w = canvas.width / dpr;
      const h = canvas.height / dpr;
      for (let i = 0; i < 76; i += 1) {
        const angle = -Math.PI / 2 + (Math.random() - 0.5) * 2.1;
        const speed = 4.2 + Math.random() * 7.5;
        confetti.push({
          x: w * 0.5 + (Math.random() - 0.5) * 70,
          y: h * 0.4,
          vx: Math.cos(angle) * speed,
          vy: Math.sin(angle) * speed - 2.2,
          w: 6 + Math.random() * 6,
          h: 3 + Math.random() * 4,
          rot: Math.random() * Math.PI * 2,
          vrot: (Math.random() - 0.5) * 0.28,
          color: colors[i % colors.length],
          life: 1.25,
        });
      }
    },
    resize,
    destroy() {
      destroyed = true;
      if (raf) cancelAnimationFrame(raf);
    },
  };
}

function reviewAttachScratchCanvas(container, { label = 'Skrap for å avsløre', onReveal = () => {} } = {}) {
  const canvas = document.createElement('canvas');
  canvas.className = 'review-scratch__canvas';
  container.appendChild(canvas);

  const ctx = canvas.getContext('2d');
  const cols = 16;
  const rows = 8;
  const cleared = new Uint8Array(cols * rows);
  let clearedCount = 0;
  let revealed = false;
  let drawing = false;

  function initFoil() {
    const rect = container.getBoundingClientRect();
    const w = Math.max(220, Math.round(rect.width || 300));
    const h = Math.max(106, Math.round(rect.height || 116));
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    canvas.width = w * dpr;
    canvas.height = h * dpr;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

    // Brushed metallic crimson-slate dossier foil
    const grad = ctx.createLinearGradient(0, 0, w, h);
    grad.addColorStop(0, '#27141c');
    grad.addColorStop(0.45, '#3b1c28');
    grad.addColorStop(0.55, '#4c2635');
    grad.addColorStop(1, '#231119');
    ctx.fillStyle = grad;
    ctx.fillRect(0, 0, w, h);

    // Diagonal hazard trim
    ctx.strokeStyle = 'rgba(255, 59, 70, 0.24)';
    ctx.lineWidth = 6;
    for (let x = -h; x < w + h; x += 26) {
      ctx.beginPath();
      ctx.moveTo(x, 0);
      ctx.lineTo(x + h, h);
      ctx.stroke();
    }

    ctx.fillStyle = '#f8fafc';
    ctx.font = '800 14px Archivo, system-ui, sans-serif';
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.fillText(label.toUpperCase(), w / 2, h / 2);
  }

  function revealAll() {
    if (revealed) return;
    revealed = true;
    canvas.classList.add('is-revealed');
    onReveal();
  }

  function scratchAt(clientX, clientY) {
    if (revealed) return;
    const rect = canvas.getBoundingClientRect();
    const x = clientX - rect.left;
    const y = clientY - rect.top;
    ctx.save();
    ctx.globalCompositeOperation = 'destination-out';
    ctx.beginPath();
    ctx.arc(x, y, 20, 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();

    const cx = Math.max(0, Math.min(cols - 1, Math.floor((x / rect.width) * cols)));
    const cy = Math.max(0, Math.min(rows - 1, Math.floor((y / rect.height) * rows)));
    for (let dy = -1; dy <= 1; dy += 1) {
      for (let dx = -1; dx <= 1; dx += 1) {
        const nx = cx + dx;
        const ny = cy + dy;
        if (nx >= 0 && nx < cols && ny >= 0 && ny < rows) {
          const idx = ny * cols + nx;
          if (!cleared[idx]) {
            cleared[idx] = 1;
            clearedCount += 1;
          }
        }
      }
    }
    if (clearedCount / (cols * rows) >= 0.62) revealAll();
  }

  canvas.addEventListener('pointerdown', (e) => {
    e.stopPropagation();
    drawing = true;
    canvas.setPointerCapture?.(e.pointerId);
    scratchAt(e.clientX, e.clientY);
  });
  canvas.addEventListener('pointermove', (e) => {
    if (!drawing) return;
    e.stopPropagation();
    scratchAt(e.clientX, e.clientY);
  });
  const stop = (e) => {
    if (drawing) e.stopPropagation();
    drawing = false;
  };
  canvas.addEventListener('pointerup', stop);
  canvas.addEventListener('pointercancel', stop);

  requestAnimationFrame(initFoil);
  return { revealAll };
}

function reviewLoadPosterImage(src) {
  return new Promise((resolve) => {
    const img = new Image();
    img.crossOrigin = 'anonymous';
    img.onload = () => resolve(img);
    img.onerror = () => resolve(null);
    img.src = src;
  });
}

async function reviewLoadCrest(teamId) {
  if (!teamId) return null;
  const hi = await reviewLoadPosterImage(`/logos/share/${teamId}.png`);
  if (hi) return hi;
  return reviewLoadPosterImage(`/logos/${teamId}.webp`);
}

function reviewDrawRoundRect(ctx, x, y, w, h, r) {
  ctx.beginPath();
  ctx.moveTo(x + r, y);
  ctx.arcTo(x + w, y, x + w, y + h, r);
  ctx.arcTo(x + w, y + h, x, y + h, r);
  ctx.arcTo(x, y + h, x, y, r);
  ctx.arcTo(x, y, x + w, y, r);
  ctx.closePath();
}

function reviewFitText(ctx, text, maxW, maxPx, minPx, weight = 800) {
  const str = String(text ?? '');
  let px = maxPx;
  while (px > minPx) {
    ctx.font = `${weight} ${px}px Archivo, system-ui, sans-serif`;
    if (ctx.measureText(str).width <= maxW) break;
    px -= 1;
  }
  ctx.font = `${weight} ${px}px Archivo, system-ui, sans-serif`;
  return str;
}

async function reviewRenderPosterBlob({ mode = 'league', leagueData, clubData = null, theme = 'navy', format = 'story', variant = 'summary', labels = {} }) {
  const w = 1080;
  const h = format === 'square' ? 1080 : 1920;
  const canvas = document.createElement('canvas');
  canvas.width = w;
  canvas.height = h;
  const ctx = canvas.getContext('2d');

  const clubHex = clubData ? reviewAccentColor(clubData.team_id) : (leagueData?.champion ? reviewAccentColor(leagueData.champion.team_id) : '#1f5eff');
  const palettes = {
    navy: { bg: '#060d1c', card: 'rgba(15, 25, 44, 0.88)', border: 'rgba(255, 255, 255, 0.14)', ink: '#f2f5fb', muted: '#9aa8c2', accent: '#1f5eff', gold: '#f5c518' },
    club: { bg: '#070b14', card: 'rgba(14, 21, 35, 0.88)', border: 'rgba(255, 255, 255, 0.16)', ink: '#f2f5fb', muted: '#a4b1c8', accent: clubHex, gold: clubHex },
    gold: { bg: '#0f0c05', card: 'rgba(28, 22, 12, 0.90)', border: 'rgba(245, 197, 24, 0.30)', ink: '#fdfaf0', muted: '#c8bc96', accent: '#f5c518', gold: '#f5c518' },
    light: { bg: '#f2f4f7', card: 'rgba(255, 255, 255, 0.95)', border: 'rgba(15, 24, 40, 0.12)', ink: '#0f1828', muted: '#556074', accent: '#1f5eff', gold: '#c98a00' },
  };
  const pal = palettes[theme] || palettes.navy;
  const ac = reviewHexToRgb(pal.accent);
  const isStory = format === 'story';

  ctx.fillStyle = pal.bg;
  ctx.fillRect(0, 0, w, h);

  // Volumetric glow + giant 2026 watermark
  const glow = ctx.createRadialGradient(w * 0.5, h * 0.24, 20, w * 0.5, h * 0.24, h * 0.62);
  glow.addColorStop(0, `rgba(${ac.r}, ${ac.g}, ${ac.b}, ${theme === 'light' ? 0.16 : 0.36})`);
  glow.addColorStop(1, 'rgba(0,0,0,0)');
  ctx.fillStyle = glow;
  ctx.fillRect(0, 0, w, h);

  ctx.save();
  ctx.fillStyle = `rgba(${ac.r}, ${ac.g}, ${ac.b}, ${theme === 'light' ? 0.06 : 0.08})`;
  ctx.font = `800 ${isStory ? 340 : 240}px Archivo, system-ui, sans-serif`;
  ctx.textAlign = 'center';
  ctx.fillText('2026', w / 2, isStory ? 390 : 270);

  // Topographic contour lines
  for (let k = 0; k < 8; k += 1) {
    const baseY = h * (0.1 + k * 0.115);
    ctx.beginPath();
    for (let x = 0; x <= w; x += 24) {
      const y = baseY + Math.sin(x * 0.006 + k * 1.3) * 26 + Math.cos(x * 0.011 - k) * 12;
      if (x === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    }
    ctx.strokeStyle = `rgba(${ac.r}, ${ac.g}, ${ac.b}, ${theme === 'light' ? 0.14 : 0.20})`;
    ctx.lineWidth = 2;
    ctx.stroke();
  }
  ctx.restore();

  const pad = 76;
  ctx.fillStyle = pal.muted;
  ctx.font = '700 26px Archivo, system-ui, sans-serif';
  ctx.textAlign = 'left';
  ctx.fillText('ELITETRACKER', pad, pad + 24);
  ctx.textAlign = 'right';
  ctx.fillStyle = pal.accent;
  ctx.fillText(`${leagueData?.meta?.name || ''} 2026`.toUpperCase(), w - pad, pad + 24);

  // Medallion: Club crest in Club mode OR Champion variant; neutral 3x3 Division Emblem otherwise
  const showCrestTeamId = mode === 'club' && clubData
    ? clubData.team_id
    : ((variant === 'champion' || variant === 'radar') && leagueData?.champion ? leagueData.champion.team_id : null);
  const crestSize = isStory ? 196 : 128;
  const crestY = isStory ? 186 : 124;
  const divColor = leagueData?.meta?.slug === 'obosligaen' ? '#0a874d' : '#1f5eff';
  ctx.save();
  ctx.beginPath();
  ctx.arc(w / 2, crestY + crestSize / 2, crestSize * 0.62, 0, Math.PI * 2);
  ctx.fillStyle = showCrestTeamId ? `rgba(${ac.r}, ${ac.g}, ${ac.b}, 0.16)` : (theme === 'light' ? 'rgba(15, 24, 40, 0.08)' : 'rgba(15, 25, 48, 0.85)');
  ctx.fill();
  ctx.strokeStyle = showCrestTeamId ? `rgba(${ac.r}, ${ac.g}, ${ac.b}, 0.55)` : divColor;
  ctx.lineWidth = 4;
  ctx.stroke();
  ctx.restore();

  if (showCrestTeamId) {
    const crest = await reviewLoadCrest(showCrestTeamId);
    if (crest) ctx.drawImage(crest, (w - crestSize) / 2, crestY, crestSize, crestSize);
  } else {
    const cell = Math.round(crestSize * 0.19);
    const gapM = Math.round(cell * 0.34);
    const gridW = cell * 3 + gapM * 2;
    const ox = Math.round((w - gridW) / 2);
    const oy = Math.round(crestY + (crestSize - gridW) / 2);
    const alphas = [
      [1.0, 0.4, 0.14],
      [0.4, 1.0, 0.4],
      [0.14, 0.4, 1.0],
    ];
    for (let r = 0; r < 3; r += 1) {
      for (let c = 0; c < 3; c += 1) {
        const x = ox + c * (cell + gapM);
        const y = oy + r * (cell + gapM);
        reviewDrawRoundRect(ctx, x, y, cell, cell, Math.round(cell * 0.22));
        ctx.fillStyle = (r === 0 && c === 0) ? pal.gold : (theme === 'light' ? '#0f1828' : '#ffffff');
        ctx.globalAlpha = alphas[r][c];
        ctx.fill();
      }
    }
    ctx.globalAlpha = 1;
  }

  ctx.textAlign = 'center';
  ctx.fillStyle = pal.ink;
  const titleY = crestY + crestSize + (isStory ? 86 : 58);
  const titleText = reviewFitText(
    ctx,
    labels.title || (mode === 'club' && clubData ? clubData.team : ''),
    w - pad * 2,
    isStory ? 68 : 48,
    isStory ? 38 : 28,
    800
  );
  ctx.fillText(titleText, w / 2, titleY, w - pad * 2);

  ctx.fillStyle = pal.gold;
  const subtitleText = reviewFitText(
    ctx,
    labels.subtitle || '',
    w - pad * 2,
    isStory ? 32 : 24,
    isStory ? 20 : 16,
    700
  );
  ctx.fillText(subtitleText, w / 2, titleY + (isStory ? 48 : 34), w - pad * 2);

  const bodyTop = titleY + (isStory ? 104 : 66);
  const bodyH = h - bodyTop - (isStory ? 148 : 88);

  const drawTiles2x2 = async (tiles, startY, totalH) => {
    const gap = 26;
    const tileW = (w - pad * 2 - gap) / 2;
    const tileH = Math.min(isStory ? 420 : 196, (totalH - gap) / 2);
    const slice = tiles.slice(0, 4);
    const rowsCount = Math.max(1, Math.ceil(slice.length / 2));
    const gridH = rowsCount * tileH + (rowsCount - 1) * gap;
    const offsetY = startY + Math.max(0, Math.round((totalH - gridH) / 2));
    const loadedCrests = await Promise.all(slice.map(async (tile) => ({
      main: tile.teamId ? await reviewLoadCrest(tile.teamId) : null,
      home: tile.homeId ? await reviewLoadCrest(tile.homeId) : null,
      away: tile.awayId ? await reviewLoadCrest(tile.awayId) : null,
    })));
    slice.forEach((tile, idx) => {
      const col = idx % 2;
      const row = Math.floor(idx / 2);
      const x = pad + col * (tileW + gap);
      const y = offsetY + row * (tileH + gap);

      reviewDrawRoundRect(ctx, x, y, tileW, tileH, 26);
      ctx.fillStyle = pal.card;
      ctx.fill();
      ctx.strokeStyle = pal.border;
      ctx.lineWidth = 2;
      ctx.stroke();

      reviewDrawRoundRect(ctx, x + 32, y + 24, 48, 6, 3);
      ctx.fillStyle = idx === 0 ? pal.gold : pal.accent;
      ctx.fill();

      const cr = loadedCrests[idx];
      const cs = isStory ? 50 : 34;
      let crestReserve = 0;
      if (cr?.main) {
        ctx.drawImage(cr.main, x + tileW - cs - 24, y + 20, cs, cs);
        crestReserve = cs + 16;
      } else if (cr?.home && cr?.away) {
        const ms = isStory ? 38 : 26;
        ctx.drawImage(cr.home, x + tileW - ms * 2 - 30, y + 22, ms, ms);
        ctx.drawImage(cr.away, x + tileW - ms - 22, y + 22, ms, ms);
        crestReserve = ms * 2 + 24;
      }

      const textMaxW = tileW - 64;
      ctx.textAlign = 'left';
      ctx.fillStyle = pal.muted;
      const labelText = reviewFitText(
        ctx,
        String(tile.label || '').toUpperCase(),
        Math.max(120, textMaxW - crestReserve),
        isStory ? 22 : 18,
        isStory ? 16 : 13,
        700
      );
      ctx.fillText(labelText, x + 32, y + (isStory ? 84 : 54), Math.max(120, textMaxW - crestReserve));

      ctx.fillStyle = pal.ink;
      const valText = reviewFitText(
        ctx,
        tile.value || '–',
        textMaxW,
        isStory ? 46 : 31,
        isStory ? 24 : 18,
        800
      );
      ctx.fillText(valText, x + 32, y + Math.round(tileH * 0.50), textMaxW);

      if (tile.sub) {
        ctx.fillStyle = pal.accent;
        const subText = reviewFitText(
          ctx,
          tile.sub,
          textMaxW,
          isStory ? 25 : 19,
          isStory ? 16 : 13,
          700
        );
        ctx.fillText(subText, x + 32, y + Math.round(tileH * 0.74), textMaxW);
      }
    });
  };

  if (variant === 'luck' && leagueData?.luck?.table) {
    const lk = leagueData.luck;
    const top4 = lk.table.top || [];
    const bot4 = lk.table.bottom || [];
    const rows = [...top4, ...bot4];
    const maxAbs = Math.max(1, ...rows.map((r) => Math.abs(r.diff || 0)));
    const panelH = isStory ? 740 : 340;
    const hasHeist = isStory && Boolean(lk.heist);
    const totalBlockH = hasHeist ? panelH + 28 + 176 : panelH;
    const panelTop = bodyTop + Math.max(0, Math.round((bodyH - totalBlockH) / 2));

    reviewDrawRoundRect(ctx, pad, panelTop, w - pad * 2, panelH, 28);
    ctx.fillStyle = pal.card;
    ctx.fill();
    ctx.strokeStyle = pal.border;
    ctx.lineWidth = 2;
    ctx.stroke();

    const spineX = pad + 510;
    const maxBarW = 220;
    ctx.textAlign = 'center';
    ctx.fillStyle = pal.muted;
    ctx.font = `700 ${isStory ? 20 : 15}px Archivo, system-ui, sans-serif`;
    ctx.fillText('0', spineX, panelTop + (isStory ? 34 : 24));

    ctx.strokeStyle = pal.border;
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.moveTo(spineX, panelTop + (isStory ? 44 : 32));
    ctx.lineTo(spineX, panelTop + panelH - 24);
    ctx.stroke();

    const rowsTop = panelTop + (isStory ? 50 : 34);
    const rowH = (panelH - (isStory ? 72 : 48)) / Math.max(1, rows.length);
    const rowCrests = await Promise.all(rows.map((r) => reviewLoadCrest(r.team_id)));
    rows.forEach((r, i) => {
      const cy = rowsTop + i * rowH + rowH * 0.5;
      const cSz = isStory ? 30 : 20;
      if (rowCrests[i]) ctx.drawImage(rowCrests[i], pad + 26, cy - cSz / 2, cSz, cSz);
      const nameX = pad + 34 + cSz;
      const nameMaxW = Math.max(100, (spineX - maxBarW) - nameX - 16);
      ctx.textAlign = 'left';
      ctx.fillStyle = pal.ink;
      const teamLabel = reviewFitText(ctx, r.team || '', nameMaxW, isStory ? 26 : 19, isStory ? 16 : 13, 700);
      ctx.fillText(teamLabel, nameX, cy + (isStory ? 8 : 6), nameMaxW);

      const bw = Math.max(12, (Math.abs(r.diff || 0) / maxAbs) * maxBarW);
      const barH = isStory ? 22 : 14;
      const isPos = (r.diff || 0) >= 0;
      const bx = isPos ? spineX : spineX - bw;
      reviewDrawRoundRect(ctx, bx, cy - barH / 2, bw, barH, barH / 2);
      ctx.fillStyle = isPos ? '#10b981' : '#ef4444';
      ctx.fill();

      ctx.textAlign = 'right';
      ctx.fillStyle = isPos ? '#10b981' : '#ef4444';
      ctx.font = `800 ${isStory ? 28 : 20}px Archivo, system-ui, sans-serif`;
      const sign = isPos ? '+' : '−';
      ctx.fillText(`${sign}${Math.abs(r.diff || 0).toFixed(1)}`, w - pad - 30, cy + (isStory ? 8 : 6));
    });

    if (hasHeist) {
      const hY = panelTop + panelH + 28;
      reviewDrawRoundRect(ctx, pad, hY, w - pad * 2, 176, 26);
      ctx.fillStyle = pal.card;
      ctx.fill();
      ctx.strokeStyle = pal.border;
      ctx.stroke();
      ctx.textAlign = 'left';
      ctx.fillStyle = '#ef4444';
      ctx.font = '800 22px Archivo, system-ui, sans-serif';
      ctx.fillText((labels.heistLabel || 'ÅRETS STØRSTE RAN').toUpperCase(), pad + 34, hY + 52);
      ctx.fillStyle = pal.ink;
      const heistMaxW = w - pad * 2 - 68;
      const heistTitle = reviewFitText(
        ctx,
        `${lk.heist.home} ${lk.heist.home_goals}–${lk.heist.away_goals} ${lk.heist.away}`,
        heistMaxW,
        40,
        24,
        800
      );
      ctx.fillText(heistTitle, pad + 34, hY + 110, heistMaxW);
      ctx.fillStyle = pal.muted;
      ctx.font = '700 24px Archivo, system-ui, sans-serif';
      ctx.fillText(`xG ${Number(lk.heist.home_xg).toFixed(2)} – ${Number(lk.heist.away_xg).toFixed(2)}`, pad + 34, hY + 148);
    }
  } else if (variant === 'radar' && (clubData?.radar || leagueData?.styles?.by_team)) {
    const tid = clubData ? clubData.team_id : (leagueData?.champion?.team_id || Object.keys(leagueData.styles.by_team)[0]);
    const st = clubData?.style || leagueData?.styles?.by_team?.[tid];
    const rVals = clubData?.radar || st?.radar || [0.5, 0.5, 0.5, 0.5, 0.5];
    const axisLabels = labels.axisLabels || ['Press', 'Ball', 'Trykk', 'Tempo', 'xT'];
    const panelH = isStory ? 680 : 320;
    const hasPills = Boolean(st && isStory);
    const totalBlockH = hasPills ? panelH + 28 + 160 : panelH;
    const panelTop = bodyTop + Math.max(0, Math.round((bodyH - totalBlockH) / 2));

    reviewDrawRoundRect(ctx, pad, panelTop, w - pad * 2, panelH, 28);
    ctx.fillStyle = pal.card;
    ctx.fill();
    ctx.strokeStyle = pal.border;
    ctx.lineWidth = 2;
    ctx.stroke();

    const cx = w / 2;
    const cy = panelTop + panelH * 0.52;
    const maxR = isStory ? 224 : 108;
    const ptAt = (idx, frac) => {
      const a = -Math.PI / 2 + (idx / 5) * Math.PI * 2;
      return [cx + Math.cos(a) * maxR * frac, cy + Math.sin(a) * maxR * frac];
    };
    for (const ring of [0.33, 0.66, 1]) {
      ctx.beginPath();
      for (let i = 0; i < 5; i += 1) {
        const [x, y] = ptAt(i, ring);
        if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
      }
      ctx.closePath();
      ctx.strokeStyle = pal.border;
      ctx.lineWidth = 2;
      ctx.stroke();
    }
    ctx.beginPath();
    rVals.forEach((v, i) => {
      const [x, y] = ptAt(i, 0.14 + Math.max(0, Math.min(1, v)) * 0.86);
      if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
    });
    ctx.closePath();
    ctx.fillStyle = `rgba(${ac.r}, ${ac.g}, ${ac.b}, 0.34)`;
    ctx.fill();
    ctx.strokeStyle = pal.accent;
    ctx.lineWidth = 5;
    ctx.stroke();
    ctx.textAlign = 'center';
    ctx.fillStyle = pal.ink;
    ctx.font = `700 ${isStory ? 26 : 19}px Archivo, system-ui, sans-serif`;
    for (let i = 0; i < 5; i += 1) {
      const [lx, ly] = ptAt(i, 1.22);
      ctx.fillText(axisLabels[i] || '', lx, ly + 8);
    }

    if (hasPills) {
      const pillY = panelTop + panelH + 28;
      const gap = 22;
      const pw = (w - pad * 2 - gap * 2) / 3;
      const pills = [
        ['PPDA', st.ppda != null ? Number(st.ppda).toFixed(1) : '–'],
        [labels.possLabel || 'BALLINNEHAV', st.possession_pct != null ? `${Number(st.possession_pct).toFixed(1)}%` : '–'],
        [labels.xtLabel || 'xT / KAMP', st.xt != null ? Number(st.xt).toFixed(2) : '–'],
      ];
      pills.forEach(([k, v], i) => {
        const px = pad + i * (pw + gap);
        reviewDrawRoundRect(ctx, px, pillY, pw, 160, 24);
        ctx.fillStyle = pal.card;
        ctx.fill();
        ctx.strokeStyle = pal.border;
        ctx.stroke();
        ctx.textAlign = 'center';
        ctx.fillStyle = pal.muted;
        const pLabel = reviewFitText(ctx, String(k).toUpperCase(), pw - 24, 20, 14, 700);
        ctx.fillText(pLabel, px + pw / 2, pillY + 56, pw - 24);
        ctx.fillStyle = pal.ink;
        ctx.font = '800 44px Archivo, system-ui, sans-serif';
        ctx.fillText(v, px + pw / 2, pillY + 118);
      });
    }
  } else if (variant === 'drama' && leagueData?.drama?.wildest) {
    const m = leagueData.drama.wildest;
    const panelH = isStory ? 520 : 220;
    const hasTiles = isStory && Boolean(labels.tiles?.length);
    const panelTop = hasTiles ? bodyTop : bodyTop + Math.max(0, Math.round((bodyH - panelH) / 2));

    reviewDrawRoundRect(ctx, pad, panelTop, w - pad * 2, panelH, 28);
    ctx.fillStyle = pal.card;
    ctx.fill();
    ctx.strokeStyle = pal.border;
    ctx.lineWidth = 2;
    ctx.stroke();

    const [homeC, awayC] = await Promise.all([reviewLoadCrest(m.home_id), reviewLoadCrest(m.away_id)]);
    const dCrest = isStory ? 84 : 52;
    if (homeC) ctx.drawImage(homeC, w / 2 - 220 - dCrest / 2, panelTop + (isStory ? 60 : 26), dCrest, dCrest);
    if (awayC) ctx.drawImage(awayC, w / 2 + 220 - dCrest / 2, panelTop + (isStory ? 60 : 26), dCrest, dCrest);

    ctx.textAlign = 'center';
    ctx.fillStyle = pal.ink;
    ctx.font = `800 ${isStory ? 84 : 52}px Archivo, system-ui, sans-serif`;
    ctx.fillText(`${m.home_goals} – ${m.away_goals}`, w / 2, panelTop + (isStory ? 138 : 76));
    ctx.fillStyle = pal.muted;
    const dramaSubMaxW = w - pad * 2 - 64;
    const dramaSub = reviewFitText(
      ctx,
      `${m.home} vs ${m.away} · ${m.date}`,
      dramaSubMaxW,
      isStory ? 32 : 22,
      isStory ? 20 : 15,
      700
    );
    ctx.fillText(dramaSub, w / 2, panelTop + (isStory ? 196 : 114), dramaSubMaxW);

    const mom = Array.isArray(m.momentum) && m.momentum.length ? m.momentum : [];
    if (mom.length) {
      const mLeft = pad + 44;
      const mW = w - pad * 2 - 88;
      const mMidY = panelTop + panelH - (isStory ? 140 : 54);
      const maxH = isStory ? 96 : 36;
      const step = mW / mom.length;
      ctx.strokeStyle = pal.border;
      ctx.beginPath();
      ctx.moveTo(mLeft, mMidY);
      ctx.lineTo(mLeft + mW, mMidY);
      ctx.stroke();
      mom.forEach((v, i) => {
        const bh = Math.max(4, (Math.abs(v) / 100) * maxH);
        const bx = mLeft + i * step + 3;
        const by = v >= 0 ? mMidY - bh : mMidY;
        ctx.fillStyle = v >= 0 ? pal.gold : '#22d3ee';
        ctx.fillRect(bx, by, Math.max(4, step - 6), bh);
      });
    }
    if (hasTiles) {
      await drawTiles2x2(labels.tiles.slice(0, 2), panelTop + panelH + 28, bodyH - panelH - 28);
    }
  } else if (variant === 'mountain' && clubData?.trajectory?.length >= 2) {
    const traj = clubData.trajectory;
    const panelH = isStory ? 600 : 280;
    const hasTiles = isStory && Boolean(labels.tiles?.length);
    const panelTop = hasTiles ? bodyTop : bodyTop + Math.max(0, Math.round((bodyH - panelH) / 2));

    reviewDrawRoundRect(ctx, pad, panelTop, w - pad * 2, panelH, 28);
    ctx.fillStyle = pal.card;
    ctx.fill();
    ctx.strokeStyle = pal.border;
    ctx.lineWidth = 2;
    ctx.stroke();

    const ratings = traj.map((p) => p.rating);
    const minR = Math.min(...ratings) - 12;
    const maxR = Math.max(...ratings) + 12;
    const span = Math.max(1, maxR - minR);
    const gx = pad + 46;
    const gw = w - pad * 2 - 92;
    const gy = panelTop + 56;
    const gh = panelH - 112;
    const pts = traj.map((p, i) => [gx + (i / (traj.length - 1)) * gw, gy + (1 - (p.rating - minR) / span) * gh]);

    ctx.beginPath();
    pts.forEach(([x, y], i) => { if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y); });
    ctx.lineTo(pts[pts.length - 1][0], gy + gh);
    ctx.lineTo(pts[0][0], gy + gh);
    ctx.closePath();
    ctx.fillStyle = `rgba(${ac.r}, ${ac.g}, ${ac.b}, 0.24)`;
    ctx.fill();

    ctx.beginPath();
    pts.forEach(([x, y], i) => { if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y); });
    ctx.strokeStyle = pal.accent;
    ctx.lineWidth = 6;
    ctx.stroke();

    if (hasTiles) {
      await drawTiles2x2(labels.tiles.slice(0, 2), panelTop + panelH + 28, bodyH - panelH - 28);
    }
  } else {
    await drawTiles2x2(labels.tiles || [], bodyTop, bodyH);
  }

  // Crisp horizontal hairline divider above the footer
  const footerDivY = h - (isStory ? 118 : 68);
  ctx.strokeStyle = pal.border;
  ctx.lineWidth = 1.5;
  ctx.beginPath();
  ctx.moveTo(pad, footerDivY);
  ctx.lineTo(w - pad, footerDivY);
  ctx.stroke();

  const footerY = h - (isStory ? 62 : 28);
  ctx.fillStyle = pal.muted;
  ctx.font = `700 ${isStory ? 24 : 18}px Archivo, system-ui, sans-serif`;
  ctx.textAlign = 'left';
  ctx.fillText('ELITETRACKER.NO · 2026', pad, footerY);
  ctx.textAlign = 'right';
  ctx.fillText('/utforsk/sesongoppsummering/', w - pad, footerY);

  return new Promise((resolve) => canvas.toBlob((blob) => resolve(blob), 'image/png'));
}
