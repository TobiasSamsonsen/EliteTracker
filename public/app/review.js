/* Season Review ("Wrapped") V2 — Cinematic Multi-World Interactive Story Engine.
   Lazy-loaded via EXPLORE_SCRIPTS when opening /utforsk/sesongoppsummering/.
   All top-level identifiers are prefixed with review / REVIEW_ (plus renderReview
   and openSeasonReview) so classic-script checks never collide. */

const REVIEW_SEASON = 2026;
const REVIEW_CACHE = new Map();
let reviewCleanup = null;
let reviewThreePromise = null;
const REVIEW_MTN_AO = [0.55, 0.7, 0.85, 1];
const REVIEW_MTN_STOPS = [0.01, 0.03, 0.08, 0.16, 0.3, 0.5, 0.75];
const REVIEW_MTN_FALLBACK_RAMP = ['#10203a', '#17386b', '#1c53a8', '#2274d6', '#38a3e8', '#74c7f5', '#f5c518', '#fde047'];

function reviewLoadThree() {
  if (window.THREE && window.THREE.OrbitControls) return Promise.resolve(window.THREE);
  reviewThreePromise = reviewThreePromise || ['/vendor/three/three.min.js', '/vendor/three/OrbitControls.js']
    .reduce((prev, src) => prev.then(() => new Promise((resolve, reject) => {
      const s = document.createElement('script');
      s.src = src;
      s.onload = resolve;
      s.onerror = reject;
      document.head.appendChild(s);
    })), Promise.resolve())
    .then(() => window.THREE)
    .catch((err) => { reviewThreePromise = null; throw err; });
  return reviewThreePromise;
}

function reviewMountainHeatLevel(p) {
  if (p < REVIEW_MTN_STOPS[0]) return p / REVIEW_MTN_STOPS[0];
  for (let i = 1; i < REVIEW_MTN_STOPS.length; i += 1) {
    if (p < REVIEW_MTN_STOPS[i]) {
      return i + Math.log(p / REVIEW_MTN_STOPS[i - 1]) / Math.log(REVIEW_MTN_STOPS[i] / REVIEW_MTN_STOPS[i - 1]);
    }
  }
  return REVIEW_MTN_STOPS.length;
}

async function reviewFetchMountainLayers(slug, season, embeddedMountain = null) {
  if (embeddedMountain?.dates?.length && embeddedMountain?.teams?.length && embeddedMountain?.layers?.length) {
    const teams = embeddedMountain.teams.map(String);
    const total = embeddedMountain.dates.length;
    return embeddedMountain.dates.map((date, li) => {
      const probsByTeam = new Map();
      const layerRows = embeddedMountain.layers[li] || [];
      teams.forEach((tid, ti) => {
        const permille = layerRows[ti];
        if (Array.isArray(permille) && permille.length) {
          probsByTeam.set(tid, permille.map((v) => Number(v || 0) / 1000));
        }
      });
      const kind = li === 0 ? 'pre' : (li === total - 1 ? 'final' : 'round');
      return { date, kind, k: li, probsByTeam };
    });
  }
  const tl = typeof fetchTimeline === 'function'
    ? await fetchTimeline(season)
    : await fetch(`/data/timeline-${season}.json`).then((r) => (r.ok ? r.json() : null));
  const datesObj = tl?.dates || {};
  const allDates = Object.keys(datesObj).sort().filter((d) => Array.isArray(datesObj[d]?.[slug]) && datesObj[d][slug].length);
  if (!allDates.length) return [];
  const target = Math.min(30, allDates.length);
  const picked = new Set([0, allDates.length - 1]);
  const step = (allDates.length - 1) / Math.max(1, target - 1);
  for (let i = 0; i < target; i += 1) picked.add(Math.min(allDates.length - 1, Math.round(i * step)));
  const idxs = [...picked].sort((a, b) => a - b);
  return idxs.map((origIdx, li) => {
    const date = allDates[origIdx];
    const probsByTeam = new Map();
    for (const row of datesObj[date][slug]) {
      if (row && row.length >= 4 && Array.isArray(row[3])) {
        probsByTeam.set(String(row[0]), row[3]);
      }
    }
    const kind = li === 0 ? 'pre' : (li === idxs.length - 1 ? 'final' : 'round');
    return { date, kind, k: li, probsByTeam };
  });
}

function reviewMountRealMountain(host, { leagueSlug, season, orderedTeamIds, teamId = null, reducedMotion = false, embeddedMountain = null }) {
  let destroyed = false;
  let rafId = null;
  let buildTimer = null;
  let buildDelay = null;
  let renderer = null;
  let mesh = null;
  let ro = null;

  const wrap = el('div', 'review-mtn-wrap');
  const box = el('div', 'review-mtn-canvas-box');
  const statusEl = el('div', 'review-mtn-status', t('review.mountain.loading'));
  const canvas = document.createElement('canvas');
  box.append(canvas, statusEl);
  const scrub = el('input', 'review-scrubber');
  scrub.type = 'range';
  scrub.min = '0';
  scrub.max = '0';
  scrub.value = '0';
  const readout = el('p', 'review-mtn-readout');
  const legend = el('div', 'review-mtn-legend');
  const legBar = el('span', 'review-mtn-legend__scale');
  legBar.append(
    el('span', '', t('review.mountain.legendLow')),
    el('span', 'review-mtn-legend__bar'),
    el('span', '', t('review.mountain.legendHigh'))
  );
  legend.append(legBar, el('span', 'review-mtn-legend__axes', t(teamId ? 'review.mountain.axesClub' : 'review.mountain.axesLeague')));
  const hint = el('span', 'review-mtn-hint', t('review.mountain.hint'));
  wrap.append(box, scrub, readout, legend, hint);
  host.replaceChildren(wrap);

  // Stop stage tap/swipe from firing while rotating or scrubbing the 3D mountain
  for (const ev of ['pointerdown', 'pointermove', 'pointerup', 'wheel']) {
    box.addEventListener(ev, (e) => e.stopPropagation(), { passive: ev === 'wheel' });
  }
  scrub.addEventListener('pointerdown', (e) => e.stopPropagation());

  const destroy = () => {
    destroyed = true;
    if (rafId) { cancelAnimationFrame(rafId); rafId = null; }
    if (buildDelay) { clearTimeout(buildDelay); buildDelay = null; }
    if (buildTimer) { clearInterval(buildTimer); buildTimer = null; }
    if (ro) { ro.disconnect(); ro = null; }
    if (mesh) {
      mesh.geometry?.dispose();
      mesh.material?.dispose();
      mesh = null;
    }
    if (renderer) {
      renderer.dispose();
      renderer = null;
    }
  };

  Promise.all([reviewLoadThree(), reviewFetchMountainLayers(leagueSlug, season, embeddedMountain)]).then(([THREE, layers]) => {
    if (destroyed || !layers.length) return;
    try {
      renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true });
      renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    } catch {
      statusEl.textContent = t('review.mountain.failed');
      return;
    }
    statusEl.remove();

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(34, 1, 0.1, 400);
    const controls = new THREE.OrbitControls(camera, canvas);
    controls.enableDamping = true;
    controls.dampingFactor = 0.08;
    controls.enablePan = false;
    controls.minDistance = 10;
    controls.maxDistance = 85;
    controls.maxPolarAngle = Math.PI / 2 - 0.05;
    controls.autoRotate = !reducedMotion;
    controls.autoRotateSpeed = 1.05;
    controls.addEventListener('start', () => { controls.autoRotate = false; });

    scene.add(new THREE.HemisphereLight(0xffffff, 0x6b7a99, 0.85));
    const sun = new THREE.DirectionalLight(0xffffff, 0.72);
    sun.position.set(-12, 28, 18);
    scene.add(sun);

    mesh = new THREE.Mesh(new THREE.BufferGeometry(), new THREE.MeshLambertMaterial({ vertexColors: true }));
    scene.add(mesh);

    const ramp = REVIEW_MTN_FALLBACK_RAMP.map((hex) => new THREE.Color(hex));
    const n = orderedTeamIds.length;
    const half = (n - 1) / 2;
    const H = 0.3;
    const cutoff = 0.005;
    const maxL = layers.length - 1;
    scrub.max = String(maxL);

    // Subtle translucent floor grid + #1 (gold) and #16 (red) edge strips for league view,
    // or a single-row position track with 1..n ground labels for single-club view.
    let lblMesh = null;
    if (teamId) {
      const zRow = Math.floor(n / 2) - half;
      const trackCanvas = document.createElement('canvas');
      trackCanvas.width = 1024;
      trackCanvas.height = 64;
      const tctx = trackCanvas.getContext('2d');
      tctx.clearRect(0, 0, trackCanvas.width, trackCanvas.height);
      const cellW = trackCanvas.width / n;
      for (let i = 0; i < n; i += 1) {
        const x0 = i * cellW;
        if (i === 0) {
          tctx.fillStyle = 'rgba(253, 224, 71, 0.24)';
          tctx.fillRect(x0, 0, cellW, trackCanvas.height);
        } else if (i === n - 1) {
          tctx.fillStyle = 'rgba(239, 68, 68, 0.24)';
          tctx.fillRect(x0, 0, cellW, trackCanvas.height);
        } else {
          tctx.fillStyle = 'rgba(30, 58, 95, 0.22)';
          tctx.fillRect(x0, 0, cellW, trackCanvas.height);
        }
        tctx.strokeStyle = 'rgba(96, 165, 250, 0.45)';
        tctx.lineWidth = 2;
        tctx.strokeRect(x0 + 1, 1, cellW - 2, trackCanvas.height - 2);
      }
      const trackTex = new THREE.CanvasTexture(trackCanvas);
      const trackMesh = new THREE.Mesh(
        new THREE.PlaneGeometry(n, 1.0),
        new THREE.MeshBasicMaterial({ map: trackTex, transparent: true, depthWrite: false, side: THREE.DoubleSide })
      );
      trackMesh.rotation.x = -Math.PI / 2;
      trackMesh.position.set(0, -0.015, zRow);
      scene.add(trackMesh);

      const lblCanvas = document.createElement('canvas');
      lblCanvas.width = 1024;
      lblCanvas.height = 96;
      const lctx = lblCanvas.getContext('2d');
      lctx.clearRect(0, 0, lblCanvas.width, lblCanvas.height);
      lctx.font = '800 36px system-ui, -apple-system, Segoe UI, sans-serif';
      lctx.textAlign = 'center';
      lctx.textBaseline = 'middle';
      for (let i = 0; i < n; i += 1) {
        const cx = (i + 0.5) * (lblCanvas.width / n);
        lctx.fillStyle = i === 0 ? '#fde047' : i === n - 1 ? '#f87171' : 'rgba(255, 255, 255, 0.82)';
        lctx.fillText(String(i + 1), cx, lblCanvas.height / 2);
      }
      const lblTex = new THREE.CanvasTexture(lblCanvas);
      lblMesh = new THREE.Mesh(
        new THREE.PlaneGeometry(n, 1.1),
        new THREE.MeshBasicMaterial({ map: lblTex, transparent: true, side: THREE.DoubleSide })
      );
      lblMesh.rotation.x = -Math.PI / 2;
      lblMesh.position.set(0, 0.004, zRow + 1.15);
      scene.add(lblMesh);
    } else {
      const floorGrid = new THREE.GridHelper(n, n, 0x3b82f6, 0x1e3a5f);
      floorGrid.position.set(0, -0.03, 0);
      if (floorGrid.material) {
        floorGrid.material.transparent = true;
        floorGrid.material.opacity = 0.28;
      }
      scene.add(floorGrid);
      const makeEdgeStrip = (xPos, hex) => {
        const strip = new THREE.Mesh(
          new THREE.PlaneGeometry(0.92, n),
          new THREE.MeshBasicMaterial({ color: hex, transparent: true, opacity: 0.34, depthWrite: false, side: THREE.DoubleSide })
        );
        strip.rotation.x = -Math.PI / 2;
        strip.position.set(xPos, -0.015, 0);
        return strip;
      };
      scene.add(makeEdgeStrip(-half, 0xfde047));
      scene.add(makeEdgeStrip(half, 0xef4444));
    }

    const drawUpTo = (upto) => {
      const ground = layers[0].kind === 'pre' ? 1 : 0;
      const shown = Math.max(0, upto + 1 - ground);
      const cells = new Int32Array(n * n * Math.max(shown, 1)).fill(-1);
      const blockAt = ([x, y, z]) => (x < 0 || y < 0 || z < 0 || x >= n || z >= n || y >= shown ? -1 : cells[(y * n + z) * n + x]);
      const blocks = [];
      for (let l = 0; l <= upto; l += 1) {
        const flat = l < ground;
        orderedTeamIds.forEach((tid, row) => {
          if (teamId && tid !== teamId) return;
          const zIdx = teamId ? Math.floor(n / 2) : row;
          const probs = layers[l].probsByTeam.get(tid) || [];
          probs.forEach((p, place) => {
            if (p <= 0 || p < cutoff) return;
            const lv = reviewMountainHeatLevel(p);
            const lo = Math.min(ramp.length - 2, Math.floor(lv));
            if (!flat) cells[((l - ground) * n + zIdx) * n + place] = blocks.length;
            blocks.push([[place, l - ground, zIdx], new THREE.Color().copy(ramp[lo]).lerp(ramp[lo + 1], Math.min(1, lv - lo)), flat]);
          });
        });
      }
      const pos = [];
      const norm = [];
      const col = [];
      const idx = [];
      const stepCell = (c, ax, by) => { const nx = [...c]; nx[ax] += by; return nx; };
      for (const [cell, color, flat] of blocks) {
        if (flat) {
          const [x, , z] = cell;
          const base = pos.length / 3;
          for (const [cx, cz] of [[0, 0], [0, 1], [1, 1], [1, 0]]) {
            pos.push(x + cx - half - 0.5, 0.012, z + cz - half - 0.5);
            norm.push(0, 1, 0);
            col.push(color.r, color.g, color.b);
          }
          idx.push(base, base + 1, base + 2, base, base + 2, base + 3);
          continue;
        }
        for (let axis = 0; axis < 3; axis += 1) {
          for (const sign of [1, -1]) {
            const out = stepCell(cell, axis, sign);
            if (blockAt(out) >= 0) continue;
            const [u, v] = [(axis + 1) % 3, (axis + 2) % 3];
            const base = pos.length / 3;
            const ao = [];
            for (const [cu, cv] of [[0, 0], [1, 0], [1, 1], [0, 1]]) {
              const corner = stepCell(stepCell(stepCell(cell, axis, sign > 0 ? 1 : 0), u, cu), v, cv);
              pos.push(corner[0] - half - 0.5, corner[1] * H, corner[2] - half - 0.5);
              norm.push(axis === 0 ? sign : 0, axis === 1 ? sign : 0, axis === 2 ? sign : 0);
              const s1 = blockAt(stepCell(out, u, cu ? 1 : -1)) >= 0;
              const s2 = blockAt(stepCell(out, v, cv ? 1 : -1)) >= 0;
              const diag = blockAt(stepCell(stepCell(out, u, cu ? 1 : -1), v, cv ? 1 : -1)) >= 0;
              const open = s1 && s2 ? 0 : 3 - s1 - s2 - diag;
              ao.push(open);
              col.push(color.r * REVIEW_MTN_AO[open], color.g * REVIEW_MTN_AO[open], color.b * REVIEW_MTN_AO[open]);
            }
            let quad = ao[0] + ao[2] >= ao[1] + ao[3] ? [0, 1, 2, 0, 2, 3] : [1, 2, 3, 1, 3, 0];
            if (sign < 0) quad = quad.reverse();
            for (const qi of quad) idx.push(base + qi);
          }
        }
      }
      const geom = new THREE.BufferGeometry();
      geom.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
      geom.setAttribute('normal', new THREE.Float32BufferAttribute(norm, 3));
      geom.setAttribute('color', new THREE.Float32BufferAttribute(col, 3));
      geom.setIndex(idx);
      mesh.geometry.dispose();
      mesh.geometry = geom;

      const cur = layers[upto];
      scrub.value = String(upto);
      if (cur.kind === 'pre') readout.textContent = t('review.mountain.pre', { date: cur.date });
      else if (cur.kind === 'final') readout.textContent = t('review.mountain.final', { date: cur.date });
      else readout.textContent = t('review.mountain.layer', { k: cur.k, n: maxL, date: cur.date });
    };

    const fit = () => {
      if (destroyed || !renderer) return;
      const w = box.clientWidth || 340;
      const h = box.clientHeight || 212;
      renderer.setSize(w, h, false);
      camera.aspect = w / h;
      camera.updateProjectionMatrix();
    };
    fit();
    ro = new ResizeObserver(fit);
    ro.observe(box);

    const topY = (maxL * H) * 0.45;
    let endTarget;
    let endPos;
    if (teamId) {
      let x0 = Infinity; let x1 = -Infinity; let z0 = Infinity; let z1 = -Infinity;
      for (let l = 0; l <= maxL; l += 1) {
        const probs = layers[l].probsByTeam.get(teamId) || [];
        const zIdx = Math.floor(n / 2);
        probs.forEach((p, place) => {
          if (p <= 0 || p < cutoff) return;
          x0 = Math.min(x0, place - half - 0.5);
          x1 = Math.max(x1, place - half + 0.5);
          z0 = Math.min(z0, zIdx - half - 0.5);
          z1 = Math.max(z1, zIdx - half + 0.5);
        });
      }
      const cx = Number.isFinite(x0) ? (x0 + x1) / 2 : 0;
      const cz = Number.isFinite(z0) ? (z0 + z1) / 2 : 0;
      const cy = Math.max(1.5, topY);
      endTarget = new THREE.Vector3(cx, cy, cz);
      endPos = new THREE.Vector3(cx, cy + 10.5, cz + 33);
    } else {
      endTarget = new THREE.Vector3(0, topY, 0);
      endPos = new THREE.Vector3(0, topY + 21, 44);
    }

    const endSph = new THREE.Spherical().setFromVector3(endPos.clone().sub(endTarget));
    const startSph = new THREE.Spherical(endSph.radius * 0.92, 0.02, 0);
    const tmpSph = new THREE.Spherical();
    const tmpVec = new THREE.Vector3();
    const easeInOutCubic = (u) => (u < 0.5 ? 4 * u * u * u : 1 - Math.pow(-2 * u + 2, 3) / 2);

    let curLayer = reducedMotion ? maxL : 0;
    let layerAnimActive = !reducedMotion && curLayer < maxL;
    let camAnimActive = !reducedMotion;

    if (reducedMotion) {
      controls.target.copy(endTarget);
      camera.position.copy(endPos);
    } else {
      controls.target.set(endTarget.x, 0, endTarget.z);
      camera.position.copy(controls.target).add(tmpVec.setFromSpherical(startSph));
    }
    controls.update();
    drawUpTo(curLayer);

    controls.addEventListener('start', () => {
      camAnimActive = false;
    });

    scrub.addEventListener('input', (e) => {
      e.stopPropagation();
      layerAnimActive = false;
      camAnimActive = false;
      drawUpTo(Number(scrub.value));
    });

    const t0 = performance.now();
    const holdMs = 350;
    const animMs = 7500;

    const animate = () => {
      if (destroyed || !renderer) return;
      rafId = requestAnimationFrame(animate);
      if (layerAnimActive || camAnimActive) {
        const u = Math.min(1, Math.max(0, (performance.now() - t0 - holdMs) / animMs));
        const e = easeInOutCubic(u);
        if (layerAnimActive) {
          const nextLayer = Math.min(maxL, Math.round(e * maxL));
          if (nextLayer !== curLayer) {
            curLayer = nextLayer;
            drawUpTo(curLayer);
          }
          if (u >= 1) layerAnimActive = false;
        }
        if (camAnimActive) {
          controls.target.y = endTarget.y * e;
          tmpSph.set(
            startSph.radius + (endSph.radius - startSph.radius) * e,
            startSph.phi + (endSph.phi - startSph.phi) * e,
            startSph.theta + (endSph.theta - startSph.theta) * e,
          );
          camera.position.copy(controls.target).add(tmpVec.setFromSpherical(tmpSph));
          if (u >= 1) camAnimActive = false;
        }
      }
      controls.update();
      if (lblMesh) {
        tmpSph.setFromVector3(tmpVec.copy(camera.position).sub(controls.target));
        const p = Math.min(Math.PI / 2, Math.max(0, tmpSph.phi));
        lblMesh.rotation.x = p - Math.PI / 2;
        lblMesh.position.y = 0.004 + 0.55 * Math.sin(p);
      }
      renderer.render(scene, camera);
    };
    animate();
  }).catch(() => {
    if (!destroyed) statusEl.textContent = t('review.mountain.failed');
  });

  return { destroy };
}
let reviewAudioCtx = null;
let reviewSoundOn = false;
let reviewMusicCtl = null;

