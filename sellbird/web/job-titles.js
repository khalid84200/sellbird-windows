// One local combobox shared by the three semicolon-separated role filters.
(() => {
  const common = [
    'Responsable maintenance', 'Responsable technique', 'Responsable production',
    'Responsable des achats', 'Responsable qualité', 'Responsable logistique',
    'Responsable industriel', 'Responsable méthodes', 'Responsable HSE',
    'Responsable de maintenance', 'Responsable maintenance industrielle',
    'Responsable de production', 'Responsable QHSE', 'Responsable travaux neufs',
    'Responsable exploitation', 'Responsable de site', 'Responsable informatique',
    'Responsable commercial', 'Responsable marketing', 'Responsable des ressources humaines',
    'Responsable administratif et financier', 'Responsable supply chain', 'Responsable de magasin',
    'Directeur général', 'Directeur technique', 'Directeur industriel', 'Directeur de production',
    'Directeur de maintenance', 'Directeur des achats', 'Directeur d’usine', 'Directeur de site',
    'Directeur commercial', 'Directeur financier', 'Directeur des ressources humaines',
    'Directrice générale', 'Directrice technique', 'Directrice industrielle', 'Directrice des achats',
    'Directrice de production', 'Directrice commerciale', 'Directrice des ressources humaines',
    'Chef de projet', 'Chef de service maintenance', 'Chef d’équipe', 'Chef d’atelier',
    'Chef de maintenance', 'Chef de chantier', 'Ingénieur maintenance', 'Ingénieur méthodes',
    'Ingénieur de production', 'Ingénieur qualité', 'Ingénieur commercial',
    'Technicien de maintenance', 'Technicien méthodes', 'Technicien qualité',
    'Acheteur', 'Acheteur industriel', 'Gérant', 'Gérante', 'Fondateur', 'Fondatrice', 'PDG',
    'Maintenance Manager', 'Technical Manager', 'Technical Lead', 'Production Manager', 'Plant Manager',
    'Purchasing Manager', 'Quality Manager', 'General Manager', 'Managing Director',
    'Director of Maintenance', 'Director of Operations', 'Director of Engineering',
    'Technical Director', 'Chief Executive Officer', 'CEO', 'CTO', 'CFO',
  ];
  const key = s => s.normalize('NFD').replace(/\p{M}/gu, '').trim().toLowerCase()
    .replace(/’/g, "'").replace(/\s+/g, ' ');
  const list = document.createElement('div');
  list.id = 'job-title-list';
  list.setAttribute('role', 'listbox');
  list.setAttribute('data-no-i18n', '');
  list.setAttribute('aria-label', 'Postes suggérés');
  list.hidden = true;
  document.body.append(list);
  let field = null, saved = [], active = -1, choices = [], serial = 0;
  let previous = '';
  function close() {
    if (field) {
      field.setAttribute('aria-expanded', 'false');
      field.removeAttribute('aria-activedescendant');
    }
    field = null;
    active = -1;
    list.hidden = true;
    previous = '';
  }
  function position() {
    if (!field || list.hidden) return;
    const rect = field.getBoundingClientRect();
    const height = window.visualViewport?.height || innerHeight;
    if (!rect.width || rect.bottom <= 0 || rect.top > height) return close();
    const width = Math.min(innerWidth - 24, Math.max(324, rect.width));
    const below = height - rect.bottom - 14;
    const up = below < 220 && rect.top > below;
    list.style.width = width + 'px';
    list.style.left = Math.max(12, Math.min(rect.left, innerWidth - width - 12)) + 'px';
    list.style.maxHeight = Math.min(304, Math.max(80, up ? rect.top - 14 : below)) + 'px';
    list.style.top = (up ? rect.top - list.offsetHeight - 5 : rect.bottom + 5) + 'px';
  }
  function segment(input) {
    const pos = input.selectionStart ?? input.value.length;
    const start = input.value.slice(0, pos).lastIndexOf(';') + 1;
    const next = input.value.indexOf(';', pos);
    const end = next < 0 ? input.value.length : next;
    const prefix = input.value.slice(0, start) + (start ? ' ' : '');
    const tail = input.value.slice(end);
    const used = new Set((prefix + tail).split(';').map(key));
    return {prefix, tail, used, query:key(input.value.slice(start, end))};
  }
  function render(input, showEmpty = false) {
    if (document.activeElement !== input) return close();
    const {prefix, tail, used, query} = segment(input);
    if (!query && !showEmpty) return close();
    const matches = [];
    for (const title of [...common, ...saved]) {
      const id = key(title);
      if (!id.startsWith(query) || used.has(id) || !id) continue;
      if (input.maxLength > 0 && prefix.length + title.length + tail.length > input.maxLength) continue;
      used.add(id);
      matches.push(title);
    }
    if (!matches.length || (matches.length === 1 && key(matches[0]) === query)) return close();
    const signature = JSON.stringify([prefix, tail, query, matches]);
    if (field === input && previous === signature) return;
    close();
    previous = signature;
    field = input;
    choices = matches;
    list.replaceChildren(...choices.map((title, i) => {
      const option = document.createElement('div');
      option.setAttribute('role','option');
      option.setAttribute('aria-selected','false');
      option.id = 'job-title-' + i;
      option.dataset.index = String(i);
      const strong = document.createElement('strong');
      strong.textContent = title.slice(0,query.length);
      option.append(strong, title.slice(query.length));
      return option;
    }));
    input.setAttribute('aria-expanded', 'true');
    list.hidden = false;
    list.scrollTop = 0;
    position();
  }
  function choose(i) {
    const input = field;
    if (!input || !choices[i]) return;
    const {prefix, tail} = segment(input);
    const updated = prefix + choices[i];
    close();
    input.value = updated + tail;
    input.focus({preventScroll:true});
    input.setSelectionRange(updated.length, updated.length);
    // Trigger the normal local search or invalidate the online cost estimate.
    input.dispatchEvent(new Event('input', {bubbles:true}));
    input.dispatchEvent(new Event('change', {bubbles:true}));
    close();
  }
  list.addEventListener('mousedown', event => event.preventDefault());
  list.addEventListener('click', event => {
    const option = event.target.closest('[role=option]');
    if (option) choose(Number(option.dataset.index));
  });
  for (const input of document.querySelectorAll('#dir-role, #disc-titles, #contact-title')) {
    input.setAttribute('autocomplete','off');
    input.setAttribute('role','combobox');
    input.setAttribute('aria-autocomplete','list');
    input.setAttribute('aria-expanded','false');
    input.setAttribute('aria-controls',list.id);
    input.addEventListener('focus', async () => {
      const current = ++serial;
      const result = await api('/api/directory/titles', {method:'POST'});
      if (current !== serial || document.activeElement !== input) return;
      saved = Array.isArray(result?.titles) ? result.titles : [];
      if (field === input && active < 0) render(input, true);
    });
    input.addEventListener('click', () => render(input, true));
    input.addEventListener('input', e => {
      if (!e.isComposing && e.isTrusted) render(input);
    });
    input.addEventListener('compositionend', () => render(input));
    input.addEventListener('blur', () => {
      if (field === input) close();
    });
    input.addEventListener('keydown', event => {
      if (event.isComposing) return;
      const k = event.key;
      if (k === 'ArrowDown' || k === 'ArrowUp') {
        if (field !== input) render(input, true);
        if (field !== input) return;
        event.preventDefault();
        if (active >= 0) list.children[active].setAttribute('aria-selected','false');
        active = k === 'ArrowDown' ? (active+1)%choices.length :
          (active < 1 ? choices.length-1 : active-1);
        const opt = list.children[active];
        opt.setAttribute('aria-selected','true');
        input.setAttribute('aria-activedescendant',opt.id);
        opt.scrollIntoView({block:'nearest'});
      } else if (field === input) {
        if (k === 'Enter' && active >= 0) {
          event.preventDefault();
          choose(active);
        } else if (['Escape','Tab','Enter','ArrowLeft','ArrowRight','Home','End'].includes(k)) {
          if (k === 'Escape') event.preventDefault();
          close();
        }
      }
    });
  }
  window.addEventListener('resize', position);
  window.visualViewport?.addEventListener('resize', position);
  window.addEventListener('scroll', e => { if (e.target !== list) position(); }, true);
})();
