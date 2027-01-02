// Private address book. Nothing in this screen queues a prospect or contacts a site.
const localDirectory = (() => {
  const esc = s => (typeof escHtml === 'function' ? escHtml(s) : String(s ?? '')
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;'));
  const T = (fr, en) => (window.sbT ? window.sbT(fr, en) : fr);
  const loc = () => (window.sellbirdI18n?.locale || 'fr-FR');
  const el = key => document.getElementById('dir-' + key);
  const labelsFr = {name:'Nom complet', title:'Poste', company:'Entreprise', domain:'Domaine',
    country:'Pays', city:'Ville', industry:'Secteur', size:'Effectif', email:'E-mail',
    phone:'Téléphone direct', company_city:'Ville de l’entreprise', company_country:'Pays de l’entreprise',
    company_phone:'Standard de l’entreprise', linkedin:'Lien LinkedIn', notes:'Notes personnelles'};
  const labelsEn = {name:'Full name', title:'Job title', company:'Company', domain:'Domain',
    country:'Country', city:'City', industry:'Industry', size:'Headcount', email:'Email',
    phone:'Direct phone', company_city:'Company city', company_country:'Company country',
    company_phone:'Company phone', linkedin:'LinkedIn URL', notes:'Personal notes'};
  const fieldLabel = k => T(labelsFr[k] || k, labelsEn[k] || k);
  const importLabels = {...labelsFr, first_name:'Prénom', last_name:'Nom de famille', campaign:'Campagne',
    sent:'Envois', first:'Premier envoi', last:'Dernier envoi', status:'Statut', replied:'Réponse reçue',
    bounced:'Rebond', unsubscribed:'Désinscrit', reply_at:'Date de réponse', reply:'Dernière réponse',
    corporate_phone:'Standard', no_call:'Ne pas appeler', was_sent:'E-mail envoyé', email_quality:'Qualité e-mail',
    email_checked:'Date de vérification', observed:'Date de relevé', inferred:'Secteur déduit'};
  const importLabelsEn = {...labelsEn, first_name:'First name', last_name:'Last name', campaign:'Campaign',
    sent:'Sent', first:'First send', last:'Last send', status:'Status', replied:'Replied', bounced:'Bounced',
    unsubscribed:'Unsubscribed', reply_at:'Reply date', reply:'Latest reply', corporate_phone:'Company phone',
    no_call:'Do not call', was_sent:'Email sent', email_quality:'Email quality', email_checked:'Verification date',
    observed:'Observation date', inferred:'Inferred industry'};
  const statesFr = {reply:'A répondu', sent:'Déjà contacté', blocked:'Désinscrit',
    bounce:'Rebond', unknown:'Sans historique'};
  const statesEn = {reply:'Replied', sent:'Contacted', blocked:'Unsubscribed',
    bounce:'Bounced', unknown:'No history'};
  const stateLabel = s => T(statesFr[s] || s, statesEn[s] || s);
  const namesFr = {MA:'Maroc', CH:'Suisse', FR:'France', BE:'Belgique'};
  const namesEn = {MA:'Morocco', CH:'Switzerland', FR:'France', BE:'Belgium'};
  const countryLabel = code => Object.hasOwn(namesFr, code) ? T(namesFr[code], namesEn[code]) : code;
  const stateFilterLabel = s => ({
    reply: T('A répondu', 'Replied'),
    sent: T('Contacté sans réponse', 'Contacted, no reply'),
    blocked: T('Désinscrit', 'Unsubscribed'),
    bounce: T('Rebond', 'Bounced'),
    unknown: T('Sans historique', 'No history'),
  })[s] || s;
  const qualityFilterLabel = q => ({
    missing: T('Sans e-mail', 'No email'),
    estimated: T('Supposé', 'Guessed'),
    verified: T('Vérifié', 'Verified'),
    risky: T('Risqué', 'Risky'),
    invalid: T('Invalide / rebond', 'Invalid / bounce'),
    unverified: T('Non vérifié', 'Unverified'),
    inferred: T('Secteur déduit', 'Inferred industry'),
  })[q] || q;
  const date = s => s ? new Date(s).toLocaleDateString(loc()) : '—';
  const fmt = n => Number(n || 0).toLocaleString(loc());
  const when = s => new Date(s).toLocaleString(loc(), {dateStyle:'short', timeStyle:'short'});
  // Initials are decorative. Never build them from email or a job title.
  function monogram(name) {
    const words = (name || '').match(/[\p{L}\p{M}]+/gu);
    if (!words) return '';
    const initials = [words[0], ...(words.length > 1 ? [words.at(-1)] : [])]
      .map(word => Array.from(word)[0]).join('').toUpperCase();
    return `<span class="dir-monogram" aria-hidden="true" data-initials="${esc(initials)}"></span>`;
  }
  const emailStatusMeta = st => ({
    verified: {label: T('Vérifié', 'Verified'), cls: 'dir-qual-good'},
    risky: {label: T('Risqué', 'Risky'), cls: 'dir-qual-warn'},
    guess: {label: T('Supposé', 'Guessed'), cls: 'dir-qual-warn'},
    invalid: {label: T('Invalide', 'Invalid'), cls: 'dir-qual-bad'},
    unverified: {label: T('Non vérifié', 'Unverified'), cls: 'dir-qual-neutral'},
  })[st] || {label: T('Non vérifié', 'Unverified'), cls: 'dir-qual-neutral'};
  const qualityInfo = c => {
    if (c.bounced === 'yes') return {label: T('Rebond signalé', 'Bounce reported'), cls: 'dir-qual-bad'};
    if (!c.email) return {label: T('E-mail absent', 'No email'), cls: 'dir-qual-muted'};
    const q = (c.email_quality || '').toLowerCase();
    if (q === 'verified') return emailStatusMeta('verified');
    if (q === 'risky') return emailStatusMeta('risky');
    if (q === 'extrapolated' || q === 'guess') return emailStatusMeta('guess');
    if (q === 'invalid') return emailStatusMeta('invalid');
    return emailStatusMeta('unverified');
  };
  const quality = c => qualityInfo(c).label;
  const starSvg = saved => `<svg class="dir-star-icon" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M12 2.5l2.9 6 6.6.9-4.8 4.6 1.2 6.5L12 17.4 6.1 20.5l1.2-6.5L2.5 9.4l6.6-.9z" fill="${saved ? 'currentColor' : 'none'}" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"/></svg>`;
  const opts = body => ({method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body)});
  const MULTI_KEYS = ['role', 'city', 'industry'];
  const ROLE_SUGGESTIONS = [
    'Responsable maintenance', 'Responsable technique', 'Responsable production',
    'Responsable des achats', 'Responsable qualité', 'Responsable logistique',
    'Responsable industriel', 'Responsable méthodes', 'Responsable HSE',
    'Responsable RH', 'Responsable des ressources humaines', 'DRH',
    'Directeur d’usine', 'Directrice d’usine', 'Directeur de site', 'Directrice de site',
    'Directeur technique', 'Directrice technique', 'Directeur industriel',
    'Directeur de production', 'Directrice de production', 'Directeur de maintenance',
    'Directeur RH', 'Directeur des ressources humaines', 'Directrice RH', 'Directrice des ressources humaines',
    'Directeur général', 'Directrice générale', 'Directeur financier', 'Directeur commercial',
    'Chef de maintenance', 'Chef de projet', 'Ingénieur maintenance', 'Technicien de maintenance',
    'Plant Manager', 'Plant Director', 'Technical Director', 'Maintenance Manager',
    'Production Manager', 'HR Manager', 'HR Director', 'Head of HR', 'CEO', 'CFO',
  ];
  const normTerm = s => String(s ?? '').normalize('NFD').replace(/\p{M}/gu, '').trim().toLowerCase()
    .replace(/’/g, "'").replace(/\s+/g, ' ');
  const splitTerms = raw => String(raw ?? '').split(';').map(s => s.trim()).filter(Boolean);
  let data, editing, pending, revision = 0, scanning = false, previewId = 0;
  let entity = 'people'; // people | companies
  let lastScrollY = 0, lastMainScrollTop = 0, initialFields, saving = false;
  let activeCardId = null, lastOpenedIndex = -1, lastListRevision = 0, lastErrorState = null;
  let loadingList = false;
  const inFlightFavs = new Set();
  let savingDraft = false, savingBookmark = false, editorSession = 0;
  let activeDraftKind = 'commercial';
  let draftEdits = {commercial: null, application: null};
  let multiTerms = {role: [], city: [], industry: []};
  // Mission 21B: Personal lists, tags, and explicit selection state (strictly local to this PC).
  let personalLists = [], personalTags = [], favoritesCount = 0;
  let activeListId = '', selectedTagIds = new Set(), tagMode = 'all';
  let selectedCardIds = new Set(), selectionAllFiltered = false;
  let lastFilteredSnapshot = null, bulkBusy = false, listsDialogBusy = false, tagsDialogBusy = false;
  let listMergeState = null, listDeleteState = null, bulkListMode = 'add', dialogTriggerEl = null;
  let lastBulkFeedback = {msg: '', isError: false};
  // Mission 21C: Private saved searches & diff state (strictly local, zero background runs).
  let savedSearches = [], activeSavedSearchId = '', savedSearchDiff = null;
  let lastFieldCoverage = null;
  let cachedRoleTitles = [], roleTitlesLoaded = false, roleSuggestIdx = -1, roleSuggestItems = [];
  let rolePickerPending = false, roleSuggestTimer = 0;
  const notice = (msg, error = false) => {
    const n = el('notice');
    if (!n) return;
    n.classList.toggle('dir-error', error);
    n.textContent = msg;
  };
  function combinedTerms(key) {
    if (key === 'role' && entity === 'companies') return [];
    const seen = new Set();
    const out = [];
    for (const term of [...(multiTerms[key] || []), ...splitTerms(el(key)?.value || '')]) {
      const id = normTerm(term);
      if (!id || seen.has(id)) continue;
      seen.add(id);
      out.push(term);
    }
    return out;
  }
  const filters = () => {
    const raw = Object.fromEntries(new FormData(el('filters')));
    for (const key of MULTI_KEYS) {
      if (key === 'role' && entity === 'companies') {
        delete raw.role;
      } else {
        const joined = combinedTerms(key).join('; ');
        if (joined) raw[key] = joined;
        else delete raw[key];
      }
    }
    const out = {...raw, entity, keywords: (el('query')?.value || '').trim()};
    if (activeListId) out.list_id = activeListId;
    if (selectedTagIds.size) {
      out.tag_ids = [...selectedTagIds];
      out.tag_mode = tagMode;
    }
    return out;
  };
  function clearSelection(hideFeedback = false) {
    selectedCardIds.clear();
    selectionAllFiltered = false;
    if (hideFeedback) lastBulkFeedback = {msg: '', isError: false};
    updateBulkBar();
  }
  function setBulkFeedback(msg, isError = false) {
    lastBulkFeedback = {msg: msg || '', isError: Boolean(isError)};
    const box = el('bulk-feedback');
    if (!box) return;
    box.textContent = lastBulkFeedback.msg;
    box.classList.toggle('is-error', lastBulkFeedback.isError);
    box.hidden = !lastBulkFeedback.msg;
  }
  function syncPersonalCatalogUI() {
    const favBadge = el('fav-count');
    if (favBadge) {
      favBadge.textContent = fmt(favoritesCount);
      favBadge.hidden = !favoritesCount && !data;
    }
    const sel = el('list-filter');
    if (sel) {
      const keep = activeListId;
      sel.innerHTML = `<option value="">${esc(T('Toutes les fiches enregistrées', 'All saved contacts'))}</option>`
        + personalLists.map(l =>
          `<option value="${esc(l.id)}" data-no-i18n>${esc(l.name)} (${fmt(l.member_count)})</option>`
        ).join('');
      if (keep && personalLists.some(l => l.id === keep)) sel.value = keep;
      else { sel.value = ''; if (keep && !personalLists.some(l => l.id === keep)) activeListId = ''; }
    }
    const wrap = el('tag-filter-wrap');
    if (wrap) {
      wrap.innerHTML = personalTags.map(t => {
        const pressed = selectedTagIds.has(t.id);
        return `<button type="button" class="dir-tag-pill" data-dir-tag-filter="${esc(t.id)}" aria-pressed="${pressed}" data-no-i18n>${esc(t.name)} (${fmt(t.card_count)})</button>`;
      }).join('');
    }
    const modeSel = el('tag-mode');
    if (modeSel) {
      modeSel.hidden = selectedTagIds.size < 2;
      modeSel.value = tagMode;
    }
  }
  function updateBulkBar() {
    const bar = el('bulk-bar');
    if (!bar) return;
    const total = Number(data?.total || 0);
    const items = data?.items || [];
    bar.hidden = !data || total === 0;
    if (bar.hidden) return;
    const pageIds = items.map(c => c.id);
    const allPageSelected = pageIds.length > 0 && (selectionAllFiltered || pageIds.every(id => selectedCardIds.has(id)));
    if (el('sel-page')) el('sel-page').checked = allPageSelected;
    const selAllBtn = el('sel-all-filtered');
    if (selAllBtn) {
      selAllBtn.textContent = T(`Tout sélectionner (${fmt(total)} filtrées)`, `Select all filtered (${fmt(total)})`);
      selAllBtn.hidden = total <= pageIds.length && selectionAllFiltered;
    }
    const effCount = selectionAllFiltered ? total : selectedCardIds.size;
    const sumEl = el('sel-summary');
    if (sumEl) {
      if (!effCount) {
        sumEl.textContent = T('0 sélectionnée', '0 selected');
      } else if (selectionAllFiltered) {
        sumEl.textContent = T(`${fmt(total)} fiche${total > 1 ? 's' : ''} (tous les résultats filtrés)`, `${fmt(total)} card${total > 1 ? 's' : ''} (all filtered results)`);
      } else {
        sumEl.textContent = T(`${fmt(effCount)} fiche${effCount > 1 ? 's' : ''} sélectionnée${effCount > 1 ? 's' : ''} (coche manuelle)`, `${fmt(effCount)} card${effCount > 1 ? 's' : ''} selected (manual)`);
      }
    }
    const hasSel = effCount > 0 && !bulkBusy;
    for (const id of ['bulk-add-list', 'bulk-remove-list', 'bulk-tags', 'bulk-verify-emails', 'bulk-campaign-commercial', 'bulk-campaign-application']) {
      if (el(id)) el(id).disabled = !hasSel;
    }
    if (el('sel-clear')) el('sel-clear').disabled = !effCount || bulkBusy;
    setBulkFeedback(lastBulkFeedback.msg, lastBulkFeedback.isError);
  }
  function currentSelectionPayload() {
    if (selectionAllFiltered) {
      return {scope: 'filtered', filters: lastFilteredSnapshot || filters()};
    }
    return {scope: 'ids', card_ids: [...selectedCardIds]};
  }
  function currentSelectionLabel() {
    const total = Number(data?.total || 0);
    if (selectionAllFiltered) {
      return T(`${fmt(total)} fiche${total > 1 ? 's' : ''} (tous les résultats filtrés)`, `${fmt(total)} card${total > 1 ? 's' : ''} (all filtered results)`);
    }
    const n = selectedCardIds.size;
    return T(`${fmt(n)} fiche${n > 1 ? 's' : ''} sélectionnée${n > 1 ? 's' : ''}`, `${fmt(n)} selected card${n > 1 ? 's' : ''}`);
  }
  function restoreDialogFocus(fallbackId = 'manage-lists-btn') {
    const target = dialogTriggerEl && dialogTriggerEl.isConnected ? dialogTriggerEl : el(fallbackId);
    dialogTriggerEl = null;
    target?.focus?.({preventScroll: true});
  }
  function updateEntityTabs() {
    const peopleBtn = el('tab-people');
    const compBtn = el('tab-companies');
    if (peopleBtn) peopleBtn.setAttribute('aria-selected', String(entity === 'people'));
    if (compBtn) compBtn.setAttribute('aria-selected', String(entity === 'companies'));
    const roleWrap = el('role-wrap');
    if (roleWrap) roleWrap.hidden = entity === 'companies';
    // Retain the previous job title for People without sending an invisible filter.
    el('role').disabled = entity === 'companies';
    if (el('role-add')) el('role-add').disabled = entity === 'companies';
    if (entity === 'companies') closeRoleSuggestions();
    const meta = el('scope-meta');
    if (meta) meta.textContent = T('Vos contacts enregistrés uniquement', 'Saved contacts only');
  }
  function renderChips() {
    const wrap = el('active-chips');
    const more = el('more');
    const c = filters();
    const multiFields = [
      ['role', T('Fonction du contact', 'Contact role')],
      ['city', T('Ville', 'City')],
      ['industry', T('Secteur', 'Industry')],
      ['company', T('Entreprise', 'Company')],
    ];
    const chips = [];
    for (const [key, label] of multiFields) {
      if (key === 'role' && entity === 'companies') continue;
      const isMulti = MULTI_KEYS.includes(key);
      const parts = isMulti ? combinedTerms(key) : splitTerms(c[key] || '');
      parts.forEach((term, idx) => {
        const valueHtml = isMulti
          ? `<button type="button" class="dir-chip-edit" data-dir-edit="${esc(key)}" data-dir-edit-idx="${idx}" title="${esc(T('Modifier ce critère', 'Edit this filter'))}" data-no-i18n>${esc(term)}</button>`
          : `<span data-no-i18n>${esc(term)}</span>`;
        chips.push(
          `<span class="sc-chip">${esc(label)} : ${valueHtml}`
          + `<button type="button" data-dir-rm="${esc(key)}" data-dir-rm-idx="${idx}" aria-label="${esc(T('Retirer', 'Remove'))} ${esc(label)} ${esc(term)}">×</button></span>`
        );
      });
    }
    if (c.country) {
      const label = countryLabel(c.country);
      chips.push(`<span class="sc-chip">${esc(T('Pays', 'Country'))} : ${esc(label)}<button type="button" data-dir-rm="country" aria-label="${esc(T('Retirer le pays', 'Remove country'))} ${esc(label)}">×</button></span>`);
    }
    if (c.keywords) {
      chips.push(`<span class="sc-chip">${esc(T('Mot-clé', 'Keyword'))} : <span data-no-i18n>${esc(c.keywords)}</span><button type="button" data-dir-rm="keywords" aria-label="${esc(T('Retirer le mot-clé', 'Remove keyword'))}">×</button></span>`);
    }
    if (c.saved) {
      chips.push(`<span class="sc-chip">${esc(T('Ma liste uniquement', 'My list only'))}<button type="button" data-dir-rm="saved" aria-label="${esc(T('Retirer Ma liste uniquement', 'Remove My list only'))}">×</button></span>`);
    }
    if (activeListId) {
      const lst = personalLists.find(l => l.id === activeListId);
      const lName = lst ? lst.name : activeListId;
      chips.push(`<span class="sc-chip">${esc(T('Liste', 'List'))} : <span data-no-i18n>${esc(lName)}</span><button type="button" data-dir-rm="list_id" aria-label="${esc(T('Retirer le filtre liste', 'Remove list filter'))} ${esc(lName)}">×</button></span>`);
    }
    for (const tid of selectedTagIds) {
      const tg = personalTags.find(t => t.id === tid);
      const tName = tg ? tg.name : tid;
      chips.push(`<span class="sc-chip">${esc(T('Étiquette', 'Tag'))} : <span data-no-i18n>${esc(tName)}</span><button type="button" data-dir-rm="tag" data-dir-rm-tag="${esc(tid)}" aria-label="${esc(T('Retirer l’étiquette', 'Remove tag'))} ${esc(tName)}">×</button></span>`);
    }
    if (c.state) {
      chips.push(`<span class="sc-chip">${esc(T('Historique', 'History'))} : ${esc(stateFilterLabel(c.state))}<button type="button" data-dir-rm="state" aria-label="${esc(T('Retirer le filtre historique', 'Remove history filter'))}">×</button></span>`);
    }
    if (c.quality) {
      chips.push(`<span class="sc-chip">${esc(T('Qualité', 'Quality'))} : ${esc(qualityFilterLabel(c.quality))}<button type="button" data-dir-rm="quality" aria-label="${esc(T('Retirer le filtre qualité', 'Remove quality filter'))}">×</button></span>`);
    }
    if (c.profile) {
      chips.push(`<span class="sc-chip">${esc(T('Avec LinkedIn', 'With LinkedIn'))}<button type="button" data-dir-rm="profile" aria-label="${esc(T('Retirer Avec LinkedIn', 'Remove With LinkedIn'))}">×</button></span>`);
    }
    if (c.missing) {
      chips.push(`<span class="sc-chip">${esc(T('Ville ou secteur manquant', 'Missing city or industry'))}<button type="button" data-dir-rm="missing" aria-label="${esc(T('Retirer Ville ou secteur manquant', 'Remove missing city or industry'))}">×</button></span>`);
    }
    if (wrap) wrap.innerHTML = chips.join('');
    const advCount = ['company', 'industry', 'state', 'quality', 'profile', 'missing'].filter(k => Boolean(c[k])).length;
    if (more) {
      const sum = more.querySelector('summary');
      if (sum) sum.textContent = T('Plus de filtres', 'More filters') + (advCount ? ' (' + advCount + ')' : '');
    }
  }
  function removeTermFromKey(key, idx) {
    const all = combinedTerms(key);
    const target = Number.isInteger(idx) && idx >= 0 && idx < all.length ? all[idx] : null;
    if (target === null) {
      if (MULTI_KEYS.includes(key)) multiTerms[key] = [];
      const input = el(key);
      if (input) input.value = '';
      return null;
    }
    const targetNorm = normTerm(target);
    if (MULTI_KEYS.includes(key)) {
      multiTerms[key] = multiTerms[key].filter(t => normTerm(t) !== targetNorm);
    }
    const input = el('filters').querySelector(`[name="${key}"]`);
    if (input) {
      const remaining = splitTerms(input.value).filter(t => normTerm(t) !== targetNorm);
      input.value = remaining.join('; ');
    }
    return target;
  }
  function commitInput(key) {
    const input = el(key);
    if (!input || !MULTI_KEYS.includes(key)) return;
    if (key === 'role' && entity === 'companies') return;
    const incoming = splitTerms(input.value);
    if (!incoming.length) {
      input.focus({preventScroll: true});
      return;
    }
    const existing = new Set(multiTerms[key].map(normTerm));
    for (const term of incoming) {
      const id = normTerm(term);
      if (id && !existing.has(id)) {
        existing.add(id);
        multiTerms[key].push(term);
      }
    }
    input.value = '';
    if (key === 'role') closeRoleSuggestions();
    invalidate();
    input.focus({preventScroll: true});
  }
  function editChip(key, idxStr) {
    if (!MULTI_KEYS.includes(key)) return;
    const idx = Number(idxStr);
    const removed = removeTermFromKey(key, idx);
    if (removed === null) return;
    if (key === 'industry' && el('more') && !el('more').open) el('more').open = true;
    const input = el(key);
    if (input) {
      const existingTyped = splitTerms(input.value);
      input.value = existingTyped.length ? [...existingTyped, removed].join('; ') : removed;
      invalidate();
      input.focus({preventScroll: true});
      const len = input.value.length;
      input.setSelectionRange?.(len, len);
    } else {
      invalidate();
    }
  }
  function closeRoleSuggestions() {
    clearTimeout(roleSuggestTimer);
    const box = el('role-suggestions');
    const input = el('role');
    if (box) {
      box.hidden = true;
      box.replaceChildren();
    }
    roleSuggestIdx = -1;
    roleSuggestItems = [];
    if (input && input.getAttribute('aria-controls') === 'dir-role-suggestions') {
      input.setAttribute('aria-controls', 'job-title-list');
      const jt = document.getElementById('job-title-list');
      if (!jt || jt.hidden) input.setAttribute('aria-expanded', 'false');
      input.removeAttribute('aria-activedescendant');
    }
  }
  function roleQuerySegment(input) {
    const pos = input.selectionStart ?? input.value.length;
    const start = input.value.slice(0, pos).lastIndexOf(';') + 1;
    const next = input.value.indexOf(';', pos);
    const end = next < 0 ? input.value.length : next;
    return {start, end, query: input.value.slice(start, end)};
  }
  function updateRoleSuggestions() {
    const input = el('role');
    const box = el('role-suggestions');
    if (!input || !box || document.activeElement !== input || entity === 'companies') {
      closeRoleSuggestions();
      return;
    }
    const jt = document.getElementById('job-title-list');
    if (jt && !jt.hidden) {
      closeRoleSuggestions();
      return;
    }
    const {query} = roleQuerySegment(input);
    const q = normTerm(query);
    if (!q) {
      closeRoleSuggestions();
      return;
    }
    const used = new Set(multiTerms.role.map(normTerm));
    const seen = new Set();
    const matches = [];
    const arShortcuts = [
      [['rh', 'drh', 'hr', 'ressources humaines', 'human resources', 'الموارد البشرية', 'موارد بشرية'],
       ['Responsable RH', 'Directeur RH', 'DRH', 'HR Manager', 'HR Director', 'Head of HR']],
      [['maint', 'maintenance', 'الصيانة', 'مسؤول الصيانة', 'تقني'],
       ['Responsable maintenance', 'Maintenance Manager', 'Directeur technique', 'Technical Director', 'Chef de maintenance']],
      [['prod', 'production', 'usine', 'plant', 'الإنتاج', 'مصنع'],
       ['Responsable production', 'Production Manager', 'Directeur de production', 'Plant Manager', 'Directeur d’usine']],
      [['dg', 'pdg', 'ceo', 'cfo', 'daf', 'المدير العام', 'المالية'],
       ['Directeur général', 'CEO', 'Directeur financier', 'CFO', 'DAF']],
      [['achats', 'purchasing', 'procurement', 'commercial', 'sales', 'المشتريات', 'تجاري'],
       ['Responsable des achats', 'Directeur commercial', 'Sales Manager', 'Responsable logistique']],
    ];
    const extraTitles = [];
    for (const [aliases, expanded] of arShortcuts) {
      if (aliases.some(a => {
        const na = normTerm(a);
        return na === q || (q.length >= 2 && na.startsWith(q)) || (q.length >= 3 && na.includes(q));
      })) {
        extraTitles.push(...expanded);
      }
    }
    const extraSet = new Set(extraTitles);
    for (const title of [...extraTitles, ...ROLE_SUGGESTIONS, ...cachedRoleTitles]) {
      const id = normTerm(title);
      if (!id || seen.has(id) || used.has(id)) continue;
      const hit = id.includes(q) || extraSet.has(title);
      if (!hit) continue;
      seen.add(id);
      matches.push(title);
      if (matches.length >= 12) break;
    }
    if (!matches.length || (matches.length === 1 && normTerm(matches[0]) === q)) {
      closeRoleSuggestions();
      return;
    }
    roleSuggestItems = matches;
    box.setAttribute('aria-label', T('Suggestions de fonctions', 'Suggested contact roles'));
    roleSuggestIdx = -1;
    box.replaceChildren(...matches.map((title, i) => {
      const opt = document.createElement('div');
      opt.setAttribute('role', 'option');
      opt.setAttribute('aria-selected', 'false');
      opt.id = 'dir-role-opt-' + i;
      opt.dataset.roleOpt = String(i);
      opt.textContent = title;
      return opt;
    }));
    box.hidden = false;
    input.setAttribute('aria-controls', 'dir-role-suggestions');
    input.setAttribute('aria-expanded', 'true');
  }
  function chooseRoleSuggestion(idx) {
    const input = el('role');
    const chosen = roleSuggestItems[idx];
    if (!input || !chosen) return;
    const {start, end} = roleQuerySegment(input);
    const rest = (input.value.slice(0, start) + ';' + input.value.slice(end));
    const existing = new Set(multiTerms.role.map(normTerm));
    for (const term of [...splitTerms(rest), chosen]) {
      const id = normTerm(term);
      if (id && !existing.has(id)) {
        existing.add(id);
        multiTerms.role.push(term);
      }
    }
    input.value = '';
    closeRoleSuggestions();
    invalidate();
    input.focus({preventScroll: true});
  }
  async function loadRoleTitlesOnce() {
    if (roleTitlesLoaded) return;
    roleTitlesLoaded = true;
    try {
      const result = await api('/api/directory/titles', {method: 'POST'});
      cachedRoleTitles = Array.isArray(result?.titles) ? result.titles : [];
    } catch { /* Offline or unavailable: static suggestions remain available. */ }
  }
  function removeFilter(key, idxStr, restoreFocus = false) {
    const form = el('filters');
    if (key === 'keywords') {
      el('query').value = '';
    } else if (key === 'country') {
      el('country').value = '';
    } else if (key === 'saved') {
      el('saved').checked = false;
    } else if (key === 'profile' || key === 'missing') {
      const cb = form.querySelector(`input[name="${key}"]`);
      if (cb) cb.checked = false;
    } else if (['state', 'quality'].includes(key)) {
      const sel = form.querySelector(`select[name="${key}"]`);
      if (sel) sel.value = '';
    } else if (['role', 'city', 'industry', 'company'].includes(key)) {
      removeTermFromKey(key, Number(idxStr));
    }
    invalidate();
    if (restoreFocus) {
      const nextBtn = el('active-chips')?.querySelector(`button[data-dir-rm="${key}"]`)
        || el('active-chips')?.querySelector('button[data-dir-rm]');
      const fallback = (key === 'keywords' ? el('query') : el(key));
      if (nextBtn) nextBtn.focus({preventScroll: true});
      else if (fallback && fallback.offsetParent && !fallback.disabled) fallback.focus({preventScroll: true});
      else el('more')?.querySelector('summary')?.focus({preventScroll: true});
    }
  }
  function toggleLabel() {
    const toggle = el('toggle');
    if (!toggle) return;
    const expanded = toggle.getAttribute('aria-expanded') === 'true';
    const {country, keywords, ...rest} = filters();
    const tag = country ? countryLabel(country) : T('Tous les pays', 'All countries');
    const count = Object.entries(rest).filter(([k, v]) => k !== 'entity' && Boolean(v)).length;
    toggle.textContent = (expanded ? T('Masquer les filtres', 'Hide filters') : T('Filtres', 'Filters')) + ' · ' + tag + (count ? ' (+' + count + ')' : '');
  }
  if (el('toggle')) {
    el('toggle').onclick = () => {
      el('toggle').setAttribute('aria-expanded', String(el('toggle').getAttribute('aria-expanded') !== 'true'));
      toggleLabel();
    };
  }
  async function request(action, body = {}) {
    let result;
    try {
      result = await api('/api/directory/' + action, opts(body));
    } catch (err) {
      const e = new Error('Base locale indisponible (hors ligne).');
      e.offline = true;
      throw e;
    }
    if (!result) {
      const e = new Error('Base locale inaccessible. Vérifiez que Lodége Prospection est ouvert.');
      e.offline = true;
      throw e;
    }
    if (result.success === false) throw new Error(result.message || 'Base locale indisponible.');
    return result;
  }
  function showStateCard(title, detail, actionsHtml = '', isError = false) {
    el('start').hidden = true;
    el('pages').hidden = true;
    el('results-head').hidden = true;
    el('list').innerHTML = `<div class="dir-empty${isError ? ' dir-state-error' : ''}" role="${isError ? 'alert' : 'status'}">`
      + `<strong>${escHtml(title)}</strong><p>${escHtml(detail)}</p>`
      + (actionsHtml ? `<div class="btn-group dir-state-actions">${actionsHtml}</div>` : '')
      + `</div>`;
  }
  function renderErrorState(errState) {
    const title = errState.offline
      ? T('Base locale hors ligne ou inaccessible', 'Local database offline or unavailable')
      : T('Erreur lors de la recherche', 'Search error');
    const retryLabel = T('Réessayer', 'Retry');
    const editLabel = T('Modifier les filtres', 'Modify filters');
    showStateCard(
      title,
      errState.message,
      `<button type="button" class="btn btn-primary btn-sm" id="dir-retry-btn">${esc(retryLabel)}</button>`
      + `<button type="button" class="btn btn-secondary btn-sm" id="dir-edit-filters-btn">${esc(editLabel)}</button>`,
      true
    );
    if (el('retry-btn')) el('retry-btn').onclick = () => load(errState.page);
    if (el('edit-filters-btn')) el('edit-filters-btn').onclick = () => invalidate();
  }
  function syncActiveRowHighlight() {
    el('list')?.querySelectorAll('.dir-item').forEach(item => {
      const match = activeCardId !== null && Number(item.dataset.cardId) === activeCardId;
      item.classList.toggle('is-active', match);
      const btn = item.querySelector('.dir-record');
      if (btn) {
        if (match) btn.setAttribute('aria-current', 'true');
        else btn.removeAttribute('aria-current');
      }
    });
  }
  function focusRecoveryAction() {
    const fallback = el('list')?.querySelector(
      '#dir-search-pc, #dir-see-companies, #dir-all-countries, #dir-clear-filters, #dir-modify-filters, #dir-empty-import, #dir-retry-btn'
    );
    (fallback || el('search-btn'))?.focus({preventScroll: true});
  }
  function focusNearestOrRecovery(targetCardId, fallbackIdx) {
    if (targetCardId !== null) {
      const exact = el('list')?.querySelector(`.dir-record[data-card-id="${targetCardId}"]`);
      if (exact) {
        exact.focus({preventScroll: true});
        exact.scrollIntoView?.({block: 'nearest'});
        return true;
      }
    }
    const rows = el('list')?.querySelectorAll('.dir-record') || [];
    if (rows.length) {
      const idx = Math.min(Math.max(0, fallbackIdx), rows.length - 1);
      rows[idx].focus({preventScroll: true});
      rows[idx].scrollIntoView?.({block: 'nearest'});
      return true;
    }
    focusRecoveryAction();
    return false;
  }
  function resetAllFiltersAndReload(runSearch = false) {
    multiTerms = {role: [], city: [], industry: []};
    el('filters').reset();
    el('query').value = '';
    el('country').value = '';
    closeRoleSuggestions();
    if (runSearch) load(1);
    else invalidate();
  }
  function placeText(city, code) {
    return [city, code ? countryLabel(code) : ''].filter(Boolean).join(', ');
  }
  function locationLines(c, byCompany) {
    const work = placeText(c.city, c.country);
    const hq = placeText(c.company_city, c.company_country);
    const samePlace = work && hq && normTerm(work) === normTerm(hq);
    const industry = c.industry
      ? c.industry + (c.derived_sector ? ' (' + T('déduit', 'inferred') + ')' : '')
      : '';
    if (byCompany) {
      const parts = [];
      if (hq) parts.push(T('Siège : ', 'HQ: ') + hq);
      if (work && !samePlace) parts.push(T('Travail : ', 'Work: ') + work);
      if (!hq && !work) parts.push(T('Localisation non renseignée', 'Location not provided'));
      return {
        primary: industry || T('Secteur non renseigné', 'Industry not provided'),
        secondary: parts.join(' · '),
      };
    }
    const parts = [];
    if (work) parts.push(work);
    else if (hq) parts.push(T('Siège : ', 'HQ: ') + hq);
    if (work && hq && !samePlace) parts.push(T('Siège : ', 'HQ: ') + hq);
    if (industry) parts.push(industry);
    return {
      primary: c.company || '—',
      secondary: parts.join(' · ') || T('Lieu non renseigné', 'Location not provided'),
    };
  }
  function render(d) {
    lastErrorState = null;
    loadingList = false;
    if (Array.isArray(d.personal_lists)) personalLists = d.personal_lists;
    if (Array.isArray(d.personal_tags)) personalTags = d.personal_tags;
    if (typeof d.favorites_count === 'number') favoritesCount = d.favorites_count;
    if (d.field_coverage && typeof d.field_coverage === 'object') {
      lastFieldCoverage = d.field_coverage;
      const tc = Number(lastFieldCoverage.with_technologies || 0);
      if (el('technology-wrap')) el('technology-wrap').hidden = tc <= 0;
      if (el('field-coverage')) {
        const tot = Number(lastFieldCoverage.total_cards || 0);
        el('field-coverage').textContent = tot
          ? T(
              `Couverture mesurée (${fmt(tot)} fiches) : Taille ${fmt(lastFieldCoverage.with_size || 0)} · E-mail vérifié ${fmt(lastFieldCoverage.with_verified_email || 0)} · Date ${fmt(lastFieldCoverage.with_observed_or_updated || 0)} · Technologies ${fmt(tc)}${tc ? '' : ' (masqué tant que non renseigné)'}`,
              `Measured coverage (${fmt(tot)} cards): Size ${fmt(lastFieldCoverage.with_size || 0)} · Verified email ${fmt(lastFieldCoverage.with_verified_email || 0)} · Date ${fmt(lastFieldCoverage.with_observed_or_updated || 0)} · Technologies ${fmt(tc)}${tc ? '' : ' (hidden until populated)'}`
            )
          : '';
      }
    }
    if (d.saved_search_diff) {
      savedSearchDiff = d.saved_search_diff;
      renderSavedSearchDiff();
    }
    syncPersonalCatalogUI();
    el('start').hidden = true;
    el('pages').hidden = !d.total;
    el('results-head').hidden = false;
    const audit = d.audit || {};
    const errors = audit.errors || [];
    const last = d.last && JSON.parse(d.last.report);
    const conflict = last?.conflicts || 0;
    const stale = audit.checked && Date.now() - Date.parse(audit.checked) > 150000;
    el('audit').classList.toggle('has-error', Boolean(errors.length || stale || conflict));
    el('audit-title').textContent = (errors.length || conflict ? 'Import à contrôler' : stale ? 'Contrôle en retard' :
      'Mise à jour automatique') + (audit.checked ? ' · Dernier contrôle le ' + when(audit.checked) : ' · Premier contrôle en cours');
    el('audit-details').textContent = [
      'Lodége Prospection contrôle le dossier d’import chaque minute pendant son fonctionnement. Il harmonise les formats et complète le secteur si le nom, le domaine et le pays concordent sans ambiguïté. Vos corrections restent prioritaires.',
      d.last && 'Dernier fichier · ' + d.last.source + ' · ' + summary(last),
      conflict && 'Lignes de données en conflit (hors en-tête) · ' + (last.conflict_rows || []).join(', '),
      audit.changes && 'Dernière intervention automatique · ' + when(audit.changes.checked) + ' · ' + summary(audit.changes),
      ...errors].filter(Boolean).join('\n');
    const selected = el('country').value;
    const countries = {MA:0, ...d.countries};
    const totalAll = Object.values(countries).reduce((a, b) => a + b, 0);
    el('country').innerHTML = `<option value="">${esc(T('Tous les pays', 'All countries'))} (${fmt(totalAll)})</option>` +
      Object.keys(countries).filter(Boolean).map(code =>
        `<option value="${escHtml(code)}" ${code === 'MA' ? 'selected' : ''}>${escHtml(countryLabel(code))} (${fmt(countries[code])})</option>`).join('');
    el('country').value = selected;
    toggleLabel();
    const byCompany = entity === 'companies';
    const distinctCompanies = amount(
      d.companies,
      T('entreprise distincte', 'distinct company'),
      T('entreprises distinctes', 'distinct companies')
    );
    const recordsCount = amount(d.total, T('fiche', 'record'), T('fiches', 'records'));
    el('stats').innerHTML =
      `<span class="dir-count-main"><strong>${byCompany ? amount(d.companies, T('entreprise', 'company'), T('entreprises', 'companies')) : amount(d.total, T('personne', 'person'), T('personnes', 'people'))}</strong></span>`
      + `<span class="dir-count-sep">·</span>`
      + `<span>${byCompany ? recordsCount : distinctCompanies}</span>`
      + (d.replies ? `<span class="dir-count-sep">·</span><span>${fmt(d.replies)} ${esc(d.replies > 1 ? T('réponses', 'replies') : T('réponse', 'reply'))}</span>` : '')
      + (d.missing ? `<span class="dir-count-sep">·</span><span>${fmt(d.missing)} ${esc(T('à compléter', 'to complete'))}</span>` : '');
    el('coverage').textContent = d.total && d.missing
      ? `${T('Ville sur', 'City on')} ${amount(d.cities, T('fiche', 'record'), T('fiches', 'records'))} · ${T('Secteur sur', 'Industry on')} ${fmt(d.industries)}`
      : '';
    if (d.total) {
      const h1 = byCompany ? T('Entreprise et domaine', 'Company & domain') : T('Nom et fonction', 'Name & role');
      const h2 = byCompany ? T('Secteur et localisation', 'Industry & location') : T('Entreprise et lieu', 'Company & location');
      const h3 = byCompany ? T('Coordonnées', 'Contact details') : T('Contact et qualité', 'Contact & quality');
      const h4 = T('Statut et mise à jour', 'Status & updated');
      const l1 = byCompany ? T('Entreprise', 'Company') : T('Personne', 'Person');
      const l2 = byCompany ? T('Secteur / lieu', 'Industry / loc.') : T('Entreprise / lieu', 'Company / loc.');
      const l3 = T('Contact', 'Contact');
      const l4 = T('Statut', 'Status');
      el('list').innerHTML =
        `<div class="dir-row dir-head"><span class="dir-head-chk" aria-hidden="true"></span><span>${esc(h1)}</span><span>${esc(h2)}</span><span>${esc(h3)}</span><span>${esc(h4)}</span><span class="dir-head-action" aria-hidden="true"></span></div>` +
        d.items.map((c, i) => {
          const isCompanyOnly = !c.name && !c.email && !c.linkedin;
          const mainTitle = byCompany ? (c.company || T('Entreprise sans nom', 'Unnamed company')) : (c.name || c.company || c.email || T('Nom inconnu', 'Unknown name'));
          const mainSub = byCompany
            ? [c.domain || T('Domaine non renseigné', 'No domain'), c.name || (isCompanyOnly ? T('Entreprise seule', 'Company only') : '')].filter(Boolean).join(' · ')
            : (c.title || T('Fonction non renseignée', 'Role not provided'));
          const loc = locationLines(c, byCompany);
          const saved = Boolean(c.personal?.saved);
          const hasDraft = hasAnySavedDraft(c);
          const savedBadge = saved ? ` <span class="dir-status dir-saved-badge">${esc(T('Ma liste', 'My list'))}</span>` : '';
          const draftBadge = hasDraft ? ` <span class="dir-status dir-draft-badge">${esc(T('Brouillon', 'Draft'))}</span>` : '';
          const listBadges = (c.lists || []).map(l => ` <span class="dir-status dir-list-badge" data-no-i18n dir="auto">${esc(l.name)}</span>`).join('');
          const tagBadges = (c.tags || []).map(t => ` <span class="dir-status dir-tag-badge" data-no-i18n dir="auto">#${esc(t.name)}</span>`).join('');
          const diffNew = savedSearchDiff?.new_ids?.includes(String(c.id));
          const diffUpd = savedSearchDiff?.updated_ids?.includes(String(c.id));
          const diffBadge = diffNew
            ? ` <span class="dir-status dir-diff-new">${esc(T('Nouveau', 'New'))}</span>`
            : (diffUpd ? ` <span class="dir-status dir-diff-updated">${esc(T('Mis à jour', 'Updated'))}</span>` : '');
          const q = qualityInfo(c);
          const primaryContact = byCompany ? (c.company_phone || c.email || c.phone || '—') : (c.email || c.phone || '—');
          const altChannels = [
            byCompany && c.company_phone && c.email ? c.email : '',
            !byCompany && c.email && c.phone ? c.phone : '',
            c.linkedin ? 'LinkedIn' : '',
          ].filter(Boolean).join(' · ');
          const noCallBadge = c.no_call === 'yes' ? ` <span class="dir-status dir-flag-bad">${esc(T('Ne pas appeler', 'Do not call'))}</span>` : '';
          const isActive = activeCardId !== null && c.id === activeCardId;
          const isChecked = selectionAllFiltered || selectedCardIds.has(c.id);
          const favName = c.name || c.company || T('cette fiche', 'this record');
          const favLabel = saved
            ? T(`Retirer ${favName} de ma liste`, `Remove ${favName} from my list`)
            : T(`Ajouter ${favName} à ma liste`, `Add ${favName} to my list`);
          const updatedLabel = c.updated ? T('Màj ', 'Upd ') + date(c.updated) : (c.last ? T('Dernier envoi (CSV) ', 'Last CSV send ') + date(c.last) : T('Date inconnue', 'Unknown date'));
          const displayState = (c.state === 'sent' && c.source && /csv/i.test(c.source))
            ? T('Déjà contacté (CSV)', 'Contacted (CSV)')
            : stateLabel(c.state);
          return `<div class="dir-item${isActive ? ' is-active' : ''}" data-card-id="${c.id}">
            <label class="dir-row-chk-wrap"><input type="checkbox" class="dir-row-chk" data-chk-id="${c.id}"${isChecked ? ' checked' : ''} aria-label="${esc(T('Sélectionner', 'Select'))} ${esc(favName)}"></label>
            <button type="button" class="dir-row dir-record" data-i="${i}" data-card-id="${c.id}"${isActive ? ' aria-current="true"' : ''}>
              <span class="dir-identity"><span class="dir-col-label">${esc(l1)}</span>${monogram(byCompany ? c.company : c.name)}<strong data-no-i18n dir="auto">${escHtml(mainTitle)}</strong>${(savedBadge || draftBadge || diffBadge || listBadges || tagBadges) ? `<span class="dir-row-badges">${diffBadge}${savedBadge}${draftBadge}${listBadges}${tagBadges}</span>` : ''}<small class="dir-role-sub" data-no-i18n dir="auto">${escHtml(mainSub)}</small></span>
              <span class="dir-col-company"><span class="dir-col-label">${esc(l2)}</span><strong class="dir-company-main" data-no-i18n dir="auto">${escHtml(loc.primary)}</strong><small data-no-i18n dir="auto">${escHtml(loc.secondary)}</small></span>
              <span class="dir-col-contact"><span class="dir-col-label">${esc(l3)}</span><span class="dir-contact-main" data-no-i18n>${escHtml(primaryContact)}</span><small class="dir-contact-meta"><span class="dir-status dir-qual ${q.cls}">${esc(q.label)}</span>${noCallBadge}${altChannels ? ` <span class="dir-alt-channels" data-no-i18n>${escHtml(altChannels)}</span>` : ''}</small></span>
              <span class="dir-col-status"><span class="dir-col-label">${esc(l4)}</span><b class="dir-status dir-${c.state}">${esc(displayState)}</b><small>${escHtml(updatedLabel)}</small></span>
            </button>
            <button type="button" class="dir-row-fav" data-fav-id="${c.id}" aria-pressed="${saved}" aria-label="${esc(favLabel)}" title="${esc(saved ? T('Retirer de ma liste', 'Remove from my list') : T('Ajouter à ma liste', 'Add to my list'))}"${inFlightFavs.has(c.id) ? ' disabled' : ''}>${starSvg(saved)}</button>
          </div>`;
        }).join('');
    } else if (totalAll && el('saved').checked) {
      const title = d.list_empty ? T('Votre liste est vide', 'Your list is empty')
        : T('Aucun résultat dans votre liste', 'No matches in your list');
      const hint = d.local_matches > 0
        ? amount(d.local_matches, T('fiche', 'record')) + T(' sur ce PC avec les mêmes critères.', ' on this PC with the same filters.')
        : T('Aucune fiche sur ce PC ne correspond aux autres critères. Modifiez les filtres.', 'No records on this PC match the other criteria. Adjust your filters.');
      el('list').innerHTML = `<div class="dir-empty" role="status"><strong>${esc(title)}</strong><p>${esc(hint)}</p>`
        + '<div class="btn-group dir-state-actions">'
        + (d.local_matches > 0 ? `<button type="button" class="btn btn-primary btn-sm" id="dir-search-pc">${esc(T('Voir les résultats sur ce PC', 'View matches on this PC'))}</button>` : '')
        + `<button type="button" class="btn btn-secondary btn-sm" id="dir-modify-filters">${esc(T('Modifier les filtres', 'Modify filters'))}</button></div></div>`;
      if (el('search-pc')) el('search-pc').onclick = () => {
        el('saved').checked = false;
        el('search-btn').focus();
        load(1);
      };
      el('modify-filters').onclick = () => el('saved').focus();
    } else if (d.matching_companies > 0 && entity === 'people') {
      el('list').innerHTML = `<div class="dir-empty" role="status"><strong>${esc(T('0 personne trouvée pour ces filtres', '0 people found for these filters'))}</strong>`
        + `<p>${amount(d.matching_companies, T('entreprise', 'company'), T('entreprises', 'companies'))} ${esc(T('avec les autres critères, sans filtre de poste.', 'match the other criteria without the job title filter.'))}</p>`
        + `<div class="btn-group dir-state-actions">`
        + `<button type="button" class="btn btn-primary btn-sm" id="dir-see-companies">${esc(T('Voir les entreprises', 'View companies'))}</button>`
        + `<button type="button" class="btn btn-secondary btn-sm" id="dir-modify-filters">${esc(T('Modifier les filtres', 'Modify filters'))}</button>`
        + `</div></div>`;
      if (el('see-companies')) el('see-companies').onclick = () => switchEntity('companies', true);
      if (el('modify-filters')) el('modify-filters').onclick = () => el('role').focus();
    } else {
      const hasCriteria = Boolean(filters().role || filters().keywords || filters().city || filters().industry || filters().company || filters().state || filters().quality || filters().profile || filters().missing || selected);
      el('list').innerHTML = `<div class="dir-empty" role="status"><strong>${totalAll ? esc(T('Aucun résultat pour ces filtres', 'No results for these filters')) : esc(T('Votre base est prête à recevoir ses premières fiches', 'Your base is ready for its first records'))}</strong>`
        + `<p>${totalAll ? esc(T('Retirez un filtre ou modifiez vos critères.', 'Remove a filter or adjust your criteria.')) : esc(T('Importez un fichier ou créez une fiche à la main.', 'Import a file or create a card manually.'))}</p>`
        + (totalAll ? `<div class="btn-group dir-state-actions">`
          + (selected ? `<button type="button" class="btn btn-secondary btn-sm" id="dir-all-countries">${esc(T('Tous les pays', 'All countries'))}</button>` : '')
          + (hasCriteria ? `<button type="button" class="btn btn-ghost btn-sm" id="dir-clear-filters">${esc(T('Réinitialiser les filtres', 'Reset filters'))}</button>` : '')
          + `<button type="button" class="btn btn-ghost btn-sm" id="dir-modify-filters">${esc(T('Modifier les filtres', 'Modify filters'))}</button></div>`
          : `<div class="btn-group dir-state-actions">`
          + `<button type="button" class="btn btn-primary btn-sm" id="dir-empty-import">${esc(T('Importer Excel ou CSV', 'Import Excel or CSV'))}</button>`
          + `<button type="button" class="btn btn-secondary btn-sm" id="dir-empty-add">${esc(T('+ Nouvelle fiche', '+ New card'))}</button></div>`)
        + `</div>`;
      if (el('all-countries')) el('all-countries').onclick = () => { el('country').value = ''; load(1); };
      if (el('clear-filters')) el('clear-filters').onclick = () => resetAllFiltersAndReload(false);
      if (el('modify-filters')) el('modify-filters').onclick = () => (el('role').offsetParent ? el('role') : el('query')).focus();
      if (el('empty-import')) el('empty-import').onclick = () => window.sellbirdProspection.openImportWizard();
      if (el('empty-add')) el('empty-add').onclick = () => edit(null);
    }
    el('prev').disabled = d.page <= 1;
    el('next').disabled = d.page * d.page_size >= d.total;
    const totalPages = Math.max(1, Math.ceil(d.total / d.page_size));
    const startIdx = d.total ? (d.page - 1) * d.page_size + 1 : 0;
    const endIdx = d.total ? startIdx + d.items.length - 1 : 0;
    el('page').textContent = d.total
      ? T(`Page ${d.page} / ${totalPages} · ${fmt(startIdx)}–${fmt(endIdx)} sur ${fmt(d.total)}`,
          `Page ${d.page} / ${totalPages} · ${fmt(startIdx)}–${fmt(endIdx)} of ${fmt(d.total)}`)
      : `0 / 0`;
    el('history').textContent = d.last ? T('Dernier import · ', 'Latest import · ') + d.last.source + ' · ' + date(d.last.imported) : '';
    updateBulkBar();
  }
  async function load(page = 1, {restoreFocus = null, scrollTop = false, runId = ''} = {}) {
    const rev = ++revision;
    const criteria = filters();
    const previous = {...lastFilteredSnapshot};
    delete previous.page;
    if (runId || JSON.stringify(previous) !== JSON.stringify(criteria)) {
      activeSavedSearchId = runId;
      savedSearchDiff = null;
      renderSavedSearchDiff();
    }
    const reqFilters = {...criteria, page};
    lastFilteredSnapshot = {...reqFilters};
    if (runId) reqFilters.saved_search_id = runId;
    // A locale change must not replace a pending request or error with the previous page.
    data = null;
    el('pages').hidden = true;
    el('results-head').hidden = true;
    if (el('bulk-bar')) el('bulk-bar').hidden = true;
    for (const id of ['stats', 'coverage']) el(id).replaceChildren();
    loadingList = true;
    lastErrorState = null;
    renderChips();
    el('start').hidden = true;
    el('list').innerHTML = `<div class="dir-empty" role="status"><strong>${esc(T('Recherche en cours…', 'Searching…'))}</strong><p>${esc(T('Consultation de votre base privée sur ce PC.', 'Checking your private database on this PC.'))}</p></div>`;
    try {
      const result = await request('search', reqFilters);
      if (rev === revision) {
        data = result;
        if (el('editor').open) lastListRevision = revision;
        notice('');
        render(data);
        if (scrollTop) el('results-head')?.scrollIntoView?.({block: 'nearest'});
        if (restoreFocus) focusNearestOrRecovery(restoreFocus.cardId, restoreFocus.index);
      }
    } catch (e) {
      if (rev !== revision) return;
      loadingList = false;
      notice(e.message, true);
      lastErrorState = {offline: Boolean(e.offline), message: e.message, page};
      renderErrorState(lastErrorState);
    }
  }
  function openSaved(savedOnly = true) {
    // Explicit search from Contacts. Clear unrelated filters, including the default country.
    multiTerms = {role: [], city: [], industry: []};
    activeListId = '';
    selectedTagIds.clear();
    tagMode = 'all';
    clearSelection(true);
    el('filters').reset();
    el('country').value = '';
    el('saved').checked = savedOnly;
    entity = 'people';
    updateEntityTabs();
    syncPersonalCatalogUI();
    queueMicrotask(() => load(1));
  }
  function switchEntity(next, runNow = false) {
    if (entity === next && !runNow) return;
    entity = next;
    updateEntityTabs();
    renderChips();
    if (runNow) load(1);
    else invalidate();
  }
  function invalidate() {
    ++revision;
    data = null;
    if (el('bulk-bar')) el('bulk-bar').hidden = true;
    loadingList = false;
    lastErrorState = null;
    activeCardId = null;
    lastOpenedIndex = -1;
    el('pages').hidden = true;
    el('results-head').hidden = true;
    for (const id of ['list', 'stats', 'coverage']) el(id).replaceChildren();
    el('start').hidden = false;
    const criteria = filters();
    const hasFilter = Boolean(criteria.role || criteria.keywords || criteria.saved || criteria.city || criteria.industry || criteria.company || criteria.state || criteria.quality || criteria.profile || criteria.missing);
    el('example').hidden = hasFilter || entity === 'companies';
    el('start').querySelector('strong').textContent = hasFilter
      ? T('Vos critères sont prêts', 'Your criteria are ready')
      : T('Qui souhaitez-vous trouver ?', 'Who would you like to find?');
    el('start').querySelector('p').textContent = hasFilter
      ? T('Cliquez sur Rechercher pour afficher les fiches correspondantes (0 appel externe).', 'Click Search to display matching records (0 external calls).')
      : T('Choisissez vos critères, puis lancez la recherche. Aucune fiche n’est préchargée.', 'Pick your criteria, then start the search. No records are preloaded.');
    renderChips();
    toggleLabel();
  }
  const amount = (n, one, many = one + 's') => fmt(n) + ' ' + ((n > 1 || (Number(n) === 0 && window.sellbirdLang?.() === 'en')) ? many : one);
  const summary = r => [
    amount(r.added, T('ajout', 'addition')),
    amount(r.updated, T('mise à jour', 'update'), T('mises à jour', 'updates')),
    amount(r.corrected || 0, T('correction', 'correction')),
    amount(r.conflicts, T('conflit écarté', 'conflict skipped'), T('conflits écartés', 'conflicts skipped')),
  ].join(' · ');
  const unchanged = r => amount(r.unchanged, T('fiche inchangée', 'unchanged record'), T('fiches inchangées', 'unchanged records'));
  async function sync(force = false) {
    if (scanning) return;
    scanning = true;
    try {
      const r = await request('sync');
      if (r.files || r.errors.length || r.corrected || force) {
        const msg = [summary(r), ...r.errors].join(' · ');
        notice(msg, !!r.errors.length);
        if (force) el('preview').textContent = msg;
      }
      if (data) await load(data.page);
    } catch (e) { notice(e.message, true); if (force) el('preview').textContent = e.message; }
    finally { scanning = false; }
  }
  function cardSummary(c) {
    const place = (city, country) => [city, countryLabel(country)].filter(Boolean).join(', ');
    const work = place(c.city, c.country);
    const hq = place(c.company_city, c.company_country);
    const rows = [
      [T('Fonction du contact', 'Contact role'), c.title || (c.name ? T('Non renseignée', 'Not provided') : '')],
      [T('Entreprise', 'Company'), [c.company, c.domain].filter(Boolean).join(' · ')],
      [T('Lieu de travail', 'Work location'), work || (!hq ? T('Non renseigné', 'Not provided') : '')],
      [T('Siège de l’entreprise', 'Company HQ'), hq && normTerm(hq) !== normTerm(work) ? hq : (!work ? hq : '')],
      [T('E-mail', 'Email'), c.email || T('Non renseigné', 'Not provided')],
      [T('Fiabilité', 'Reliability'), [quality(c), c.email_source || '', c.email_checked ? date(c.email_checked) : ''].filter(Boolean).join(' · ')],
      [T('Téléphone direct', 'Direct phone'), c.phone || T('Non renseigné', 'Not provided')],
      [T('Standard', 'Switchboard'), c.company_phone],
      [T('Origine et mise à jour', 'Source & updated'), [c.source, c.updated ? date(c.updated) : ''].filter(Boolean).join(' · ')],
    ];
    const flags = [
      c.no_call === 'yes' && T('Ne pas appeler', 'Do not call'),
      c.state === 'blocked' && T('Désinscrit', 'Unsubscribed'),
      c.state === 'bounce' && T('Rebond signalé', 'Bounce reported'),
    ].filter(Boolean);
    const warning = flags.length ? `<strong class="dir-warning dir-summary-alert" role="alert">${esc(flags.join(' · '))}</strong>` : '';
    return warning + '<dl>' + rows.filter(([, value]) => value).map(([label, value]) =>
      `<dt>${esc(label)}</dt><dd data-no-i18n dir="auto">${esc(value)}</dd>`).join('') + '</dl>';
  }
  function renderEditorBadges(c) {
    const wrap = el('editor-badges');
    if (!wrap) return;
    if (!c) {
      wrap.innerHTML = '';
      return;
    }
    const pills = [];
    if (c.personal?.saved) pills.push(`<span class="dir-status dir-saved-badge">${esc(T('Ma liste', 'My list'))}</span>`);
    if (savedDraftEntry(c, 'commercial').draft) pills.push(`<span class="dir-status dir-draft-badge">${esc(T('Brouillon commercial', 'Sales draft'))}</span>`);
    if (savedDraftEntry(c, 'application').draft) pills.push(`<span class="dir-status dir-draft-badge">${esc(T('Candidature spontanée', 'Spontaneous application'))}</span>`);
    if (c.state === 'blocked') pills.push(`<span class="dir-status dir-flag-bad">${esc(T('Désinscrit', 'Unsubscribed'))}</span>`);
    if (c.no_call === 'yes') pills.push(`<span class="dir-status dir-flag-bad">${esc(T('Ne pas appeler', 'Do not call'))}</span>`);
    if (c.state === 'bounce') pills.push(`<span class="dir-status dir-qual-bad">${esc(T('Rebond signalé', 'Bounce reported'))}</span>`);
    if (c.tags?.length) {
      for (const t of c.tags) {
        pills.push(`<span class="dir-status dir-tag-badge" data-no-i18n dir="auto">#${esc(t.name)}</span>`);
      }
    }
    wrap.innerHTML = pills.join('');
  }
  function renderEditorMemberships(c) {
    const box = el('editor-memberships');
    if (!box) return;
    if (!c) { box.hidden = true; box.replaceChildren(); return; }
    const cLists = Array.isArray(c.lists) ? c.lists : [];
    const cTags = Array.isArray(c.tags) ? c.tags : [];
    const availLists = personalLists.filter(l => !cLists.some(m => m.id === l.id));
    const availTags = personalTags.filter(t => !cTags.some(m => m.id === t.id));
    box.innerHTML = `
      <div class="dir-mem-section">
        <span class="dir-mem-head">${esc(T('Listes personnelles', 'Personal lists'))}</span>
        <div class="dir-mem-chips">
          ${cLists.length ? cLists.map(l => `<span class="dir-mem-chip" data-no-i18n dir="auto">${esc(l.name)}<button type="button" data-ed-rm-list="${esc(l.id)}" aria-label="${esc(T('Retirer de', 'Remove from'))} ${esc(l.name)}">×</button></span>`).join('')
            : `<span class="dir-hint">${esc(T('Aucune liste personnelle.', 'No personal list.'))}</span>`}
        </div>
        ${availLists.length ? `<div class="dir-mem-add">
          <select class="form-input" id="dir-ed-list-select" aria-label="${esc(T('Choisir une liste', 'Pick a list'))}">
            <option value="">${esc(T('Ajouter à une liste…', 'Add to a list…'))}</option>
            ${availLists.map(l => `<option value="${esc(l.id)}" data-no-i18n>${esc(l.name)}</option>`).join('')}
          </select>
          <button type="button" class="btn btn-secondary btn-sm" id="dir-ed-add-list">${esc(T('Ajouter', 'Add'))}</button>
        </div>` : ''}
      </div>
      <div class="dir-mem-section">
        <span class="dir-mem-head">${esc(T('Étiquettes personnelles', 'Personal tags'))}</span>
        <div class="dir-mem-chips">
          ${cTags.length ? cTags.map(t => `<span class="dir-mem-chip" data-no-i18n dir="auto">#${esc(t.name)}<button type="button" data-ed-rm-tag="${esc(t.id)}" aria-label="${esc(T('Retirer l’étiquette', 'Remove tag'))} ${esc(t.name)}">×</button></span>`).join('')
            : `<span class="dir-hint">${esc(T('Aucune étiquette.', 'No tags.'))}</span>`}
        </div>
        ${availTags.length ? `<div class="dir-mem-add">
          <select class="form-input" id="dir-ed-tag-select" aria-label="${esc(T('Choisir une étiquette', 'Pick a tag'))}">
            <option value="">${esc(T('Ajouter une étiquette…', 'Add a tag…'))}</option>
            ${availTags.map(t => `<option value="${esc(t.id)}" data-no-i18n>${esc(t.name)}</option>`).join('')}
          </select>
          <button type="button" class="btn btn-secondary btn-sm" id="dir-ed-add-tag">${esc(T('Ajouter', 'Add'))}</button>
        </div>` : ''}
      </div>`;
    box.querySelectorAll('[data-ed-rm-list]').forEach(btn => {
      btn.onclick = async () => {
        btn.disabled = true;
        try {
          await request('list_members_remove', {list_id: btn.dataset.edRmList, scope: 'ids', card_ids: [c.id]});
          c.lists = (c.lists || []).filter(l => l.id !== btn.dataset.edRmList);
          await refreshPersonalListsMeta();
          renderEditorBadges(c);
          renderEditorMemberships(c);
          if (data) await load(data.page);
        } catch (e) { el('saved-state').textContent = e.message; btn.disabled = false; }
      };
    });
    box.querySelectorAll('[data-ed-rm-tag]').forEach(btn => {
      btn.onclick = async () => {
        btn.disabled = true;
        try {
          await request('tags_remove', {tag_ids: [btn.dataset.edRmTag], scope: 'ids', card_ids: [c.id]});
          c.tags = (c.tags || []).filter(t => t.id !== btn.dataset.edRmTag);
          await refreshPersonalListsMeta();
          renderEditorBadges(c);
          renderEditorMemberships(c);
          if (data) await load(data.page);
        } catch (e) { el('saved-state').textContent = e.message; btn.disabled = false; }
      };
    });
    const addListBtn = el('ed-add-list');
    if (addListBtn) addListBtn.onclick = async () => {
      const lid = el('ed-list-select')?.value;
      if (!lid) return;
      addListBtn.disabled = true;
      try {
        await request('list_members_add', {list_id: lid, scope: 'ids', card_ids: [c.id]});
        const lst = personalLists.find(l => l.id === lid);
        if (lst && !(c.lists || []).some(l => l.id === lid)) c.lists = [...(c.lists || []), lst];
        await refreshPersonalListsMeta();
        renderEditorBadges(c);
        renderEditorMemberships(c);
        if (data) await load(data.page);
      } catch (e) { el('saved-state').textContent = e.message; addListBtn.disabled = false; }
    };
    const addTagBtn = el('ed-add-tag');
    if (addTagBtn) addTagBtn.onclick = async () => {
      const tid = el('ed-tag-select')?.value;
      if (!tid) return;
      addTagBtn.disabled = true;
      try {
        await request('tags_apply', {tag_ids: [tid], scope: 'ids', card_ids: [c.id]});
        const tg = personalTags.find(t => t.id === tid);
        if (tg && !(c.tags || []).some(t => t.id === tid)) c.tags = [...(c.tags || []), tg];
        await refreshPersonalListsMeta();
        renderEditorBadges(c);
        renderEditorMemberships(c);
        if (data) await load(data.page);
      } catch (e) { el('saved-state').textContent = e.message; addTagBtn.disabled = false; }
    };
  }
  async function refreshPersonalListsMeta() {
    try {
      const r = await request('lists', {});
      if (Array.isArray(r.lists)) personalLists = r.lists;
      if (Array.isArray(r.tags)) personalTags = r.tags;
      if (typeof r.favorites_count === 'number') favoritesCount = r.favorites_count;
      syncPersonalCatalogUI();
    } catch { /* ignore transient refresh errors */ }
  }
  const fields = () => JSON.stringify([...new FormData(el('form'))]);
  function savedDraftEntry(card, kind) {
    const entry = card?.personal?.drafts?.[kind];
    if (entry && typeof entry === 'object') {
      return {draft: entry.draft || '', revision: Number(entry.revision || 0)};
    }
    if (kind === 'commercial') {
      return {draft: card?.personal?.draft || '', revision: Number(card?.personal?.revision || 0)};
    }
    return {draft: '', revision: 0};
  }
  const currentDraftText = kind =>
    draftEdits[kind] !== null ? draftEdits[kind] : savedDraftEntry(editing, kind).draft;
  function hasDraftChanges() {
    if (!editing) return false;
    for (const kind of ['commercial', 'application']) {
      const cur = (kind === activeDraftKind && !el('personal').hidden)
        ? el('draft').value
        : currentDraftText(kind);
      if (cur !== savedDraftEntry(editing, kind).draft) return true;
    }
    return false;
  }
  function hasAnySavedDraft(card) {
    return Boolean(savedDraftEntry(card, 'commercial').draft || savedDraftEntry(card, 'application').draft);
  }
  function updateDraftTabs() {
    const commBtn = el('draft-kind-commercial');
    const appBtn = el('draft-kind-application');
    if (commBtn) commBtn.setAttribute('aria-selected', String(activeDraftKind === 'commercial'));
    if (appBtn) appBtn.setAttribute('aria-selected', String(activeDraftKind === 'application'));
    if (el('draft-label')) {
      el('draft-label').textContent = activeDraftKind === 'application'
        ? T('Brouillon privé · Candidature spontanée', 'Private draft · Spontaneous application')
        : T('Brouillon privé · Contact commercial', 'Private draft · Sales outreach');
    }
    if (el('draft-hint')) {
      el('draft-hint').textContent = activeDraftKind === 'application'
        ? T('Facultatif, modifiable, sans IA ni pièce jointe. Aucun envoi automatique.', 'Optional, editable, no AI or attachment. Nothing is sent automatically.')
        : T('Facultatif, modifiable, sans IA. Aucun envoi automatique.', 'Optional, editable, no AI. Nothing is sent automatically.');
    }
    const warn = el('draft-warning');
    if (warn) {
      const flags = [];
      if (editing?.state === 'blocked') flags.push(T('Contact désinscrit : respectez l’opposition.', 'Unsubscribed contact: respect opt-out.'));
      if (editing?.no_call === 'yes') flags.push(T('Ne pas appeler.', 'Do not call.'));
      if (editing?.state === 'bounce') flags.push(T('Rebond e-mail signalé sur cette fiche.', 'Email bounce reported on this record.'));
      warn.textContent = flags.join(' · ');
      warn.hidden = !flags.length;
    }
  }
  function buildStarterTemplate(card, kind) {
    const name = (card?.name || '').trim();
    const company = (card?.company || '').trim();
    if (kind === 'application') {
      return T(
        `Bonjour${name ? ' ' + name : ''},\n\nJe vous adresse ma candidature spontanée pour rejoindre ${company || 'votre équipe'} en tant que [poste visé].\n[Précisez ce que vous pouvez apporter à l’équipe.]\nSeriez-vous disponible pour un échange ?\n\nBien cordialement,\n[Votre nom]`,
        `Hello${name ? ' ' + name : ''},\n\nI would like to join ${company || 'your team'} as a [role].\n[Briefly explain what you could contribute.]\nWould you be available for a short conversation?\n\nBest regards,\n[Your name]`
      );
    }
    return T(
      `Bonjour${name ? ' ' + name : ''},\n\nJe souhaite proposer à ${company || 'votre équipe'} [votre solution et son bénéfice].\nSeriez-vous disponible pour en discuter ?\n\nBien cordialement,\n[Votre nom]`,
      `Hello${name ? ' ' + name : ''},\n\nI would like to help ${company || 'your team'} [describe the benefit of your solution].\nWould you be available to discuss it?\n\nBest regards,\n[Your name]`
    );
  }
  function switchDraftKind(nextKind, focusTab = false) {
    if (nextKind !== 'commercial' && nextKind !== 'application') return;
    if (editing && !el('personal').hidden) {
      draftEdits[activeDraftKind] = el('draft').value;
    }
    activeDraftKind = nextKind;
    updateDraftTabs();
    el('draft').value = currentDraftText(activeDraftKind);
    el('saved-state').textContent = hasDraftChanges()
      ? T('Modifications non enregistrées · Sur ce PC uniquement', 'Unsaved changes · On this PC only')
      : T('Sur ce PC uniquement · Aucun envoi', 'On this PC only · No email sent');
    if (focusTab) el('draft-kind-' + activeDraftKind)?.focus({preventScroll: true});
    else el('draft').focus({preventScroll: true});
  }
  function showMode(mode) {
    const read = mode === 'read';
    const modeName = read ? T('Lecture', 'View') : mode === 'draft' ? T('Brouillon', 'Draft') : T('Édition', 'Edit');
    el('mode').textContent = modeName + ' · ' + T('Base privée', 'Private base');
    el('actions').hidden = el('summary').hidden = !read;
    if (el('editor-memberships')) el('editor-memberships').hidden = !read || !editing;
    if (read && editing) renderEditorMemberships(editing);
    el('back').hidden = read || !editing;
    el('personal').hidden = mode !== 'draft';
    el('form').hidden = mode !== 'edit';
    el('info').hidden = !editing || !read;
    if (mode === 'draft') {
      updateDraftTabs();
      el('draft').value = currentDraftText(activeDraftKind);
    }
    el('saved-state').textContent = read
      ? T('Enregistré sur ce PC · Aucun envoi', 'Saved on this PC · No email sent')
      : T('Sur ce PC uniquement · Aucun envoi', 'On this PC only · No email sent');
    el('editor').scrollTop = 0;
    const target = read ? el('editor-title') : mode === 'draft' ? el('draft') : el('form').elements.namedItem('name');
    target.focus({preventScroll: true});
  }
  function showPersonal() {
    const saved = !!editing?.personal?.saved;
    el('bookmark').setAttribute('aria-pressed', String(saved));
    el('bookmark').textContent = saved ? T('Retirer de ma liste', 'Remove from my list') : T('Ajouter à ma liste', 'Add to my list');
    el('compose').textContent = hasAnySavedDraft(editing) ? T('Reprendre le brouillon', 'Resume draft') : T('Rédiger un brouillon', 'Write a draft');
    renderEditorBadges(editing);
    updateDraftTabs();
    el('draft').value = currentDraftText(activeDraftKind);
  }
  function renderCardText(c) {
    el('editor-title').textContent = c ? c.name || c.company || T('Fiche privée', 'Private record') : T('Nouvelle fiche', 'New record');
    el('role-line').textContent = [c?.title, c?.name && c.company].filter(Boolean).join(' · ');
    renderEditorBadges(c);
    el('summary').innerHTML = c ? cardSummary(c) : '';
    const link = safeHref(c?.linkedin);
    const site = c?.domain ? safeHref('https://' + c.domain) : '';
    const secondaryMeta = [
      c?.industry ? `${T('Secteur', 'Industry')} : ${c.industry}` : '',
      c?.size ? `${T('Effectif', 'Headcount')} : ${c.size}` : '',
    ].filter(Boolean).join(' · ');
    const isCsvHistory = Boolean(c && c.source && /csv/i.test(c.source) && Number(c.sent) > 0);
    const localSendHint = isCsvHistory
      ? T(' · Historique importé CSV · Aucun envoi depuis cette application', ' · Imported CSV history · No send from this app')
      : (c && !Number(c.sent) ? T(' · Aucun envoi depuis cette application', ' · No send from this app') : '');
    el('info').innerHTML = c ? `<p><b>${esc(isCsvHistory ? T('Déjà contacté (historique CSV)', 'Contacted (CSV history)') : stateLabel(c.state))}</b>${Number(c.sent) ? ' · ' + amount(c.sent, T('envoi', 'send'), T('envois', 'sends')) : ''}${c.last ? ' · ' + date(c.last) : ''}${esc(localSendHint)}
      ${c.campaign ? ' · <span data-no-i18n>' + escHtml(c.campaign) + '</span>' : ''} ${c.status ? ' · <span data-no-i18n>' + escHtml(c.status) + '</span>' : ''}</p>
      ${secondaryMeta ? `<p class="dir-hint" data-no-i18n>${esc(secondaryMeta)}</p>` : ''}
      ${c.notes ? '<details><summary>' + esc(T('Notes personnelles', 'Personal notes')) + '</summary><p data-no-i18n>' + esc(c.notes) + '</p></details>' : ''}
      ${c.reply ? '<details><summary>' + esc(T('Dernière réponse', 'Latest reply')) + ' · ' + date(c.reply_at) + '</summary><p class="dir-reply" data-no-i18n>' + escHtml(c.reply) + '</p></details>' : ''}
      <p class="dir-hint"><span data-no-i18n>${escHtml(c.source)}</span> · ${esc(T('Mise à jour du ', 'Updated '))}${date(c.updated)}</p>
      ${c.derived_sector ? '<p class="dir-hint">' + esc(T('Secteur déduit des autres fiches de cette entreprise.', 'Industry inferred from other records for this company.')) + '</p>' : ''}
      ${c.email && c.domain && !c.email.endsWith('@' + c.domain) ? '<p class="dir-warning">' + esc(T('Le domaine de l’adresse diffère du site de l’entreprise. Vérifiez avant utilisation.', 'Email domain differs from the company website. Verify before use.')) + '</p>' : ''}
      <div class="dir-info-links">${link ? '<a class="dir-link" href="' + link + '" rel="noopener noreferrer" target="_blank">' + esc(T('Voir LinkedIn ↗', 'View LinkedIn ↗')) + '</a>' : ''}
      ${site ? '<a class="dir-link" href="' + site + '" rel="noopener noreferrer" target="_blank">' + esc(T('Site web ↗', 'Website ↗')) + '</a>' : ''}</div>` : '';
  }
  const fieldTitle = (c, k) => fieldLabel(k) + (c?.locked.includes(k) ? ' · ' + T('corrigé', 'edited') : '');
  function edit(c, rowIndex = -1) {
    ++editorSession;
    savingDraft = savingBookmark = false;
    el('draft').readOnly = false;
    activeDraftKind = !savedDraftEntry(c, 'commercial').draft && savedDraftEntry(c, 'application').draft
      ? 'application' : 'commercial';
    draftEdits = {commercial: null, application: null};
    editing = c;
    activeCardId = c?.id ?? null;
    lastOpenedIndex = rowIndex >= 0 ? rowIndex : (c && data?.items ? data.items.findIndex(x => x.id === c.id) : -1);
    lastListRevision = revision;
    lastScrollY = window.scrollY;
    lastMainScrollTop = document.querySelector('.main')?.scrollTop || 0;
    syncActiveRowHighlight();
    showPersonal();
    const form = el('form');
    form.querySelector('.dir-error').textContent = '';
    renderCardText(c);
    form.querySelector('.dir-fields').innerHTML = Object.keys(labelsFr).map(k => {
      const val = escHtml(c ? c[k] : k === 'country' ? el('country').value : '');
      const input = k === 'notes' ? `<textarea class="form-input" name="notes" maxlength="30000">${val}</textarea>` :
        `<input class="form-input" name="${k}" maxlength="512" value="${val}">`;
      return `<label><span data-no-i18n>${esc(fieldTitle(c, k))}</span>${input}</label>`;
    }).join('');
    initialFields = fields();
    el('editor').showModal();
    showMode(c ? 'read' : 'edit');
  }
  el('edit').onclick = () => { if (!saving) showMode('edit'); };
  el('compose').onclick = () => { if (!saving) showMode('draft'); };
  if (el('draft-kind-commercial')) el('draft-kind-commercial').onclick = () => switchDraftKind('commercial');
  if (el('draft-kind-application')) el('draft-kind-application').onclick = () => switchDraftKind('application');
  document.querySelectorAll('.dir-draft-tabs [role="tab"]').forEach(tab => {
    tab.addEventListener('keydown', event => {
      if (event.key === 'ArrowRight' || event.key === 'ArrowLeft') {
        event.preventDefault();
        switchDraftKind(activeDraftKind === 'commercial' ? 'application' : 'commercial', true);
      }
    });
  });
  el('draft').addEventListener('input', () => {
    if (editing) draftEdits[activeDraftKind] = el('draft').value;
    el('saved-state').textContent = hasDraftChanges()
      ? T('Modifications non enregistrées · Sur ce PC uniquement', 'Unsaved changes · On this PC only')
      : T('Sur ce PC uniquement · Aucun envoi', 'On this PC only · No email sent');
  });
  if (el('draft-template')) {
    el('draft-template').onclick = () => {
      if (!editing || el('draft').readOnly) return;
      if (el('draft').value.trim() && !window.confirm(T('Remplacer le texte actuel par le modèle court ?', 'Replace current text with the short template?'))) {
        return;
      }
      const text = buildStarterTemplate(editing, activeDraftKind);
      el('draft').value = text;
      draftEdits[activeDraftKind] = text;
      el('saved-state').textContent = T('Modèle inséré (non enregistré) · Modifiable', 'Template inserted (unsaved) · Editable');
      el('draft').focus({preventScroll: true});
    };
  }
  function hasChanges() {
    return el('editor').open && (fields() !== initialFields || hasDraftChanges());
  }
  function allowClose() {
    return !saving && (!hasChanges() || window.confirm(T('Abandonner les modifications non enregistrées ?', 'Discard unsaved changes?')));
  }
  window.addEventListener('beforeunload', event => {
    if (saving || hasChanges()) {
      event.preventDefault();
      event.returnValue = true;
    }
  });
  el('back').onclick = () => {
    if (!allowClose()) return;
    el('form').reset();
    el('form').querySelector('.dir-error').textContent = '';
    draftEdits = {commercial: null, application: null};
    showPersonal();
    showMode('read');
  };
  el('editor').oncancel = event => { if (!allowClose()) event.preventDefault(); };
  // A background WebView2 can defer the dialog's close event until the next paint.
  // Track the actual open state so that focus and session cleanup also work while hidden.
  new MutationObserver(() => {
    if (el('editor').open) return;
    ++editorSession;
    savingDraft = savingBookmark = false;
    el('draft').readOnly = false;
    draftEdits = {commercial: null, application: null};
    const closedCard = editing;
    const savedIndex = lastOpenedIndex;
    const listUnchanged = revision === lastListRevision;
    editing = null;
    window.scrollTo(0, lastScrollY);
    const main = document.querySelector('.main');
    if (main) main.scrollTop = lastMainScrollTop;
    syncActiveRowHighlight();
    if (!closedCard) {
      el('add')?.focus({preventScroll: true});
    } else if (!listUnchanged) {
      el('search-btn')?.focus({preventScroll: true});
    } else {
      focusNearestOrRecovery(activeCardId, savedIndex);
    }
  }).observe(el('editor'), {attributes: true, attributeFilter: ['open']});
  function ensurePersonalShape(card) {
    const prev = card.personal || {};
    return {
      card_id: card.id,
      saved: Number(prev.saved || 0),
      draft: prev.draft || '',
      revision: Number(prev.revision || 0),
      bookmark_revision: Number(prev.bookmark_revision ?? prev.revision ?? 0),
      drafts: {
        commercial: {...(prev.drafts?.commercial || {draft: prev.draft || '', revision: Number(prev.revision || 0)})},
        application: {...(prev.drafts?.application || {draft: '', revision: 0})},
      },
    };
  }
  async function saveFavorite() {
    const card = editing;
    const session = editorSession;
    if (!card || savingBookmark) return;
    const targetSaved = !card.personal?.saved;
    const prevRev = Number(card.personal?.bookmark_revision ?? card.personal?.revision ?? 0);
    savingBookmark = true;
    el('saved-state').textContent = T('Enregistrement…', 'Saving…');
    try {
      const result = await request('personal', {
        id: card.id, updated: card.updated, revision: prevRev, saved: targetSaved,
      });
      const prev = ensurePersonalShape(card);
      card.personal = {...prev, saved: result.saved ? 1 : 0, bookmark_revision: result.revision};
      if (data && el('saved').checked && !result.saved && session === editorSession && editing?.id === card.id) {
        await load(data.page);
      } else if (data && session === editorSession) {
        render(data);
      }
      if (session === editorSession && editing?.id === card.id && el('editor').open) {
        showPersonal();
        el('saved-state').textContent = hasDraftChanges()
          ? T('Liste mise à jour · Brouillon non enregistré', 'List updated · Unsaved draft')
          : T('Enregistré sur ce PC · Aucun envoi', 'Saved on this PC · No email sent');
      }
    } catch (e) {
      if (session === editorSession && editing?.id === card.id && el('editor').open) {
        el('saved-state').textContent = e.message;
      }
    } finally {
      if (session === editorSession) savingBookmark = false;
    }
  }
  async function saveDraft() {
    const card = editing;
    const session = editorSession;
    const kind = activeDraftKind;
    if (!card || savingDraft) return;
    const text = el('draft').value;
    const draftRev = savedDraftEntry(card, kind).revision;
    savingDraft = true;
    el('draft').readOnly = true;
    el('saved-state').textContent = T('Enregistrement…', 'Saving…');
    try {
      const result = await request('personal', {
        id: card.id, updated: card.updated, draft_kind: kind, draft: text, draft_revision: draftRev,
      });
      const prev = ensurePersonalShape(card);
      prev.drafts[kind] = {draft: text, revision: result.draft_revision};
      card.personal = {
        ...prev,
        draft: kind === 'commercial' ? text : prev.drafts.commercial.draft,
        revision: typeof result.revision === 'number' ? result.revision : prev.revision,
      };
      if (session === editorSession && editing?.id === card.id && el('editor').open) {
        if (activeDraftKind === kind && el('draft').value === text) draftEdits[kind] = null;
        else if (draftEdits[kind] === text) draftEdits[kind] = null;
        showPersonal();
        if (data) render(data);
        if (!el('personal').hidden && activeDraftKind === kind && !hasDraftChanges()) showMode('read');
        el('saved-state').textContent = hasDraftChanges()
          ? T('Enregistré sur ce PC · Un autre brouillon reste à enregistrer', 'Saved on this PC · Another draft is unsaved')
          : T('Enregistré sur ce PC · Aucun envoi', 'Saved on this PC · No email sent');
      }
    } catch (e) {
      if (session === editorSession && editing?.id === card.id && el('editor').open) {
        el('saved-state').textContent = e.message;
      }
    } finally {
      if (session === editorSession) {
        savingDraft = false;
        el('draft').readOnly = false;
      }
    }
  }
  el('bookmark').onclick = () => saveFavorite();
  el('save-personal').onclick = () => saveDraft();
  el('form').onsubmit = async event => {
    event.preventDefault();
    const form = el('form');
    if (saving || form.hidden) return;
    const card = Object.fromEntries(new FormData(form));
    saving = form.inert = true;
    try {
      await request('save', {id: editing?.id || 0, updated: editing?.updated, card});
      notice('');
      if (data) await load(data.page);
      el('editor').close();
      if (!el('notice').classList.contains('dir-error')) notice(T('Fiche enregistrée sur ce PC.', 'Record saved on this PC.'));
    } catch (e) { form.querySelector('.dir-error').textContent = e.message; }
    finally { saving = form.inert = false; }
  };
  el('add').onclick = () => edit(null);
  if (el('tab-people')) el('tab-people').onclick = () => switchEntity('people');
  if (el('tab-companies')) el('tab-companies').onclick = () => switchEntity('companies');
  if (el('active-chips')) {
    el('active-chips').onclick = event => {
      const editBtn = event.target.closest('button[data-dir-edit]');
      if (editBtn) {
        editChip(editBtn.dataset.dirEdit, editBtn.dataset.dirEditIdx);
        return;
      }
      const btn = event.target.closest('button[data-dir-rm]');
      if (!btn) return;
      if (btn.dataset.dirRm === 'list_id') {
        activeListId = '';
        clearSelection(true);
        syncPersonalCatalogUI();
        load(1);
        return;
      }
      if (btn.dataset.dirRm === 'tag') {
        selectedTagIds.delete(btn.dataset.dirRmTag);
        clearSelection(true);
        syncPersonalCatalogUI();
        load(1);
        return;
      }
      removeFilter(btn.dataset.dirRm, btn.dataset.dirRmIdx, true);
    };
  }
  for (const key of MULTI_KEYS) {
    const addBtn = el(key + '-add');
    if (addBtn) addBtn.onclick = () => commitInput(key);
    const input = el(key);
    if (!input) continue;
    input.addEventListener('keydown', event => {
      if (event.isComposing) return;
      if (key === 'role') {
        const box = el('role-suggestions');
        const jt = document.getElementById('job-title-list');
        if (box && !box.hidden) {
          if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
            event.preventDefault();
            if (roleSuggestIdx >= 0) box.children[roleSuggestIdx]?.setAttribute('aria-selected', 'false');
            roleSuggestIdx = event.key === 'ArrowDown'
              ? (roleSuggestIdx + 1) % roleSuggestItems.length
              : (roleSuggestIdx < 1 ? roleSuggestItems.length - 1 : roleSuggestIdx - 1);
            const activeOpt = box.children[roleSuggestIdx];
            if (activeOpt) {
              activeOpt.setAttribute('aria-selected', 'true');
              input.setAttribute('aria-activedescendant', activeOpt.id);
              activeOpt.scrollIntoView({block: 'nearest'});
            }
            return;
          }
          if (event.key === 'Enter' && roleSuggestIdx >= 0) {
            event.preventDefault();
            chooseRoleSuggestion(roleSuggestIdx);
            return;
          }
          if (event.key === 'Escape') {
            event.preventDefault();
            closeRoleSuggestions();
            return;
          }
        } else if (jt && !jt.hidden && event.key === 'Enter' && input.getAttribute('aria-activedescendant')) {
          rolePickerPending = true;
          queueMicrotask(() => {
            if (rolePickerPending) {
              rolePickerPending = false;
              if (input.value.trim()) commitInput('role');
            }
          });
        }
      }
      if (event.key === 'Backspace' && !input.value && multiTerms[key].length) {
        event.preventDefault();
        input.value = multiTerms[key].pop();
        invalidate();
        const len = input.value.length;
        input.setSelectionRange?.(len, len);
      }
    });
  }
  if (el('role')) {
    el('role').addEventListener('focus', () => { loadRoleTitlesOnce(); });
    el('role').addEventListener('input', () => {
      clearTimeout(roleSuggestTimer);
      roleSuggestTimer = setTimeout(updateRoleSuggestions, 0);
    });
    el('role').addEventListener('blur', () => {
      clearTimeout(roleSuggestTimer);
      closeRoleSuggestions();
    });
  }
  if (el('role-suggestions')) {
    el('role-suggestions').addEventListener('mousedown', event => event.preventDefault());
    el('role-suggestions').addEventListener('click', event => {
      const opt = event.target.closest('[data-role-opt]');
      if (opt) chooseRoleSuggestion(Number(opt.dataset.roleOpt));
    });
  }
  document.addEventListener('click', event => {
    const opt = event.target.closest?.('#job-title-list [role="option"]');
    if (opt && document.activeElement === el('role')) {
      queueMicrotask(() => {
        if (el('role')?.value.trim()) commitInput('role');
      });
    }
  });
  async function toggleCardFavorite(card, triggerEl = null) {
    if (!card || inFlightFavs.has(card.id)) return;
    const listRev = revision;
    const idx = data?.items ? data.items.findIndex(x => x.id === card.id) : -1;
    const targetSaved = !card.personal?.saved;
    const prevRev = Number(card.personal?.bookmark_revision ?? card.personal?.revision ?? 0);
    inFlightFavs.add(card.id);
    if (triggerEl) triggerEl.disabled = true;
    try {
      const result = await request('personal', {
        id: card.id, updated: card.updated, revision: prevRev, saved: targetSaved,
      });
      const prev = ensurePersonalShape(card);
      card.personal = {...prev, saved: result.saved ? 1 : 0, bookmark_revision: result.revision};
      if (editing?.id === card.id && el('editor').open) showPersonal();
      if (listRev !== revision || !data) return;
      if (el('saved').checked && !result.saved) {
        const nextCandidate = data.items[idx + 1]?.id ?? data.items[idx - 1]?.id ?? null;
        inFlightFavs.delete(card.id);
        await load(data.page, {restoreFocus: {cardId: nextCandidate, index: idx}});
      } else {
        inFlightFavs.delete(card.id);
        render(data);
        el('list')?.querySelector(`.dir-row-fav[data-fav-id="${card.id}"]`)?.focus({preventScroll: true});
      }
      notice(result.saved
        ? T('Ajouté à votre liste privée sur ce PC.', 'Added to your private list on this PC.')
        : T('Retiré de votre liste privée.', 'Removed from your private list.'));
    } catch (e) {
      if (listRev === revision) notice(e.message, true);
    } finally {
      inFlightFavs.delete(card.id);
      const liveBtn = el('list')?.querySelector(`.dir-row-fav[data-fav-id="${card.id}"]`);
      if (liveBtn) liveBtn.disabled = false;
      if (triggerEl && triggerEl.isConnected) triggerEl.disabled = false;
    }
  }
  el('list').onclick = event => {
    const chk = event.target.closest('input.dir-row-chk');
    if (chk) {
      event.stopPropagation();
      const id = Number(chk.dataset.chkId);
      if (selectionAllFiltered) {
        // Switching from "all filtered" to manual drops hidden pages explicitly.
        selectionAllFiltered = false;
        selectedCardIds = new Set((data?.items || []).map(c => c.id));
      }
      if (chk.checked) selectedCardIds.add(id);
      else selectedCardIds.delete(id);
      updateBulkBar();
      return;
    }
    if (event.target.closest('.dir-row-chk-wrap')) {
      event.stopPropagation();
      return;
    }
    const fav = event.target.closest('button[data-fav-id]');
    if (fav && data?.items) {
      event.stopPropagation();
      const card = data.items.find(c => c.id === Number(fav.dataset.favId));
      if (card) toggleCardFavorite(card, fav);
      return;
    }
    const row = event.target.closest('button[data-i]');
    if (row && data?.items) {
      const idx = Number(row.dataset.i);
      edit(data.items[idx], idx);
    }
  };
  el('prev').onclick = () => load(data.page - 1, {scrollTop: true});
  el('next').onclick = () => load(data.page + 1, {scrollTop: true});
  el('filters').oninput = el('query').oninput = invalidate;
  el('filters').onreset = event => {
    event.preventDefault();
    for (const ctrl of el('filters').elements) {
      if (ctrl.type === 'checkbox' || ctrl.type === 'radio') ctrl.checked = false;
      else if (ctrl.tagName === 'INPUT' || ctrl.tagName === 'SELECT' || ctrl.tagName === 'TEXTAREA') ctrl.value = '';
    }
    multiTerms = {role: [], city: [], industry: []};
    activeListId = '';
    selectedTagIds.clear();
    tagMode = 'all';
    clearSelection(true);
    el('query').value = '';
    el('country').value = '';
    syncPersonalCatalogUI();
    closeRoleSuggestions();
    invalidate();
  };
  el('example').onclick = () => {
    el('filters').reset();
    multiTerms = {role: [], city: [], industry: []};
    entity = 'people';
    updateEntityTabs();
    el('role').value = 'Responsable maintenance';
    el('country').value = 'MA';
    invalidate();
    el('search-btn').focus();
  };
  el('query').onkeydown = event => {
    if (event.key === 'Enter' && !event.isComposing) { event.preventDefault(); load(1); }
  };
  el('filters').onsubmit = event => { event.preventDefault(); load(); };
  if (el('search-btn')) el('search-btn').onclick = () => { activeSavedSearchId = ''; savedSearchDiff = null; renderSavedSearchDiff(); load(1); };
  if (el('search-bottom')) el('search-bottom').onclick = () => { activeSavedSearchId = ''; savedSearchDiff = null; renderSavedSearchDiff(); load(1); };
  function renderSavedSearchDiff() {
    const box = el('saved-search-diff');
    if (!box) return;
    if (!savedSearchDiff) { box.hidden = true; box.textContent = ''; return; }
    const ssName = savedSearchDiff.search?.name || '';
    if (savedSearchDiff.is_first_run) {
      box.textContent = T(
        `Recherche « ${ssName} » enregistrée : ${fmt(savedSearchDiff.unchanged_count)} fiche(s) mémorisées comme référence.`,
        `Saved search "${ssName}" recorded: ${fmt(savedSearchDiff.unchanged_count)} card(s) stored as baseline.`
      );
    } else {
      box.textContent = T(
        `Recherche « ${ssName} » : ${fmt(savedSearchDiff.new_count)} nouvelle(s) · ${fmt(savedSearchDiff.updated_count)} mise(s) à jour · ${fmt(savedSearchDiff.unchanged_count)} inchangée(s).`,
        `Saved search "${ssName}": ${fmt(savedSearchDiff.new_count)} new · ${fmt(savedSearchDiff.updated_count)} updated · ${fmt(savedSearchDiff.unchanged_count)} unchanged.`
      );
    }
    box.hidden = false;
  }
  function renderSavedSearchesDialog() {
    const wrap = el('saved-searches-items');
    if (!wrap) return;
    if (!savedSearches.length) {
      wrap.innerHTML = `<div class="dir-empty" role="status"><strong>${esc(T('Aucune recherche enregistrée', 'No saved searches yet'))}</strong><p>${esc(T('Nommez et enregistrez vos critères ci-dessus pour les relancer sans saisie répétée.', 'Name and save your criteria above to relaunch them easily.'))}</p></div>`;
      return;
    }
    wrap.innerHTML = savedSearches.map(s => `
      <div class="dir-list-row" data-ss-row="${esc(s.id)}">
        <div class="dir-list-row-main">
          <strong dir="auto">${esc(s.name)}</strong>
          <span class="dir-hint">${s.last_run_at ? esc(T(`Dernier lancement : ${date(s.last_run_at)} · ${fmt(s.last_total)} fiche(s)`, `Last run: ${date(s.last_run_at)} · ${fmt(s.last_total)} card(s)`)) : esc(T('Pas encore relancée', 'Not run yet'))}</span>
        </div>
        <div class="dir-list-row-actions">
          <button type="button" class="btn btn-primary btn-sm" data-ss-run="${esc(s.id)}">${esc(T('Relancer', 'Relaunch'))}</button>
          <button type="button" class="btn btn-ghost btn-sm" data-ss-rename="${esc(s.id)}">${esc(T('Renommer', 'Rename'))}</button>
          <button type="button" class="btn btn-ghost btn-sm" data-ss-delete="${esc(s.id)}">${esc(T('Supprimer', 'Delete'))}</button>
        </div>
      </div>
    `).join('');
  }
  async function openSavedSearchesDialog(trigger) {
    dialogTriggerEl = trigger || el('saved-searches-btn');
    setDialogError('saved-searches-error', '');
    if (el('saved-searches-status')) { el('saved-searches-status').hidden = true; el('saved-searches-status').textContent = ''; }
    try {
      const r = await request('saved_searches', {scope: 'local'});
      savedSearches = Array.isArray(r.searches) ? r.searches : [];
    } catch (e) { setDialogError('saved-searches-error', e.message); }
    renderSavedSearchesDialog();
    el('saved-searches-dialog')?.showModal();
    el('saved-searches-title')?.focus({preventScroll: true});
  }
  function applySavedCriteria(criteria) {
    if (!criteria || typeof criteria !== 'object') return;
    for (const ctrl of el('filters').elements) {
      if (ctrl.type === 'checkbox' || ctrl.type === 'radio') ctrl.checked = false;
      else if (ctrl.tagName === 'INPUT' || ctrl.tagName === 'SELECT' || ctrl.tagName === 'TEXTAREA') ctrl.value = '';
    }
    multiTerms = {role: [], city: [], industry: []};
    activeListId = String(criteria.list_id || '');
    selectedTagIds = new Set(Array.isArray(criteria.tag_ids) ? criteria.tag_ids : []);
    tagMode = criteria.tag_mode === 'any' ? 'any' : 'all';
    entity = criteria.entity === 'companies' ? 'companies' : 'people';
    el('query').value = String(criteria.keywords || '');
    if (criteria.country !== undefined) el('country').value = String(criteria.country || '');
    for (const key of MULTI_KEYS) {
      if (criteria[key]) multiTerms[key] = splitTerms(criteria[key]);
    }
    for (const key of ['company', 'state', 'quality', 'seniority', 'department', 'size_band', 'freshness_days', 'technology']) {
      const fld = el('filters').elements.namedItem(key);
      if (fld && criteria[key] !== undefined && criteria[key] !== null) fld.value = String(criteria[key]);
    }
    if (criteria.saved && el('saved')) el('saved').checked = true;
    updateEntityTabs();
    syncPersonalCatalogUI();
  }
  if (el('save-search-btn')) el('save-search-btn').onclick = e => openSavedSearchesDialog(e.currentTarget);
  if (el('saved-searches-btn')) el('saved-searches-btn').onclick = e => openSavedSearchesDialog(e.currentTarget);
  el('saved-searches-dialog')?.addEventListener('close', () => restoreDialogFocus('saved-searches-btn'));
  if (el('saved-search-create-form')) el('saved-search-create-form').onsubmit = async e => {
    e.preventDefault();
    setDialogError('saved-searches-error', '');
    try {
      const res = await request('saved_search_create', {
        scope: 'local',
        name: el('saved-search-name')?.value || '',
        criteria: filters(),
      });
      el('saved-search-name').value = '';
      savedSearches.unshift(res.search);
      if (el('saved-searches-status')) {
        el('saved-searches-status').textContent = T(`Recherche « ${res.search.name} » enregistrée.`, `Saved search "${res.search.name}" created.`);
        el('saved-searches-status').hidden = false;
      }
      renderSavedSearchesDialog();
    } catch (err) { setDialogError('saved-searches-error', err.message); }
  };
  if (el('saved-searches-items')) el('saved-searches-items').onclick = async e => {
    const runBtn = e.target.closest('[data-ss-run]');
    if (runBtn) {
      const s = savedSearches.find(x => x.id === runBtn.dataset.ssRun);
      if (!s) return;
      applySavedCriteria(s.criteria);
      el('saved-searches-dialog')?.close();
      await load(1, {runId: s.id});
      return;
    }
    const renBtn = e.target.closest('[data-ss-rename]');
    if (renBtn) {
      const s = savedSearches.find(x => x.id === renBtn.dataset.ssRename);
      if (!s) return;
      const next = window.prompt(T('Nouveau nom de la recherche :', 'New search name:'), s.name);
      if (next === null) return;
      try {
        const res = await request('saved_search_rename', {id: s.id, name: next, revision: s.revision});
        savedSearches = savedSearches.map(x => x.id === s.id ? res.search : x);
        renderSavedSearchesDialog();
      } catch (err) { setDialogError('saved-searches-error', err.message); }
      return;
    }
    const delBtn = e.target.closest('[data-ss-delete]');
    if (delBtn) {
      const s = savedSearches.find(x => x.id === delBtn.dataset.ssDelete);
      if (!s) return;
      try {
        await request('saved_search_delete', {id: s.id, revision: s.revision});
        savedSearches = savedSearches.filter(x => x.id !== s.id);
        if (activeSavedSearchId === s.id) { activeSavedSearchId = ''; savedSearchDiff = null; renderSavedSearchDiff(); }
        renderSavedSearchesDialog();
      } catch (err) { setDialogError('saved-searches-error', err.message); }
    }
  };
  let importing = false, previewReport = null, doneReport = null, lastImportedPayload = null;
  let loadedFile = null, inspectData = null, columnMapping = [];
  let previewError = '';
  const IMPORT_GROUPS = [
    {fr: 'Personne', en: 'Person', keys: ['name', 'first_name', 'last_name', 'title']},
    {fr: 'Entreprise', en: 'Company', keys: ['company', 'domain', 'industry', 'size', 'inferred']},
    {fr: 'Lieu de travail (poste)', en: 'Work location (role)', keys: ['city', 'country']},
    {fr: 'Siège de l’entreprise', en: 'Company HQ', keys: ['company_city', 'company_country']},
    {fr: 'Coordonnées', en: 'Contact details', keys: ['email', 'email_quality', 'email_checked', 'phone', 'company_phone', 'corporate_phone', 'linkedin']},
    {fr: 'Suivi et oppositions', en: 'History & opt-outs', keys: ['notes', 'campaign', 'status', 'sent', 'was_sent', 'first', 'last', 'replied', 'reply_at', 'reply', 'bounced', 'unsubscribed', 'no_call', 'observed']},
  ];
  const importTargetLabel = k => T(importLabels[k] || k, importLabelsEn[k] || k);
  function setImportStep(step) {
    el('import-steps')?.querySelectorAll('li').forEach(li => {
      const n = Number(li.dataset.step);
      if (n < step) {
        li.setAttribute('data-state', 'done');
        li.removeAttribute('aria-current');
      } else if (n === step) {
        li.removeAttribute('data-state');
        li.setAttribute('aria-current', 'step');
      } else {
        li.removeAttribute('data-state');
        li.removeAttribute('aria-current');
      }
    });
    if (el('mapping-panel')) el('mapping-panel').hidden = step !== 2;
    if (el('preview-actions')) el('preview-actions').hidden = step !== 3;
    el('import-file-step')?.querySelectorAll('.dir-hint, #dir-template').forEach(node => {
      node.hidden = step !== 1;
    });
    if (el('import-done')) el('import-done').hidden = step !== 4;
    if (el('back-columns')) el('back-columns').hidden = !(step === 3 && inspectData && !inspectData.known);
    if (el('import-file-step')) el('import-file-step').hidden = step === 4;
    if (el('preview')) el('preview').hidden = step === 4 || step === 2;
  }
  function resetImportWizard() {
    ++previewId;
    loadedFile = inspectData = pending = previewReport = doneReport = lastImportedPayload = null;
    columnMapping = [];
    previewError = '';
    if (el('file')) el('file').value = '';
    if (el('mapping-list')) el('mapping-list').replaceChildren();
    if (el('mapping-errors')) el('mapping-errors').textContent = '';
    if (el('preview')) {
      el('preview').classList.remove('dir-error');
      el('preview').textContent = '';
    }
    if (el('done-summary')) el('done-summary').replaceChildren();
    if (el('confirm')) el('confirm').disabled = true;
    if (window.sellbirdImportBatch && el('batch-panel')) {
      window.sellbirdImportBatch.clear(el('batch-panel'));
    }
    if (el('import-steps')) el('import-steps').hidden = false;
    setImportStep(1);
  }
  function validateColumnMapping(mapping) {
    const issues = [];
    const positions = new Map();
    mapping.forEach((target, idx) => {
      if (!target) return;
      if (!positions.has(target)) positions.set(target, []);
      positions.get(target).push(idx);
    });
    for (const [, idxs] of positions.entries()) {
      if (idxs.length > 1) {
        for (const idx of idxs) {
          issues.push({
            column: idx,
            message: T(
              'Plusieurs colonnes pointent vers le même champ. Choisissez une seule colonne ou sélectionnez Ignorer.',
              'Multiple columns map to the same field. Choose one column or select Ignore.'
            ),
          });
        }
      }
    }
    if (positions.has('name') && (positions.has('first_name') || positions.has('last_name'))) {
      for (const k of ['name', 'first_name', 'last_name']) {
        for (const idx of (positions.get(k) || [])) {
          issues.push({
            column: idx,
            message: T(
              'N’associez pas Nom complet en même temps que Prénom ou Nom de famille.',
              'Do not map Full name together with First name or Last name.'
            ),
          });
        }
      }
    }
    if (positions.has('company_phone') && positions.has('corporate_phone')) {
      for (const k of ['company_phone', 'corporate_phone']) {
        for (const idx of (positions.get(k) || [])) {
          issues.push({
            column: idx,
            message: T(
              'Choisissez une seule colonne pour le standard de l’entreprise.',
              'Choose only one column for the company phone.'
            ),
          });
        }
      }
    }
    const hasId = ['company', 'name', 'first_name', 'last_name'].some(k => positions.has(k));
    if (!hasId) {
      issues.push({
        column: null,
        message: T(
          'Associez au moins une colonne Entreprise, Nom complet, Prénom ou Nom de famille.',
          'Map at least one Company, Full name, First name or Last name column.'
        ),
      });
    } else if (!positions.has('company') && !positions.has('email') && !positions.has('linkedin')) {
      issues.push({
        column: null,
        message: T(
          'Pour identifier une personne sans entreprise, associez aussi une colonne E-mail ou Lien LinkedIn.',
          'To identify a person without a company, also map an Email or LinkedIn URL column.'
        ),
      });
    }
    return issues;
  }
  function updateMappingValidationUI() {
    const issues = validateColumnMapping(columnMapping);
    const byCol = new Map();
    const general = [];
    for (const issue of issues) {
      if (issue.column === null) general.push(issue.message);
      else if (!byCol.has(issue.column)) byCol.set(issue.column, issue.message);
    }
    if (el('mapping-errors')) el('mapping-errors').textContent = general.join(' ');
    el('mapping-list')?.querySelectorAll('.dir-map-row').forEach(row => {
      const idx = Number(row.dataset.colIdx);
      const err = byCol.get(idx) || '';
      row.classList.toggle('has-issue', Boolean(err));
      const errEl = row.querySelector('.dir-map-err');
      const select = row.querySelector('select');
      select.setAttribute('aria-invalid', String(Boolean(err)));
      if (err) select.setAttribute('aria-describedby', 'dir-map-error-' + idx);
      else select.removeAttribute('aria-describedby');
      if (errEl) {
        errEl.textContent = err;
        errEl.hidden = !err;
      }
    });
    if (el('run-preview')) el('run-preview').disabled = issues.length > 0;
    return issues;
  }
  function renderMappingList() {
    const list = el('mapping-list');
    if (!list || !inspectData) return;
    list.replaceChildren();
    inspectData.columns.forEach((col, idx) => {
      const row = document.createElement('div');
      row.className = 'dir-map-row';
      row.dataset.colIdx = String(idx);

      const src = document.createElement('div');
      src.className = 'dir-map-source';
      const head = document.createElement('div');
      head.className = 'dir-map-header';
      head.setAttribute('data-no-i18n', '');
      head.textContent = `${T('Col.', 'Col.')} ${idx + 1} · ${col.header || T('(sans titre)', '(untitled)')}`;
      const sample = document.createElement('div');
      sample.className = 'dir-map-sample';
      sample.setAttribute('data-no-i18n', '');
      sample.textContent = col.sample
        ? `${T('Exemple : ', 'Sample: ')}${col.sample}`
        : T('Aucun exemple non vide', 'No non-empty sample');
      src.append(head, sample);

      const tgt = document.createElement('label');
      tgt.className = 'dir-map-target';
      const tgtSpan = document.createElement('span');
      tgtSpan.textContent = T('Champ de destination', 'Target field');
      const sel = document.createElement('select');
      sel.className = 'form-input';
      sel.dataset.colIdx = String(idx);
      sel.setAttribute('aria-label', `${T('Correspondance pour colonne', 'Mapping for column')} ${idx + 1}: ${col.header}`);

      const optIgnore = document.createElement('option');
      optIgnore.value = '';
      optIgnore.textContent = T('— Ignorer cette colonne —', '— Ignore this column —');
      sel.append(optIgnore);
      for (const group of IMPORT_GROUPS) {
        const og = document.createElement('optgroup');
        og.label = T(group.fr, group.en);
        for (const key of group.keys) {
          const opt = document.createElement('option');
          opt.value = key;
          opt.textContent = importTargetLabel(key);
          og.append(opt);
        }
        sel.append(og);
      }
      sel.value = columnMapping[idx] || '';
      sel.onchange = () => {
        ++previewId;
        columnMapping[idx] = sel.value;
        pending = previewReport = null;
        previewError = '';
        if (el('confirm')) el('confirm').disabled = true;
        if (el('preview')) {
          el('preview').classList.remove('dir-error');
          el('preview').textContent = '';
        }
        updateMappingValidationUI();
      };
      tgt.append(tgtSpan, sel);

      const err = document.createElement('p');
      err.id = 'dir-map-error-' + idx;
      err.className = 'dir-map-err';
      err.hidden = true;
      row.append(src, tgt, err);
      list.append(row);
    });
    updateMappingValidationUI();
  }
  function buildStatsHtml(r, isDone = false) {
    const cards = [
      [r.rows, T('Lignes de données', 'Data rows')],
      [r.added, T('Ajouts', 'Additions')],
      [r.updated, T('Mises à jour', 'Updates')],
      [r.unchanged, T('Inchangées', 'Unchanged')],
      [r.conflicts, T('Conflits écartés', 'Conflicts skipped')],
    ];
    const html = `<div class="dir-preview-grid">${cards.map(([val, lbl]) =>
      `<div class="dir-preview-stat"><strong>${fmt(val)}</strong><span>${esc(lbl)}</span></div>`
    ).join('')}</div>`;
    const emailParts = [
      `${T('Sans e-mail', 'Missing email')} : ${fmt(r.without_email)}`,
      `${T('E-mails estimés', 'Estimated emails')} : ${fmt(r.estimated)}`,
      typeof r.verified === 'number' ? `${T('Vérifiés selon la source', 'Verified by source')} : ${fmt(r.verified)}` : '',
    ].filter(Boolean).join(' · ');
    const lines = [
      isDone ? '' : (Array.isArray(r.recognized)
        ? `${T('Colonnes associées', 'Mapped columns')} · ${r.recognized.map(k => importTargetLabel(k)).join(', ')}`
        : ''),
      !isDone && r.ignored ? amount(r.ignored, T('colonne ignorée', 'ignored column'), T('colonnes ignorées', 'ignored columns'))
        + ' · ' + inspectData.columns.filter((_, i) => !columnMapping[i]).slice(0, 5)
          .map(c => c.header || '#' + (c.index + 1)).join(', ') + (r.ignored > 5 ? '…' : '') : '',
      `${T('Maroc', 'Morocco')} : ${fmt(r.ma)} · ${T('Déjà contactés', 'Contacted')} : ${fmt(r.sent)} · ${T('Réponses', 'Replies')} : ${fmt(r.replied)}`,
      emailParts,
      r.corrected ? amount(r.corrected, T('secteur complété', 'industry inferred'), T('secteurs complétés', 'industries inferred')) : '',
      r.conflict_rows?.length
        ? `${T('Lignes en conflit (hors en-tête)', 'Conflicting rows (excluding header)')} · ${r.conflict_rows.join(', ')}`
        : '',
    ].filter(Boolean).map(l => `<div>${esc(l)}</div>`).join('');
    const unchangedNote = `<p class="dir-preview-note">${esc(T(
      'Une fiche inchangée ne prouve pas un doublon : les données sont déjà identiques ou protégées par vos corrections.',
      'An unchanged record does not prove a duplicate: data is already identical or protected by your edits.'
    ))}</p>`;
    return html + lines + unchangedNote;
  }
  function renderImportPreview(r) {
    const box = el('preview');
    if (!box) return;
    box.classList.remove('dir-error');
    if (r.known) {
      box.textContent = T(
        'Ce fichier a déjà été importé (empreinte identique). Choisissez un autre CSV ou fermez cette fenêtre.',
        'This file has already been imported (identical fingerprint). Choose another CSV or close this window.'
      );
      return;
    }
    box.innerHTML = buildStatsHtml(r, false);
  }
  function renderImportDone(r) {
    const box = el('done-summary');
    if (!box) return;
    if (r.known) {
      box.textContent = T('Ce fichier a déjà été importé. Aucune nouvelle fiche ajoutée.',
        'This file has already been imported. No new records added.');
      return;
    }
    box.innerHTML = `<p class="dir-done-title">${esc(T(
      'Import terminé sur ce PC · Aucun transfert vers le catalogue partagé.',
      'Import complete on this PC · Never transferred to the shared catalog.'
    ))}</p>` + buildStatsHtml(r, true);
  }
  async function runImportPreview(expectedId = null) {
    if (!loadedFile) return;
    const issues = updateMappingValidationUI();
    if (issues.length) {
      setImportStep(2);
      const firstCol = issues.find(i => i.column !== null)?.column;
      if (firstCol !== undefined) el('mapping-list')?.querySelector(`select[data-col-idx="${firstCol}"]`)?.focus();
      return;
    }
    const id = expectedId ?? ++previewId;
    const mappingSnapshot = [...columnMapping];
    const body = {...loadedFile, mapping: mappingSnapshot};
    pending = previewReport = null;
    previewError = '';
    el('confirm').disabled = true;
    setImportStep(3);
    el('preview').classList.remove('dir-error');
    el('preview').textContent = T('Vérification sur votre PC…', 'Checking on your PC…');
    try {
      const r = await request('preview', body);
      if (previewId !== id) return;
      previewReport = r;
      renderImportPreview(r);
      if (r.known) return;
      pending = body;
      el('confirm').disabled = r.known || !(r.added + r.updated);
      el('preview-actions').scrollIntoView({block: 'nearest'});
    } catch (e) {
      if (previewId !== id) return;
      previewError = e.message;
      el('preview').classList.add('dir-error');
      el('preview').textContent = e.message;
      el('confirm').disabled = true;
    }
  }
  const defaultVisitorContext = () => ({teamId: '', userId: '', epoch: 0, mode: 'visitor'});
  const communityDestText = () => T(
    'Mes contacts et base commune Lodége. Les fiches professionnelles admissibles sont automatiquement synchronisées (immédiatement ou dès la reconnexion). Les fichiers originaux, notes et numéros de téléphone restent strictement privés sur ce PC.',
    'My contacts and the Lodége database. Eligible business contacts are automatically synced (immediately or once back online). Original files, notes and phone numbers always stay private on this PC.'
  );
  let uploaderIsCommunity = false;
  async function openImport(files, communityContext = null) {
    resetImportWizard();
    if (!files && !communityContext) {
      // Legacy no-arg entry preserved solely for direct JS/regression harness compatibility;
      // all user-facing import buttons call sellbirdProspection.openImportWizard() -> openImport(files, communityContext).
      uploaderIsCommunity = false;
      el('folder-tools').hidden = false;
      el('import-dest').textContent = T('Base privée · Les fiches restent dans Mes contacts sur ce PC.', 'Private database · Records stay in My contacts on this PC.');
      el('copy').disabled = true;
      el('copy').textContent = T('Copier le chemin', 'Copy path');
      el('folder').textContent = T('Lecture du chemin…', 'Loading folder…');
      el('uploader').showModal();
      el('uploader').scrollTop = 0;
      try {
        const {inbox} = await request('metadata');
        el('folder').textContent = inbox;
        el('copy').disabled = !inbox;
      } catch (e) { el('folder').textContent = e.message; }
      return;
    }
    const ctxFn = typeof communityContext === 'function' ? communityContext : defaultVisitorContext;
    uploaderIsCommunity = true;
    el('folder-tools').hidden = true;
    el('import-dest').textContent = communityDestText();
    el('uploader').showModal();
    el('uploader').scrollTop = 0;
    openPrivateBatch(files, ctxFn);
  }
  el('uploader').oncancel = event => { if (importing) event.preventDefault(); };
  new MutationObserver(() => {
    if (!el('uploader').open) resetImportWizard();
  }).observe(el('uploader'), {attributes:true, attributeFilter:['open']});
  function openPrivateBatch(fileList, communityContext = null) {
    const bp = el('batch-panel');
    if (!bp || !window.sellbirdImportBatch) return false;
    const ctxFn = typeof communityContext === 'function' ? communityContext : defaultVisitorContext;
    if (el('import-steps')) el('import-steps').hidden = true;
    if (el('import-file-step')) el('import-file-step').hidden = true;
    if (el('mapping-panel')) el('mapping-panel').hidden = true;
    if (el('preview-actions')) el('preview-actions').hidden = true;
    if (el('preview')) el('preview').hidden = true;
    if (el('import-done')) el('import-done').hidden = true;
    if (el('folder-tools')) el('folder-tools').hidden = true;
    window.sellbirdImportBatch.mount(bp, fileList, {
      destination: 'community',
      getContext: ctxFn,
      onExit: () => el('uploader').close(),
      onCommitted: () => {
        if (currentTab === 'contacts-local') load(1);
        else invalidate();
        window.sellbirdRefreshSyncBadge?.(false);
      },
      onCloseDialog: () => { el('uploader')?.close(); },
    });
    return true;
  }
  if (el('dropzone')) {
    el('dropzone').ondragover = e => { e.preventDefault(); el('dropzone').classList.add('is-over'); };
    el('dropzone').ondragleave = () => el('dropzone').classList.remove('is-over');
    el('dropzone').ondrop = e => {
      e.preventDefault();
      el('dropzone').classList.remove('is-over');
      const fl = e.dataTransfer?.files;
      if (!fl || !fl.length) return;
      if (fl.length > 1 || !/\.csv$/i.test(fl[0].name)) {
        openPrivateBatch(fl);
      } else {
        const dt = new DataTransfer();
        dt.items.add(fl[0]);
        el('file').files = dt.files;
        el('file').dispatchEvent(new Event('change'));
      }
    };
  }
  el('file').onchange = async () => {
    const id = ++previewId;
    const files = el('file').files;
    if (files && (files.length > 1 || (files.length === 1 && (el('batch-single')?.checked || /\.(xlsx|txt|tsv)$/i.test(files[0].name))))) {
      openPrivateBatch(files);
      el('file').value = '';
      return;
    }
    const file = files[0];
    setImportStep(1);
    el('mapping-list').replaceChildren();
    loadedFile = inspectData = pending = previewReport = doneReport = lastImportedPayload = null;
    columnMapping = [];
    previewError = '';
    el('confirm').disabled = true;
    el('preview').classList.remove('dir-error');
    if (!file) {
      el('preview').textContent = '';
      setImportStep(1);
      return;
    }
    el('preview').textContent = T('Analyse des colonnes sur votre PC…', 'Analyzing columns on your PC…');
    try {
      if (!/\.csv$/i.test(file.name)) throw new Error(T('Dans Excel, enregistrez le fichier au format Classeur Excel (.xlsx), puis réessayez. Les formats CSV, TXT et TSV sont aussi acceptés.', 'Save as Excel Workbook (.xlsx) and try again. CSV, TXT and TSV are also supported.'));
      if (file.size > 8388608) throw new Error(T('Fichier trop volumineux (8 Mo maximum).', 'File too large (8 MB maximum).'));
      const raw = await file.arrayBuffer();
      if (previewId !== id) return;
      let text, encoding = 'utf-8';
      // Keep the BOM and the original encoding so the watched folder sees the same bytes.
      try { text = new TextDecoder(encoding, {fatal:true, ignoreBOM:true}).decode(raw); }
      catch {
        encoding = 'windows-1252';
        text = new TextDecoder(encoding).decode(raw);
      }
      const body = {filename: file.name, text, encoding, modified: file.lastModified / 1000};
      const info = await request('inspect', body);
      if (previewId !== id) return;
      loadedFile = body;
      inspectData = info;
      if (info.known) {
        setImportStep(3);
        previewReport = {known: true};
        renderImportPreview(previewReport);
        return;
      }
      columnMapping = info.columns.map(c => c.detected || '');
      renderMappingList();
      if (info.auto_ready) {
        await runImportPreview(id);
      } else {
        el('preview').textContent = '';
        setImportStep(2);
        const firstIssueCol = info.issues.find(i => i.column !== null)?.column;
        const focusSel = firstIssueCol !== undefined
          ? el('mapping-list')?.querySelector(`select[data-col-idx="${firstIssueCol}"]`)
          : el('mapping-list')?.querySelector('select');
        focusSel?.focus();
      }
    } catch (e) {
      if (previewId !== id) return;
      previewError = e.message;
      el('preview').classList.add('dir-error');
      el('preview').textContent = e.message;
      setImportStep(1);
    }
  };
  if (el('mapping-reset')) {
    el('mapping-reset').onclick = () => {
      if (!inspectData) return;
      ++previewId;
      pending = previewReport = null;
      previewError = '';
      columnMapping = inspectData.columns.map(c => c.detected || '');
      renderMappingList();
    };
  }
  if (el('run-preview')) el('run-preview').onclick = () => runImportPreview();
  if (el('back-columns')) {
    el('back-columns').onclick = () => {
      if (!inspectData || importing) return;
      ++previewId;
      pending = previewReport = null;
      previewError = '';
      el('confirm').disabled = true;
      el('preview').classList.remove('dir-error');
      el('preview').textContent = '';
      setImportStep(2);
      el('mapping-list')?.querySelector('select')?.focus();
    };
  }
  el('confirm').onclick = async () => {
    if (!pending || importing || scanning) return;
    importing = el('sync').disabled = el('confirm').disabled = el('file').disabled = true;
    if (el('back-columns')) el('back-columns').disabled = true;
    try {
      const importedPayload = pending;
      const r = await request('import', pending);
      doneReport = r;
      lastImportedPayload = importedPayload;
      pending = null;
      invalidate();
      setImportStep(4);
      renderImportDone(r);
      notice(r.known ? el('done-summary').textContent : T('Import sur ce PC · ', 'Imported on this PC · ') + summary(r) + ' · ' + unchanged(r)
        + T('. Cliquez sur Rechercher pour voir les fiches correspondant à vos critères.', '. Click Search to see matching records.'));
      el('done-search')?.focus({preventScroll: true});
    } catch (e) {
      previewError = e.message;
      el('preview').classList.add('dir-error');
      el('preview').textContent = e.message;
      el('confirm').disabled = false;
    } finally {
      importing = el('sync').disabled = el('file').disabled = false;
      if (el('back-columns')) el('back-columns').disabled = false;
    }
  };
  function parsePrivateContactsForDraft(payload) {
    if (!payload || !payload.text || !Array.isArray(payload.mapping)) return [];
    const text = String(payload.text).replace(/^\ufeff/, '');
    const lines = text.split(/\r?\n/).filter(l => l.trim());
    if (lines.length < 2) return [];
    const sep = lines[0].includes(';') ? ';' : (lines[0].includes('\t') ? '\t' : ',');
    const splitRow = line => line.split(sep).map(v => v.trim().replace(/^"|"$/g, ''));
    const mapping = payload.mapping;
    const out = [];
    for (let i = 1; i < lines.length; i++) {
      const cols = splitRow(lines[i]);
      const rec = {email: '', first_name: '', last_name: '', full_name: '', company: '', title: ''};
      mapping.forEach((field, idx) => {
        const val = cols[idx] || '';
        if (field === 'email') rec.email = val;
        else if (field === 'first_name') rec.first_name = val;
        else if (field === 'last_name') rec.last_name = val;
        else if (field === 'name') rec.full_name = val;
        else if (field === 'company') rec.company = val;
        else if (field === 'title') rec.title = val;
      });
      if (rec.email && rec.email.includes('@')) out.push(rec);
    }
    return out;
  }
  if (el('done-campaign')) {
    el('done-campaign').onclick = async () => {
      const contacts = parsePrivateContactsForDraft(lastImportedPayload);
      if (!contacts.length) {
        notice(T('Aucun contact avec e-mail valide dans ce CSV pour préparer une campagne.', 'No contact with a valid email in this CSV to prepare a campaign.'), true);
        return;
      }
      el('done-campaign').disabled = true;
      try {
        const resp = await authFetch('/api/campaigns/draft-from-import', {
          method: 'POST',
          headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({
            name: (lastImportedPayload?.filename || T('Import privé', 'Private import')).replace(/\.csv$/i, ''),
            source_scope: 'private',
            contacts,
          }),
        });
        const data = await resp.json().catch(() => ({}));
        if (!resp.ok || data.success === false) {
          throw new Error(data.message || T('Impossible de créer le brouillon de campagne.', 'Unable to create draft campaign.'));
        }
        el('uploader').close();
        if (typeof goTab === 'function') goTab('campaigns');
        if (typeof showToast === 'function') {
          showToast(T(
            `Brouillon créé (${data.recipient_count} contact(s), aucun envoi automatique).`,
            `Draft created (${data.recipient_count} contact(s), no automatic sending).`
          ), 'success');
        }
      } catch (e) {
        notice(e.message, true);
      } finally {
        el('done-campaign').disabled = false;
      }
    };
  }
  if (el('done-search')) {
    el('done-search').onclick = () => {
      el('uploader').close();
      el('search-btn')?.focus({preventScroll: true});
    };
  }
  if (el('done-another')) {
    el('done-another').onclick = () => {
      resetImportWizard();
      el('file')?.focus({preventScroll: true});
    };
  }
  el('template').onclick = () => {
    const a = document.createElement('a');
    a.download = 'modele-lodege-prospection.csv';
    a.href = URL.createObjectURL(new Blob(['\ufeffNom complet;Poste;Entreprise;Domaine;Effectif;Pays;Ville;Secteur;E-mail;Téléphone;LinkedIn;Notes\r\n'], {type: 'text/csv'}));
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 10000);
  };
  el('copy').onclick = async () => {
    try { await navigator.clipboard.writeText(el('folder').textContent); el('copy').textContent = T('Chemin copié', 'Path copied'); }
    catch { el('preview').textContent = T('Sélectionnez le chemin puis copiez-le avec Ctrl+C.', 'Select the path and copy it with Ctrl+C.'); }
  };
  el('sync').onclick = async () => {
    resetImportWizard();
    el('file').disabled = el('sync').disabled = true;
    try { await sync(true); }
    finally { el('file').disabled = el('sync').disabled = false; }
  };
  el('check').onclick = () => sync(true);
  document.querySelectorAll('#dir-content [data-close]').forEach(b => b.onclick = () => {
    const modal = b.closest('dialog');
    if (modal === el('editor') ? allowClose() : !importing) modal.close();
  });
  document.querySelectorAll('#dir-content [data-dir-modal-close]').forEach(b => {
    b.onclick = () => {
      const d = el(b.dataset.dirModalClose);
      d?.close();
    };
  });
  for (const dlgId of ['lists-dialog', 'tags-dialog', 'bulk-list-dialog']) {
    el(dlgId)?.addEventListener('close', () => restoreDialogFocus(dlgId === 'tags-dialog' ? 'manage-tags-btn' : 'manage-lists-btn'));
  }

  // ── Mission 21B: Personal Lists, Tags, Bulk Bar & Campaign Handoff Handlers ──
  function setDialogError(id, msg) {
    const node = el(id);
    if (!node) return;
    node.textContent = msg || '';
    node.hidden = !msg;
  }
  function setListsStatus(msg) {
    const node = el('lists-status');
    if (!node) return;
    node.textContent = msg || '';
    node.hidden = !msg;
  }
  function renderListsDialog() {
    const wrap = el('lists-items');
    if (!wrap) return;
    const q = normTerm(el('lists-search')?.value || '');
    const filtered = personalLists.filter(l => !q || normTerm(l.name).includes(q));
    if (!filtered.length) {
      wrap.innerHTML = `<div class="dir-empty" role="status"><strong>${esc(personalLists.length ? T('Aucune liste ne correspond', 'No matching list') : T('Aucune liste personnelle', 'No personal lists yet'))}</strong><p>${esc(T('Créez une liste ci-dessus pour organiser vos fiches sans modifier vos favoris « Ma liste ».', 'Create a list above to organize your contacts without changing your starred favorites.'))}</p></div>`;
    } else {
      wrap.innerHTML = filtered.map(l => `
        <div class="dir-list-row" data-list-row="${esc(l.id)}">
          <div class="dir-list-row-main">
            <strong dir="auto">${esc(l.name)}</strong>
            <span class="dir-hint">${esc(amount(l.member_count, T('membre', 'member'), T('membres', 'members')))}</span>
          </div>
          <div class="dir-list-row-actions">
            <button type="button" class="btn btn-secondary btn-sm" data-lst-open="${esc(l.id)}">${esc(T('Ouvrir', 'Open'))}</button>
            <button type="button" class="btn btn-ghost btn-sm" data-lst-rename="${esc(l.id)}">${esc(T('Renommer', 'Rename'))}</button>
            ${personalLists.length > 1 ? `<button type="button" class="btn btn-ghost btn-sm" data-lst-merge="${esc(l.id)}">${esc(T('Fusionner', 'Merge'))}</button>` : ''}
            <button type="button" class="btn btn-ghost btn-sm" data-lst-delete="${esc(l.id)}">${esc(T('Supprimer', 'Delete'))}</button>
          </div>
        </div>
      `).join('');
    }
    renderListMergeBox();
    renderListDeleteBox();
  }
  function renderListMergeBox() {
    const box = el('list-merge-box');
    if (!box) return;
    if (!listMergeState) { box.hidden = true; box.replaceChildren(); return; }
    const src = personalLists.find(l => l.id === listMergeState.sourceId);
    if (!src) { listMergeState = null; box.hidden = true; return; }
    const targets = personalLists.filter(l => l.id !== src.id);
    const pv = listMergeState.preview;
    box.className = 'dir-confirm-box';
    box.innerHTML = `
      <strong>${esc(T('Fusionner la liste', 'Merge list'))} « <span dir="auto">${esc(src.name)}</span> »</strong>
      <div class="dir-modal-row">
        <label for="dir-merge-target">${esc(T('Destination', 'Destination'))}</label>
        <select class="form-input" id="dir-merge-target">
          <option value="">${esc(T('Choisir une destination…', 'Pick a destination…'))}</option>
          ${targets.map(t => `<option value="${esc(t.id)}"${listMergeState.targetId === t.id ? ' selected' : ''} data-no-i18n>${esc(t.name)} (${fmt(t.member_count)})</option>`).join('')}
        </select>
      </div>
      ${pv ? `<p class="dir-hint" role="status">${esc(T(
        `${fmt(pv.source_count)} membre(s) source · ${fmt(pv.target_count)} destination · ${fmt(pv.overlap_count)} doublon(s) · Total final : ${fmt(pv.final_count)} membre(s) distincts. La liste source sera supprimée, aucun contact ne sera supprimé.`,
        `${fmt(pv.source_count)} source · ${fmt(pv.target_count)} target · ${fmt(pv.overlap_count)} duplicate(s) · Final total: ${fmt(pv.final_count)} distinct member(s). Source list will be removed; zero contacts will be deleted.`
      ))}</p>` : ''}
      <div class="dir-modal-row">
        <button type="button" class="btn btn-primary btn-sm" id="dir-merge-confirm"${!pv || listsDialogBusy ? ' disabled' : ''}>${esc(T('Confirmer la fusion', 'Confirm merge'))}</button>
        <button type="button" class="btn btn-secondary btn-sm" id="dir-merge-cancel">${esc(T('Annuler', 'Cancel'))}</button>
      </div>`;
    box.hidden = false;
    el('merge-target').onchange = async ev => {
      const tgtId = ev.target.value;
      // Each choice owns its request, including A → B → A and cancellation.
      const choice = {sourceId: src.id, targetId: tgtId, preview: null};
      listMergeState = choice;
      setDialogError('lists-error', '');
      renderListMergeBox();
      if (!tgtId) return;
      try {
        const preview = await request('list_merge_preview', {source_id: src.id, target_id: tgtId});
        if (listMergeState !== choice) return;
        if (preview?.source?.id !== src.id || preview?.target?.id !== tgtId) {
          throw new Error(T('Aperçu incohérent. Choisissez à nouveau la destination.', 'Preview mismatch. Select the destination again.'));
        }
        choice.preview = preview;
      } catch (e) {
        if (listMergeState !== choice) return;
        setDialogError('lists-error', e.message);
      }
      renderListMergeBox();
    };
    el('merge-cancel').onclick = () => { listMergeState = null; setDialogError('lists-error', ''); renderListMergeBox(); };
    el('merge-confirm').onclick = async () => {
      if (!listMergeState?.preview || listsDialogBusy) return;
      listsDialogBusy = true;
      el('merge-confirm').disabled = true;
      setDialogError('lists-error', '');
      try {
        const res = await request('list_merge', {
          source_id: listMergeState.preview.source.id,
          target_id: listMergeState.preview.target.id,
          source_revision: listMergeState.preview.source.revision,
          target_revision: listMergeState.preview.target.revision,
        });
        if (activeListId === res.source.id) activeListId = res.target.id;
        listMergeState = null;
        await refreshPersonalListsMeta();
        setListsStatus(T(
          `Fusion terminée : ${fmt(res.final_count)} membre(s) distincts dans « ${res.target.name} » (${fmt(res.overlap_count)} doublon(s) évité(s)).`,
          `Merge complete: ${fmt(res.final_count)} distinct member(s) in "${res.target.name}" (${fmt(res.overlap_count)} duplicate(s) skipped).`
        ));
        renderListsDialog();
        if (data) await load(data.page);
      } catch (e) { setDialogError('lists-error', e.message); }
      finally { listsDialogBusy = false; renderListMergeBox(); }
    };
  }
  function renderListDeleteBox() {
    const box = el('list-delete-box');
    if (!box) return;
    if (!listDeleteState) { box.hidden = true; box.replaceChildren(); return; }
    const lst = personalLists.find(l => l.id === listDeleteState.id);
    if (!lst) { listDeleteState = null; box.hidden = true; return; }
    box.className = 'dir-confirm-box is-danger';
    box.innerHTML = `
      <strong>${esc(T('Supprimer la liste', 'Delete list'))} « <span dir="auto">${esc(lst.name)}</span> » ?</strong>
      <p class="dir-hint">${esc(T('Aucun contact, favori « Ma liste » ou brouillon ne sera supprimé.', 'No contact, starred favorite, or draft will be deleted.'))}</p>
      <div class="dir-modal-row">
        <button type="button" class="btn btn-primary btn-sm" id="dir-delete-confirm"${listsDialogBusy ? ' disabled' : ''}>${esc(T('Confirmer la suppression', 'Confirm delete'))}</button>
        <button type="button" class="btn btn-secondary btn-sm" id="dir-delete-cancel">${esc(T('Annuler', 'Cancel'))}</button>
      </div>`;
    box.hidden = false;
    el('delete-cancel').onclick = () => { listDeleteState = null; renderListDeleteBox(); };
    el('delete-confirm').onclick = async () => {
      if (listsDialogBusy) return;
      listsDialogBusy = true;
      el('delete-confirm').disabled = true;
      setDialogError('lists-error', '');
      try {
        await request('list_delete', {id: lst.id, revision: lst.revision});
        if (activeListId === lst.id) { activeListId = ''; clearSelection(true); }
        listDeleteState = null;
        await refreshPersonalListsMeta();
        setListsStatus(T(`Liste « ${lst.name} » supprimée. Vos contacts sont intacts.`, `List "${lst.name}" deleted. Your contacts are intact.`));
        renderListsDialog();
        if (data) await load(data.page);
      } catch (e) { setDialogError('lists-error', e.message); }
      finally { listsDialogBusy = false; renderListDeleteBox(); }
    };
  }
  async function openListsDialog(trigger) {
    dialogTriggerEl = trigger || el('manage-lists-btn');
    listMergeState = null;
    listDeleteState = null;
    setDialogError('lists-error', '');
    setListsStatus('');
    if (el('lists-search')) el('lists-search').value = '';
    await refreshPersonalListsMeta();
    renderListsDialog();
    el('lists-dialog')?.showModal();
    el('lists-title')?.focus({preventScroll: true});
  }
  function renderTagsDialog() {
    const wrap = el('tags-items');
    if (!wrap) return;
    const effCount = selectionAllFiltered ? Number(data?.total || 0) : selectedCardIds.size;
    const note = el('tags-scope-note');
    if (note) {
      note.textContent = effCount ? T(`Sélection active : ${currentSelectionLabel()}`, `Active selection: ${currentSelectionLabel()}`) : '';
      note.hidden = !effCount;
    }
    if (!personalTags.length) {
      wrap.innerHTML = `<div class="dir-empty" role="status"><strong>${esc(T('Aucune étiquette', 'No tags yet'))}</strong><p>${esc(T('Créez une étiquette ci-dessus pour classer vos contacts.', 'Create a tag above to classify your contacts.'))}</p></div>`;
      return;
    }
    wrap.innerHTML = personalTags.map(t => `
      <div class="dir-tag-row" data-tag-row="${esc(t.id)}">
        <div class="dir-tag-row-main">
          <strong dir="auto">#${esc(t.name)}</strong>
          <span class="dir-hint">${esc(amount(t.card_count, T('fiche', 'record'), T('fiches', 'records')))}</span>
        </div>
        <div class="dir-tag-row-actions">
          ${effCount ? `<button type="button" class="btn btn-secondary btn-sm" data-tg-apply="${esc(t.id)}">${esc(T('Appliquer', 'Apply'))}</button>` : ''}
          ${effCount ? `<button type="button" class="btn btn-ghost btn-sm" data-tg-remove="${esc(t.id)}">${esc(T('Retirer', 'Remove'))}</button>` : ''}
          <button type="button" class="btn btn-ghost btn-sm" data-tg-delete="${esc(t.id)}">${esc(T('Supprimer', 'Delete'))}</button>
        </div>
      </div>
    `).join('');
  }
  async function openTagsDialog(trigger) {
    dialogTriggerEl = trigger || el('manage-tags-btn');
    setDialogError('tags-error', '');
    await refreshPersonalListsMeta();
    renderTagsDialog();
    el('tags-dialog')?.showModal();
    el('tags-title')?.focus({preventScroll: true});
  }
  async function openBulkListDialog(mode, trigger) {
    bulkListMode = mode === 'remove' ? 'remove' : 'add';
    dialogTriggerEl = trigger;
    setDialogError('bulk-list-error', '');
    await refreshPersonalListsMeta();
    if (el('bulk-list-title')) {
      el('bulk-list-title').textContent = bulkListMode === 'remove'
        ? T('Retirer d’une liste personnelle', 'Remove from a personal list')
        : T('Ajouter à une liste personnelle', 'Add to a personal list');
    }
    if (el('bulk-list-scope')) {
      el('bulk-list-scope').textContent = T(`Portée : ${currentSelectionLabel()}`, `Scope: ${currentSelectionLabel()}`);
    }
    const qForm = el('bulk-list-quick-create');
    if (qForm) qForm.hidden = bulkListMode !== 'add';
    const picker = el('bulk-list-picker');
    if (picker) {
      picker.innerHTML = personalLists.length
        ? personalLists.map(l => `<div class="dir-list-row"><div class="dir-list-row-main"><strong dir="auto">${esc(l.name)}</strong><span class="dir-hint">${esc(amount(l.member_count, T('membre', 'member'), T('membres', 'members')))}</span></div><button type="button" class="btn btn-primary btn-sm" data-bulk-pick-list="${esc(l.id)}">${esc(bulkListMode === 'remove' ? T('Retirer', 'Remove') : T('Ajouter', 'Add'))}</button></div>`).join('')
        : `<p class="dir-hint">${esc(T('Aucune liste personnelle encore créée.', 'No personal list created yet.'))}</p>`;
    }
    el('bulk-list-dialog')?.showModal();
    el('bulk-list-title')?.focus({preventScroll: true});
  }
  if (el('manage-lists-btn')) el('manage-lists-btn').onclick = e => openListsDialog(e.currentTarget);
  if (el('manage-tags-btn')) el('manage-tags-btn').onclick = e => openTagsDialog(e.currentTarget);
  if (el('bulk-tags')) el('bulk-tags').onclick = e => openTagsDialog(e.currentTarget);
  if (el('bulk-add-list')) el('bulk-add-list').onclick = e => openBulkListDialog('add', e.currentTarget);
  if (el('bulk-remove-list')) el('bulk-remove-list').onclick = e => openBulkListDialog('remove', e.currentTarget);
  if (el('list-filter')) el('list-filter').onchange = e => {
    activeListId = e.target.value || '';
    clearSelection(true);
    load(1);
  };
  if (el('tag-mode')) el('tag-mode').onchange = e => {
    tagMode = e.target.value === 'any' ? 'any' : 'all';
    if (selectedTagIds.size) load(1);
  };
  if (el('tag-filter-wrap')) el('tag-filter-wrap').onclick = e => {
    const btn = e.target.closest('button[data-dir-tag-filter]');
    if (!btn) return;
    const tid = btn.dataset.dirTagFilter;
    if (selectedTagIds.has(tid)) selectedTagIds.delete(tid);
    else selectedTagIds.add(tid);
    clearSelection(true);
    syncPersonalCatalogUI();
    load(1);
  };
  if (el('sel-page')) el('sel-page').onchange = e => {
    const items = data?.items || [];
    selectionAllFiltered = false;
    items.forEach(c => e.target.checked ? selectedCardIds.add(c.id) : selectedCardIds.delete(c.id));
    el('list')?.querySelectorAll('input.dir-row-chk').forEach(chk => { chk.checked = e.target.checked; });
    updateBulkBar();
  };
  if (el('sel-all-filtered')) el('sel-all-filtered').onclick = () => {
    selectionAllFiltered = true;
    selectedCardIds.clear();
    el('list')?.querySelectorAll('input.dir-row-chk').forEach(chk => { chk.checked = true; });
    updateBulkBar();
  };
  if (el('sel-clear')) el('sel-clear').onclick = () => {
    clearSelection(true);
    el('list')?.querySelectorAll('input.dir-row-chk').forEach(chk => { chk.checked = false; });
    updateBulkBar();
  };
  if (el('lists-search')) el('lists-search').oninput = () => renderListsDialog();
  if (el('list-create-form')) el('list-create-form').onsubmit = async e => {
    e.preventDefault();
    if (listsDialogBusy) return;
    const name = el('list-create-name')?.value || '';
    listsDialogBusy = true;
    setDialogError('lists-error', '');
    try {
      const res = await request('list_create', {name});
      el('list-create-name').value = '';
      await refreshPersonalListsMeta();
      setListsStatus(T(`Liste « ${res.list.name} » créée.`, `List "${res.list.name}" created.`));
      renderListsDialog();
    } catch (err) { setDialogError('lists-error', err.message); }
    finally { listsDialogBusy = false; }
  };
  if (el('lists-items')) el('lists-items').onclick = async e => {
    const openBtn = e.target.closest('[data-lst-open]');
    if (openBtn) {
      activeListId = openBtn.dataset.lstOpen;
      clearSelection(true);
      syncPersonalCatalogUI();
      el('lists-dialog')?.close();
      await load(1);
      return;
    }
    const renBtn = e.target.closest('[data-lst-rename]');
    if (renBtn) {
      const lst = personalLists.find(l => l.id === renBtn.dataset.lstRename);
      if (!lst) return;
      const next = window.prompt(T('Nouveau nom de la liste :', 'New list name:'), lst.name);
      if (next === null) return;
      setDialogError('lists-error', '');
      try {
        const res = await request('list_rename', {id: lst.id, name: next, revision: lst.revision});
        await refreshPersonalListsMeta();
        setListsStatus(T(`Liste renommée en « ${res.list.name} ».`, `List renamed to "${res.list.name}".`));
        renderListsDialog();
        if (data) await load(data.page);
      } catch (err) { setDialogError('lists-error', err.message); }
      return;
    }
    const mergeBtn = e.target.closest('[data-lst-merge]');
    if (mergeBtn) {
      listDeleteState = null;
      listMergeState = {sourceId: mergeBtn.dataset.lstMerge, targetId: '', preview: null};
      setDialogError('lists-error', '');
      renderListsDialog();
      return;
    }
    const delBtn = e.target.closest('[data-lst-delete]');
    if (delBtn) {
      listMergeState = null;
      listDeleteState = {id: delBtn.dataset.lstDelete};
      setDialogError('lists-error', '');
      renderListsDialog();
    }
  };
  if (el('tag-create-form')) el('tag-create-form').onsubmit = async e => {
    e.preventDefault();
    if (tagsDialogBusy) return;
    tagsDialogBusy = true;
    setDialogError('tags-error', '');
    try {
      await request('tag_create', {name: el('tag-create-name')?.value || ''});
      el('tag-create-name').value = '';
      await refreshPersonalListsMeta();
      renderTagsDialog();
    } catch (err) { setDialogError('tags-error', err.message); }
    finally { tagsDialogBusy = false; }
  };
  if (el('tags-items')) el('tags-items').onclick = async e => {
    const applyBtn = e.target.closest('[data-tg-apply]');
    const remBtn = e.target.closest('[data-tg-remove]');
    const delBtn = e.target.closest('[data-tg-delete]');
    if (delBtn) {
      const tid = delBtn.dataset.tgDelete;
      setDialogError('tags-error', '');
      try {
        await request('tag_delete', {id: tid});
        selectedTagIds.delete(tid);
        await refreshPersonalListsMeta();
        renderTagsDialog();
        if (data) await load(data.page);
      } catch (err) { setDialogError('tags-error', err.message); }
      return;
    }
    if (applyBtn || remBtn) {
      const tid = applyBtn ? applyBtn.dataset.tgApply : remBtn.dataset.tgRemove;
      const action = applyBtn ? 'tags_apply' : 'tags_remove';
      setDialogError('tags-error', '');
      try {
        const res = await request(action, {tag_ids: [tid], ...currentSelectionPayload()});
        await refreshPersonalListsMeta();
        setBulkFeedback(applyBtn
          ? T(`Étiquette appliquée (${fmt(res.added_links)} ajout(s) sur ${fmt(res.selected_count)} fiche(s)).`, `Tag applied (${fmt(res.added_links)} added across ${fmt(res.selected_count)} card(s)).`)
          : T(`Étiquette retirée (${fmt(res.removed_links)} retrait(s) sur ${fmt(res.selected_count)} fiche(s)).`, `Tag removed (${fmt(res.removed_links)} removed across ${fmt(res.selected_count)} card(s)).`));
        renderTagsDialog();
        if (data) await load(data.page);
      } catch (err) { setDialogError('tags-error', err.message); }
    }
  };
  if (el('bulk-list-picker')) el('bulk-list-picker').onclick = async e => {
    const btn = e.target.closest('[data-bulk-pick-list]');
    if (!btn || bulkBusy) return;
    bulkBusy = true;
    btn.disabled = true;
    setDialogError('bulk-list-error', '');
    try {
      const lid = btn.dataset.bulkPickList;
      const action = bulkListMode === 'remove' ? 'list_members_remove' : 'list_members_add';
      const res = await request(action, {list_id: lid, ...currentSelectionPayload()});
      const lst = personalLists.find(l => l.id === lid);
      const lName = lst ? lst.name : lid;
      el('bulk-list-dialog')?.close();
      await refreshPersonalListsMeta();
      setBulkFeedback(bulkListMode === 'remove'
        ? T(`${fmt(res.removed_count)} fiche(s) retirée(s) de « ${lName} ». Les contacts restent dans l’annuaire.`, `${fmt(res.removed_count)} card(s) removed from "${lName}". Contacts remain in your directory.`)
        : T(`${fmt(res.added_count)} ajoutée(s), ${fmt(res.already_count)} déjà présente(s) dans « ${lName} ».`, `${fmt(res.added_count)} added, ${fmt(res.already_count)} already in "${lName}".`));
      if (data) await load(data.page);
    } catch (err) { setDialogError('bulk-list-error', err.message); }
    finally { bulkBusy = false; btn.disabled = false; updateBulkBar(); }
  };
  if (el('bulk-list-quick-create')) el('bulk-list-quick-create').onsubmit = async e => {
    e.preventDefault();
    if (bulkBusy) return;
    bulkBusy = true;
    setDialogError('bulk-list-error', '');
    try {
      const created = await request('list_create', {name: el('bulk-list-new-name')?.value || ''});
      const res = await request('list_members_add', {list_id: created.list.id, ...currentSelectionPayload()});
      el('bulk-list-new-name').value = '';
      el('bulk-list-dialog')?.close();
      await refreshPersonalListsMeta();
      setBulkFeedback(T(`Liste « ${created.list.name} » créée et ${fmt(res.added_count)} fiche(s) ajoutée(s).`, `List "${created.list.name}" created with ${fmt(res.added_count)} card(s) added.`));
      if (data) await load(data.page);
    } catch (err) { setDialogError('bulk-list-error', err.message); }
    finally { bulkBusy = false; updateBulkBar(); }
  };
  async function launchBulkCampaign(objective) {
    if (bulkBusy) return;
    bulkBusy = true;
    updateBulkBar();
    setBulkFeedback('');
    try {
      const res = await request('prepare_campaign', {
        objective,
        lang: window.sellbirdI18n?.lang === 'en' ? 'en' : 'fr',
        ...currentSelectionPayload(),
      });
      const exclTxt = res.excluded_count
        ? T(` · ${fmt(res.excluded_count)} exclue(s) (${res.excluded.map(x => `${x.name} : ${x.exclusion_reason}`).join(' ; ')})`,
            ` · ${fmt(res.excluded_count)} excluded (${res.excluded.map(x => `${x.name}: ${x.exclusion_reason}`).join('; ')})`)
        : '';
      setBulkFeedback(T(
        `Brouillon préparé (${fmt(res.eligible_count)} destinataire(s), aucun envoi)${exclTxt}.`,
        `Draft prepared (${fmt(res.eligible_count)} recipient(s), zero sends)${exclTxt}.`
      ));
      if (window.sellbirdCampaignWorkbench?.openDraft) {
        await window.sellbirdCampaignWorkbench.openDraft(res.campaign_id, {
          onReturnSelection: () => { goTab('contacts-local'); },
        });
      }
    } catch (err) {
      setBulkFeedback(err.message || T('Impossible de préparer le brouillon.', 'Could not prepare draft.'), true);
    } finally {
      bulkBusy = false;
      updateBulkBar();
    }
  }
  if (el('bulk-campaign-commercial')) el('bulk-campaign-commercial').onclick = () => launchBulkCampaign('commercial');
  if (el('bulk-campaign-application')) el('bulk-campaign-application').onclick = () => launchBulkCampaign('application');

  // ── Mission 21D: Email Finder, Single/Bulk Verifier & Post-Import Completion ──
  let etActiveTab = 'domain';
  let etCompleteProposals = [];
  let etPendingConfirmFn = null;
  const etSetErr = msg => {
    const node = el('et-error');
    if (!node) return;
    node.textContent = msg || '';
    node.hidden = !msg;
  };
  const etClearConfirm = () => {
    etPendingConfirmFn = null;
    const box = el('et-confirm-box');
    if (box) { box.hidden = true; box.replaceChildren(); }
  };
  const etShowConfirm = (res, onConfirm) => {
    const box = el('et-confirm-box');
    if (!box) return;
    etPendingConfirmFn = onConfirm;
    box.className = 'dir-confirm-box';
    box.innerHTML = `
      <strong>${esc(T('Confirmation avant appel externe', 'Confirm before external call'))}</strong>
      <p class="dir-hint">${esc(res.estimated_cost_note || '')} ${esc(res.uncertainty || '')}</p>
      <div class="dir-modal-row">
        <button type="button" class="btn btn-primary btn-sm" id="dir-et-confirm-yes">${esc(T('Confirmer et lancer', 'Confirm and run'))}</button>
        <button type="button" class="btn btn-secondary btn-sm" id="dir-et-confirm-no">${esc(T('Annuler', 'Cancel'))}</button>
      </div>`;
    box.hidden = false;
    el('et-confirm-no').onclick = () => etClearConfirm();
    el('et-confirm-yes').onclick = async () => {
      const fn = etPendingConfirmFn;
      etClearConfirm();
      if (fn) await fn();
    };
  };
  const etRenderBadge = st => {
    const m = emailStatusMeta(st);
    return `<span class="dir-status dir-qual ${esc(m.cls)}">${esc(m.label)}</span>`;
  };
  const etRenderCard = item => {
    const meta = [
      item.source ? `${T('Source', 'Source')} : ${item.source}` : '',
      item.verified_at ? `${T('Vérifié le', 'Checked')} ${date(item.verified_at)}` : T('Date non renseignée', 'Not verified yet'),
      item.cost_note || '',
    ].filter(Boolean).join(' · ');
    return `<div class="dir-et-card">
      <div class="dir-et-card-head">
        <strong dir="auto">${esc(item.email || item.candidate_email || T('Aucune adresse trouvée', 'No email found'))}</strong>
        ${etRenderBadge(item.status || 'unverified')}
      </div>
      ${item.name || item.company ? `<span class="dir-hint" dir="auto">${esc([item.name, item.title, item.company].filter(Boolean).join(' · '))}</span>` : ''}
      <span class="dir-hint">${esc(meta)}</span>
      ${item.uncertainty ? `<span class="dir-hint">${esc(item.uncertainty)}</span>` : ''}
    </div>`;
  };
  function etSwitchTab(next) {
    etActiveTab = next;
    etSetErr('');
    etClearConfirm();
    for (const tab of ['domain', 'person', 'verify', 'complete']) {
      el('et-tab-' + tab)?.setAttribute('aria-selected', String(tab === next));
      const pane = el('et-pane-' + tab);
      if (pane) pane.hidden = tab !== next;
    }
    if (el('et-results')) el('et-results').replaceChildren();
  }
  function openEmailToolsDialog(tab = 'domain', trigger = null) {
    dialogTriggerEl = trigger || el('email-tools-btn');
    etCompleteProposals = [];
    if (el('et-complete-apply-btn')) el('et-complete-apply-btn').disabled = true;
    etSwitchTab(tab);
    el('email-tools-dialog')?.showModal();
    el('email-tools-title')?.focus({preventScroll: true});
  }
  el('email-tools-dialog')?.addEventListener('close', () => restoreDialogFocus('email-tools-btn'));
  if (el('email-tools-btn')) el('email-tools-btn').onclick = e => openEmailToolsDialog('domain', e.currentTarget);
  if (el('complete-emails-btn')) el('complete-emails-btn').onclick = e => openEmailToolsDialog('complete', e.currentTarget);
  for (const tab of ['domain', 'person', 'verify', 'complete']) {
    el('et-tab-' + tab)?.addEventListener('click', () => etSwitchTab(tab));
  }
  if (el('et-domain-form')) el('et-domain-form').onsubmit = async e => {
    e.preventDefault();
    etSetErr('');
    etClearConfirm();
    try {
      const res = await request('email_find_domain', {domain: el('et-domain-input')?.value || ''});
      const head = `<p class="dir-hint">${esc(T(
        `Domaine : ${res.domain} · Modèle : ${res.pattern} (${res.pattern_source}) · ${res.reused_count} fiche(s) réutilisée(s) · ${res.cost_note}`,
        `Domain: ${res.domain} · Pattern: ${res.pattern} (${res.pattern_source}) · ${res.reused_count} reused · ${res.cost_note}`
      ))}</p>`;
      el('et-results').innerHTML = head + (res.items?.length
        ? res.items.map(etRenderCard).join('')
        : `<p class="dir-hint">${esc(T('Aucune fiche locale ou communautaire trouvée pour ce domaine.', 'No local or community record found for this domain.'))}</p>`);
    } catch (err) { etSetErr(err.message); }
  };
  const runEtPerson = async (confirmPaid = false) => {
    etSetErr('');
    try {
      const usePaid = Boolean(el('et-person-paid')?.checked);
      const res = await request('email_find_person', {
        first_name: el('et-first')?.value || '',
        last_name: el('et-last')?.value || '',
        company: el('et-company')?.value || '',
        domain: el('et-person-domain')?.value || '',
        verify: usePaid,
        use_paid_provider: usePaid,
        confirm_paid: confirmPaid,
      });
      if (res.requires_paid_confirmation) {
        etShowConfirm(res, () => runEtPerson(true));
        return;
      }
      el('et-results').innerHTML = etRenderCard(res);
    } catch (err) { etSetErr(err.message); }
  };
  if (el('et-person-form')) el('et-person-form').onsubmit = e => { e.preventDefault(); runEtPerson(false); };
  const runEtVerify = async (confirmPaid = false) => {
    etSetErr('');
    try {
      const usePaid = Boolean(el('et-verify-paid')?.checked);
      const res = await request('email_verify', {
        email: el('et-verify-input')?.value || '',
        use_paid_provider: usePaid,
        confirm_paid: confirmPaid,
      });
      if (res.requires_paid_confirmation) {
        etShowConfirm(res, () => runEtVerify(true));
        return;
      }
      el('et-results').innerHTML = etRenderCard(res);
    } catch (err) { etSetErr(err.message); }
  };
  if (el('et-verify-form')) el('et-verify-form').onsubmit = e => { e.preventDefault(); runEtVerify(false); };
  if (el('et-complete-preview-btn')) el('et-complete-preview-btn').onclick = async () => {
    etSetErr('');
    try {
      const res = await request('email_complete_missing', {scope: 'missing', preview: true});
      etCompleteProposals = res.items || [];
      if (el('et-complete-apply-btn')) el('et-complete-apply-btn').disabled = !etCompleteProposals.length;
      const head = `<p class="dir-hint">${esc(T(
        `${fmt(res.proposed_count)} proposition(s) · ${fmt(res.skipped_count)} ignorée(s) · ${res.cost_note}`,
        `${fmt(res.proposed_count)} proposal(s) · ${fmt(res.skipped_count)} skipped · ${res.cost_note}`
      ))}</p>`;
      el('et-results').innerHTML = head + (etCompleteProposals.length
        ? etCompleteProposals.map(etRenderCard).join('')
        : `<p class="dir-hint">${esc(T('Aucune fiche sans e-mail complétable localement.', 'No missing-email record can be filled locally.'))}</p>`);
    } catch (err) { etSetErr(err.message); }
  };
  if (el('et-complete-apply-btn')) el('et-complete-apply-btn').onclick = async () => {
    etSetErr('');
    try {
      const res = await request('email_complete_missing', {scope: 'missing', preview: false});
      etCompleteProposals = [];
      el('et-complete-apply-btn').disabled = true;
      el('et-results').innerHTML = `<p class="dir-hint">${esc(T(
        `${fmt(res.applied_count)} fiche(s) complétée(s) avec le statut « Supposé » · ${fmt(res.skipped_count)} ignorée(s).`,
        `${fmt(res.applied_count)} card(s) updated as Guessed · ${fmt(res.skipped_count)} skipped.`
      ))}</p>`;
      if (data) await load(data.page);
    } catch (err) { etSetErr(err.message); }
  };
  if (el('bulk-verify-emails')) el('bulk-verify-emails').onclick = async () => {
    if (bulkBusy) return;
    bulkBusy = true;
    updateBulkBar();
    setBulkFeedback('');
    try {
      const res = await request('email_verify_bulk', {
        ...currentSelectionPayload(),
        use_paid_provider: false,
      });
      const c = res.status_counts || {};
      setBulkFeedback(T(
        `Vérification terminée (0 €) : ${fmt(res.verified_emails_count)} adresse(s) traitée(s) · ${fmt(c.verified || 0)} vérifiée(s), ${fmt(c.risky || 0)} risquée(s), ${fmt(c.guess || 0)} supposée(s), ${fmt(c.invalid || 0)} invalide(s), ${fmt(c.unverified || 0)} non vérifiée(s) · ${fmt(res.reused_count)} déjà vérifiée(s), ${fmt(res.missing_count)} sans e-mail.`,
        `Verification complete (0 €): ${fmt(res.verified_emails_count)} checked · ${fmt(c.verified || 0)} verified, ${fmt(c.risky || 0)} risky, ${fmt(c.guess || 0)} guessed, ${fmt(c.invalid || 0)} invalid, ${fmt(c.unverified || 0)} unverified · ${fmt(res.reused_count)} reused, ${fmt(res.missing_count)} missing.`
      ));
      if (data) await load(data.page);
    } catch (err) {
      setBulkFeedback(err.message || T('Échec de la vérification.', 'Verification failed.'), true);
    } finally {
      bulkBusy = false;
      updateBulkBar();
    }
  };
  if (el('card-verify-email')) el('card-verify-email').onclick = async () => {
    if (!editing?.email) {
      el('saved-state').textContent = T('Aucune adresse e-mail sur cette fiche.', 'No email address on this record.');
      return;
    }
    el('card-verify-email').disabled = true;
    try {
      const res = await request('email_verify_bulk', {scope: 'ids', card_ids: [editing.id], use_paid_provider: false, force: true});
      const v = res.results?.[0];
      if (v) {
        editing.email_quality = v.status;
        editing.email_checked = v.verified_at || editing.email_checked;
        editing.email_source = v.source;
        renderCardText(editing);
        el('saved-state').textContent = `${emailStatusMeta(v.status).label} · ${v.source}${v.uncertainty ? ' · ' + v.uncertainty : ''}`;
      }
      if (data) await load(data.page);
    } catch (err) {
      el('saved-state').textContent = err.message;
    } finally {
      el('card-verify-email').disabled = false;
    }
  };
  document.addEventListener('sellbird-language-change', () => {
    updateEntityTabs();
    renderChips();
    toggleLabel();
    syncPersonalCatalogUI();
    updateBulkBar();
    if (el('lists-dialog')?.open) renderListsDialog();
    if (el('tags-dialog')?.open) renderTagsDialog();
    if (data) render(data);
    else if (lastErrorState) renderErrorState(lastErrorState);
    else if (loadingList) {
      el('list').innerHTML = `<div class="dir-empty" role="status"><strong>${esc(T('Recherche en cours…', 'Searching…'))}</strong><p>${esc(T('Consultation de votre base privée sur ce PC.', 'Checking your private database on this PC.'))}</p></div>`;
    }
    else if (!el('start').hidden) {
      const criteria = filters();
      const hasFilter = Boolean(criteria.role || criteria.keywords || criteria.saved || criteria.city || criteria.industry || criteria.company || criteria.state || criteria.quality || criteria.profile || criteria.missing);
      el('start').querySelector('strong').textContent = hasFilter
        ? T('Vos critères sont prêts', 'Your criteria are ready')
        : T('Qui souhaitez-vous trouver ?', 'Who would you like to find?');
      el('start').querySelector('p').textContent = hasFilter
        ? T('Cliquez sur Rechercher pour afficher les fiches correspondantes (0 appel externe).', 'Click Search to display matching records (0 external calls).')
        : T('Choisissez vos critères, puis lancez la recherche. Aucune fiche n’est préchargée.', 'Pick your criteria, then start the search. No records are preloaded.');
    }
    if (el('uploader').open) {
      if (el('import-dest')) {
        el('import-dest').textContent = uploaderIsCommunity
          ? communityDestText()
          : T('Base privée · Les fiches restent dans Mes contacts sur ce PC.', 'Private database · Records stay in My contacts on this PC.');
      }
      if (el('batch-panel') && !el('batch-panel').hidden) {
        window.sellbirdImportBatch?.rerender?.(el('batch-panel'));
      }
      if (inspectData) renderMappingList();
      if (previewReport) renderImportPreview(previewReport);
      else if (previewError) {
        el('preview').classList.add('dir-error');
        el('preview').textContent = previewError;
      }
      if (doneReport) renderImportDone(doneReport);
    }
    if (el('editor').open) {
      const expanded = [...el('info').querySelectorAll('details')].map(d => d.open);
      renderCardText(editing);
      el('info').querySelectorAll('details').forEach((d, i) => { d.open = !!expanded[i]; });
      for (const field of el('form').elements) {
        if (field.name) field.closest('label').querySelector('span').textContent = fieldTitle(editing, field.name);
      }
      const formMode = !el('form').hidden;
      const draftMode = !el('personal').hidden;
      el('bookmark').textContent = editing?.personal?.saved ? T('Retirer de ma liste', 'Remove from my list') : T('Ajouter à ma liste', 'Add to my list');
      el('compose').textContent = hasAnySavedDraft(editing) ? T('Reprendre le brouillon', 'Resume draft') : T('Rédiger un brouillon', 'Write a draft');
      updateDraftTabs();
      el('mode').textContent = (draftMode ? T('Brouillon', 'Draft') : formMode ? T('Édition', 'Edit') : T('Lecture', 'View')) + ' · ' + T('Base privée', 'Private base');
      el('saved-state').textContent = (draftMode || formMode)
        ? T('Brouillon local uniquement · Sur ce PC · Aucun envoi', 'Local draft only · On this PC · Nothing sent')
        : T('Enregistré sur ce PC · Aucun envoi', 'Saved on this PC · Nothing sent');
    }
  });
  updateEntityTabs();
  renderChips();
  // Never auto-load contact rows on open or on a 15-second timer (plan rule).
  return {openSaved, openImport, open: () => { if (window.sellbirdProspection) window.sellbirdProspection.open(); }};
})();