const REVIEW_SCORE_MOODS = {
  uplift: {
    chords: [
      [146.83, 220.0, 293.66, 369.99],
      [110.0, 220.0, 277.18, 329.63],
      [123.47, 246.94, 293.66, 369.99],
      [196.0, 246.94, 293.66, 392.0],
    ],
    cutoff: 1100,
    gain: 0.08,
    stepMs: 265,
    pulse: [0, 4, 6, 8, 12, 14],
    arp: [0, 2, 3, null, 1, 3, 2, null],
    kick: [0, 8],
    hat: [4, 12],
  },
  gold: {
    chords: [
      [146.83, 220.0, 277.18, 369.99],
      [196.0, 246.94, 293.66, 369.99],
      [110.0, 220.0, 277.18, 369.99],
      [146.83, 220.0, 293.66, 440.0],
    ],
    cutoff: 1380,
    gain: 0.086,
    stepMs: 280,
    pulse: [0, 4, 8, 12],
    arp: [0, 2, 3, 2, 1, 3, 2, 3],
    kick: [0, 8],
    hat: [],
  },
  noir: {
    chords: [
      [146.83, 220.0, 261.63, 349.23],
      [116.54, 174.61, 233.08, 293.66],
      [196.0, 233.08, 293.66, 349.23],
      [110.0, 164.81, 220.0, 293.66],
    ],
    cutoff: 680,
    gain: 0.075,
    stepMs: 275,
    pulse: [0, 3, 8, 11],
    arp: [0, null, null, 2, 1, null, 3, null],
    kick: [0, 10],
    hat: [],
  },
  editorial: {
    chords: [
      [146.83, 220.0, 277.18, 369.99],
      [196.0, 246.94, 329.63, 369.99],
    ],
    cutoff: 880,
    gain: 0.056,
    stepMs: 320,
    pulse: [0, 8],
    arp: [0, null, 2, null, 3, null, 1, null],
    kick: [],
    hat: [],
  },
  electric: {
    chords: [
      [164.81, 246.94, 293.66, 369.99],
      [130.81, 196.0, 246.94, 329.63],
      [196.0, 246.94, 293.66, 369.99],
      [146.83, 220.0, 246.94, 369.99],
    ],
    cutoff: 1220,
    gain: 0.078,
    stepMs: 245,
    pulse: [0, 4, 6, 8, 12, 14],
    arp: [0, 2, 1, 3, 2, 3, 1, 2],
    kick: [0, 4, 8, 12],
    hat: [2, 6, 10, 14],
  },
};

function reviewMoodForWorld(world) {
  if (world === 'gold') return REVIEW_SCORE_MOODS.gold;
  if (world === 'crimson') return REVIEW_SCORE_MOODS.noir;
  if (world === 'paper' || world === 'cardyellow') return REVIEW_SCORE_MOODS.editorial;
  if (world === 'pitch' || world === 'holo') return REVIEW_SCORE_MOODS.electric;
  return REVIEW_SCORE_MOODS.uplift;
}

function reviewEnsureAudioCtx() {
  const AudioCtor = window.AudioContext || window.webkitAudioContext;
  if (!AudioCtor) return null;
  if (!reviewAudioCtx) reviewAudioCtx = new AudioCtor();
  if (reviewAudioCtx.state === 'suspended') reviewAudioCtx.resume().catch(() => {});
  return reviewAudioCtx;
}

function reviewCreateMusicEngine() {
  let playing = false;
  let timer = null;
  let step = 0;
  let mood = REVIEW_SCORE_MOODS.uplift;
  let master = null;
  let filter = null;
  let wetSend = null;
  let hatBuf = null;

  function ensureGraph(ctx) {
    if (master && filter) return;
    filter = ctx.createBiquadFilter();
    filter.type = 'lowpass';
    filter.frequency.setValueAtTime(mood.cutoff, ctx.currentTime);
    filter.Q.setValueAtTime(0.9, ctx.currentTime);

    // Subtle analog filter breathing LFO
    const lfo = ctx.createOscillator();
    const lfoGain = ctx.createGain();
    lfo.type = 'sine';
    lfo.frequency.setValueAtTime(0.14, ctx.currentTime);
    lfoGain.gain.setValueAtTime(160, ctx.currentTime);
    lfo.connect(lfoGain);
    lfoGain.connect(filter.frequency);
    lfo.start();

    master = ctx.createGain();
    master.gain.setValueAtTime(0.0001, ctx.currentTime);
    filter.connect(master);

    // Stereo stadium delay ambience bus
    if (typeof ctx.createDelay === 'function') {
      wetSend = ctx.createGain();
      wetSend.gain.setValueAtTime(1, ctx.currentTime);
      const wetFilter = ctx.createBiquadFilter();
      wetFilter.type = 'lowpass';
      wetFilter.frequency.setValueAtTime(1700, ctx.currentTime);
      const wetOut = ctx.createGain();
      wetOut.gain.setValueAtTime(0.28, ctx.currentTime);
      const delayL = ctx.createDelay(1.0);
      const delayR = ctx.createDelay(1.0);
      delayL.delayTime.setValueAtTime(0.36, ctx.currentTime);
      delayR.delayTime.setValueAtTime(0.48, ctx.currentTime);
      const fbL = ctx.createGain();
      const fbR = ctx.createGain();
      fbL.gain.setValueAtTime(0.32, ctx.currentTime);
      fbR.gain.setValueAtTime(0.32, ctx.currentTime);
      wetSend.connect(delayL);
      wetSend.connect(delayR);
      delayL.connect(fbL); fbL.connect(delayR);
      delayR.connect(fbR); fbR.connect(delayL);
      delayL.connect(wetFilter);
      delayR.connect(wetFilter);
      wetFilter.connect(wetOut);
      wetOut.connect(master);
    }

    if (typeof ctx.createDynamicsCompressor === 'function') {
      const comp = ctx.createDynamicsCompressor();
      comp.threshold.setValueAtTime(-14, ctx.currentTime);
      comp.knee.setValueAtTime(18, ctx.currentTime);
      comp.ratio.setValueAtTime(4, ctx.currentTime);
      comp.attack.setValueAtTime(0.005, ctx.currentTime);
      comp.release.setValueAtTime(0.12, ctx.currentTime);
      master.connect(comp);
      comp.connect(ctx.destination);
    } else {
      master.connect(ctx.destination);
    }

    // Pre-generate 40ms white noise buffer for brushed offbeat hats
    const len = Math.max(1, Math.floor(ctx.sampleRate * 0.04));
    hatBuf = ctx.createBuffer(1, len, ctx.sampleRate);
    const ch = hatBuf.getChannelData(0);
    for (let i = 0; i < len; i += 1) ch[i] = (Math.random() * 2 - 1) * (1 - i / len);
  }

  function playVoice(ctx, freq, dur, vol, type = 'triangle', attack = 0.03, detune = 0, pan = 0, wet = 0.24) {
    if (!filter) return;
    const now = ctx.currentTime;
    const osc = ctx.createOscillator();
    const g = ctx.createGain();
    osc.type = type;
    osc.frequency.setValueAtTime(freq, now);
    if (detune) osc.detune.setValueAtTime(detune, now);
    g.gain.setValueAtTime(0.0001, now);
    g.gain.linearRampToValueAtTime(vol, now + attack);
    g.gain.exponentialRampToValueAtTime(0.0001, now + dur);
    osc.connect(g);
    if (pan && typeof ctx.createStereoPanner === 'function') {
      const p = ctx.createStereoPanner();
      p.pan.setValueAtTime(Math.max(-1, Math.min(1, pan)), now);
      g.connect(p);
      p.connect(filter);
      if (wetSend && wet > 0) p.connect(wetSend);
    } else {
      g.connect(filter);
      if (wetSend && wet > 0) g.connect(wetSend);
    }
    osc.start(now);
    osc.stop(now + dur + 0.04);
  }

  function playKick(ctx, vol = 0.24) {
    if (!master) return;
    const now = ctx.currentTime;
    const osc = ctx.createOscillator();
    const g = ctx.createGain();
    osc.type = 'sine';
    osc.frequency.setValueAtTime(115, now);
    osc.frequency.exponentialRampToValueAtTime(42, now + 0.14);
    g.gain.setValueAtTime(vol, now);
    g.gain.exponentialRampToValueAtTime(0.0001, now + 0.18);
    osc.connect(g);
    g.connect(master);
    osc.start(now);
    osc.stop(now + 0.2);
  }

  function playHat(ctx, vol = 0.032) {
    if (!master || !hatBuf) return;
    const now = ctx.currentTime;
    const src = ctx.createBufferSource();
    src.buffer = hatBuf;
    const hp = ctx.createBiquadFilter();
    hp.type = 'highpass';
    hp.frequency.setValueAtTime(7500, now);
    const g = ctx.createGain();
    g.gain.setValueAtTime(vol, now);
    g.gain.exponentialRampToValueAtTime(0.0001, now + 0.04);
    src.connect(hp);
    hp.connect(g);
    g.connect(master);
    src.start(now);
  }

  function tick() {
    if (!playing || !reviewSoundOn) return;
    const ctx = reviewAudioCtx;
    if (!ctx || ctx.state !== 'running') return;
    const chords = mood.chords;
    const chordIdx = Math.floor(step / 8) % chords.length;
    const chord = chords[chordIdx];
    const inBar = step % 16;

    // Warm detuned stereo stadium pad on chord changes
    if (step % 8 === 0) {
      chord.forEach((f, idx) => {
        const pan = idx === 0 ? 0 : (idx % 2 === 0 ? -0.32 : 0.32);
        playVoice(ctx, f, 2.35, idx === 0 ? 0.18 : 0.12, 'triangle', 0.35, idx % 2 === 0 ? -4 : 4, pan, 0.25);
      });
    }
    // Deep sub-bass pulse (mono dry)
    if (mood.pulse.includes(inBar)) {
      playVoice(ctx, chord[0] * 0.5, 0.34, 0.3, 'sine', 0.02, 0, 0, 0);
    }
    // Subtle electronic kick & brushed offbeat hat
    if (mood.kick?.includes(inBar)) playKick(ctx, 0.22);
    if (mood.hat?.includes(inBar)) playHat(ctx, 0.032);

    // Musical arpeggio with breathing rests
    if (step % 2 === 0) {
      const arpPat = mood.arp || [0, 1, 2, 3];
      const arpIdx = arpPat[(step / 2) % arpPat.length];
      if (arpIdx != null) {
        const note = chord[arpIdx % chord.length] * (inBar >= 8 ? 2 : 1);
        const pan = ((step / 2) % 2 === 0) ? -0.22 : 0.22;
        playVoice(ctx, note, 0.48, 0.1, 'triangle', 0.015, 0, pan, 0.32);
      }
    }
    step += 1;
  }

  return {
    start(world = 'midnight') {
      if (!reviewSoundOn) return;
      try {
        const ctx = reviewEnsureAudioCtx();
        if (!ctx) return;
        mood = reviewMoodForWorld(world);
        ensureGraph(ctx);
        const now = ctx.currentTime;
        filter.frequency.cancelScheduledValues(now);
        filter.frequency.setTargetAtTime(mood.cutoff, now, 0.25);
        master.gain.cancelScheduledValues(now);
        master.gain.setValueAtTime(Math.max(0.0001, master.gain.value), now);
        master.gain.linearRampToValueAtTime(mood.gain * 2.1, now + 0.7);
        if (!playing) {
          playing = true;
          step = 0;
          if (ctx.state === 'suspended') {
            ctx.resume().then(() => { if (playing && step === 0) tick(); }).catch(() => {});
          } else {
            tick();
          }
          timer = setInterval(tick, mood.stepMs);
        }
      } catch { /* audio optional */ }
    },
    setWorld(world = 'midnight') {
      const nextMood = reviewMoodForWorld(world);
      const stepChanged = nextMood.stepMs !== mood.stepMs;
      mood = nextMood;
      if (!playing || !reviewAudioCtx || !master || !filter) return;
      try {
        const now = reviewAudioCtx.currentTime;
        filter.frequency.cancelScheduledValues(now);
        filter.frequency.linearRampToValueAtTime(mood.cutoff, now + 0.6);
        master.gain.cancelScheduledValues(now);
        master.gain.linearRampToValueAtTime(mood.gain * 2.1, now + 0.6);
        if (stepChanged && timer) {
          clearInterval(timer);
          timer = setInterval(tick, mood.stepMs);
        }
      } catch { /* audio optional */ }
    },
    duck(durSec = 0.9) {
      if (!playing || !reviewAudioCtx || !master) return;
      try {
        const now = reviewAudioCtx.currentTime;
        master.gain.cancelScheduledValues(now);
        master.gain.setTargetAtTime(mood.gain * 0.45, now, 0.08);
        master.gain.setTargetAtTime(mood.gain, now + durSec, 0.25);
      } catch { /* audio optional */ }
    },
    stop() {
      playing = false;
      if (timer) { clearInterval(timer); timer = null; }
      if (reviewAudioCtx && master) {
        try {
          const now = reviewAudioCtx.currentTime;
          master.gain.cancelScheduledValues(now);
          master.gain.linearRampToValueAtTime(0.0001, now + 0.22);
        } catch { /* ignore */ }
      }
    },
  };
}

const REVIEW_ICONS = {
  soundOn: '<path d="M11 5L6 9H2v6h4l5 4V5z"/><path d="M15.5 8.5a5 5 0 0 1 0 7"/><path d="M18.5 5.5a9 9 0 0 1 0 13"/>',
  soundOff: '<path d="M11 5L6 9H2v6h4l5 4V5z"/><path d="M22 9l-6 6M16 9l6 6"/>',
  close: '<path d="M18 6L6 18M6 6l12 12"/>',
  prev: '<path d="M15 18l-6-6 6-6"/>',
  next: '<path d="M9 18l6-6-6-6"/>',
  play: '<polygon points="6 4 20 12 6 20 6 4" fill="currentColor" stroke="none"/>',
  pause: '<rect x="6" y="4" width="4" height="16" fill="currentColor" stroke="none"/><rect x="14" y="4" width="4" height="16" fill="currentColor" stroke="none"/>',
  replay: '<path d="M3 12a9 9 0 1 0 3-6.7L3 8"/><path d="M3 3v5h5"/>',
  download: '<path d="M12 3v12m0 0l-4-4m4 4l4-4"/><path d="M4 17v2a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-2"/>',
  bolt: '<polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2"/>',
  target: '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5"/><circle cx="12" cy="12" r="1.5" fill="currentColor"/>',
  rocket: '<path d="M4.5 16.5c-1.5 1.26-2 5-2 5s3.74-.5 5-2c.71-.84.7-2.13-.09-2.91a2.18 2.18 0 0 0-2.91-.09z"/><path d="M12 15l-3-3a22 22 0 0 1 2-3.95A12.88 12.88 0 0 1 22 2c0 2.72-.78 7.5-6 11a22.35 22.35 0 0 1-4 2z"/>',
  flame: '<path d="M12 2c.5 3.5-2.5 5.5-2.5 9a4.5 4.5 0 0 0 9 0c0-4-3-6.5-6.5-9z"/><path d="M12 14a2 2 0 0 0 2-2"/>',
  shield: '<path d="M12 2l8 4v6c0 5-3.5 9.2-8 10-4.5-.8-8-5-8-10V6l8-4z"/>',
  sparkle: '<path d="M12 2l2.2 6.8L21 11l-6.8 2.2L12 20l-2.2-6.8L3 11l6.8-2.2L12 2z"/>',
  compass: '<circle cx="12" cy="12" r="9"/><polygon points="16.24 7.76 14.12 14.12 7.76 16.24 9.88 9.88 16.24 7.76"/>',
  trophy: '<path d="M6 9H4a2 2 0 0 1-2-2V5h4M18 9h2a2 2 0 0 0 2-2V5h-4M6 4h12v6a6 6 0 0 1-12 0V4zM12 16v4M8 20h8"/>',
};

function reviewSvgIcon(name, size = 18) {
  const span = document.createElement('span');
  span.className = 'review-svg-icon';
  span.style.width = `${size}px`;
  span.style.height = `${size}px`;
  span.setAttribute('aria-hidden', 'true');
  span.innerHTML = `<svg viewBox="0 0 24 24" width="${size}" height="${size}" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">${REVIEW_ICONS[name] || REVIEW_ICONS.sparkle}</svg>`;
  return span;
}

function reviewEnsureCss() {
  if (document.querySelector('link[rel="stylesheet"][href="/styles/review.css"]')) return;
  const link = document.createElement('link');
  link.rel = 'stylesheet';
  link.href = '/styles/review.css';
  document.head.appendChild(link);
}

function reviewSfx(kind, durMs = 1200) {
  if (!reviewSoundOn) return;
  try {
    const ctx = reviewEnsureAudioCtx();
    if (!ctx) return;
    const now = ctx.currentTime;
    const playTone = (freq, start, dur, vol = 0.055, type = 'sine') => {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = type;
      osc.frequency.setValueAtTime(freq, start);
      gain.gain.setValueAtTime(0.0001, start);
      gain.gain.exponentialRampToValueAtTime(vol * 1.9, start + 0.015);
      gain.gain.exponentialRampToValueAtTime(0.0001, start + dur);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start(start);
      osc.stop(start + dur + 0.02);
    };
    if (kind === 'tick') playTone(620, now, 0.06, 0.035, 'triangle');
    else if (kind === 'goal') playTone(880, now, 0.11, 0.045, 'triangle');
    else if (kind === 'correct') {
      playTone(523.25, now, 0.14, 0.055);
      playTone(659.25, now + 0.08, 0.16, 0.055);
      playTone(783.99, now + 0.16, 0.24, 0.065);
    } else if (kind === 'fanfare') {
      reviewMusicCtl?.duck(0.95);
      playTone(392.0, now, 0.34, 0.05);
      playTone(493.88, now + 0.06, 0.36, 0.05);
      playTone(587.33, now + 0.12, 0.44, 0.055);
      playTone(783.99, now + 0.2, 0.56, 0.065);
    } else if (kind === 'riser') {
      const dur = Math.max(0.5, Number(durMs || 1200) / 1000);
      reviewMusicCtl?.duck(dur);
      const flt = ctx.createBiquadFilter();
      flt.type = 'lowpass';
      flt.frequency.setValueAtTime(220, now);
      flt.frequency.exponentialRampToValueAtTime(1800, now + dur);
      const gain = ctx.createGain();
      gain.gain.setValueAtTime(0.0001, now);
      gain.gain.linearRampToValueAtTime(0.08, now + dur * 0.85);
      gain.gain.exponentialRampToValueAtTime(0.0001, now + dur + 0.05);
      flt.connect(gain);
      gain.connect(ctx.destination);
      for (const [f0, f1] of [[146.83, 293.66], [220.0, 440.0]]) {
        const osc = ctx.createOscillator();
        osc.type = 'triangle';
        osc.frequency.setValueAtTime(f0, now);
        osc.frequency.exponentialRampToValueAtTime(f1, now + dur);
        osc.connect(flt);
        osc.start(now);
        osc.stop(now + dur + 0.06);
      }
    }
  } catch { /* audio optional */ }
}

function reviewFetchSeason(season) {
  const key = String(season);
  if (REVIEW_CACHE.has(key)) return REVIEW_CACHE.get(key);
  const req = fetch(`/data/review-${key}.json`)
    .then((res) => {
      if (!res.ok) throw new Error(`review-${key}.json ${res.status}`);
      return res.json();
    })
    .catch((err) => {
      REVIEW_CACHE.delete(key);
      throw err;
    });
  REVIEW_CACHE.set(key, req);
  return req;
}

function reviewStop() {
  reviewMusicCtl?.stop();
  if (reviewCleanup) {
    reviewCleanup();
    reviewCleanup = null;
  }
  document.documentElement.classList.remove('review-fullscreen-open');
  document.body.style.overflow = '';
}

function openSeasonReview({ league = null, team = null } = {}) {
  if (league && typeof showDivision === 'function') showDivision(league);
  state.reviewTeam = team ? String(team) : null;
  if (typeof openTool === 'function') openTool('review');
  else if (typeof openExplore === 'function') openExplore('review');
}

function reviewAnimateNumber(node, target, decimals = 0, lang = 'no', prefix = '', suffix = '') {
  const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  if (reduced || target == null || Number.isNaN(Number(target))) {
    node.textContent = `${prefix}${reviewFormatNum(target, decimals, lang)}${suffix}`;
    return;
  }
  const end = Number(target);
  const start = performance.now();
  const dur = 760;
  function step(now) {
    const p = Math.min(1, (now - start) / dur);
    const eased = 1 - (1 - p) ** 3;
    node.textContent = `${prefix}${reviewFormatNum(end * eased, decimals, lang)}${suffix}`;
    if (p < 1) requestAnimationFrame(step);
    else node.textContent = `${prefix}${reviewFormatNum(end, decimals, lang)}${suffix}`;
  }
  requestAnimationFrame(step);
}

function reviewCrestImg(teamId, name, cls = '') {
  const img = el('img', cls);
  img.src = `/logos/${teamId}.webp`;
  img.alt = name || '';
  img.loading = 'lazy';
  return img;
}

function reviewAttachHoloTilt(card, reducedMotion) {
  if (reducedMotion) return;
  card.addEventListener('pointermove', (e) => {
    const r = card.getBoundingClientRect();
    const px = (e.clientX - r.left) / Math.max(1, r.width);
    const py = (e.clientY - r.top) / Math.max(1, r.height);
    card.style.setProperty('--rx', `${((0.5 - py) * 14).toFixed(1)}deg`);
    card.style.setProperty('--ry', `${((px - 0.5) * 16).toFixed(1)}deg`);
    card.style.setProperty('--gx', `${Math.round(px * 100)}%`);
    card.style.setProperty('--gy', `${Math.round(py * 100)}%`);
  });
  card.addEventListener('pointerleave', () => {
    card.style.setProperty('--rx', '0deg');
    card.style.setProperty('--ry', '0deg');
    card.style.setProperty('--gx', '50%');
    card.style.setProperty('--gy', '50%');
  });
}

function reviewBuildSparklineSvg(values, color = '#22d3ee', width = 180, height = 46) {
  const svg = svgEl('svg', { class: 'review-chart-svg', viewBox: `0 0 ${width} ${height}`, 'aria-hidden': 'true' });
  if (!values || values.length < 2) return svg;
  const min = Math.min(...values);
  const max = Math.max(...values);
  const span = Math.max(1e-6, max - min);
  const pad = 4;
  const coords = values.map((v, i) => [
    pad + (i / (values.length - 1)) * (width - pad * 2),
    height - pad - ((v - min) / span) * (height - pad * 2),
  ]);
  const area = `${coords[0][0].toFixed(1)},${height - pad} ${coords.map(([x, y]) => `${x.toFixed(1)},${y.toFixed(1)}`).join(' ')} ${coords[coords.length - 1][0].toFixed(1)},${height - pad}`;
  svg.appendChild(svgEl('polygon', { points: area, style: `fill: ${color}; opacity: 0.16` }));
  svg.appendChild(svgEl('polyline', { class: 'review-svg-line', points: coords.map(([x, y]) => `${x.toFixed(1)},${y.toFixed(1)}`).join(' '), style: `stroke: ${color}` }));
  return svg;
}

