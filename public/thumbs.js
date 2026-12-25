/* Segmented controls: each group has one pill that slides to its pressed
   button, the site's and the model page's alike, so this file serves both.

   A group gets its thumb here unless its markup carries one. The pill
   slides only when the pressed button changes; a resize, a language or a
   late font that moves the buttons puts it straight in place, as does its
   first showing. A group that is drawn anew (the club page's tabs, on each
   visit) slides from where its predecessor's pill stood: the last place is
   kept per group, keyed by its class, label and order on the page. A slide
   starts from the old button's width as well as its place, and a button
   that moves while the pill is on its way (the page settling around a new
   view) is followed, not jumped to. The
   pill takes the button's size, except on the phone's tab bar, where it
   keeps its own and centres on the tab. Nothing here is called: pressed
   state, hidden buttons and new groups are watched, as are the buttons'
   sizes, since a button can change size with no resize of the window. */
(() => {
  const GROUPS = '.switch, .table-controls, .grid-anim-speed, .mobilebar, .team-tabs, .overview-div-switch, .overview-clubs';
  const UNDERLINE = '.masthead__views .switch, .team-tabs, #predict-tabs .switch';
  const placed = new WeakMap(); // thumb -> { target, x, y, width, height, until }
  const lastByKey = new Map(); // group key -> { x, width }, for groups drawn anew
  const SLIDE_MS = 350; // the stylesheet's 0.3s slide, and a frame to spare
  const sizes = window.ResizeObserver ? new ResizeObserver(() => schedule()) : null;
  const watched = new WeakSet();
  let frame = 0;

  function thumbOf(group) {
    let thumb = [...group.children].find((child) => child.matches('.switch__thumb, .mobilebar__thumb'));
    if (!thumb) {
      thumb = document.createElement('span');
      thumb.className = 'switch__thumb';
      thumb.setAttribute('aria-hidden', 'true');
      thumb.hidden = true;
      group.prepend(thumb);
    }
    if (sizes && !watched.has(group)) {
      watched.add(group);
      sizes.observe(group, { box: 'border-box' });
      for (const button of group.querySelectorAll('button')) sizes.observe(button, { box: 'border-box' });
    }
    return thumb;
  }

  /* Everything is read before anything is written, so a frame lays the page out once however many groups it has. */
  function slide() {
    frame = 0;
    const seen = new Map(); // how many groups of a kind so far, for their keys
    const shown = [];
    for (const group of document.querySelectorAll(GROUPS)) {
      const thumb = thumbOf(group);
      const base = `${group.className}|${group.getAttribute('aria-label') || ''}`;
      const order = seen.get(base) || 0;
      seen.set(base, order + 1);
      const target = [...group.querySelectorAll('[aria-pressed="true"]')].find((button) => !button.hidden);
      // Only on a change: this file watches the hidden attribute too.
      if (!target) {
        if (!thumb.hidden) thumb.hidden = true;
        placed.delete(thumb);
        continue;
      }
      const fit = !thumb.classList.contains('mobilebar__thumb');
      if (!fit && thumb.hidden) thumb.hidden = false; // its own width is read below
      shown.push({ group, thumb, target, fit, key: `${base}|${order}` });
    }
    for (const item of shown) {
      const { group, thumb, target, fit } = item;
      const box = target.getBoundingClientRect();
      if (!box.width) continue; // not on screen: a closed menu, the strip on a phone
      const rect = group.getBoundingClientRect();
      item.width = fit ? box.width : thumb.offsetWidth;
      item.height = box.height;
      // The pill lives inside the group, so in a group that scrolls (the club strip on a
      // phone) its place is the button's place in the scrolled content, not on screen.
      item.x = box.left - rect.left - group.clientLeft + group.scrollLeft + (box.width - item.width) / 2;
      item.y = box.top - rect.top - group.clientTop;
    }
    const now = performance.now();
    const reduced = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
    const started = [];
    for (const { group, thumb, target, fit, key, x, y, width, height } of shown) {
      if (width == null) {
        placed.delete(thumb);
        continue;
      }
      if (thumb.hidden) thumb.hidden = false;
      const last = placed.get(thumb);
      if (last && last.target === target && Math.abs(last.x - x) < 0.5 && Math.abs(last.width - width) < 0.5
        && Math.abs(last.y - y) < 0.5 && Math.abs(last.height - height) < 0.5) continue;
      const underline = group.matches(UNDERLINE);
      const fitTo = () => {
        thumb.style.top = underline ? '' : `${y}px`;
        thumb.style.height = underline ? '' : `${height}px`;
      };
      const before = lastByKey.get(key);
      lastByKey.set(key, { x, width });
      if (last && last.target === target && now < last.until) {
        if (fit) {
          thumb.style.width = `${width}px`;
          fitTo();
        }
        thumb.style.transform = `translateX(${x}px)`;
        placed.set(thumb, { ...last, x, y, width, height });
        continue;
      }
      const from = !reduced && (last ? (last.target !== target ? last : null) : before);
      const moves = Boolean(from) && (Math.abs(from.x - x) >= 0.5 || Math.abs(from.width - width) >= 0.5);
      thumb.style.transition = 'none';
      if (fit) {
        thumb.style.width = `${moves ? from.width : width}px`;
        fitTo();
      }
      thumb.style.transform = `translateX(${moves ? from.x : x}px)`;
      started.push(() => {
        thumb.style.transition = '';
        if (!moves) return;
        thumb.style.transform = `translateX(${x}px)`;
        if (fit) thumb.style.width = `${width}px`;
      });
      placed.set(thumb, { target, x, y, width, height, until: moves ? now + SLIDE_MS : 0 });
    }
    // Each pill's starting place takes hold with no transition before its slide begins.
    if (started.length) void document.body.offsetWidth;
    for (const start of started) start();
  }

  function schedule() {
    if (!frame) frame = requestAnimationFrame(slide);
  }

  new MutationObserver(schedule).observe(document.documentElement, {
    subtree: true,
    childList: true,
    attributes: true,
    attributeFilter: ['aria-pressed', 'hidden'],
  });
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', schedule);
  else schedule();
  document.fonts?.ready.then(schedule);
})();
