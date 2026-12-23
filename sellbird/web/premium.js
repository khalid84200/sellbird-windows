// Keep the reflected light on the control under the pointer. No layer over the text.
(() => {
  const motion = matchMedia('(hover: hover) and (prefers-reduced-motion: no-preference) and (forced-colors: none)');
  const targets = [
    '.btn-primary', '.btn-secondary', '.btn-ghost', '.btn-danger',
    '.navitem', '.nav-toggle', '.sc-tab', '.tool-btn', '.icon-btn', '.refresh-btn',
    '.theme-switch button', '.sb-scope button', '.dir-record',
    '.pill', '.chip-btn', '.seg button', '.segmented button',
    '.lookfor', '.back', '.disc-source-chip', '.prov-card',
    '.desk-item', '.su-index a', '.row.click', '.card.click',
    '.sc-radio-card', '#import-choice > button:not(.dir-link)',
  ].join(', ');
  let item, frame, x, y;
  function clear() {
    if (frame) cancelAnimationFrame(frame);
    frame = 0;
    if (!item) return;
    item.style.removeProperty('--ruby-x');
    item.style.removeProperty('--ruby-y');
    item = null;
  }
  function paint() {
    frame = 0;
    if (!item?.isConnected || !item.matches(':hover:not(:disabled,[aria-disabled="true"])')) return clear();
    const rect = item.getBoundingClientRect();
    if (!rect.width || !rect.height) return clear();
    item.style.setProperty('--ruby-x', ((x - rect.left) * 100 / rect.width).toFixed(1) + '%');
    item.style.setProperty('--ruby-y', ((y - rect.top) * 100 / rect.height).toFixed(1) + '%');
  }
  function track(e) {
    if (e.pointerType === 'touch' || !(e.target instanceof Element)) return;
    const next = e.target.closest(targets);
    if (item !== next) {
      clear();
      if (!next || next.matches(':disabled,[aria-disabled="true"]') ||
          getComputedStyle(next).getPropertyValue('--sb-finish').trim() !== 'ruby') return;
      item = next;
    }
    if (!item) return;
    x = e.clientX;
    y = e.clientY;
    if (!frame) frame = requestAnimationFrame(paint);
  }
  const scheme = matchMedia('(prefers-color-scheme: dark)');
  function sync() {
    clear();
    document.removeEventListener('pointermove', track);
    if (motion.matches && getComputedStyle(document.documentElement).getPropertyValue('--sb-finish').trim() === 'ruby') {
      document.addEventListener('pointermove', track, {passive: true});
    }
  }
  motion.addEventListener('change', sync);
  scheme.addEventListener('change', sync);
  new MutationObserver(sync).observe(document.documentElement, {attributes: true, attributeFilter: ['data-theme']});
  document.addEventListener('pointerout', e => {
    if (item && (!(e.relatedTarget instanceof Node) || !item.contains(e.relatedTarget))) clear();
  });
  window.addEventListener('blur', clear);
  sync();
})();