function reviewBuildRadarSvg(radarVals, axisLabels, color = '#10b981') {
  const size = 230;
  const cx = size / 2;
  const cy = size / 2;
  const maxR = 76;
  const svg = svgEl('svg', { class: 'review-chart-svg review-radar-svg', viewBox: `0 0 ${size} ${size}`, role: 'img', 'aria-label': t('review.styles.title') });

  const ptAt = (idx, frac) => {
    const angle = -Math.PI / 2 + (idx / 5) * Math.PI * 2;
    return [cx + Math.cos(angle) * maxR * frac, cy + Math.sin(angle) * maxR * frac];
  };

  for (const ring of [0.33, 0.66, 1]) {
    const ringPts = Array.from({ length: 5 }, (_, i) => ptAt(i, ring).map((v) => v.toFixed(1)).join(',')).join(' ');
    svg.appendChild(svgEl('polygon', { points: ringPts, style: 'fill: none; stroke: rgba(255,255,255,0.14); stroke-width: 1' }));
  }

  for (let i = 0; i < 5; i += 1) {
    const [x, y] = ptAt(i, 1);
    svg.appendChild(svgEl('line', { x1: cx, y1: cy, x2: x, y2: y, style: 'stroke: rgba(255,255,255,0.12); stroke-width: 1' }));
    const [lx, ly] = ptAt(i, 1.24);
    const lbl = svgEl('text', { x: lx, y: ly + 3, 'text-anchor': 'middle', style: 'fill: #cbd5e1; font-size: 9.5px; font-weight: 700' });
    lbl.textContent = axisLabels[i] || '';
    svg.appendChild(lbl);
  }

  // League average dashed pentagon (0.5)
  const avgPts = Array.from({ length: 5 }, (_, i) => ptAt(i, 0.5).map((v) => v.toFixed(1)).join(',')).join(' ');
  svg.appendChild(svgEl('polygon', { points: avgPts, style: 'fill: none; stroke: rgba(255,255,255,0.34); stroke-width: 1.2; stroke-dasharray: 3 3' }));

  const vals = (radarVals && radarVals.length === 5) ? radarVals : [0.5, 0.5, 0.5, 0.5, 0.5];
  const polyPts = vals.map((v, i) => ptAt(i, 0.14 + Math.max(0, Math.min(1, v)) * 0.86).map((c) => c.toFixed(1)).join(',')).join(' ');
  svg.appendChild(svgEl('polygon', { points: polyPts, style: `fill: ${color}; fill-opacity: 0.28; stroke: ${color}; stroke-width: 2.5; stroke-linejoin: round` }));
  vals.forEach((v, i) => {
    const [px, py] = ptAt(i, 0.14 + Math.max(0, Math.min(1, v)) * 0.86);
    svg.appendChild(svgEl('circle', { cx: px, cy: py, r: 3.8, style: `fill: ${color}; stroke: #04150f; stroke-width: 1.4` }));
  });
  return svg;
}

function reviewDivisionEmblem(slug, size = 30) {
  const accent = slug === 'obosligaen' ? '#0a874d' : '#1f5eff';
  const span = document.createElement('span');
  span.className = 'review-svg-icon';
  span.style.width = `${size}px`;
  span.style.height = `${size}px`;
  span.setAttribute('aria-hidden', 'true');
  span.innerHTML = `<svg viewBox="0 0 32 32" width="${size}" height="${size}" fill="none"><rect x="1.5" y="1.5" width="29" height="29" rx="8" fill="#0b1529" stroke="${accent}" stroke-width="2.2"/><rect x="7" y="7" width="4.8" height="4.8" rx="1.1" fill="#f5c518"/><rect x="13.6" y="7" width="4.8" height="4.8" rx="1.1" fill="#ffffff" opacity=".4"/><rect x="20.2" y="7" width="4.8" height="4.8" rx="1.1" fill="#ffffff" opacity=".14"/><rect x="7" y="13.6" width="4.8" height="4.8" rx="1.1" fill="#ffffff" opacity=".4"/><rect x="13.6" y="13.6" width="4.8" height="4.8" rx="1.1" fill="#ffffff"/><rect x="20.2" y="13.6" width="4.8" height="4.8" rx="1.1" fill="#ffffff" opacity=".4"/><rect x="7" y="20.2" width="4.8" height="4.8" rx="1.1" fill="#ffffff" opacity=".14"/><rect x="13.6" y="20.2" width="4.8" height="4.8" rx="1.1" fill="#ffffff" opacity=".4"/><rect x="20.2" y="20.2" width="4.8" height="4.8" rx="1.1" fill="#ffffff"/></svg>`;
  return span;
}

function reviewSmoothPath(coords) {
  if (!coords || coords.length < 2) return '';
  let d = `M ${coords[0][0].toFixed(1)} ${coords[0][1].toFixed(1)}`;
  for (let i = 0; i < coords.length - 1; i += 1) {
    const p0 = coords[Math.max(0, i - 1)];
    const p1 = coords[i];
    const p2 = coords[i + 1];
    const p3 = coords[Math.min(coords.length - 1, i + 2)];
    const cp1x = p1[0] + (p2[0] - p0[0]) / 6;
    const cp1y = p1[1] + (p2[1] - p0[1]) / 6;
    const cp2x = p2[0] - (p3[0] - p1[0]) / 6;
    const cp2y = p2[1] - (p3[1] - p1[1]) / 6;
    d += ` C ${cp1x.toFixed(1)} ${cp1y.toFixed(1)}, ${cp2x.toFixed(1)} ${cp2y.toFixed(1)}, ${p2[0].toFixed(1)} ${p2[1].toFixed(1)}`;
  }
  return d;
}

function reviewBuildGoalHistoSvg(bins) {
  const w = 320;
  const h = 88;
  const labels = ["0–15'", "16–30'", "31–45'", "46–60'", "61–75'", "76–90+'"];
  const svg = svgEl('svg', { class: 'review-chart-svg review-histo-svg', viewBox: `0 0 ${w} ${h}`, role: 'img', 'aria-label': t('review.intro.byMinute') });
  const maxV = Math.max(1, ...bins);
  const slotW = w / bins.length;
  bins.forEach((v, i) => {
    const barW = slotW - 14;
    const barH = Math.max(8, (v / maxV) * 52);
    const x = i * slotW + 7;
    const y = 68 - barH;
    const isLate = i === bins.length - 1;
    const rect = svgEl('rect', {
      class: 'review-histo-bar',
      x, y, width: barW, height: barH, rx: 5,
      style: `fill: ${isLate ? '#fde047' : 'rgba(255,255,255,0.38)'}; animation-delay: ${i * 70}ms`,
    });
    svg.appendChild(rect);
    const valTxt = svgEl('text', { x: x + barW / 2, y: y - 4, 'text-anchor': 'middle', style: `fill: ${isLate ? '#fde047' : '#ffffff'}; font-size: 9.5px; font-weight: 800` });
    valTxt.textContent = String(v);
    svg.appendChild(valTxt);
    const lblTxt = svgEl('text', { x: x + barW / 2, y: 82, 'text-anchor': 'middle', style: 'fill: rgba(244,247,252,0.75); font-size: 8.2px; font-weight: 700' });
    lblTxt.textContent = labels[i];
    svg.appendChild(lblTxt);
  });
  return svg;
}

function reviewCreateMorphRadar(axisLabels, initialVals, initialColor, reducedMotion) {
  const size = 240;
  const cx = size / 2;
  const cy = size / 2;
  const maxR = 78;
  const svg = svgEl('svg', { class: 'review-chart-svg review-radar-svg', viewBox: `0 0 ${size} ${size}`, role: 'img', 'aria-label': t('review.styles.title') });

  const ptAt = (idx, frac) => {
    const angle = -Math.PI / 2 + (idx / 5) * Math.PI * 2;
    return [cx + Math.cos(angle) * maxR * frac, cy + Math.sin(angle) * maxR * frac];
  };

  for (const ring of [0.33, 0.66, 1]) {
    const ringPts = Array.from({ length: 5 }, (_, i) => ptAt(i, ring).map((v) => v.toFixed(1)).join(',')).join(' ');
    svg.appendChild(svgEl('polygon', { points: ringPts, style: 'fill: none; stroke: rgba(255,255,255,0.14); stroke-width: 1' }));
  }
  for (let i = 0; i < 5; i += 1) {
    const [x, y] = ptAt(i, 1);
    svg.appendChild(svgEl('line', { x1: cx, y1: cy, x2: x, y2: y, style: 'stroke: rgba(255,255,255,0.12); stroke-width: 1' }));
    const [lx, ly] = ptAt(i, 1.24);
    const lbl = svgEl('text', { x: lx, y: ly + 3, 'text-anchor': 'middle', style: 'fill: #cbd5e1; font-size: 9.5px; font-weight: 700' });
    lbl.textContent = axisLabels[i] || '';
    svg.appendChild(lbl);
  }
  const avgPts = Array.from({ length: 5 }, (_, i) => ptAt(i, 0.5).map((v) => v.toFixed(1)).join(',')).join(' ');
  svg.appendChild(svgEl('polygon', { points: avgPts, style: 'fill: none; stroke: rgba(255,255,255,0.34); stroke-width: 1.2; stroke-dasharray: 3 3' }));

  const poly = svgEl('polygon', { style: `fill: ${initialColor}; fill-opacity: 0.28; stroke: ${initialColor}; stroke-width: 2.6; stroke-linejoin: round` });
  svg.appendChild(poly);
  const dots = Array.from({ length: 5 }, () => {
    const c = svgEl('circle', { r: 4, style: `fill: ${initialColor}; stroke: #04150f; stroke-width: 1.4` });
    svg.appendChild(c);
    return c;
  });

  let curVals = (initialVals && initialVals.length === 5) ? [...initialVals] : [0.5, 0.5, 0.5, 0.5, 0.5];
  let rafId = null;

  function apply(vals, color) {
    const pts = vals.map((v, i) => {
      const [px, py] = ptAt(i, 0.14 + Math.max(0, Math.min(1, v)) * 0.86);
      dots[i].setAttribute('cx', px.toFixed(1));
      dots[i].setAttribute('cy', py.toFixed(1));
      dots[i].style.fill = color;
      return `${px.toFixed(1)},${py.toFixed(1)}`;
    }).join(' ');
    poly.setAttribute('points', pts);
    poly.style.fill = color;
    poly.style.stroke = color;
  }

  apply(curVals, initialColor);

  return {
    svg,
    morphTo(targetVals, nextColor) {
      const end = (targetVals && targetVals.length === 5) ? [...targetVals] : [0.5, 0.5, 0.5, 0.5, 0.5];
      if (rafId) { cancelAnimationFrame(rafId); rafId = null; }
      if (reducedMotion) {
        curVals = end;
        apply(curVals, nextColor);
        return;
      }
      const startVals = [...curVals];
      const startTime = performance.now();
      const dur = 300;
      const step = (now) => {
        const p = Math.min(1, (now - startTime) / dur);
        const e = 1 - (1 - p) ** 3;
        curVals = startVals.map((sv, i) => sv + (end[i] - sv) * e);
        apply(curVals, nextColor);
        if (p < 1) rafId = requestAnimationFrame(step);
        else { curVals = end; rafId = null; }
      };
      rafId = requestAnimationFrame(step);
    },
    destroy() { if (rafId) cancelAnimationFrame(rafId); },
  };
}

function reviewTransitionFor(slide) {
  if (!slide) return 'glide';
  if (slide.world === 'paper' || slide.world === 'gold' || slide.world === 'cardyellow') return 'circle';
  if (slide.type === 'opener' || slide.type === 'champion' || slide.type === 'match_replay' || slide.type === 'club_intro') return 'zoom';
  if (slide.type === 'luck_heist' || slide.type === 'styles' || slide.type === 'players' || slide.type === 'club_radar') return 'curtain';
  return 'glide';
}

function reviewBuildRaceSvg(raceData, activeIndex, mode = 'prob', animateLines = true) {
  const w = 340;
  const h = 166;
  const pad = { top: 14, right: 16, bottom: 22, left: 28 };
  const svg = svgEl('svg', { class: 'review-chart-svg', viewBox: `0 0 ${w} ${h}`, role: 'img', 'aria-label': t('review.slide.titleRace') });
  const colors = ['#f5c518', '#1f5eff', '#22d3ee', '#ff3b46', '#a855f7'];
  const n = Math.max(2, raceData.dates.length);
  const defs = svgEl('defs');
  colors.forEach((col, ci) => {
    const grad = svgEl('linearGradient', { id: `rev-rg-${ci}`, x1: '0', y1: '0', x2: '0', y2: '1' });
    grad.append(
      svgEl('stop', { offset: '0%', 'stop-color': col, 'stop-opacity': '0.32' }),
      svgEl('stop', { offset: '100%', 'stop-color': col, 'stop-opacity': '0.0' })
    );
    defs.appendChild(grad);
  });
  svg.appendChild(defs);

  const ticks = mode === 'pos' ? [[0, '#1'], [0.5, '#4'], [1, '#8']] : [[1, '100%'], [0.5, '50%'], [0, '0%']];
  for (const [frac, label] of ticks) {
    const y = mode === 'pos'
      ? pad.top + frac * (h - pad.top - pad.bottom)
      : pad.top + (1 - frac) * (h - pad.top - pad.bottom);
    svg.appendChild(svgEl('line', { x1: pad.left, x2: w - pad.right, y1: y, y2: y, style: 'stroke: rgba(255,255,255,0.1); stroke-width: 1' }));
    const lbl = svgEl('text', { x: 2, y: y + 3, style: 'fill: #9aa9c4; font-size: 9px; font-weight: 700' });
    lbl.textContent = label;
    svg.appendChild(lbl);
  }

  raceData.series.forEach((s, idx) => {
    const color = colors[idx % colors.length];
    const vals = mode === 'pos' ? (s.positions || []) : (s.probs || []);
    const coords = vals.map((v, i) => {
      const x = pad.left + (i / (n - 1)) * (w - pad.left - pad.right);
      const y = mode === 'pos'
        ? pad.top + (Math.min(8, Math.max(1, Number(v || 8)) - 1) / 7) * (h - pad.top - pad.bottom)
        : pad.top + (1 - Math.max(0, Math.min(1, Number(v || 0)))) * (h - pad.top - pad.bottom);
      return [x, y];
    });
    if (coords.length < 2) return;
    const lineD = reviewSmoothPath(coords);
    if (mode === 'prob') {
      const areaD = `${lineD} L ${coords[coords.length - 1][0].toFixed(1)} ${(h - pad.bottom).toFixed(1)} L ${coords[0][0].toFixed(1)} ${(h - pad.bottom).toFixed(1)} Z`;
      svg.appendChild(svgEl('path', { d: areaD, style: `fill: url(#rev-rg-${idx % colors.length})` }));
    }
    svg.appendChild(svgEl('path', { class: animateLines ? 'review-svg-line' : 'review-svg-line review-svg-line--static', d: lineD, style: `stroke: ${color}; stroke-width: ${idx === 0 ? 3 : 2}` }));
    if (activeIndex != null && coords[activeIndex]) {
      const [cx, cy] = coords[activeIndex];
      svg.appendChild(svgEl('circle', { cx, cy, r: 4.5, style: `fill: ${color}; stroke: #060d1c; stroke-width: 1.5` }));
    }
  });

  if (activeIndex != null) {
    const vx = pad.left + (activeIndex / (n - 1)) * (w - pad.left - pad.right);
    svg.appendChild(svgEl('line', { x1: vx, x2: vx, y1: pad.top, y2: h - pad.bottom, style: 'stroke: rgba(255,255,255,0.38); stroke-dasharray: 3 3; stroke-width: 1.2' }));
  }
  return svg;
}

function reviewBuildClubMountainSvg(club, accent, activeIdx = null, animateLines = true) {
  const w = 340;
  const h = 152;
  const pad = { top: 14, right: 14, bottom: 20, left: 40 };
  const svg = svgEl('svg', { class: 'review-chart-svg', viewBox: `0 0 ${w} ${h}`, role: 'img', 'aria-label': t('review.club.mountain') });
  const traj = club.trajectory || [];
  if (traj.length < 2) return svg;
  const ratings = traj.map((p) => p.rating);
  const minR = Math.min(...ratings) - 10;
  const maxR = Math.max(...ratings) + 10;
  const span = Math.max(1, maxR - minR);

  for (const [val, yPos] of [[Math.round(maxR), pad.top + 4], [Math.round(minR), h - pad.bottom]]) {
    const lbl = svgEl('text', { x: 2, y: yPos, style: 'fill: #9aa9c4; font-size: 9px; font-weight: 700' });
    lbl.textContent = String(val);
    svg.appendChild(lbl);
  }

  const coords = traj.map((p, i) => [
    pad.left + (i / (traj.length - 1)) * (w - pad.left - pad.right),
    pad.top + (1 - (p.rating - minR) / span) * (h - pad.top - pad.bottom),
  ]);
  const lineD = reviewSmoothPath(coords);
  const areaD = `${lineD} L ${coords[coords.length - 1][0].toFixed(1)} ${(h - pad.bottom).toFixed(1)} L ${coords[0][0].toFixed(1)} ${(h - pad.bottom).toFixed(1)} Z`;
  svg.appendChild(svgEl('path', { d: areaD, style: `fill: ${accent}; opacity: 0.22` }));
  svg.appendChild(svgEl('path', { class: animateLines ? 'review-svg-line' : 'review-svg-line review-svg-line--static', d: lineD, style: `stroke: ${accent}; stroke-width: 2.8` }));

  const maxIdx = ratings.indexOf(Math.max(...ratings));
  const minIdx = ratings.indexOf(Math.min(...ratings));
  if (maxIdx >= 0) svg.appendChild(svgEl('circle', { cx: coords[maxIdx][0], cy: coords[maxIdx][1], r: 4, style: 'fill: #f5c518; stroke: #060d1c; stroke-width: 1.4' }));
  if (minIdx >= 0) svg.appendChild(svgEl('circle', { cx: coords[minIdx][0], cy: coords[minIdx][1], r: 4, style: 'fill: #ff3b46; stroke: #060d1c; stroke-width: 1.4' }));

  if (activeIdx != null && coords[activeIdx]) {
    svg.appendChild(svgEl('line', { x1: coords[activeIdx][0], x2: coords[activeIdx][0], y1: pad.top, y2: h - pad.bottom, style: 'stroke: rgba(255,255,255,0.35); stroke-dasharray: 3 3' }));
    svg.appendChild(svgEl('circle', { cx: coords[activeIdx][0], cy: coords[activeIdx][1], r: 5, style: `fill: #ffffff; stroke: ${accent}; stroke-width: 2` }));
  }
  return svg;
}

