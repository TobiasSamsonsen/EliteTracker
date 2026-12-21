/* ---------- analytics ----------------------------------------------- */

/* Umami Cloud (EU region): cookie-free statistics under legitimate interest
   (GDPR Art. 6(1)(f)) with a GDPR Art. 21 opt-out on /personvern.html.
   A hosted script, not a bundled dependency: the case for it is in
   docs/analytics.md. Production only, so local runs and PR previews don't
   count. Google Analytics ran here until 2026-11-29. */
const UMAMI_ID = '6444df2e-3a2c-48db-a0aa-b9ba45de6370';
const umamiQueue = []; // calls made before the deferred script has loaded
let booted = false; // boot has rewritten the URL (first render, ?season=, ?asof=)

function isUmamiDisabled(storage) {
  try {
    const store = storage || (typeof localStorage !== 'undefined' ? localStorage : null);
    return store ? store.getItem('umami.disabled') === '1' : false;
  } catch { return false; }
}

/* Only write or remove localStorage when ?intern=1 or ?intern=0 is explicitly
   present in the query string, so normal visits never touch storage. */
function handleInternalFlag(search, storage) {
  try {
    const store = storage || (typeof localStorage !== 'undefined' ? localStorage : null);
    if (!store) return false;
    const flag = new URLSearchParams(search).get('intern');
    if (flag === '1') {
      store.setItem('umami.disabled', '1');
      return true;
    }
    if (flag === '0') {
      store.removeItem('umami.disabled');
      store.removeItem('elitetracker-internal');
      return false;
    }
    return store.getItem('umami.disabled') === '1';
  } catch { return false; }
}

function umamiSend(...args) {
  if (isUmamiDisabled()) return;
  if (window.umami) window.umami.track(...args);
  else umamiQueue.push(args);
}

function loadUmami() {
  if (location.hostname !== 'elitetracker.no' || isUmamiDisabled() || document.querySelector('script[data-website-id]')) return;
  const script = document.createElement('script');
  script.defer = true;
  script.src = 'https://cloud.umami.is/script.js';
  script.dataset.websiteId = UMAMI_ID;
  script.dataset.autoTrack = 'false'; // page views come from pageView(), once per page
  script.dataset.domains = 'elitetracker.no';
  script.addEventListener('load', () => {
    for (const args of umamiQueue.splice(0)) window.umami?.track(...args);
  });
  document.head.append(script);
}

if (typeof location !== 'undefined') {
  handleInternalFlag(location.search); // read ?intern= before boot rewrites the address
  loadUmami();
}

/* One page view per view, club, league or season the reader opens, and none
   until boot is done, so a landing counts once, at the address it settles on.
   The query is kept, so each ?view= is its own page in Umami's reports;
   ?asof= is left out (a rewind is the 'rewind' event, not a new page) and so
   is ?intern=. */
let lastPage = null;
function pageView() {
  if (!booted || isUmamiDisabled()) return;
  const url = new URL(location.href);
  url.searchParams.delete('asof');
  url.searchParams.delete('intern');
  url.hash = '';
  if (url.href === lastPage) return;
  lastPage = url.href;
  const address = url.pathname + url.search;
  const title = document.title;
  umamiSend((props) => ({ ...props, url: address, title }));
}

/* What a page view can't show: which in-page tools get used. */
function track(name, params) {
  if (location.hostname !== 'elitetracker.no' || isUmamiDisabled()) return;
  umamiSend(name, { view: state.activeView, ...params });
}

/* ---------- mobile gestures ----------------------------------------- */

/* Mobile gesture handling: swipe navigation, pull-to-refresh, swipe-to-dismiss sheet */
/* A bottom sheet's swipe down to dismiss, shared by the More sheet, the
   phone's pickers and the "what it takes" popup. The drag starts only while
   the sheet's own scroll is at the top (or on its grip or head), so scrolling
   a long list inside it still scrolls; past 100px it closes, short of that it
   springs back. `scrim` dims with the pull. Bound once per panel. */
function attachSheetDrag(panel, { scrim = null, dismiss, handle = null } = {}) {
  if (!panel || panel.dataset.sheetDrag) return;
  panel.dataset.sheetDrag = '1';
  const drag = { startX: 0, startY: 0, currentY: 0, active: false, axis: null, scroller: null };
  const reset = () => {
    panel.style.transform = '';
    panel.style.opacity = '';
    if (scrim) scrim.style.opacity = '';
  };
  const findScroller = (target) => {
    let node = target;
    while (node && node !== panel) {
      if (node.scrollHeight > node.clientHeight + 1) {
        const oy = getComputedStyle(node).overflowY;
        if (oy === 'auto' || oy === 'scroll') return node;
      }
      node = node.parentElement;
    }
    return panel;
  };
  panel.addEventListener('touchstart', (event) => {
    if (!PHONE_SHEETS.matches || event.touches.length !== 1) return;
    if (panel.getAnimations().some((a) => a.playState === 'running' && a.effect?.getComputedTiming?.().progress < 1)) return;
    const onHandle = handle && event.target.closest(handle);
    const scroller = onHandle ? null : findScroller(event.target);
    if (scroller && scroller.scrollTop > 0) return;
    drag.startX = event.touches[0].clientX;
    drag.startY = drag.currentY = event.touches[0].clientY;
    drag.active = true;
    drag.axis = null;
    drag.scroller = scroller;
    panel.classList.add('is-dragging');
  }, { passive: true });
  panel.addEventListener('touchmove', (event) => {
    if (!drag.active) return;
    const tx = event.touches[0].clientX;
    const ty = event.touches[0].clientY;
    drag.currentY = ty;
    const dx = Math.abs(tx - drag.startX);
    const delta = ty - drag.startY;
    if (!drag.axis) {
      if (Math.max(dx, Math.abs(delta)) < 8) return;
      drag.axis = Math.abs(delta) > dx * 1.5 ? 'y' : 'x';
    }
    if (drag.axis !== 'y') {
      drag.active = false;
      panel.classList.remove('is-dragging');
      reset();
      return;
    }
    if (drag.scroller && drag.scroller.scrollTop > 0) {
      drag.active = false;
      panel.classList.remove('is-dragging');
      reset();
      return;
    }
    if (delta <= 0) { reset(); return; } // upward: the list scrolls as usual
    event.preventDefault();
    const pull = Math.min(delta * 0.6, 260);
    panel.style.transform = `translateY(${pull}px)`;
    panel.style.opacity = String(1 - pull / 520);
    if (scrim) scrim.style.opacity = String(1 - pull / 300);
  }, { passive: false });
  const end = () => {
    if (!drag.active) return;
    drag.active = false;
    panel.classList.remove('is-dragging');
    if (drag.axis === 'y' && drag.currentY - drag.startY > 100) {
      panel.classList.add('is-dismissed');
      setTimeout(() => {
        dismiss();
        if (navigator.vibrate) navigator.vibrate(20);
        requestAnimationFrame(() => {
          panel.classList.remove('is-dismissed');
          reset();
        });
      }, 250);
    } else if (drag.axis === 'y') {
      panel.style.transition = 'transform 0.2s var(--ease), opacity 0.2s var(--ease)';
      reset();
      setTimeout(() => { panel.style.transition = ''; }, 200);
    } else {
      reset();
    }
  };
  panel.addEventListener('touchend', end, { passive: true });
  panel.addEventListener('touchcancel', end, { passive: true });
}

function initMobileGestures() {
  const sheet = $('#more-sheet');
  const sheetPanel = sheet?.querySelector('.sheet__panel');
  // Swipe-to-dismiss sheet (native browser PTR and direct bottom-bar taps are preserved).
  attachSheetDrag(sheetPanel, { scrim: sheet?.querySelector('.sheet__scrim'), dismiss: dismissSheet, handle: '.sheet__grip' });
}

/* Reduced motion check for gestures */
function prefersReducedMotion() {
  return window.matchMedia('(prefers-reduced-motion: reduce)').matches;
}

/* Smooth scroll to element with offset for fixed headers */
function smoothScrollTo(element, offset = 0) {
  if (!element) return;
  if (prefersReducedMotion()) {
    element.scrollIntoView({ block: 'start' });
    return;
  }
  const headerHeight = document.querySelector('.masthead')?.offsetHeight || 0;
  const targetPosition = element.getBoundingClientRect().top + window.scrollY - headerHeight - offset;
  window.scrollTo({ top: Math.max(0, targetPosition), behavior: 'smooth' });
}

/* Handle orientation change */
function handleOrientationChange() {
  const hasOpenOverlay = !$('#more-sheet')?.hidden
    || !!document.querySelector('.menu-scrim:not([hidden]), .popover-menu.is-sheet:not([hidden])');
  if (hasOpenOverlay && typeof dismissOverlay === 'function') dismissOverlay(() => closeAllMenus());
  else closeAllMenus();
}

if (typeof module !== 'undefined') {
  module.exports = { isUmamiDisabled, handleInternalFlag };
}