function renderReview(report, body) {
  reviewEnsureCss();
  reviewStop();

  const lang = typeof currentLang !== 'undefined' ? currentLang : 'no';
  const root = el('div', 'review-root');
  body.replaceChildren(root);

  const activeSeason = REVIEW_SEASON;
  let activeLeague = state.league || 'eliteserien';
  let activeMode = state.reviewTeam ? 'club' : 'gate';
  let activeTeamId = state.reviewTeam || null;
  let bundle = null;
  let slideIdx = 0;
  let lastSlideIdx = 0;
  let slides = [];
  let timerId = null;
  let replayInterval = null;
  let suspenseTimer = null;
  let closeTimer = null;
  let activeRadarCtl = null;
  let activeMountainCtl = null;
  let paused = false;
  let closing = false;
  let storyCompleted = false;
  let backdrop = null;
  let ambientBackdrop = null;
  let gateBackdrop = null;
  let theaterPortal = null;

  const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  function clearTimers() {
    if (timerId) { clearTimeout(timerId); timerId = null; }
    if (replayInterval) { clearInterval(replayInterval); replayInterval = null; }
    if (suspenseTimer) { clearTimeout(suspenseTimer); suspenseTimer = null; }
    if (closeTimer) { clearTimeout(closeTimer); closeTimer = null; }
    if (activeRadarCtl) { activeRadarCtl.destroy(); activeRadarCtl = null; }
    if (activeMountainCtl) { activeMountainCtl.destroy(); activeMountainCtl = null; }
  }

  function destroyBackdrops() {
    clearTimers();
    if (backdrop) { backdrop.destroy(); backdrop = null; }
    if (ambientBackdrop) { ambientBackdrop.destroy(); ambientBackdrop = null; }
    if (gateBackdrop) { gateBackdrop.destroy(); gateBackdrop = null; }
    if (theaterPortal) { theaterPortal.remove(); theaterPortal = null; }
    document.documentElement.classList.remove('review-fullscreen-open');
    document.body.style.overflow = '';
  }

  const onKeyDown = (e) => {
    if (activeMode === 'gate') return;
    if (e.key === 'ArrowRight') { e.preventDefault(); goSlide(slideIdx + 1); }
    else if (e.key === 'ArrowLeft') { e.preventDefault(); goSlide(slideIdx - 1); }
    else if (e.key === ' ') { e.preventDefault(); togglePause(); }
    else if (e.key === 'Escape') { e.preventDefault(); exitToGate(); }
  };
  const onVis = () => {
    if (document.hidden && activeMode !== 'gate') {
      setPaused(true);
      reviewMusicCtl?.stop();
    } else if (!document.hidden && activeMode !== 'gate' && reviewSoundOn) {
      if (!reviewMusicCtl) reviewMusicCtl = reviewCreateMusicEngine();
      reviewMusicCtl.start(slides[slideIdx]?.world || 'midnight');
    }
  };
  const onResize = () => {
    backdrop?.resize();
    ambientBackdrop?.resize();
    gateBackdrop?.resize();
  };

  window.addEventListener('keydown', onKeyDown);
  document.addEventListener('visibilitychange', onVis);
  window.addEventListener('resize', onResize);

  reviewCleanup = () => {
    destroyBackdrops();
    window.removeEventListener('keydown', onKeyDown);
    document.removeEventListener('visibilitychange', onVis);
    window.removeEventListener('resize', onResize);
  };

  function reviewTrack(name, params = {}) {
    if (typeof track === 'function') track(name, params);
  }

  function activeClubName() {
    if (activeMode !== 'club' || !activeTeamId) return null;
    return leagueData()?.clubs?.[String(activeTeamId)]?.team || String(activeTeamId);
  }

  function leagueData() {
    return bundle?.leagues?.[activeLeague] || Object.values(bundle?.leagues || {})[0] || null;
  }

  function setPaused(next) {
    paused = next;
    const activeTrack = (theaterPortal || root).querySelector('.review-progress__track.is-active');
    if (activeTrack) activeTrack.classList.toggle('is-paused', paused);
    if (pauseBtnEl) {
      pauseBtnEl.replaceChildren(reviewSvgIcon(paused ? 'play' : 'pause', 15));
      pauseBtnEl.setAttribute('aria-label', t(paused ? 'review.resume' : 'review.pause'));
    }
    if (paused) { if (timerId) { clearTimeout(timerId); timerId = null; } }
    else scheduleAutoAdvance();
  }

  function togglePause() { setPaused(!paused); }

  function scheduleAutoAdvance() {
    if (timerId) { clearTimeout(timerId); timerId = null; }
    const s = slides[slideIdx];
    if (!s || !s.durationMs || s.interactive || paused || reducedMotion) return;
    timerId = setTimeout(() => {
      if (slideIdx < slides.length - 1) goSlide(slideIdx + 1);
    }, s.durationMs);
  }

  function exitToGate() {
    if (closing) return;
    if (!storyCompleted && slides.length) {
      const club = activeClubName();
      reviewTrack('review_exit', {
        mode: activeMode,
        league: activeLeague,
        season: activeSeason,
        slide: slides[slideIdx]?.id || '',
        slide_index: slideIdx + 1,
        total_slides: slides.length,
        pct: Math.round(((slideIdx + 1) / Math.max(1, slides.length)) * 100),
        ...(club ? { club } : {}),
      });
    }
    reviewMusicCtl?.stop();
    if (theaterPortal && !reducedMotion) {
      closing = true;
      clearTimers();
      theaterPortal.classList.add('is-closing');
      closeTimer = setTimeout(() => {
        closing = false;
        destroyBackdrops();
        activeMode = 'gate';
        activeTeamId = null;
        state.reviewTeam = null;
        renderCurrent();
      }, 240);
      return;
    }
    destroyBackdrops();
    activeMode = 'gate';
    activeTeamId = null;
    state.reviewTeam = null;
    renderCurrent();
  }

  function startStory(mode, teamId = null) {
    const ld = leagueData();
    if (!ld) return;
    activeMode = mode;
    activeTeamId = teamId;
    state.reviewTeam = teamId;
    slides = mode === 'club'
      ? reviewBuildClubSlides(ld, teamId)
      : reviewBuildLeagueSlides(ld, reviewReadPredictSummary());
    slideIdx = 0;
    lastSlideIdx = 0;
    paused = false;
    closing = false;
    storyCompleted = false;
    const club = activeClubName();
    reviewTrack('review_start', {
      mode,
      league: activeLeague,
      season: activeSeason,
      ...(club ? { club } : {}),
    });
    reviewSfx('tick');
    renderCurrent();
  }

  function goSlide(nextIdx) {
    if (nextIdx < 0 || closing) return;
    if (nextIdx >= slides.length) {
      exitToGate();
      return;
    }
    if (replayInterval) { clearInterval(replayInterval); replayInterval = null; }
    if (suspenseTimer) { clearTimeout(suspenseTimer); suspenseTimer = null; }
    if (activeRadarCtl) { activeRadarCtl.destroy(); activeRadarCtl = null; }
    if (activeMountainCtl) { activeMountainCtl.destroy(); activeMountainCtl = null; }
    lastSlideIdx = slideIdx;
    slideIdx = nextIdx;
    paused = false;
    reviewSfx('tick');
    renderSlideInStage();
  }

  function renderGate() {
    destroyBackdrops();
    const ld = leagueData();
    if (!ld) {
      root.replaceChildren(el('p', 'explore-empty', t('review.empty')));
      return;
    }
    const gate = el('div', 'review-gate');
    const bgCanvas = el('canvas', 'review-gate__bg');
    gate.appendChild(bgCanvas);
    gate.appendChild(el('div', 'review-gate__watermark', '2026'));

    const top = el('div', 'review-gate__top');
    const titleWrap = el('div');
    const eye = el('span', 'review-gate__eyebrow');
    eye.append(reviewSvgIcon('sparkle', 14), el('span', '', t('review.eyebrow', { season: activeSeason })));
    titleWrap.appendChild(eye);
    titleWrap.appendChild(el('h2', 'review-gate__title', t('review.gate.title', { league: ld.meta.name, season: activeSeason })));
    titleWrap.appendChild(el('p', 'review-gate__sub', t('review.gate.sub')));
    top.appendChild(titleWrap);

    const ctrls = el('div', 'review-gate__controls');
    for (const slug of Object.keys(bundle.leagues || {})) {
      const btn = el('button', 'review-pill', bundle.leagues[slug].meta.name);
      btn.type = 'button';
      btn.setAttribute('aria-pressed', String(slug === activeLeague));
      btn.addEventListener('click', () => {
        activeLeague = slug;
        reviewTrack('review_interact', { widget: 'league_switch', league: slug });
        renderGate();
      });
      ctrls.appendChild(btn);
    }

    const soundBtn = el('button', 'review-pill');
    soundBtn.type = 'button';
    const syncSoundLabel = () => {
      soundBtn.replaceChildren(reviewSvgIcon(reviewSoundOn ? 'soundOn' : 'soundOff', 16), el('span', '', reviewSoundOn ? t('review.sound.on') : t('review.sound.off')));
      soundBtn.setAttribute('aria-pressed', String(reviewSoundOn));
    };
    syncSoundLabel();
    soundBtn.addEventListener('click', () => {
      reviewSoundOn = !reviewSoundOn;
      syncSoundLabel();
      if (reviewSoundOn) reviewSfx('tick');
    });
    ctrls.appendChild(soundBtn);
    top.appendChild(ctrls);
    gate.appendChild(top);

    const statsStrip = el('div', 'review-gate__stats');
    const addGateStat = (label, valNode) => {
      const item = el('div', 'review-gate__stat');
      item.append(el('span', 'review-gate__stat-label', label), valNode);
      statsStrip.appendChild(item);
    };
    addGateStat(t('review.gate.statMatches'), el('b', 'review-gate__stat-val', reviewFormatNum(ld.totals.matches, 0, lang)));
    addGateStat(t('review.gate.statGoals'), el('b', 'review-gate__stat-val', reviewFormatNum(ld.totals.goals, 0, lang)));
    addGateStat(t('review.gate.statAvg'), el('b', 'review-gate__stat-val', reviewFormatNum(ld.totals.goals_per_match, 2, lang)));
    if (ld.champion) {
      const champVal = el('b', 'review-gate__stat-val review-club-inline');
      champVal.append(reviewCrestImg(ld.champion.team_id, ld.champion.team, 'review-inline-crest'), el('span', '', ld.champion.team));
      addGateStat(t('review.poster.champion'), champVal);
    }
    gate.appendChild(statsStrip);

    const launch = el('div', 'review-gate__launch');
    const leagueBtn = el('button', 'review-launch-card');
    leagueBtn.type = 'button';
    const badge = el('span', 'review-launch-card__badge');
    badge.appendChild(reviewDivisionEmblem(activeLeague, 32));
    leagueBtn.appendChild(badge);
    const lText = el('span');
    lText.appendChild(el('span', 'review-launch-card__title', t('review.mode.league')));
    lText.appendChild(el('span', 'review-launch-card__meta', t('review.mode.leagueMeta', { league: ld.meta.name, n: ld.totals.matches })));
    const playBadge = el('span', 'review-launch-card__play');
    playBadge.appendChild(reviewSvgIcon('play', 16));
    leagueBtn.append(lText, playBadge);
    leagueBtn.addEventListener('click', () => startStory('league'));
    launch.appendChild(leagueBtn);

    const favId = typeof getFavoriteClub === 'function' ? getFavoriteClub() : null;
    if (favId && ld.clubs?.[favId]) {
      const favClub = ld.clubs[favId];
      const favBtn = el('button', 'review-launch-card review-launch-card--club');
      favBtn.type = 'button';
      favBtn.style.setProperty('--club-glow', reviewAccentColor(favId));
      favBtn.appendChild(reviewCrestImg(favId, favClub.team, 'review-launch-card__crest'));
      const fText = el('span');
      fText.appendChild(el('span', 'review-launch-card__title', t('review.mode.favClub', { team: favClub.team })));
      fText.appendChild(el('span', 'review-launch-card__meta', t('review.mode.clubMeta', { pos: favClub.position, pts: favClub.points })));
      const favPlayBadge = el('span', 'review-launch-card__play');
      favPlayBadge.appendChild(reviewSvgIcon('play', 16));
      favBtn.append(fText, favPlayBadge);
      favBtn.addEventListener('click', () => startStory('club', favId));
      launch.appendChild(favBtn);
    }
    gate.appendChild(launch);

    const clubsWrap = el('div');
    clubsWrap.appendChild(el('h3', 'review-gate__clubs-head', t('review.mode.pickClub')));
    const grid = el('div', 'review-club-grid');
    const orderedClubs = Object.values(ld.clubs || {}).sort((a, b) => a.position - b.position);
    for (const club of orderedClubs) {
      const btn = el('button', 'review-club-btn');
      btn.type = 'button';
      btn.dataset.rank = String(club.position);
      btn.style.setProperty('--club-glow', reviewAccentColor(club.team_id));
      btn.appendChild(el('span', 'review-club-btn__rank', `#${club.position}`));
      btn.appendChild(reviewCrestImg(club.team_id, club.team));
      btn.appendChild(el('span', 'review-club-btn__name', club.team));
      btn.appendChild(el('span', 'review-club-btn__meta', `${club.points}p · ${reviewFormatNum(club.rating, 0, lang)}`));
      btn.addEventListener('click', () => startStory('club', club.team_id));
      grid.appendChild(btn);
    }
    clubsWrap.appendChild(grid);
    gate.appendChild(clubsWrap);

    root.replaceChildren(gate);
    gateBackdrop = reviewCreateBackdrop(bgCanvas, { accent: '#1f5eff', world: 'midnight', reducedMotion });
  }

  function renderSlideBody(slide, container) {
    const ld = leagueData();
    const d = slide.data;
    const clubInline = (tid, text, cls = 'review-club-inline') => {
      const w = el('span', cls);
      if (tid) w.appendChild(reviewCrestImg(tid, text, 'review-inline-crest'));
      w.appendChild(el('span', '', text));
      return w;
    };
    const clubEyebrow = (tid, text, cls = 'review-eyebrow review-beat-1') => {
      const s = el('span', cls);
      if (tid) s.appendChild(reviewCrestImg(tid, text, 'review-eyebrow-crest'));
      s.appendChild(el('span', '', text));
      return s;
    };

    if (slide.type === 'opener') {
      setWatermark('2026');
      const box = el('div', 'review-opener');
      const ring = el('div', 'review-opener__ring review-beat-1');
      ring.appendChild(reviewDivisionEmblem(ld.meta.slug, 52));
      box.appendChild(ring);
      box.appendChild(el('span', 'review-eyebrow review-beat-2', `${ld.meta.name} · Wrapped`));
      box.appendChild(el('h2', 'review-headline review-beat-2', t('review.opener.title')));
      box.appendChild(el('p', 'review-lead review-beat-3', t('review.opener.sub', {
        matches: reviewFormatNum(ld.totals.matches, 0, lang),
        goals: reviewFormatNum(ld.totals.goals, 0, lang),
      })));
      const allClubs = Object.values(ld.clubs || {}).sort((a, b) => a.position - b.position);
      if (allClubs.length) {
        const parade = el('div', 'review-opener__crests review-beat-3');
        for (const c of allClubs) parade.appendChild(reviewCrestImg(c.team_id, c.team));
        box.appendChild(parade);
      }
      box.appendChild(el('span', 'review-badge review-beat-4', t('review.opener.tap')));
      const sndPill = el('button', `review-sound-cta review-beat-4${reviewSoundOn ? ' is-on' : ''}`);
      sndPill.type = 'button';
      const paintOpenerSound = () => {
        sndPill.classList.toggle('is-on', reviewSoundOn);
        const eq = el('span', 'review-eq');
        eq.append(el('i'), el('i'), el('i'));
        sndPill.replaceChildren(
          reviewSoundOn ? eq : reviewSvgIcon('soundOff', 15),
          el('span', '', reviewSoundOn ? t('review.sound.playing') : t('review.sound.enable'))
        );
      };
      paintOpenerSound();
      sndPill.addEventListener('click', (e) => {
        e.stopPropagation();
        toggleTheaterSound();
        paintOpenerSound();
      });
      box.appendChild(sndPill);
      container.appendChild(box);
      return;
    }

    if (slide.type === 'intro') {
      setWatermark(String(d.goals));
      container.appendChild(el('span', 'review-eyebrow review-beat-1', `${ld.meta.name} 2026`));
      container.appendChild(el('h2', 'review-headline review-beat-1', t('review.intro.title')));
      const hero = el('div', 'review-hero-num review-beat-2', '0');
      reviewAnimateNumber(hero, d.goals, 0, lang);
      container.appendChild(hero);
      const minsPerGoal = d.goals > 0 ? Math.round((d.matches * 90) / d.goals) : 30;
      container.appendChild(el('p', 'review-lead review-beat-2', `${t('review.intro.goalsSub', {
        matches: reviewFormatNum(d.matches, 0, lang),
        gpm: reviewFormatNum(d.goals_per_match, 2, lang),
      })} ${t('review.intro.everyMin', { m: minsPerGoal })}`));

      // Animated H / D / A split bar
      const tot = Math.max(1, d.home_wins + d.draws + d.away_wins);
      const splitWrap = el('div', 'review-split-wrap review-beat-3');
      const bar = el('div', 'review-split-bar');
      const sH = el('div', 'review-split-bar__seg'); sH.style.width = `${(d.home_wins / tot) * 100}%`; sH.style.background = '#1f5eff';
      const sD = el('div', 'review-split-bar__seg'); sD.style.width = `${(d.draws / tot) * 100}%`; sD.style.background = '#64748b';
      const sA = el('div', 'review-split-bar__seg'); sA.style.width = `${(d.away_wins / tot) * 100}%`; sA.style.background = '#ff3b46';
      bar.append(sH, sD, sA);
      const leg = el('div', 'review-split-legend');
      leg.append(
        el('span', '', `${t('review.intro.home')} ${reviewFormatPct(d.home_wins / tot, 0, lang)}`),
        el('span', '', `${t('review.intro.draw')} ${reviewFormatPct(d.draws / tot, 0, lang)}`),
        el('span', '', `${t('review.intro.away')} ${reviewFormatPct(d.away_wins / tot, 0, lang)}`)
      );
      splitWrap.append(bar, leg);
      container.appendChild(splitWrap);

      if (d.goal_bins?.length === 6) {
        const hBox = el('div', 'review-histo-box review-beat-4');
        const hHead = el('div', 'review-histo-head');
        hHead.append(
          el('span', '', t('review.intro.byMinute')),
          el('span', '', d.stoppage_goals ? t('review.intro.stoppage', { n: d.stoppage_goals }) : '')
        );
        hBox.append(hHead, reviewBuildGoalHistoSvg(d.goal_bins));
        container.appendChild(hBox);
      } else {
        const g = el('div', 'review-grid-2 review-beat-4');
        const t1 = el('div', 'review-stat-tile');
        t1.append(el('span', 'review-stat-tile__label', t('review.intro.totalXg')), el('b', 'review-stat-tile__val', reviewFormatNum(d.total_xg, 1, lang)));
        const t2 = el('div', 'review-stat-tile');
        t2.append(
          el('span', 'review-stat-tile__label', t('review.intro.bestRound')),
          el('b', 'review-stat-tile__val', d.biggest_round ? `${t('review.round')} ${d.biggest_round.round}` : '–'),
          el('span', 'review-stat-tile__sub', d.biggest_round ? t('review.intro.roundGoals', { n: d.biggest_round.goals }) : '')
        );
        g.append(t1, t2);
        container.appendChild(g);
      }
      return;
    }

    if (slide.type === 'eras') {
      container.appendChild(el('span', 'review-eyebrow review-beat-1', t('review.eras.eyebrow')));
      container.appendChild(el('h2', 'review-headline review-beat-1', t('review.eras.title')));
      container.appendChild(el('p', 'review-lead review-beat-2', t('review.eras.sub')));
      const colors = { spring: '#10b981', summer: '#f5c518', autumn: '#fb7185' };
      const list = el('div', 'review-era-list review-beat-3');
      for (const era of d) {
        if (!era.leader) continue;
        const card = el('div', 'review-era-card');
        card.style.setProperty('--era-color', colors[era.key] || '#22d3ee');
        const left = el('div', 'review-era-card__left');
        left.appendChild(reviewCrestImg(era.leader.team_id, era.leader.team));
        const txt = el('div', 'review-era-card__text');
        txt.append(el('span', 'review-stat-tile__label', t(`review.eras.${era.key}`)), el('b', 'review-stat-tile__val', era.leader.team));
        left.appendChild(txt);
        const right = el('div', 'review-era-card__right');
        right.append(
          el('b', 'review-stat-tile__val', `${reviewFormatNum(era.leader.ppg, 2, lang)}`),
          el('div', 'review-stat-tile__sub', t('review.eras.ppg'))
        );
        card.append(left, right);
        list.appendChild(card);
      }
      container.appendChild(list);
      return;
    }

    if (slide.type === 'quiz_odds') {
      container.appendChild(el('span', 'review-eyebrow review-beat-1', t('review.quiz.eyebrow')));
      container.appendChild(el('h2', 'review-headline review-beat-1', t('review.quiz.oddsTitle')));
      container.appendChild(el('p', 'review-lead review-beat-2', t('review.quiz.oddsLead')));
      const list = el('div', 'review-quiz-list review-beat-3');
      const fb = el('div', 'review-quiz-feedback');
      let answered = false;
      for (const opt of d.quiz_choices) {
        const btn = el('button', 'review-quiz-btn');
        btn.type = 'button';
        btn.append(reviewCrestImg(opt.team_id, opt.team), el('span', '', opt.team));
        btn.addEventListener('click', (e) => {
          e.stopPropagation();
          if (answered) return;
          answered = true;
          for (const b of list.querySelectorAll('button')) b.disabled = true;
          if (opt.is_winner) {
            btn.classList.add('is-correct');
            reviewSfx('correct');
            backdrop?.burstConfetti();
            fb.textContent = t('review.quiz.correctOdds', { team: opt.team, pre: reviewFormatNum(opt.pre_exp_pos, 1, lang), actual: opt.actual_pos });
          } else {
            btn.classList.add('is-wrong');
            const winOpt = d.quiz_choices.find((c) => c.is_winner);
            list.querySelectorAll('button').forEach((b, idx) => {
              if (d.quiz_choices[idx].is_winner) b.classList.add('is-correct');
            });
            fb.textContent = t('review.quiz.wrongOdds', { team: winOpt.team, pre: reviewFormatNum(winOpt.pre_exp_pos, 1, lang), actual: winOpt.actual_pos });
          }
          fb.classList.add('is-visible');
        });
        list.appendChild(btn);
      }
      container.append(list, fb);
      return;
    }

    if (slide.type === 'season_mountain') {
      container.appendChild(el('span', 'review-eyebrow review-beat-1', t('review.mountainSlide.eyebrow')));
      container.appendChild(el('h2', 'review-headline review-beat-1', t('review.mountainSlide.headline')));
      const hasMtn = Boolean(ld.mountain?.layers?.length);
      let mtnMode = hasMtn ? 'mountain' : 'pos';
      const tabs = el('div', 'review-tabs review-beat-2');
      const box = el('div', 'review-chart-box review-chart-box--mountain review-beat-2');
      const legendColors = ['#f5c518', '#1f5eff', '#22d3ee', '#ff3b46', '#a855f7'];
      const legRow = el('div', 'review-race-legend');
      (d.series || []).forEach((s, si) => {
        const item = el('span', 'review-race-legend__item');
        const dot = el('span', 'review-race-legend__dot');
        dot.style.background = legendColors[si % legendColors.length];
        item.append(dot, reviewCrestImg(s.team_id, s.team, 'review-legend-crest'), el('span', '', s.team));
        legRow.appendChild(item);
      });
      box.appendChild(legRow);
      let idx = Math.max(0, (d.dates?.length || 1) - 1);
      const chartSlot = el('div');
      const readout = el('p', 'review-mtn-readout');
      const scrub = el('input', 'review-scrubber');
      scrub.type = 'range';
      scrub.min = '0';
      scrub.max = String(Math.max(0, (d.dates?.length || 1) - 1));
      scrub.value = String(idx);
      scrub.setAttribute('aria-label', t('review.race.scrub'));
      scrub.addEventListener('pointerdown', (e) => e.stopPropagation());

      const orderedTeamIds = Object.values(ld.clubs || {}).sort((a, b) => a.position - b.position).map((c) => c.team_id);

      const draw = (animateSwap = false, animateLines = true) => {
        if (activeMountainCtl) { activeMountainCtl.destroy(); activeMountainCtl = null; }
        const isMtn = mtnMode === 'mountain';
        legRow.hidden = isMtn;
        scrub.hidden = isMtn;
        readout.hidden = isMtn;
        if (isMtn) {
          activeMountainCtl = reviewMountRealMountain(chartSlot, {
            leagueSlug: activeLeague,
            season: activeSeason,
            orderedTeamIds,
            teamId: null,
            reducedMotion,
            embeddedMountain: ld.mountain || null,
          });
        } else {
          chartSlot.replaceChildren(reviewBuildRaceSvg(d, idx, 'pos', animateLines));
          readout.replaceChildren(el('span', 'review-nowrap', `${d.dates[idx]} — `));
          d.series.slice(0, 3).forEach((s, si) => {
            if (si > 0) readout.append(' · ');
            const valStr = `#${s.positions?.[idx] ?? '–'}`;
            readout.appendChild(el('span', 'review-nowrap', `${s.team} ${valStr}`));
          });
        }
        if (animateSwap && !reducedMotion) {
          chartSlot.classList.remove('is-tab-swap');
          void chartSlot.offsetWidth;
          chartSlot.classList.add('is-tab-swap');
        }
        for (const b of tabs.querySelectorAll('button')) b.classList.toggle('is-active', b.dataset.m === mtnMode);
      };
      const mtnTabs = [
        ...(hasMtn ? [['mountain', t('review.race.tabMountain')]] : []),
        ...(d.series?.length ? [['pos', t('review.race.tabPos')]] : []),
      ];
      for (const [mKey, lbl] of mtnTabs) {
        const b = el('button', 'review-tab', lbl);
        b.type = 'button';
        b.dataset.m = mKey;
        b.addEventListener('click', (e) => {
          e.stopPropagation();
          mtnMode = mKey;
          reviewTrack('review_interact', { widget: 'mountain_tab', value: mKey, mode: activeMode, league: activeLeague });
          draw(true, true);
        });
        tabs.appendChild(b);
      }
      draw(false, true);
      scrub.addEventListener('input', (e) => { e.stopPropagation(); idx = Number(scrub.value); draw(false, false); });
      box.append(chartSlot, scrub, readout);
      if (mtnTabs.length > 1) container.append(tabs);
      container.append(box);
      return;
    }

    if (slide.type === 'title_race') {
      container.appendChild(el('span', 'review-eyebrow review-beat-1', t('review.goldRace.eyebrow')));
      container.appendChild(el('h2', 'review-headline review-beat-1', t('review.goldRace.headline')));
      const box = el('div', 'review-chart-box review-chart-box--mountain review-beat-2');
      const legendColors = ['#f5c518', '#1f5eff', '#22d3ee', '#ff3b46', '#a855f7'];
      const legRow = el('div', 'review-race-legend');
      const legVals = [];
      d.series.forEach((s, si) => {
        const item = el('span', 'review-race-legend__item');
        const dot = el('span', 'review-race-legend__dot');
        dot.style.background = legendColors[si % legendColors.length];
        const valSpan = el('span', 'review-race-legend__val');
        legVals.push({ s, valSpan });
        item.append(dot, reviewCrestImg(s.team_id, s.team, 'review-legend-crest'), el('span', '', s.team), valSpan);
        legRow.appendChild(item);
      });
      const dateSpan = el('span', 'review-race-legend__date');
      legRow.appendChild(dateSpan);
      box.appendChild(legRow);
      let idx = d.dates.length - 1;
      const chartSlot = el('div');
      const scrub = el('input', 'review-scrubber');
      scrub.type = 'range';
      scrub.min = '0';
      scrub.max = String(Math.max(0, d.dates.length - 1));
      scrub.value = String(idx);
      scrub.setAttribute('aria-label', t('review.race.scrub'));
      scrub.addEventListener('pointerdown', (e) => e.stopPropagation());

      const draw = (animateLines = true) => {
        chartSlot.replaceChildren(reviewBuildRaceSvg(d, idx, 'prob', animateLines));
        dateSpan.textContent = d.dates[idx];
        for (const { s, valSpan } of legVals) {
          valSpan.textContent = reviewFormatPct(s.probs[idx], 1, lang);
        }
      };
      draw(true);
      scrub.addEventListener('input', (e) => { e.stopPropagation(); idx = Number(scrub.value); draw(false); });
      box.append(chartSlot, scrub);
      container.appendChild(box);

      const statsGrid = el('div', 'review-race-stats review-beat-3');
      if (d.winner && d.runner_up) {
        const card = el('div', 'review-race-stat');
        card.appendChild(el('span', 'review-race-stat__label', t('review.goldRace.duelLabel')));
        const val = el('div', 'review-race-stat__val');
        const duel = el('span', 'review-race-duel');
        duel.append(
          reviewCrestImg(d.winner.team_id, d.winner.team, 'review-badge-crest'),
          el('span', '', `${d.winner.points}p`),
          el('span', '', '–'),
          reviewCrestImg(d.runner_up.team_id, d.runner_up.team, 'review-badge-crest'),
          el('span', '', `${d.runner_up.points}p`),
        );
        val.appendChild(duel);
        const marginText = t('review.goldRace.marginSub', { margin: d.margin_pts ?? (d.winner.points - d.runner_up.points) })
          + (d.gap_to_third != null && d.gap_to_third >= 8 ? t('review.goldRace.gapThird', { gap: d.gap_to_third }) : '');
        card.append(val, el('span', 'review-race-stat__sub', marginText));
        statsGrid.appendChild(card);
      }
      if (d.lead_changes != null || d.days_at_top?.length) {
        const card = el('div', 'review-race-stat');
        card.appendChild(el('span', 'review-race-stat__label', t('review.goldRace.leadLabel')));
        card.appendChild(el('div', 'review-race-stat__val', t('review.goldRace.leadVal', { n: d.lead_changes ?? 0 })));
        if (d.days_at_top?.length) {
          const topStr = d.days_at_top.slice(0, 3).map((x) => `${x.team} ${x.days}`).join(' · ');
          card.appendChild(el('span', 'review-race-stat__sub', t('review.goldRace.daysAtTop', { list: topStr, n: d.matchdays ?? '–' })));
        }
        statsGrid.appendChild(card);
      }
      if (d.winner?.min_prob != null && d.runner_up?.peak_prob != null) {
        const card = el('div', 'review-race-stat');
        card.appendChild(el('span', 'review-race-stat__label', t('review.goldRace.swingLabel')));
        if (d.turning_point) {
          const tp = d.turning_point;
          const val = el('div', 'review-race-stat__val');
          if (tp.team_id) val.appendChild(reviewCrestImg(tp.team_id, tp.team, 'review-badge-crest'));
          val.appendChild(el('span', '', `${tp.team} ${reviewFormatSigned(tp.delta_prob * 100, 1, lang)}${lang === 'en' ? '' : ' '}pp`));
          card.appendChild(val);
        }
        card.appendChild(el('span', 'review-race-stat__sub', t('review.goldRace.swingSub', {
          winner: d.winner.team,
          min: reviewFormatPct(d.winner.min_prob, 1, lang),
          runner: d.runner_up.team,
          peak: reviewFormatPct(d.runner_up.peak_prob, 1, lang),
        })));
        statsGrid.appendChild(card);
      }
      if (d.h2h?.length) {
        const card = el('div', 'review-race-stat');
        card.appendChild(el('span', 'review-race-stat__label', t('review.goldRace.h2hLabel')));
        const h2hStr = d.h2h.map((m) => `${m.home_team} ${m.home_goals}–${m.away_goals} ${m.away_team}`).join(' · ');
        card.appendChild(el('div', 'review-race-stat__sub', h2hStr));
        statsGrid.appendChild(card);
      }
      if (statsGrid.children.length) container.appendChild(statsGrid);
      return;
    }

    if (slide.type === 'champion') {
      setWatermark(reviewFormatNum(d.rating, 0, lang));
      const staged = el('div', `review-staged${reducedMotion ? '' : ' is-hidden-stage'}`);
      const eye = el('span', 'review-eyebrow');
      eye.append(reviewSvgIcon('trophy', 15), el('span', '', ld.meta.finished ? t('review.champ.eyebrow') : t('review.champ.leader')));
      staged.appendChild(eye);
      const hero = el('div', 'review-crest-hero review-crest-hero--champ');
      const halo = el('div', 'review-crest-halo review-crest-halo--champ');
      halo.appendChild(reviewCrestImg(d.team_id, d.team, 'review-crest-hero__img review-crest-hero__img--champ'));
      hero.append(halo, el('h2', 'review-headline', d.team));
      if (d.all_time_elo_rank) {
        hero.appendChild(el('span', 'review-badge', t('review.champ.eloRank', { rank: d.all_time_elo_rank, total: d.all_time_teams })));
      }
      staged.appendChild(hero);
      const g = el('div', 'review-grid-2 review-champ-grid');
      const addTile = (lbl, val, sub) => {
        const tile = el('div', 'review-stat-tile');
        tile.append(el('span', 'review-stat-tile__label', lbl), el('b', 'review-stat-tile__val', val));
        if (sub) tile.appendChild(el('span', 'review-stat-tile__sub', sub));
        g.appendChild(tile);
      };
      addTile(t('review.points'), `${d.points}`, d.runner_up ? t('review.champ.margin', { n: d.runner_up.margin, team: d.runner_up.team }) : '');
      addTile('Elo', reviewFormatNum(d.rating, 0, lang), `${reviewFormatSigned(d.rating_change, 1, lang)} Elo`);
      if (d.played) {
        const winPct = reviewFormatPct((d.wins || 0) / Math.max(1, d.played), 1, lang);
        addTile(t('review.champ.record'), `${d.wins}–${d.draws}–${d.losses}`, t('review.champ.winPct', { pct: winPct }));
      }
      addTile(t('review.champ.gd'), reviewFormatSigned(d.gd, 0, lang), `${d.goals_for}–${d.goals_against}`);
      if (d.xg_diff != null) {
        addTile(t('review.champ.xgDiff'), reviewFormatSigned(d.xg_diff, 1, lang), `xG ${reviewFormatNum(d.xg_for, 1, lang)}–${reviewFormatNum(d.xg_against, 1, lang)}`);
      }
      if (d.clean_sheets != null) {
        const csSub = d.played ? t('review.champ.csSub', { n: d.played }) : '';
        addTile(t('review.champ.cleanSheets'), String(d.clean_sheets), csSub);
      }
      staged.appendChild(g);
      container.appendChild(staged);

      if (reducedMotion) {
        reviewSfx('fanfare');
      } else {
        const tease = el('div', 'review-suspense');
        tease.append(el('span', '', t('review.champ.tease')), el('div', 'review-suspense__bar'));
        container.appendChild(tease);
        reviewSfx('riser', 1400);
        suspenseTimer = setTimeout(() => {
          tease.classList.add('is-gone');
          staged.classList.remove('is-hidden-stage');
          reviewSfx('fanfare');
          backdrop?.burstConfetti(['#f5c518', reviewAccentColor(d.team_id), '#ffffff']);
        }, 1450);
      }
      return;
    }

    if (slide.type === 'streaks') {
      container.appendChild(el('span', 'review-eyebrow review-beat-1', t('review.streaks.eyebrow')));
      container.appendChild(el('h2', 'review-headline review-beat-1', t('review.streaks.title')));
      if (d.biggest_win) {
        const bw = d.biggest_win;
        const hero = el('div', 'review-streaks-hero review-beat-2');
        hero.appendChild(el('span', 'review-streaks-hero__eyebrow', t('review.streaks.biggestWin')));
        const row = el('div', 'review-streaks-hero__row');
        const s1 = el('div', 'review-streaks-hero__side');
        s1.append(reviewCrestImg(bw.home_id, bw.home), el('span', '', bw.home));
        const sc = el('div', 'review-streaks-hero__score', `${bw.home_goals}–${bw.away_goals}`);
        const s2 = el('div', 'review-streaks-hero__side');
        s2.append(el('span', '', bw.away), reviewCrestImg(bw.away_id, bw.away));
        row.append(s1, sc, s2);
        hero.appendChild(row);
        container.appendChild(hero);
      }
      const g = el('div', 'review-grid-2 review-beat-3');
      if (d.win_streak) {
        const t1 = el('div', 'review-stat-tile');
        const sub = el('span', 'review-stat-tile__sub review-club-inline review-club-inline--wrap');
        d.win_streak.teams.forEach((x, xi) => {
          if (xi > 0) sub.appendChild(el('span', '', '&'));
          sub.append(reviewCrestImg(x.team_id, x.team, 'review-inline-crest'), el('span', '', x.team));
        });
        t1.append(
          el('span', 'review-stat-tile__label', t('review.streaks.winStreak')),
          el('b', 'review-stat-tile__val', `${d.win_streak.length} ${t('review.streaks.inARow')}`),
          sub
        );
        g.appendChild(t1);
      }
      if (d.unbeaten) {
        const t2 = el('div', 'review-stat-tile');
        t2.append(
          el('span', 'review-stat-tile__label', t('review.streaks.unbeaten')),
          el('b', 'review-stat-tile__val', `${d.unbeaten.length} ${t('review.streaks.matches')}`),
          clubInline(d.unbeaten.team_id, d.unbeaten.team, 'review-stat-tile__sub review-club-inline')
        );
        g.appendChild(t2);
      }
      if (d.home_king && d.away_king) {
        const t3 = el('div', 'review-stat-tile');
        const mkRow = (tag, k) => {
          const r = el('span', 'review-streaks-king-row review-club-inline');
          r.append(el('span', 'review-streaks-king-tag', tag), el('span', 'review-streaks-king-name', k.team), el('span', 'review-streaks-king-pts', `${k.points}p`));
          return r;
        };
        t3.append(
          el('span', 'review-stat-tile__label', t('review.streaks.homeAway')),
          mkRow(lang === 'en' ? 'H' : 'H', d.home_king),
          mkRow(lang === 'en' ? 'A' : 'B', d.away_king)
        );
        g.appendChild(t3);
      }
      if (d.clean_sheets) {
        const t4 = el('div', 'review-stat-tile');
        t4.append(
          el('span', 'review-stat-tile__label', t('review.streaks.cleanSheets')),
          el('b', 'review-stat-tile__val', String(d.clean_sheets.count)),
          clubInline(d.clean_sheets.team_id, d.clean_sheets.team, 'review-stat-tile__sub review-club-inline')
        );
        g.appendChild(t4);
      }
      container.appendChild(g);
      return;
    }

    if (slide.type === 'luck_table') {
      container.appendChild(el('span', 'review-eyebrow review-beat-1', t('review.luckTable.eyebrow')));
      container.appendChild(el('h2', 'review-headline review-beat-1', t('review.luckTable.title')));
      container.appendChild(el('p', 'review-lead review-beat-2', t('review.luckTable.sub')));
      const rows = (Array.isArray(d.rows) && d.rows.length) ? d.rows : [...(d.top || []), ...(d.bottom || [])];
      const maxAbs = Math.max(1, ...rows.map((r) => Math.abs(r.diff)));
      const head = el('div', 'review-luck-head review-beat-2');
      head.append(el('span', '', '#'), el('span', '', t('review.luckTable.colClub')), el('span', '', ''), el('span', 'review-luck-val', t('review.luckTable.colDiff')));
      const list = el('div', 'review-luck-list review-beat-3');
      for (let ri = 0; ri < rows.length; ri += 1) {
        const r = rows[ri];
        const row = el('div', 'review-luck-row');
        const rank = el('span', 'review-luck-rank', String(ri + 1));
        const club = el('div', 'review-luck-club');
        club.append(reviewCrestImg(r.team_id, r.team), el('span', '', r.team));
        const track = el('div', 'review-luck-track');
        track.appendChild(el('span', 'review-luck-spine'));
        const bar = el('span', `review-luck-bar ${r.diff >= 0 ? 'review-luck-bar--pos' : 'review-luck-bar--neg'}`);
        bar.style.width = `${Math.min(50, (Math.abs(r.diff) / maxAbs) * 48)}%`;
        bar.style.animationDelay = `${ri * 35}ms`;
        track.appendChild(bar);
        const val = el('span', 'review-luck-val', reviewFormatSigned(r.diff, 1, lang));
        val.style.color = r.diff >= 0 ? '#059669' : '#dc2626';
        row.append(rank, club, track, val);
        list.appendChild(row);
      }
      container.append(head, list);
      return;
    }

    if (slide.type === 'movers') {
      container.appendChild(el('span', 'review-eyebrow review-beat-1', t('review.movers.eyebrow')));
      container.appendChild(el('h2', 'review-headline review-beat-1', t('review.movers.title')));
      for (const [labelKey, item, color] of [['review.movers.riser', d.riser, '#10b981'], ['review.movers.faller', d.faller, '#ff3b46']]) {
        const card = el('div', 'review-stat-tile review-beat-2');
        const head = el('div', 'review-topbar');
        const left = el('div', 'review-topbar__meta');
        left.append(reviewCrestImg(item.team_id, item.team, 'review-tile-crest'), el('span', '', item.team));
        head.append(left, el('b', '', `${reviewFormatSigned(item.rating_change, 1, lang)} Elo`));
        card.append(el('span', 'review-stat-tile__label', t(labelKey)), head, reviewBuildSparklineSvg(item.sparkline, color));
        container.appendChild(card);
      }
      if (d.upset) {
        const upBadge = el('div', 'review-badge review-beat-3');
        upBadge.append(
          reviewCrestImg(d.upset.home_id, d.upset.home, 'review-badge-crest'),
          el('span', '', t('review.movers.upset', {
            home: d.upset.home, hg: d.upset.home_goals, ag: d.upset.away_goals, away: d.upset.away, gain: reviewFormatSigned(d.upset.rating_gain, 1, lang),
          })),
          reviewCrestImg(d.upset.away_id, d.upset.away, 'review-badge-crest')
        );
        container.appendChild(upBadge);
      }
      return;
    }

    if (slide.type === 'luck_heist') {
      const h = d.heist;
      container.appendChild(el('span', 'review-eyebrow review-beat-1', t('review.heist.eyebrow')));
      container.appendChild(el('h2', 'review-headline review-beat-1', t('review.heist.title')));
      container.appendChild(el('p', 'review-lead review-beat-2', t('review.heist.xgLine', {
        home: h.home, hxg: reviewFormatNum(h.home_xg, 2, lang),
        away: h.away, axg: reviewFormatNum(h.away_xg, 2, lang),
      })));

      // xG clash split bar with club crests
      const sumXg = Math.max(0.1, h.home_xg + h.away_xg);
      const splitWrap = el('div', 'review-split-wrap review-beat-2');
      const duel = el('div', 'review-heist-duel');
      const hSide = el('div', 'review-heist-duel__side');
      hSide.append(reviewCrestImg(h.home_id, h.home), el('span', '', `${h.home} (${reviewFormatNum(h.home_xg, 2, lang)})`));
      const aSide = el('div', 'review-heist-duel__side');
      aSide.append(el('span', '', `(${reviewFormatNum(h.away_xg, 2, lang)}) ${h.away}`), reviewCrestImg(h.away_id, h.away));
      duel.append(hSide, aSide);
      const bar = el('div', 'review-split-bar');
      const b1 = el('div', 'review-split-bar__seg'); b1.style.width = `${(h.home_xg / sumXg) * 100}%`; b1.style.background = '#1f5eff';
      const b2 = el('div', 'review-split-bar__seg'); b2.style.width = `${(h.away_xg / sumXg) * 100}%`; b2.style.background = '#ff3b46';
      bar.append(b1, b2);
      splitWrap.append(duel, bar);
      container.appendChild(splitWrap);

      const scratch = el('div', 'review-scratch review-beat-3');
      const ans = el('div', 'review-scratch__answer');
      const scoreRow = el('div', 'review-scratch__score-row');
      scoreRow.append(
        reviewCrestImg(h.home_id, h.home, 'review-scratch__crest'),
        el('div', 'review-scratch__score', `${h.home_goals}–${h.away_goals}`),
        reviewCrestImg(h.away_id, h.away, 'review-scratch__crest')
      );
      ans.append(
        scoreRow,
        el('div', 'review-stat-tile__sub', `${h.home} – ${h.away} (${h.date})`)
      );
      scratch.appendChild(ans);
      const revBtn = el('button', 'review-pill review-beat-3', t('review.heist.revealBtn'));
      revBtn.type = 'button';
      let heistRevealed = false;
      const ctl = reviewAttachScratchCanvas(scratch, {
        label: t('review.heist.scratchHint'),
        onReveal: () => {
          revBtn.classList.add('review-keep-hidden');
          reviewSfx('correct');
          if (!heistRevealed) {
            heistRevealed = true;
            reviewTrack('review_interact', { widget: 'scratch_reveal', league: activeLeague });
          }
        },
      });
      revBtn.addEventListener('click', (e) => { e.stopPropagation(); ctl.revealAll(); });
      container.append(scratch, revBtn);

      if (d.luckiest && d.unluckiest) {
        const g = el('div', 'review-grid-2 review-beat-4');
        const t1 = el('div', 'review-stat-tile');
        t1.append(el('span', 'review-stat-tile__label', t('review.heist.luckiest')), clubInline(d.luckiest.team_id, d.luckiest.team, 'review-stat-tile__val review-club-inline'), el('span', 'review-stat-tile__sub', `${reviewFormatSigned(d.luckiest.diff, 1, lang)} ${t('review.ptsShort')}`));
        const t2 = el('div', 'review-stat-tile');
        t2.append(el('span', 'review-stat-tile__label', t('review.heist.unluckiest')), clubInline(d.unluckiest.team_id, d.unluckiest.team, 'review-stat-tile__val review-club-inline'), el('span', 'review-stat-tile__sub', `${reviewFormatSigned(d.unluckiest.diff, 1, lang)} ${t('review.ptsShort')}`));
        g.append(t1, t2);
        container.appendChild(g);
      }
      return;
    }

    if (slide.type === 'match_replay') {
      const m = d.wildest;
      setWatermark(`${m.home_goals}–${m.away_goals}`);
      container.appendChild(el('span', 'review-eyebrow review-beat-1', t('review.drama.eyebrow')));
      container.appendChild(el('h2', 'review-headline review-beat-1', t('review.drama.title')));

      const tabSpecs = [
        ['wildest', t('review.drama.tabWildest'), d.wildest],
        ['comeback', t('review.drama.tabComeback'), d.comeback],
        ['upset', t('review.drama.tabUpset'), d.upset],
      ].filter(([, , item]) => Boolean(item));
      let activeKey = tabSpecs[0][0];
      const tabs = el('div', 'review-tabs review-beat-2');
      const boardSlot = el('div', 'review-beat-3');

      const renderReplayBoard = (animateSwap = false) => {
        if (replayInterval) { clearInterval(replayInterval); replayInterval = null; }
        const item = tabSpecs.find(([k]) => k === activeKey)[2];
        const board = el('div', `review-replay-board${animateSwap && !reducedMotion ? ' is-tab-swap' : ''}`);

        const head = el('div', 'review-replay-head');
        const clock = el('span', 'review-replay-clock', "0'");
        const ratingVal = item.score != null
          ? `${reviewFormatNum(reviewExcitementScale(item.score), 1, lang)} / 10`
          : (activeKey === 'comeback' ? item.date : `+${reviewFormatNum(item.rating_gain, 1, lang)} Elo`);
        head.append(clock, el('span', 'review-badge', ratingVal));

        const scoreRow = el('div', 'review-replay-scoreline');
        const homeSide = el('div', 'review-replay-team');
        homeSide.append(reviewCrestImg(item.home_id, item.home), el('span', '', item.home));
        const digits = el('div', 'review-replay-digits', '0 – 0');
        const awaySide = el('div', 'review-replay-team');
        awaySide.append(reviewCrestImg(item.away_id, item.away), el('span', '', item.away));
        scoreRow.append(homeSide, digits, awaySide);

        const metaText = activeKey === 'upset' && item.rating_gain != null
          ? `${item.date} · ${item.winner} +${reviewFormatNum(item.rating_gain, 1, lang)} Elo`
          : item.date;
        const metaLine = metaText ? el('div', 'review-replay-meta', metaText) : null;

        // Live Momentum Wave (synced to 0' -> 90' replay clock)
        const momVals = Array.isArray(item.momentum) && item.momentum.length ? item.momentum : [];
        const momBars = [];
        let momWrap = null;
        if (momVals.length) {
          momWrap = el('div', 'review-momentum');
          momWrap.setAttribute('aria-label', t('review.drama.momentum'));
          momWrap.appendChild(el('span', 'review-momentum__axis'));
          momVals.forEach((v, bi) => {
            const col = el('div', 'review-momentum__col');
            const barEl = el('span', `review-momentum__bar ${v >= 0 ? 'is-home' : 'is-away'}`);
            const pct = Math.max(8, Math.min(100, Math.abs(Number(v) || 0)));
            barEl.style.height = `${pct * 0.5}%`;
            col.appendChild(barEl);
            momWrap.appendChild(col);
            momBars.push({ min: ((bi + 1) / momVals.length) * 94, el: barEl });
          });
        }

        const bar = el('div', 'review-replay-bar');
        const fill = el('div', 'review-replay-bar__fill');
        bar.appendChild(fill);
        const timeline = Array.isArray(item.goals_timeline) ? item.goals_timeline : [];
        const pips = timeline.map((raw) => {
          const min = Math.min(95, Math.max(1, Math.abs(Number(raw) || 0)));
          const pip = el('span', `review-replay-pip${Number(raw) < 0 ? ' is-away' : ''}`);
          pip.style.left = `${(min / 95) * 100}%`;
          bar.appendChild(pip);
          return { min, isHome: Number(raw) >= 0, pip, triggered: false };
        });

        // Cards strip (Home vs Away yellows & reds)
        let cardsRow = null;
        if (Array.isArray(item.cards) && item.cards.length >= 4) {
          const [hy, ay, hr, ar] = item.cards;
          cardsRow = el('div', 'review-replay-cards');
          const mkSide = (yCnt, rCnt) => {
            const s = el('span', 'review-replay-cards__side');
            s.append(el('span', 'review-card-dot review-card-dot--y'), el('span', '', String(yCnt)));
            if (rCnt > 0) s.append(el('span', 'review-card-dot review-card-dot--r'), el('span', '', String(rCnt)));
            return s;
          };
          cardsRow.append(mkSide(hy, hr), el('span', 'review-replay-cards__lbl', t('review.drama.cards')), mkSide(ay, ar));
        }

        const feed = el('div', 'review-replay-feed');
        const replayBtn = el('button', 'review-pill');
        replayBtn.type = 'button';
        replayBtn.append(reviewSvgIcon('replay', 15), el('span', '', t('review.drama.replay')));

        // One match minute per tick; the first run waits a beat after the slide opens.
        const REPLAY_TICK_MS = 85;
        const runReplay = (delayMs = 0) => {
          if (replayInterval) { clearInterval(replayInterval); replayInterval = null; }
          if (reducedMotion || (!pips.length && !momBars.length)) {
            clock.textContent = 'FT';
            digits.textContent = `${item.home_goals} – ${item.away_goals}`;
            fill.style.width = '100%';
            pips.forEach((p) => p.pip.classList.add('is-shown'));
            momBars.forEach((b) => b.el.classList.add('is-lit'));
            feed.replaceChildren(...pips.map((p) => el('span', `review-goal-chip${p.isHome ? '' : ' is-away'}`, `${p.min}'`)));
            return;
          }
          let curMin = 0;
          let hg = 0;
          let ag = 0;
          pips.forEach((p) => { p.triggered = false; p.pip.classList.remove('is-shown'); });
          momBars.forEach((b) => b.el.classList.remove('is-lit'));
          feed.replaceChildren();
          digits.textContent = '0 – 0';
          fill.style.width = '0%';
          const tick = () => {
            curMin += 1;
            clock.textContent = `${Math.min(90, curMin)}'`;
            fill.style.width = `${Math.min(100, (curMin / 95) * 100)}%`;
            for (const b of momBars) {
              if (curMin >= b.min) b.el.classList.add('is-lit');
            }
            for (const p of pips) {
              if (!p.triggered && curMin >= p.min) {
                p.triggered = true;
                p.pip.classList.add('is-shown');
                if (p.isHome) {
                  hg += 1;
                  homeSide.classList.add('is-goal');
                  setTimeout(() => homeSide.classList.remove('is-goal'), 320);
                } else {
                  ag += 1;
                  awaySide.classList.add('is-goal');
                  setTimeout(() => awaySide.classList.remove('is-goal'), 320);
                }
                digits.textContent = `${hg} – ${ag}`;
                feed.appendChild(el('span', `review-goal-chip${p.isHome ? '' : ' is-away'}`, `${p.min}'`));
                reviewSfx('goal');
              }
            }
            if (curMin >= 96) {
              clearInterval(replayInterval);
              replayInterval = null;
              digits.textContent = `${item.home_goals} – ${item.away_goals}`;
              clock.textContent = "FT";
            }
          };
          // A timeout and an interval share one id pool, so clearInterval stops either.
          if (delayMs > 0) {
            replayInterval = setTimeout(() => { replayInterval = setInterval(tick, REPLAY_TICK_MS); }, delayMs);
          } else {
            replayInterval = setInterval(tick, REPLAY_TICK_MS);
          }
        };

        replayBtn.addEventListener('click', (e) => { e.stopPropagation(); runReplay(); });
        board.append(head, scoreRow);
        if (metaLine) board.appendChild(metaLine);
        if (momWrap) board.appendChild(momWrap);
        board.append(bar);
        if (cardsRow) board.appendChild(cardsRow);
        board.append(feed, replayBtn);
        boardSlot.replaceChildren(board);
        runReplay(animateSwap ? 0 : 500);
        for (const b of tabs.querySelectorAll('button')) b.classList.toggle('is-active', b.dataset.k === activeKey);
      };

      for (const [k, label] of tabSpecs) {
        const b = el('button', 'review-tab', label);
        b.type = 'button';
        b.dataset.k = k;
        b.addEventListener('click', (e) => { e.stopPropagation(); activeKey = k; renderReplayBoard(true); });
        tabs.appendChild(b);
      }
      renderReplayBoard(false);
      container.append(tabs, boardSlot);
      return;
    }

    if (slide.type === 'styles') {
      container.appendChild(el('span', 'review-eyebrow review-beat-1', t('review.styles.eyebrow')));
      container.appendChild(el('h2', 'review-headline review-beat-1', t('review.styles.title')));
      const axisLabels = [t('review.radar.press'), t('review.radar.poss'), t('review.radar.tilt'), t('review.radar.direct'), t('review.radar.threat')];
      const teamIds = Object.keys(d.by_team || {});
      let selTid = ld.champion?.team_id && d.by_team[ld.champion.team_id] ? ld.champion.team_id : teamIds[0];

      const chartBox = el('div', 'review-chart-box review-styles-box review-beat-2');
      const initSt = d.by_team[selTid];
      activeRadarCtl = reviewCreateMorphRadar(axisLabels, initSt?.radar, reviewAccentColor(selTid), reducedMotion);
      const pills = el('div', 'review-grid-3');
      const pPpda = el('div', 'review-stat-tile');
      const pPoss = el('div', 'review-stat-tile');
      const pXt = el('div', 'review-stat-tile');
      pills.append(pPpda, pPoss, pXt);
      const caption = el('p', 'review-lead review-styles-caption');
      chartBox.append(activeRadarCtl.svg, caption, pills);

      const strip = el('div', 'review-crest-strip review-beat-3');
      const showClub = () => {
        const c = ld.clubs?.[selTid];
        const st = d.by_team[selTid];
        if (!c || !st) return;
        activeRadarCtl.morphTo(st.radar, reviewAccentColor(selTid));
        caption.replaceChildren(reviewCrestImg(selTid, c.team, 'review-inline-crest'), el('span', '', `${c.team} — ${t(`review.arch.${c.archetype}`)}`));
        pPpda.title = t('review.styles.ppdaHint');
        pPpda.replaceChildren(
          el('span', 'review-stat-tile__label', t('review.styles.ppda')),
          el('b', 'review-stat-tile__val', reviewFormatNum(st.ppda, 1, lang)),
          el('span', 'review-stat-tile__hint', t('review.styles.ppdaHint'))
        );
        pPoss.replaceChildren(
          el('span', 'review-stat-tile__label', t('review.styles.poss')),
          el('b', 'review-stat-tile__val', reviewFormatPct(st.possession_pct / 100, 1, lang)),
          el('span', 'review-stat-tile__hint', t('review.styles.possHint'))
        );
        pXt.title = t('review.styles.xtHint');
        pXt.replaceChildren(
          el('span', 'review-stat-tile__label', t('review.styles.xt')),
          el('b', 'review-stat-tile__val', reviewFormatNum(st.xt, 2, lang)),
          el('span', 'review-stat-tile__hint', t('review.styles.xtHint'))
        );
        for (const chip of strip.querySelectorAll('button')) chip.classList.toggle('is-active', chip.dataset.tid === selTid);
      };
      for (const tid of teamIds) {
        const chip = el('button', 'review-crest-chip');
        chip.type = 'button';
        chip.dataset.tid = tid;
        chip.appendChild(reviewCrestImg(tid, ld.clubs?.[tid]?.team || tid));
        chip.addEventListener('click', (e) => { e.stopPropagation(); selTid = tid; showClub(); });
        strip.appendChild(chip);
      }
      showClub();
      container.append(chartBox, strip);
      return;
    }

    if (slide.type === 'quiz_mvp') {
      const winner = d.mvp_quiz.find((p) => p.is_winner) || d.mvp_quiz[0];
      container.appendChild(el('span', 'review-eyebrow review-beat-1', t('review.quiz.eyebrow')));
      container.appendChild(el('h2', 'review-headline review-beat-1', t('review.quiz.mvpTitle')));
      const hint = el('div', 'review-holo-card review-holo-card--compact review-beat-2');
      hint.append(
        el('span', 'review-stat-tile__label', t('review.quiz.mvpSilhouette')),
        el('b', 'review-stat-tile__val', `${winner.goals} ${t('review.players.goals')} · ${winner.assists} ${t('review.players.assists')} · VAEP ${reviewFormatNum(winner.vaep, 2, lang)}`),
        el('span', 'review-stat-tile__sub', `${t('review.players.ratingAvg')}: ${reviewFormatNum(winner.rating, 2, lang)}`)
      );
      container.appendChild(hint);

      const list = el('div', 'review-quiz-list review-beat-3');
      const fb = el('div', 'review-quiz-feedback');
      let answered = false;
      for (const cand of d.mvp_quiz) {
        const btn = el('button', 'review-quiz-btn');
        btn.type = 'button';
        btn.append(reviewCrestImg(cand.team_id, cand.team), el('span', '', `${cand.name} (${cand.team})`));
        btn.addEventListener('click', (e) => {
          e.stopPropagation();
          if (answered) return;
          answered = true;
          for (const b of list.querySelectorAll('button')) b.disabled = true;
          if (cand.is_winner) {
            btn.classList.add('is-correct');
            reviewSfx('correct');
            backdrop?.burstConfetti(['#f5c518', '#a855f7', '#22d3ee', '#ffffff']);
            fb.textContent = t('review.quiz.mvpRight', { name: cand.name, team: cand.team });
          } else {
            btn.classList.add('is-wrong');
            list.querySelectorAll('button').forEach((b, i) => {
              if (d.mvp_quiz[i].is_winner) b.classList.add('is-correct');
            });
            fb.textContent = t('review.quiz.mvpWrong', { name: winner.name, team: winner.team });
          }
          fb.classList.add('is-visible');
        });
        list.appendChild(btn);
      }
      container.append(list, fb);
      return;
    }

    if (slide.type === 'players') {
      container.appendChild(el('span', 'review-eyebrow review-beat-1', t('review.players.eyebrow')));
      container.appendChild(el('h2', 'review-headline review-beat-1', t('review.players.title')));
      let pIdx = 0;
      const tabs = el('div', 'review-tabs review-tabs--scroll review-beat-2');
      const cardSlot = el('div', 'review-beat-3');

      const foilColors = { mvp: '#f5c518', scorer: '#fb923c', dribbler: '#ec4899', ballwinner: '#10b981', keeper: '#3b82f6' };
      const drawPlayer = (animate = false) => {
        const p = d.awards[pIdx];
        const card = el('div', `review-holo-card${animate && !reducedMotion ? ' is-tab-swap' : ''}`);
        card.style.setProperty('--card-foil', foilColors[p.key] || '#f5c518');
        card.appendChild(reviewCrestImg(p.team_id, '', 'review-holo-card__wm'));
        reviewAttachHoloTilt(card, reducedMotion);
        const head = el('div', 'review-topbar');
        const left = el('div', 'review-topbar__meta');
        left.append(reviewCrestImg(p.team_id, p.team, 'review-tile-crest'), el('span', '', p.team));
        head.append(left, el('span', 'review-badge', `${reviewFormatNum(p.rating, 2, lang)} / 10`));
        card.append(head, el('b', 'review-headline', p.name));
        const stats3 = el('div', 'review-grid-3');
        const pctBadge = (pct) => {
          if (pct == null) return '';
          return pct >= 50 ? t('review.players.topPct', { n: Math.max(1, 100 - pct) }) : t('review.players.pct', { n: pct });
        };
        const addPStat = (lbl, val, hintText = '') => {
          const s = el('div', 'review-stat-tile');
          if (hintText) s.title = hintText;
          s.append(el('span', 'review-stat-tile__label', lbl), el('b', 'review-stat-tile__val', val));
          if (hintText) s.appendChild(el('span', 'review-stat-tile__hint', hintText));
          stats3.appendChild(s);
        };
        if (p.key === 'keeper') {
          addPStat(t('review.players.apps'), String(p.apps), pctBadge(p.pcts?.apps));
          addPStat(t('review.players.gpr'), reviewFormatSigned(p.gpr, 2, lang), pctBadge(p.pcts?.gpr));
          addPStat(t('review.players.mins'), reviewFormatNum(p.mins, 0, lang), pctBadge(p.pcts?.mins));
        } else if (p.key === 'scorer') {
          addPStat(t('review.players.goals'), String(p.goals), pctBadge(p.pcts?.goals));
          addPStat('xG', reviewFormatNum(p.xg, 1, lang), pctBadge(p.pcts?.xg));
          addPStat(t('review.players.xgDiff'), reviewFormatSigned((p.goals || 0) - (p.xg || 0), 1, lang), pctBadge(p.pcts?.xg_diff));
        } else if (p.key === 'dribbler') {
          addPStat(t('review.players.dribbles'), String(p.drb_won || 0), pctBadge(p.pcts?.drb_won));
          addPStat(t('review.players.drbPct'), reviewFormatPct(p.drb_att ? (p.drb_won || 0) / p.drb_att : 0, 0, lang));
          addPStat(t('review.players.duels'), String(p.dw || 0), pctBadge(p.pcts?.dw));
        } else if (p.key === 'ballwinner') {
          addPStat(t('review.players.recoveries'), String(p.rec || 0), pctBadge(p.pcts?.rec));
          addPStat(t('review.players.tackles'), String(p.tkl || 0), pctBadge(p.pcts?.tkl));
          addPStat(t('review.players.interceptions'), String(p.intr || 0), pctBadge(p.pcts?.intr));
        } else {
          addPStat(t('review.players.goals'), String(p.goals), pctBadge(p.pcts?.goals));
          addPStat(t('review.players.assists'), String(p.assists), pctBadge(p.pcts?.assists));
          addPStat(t('review.players.vaep'), reviewFormatNum(p.vaep, 2, lang), pctBadge(p.pcts?.vaep) || t('review.players.vaepHint'));
        }
        card.appendChild(stats3);
        if (p.best_matches?.length) {
          const fHead = el('div', 'review-form-head');
          fHead.append(el('span', '', t('review.players.bestMatchesLabel')));
          const list = el('div', 'review-best-matches');
          for (const m of p.best_matches) {
            const row = el('div', 'review-best-match');
            if (m.home_id && m.away_id) {
              const fix = el('div', 'review-best-match__fixture');
              const hSide = el('span', 'review-best-match__side review-best-match__side--home');
              hSide.append(reviewCrestImg(m.home_id, m.home, 'review-best-match__crest'), el('span', 'review-best-match__name', m.home));
              const score = el('span', 'review-best-match__score', `${m.home_goals}–${m.away_goals}`);
              const aSide = el('span', 'review-best-match__side review-best-match__side--away');
              aSide.append(el('span', 'review-best-match__name', m.away), reviewCrestImg(m.away_id, m.away, 'review-best-match__crest'));
              fix.append(hSide, score, aSide);
              row.appendChild(fix);
            } else {
              if (m.opp_id) row.appendChild(reviewCrestImg(m.opp_id, m.opp, 'review-best-match__crest'));
              row.appendChild(el('span', 'review-best-match__opp', t('review.players.vsOpp', { opp: m.opp || '–' })));
            }
            const rCls = typeof lineupRatingClass === 'function'
              ? lineupRatingClass(m.rating)
              : (m.rating >= 9 ? 'is-elite' : m.rating >= 8 ? 'is-great' : m.rating >= 7 ? 'is-good' : m.rating >= 6 ? 'is-mid' : 'is-low');
            row.appendChild(el('b', `review-best-match__rat ${rCls}`, reviewFormatNum(m.rating, 2, lang)));
            list.appendChild(row);
          }
          card.append(fHead, list);
        }
        cardSlot.replaceChildren(card);
        for (const b of tabs.querySelectorAll('button')) b.classList.toggle('is-active', Number(b.dataset.i) === pIdx);
      };

      d.awards.forEach((p, i) => {
        const b = el('button', 'review-tab', t(`review.players.award.${p.key}`));
        b.type = 'button';
        b.dataset.i = String(i);
        b.addEventListener('click', (e) => {
          e.stopPropagation();
          pIdx = i;
          reviewTrack('review_interact', { widget: 'player_tab', value: d.awards[i]?.key || String(i), league: activeLeague });
          drawPlayer(true);
        });
        tabs.appendChild(b);
      });
      drawPlayer();
      container.append(tabs, cardSlot);
      return;
    }

    if (slide.type === 'referees') {
      container.appendChild(el('span', 'review-eyebrow review-beat-1', t('review.refs.eyebrow')));
      container.appendChild(el('h2', 'review-headline review-beat-1', t('review.refs.title')));
      const fan = el('div', 'review-card-fan review-beat-2');
      fan.append(
        el('div', 'review-ref-card review-ref-card--yellow', String(d.total_yellows)),
        el('div', 'review-ref-card review-ref-card--red', String(d.total_reds))
      );
      container.appendChild(fan);

      let refMode = 'refs';
      const tabs = el('div', 'review-tabs review-beat-2');
      const gridSlot = el('div', 'review-grid-2 review-ref-grid review-beat-3');

      const drawRefGrid = (animate = false) => {
        gridSlot.replaceChildren();
        if (animate && !reducedMotion) {
          gridSlot.classList.remove('is-tab-swap');
          void gridSlot.offsetWidth;
          gridSlot.classList.add('is-tab-swap');
        }
        const pair = refMode === 'clubs' && d.dirtiest_club && d.cleanest_club
          ? [[t('review.refs.dirtiest'), d.dirtiest_club.team, d.dirtiest_club.cards_per_match, d.dirtiest_club.team_id], [t('review.refs.cleanest'), d.cleanest_club.team, d.cleanest_club.cards_per_match, d.cleanest_club.team_id]]
          : [[t('review.refs.strictest'), d.strictest?.name, d.strictest?.cards_per_match, null], [t('review.refs.mildest'), d.mildest?.name, d.mildest?.cards_per_match, null]];
        const maxCpm = Math.max(1, ...pair.map((p) => Number(p[2] || 0)));
        for (const [lbl, name, cpm, tid] of pair) {
          if (!name) continue;
          const tile = el('div', 'review-stat-tile');
          const meter = el('div', 'review-meter');
          const fill = el('div', 'review-meter__fill');
          fill.style.width = `${Math.min(100, (Number(cpm || 0) / maxCpm) * 100)}%`;
          meter.appendChild(fill);
          const nameEl = tid ? clubInline(tid, name, 'review-ref-name review-club-inline') : el('b', 'review-ref-name', name);
          tile.append(
            el('span', 'review-stat-tile__label', lbl),
            nameEl,
            el('span', 'review-stat-tile__sub', `${reviewFormatNum(cpm, 2, lang)} / ${t('review.match')}`),
            meter
          );
          gridSlot.appendChild(tile);
        }
        for (const b of tabs.querySelectorAll('button')) b.classList.toggle('is-active', b.dataset.m === refMode);
      };

      if (d.dirtiest_club && d.cleanest_club) {
        for (const [k, lbl] of [['refs', t('review.refs.tabRefs')], ['clubs', t('review.refs.tabClubs')]]) {
          const b = el('button', 'review-tab', lbl);
          b.type = 'button';
          b.dataset.m = k;
          b.addEventListener('click', (e) => { e.stopPropagation(); setPaused(true); refMode = k; drawRefGrid(true); });
          tabs.appendChild(b);
        }
        container.appendChild(tabs);
      }
      drawRefGrid();
      container.appendChild(gridSlot);
      return;
    }

    if (slide.type === 'bottom') {
      container.appendChild(el('span', 'review-eyebrow review-beat-1', t('review.bottom.eyebrow')));
      container.appendChild(el('h2', 'review-headline review-beat-1', t(d.promoted?.length ? 'review.bottom.titleObos' : 'review.bottom.title')));
      if (d.great_escape) {
        const esc = el('div', 'review-stat-tile review-beat-2');
        esc.append(
          el('span', 'review-stat-tile__label', t('review.bottom.escape')),
          clubInline(d.great_escape.team_id, d.great_escape.team, 'review-stat-tile__val review-club-inline'),
          el('span', 'review-stat-tile__sub', t('review.bottom.escapeSub', { pct: reviewFormatPct(d.great_escape.max_rel_prob, 1, lang), pos: d.great_escape.final_pos }))
        );
        container.appendChild(esc);
      }
      const g = el('div', 'review-grid-2 review-bottom-grid review-beat-3');
      const addRow = (r, label, wide = false) => {
        const tile = el('div', 'review-stat-tile');
        if (wide) tile.style.gridColumn = '1 / -1';
        tile.append(el('span', 'review-stat-tile__label', `#${r.position} · ${label}`), clubInline(r.team_id, r.team, 'review-stat-tile__val review-club-inline'), el('span', 'review-stat-tile__sub', `${r.points} ${t('review.ptsShort')}`));
        g.appendChild(tile);
      };
      for (const r of d.promoted || []) addRow(r, t('review.bottom.promoted'));
      if (d.playoff_spot) addRow(d.playoff_spot, t('review.bottom.playoff'), true);
      for (const r of d.relegated || []) addRow(r, t('review.bottom.relegated'));
      container.appendChild(g);
      return;
    }

    if (slide.type === 'predict') {
      container.appendChild(el('span', 'review-eyebrow review-beat-1', 'EliteTracker Predict'));
      container.appendChild(el('h2', 'review-headline review-beat-1', d ? t('review.predict.titleUser') : t('review.predict.pollTitle', { season: ld.next_season?.season ?? REVIEW_SEASON + 1 })));
      if (d) {
        const g = el('div', 'review-grid-2 review-beat-2');
        const t1 = el('div', 'review-stat-tile');
        t1.append(el('span', 'review-stat-tile__label', t('review.points')), el('b', 'review-stat-tile__val', d.score != null ? reviewFormatNum(d.score, 1, lang) : '–'));
        const t2 = el('div', 'review-stat-tile');
        t2.append(el('span', 'review-stat-tile__label', t('review.predict.rank')), el('b', 'review-stat-tile__val', d.rank != null ? `#${d.rank}` : '–'));
        g.append(t1, t2);
        container.appendChild(g);
        const btn = el('button', 'review-cta review-beat-3', t('review.predict.openBtn'));
        btn.type = 'button';
        btn.addEventListener('click', (e) => {
          e.stopPropagation();
          exitToGate();
          if (typeof switchView === 'function') switchView('predict');
        });
        container.appendChild(btn);
      } else {
        const next = ld.next_season;
        const nextSeason = next?.season ?? REVIEW_SEASON + 1;
        const top3 = next?.favourites?.length
          ? next.favourites
          : Object.values(ld.clubs || {}).sort((a, b) => a.position - b.position).slice(0, 3);
        if (next?.favourites?.length) {
          container.appendChild(el('p', 'review-lead review-beat-2', t('review.predict.pollLead', { league: ld.meta.name })));
        }
        const list = el('div', 'review-quiz-list review-beat-2');
        const fb = el('div', 'review-quiz-feedback');
        const pickKey = `review.pick${nextSeason}.${activeLeague}`;
        let savedPick = null;
        try { savedPick = localStorage.getItem(pickKey); } catch { /* ignore */ }
        if (savedPick) {
          fb.textContent = t('review.predict.pollPicked', { team: savedPick, season: nextSeason });
          fb.classList.add('is-visible');
        }
        for (const c of top3) {
          const optBtn = el('button', `review-quiz-btn${savedPick === c.team ? ' is-correct' : ''}`);
          optBtn.type = 'button';
          optBtn.append(reviewCrestImg(c.team_id, c.team), el('span', '', c.team));
          optBtn.addEventListener('click', (e) => {
            e.stopPropagation();
            try { localStorage.setItem(pickKey, c.team); } catch { /* ignore */ }
            for (const b of list.querySelectorAll('button')) b.classList.remove('is-correct');
            optBtn.classList.add('is-correct');
            reviewSfx('correct');
            backdrop?.burstConfetti([reviewAccentColor(c.team_id), '#f5c518', '#ffffff']);
            fb.textContent = t('review.predict.pollPicked', { team: c.team, season: nextSeason });
            fb.classList.add('is-visible');
          });
          list.appendChild(optBtn);
        }
        container.append(list, fb);
        if (next?.pending?.length) {
          container.appendChild(el('div', 'review-predict-note review-beat-3', t('review.predict.pollPending', { teams: next.pending.map((x) => x.team).join(', ') })));
        }
        container.appendChild(el('div', 'review-predict-note review-beat-3', t('review.predict.soon')));
      }
      return;
    }

    // --- Club Slides ---
    if (slide.type === 'club_intro') {
      setWatermark(`#${d.position}`);
      const staged = el('div', `review-staged${reducedMotion ? '' : ' is-hidden-stage'}`);
      const hero = el('div', 'review-crest-hero');
      const halo = el('div', 'review-crest-halo');
      halo.appendChild(reviewCrestImg(d.team_id, d.team, 'review-crest-hero__img'));
      hero.append(halo, el('span', 'review-eyebrow', `${ld.meta.name} 2026`), el('h2', 'review-headline', d.team));
      hero.appendChild(el('span', 'review-badge', t('review.club.verdict', { pos: d.position, pts: d.points })));
      staged.appendChild(hero);
      const g = el('div', 'review-grid-2');
      const t1 = el('div', 'review-stat-tile');
      t1.append(el('span', 'review-stat-tile__label', 'Elo'), el('b', 'review-stat-tile__val', reviewFormatNum(d.rating, 0, lang)), el('span', 'review-stat-tile__sub', `${reviewFormatSigned(d.rating_change, 1, lang)}`));
      const t2 = el('div', 'review-stat-tile');
      t2.append(el('span', 'review-stat-tile__label', t('review.club.record')), el('b', 'review-stat-tile__val', `${d.wins}–${d.draws}–${d.losses}`), el('span', 'review-stat-tile__sub', `${d.goals_for}:${d.goals_against}`));
      g.append(t1, t2);
      staged.appendChild(g);
      container.appendChild(staged);
      if (reducedMotion) {
        reviewSfx('fanfare');
      } else {
        const tease = el('div', 'review-suspense');
        tease.append(el('span', '', t('review.club.tease', { team: d.team })), el('div', 'review-suspense__bar'));
        container.appendChild(tease);
        reviewSfx('riser', 1050);
        suspenseTimer = setTimeout(() => {
          tease.classList.add('is-gone');
          staged.classList.remove('is-hidden-stage');
          reviewSfx('fanfare');
          backdrop?.burstConfetti([slide.accent, '#f5c518', '#ffffff']);
        }, 1100);
      }
      return;
    }

    if (slide.type === 'club_archetype') {
      const archEmojis = {
        pressing: '⚡', possession: '🎯', direct: '🚀', threat: '🔥',
        xg_thief: '🎩', unlucky: '😤', fortress: '🏰', rollercoaster: '🎢',
        entertainers: '🎆', wall: '🧱', steady: '🧭',
      };
      const staged = el('div', `review-staged${reducedMotion ? '' : ' is-hidden-stage'}`);
      staged.appendChild(el('span', 'review-eyebrow', t('review.club.archEyebrow')));
      const ring = el('div', 'review-opener__ring');
      ring.appendChild(el('span', 'review-arch-emoji', archEmojis[d.archetype] || '🧭'));
      staged.appendChild(ring);
      staged.appendChild(el('h2', 'review-headline', t(`review.arch.${d.archetype}`)));
      staged.appendChild(el('p', 'review-lead', t(`review.archDesc.${d.archetype}`)));
      const dna = el('div', 'review-grid-3');
      const d1 = el('div', 'review-stat-tile'); d1.append(el('span', 'review-stat-tile__label', t('review.predict.rank')), el('b', 'review-stat-tile__val', `#${d.position}`));
      const d2 = el('div', 'review-stat-tile'); d2.append(el('span', 'review-stat-tile__label', t('review.players.goals')), el('b', 'review-stat-tile__val', String(d.goals_for)));
      const d3 = el('div', 'review-stat-tile'); d3.append(el('span', 'review-stat-tile__label', 'ΔElo'), el('b', 'review-stat-tile__val', reviewFormatSigned(d.rating_change, 1, lang)));
      dna.append(d1, d2, d3);
      staged.appendChild(dna);
      container.appendChild(staged);
      if (!reducedMotion) {
        const tease = el('div', 'review-suspense');
        tease.append(el('span', '', t('review.club.archTease')), el('div', 'review-suspense__bar'));
        container.appendChild(tease);
        reviewSfx('riser', 1100);
        suspenseTimer = setTimeout(() => {
          tease.classList.add('is-gone');
          staged.classList.remove('is-hidden-stage');
          reviewSfx('correct');
        }, 1150);
      }
      return;
    }

    if (slide.type === 'club_eras') {
      container.appendChild(clubEyebrow(d.team_id, d.team));
      container.appendChild(el('h2', 'review-headline review-beat-1', t('review.eras.title')));
      const colors = { spring: '#10b981', summer: '#f5c518', autumn: '#fb7185' };
      const list = el('div', 'review-era-list review-beat-2');
      for (const era of d.eras) {
        const card = el('div', 'review-era-card');
        card.style.setProperty('--era-color', colors[era.key] || '#22d3ee');
        const left = el('div', 'review-era-card__text');
        left.append(el('span', 'review-stat-tile__label', t(`review.eras.${era.key}`)), el('b', 'review-stat-tile__val', `${era.wins}–${era.draws}–${era.losses}`));
        const right = el('div', 'review-era-card__right');
        right.append(el('b', 'review-stat-tile__val', reviewFormatNum(era.ppg, 2, lang)), el('div', 'review-stat-tile__sub', t('review.eras.ppg')));
        card.append(left, right);
        list.appendChild(card);
      }
      container.appendChild(list);
      return;
    }

    if (slide.type === 'club_quiz') {
      container.appendChild(el('span', 'review-eyebrow review-beat-1', t('review.quiz.eyebrow')));
      container.appendChild(el('h2', 'review-headline review-beat-1', t('review.club.quizTitle')));
      const list = el('div', 'review-quiz-list review-beat-2');
      const fb = el('div', 'review-quiz-feedback');
      let answered = false;
      for (const opt of d.quiz_choices) {
        const btn = el('button', 'review-quiz-btn');
        btn.type = 'button';
        const oppId = String(opt.match_id || '').split(':')[1] || '';
        if (oppId) btn.appendChild(reviewCrestImg(oppId, opt.label));
        btn.appendChild(el('span', '', `${opt.label} (${opt.date})`));
        btn.addEventListener('click', (e) => {
          e.stopPropagation();
          if (answered) return;
          answered = true;
          for (const b of list.querySelectorAll('button')) b.disabled = true;
          if (opt.is_winner) {
            btn.classList.add('is-correct');
            reviewSfx('correct');
            backdrop?.burstConfetti([slide.accent, '#f5c518', '#ffffff']);
            fb.textContent = t('review.club.quizRight', { gain: reviewFormatSigned(d.best_win?.rating_gain, 1, lang) });
          } else {
            btn.classList.add('is-wrong');
            list.querySelectorAll('button').forEach((b, idx) => {
              if (d.quiz_choices[idx].is_winner) b.classList.add('is-correct');
            });
            fb.textContent = t('review.club.quizWrong', { match: `${d.best_win?.score} vs ${d.best_win?.opponent}`, gain: reviewFormatSigned(d.best_win?.rating_gain, 1, lang) });
          }
          fb.classList.add('is-visible');
        });
        list.appendChild(btn);
      }
      container.append(list, fb);
      return;
    }

    if (slide.type === 'club_mountain') {
      container.appendChild(clubEyebrow(d.team_id, d.team));
      container.appendChild(el('h2', 'review-headline review-beat-1', t('review.club.mountain')));
      let clubMode = 'mountain';
      const tabs = el('div', 'review-tabs review-beat-2');
      const box = el('div', 'review-chart-box review-chart-box--club-mtn review-beat-2');
      let idx = d.trajectory.length - 1;
      const slot = el('div');
      const scrub = el('input', 'review-scrubber');
      scrub.type = 'range';
      scrub.min = '0';
      scrub.max = String(Math.max(0, d.trajectory.length - 1));
      scrub.value = String(idx);
      scrub.addEventListener('pointerdown', (e) => e.stopPropagation());
      const readout = el('p', 'review-mtn-readout');
      const orderedTeamIds = Object.values(ld.clubs || {}).sort((a, b) => a.position - b.position).map((c) => c.team_id);

      const draw = (animateLines = true) => {
        if (activeMountainCtl) { activeMountainCtl.destroy(); activeMountainCtl = null; }
        const isMtn = clubMode === 'mountain';
        scrub.hidden = isMtn;
        readout.hidden = isMtn;
        if (isMtn) {
          activeMountainCtl = reviewMountRealMountain(slot, {
            leagueSlug: activeLeague,
            season: activeSeason,
            orderedTeamIds,
            teamId: d.team_id,
            reducedMotion,
            embeddedMountain: ld.mountain || null,
          });
        } else {
          const pt = d.trajectory[idx];
          slot.replaceChildren(reviewBuildClubMountainSvg(d, slide.accent, idx, animateLines));
          readout.textContent = `${pt.date} · #${pt.pos} · Elo ${reviewFormatNum(pt.rating, 0, lang)}`;
        }
        for (const b of tabs.querySelectorAll('button')) b.classList.toggle('is-active', b.dataset.m === clubMode);
      };
      for (const [mKey, lbl] of [['mountain', t('review.club.tabMountain')], ['elo', t('review.club.tabElo')]]) {
        const b = el('button', 'review-tab', lbl);
        b.type = 'button';
        b.dataset.m = mKey;
        b.addEventListener('click', (e) => {
          e.stopPropagation();
          clubMode = mKey;
          reviewTrack('review_interact', { widget: 'mountain_tab', value: mKey, mode: activeMode, league: activeLeague });
          draw(true);
        });
        tabs.appendChild(b);
      }
      draw(true);
      scrub.addEventListener('input', (e) => { e.stopPropagation(); idx = Number(scrub.value); draw(false); });
      box.append(slot, scrub, readout);
      container.append(tabs, box);
      return;
    }

    if (slide.type === 'club_radar') {
      container.appendChild(clubEyebrow(d.team_id, d.team));
      container.appendChild(el('h2', 'review-headline review-beat-1', t('review.styles.eyebrow')));
      const axisLabels = [t('review.radar.press'), t('review.radar.poss'), t('review.radar.tilt'), t('review.radar.direct'), t('review.radar.threat')];
      const box = el('div', 'review-chart-box review-styles-box review-beat-2');
      box.appendChild(reviewBuildRadarSvg(d.radar, axisLabels, slide.accent));
      const st = ld.styles?.by_team?.[d.team_id];
      if (st) {
        const pills = el('div', 'review-grid-3');
        const p1 = el('div', 'review-stat-tile');
        p1.title = t('review.styles.ppdaHint');
        p1.append(el('span', 'review-stat-tile__label', t('review.styles.ppda')), el('b', 'review-stat-tile__val', reviewFormatNum(st.ppda, 1, lang)), el('span', 'review-stat-tile__hint', t('review.styles.ppdaHint')));
        const p2 = el('div', 'review-stat-tile');
        p2.append(el('span', 'review-stat-tile__label', t('review.styles.poss')), el('b', 'review-stat-tile__val', reviewFormatPct(st.possession_pct / 100, 1, lang)));
        const p3 = el('div', 'review-stat-tile');
        p3.title = t('review.styles.xtHint');
        p3.append(el('span', 'review-stat-tile__label', t('review.styles.xt')), el('b', 'review-stat-tile__val', reviewFormatNum(st.xt, 2, lang)), el('span', 'review-stat-tile__hint', t('review.styles.xtHint')));
        pills.append(p1, p2, p3);
        box.appendChild(pills);
      }
      container.appendChild(box);
      return;
    }

    if (slide.type === 'club_highs_lows') {
      container.appendChild(clubEyebrow(d.team_id, d.team));
      container.appendChild(el('h2', 'review-headline review-beat-1', t('review.club.highsLows')));
      const matchVal = (m) => {
        const row = el('b', 'review-stat-tile__val review-club-inline');
        row.append(
          reviewCrestImg(d.team_id, d.team, 'review-inline-crest'),
          el('span', '', `${m.score} vs`),
          reviewCrestImg(m.opponent_id, m.opponent, 'review-inline-crest'),
          el('span', '', m.opponent)
        );
        return row;
      };
      if (d.best_win) {
        const c1 = el('div', 'review-stat-tile review-beat-2');
        c1.append(el('span', 'review-stat-tile__label', t('review.club.bestWin')), matchVal(d.best_win), el('span', 'review-stat-tile__sub', `${reviewFormatSigned(d.best_win.rating_gain, 1, lang)} Elo · ${d.best_win.date}`));
        container.appendChild(c1);
      }
      if (d.worst_robbery) {
        const c2 = el('div', 'review-stat-tile review-beat-3');
        c2.append(el('span', 'review-stat-tile__label', t('review.club.worstRobbery')), matchVal(d.worst_robbery), el('span', 'review-stat-tile__sub', `xG ${reviewFormatNum(d.worst_robbery.team_xg, 2, lang)} – ${reviewFormatNum(d.worst_robbery.opp_xg, 2, lang)}`));
        container.appendChild(c2);
      }
      return;
    }

    if (slide.type === 'club_players') {
      container.appendChild(clubEyebrow(d.team_id, d.team));
      container.appendChild(el('h2', 'review-headline review-beat-1', t('review.club.topPlayers')));
      const top = d.top_players[0];
      if (top) {
        const card = el('div', 'review-holo-card review-holo-card--club review-beat-2');
        card.appendChild(reviewCrestImg(d.team_id, '', 'review-holo-card__wm'));
        reviewAttachHoloTilt(card, reducedMotion);
        card.append(
          clubInline(d.team_id, `${d.team} MVP`, 'review-stat-tile__label review-club-inline'),
          el('b', 'review-headline', top.name),
          el('p', 'review-lead', `${reviewFormatNum(top.rating, 2, lang)} / 10 · ${top.goals} ${t('review.players.goals')} · ${top.assists} ${t('review.players.assists')}`)
        );
        container.appendChild(card);
      }
      for (const p of d.top_players.slice(1, 3)) {
        const row = el('div', 'review-stat-tile review-club-player review-beat-3');
        row.append(el('b', 'review-stat-tile__val', p.name), el('span', 'review-stat-tile__sub', `${reviewFormatNum(p.rating, 2, lang)} / 10 · ${p.goals} ${t('review.players.goals')} · ${p.assists} ${t('review.players.assists')}`));
        container.appendChild(row);
      }
      return;
    }

    if (slide.type === 'club_luck') {
      container.appendChild(clubEyebrow(d.team_id, d.team));
      container.appendChild(reviewCrestImg(d.team_id, d.team, 'review-luck-hero-crest review-beat-1'));
      container.appendChild(el('h2', 'review-headline review-beat-1', t('review.club.luckTitle')));
      const expectedPts = d.luck.usual ?? d.luck.xpts;
      const deservedMore = d.luck.diff ? -d.luck.diff : 0;
      container.appendChild(el('div', 'review-hero-num review-beat-2', `${reviewFormatSigned(deservedMore, 1, lang)} ${t('review.ptsShort')}`));
      container.appendChild(el('p', 'review-lead review-beat-3', t('review.club.luckSub', {
        pts: d.luck.pts, xpts: reviewFormatNum(expectedPts, 1, lang),
        gf: d.luck.gf, xgf: reviewFormatNum(d.luck.xgf, 1, lang),
      })));
      return;
    }

    // --- Finale Share Poster Studio ---
    if (slide.type === 'finale' || slide.type === 'club_finale') {
      const isClub = slide.type === 'club_finale';
      const clubObj = isClub ? d : null;
      container.appendChild(el('span', 'review-eyebrow review-beat-1', t('review.finale.eyebrow')));
      container.appendChild(el('h2', 'review-headline review-beat-1', t('review.finale.title')));

      let posterTheme = isClub ? 'club' : 'navy';
      let posterFormat = 'story';
      let posterVariant = 'summary';
      let currentBlob = null;
      const previewImg = el('img', 'review-poster-preview review-beat-2');
      previewImg.alt = t('review.finale.title');

      const axisLabels = [t('review.radar.press'), t('review.radar.poss'), t('review.radar.tilt'), t('review.radar.direct'), t('review.radar.threat')];
      const variantOptions = isClub
        ? [
          ['summary', t('review.poster.summary')],
          ...(clubObj?.trajectory?.length >= 2 ? [['mountain', t('review.poster.mountain')]] : []),
          ...(clubObj?.radar?.length === 5 ? [['radar', t('review.poster.radar')]] : []),
          ['highlights', t('review.poster.highlights')],
        ]
        : [
          ['summary', t('review.poster.summary')],
          ...(ld.champion ? [['champion', t('review.poster.champion')]] : []),
          ...(ld.luck?.table ? [['luck', t('review.poster.luck')]] : []),
          ...(ld.styles?.by_team ? [['radar', t('review.poster.radar')]] : []),
          ...(ld.drama?.wildest ? [['drama', t('review.poster.drama')]] : []),
        ];

      const buildLabels = () => {
        const base = {
          axisLabels,
          heistLabel: t('review.heist.title'),
          possLabel: t('review.styles.poss'),
          xtLabel: t('review.styles.xt'),
        };
        if (isClub && clubObj) {
          if (posterVariant === 'mountain') {
            return {
              ...base,
              title: clubObj.team,
              subtitle: `${t('review.club.tabElo')} · #${clubObj.position}`,
              tiles: [
                { label: t('review.poster.peakElo'), value: reviewFormatNum(clubObj.peak?.rating || clubObj.rating, 0, lang), sub: clubObj.peak ? `#${clubObj.peak.pos} (${clubObj.peak.date})` : '' },
                { label: t('review.poster.finalElo'), value: reviewFormatNum(clubObj.rating, 0, lang), sub: `${reviewFormatSigned(clubObj.rating_change, 1, lang)} Elo` },
              ],
            };
          }
          if (posterVariant === 'radar') {
            return { ...base, title: clubObj.team, subtitle: `${t('review.styles.eyebrow')} · ${t(`review.arch.${clubObj.archetype}`)}`, tiles: [] };
          }
          if (posterVariant === 'highlights') {
            return {
              ...base,
              title: clubObj.team,
              subtitle: `${t('review.poster.highlights')} 2026`,
              tiles: [
                { label: t('review.club.bestWin'), value: clubObj.best_win ? clubObj.best_win.score : '–', sub: clubObj.best_win ? `vs ${clubObj.best_win.opponent}` : '' },
                { label: t('review.club.worstRobbery'), value: clubObj.worst_robbery ? clubObj.worst_robbery.score : '–', sub: clubObj.worst_robbery ? `vs ${clubObj.worst_robbery.opponent}` : '' },
                { label: `${clubObj.team} MVP`, value: clubObj.top_players?.[0]?.name || '–', sub: clubObj.top_players?.[0] ? `${reviewFormatNum(clubObj.top_players[0].rating, 2, lang)} / 10` : '' },
                { label: t('review.luckTable.colDiff'), value: reviewFormatSigned(clubObj.luck?.diff, 1, lang), sub: `${clubObj.points} ${t('review.ptsShort')}` },
              ],
            };
          }
          return {
            ...base,
            title: clubObj.team,
            subtitle: `${t(`review.arch.${clubObj.archetype}`)} · #${clubObj.position}`,
            tiles: [
              { label: t('review.points'), value: String(clubObj.points), sub: `${clubObj.wins}–${clubObj.draws}–${clubObj.losses}` },
              { label: 'Elo', value: reviewFormatNum(clubObj.rating, 0, lang), sub: `${reviewFormatSigned(clubObj.rating_change, 1, lang)} Elo` },
              { label: t('review.club.bestWin'), value: clubObj.best_win ? clubObj.best_win.score : '–', sub: clubObj.best_win ? `vs ${clubObj.best_win.opponent}` : '' },
              { label: t('review.luckTable.colDiff'), value: reviewFormatSigned(clubObj.luck?.diff, 1, lang), sub: `${reviewFormatNum(clubObj.luck?.usual ?? clubObj.luck?.xpts, 1, lang)} xPts` },
            ],
          };
        }
        const champLabel = ld.meta.finished ? t('review.champ.eyebrow') : t('review.champ.leader');
        if (posterVariant === 'champion' && ld.champion) {
          const c = ld.champion;
          return {
            ...base,
            title: c.team,
            subtitle: `${champLabel} · ${ld.meta.name} 2026`,
            tiles: [
              { label: t('review.points'), value: String(c.points), sub: c.runner_up ? t('review.champ.margin', { n: c.runner_up.margin, team: c.runner_up.team }) : '' },
              { label: 'Elo', value: reviewFormatNum(c.rating, 0, lang), sub: `${reviewFormatSigned(c.rating_change, 1, lang)} Elo` },
              { label: t('review.champ.record'), value: `${c.wins}–${c.draws}–${c.losses}`, sub: `${c.goals_for}–${c.goals_against} (${reviewFormatSigned(c.gd, 0, lang)})` },
              { label: t('review.champ.xgDiff'), value: reviewFormatSigned(c.xg_diff, 1, lang), sub: `${c.clean_sheets ?? 0} ${t('review.champ.cleanSheets').toLowerCase()}` },
            ],
          };
        }
        if (posterVariant === 'luck') {
          return { ...base, title: t('review.luckTable.eyebrow'), subtitle: `${ld.meta.name} 2026`, tiles: [] };
        }
        if (posterVariant === 'radar') {
          const champName = ld.champion?.team || ld.meta.name;
          return { ...base, title: champName, subtitle: `${t('review.styles.eyebrow')} · ${ld.meta.name} 2026`, tiles: [] };
        }
        if (posterVariant === 'drama') {
          return {
            ...base,
            title: t('review.drama.eyebrow'),
            subtitle: `${ld.meta.name} 2026`,
            tiles: [
              { label: t('review.players.award.mvp'), value: ld.players?.awards?.[0]?.name || '–', sub: ld.players?.awards?.[0]?.team || '' },
              { label: t('review.players.award.scorer'), value: ld.players?.awards?.[1]?.name || '–', sub: ld.players?.awards?.[1] ? `${ld.players.awards[1].goals} ${t('review.players.goals')}` : '' },
            ],
          };
        }
        return {
          ...base,
          title: `${ld.meta.name} 2026`,
          subtitle: ld.champion ? `${champLabel}: ${ld.champion.team}` : '',
          tiles: [
            { label: champLabel, teamId: ld.champion?.team_id, value: ld.champion?.team || '–', sub: ld.champion ? `${ld.champion.points} ${t('review.ptsShort')} · Elo ${reviewFormatNum(ld.champion.rating, 0, lang)}` : '' },
            { label: t('review.movers.riser'), teamId: ld.movers?.riser?.team_id, value: ld.movers?.riser?.team || '–', sub: ld.movers?.riser ? `${reviewFormatSigned(ld.movers.riser.rating_change, 1, lang)} Elo` : '' },
            { label: t('review.drama.tabWildest'), homeId: ld.drama?.wildest?.home_id, awayId: ld.drama?.wildest?.away_id, value: ld.drama?.wildest ? `${ld.drama.wildest.home_goals}–${ld.drama.wildest.away_goals}` : '–', sub: ld.drama?.wildest ? `${ld.drama.wildest.home} – ${ld.drama.wildest.away}` : '' },
            { label: t('review.players.award.mvp'), teamId: ld.players?.awards?.[0]?.team_id, value: ld.players?.awards?.[0]?.name || `${ld.totals.goals} ${t('review.players.goals')}`, sub: ld.players?.awards?.[0]?.team || `${reviewFormatNum(ld.totals.goals_per_match, 2, lang)} / ${t('review.match')}` },
          ],
        };
      };

      const refreshPoster = async () => {
        const blob = await reviewRenderPosterBlob({
          mode: isClub ? 'club' : 'league',
          leagueData: ld,
          clubData: clubObj,
          theme: posterTheme,
          format: posterFormat,
          variant: posterVariant,
          labels: buildLabels(),
        });
        currentBlob = blob;
        if (blob) previewImg.src = URL.createObjectURL(blob);
      };

      const variantRow = el('div', 'review-swatches review-beat-3');
      for (const [k, lbl] of variantOptions) {
        const vb = el('button', `review-swatch${k === posterVariant ? ' is-active' : ''}`, lbl);
        vb.type = 'button';
        vb.addEventListener('click', (e) => {
          e.stopPropagation();
          posterVariant = k;
          for (const b of variantRow.querySelectorAll('button')) b.classList.toggle('is-active', b === vb);
          refreshPoster();
        });
        variantRow.appendChild(vb);
      }

      const swatches = el('div', 'review-swatches review-beat-3');
      for (const [k, lbl] of [['navy', 'Navy'], ['club', t('review.theme.club')], ['gold', t('review.theme.gold')], ['light', t('review.theme.light')]]) {
        const sw = el('button', `review-swatch${k === posterTheme ? ' is-active' : ''}`, lbl);
        sw.type = 'button';
        sw.addEventListener('click', (e) => {
          e.stopPropagation();
          posterTheme = k;
          for (const b of swatches.querySelectorAll('button')) b.classList.toggle('is-active', b === sw);
          refreshPoster();
        });
        swatches.appendChild(sw);
      }

      const fmtRow = el('div', 'review-swatches review-beat-3');
      for (const [k, lbl] of [['story', 'Story 9:16'], ['square', '1:1']]) {
        const fb = el('button', `review-swatch${k === posterFormat ? ' is-active' : ''}`, lbl);
        fb.type = 'button';
        fb.addEventListener('click', (e) => {
          e.stopPropagation();
          posterFormat = k;
          for (const b of fmtRow.querySelectorAll('button')) b.classList.toggle('is-active', b === fb);
          refreshPoster();
        });
        fmtRow.appendChild(fb);
      }

      const actions = el('div', 'review-actions-row review-beat-4');
      const dlBtn = el('button', 'review-cta review-cta--primary');
      dlBtn.type = 'button';
      dlBtn.append(reviewSvgIcon('download', 16), el('span', '', t('review.finale.download')));
      dlBtn.addEventListener('click', async (e) => {
        e.stopPropagation();
        if (!currentBlob) await refreshPoster();
        if (!currentBlob) return;
        const filename = `elitetracker-2026-${isClub ? clubObj.team_id : activeLeague}-${posterFormat}.png`;
        const file = new File([currentBlob], filename, { type: 'image/png' });
        const club = activeClubName();
        if (navigator.canShare && navigator.canShare({ files: [file] })) {
          try {
            await navigator.share({ files: [file], title: buildLabels().title });
            reviewTrack('review_share', { action: 'share', mode: activeMode, league: activeLeague, variant: posterVariant, format: posterFormat, ...(club ? { club } : {}) });
            return;
          } catch { /* fallback */ }
        }
        reviewTrack('review_share', { action: 'download', mode: activeMode, league: activeLeague, variant: posterVariant, format: posterFormat, ...(club ? { club } : {}) });
        const a = document.createElement('a');
        a.href = URL.createObjectURL(currentBlob);
        a.download = filename;
        a.click();
      });

      const copyBtn = el('button', 'review-cta review-cta--ghost', t('review.finale.copyLink'));
      copyBtn.type = 'button';
      copyBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        const club = activeClubName();
        reviewTrack('review_share', { action: 'copy_link', mode: activeMode, league: activeLeague, ...(club ? { club } : {}) });
        navigator.clipboard?.writeText(window.location.href).catch(() => {});
        copyBtn.textContent = t('review.finale.copied');
        setTimeout(() => { copyBtn.textContent = t('review.finale.copyLink'); }, 1800);
      });

      const replayBtn = el('button', 'review-cta review-cta--ghost', t('review.finale.backGate'));
      replayBtn.type = 'button';
      replayBtn.addEventListener('click', (e) => { e.stopPropagation(); exitToGate(); });

      actions.append(dlBtn, copyBtn, replayBtn);
      container.append(previewImg, variantRow, swatches, fmtRow, actions);
      refreshPoster();
    }
  }

  let stageEl = null;
  let slideStackEl = null;
  let slideContainer = null;
  let watermarkEl = null;
  let marqueeEl = null;
  let footEl = null;
  let pauseBtnEl = null;
  let soundBtnEl = null;
  let progressWrap = null;

  function syncTheaterSoundBtn() {
    if (!soundBtnEl) return;
    soundBtnEl.classList.toggle('is-sound-on', reviewSoundOn);
    soundBtnEl.replaceChildren(reviewSvgIcon(reviewSoundOn ? 'soundOn' : 'soundOff', 16));
  }

  function toggleTheaterSound() {
    reviewSoundOn = !reviewSoundOn;
    syncTheaterSoundBtn();
    reviewTrack('review_audio', {
      on: reviewSoundOn,
      mode: activeMode,
      league: activeLeague,
      slide: slides[slideIdx]?.id || '',
    });
    if (reviewSoundOn) {
      if (!reviewMusicCtl) reviewMusicCtl = reviewCreateMusicEngine();
      reviewMusicCtl.start(slides[slideIdx]?.world || 'midnight');
      reviewSfx('tick');
    } else {
      reviewMusicCtl?.stop();
    }
  }
  let liveRegion = null;
  let prevArrow = null;
  let nextArrow = null;

  function setWatermark(text) {
    if (watermarkEl) watermarkEl.textContent = text || '';
  }

  function renderSlideInStage() {
    const s = slides[slideIdx];
    if (!s || !slideStackEl) return;
    if (slideIdx === slides.length - 1 && !storyCompleted) {
      storyCompleted = true;
      const club = activeClubName();
      reviewTrack('review_complete', {
        mode: activeMode,
        league: activeLeague,
        season: activeSeason,
        total_slides: slides.length,
        ...(club ? { club } : {}),
      });
    }
    const accent = s.accent || REVIEW_FALLBACK_ACCENT;
    const onAccent = reviewContrastInk(accent);
    if (theaterPortal) {
      theaterPortal.style.setProperty('--review-accent', accent);
      theaterPortal.style.setProperty('--review-on-accent', onAccent);
    }
    root.style.setProperty('--review-accent', accent);
    root.style.setProperty('--review-on-accent', onAccent);
    if (stageEl) stageEl.dataset.surface = s.surface || 'dark';
    setWatermark('');
    if (marqueeEl) {
      const ld = leagueData();
      const showM = ['opener', 'intro', 'champion', 'referees', 'club_intro'].includes(s.type);
      marqueeEl.textContent = showM ? `${ld.meta.name} 2026 · `.repeat(8) : '';
    }
    backdrop?.setWorld(s.world || 'midnight', accent);
    ambientBackdrop?.setWorld(s.world || 'midnight', accent);
    if (reviewSoundOn) {
      if (!reviewMusicCtl) reviewMusicCtl = reviewCreateMusicEngine();
      reviewMusicCtl.setWorld(s.world || 'midnight');
    }

    const tracks = progressWrap.querySelectorAll('.review-progress__track');
    tracks.forEach((tr, i) => {
      tr.className = 'review-progress__track';
      if (i < slideIdx) tr.classList.add('is-done');
      else if (i === slideIdx) {
        tr.classList.add('is-active');
        if (!s.durationMs || s.interactive || reducedMotion) tr.classList.add('is-static');
        else tr.style.setProperty('--slide-ms', `${s.durationMs}ms`);
      }
      const fill = tr.firstElementChild;
      if (fill) tr.replaceChild(fill.cloneNode(true), fill);
    });

    if (prevArrow) prevArrow.disabled = slideIdx === 0;
    if (nextArrow) nextArrow.disabled = slideIdx >= slides.length - 1;

    const dir = slideIdx >= lastSlideIdx ? '1' : '-1';
    const trans = reviewTransitionFor(s);
    const nextSlideEl = el('div', 'review-slide');
    renderSlideBody(s, nextSlideEl);

    if (slideContainer && !reducedMotion) {
      const prevEl = slideContainer;
      // Remove any older stale leaving slides immediately
      for (const old of slideStackEl.querySelectorAll('.is-leaving')) old.remove();
      prevEl.classList.remove('is-entering');
      prevEl.classList.add('is-leaving');
      prevEl.dataset.trans = trans;
      prevEl.dataset.dir = dir;
      nextSlideEl.classList.add('is-entering');
      nextSlideEl.dataset.trans = trans;
      nextSlideEl.dataset.dir = dir;
      slideStackEl.appendChild(nextSlideEl);
      setTimeout(() => prevEl.remove(), 460);
    } else {
      slideStackEl.replaceChildren(nextSlideEl);
    }
    slideContainer = nextSlideEl;

    if (footEl) {
      footEl.replaceChildren(el('span', '', `${slideIdx + 1} / ${slides.length}`));
    }
    if (liveRegion) liveRegion.textContent = `${slideIdx + 1} / ${slides.length}`;
    scheduleAutoAdvance();
  }

  function renderTheater() {
    destroyBackdrops();
    document.documentElement.classList.add('review-fullscreen-open');

    const theater = el('div', 'review-theater');
    theaterPortal = theater;
    const ambCanvas = el('canvas', 'review-theater__ambient');
    theater.appendChild(ambCanvas);
    theater.appendChild(el('div', 'review-theater__brand', 'ELITETRACKER · 2026'));

    prevArrow = el('button', 'review-nav-arrow');
    prevArrow.type = 'button';
    prevArrow.setAttribute('aria-label', t('review.prev'));
    prevArrow.appendChild(reviewSvgIcon('prev', 22));
    prevArrow.addEventListener('click', () => goSlide(slideIdx - 1));

    stageEl = el('div', 'review-stage');
    const bgCanvas = el('canvas', 'review-stage__bg');
    watermarkEl = el('div', 'review-watermark');
    marqueeEl = el('div', 'review-marquee');
    stageEl.append(bgCanvas, watermarkEl, marqueeEl);

    const chrome = el('div', 'review-stage__chrome');
    progressWrap = el('div', 'review-progress');
    for (let i = 0; i < slides.length; i += 1) {
      const tr = el('div', 'review-progress__track');
      tr.appendChild(el('div', 'review-progress__fill'));
      progressWrap.appendChild(tr);
    }

    const topbar = el('div', 'review-topbar');
    const ld = leagueData();
    const meta = el('div', 'review-topbar__meta', `${ld.meta.name} 2026`);
    const acts = el('div', 'review-topbar__actions');

    pauseBtnEl = el('button', 'review-icon-btn');
    pauseBtnEl.type = 'button';
    pauseBtnEl.setAttribute('aria-label', t('review.pause'));
    pauseBtnEl.appendChild(reviewSvgIcon('pause', 15));
    pauseBtnEl.addEventListener('click', (e) => { e.stopPropagation(); togglePause(); });

    soundBtnEl = el('button', 'review-icon-btn');
    soundBtnEl.type = 'button';
    soundBtnEl.setAttribute('aria-label', t('review.sound.toggle'));
    syncTheaterSoundBtn();
    soundBtnEl.addEventListener('click', (e) => {
      e.stopPropagation();
      toggleTheaterSound();
    });

    const closeBtn = el('button', 'review-icon-btn');
    closeBtn.type = 'button';
    closeBtn.setAttribute('aria-label', t('review.close'));
    closeBtn.appendChild(reviewSvgIcon('close', 16));
    closeBtn.addEventListener('click', (e) => { e.stopPropagation(); exitToGate(); });

    acts.append(pauseBtnEl, soundBtnEl, closeBtn);
    topbar.append(meta, acts);
    chrome.append(progressWrap, topbar);
    stageEl.appendChild(chrome);

    slideStackEl = el('div', 'review-slide-stack');
    slideContainer = null;
    footEl = el('div', 'review-stage__foot');
    stageEl.append(slideStackEl, footEl);

    liveRegion = el('span', 'sr-only');
    liveRegion.setAttribute('aria-live', 'polite');
    stageEl.appendChild(liveRegion);

    let touchStartX = 0;
    let holdTimer = null;
    stageEl.addEventListener('pointerdown', (e) => {
      if (e.target.closest('button, input, select, canvas.review-scratch__canvas, a')) return;
      touchStartX = e.clientX;
      holdTimer = setTimeout(() => setPaused(true), 220);
    });
    stageEl.addEventListener('pointerup', (e) => {
      if (holdTimer) { clearTimeout(holdTimer); holdTimer = null; }
      if (paused) { setPaused(false); return; }
      if (e.target.closest('button, input, select, canvas.review-scratch__canvas, a')) return;
      const dx = e.clientX - touchStartX;
      if (Math.abs(dx) > 48) {
        goSlide(dx < 0 ? slideIdx + 1 : slideIdx - 1);
        return;
      }
      const rect = stageEl.getBoundingClientRect();
      const relX = (e.clientX - rect.left) / rect.width;
      if (relX < 0.25) goSlide(slideIdx - 1);
      else goSlide(slideIdx + 1);
    });

    nextArrow = el('button', 'review-nav-arrow');
    nextArrow.type = 'button';
    nextArrow.setAttribute('aria-label', t('review.next'));
    nextArrow.appendChild(reviewSvgIcon('next', 22));
    nextArrow.addEventListener('click', () => goSlide(slideIdx + 1));

    theater.append(prevArrow, stageEl, nextArrow);
    document.body.appendChild(theater);

    ambientBackdrop = reviewCreateBackdrop(ambCanvas, { accent: slides[0]?.accent || REVIEW_FALLBACK_ACCENT, world: slides[0]?.world || 'midnight', reducedMotion });
    backdrop = reviewCreateBackdrop(bgCanvas, { accent: slides[0]?.accent || REVIEW_FALLBACK_ACCENT, world: slides[0]?.world || 'midnight', reducedMotion });
    if (reviewSoundOn) {
      if (!reviewMusicCtl) reviewMusicCtl = reviewCreateMusicEngine();
      reviewMusicCtl.start(slides[0]?.world || 'midnight');
    }
    renderSlideInStage();
  }

  function renderCurrent() {
    if (activeMode === 'gate') renderGate();
    else renderTheater();
  }

  root.replaceChildren(el('p', 'explore-empty', t('status.loading')));
  reviewFetchSeason(activeSeason)
    .then((data) => {
      bundle = data;
      if (activeMode === 'club' && activeTeamId && leagueData()?.clubs?.[activeTeamId]) {
        startStory('club', activeTeamId);
      } else {
        activeMode = 'gate';
        renderCurrent();
      }
    })
    .catch(() => {
      root.replaceChildren(el('p', 'explore-empty', t('review.empty')));
    });
}
