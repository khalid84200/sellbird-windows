// Sellbird Collaborative Prospection & 6-Step Import Wizard (Mission 10)
// Connects strictly to /api/shared-catalog/* (session tokens stay in Python vault, never in browser).
(() => {
  const esc = s => (typeof escHtml === 'function' ? escHtml(s) : String(s ?? '')
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;'));
  const T = (fr, en) => (window.sbT ? window.sbT(fr, en) : fr);
  const loc = () => (window.sellbirdI18n?.locale || 'fr-FR');
  const fmtDate = s => s ? new Date(s).toLocaleDateString(loc()) : '—';
  const fmtDateTime = s => s ? new Date(s).toLocaleString(loc(), {dateStyle: 'short', timeStyle: 'short'}) : '—';
  const fmtNum = n => Number(n || 0).toLocaleString(loc());
  const fmtOptNum = n => (n === null || n === undefined || n === '' || Number.isNaN(Number(n)))
    ? '—'
    : Number(n).toLocaleString(loc());
  const COUNTRY_LABELS = {MA: 'Maroc (MA)', BE: 'Belgique (BE)', FR: 'France (FR)', CH: 'Suisse (CH)', NON_RENSEIGNE: 'Non renseigné'};
  const countryName = c => COUNTRY_LABELS[c] || c || '—';
  const PRESET_LABELS = {apollo: 'Apollo détecté', snov: 'Snov.io détecté', explee: 'Explee détecté', generic: 'Format générique'};
  const ROLE_LABELS_FR = {
    member: 'Membre',
    team_admin: 'Administrateur d’équipe',
    admin: 'Administrateur d’équipe',
    moderator: 'Modérateur catalogue',
    owner: 'Propriétaire',
  };
  const roleLabelFr = r => {
    const k = String(r || '').trim().toLowerCase();
    const map = {
      member: T('Membre', 'Member'),
      team_admin: T('Administrateur d’équipe', 'Team admin'),
      admin: T('Administrateur d’équipe', 'Team admin'),
      moderator: T('Modérateur catalogue', 'Catalog moderator'),
      owner: T('Propriétaire', 'Owner'),
    };
    return map[k] || T('Membre', 'Member');
  };
  const SOURCE_LABELS_FR = {
    osm_overpass: 'OpenStreetMap',
    external_b2b_http: 'Base B2B externe',
    company_website: 'Sites web d’entreprises',
    internal: 'Catalogue partagé',
    auto: 'Mode automatique gratuit',
    user_import_apollo: 'Import Apollo',
    user_import_snov: 'Import Snov.io',
    user_import_explee: 'Import Explee',
    user_import_generic: 'Import fichier',
    manual_correction: 'Correction humaine',
    manual_entry: 'Saisie manuelle',
    catalogue: 'Catalogue partagé',
  };
  const sourceLabelFr = s => SOURCE_LABELS_FR[s] || s || 'Catalogue partagé';
  const ENTITY_LABELS_FR = {
    company: 'Entreprise',
    establishment: 'Établissement',
    person: 'Décideur',
    employment: 'Poste',
    companies: 'Entreprises',
    decision_makers: 'Décideurs',
  };
  const entityLabelFr = t => {
    const map = {
      company: T('Entreprise', 'Company'),
      establishment: T('Établissement', 'Establishment'),
      person: T('Décideur', 'Decision-maker'),
      employment: T('Poste / Emploi', 'Role / Employment'),
      companies: T('Entreprises', 'Companies'),
      decision_makers: T('Décideurs', 'Decision-makers'),
    };
    return map[t] || t || T('Fiche', 'Record');
  };
  const FIELD_LABELS_FR = {
    canonical_name: 'Raison sociale',
    domain: 'Domaine web',
    hq_country: 'Pays du siège',
    registry_scheme: 'Type d’identifiant légal',
    registry_id: 'Identifiant légal',
    industry: 'Secteur d’activité',
    city: 'Ville',
    country_code: 'Pays',
    address: 'Adresse',
    shared_phone: 'Téléphone standard',
    generic_email: 'E-mail générique',
    title: 'Fonction / Poste',
    full_name: 'Nom complet',
    name: 'Nom de l’établissement',
  };
  const FIELD_LABELS_EN = {
    canonical_name: 'Legal name',
    domain: 'Web domain',
    hq_country: 'HQ country',
    registry_scheme: 'Legal ID type',
    registry_id: 'Legal ID',
    industry: 'Industry',
    city: 'City',
    country_code: 'Country',
    address: 'Address',
    shared_phone: 'Switchboard phone',
    generic_email: 'Generic email',
    title: 'Role / Title',
    full_name: 'Full name',
    name: 'Establishment name',
  };
  const fieldLabelFr = f => ((window.sellbirdI18n?.lang || 'fr') === 'en' ? FIELD_LABELS_EN[f] : FIELD_LABELS_FR[f]) || f || T('Champ', 'Field');
  const changeStatusLabel = st => {
    const map = {
      created: T('Créé', 'Created'),
      enriched: T('Complété', 'Enriched'),
      confirmed: T('Confirmé', 'Confirmed'),
      unchanged: T('Inchangé', 'Unchanged'),
      conflict: T('Conflit ouvert', 'Open conflict'),
      human_locked: T('Protégé (décision humaine)', 'Protected (human decision)'),
      preview: T('Aperçu (non écrit)', 'Preview (no write)'),
    };
    return map[st] || st || '—';
  };
  const fmtDateHonest = s => {
    if (!s) return null;
    const d = new Date(s);
    if (Number.isNaN(d.getTime())) return null;
    return d.toLocaleDateString(loc());
  };
  const isSafeHttpsUrl = raw => {
    const s = String(raw || '').trim();
    if (!s || /\s/.test(s)) return false;
    try {
      const u = new URL(s);
      return u.protocol === 'https:' && !u.username && !u.password && u.hostname.includes('.');
    } catch {
      return false;
    }
  };
  const renderSafeUrl = raw => {
    const s = String(raw || '').trim();
    if (!s) return `<span class="sc-missing">${esc(T('Non renseigné', 'Not provided'))}</span>`;
    if (isSafeHttpsUrl(s)) {
      return `<a class="sc-proof-url" href="${esc(s)}" target="_blank" rel="noopener noreferrer nofollow" data-no-i18n>${esc(s)}</a>`;
    }
    return `<span class="sc-proof-url-untrusted" data-no-i18n>${esc(s)}</span> <span class="sc-badge warn">${esc(T('URL non fiable · texte seul', 'Untrusted URL · text only'))}</span>`;
  };
  const sourceLabelHonest = (code, name) => {
    if (!code && !name) return T('Source non renseignée', 'Source not provided');
    if (code && SOURCE_LABELS_FR[code]) return SOURCE_LABELS_FR[code];
    return name || code || T('Source non renseignée', 'Source not provided');
  };

  const postJson = body => ({
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify(body),
  });

  async function req(url, options = {}) {
    const sessionAtStart = state.status;
    const resp = await authFetch(url, options);
    if (typeof lockIfRefused === 'function' && await lockIfRefused(resp)) {
      throw new Error('Tableau de bord verrouillé.');
    }
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok || data.success === false) {
      if (resp.status === 401 && url.startsWith('/api/shared-catalog/')
          && sessionAtStart?.authenticated && sessionAtStart === state.status) {
        ++statusRequest;
        state.status = {enabled: true, authenticated: false, state_kind: 'session_expired'};
        clearTeamView();
        renderConnectionBar();
      }
      const err = new Error(data.message || data.detail || `Erreur HTTP ${resp.status}`);
      err.status = resp.status;
      err.data = data;
      throw err;
    }
    return data;
  }

  const state = {
    status: null,
    overview: null,
    tab: 'decision_makers', // decision_makers | companies
    searchSerial: 0,
    contextEpoch: 1,
    hasSearched: false,
    loading: false,
    error: '',
    searchResult: null,
    lastCollection: null,
    recoveredOps: [],
    hasLegacyUnownedOps: false,
    selectedIds: new Set(),
    lists: [],
    connectors: [],
    loginPollTimer: null,
    collectionPollTimer: null,
    // 6-step wizard state
    wizStep: 1,
    wizFileName: '',
    wizFileB64: '',
    wizParsed: null,
    wizMapping: {},
    wizDestination: 'mixed',
    wizSourceCode: 'user_import_generic',
    wizListName: '',
    wizStrategy: 'fill_empty',
    wizPreview: null,
    wizPreviewHash: '',
    wizContextEpoch: 1,
    wizCommit: null,
    wizIdempotencyKey: '',
    wizCommitInterrupted: false,
    wizRepeatedHeaders: [],
    wizAckRepeatedHeaders: new Set(),
    wizLocalRows: [],
    wizExcludedRows: new Set(),
    wizRowSelectionLimited: false,
    wizTemplates: [],
    wizBatches: [],
  };

  const $ = id => document.getElementById(id);
  const activeSession = () => state.status?.session || state.status || {};
  const canModerate = () => {
    const sess = activeSession();
    return Boolean(sess.can_moderate || sess.global_role === 'catalog_moderator' || sess.global_role === 'catalog_admin');
  };

  let collectionPollSerial = 0;
  let collectionPollInFlight = false;
  let collectionPollState = 'idle'; // idle | polling | interrupted | limited
  let collectionPollError = '';
  let lastLiveAnnouncementSig = '';
  let siteAnalyzeBusy = false;

  function stopCollectionPoll() {
    ++collectionPollSerial;
    collectionPollInFlight = false;
    if (state.collectionPollTimer) {
      clearInterval(state.collectionPollTimer);
      state.collectionPollTimer = null;
    }
  }

  function invalidateWizardPreview() {
    ++previewSerial;
    state.wizPreview = null;
    state.wizPreviewHash = '';
    state.wizIdempotencyKey = '';
    state.wizCommitInterrupted = false;
    const chk = $('sc-wiz-confirm-chk');
    if (chk) chk.checked = false;
    const retry = $('sc-wiz-retry-notice');
    if (retry) { retry.hidden = true; retry.textContent = ''; }
  }

  function hasConfiguredFreeConnector() {
    return state.connectors.some(c => c.kind === 'free_search' && c.available);
  }

  const isPaidSource = c => ['paid', 'paid_search'].includes(c.kind) || c.requires_credits || c.is_paid;
  function pilotSource(code) {
    return ['auto', 'osm_overpass'].includes(code) && state.connectors.find(c =>
      c.code === 'osm_overpass' && c.available && c.required_filters?.includes('city'));
  }
  function updateSourceHint() {
    const sel = $('sc-source-mode');
    const modeSel = $('sc-search-mode');
    const hint = $('sc-source-hint');
    const modeHint = $('sc-mode-hint');
    const code = (modeSel?.value || sel?.value || 'internal');
    if (sel && [...sel.options].some(o => o.value === code)) {
      sel.value = code;
    }
    const pilot = pilotSource(code);
    if (pilot) {
      const message = T(
        'OpenStreetMap reçoit le pays, la ville et le secteur pour enrichir les établissements du catalogue partagé. Pays et ville requis. Laissez le champ Entreprise vide.',
        'OpenStreetMap receives country, city and industry to enrich businesses in the shared catalog. Country and city required. Leave Company blank.');
      if (hint) hint.textContent = message;
      if (modeHint) modeHint.textContent = message;
      return;
    }
    if (code === 'auto') {
      if (hint) hint.textContent = T('Compléter gratuitement : consulte le catalogue d’abord, puis les sources gratuites autorisées si des informations manquent (0 €).', 'Check the catalog first, then use approved free sources to fill gaps (€0).');
      if (modeHint) modeHint.textContent = T('Catalogue d’abord, puis sources gratuites · 0 €.', 'Catalog first, then free sources · €0.');
      return;
    }
    if (code === 'internal') {
      if (hint) hint.textContent = T('Consulte uniquement les fiches déjà validées du catalogue commun (0 € · 0 appel externe).', 'Only approved shared catalog records (€0 · No external calls).');
      if (modeHint) modeHint.textContent = T('Catalogue validé uniquement · 0 € · 0 appel externe.', 'Validated catalog only · €0 · No external calls.');
      return;
    }
    const conn = state.connectors.find(c => c.code === code);
    if (!conn) {
      if (hint) hint.textContent = T('Tarif inconnu — connecteur piloté côté serveur. Estimation requise avant lancement.', 'Unknown price. Request an estimate before starting.');
      if (modeHint) modeHint.textContent = T('Tarif inconnu — confirmation requise.', 'Unknown price. Confirmation required.');
      return;
    }
    if (!conn.available) {
      if (hint) hint.textContent = `${T('Source indisponible (non configurée)', 'Source unavailable (not configured)')} · ${conn.limitation_note || ''}`;
      if (modeHint) modeHint.textContent = T('Source indisponible (non configurée).', 'Unavailable source (not configured).');
      return;
    }
    if (isPaidSource(conn) && !conn.cost_label && !conn.estimated_cost) {
      if (hint) hint.textContent = `${conn.name} · ${T('Tarif inconnu — estimation et confirmation obligatoires.', 'Unknown price. Estimate and confirmation required.')}`;
      if (modeHint) modeHint.textContent = T('Tarif inconnu — estimation requise.', 'Unknown price. Estimate required.');
      return;
    } else if (state.tab === 'decision_makers' && !conn.provides_decision_makers) {
      if (hint) hint.textContent = `${T('Limite source', 'Source limit')} : ${conn.limitation_note || T('Fournit uniquement des établissements (aucun décideur).', 'Establishments only (no decision makers).')}`;
    } else {
      if (hint) hint.textContent = conn.limitation_note || T('Connecteur serveur configuré.', 'Server connector configured.');
    }
    if (modeHint) {
      const costTag = isPaidSource(conn) ? T(' · Coût affiché avant lancement', ' · Cost shown before starting') : '';
      modeHint.textContent = `${T('Source réglages', 'Selected source')} : ${conn.name}${costTag}`;
    }
  }

  function populateConnectorDropdown(selected) {
    const sel = $('sc-source-mode');
    const modeSel = $('sc-search-mode');
    if (!sel && !modeSel) return;
    const prev = selected || modeSel?.value || sel?.value || 'internal';
    const hasFree = hasConfiguredFreeConnector();
    const chosen = state.connectors.find(c => c.code === prev);
    const activeVal = (prev === 'auto' && !hasFree) ? 'internal' : prev;

    if (sel) {
      const opts = [];
      if (hasFree) {
        opts.push('<option value="auto">' + T('Compléter gratuitement (catalogue + sources gratuites autorisées)', 'Complete for free (approved sources)') + '</option>');
      }
      opts.push('<option value="internal">' + T('Catalogue uniquement (0 appel externe)', 'Catalog only (no external calls)') + '</option>');
      for (const c of state.connectors) {
        const isPaid = Boolean(isPaidSource(c));
        const suffix = c.available
          ? `${c.provides_decision_makers ? '' : T(' · établissements uniquement', ' · establishments only')}${isPaid ? T(' · option payante', ' · paid option') : ''}`
          : T(' — Indisponible', ' — Unavailable');
        opts.push(`<option value="${esc(c.code)}">${esc(c.name)}${esc(suffix)}</option>`);
      }
      sel.innerHTML = opts.join('');
      sel.value = [...sel.options].some(o => o.value === activeVal) ? activeVal : 'internal';
    }

    if (modeSel) {
      const modeOpts = ['<option value="internal">' + T('Catalogue uniquement', 'Catalog only') + '</option>'];
      if (hasFree) {
        modeOpts.push('<option value="auto">' + T('Compléter gratuitement', 'Complete for free') + '</option>');
      }
      if (activeVal !== 'internal' && activeVal !== 'auto' && chosen) {
        modeOpts.push(`<option value="${esc(activeVal)}">${T('Réglages :', 'Settings:')} ${esc(chosen.name)}</option>`);
      }
      modeSel.innerHTML = modeOpts.join('');
      modeSel.value = [...modeSel.options].some(o => o.value === activeVal) ? activeVal : 'internal';
    }
    updateSourceHint();
  }

  function setBanner(msg, tone = '') {
    const el = $('sc-banner');
    if (!el) return;
    el.className = 'sc-banner' + (tone ? ' ' + tone : '');
    el.textContent = msg || '';
  }

  const pinned = {role: [], city: [], industry: []};
  const termKey = s => s.normalize('NFD').replace(/\p{M}/gu, '').replace(/’/g, "'").toLowerCase().replace(/\s+/g, ' ');
  function termsFor(key) {
    const typed = ($('sc-f-' + key)?.value || '').split(';').map(s => s.trim()).filter(Boolean);
    const seen = new Set();
    return [...pinned[key], ...typed].filter(term => {
      const id = termKey(term);
      if (seen.has(id)) return false;
      seen.add(id);
      return true;
    });
  }
  function currentCriteria() {
    const raw = {
      role: state.tab === 'decision_makers' ? termsFor('role').join('; ') : '',
      country: ($('sc-f-country')?.value || '').trim(),
      city: termsFor('city').join('; '),
      industry: termsFor('industry').join('; '),
      query: ($('sc-f-query')?.value || '').trim(),
    };
    const out = {};
    for (const [k, v] of Object.entries(raw)) {
      if (v) out[k] = v;
    }
    return out;
  }

  function hasEffectiveCriteria() {
    const c = currentCriteria();
    let error = '';
    for (const k of Object.keys(pinned)) {
      const input = $('sc-f-' + k);
      if (!input) continue;
      let message = '';
      if ((c[k]?.length || 0) > 256) {
        message = T('Limitez ce filtre à 256 caractères.', 'Limit this filter to 256 characters.');
      } else if (c[k] && termsFor(k).some(t => !/[\p{L}\p{N}]/u.test(t))) {
        message = T('Chaque valeur doit contenir une lettre ou un chiffre.', 'Include a letter or number in each value.');
      }
      input.setCustomValidity(message);
      input.setAttribute('aria-invalid', String(Boolean(message)));
      if (message && !error) error = input.labels[0].textContent + ' · ' + message;
    }
    const hint = $('sc-filter-error');
    if (hint) {
      hint.hidden = !error;
      hint.textContent = error;
    }
    return !error && Object.values(c).some(v => v && !/^[\s*%?._\-/\\]+$/.test(v));
  }

  function renderChips() {
    const wrap = $('sc-active-chips');
    if (!wrap) return;
    const labels = {
      role: T('Fonction', 'Role'),
      country: T('Pays', 'Country'),
      city: T('Ville', 'City'),
      industry: T('Secteur', 'Industry'),
      query: T('Entreprise / mot-clé', 'Company / keyword'),
    };
    const crit = currentCriteria();
    const extra = [crit.city, crit.industry].filter(Boolean).length;
    const moreSum = $('sc-more')?.querySelector('summary');
    if (moreSum) moreSum.textContent = T('Ville et secteur', 'City and industry') + (extra ? ' (' + extra + ')' : '');
    const chipHtml = [];
    for (const [k, v] of Object.entries(crit)) {
      if (['role', 'city', 'industry'].includes(k)) {
        const parts = String(v).split(';').map(s => s.trim()).filter(Boolean);
        parts.forEach((term, idx) => {
          chipHtml.push(
            `<span class="sc-chip">${esc(labels[k] || k)} : ${esc(term)}`
            + `<button type="button" data-clear-filter="${esc(k)}" data-clear-idx="${idx}" aria-label="${T('Retirer', 'Remove')} ${esc(labels[k] || k)} ${esc(term)}">×</button></span>`
          );
        });
      } else {
        chipHtml.push(
          `<span class="sc-chip">${esc(labels[k] || k)} : ${esc(k === 'country' ? ($('sc-f-country')?.selectedOptions[0]?.textContent || countryName(v)) : v)}`
          + `<button type="button" data-clear-filter="${esc(k)}" aria-label="${T('Retirer', 'Remove')} ${esc(labels[k] || k)}">×</button></span>`
        );
      }
    }
    wrap.innerHTML = chipHtml.join('');
    $('sc-f-role').disabled = state.tab !== 'decision_makers';

    const btn = $('sc-search-btn');
    if (btn) {
      const sess = activeSession();
      const canRun = Boolean(state.status?.authenticated && sess.active_team_id && hasEffectiveCriteria() && !state.loading);
      btn.disabled = !canRun;
    }
    const titleEl = $('sc-results-title');
    if (titleEl && !state.hasSearched) {
      titleEl.textContent = state.tab === 'decision_makers' ? T('Décideurs', 'Decision makers') : T('Entreprises', 'Companies');
    }
  }

  function resetSearchView(clearRemote = false, reason = '') {
    stopCollectionPoll();
    collectionPollState = 'idle';
    collectionPollError = '';
    state.matchingCompaniesCount = 0;
    state.searchSerial++;
    state.loading = false;
    state.lastCollection = null;
    renderCollectionSummary();
    state.hasSearched = false;
    state.searchResult = null;
    state.error = '';
    state.selectedIds.clear();
    clearQualityDialogs(reason);
    if (clearRemote && state.status?.enabled) {
      req('/api/shared-catalog/clear-search', postJson({})).then(r => {
        if (r && r.context_epoch) state.contextEpoch = r.context_epoch;
      }).catch(() => {});
    }
    renderResults();
  }

  function getConnectionStateKind(st) {
    if (!st || !st.enabled || st.state_kind === 'server_absent') return 'server_absent';
    if (st.state_kind === 'forbidden' || st.reason === 'forbidden' || st.http_status === 403 || st.status_code === 403) return 'forbidden';
    if (st.state_kind === 'service_down' || st.error) return 'service_down';
    if (st.authenticated) return 'authenticated';
    return 'session_expired';
  }

  function renderSettingsConnectionState() {
    const card = $('sc-settings-conn-state');
    const pill = $('sc-settings-conn-pill');
    const desc = $('sc-settings-conn-desc');
    const acts = $('sc-settings-conn-actions');
    if (!card || !pill || !desc || !acts) return;
    const st = state.status;
    const kind = getConnectionStateKind(st);
    card.className = 'settings-conn-card';
    acts.replaceChildren();
    const mkBtn = (label, cls, onClick) => {
      const b = document.createElement('button');
      b.type = 'button';
      b.className = 'btn btn-sm ' + cls;
      b.textContent = label;
      b.onclick = onClick;
      return b;
    };
    if (kind === 'server_absent') {
      pill.className = 'sc-pill-status';
      pill.innerHTML = `<span class="sc-dot"></span>${esc(T('Serveur non configuré', 'Server not configured'))}`;
      desc.textContent = T(
        'Aucun serveur catalogue configuré. La base privée locale fonctionne hors connexion, sans aucune connexion automatique.',
        'No catalog server configured. The local private base works offline with no automatic connection.'
      );
      acts.appendChild(mkBtn(T('Configurer l’adresse', 'Configure address'), 'btn-secondary', () => $('sc-cfg-url')?.focus()));
    } else if (kind === 'authenticated') {
      const sess = activeSession();
      const teamObj = (sess.teams || []).find(t => t.team_id === sess.active_team_id);
      const teamTxt = teamObj ? (teamObj.team_name || teamObj.team_id) : (sess.active_team_id || T('Aucune équipe active', 'No active team'));
      const roleTxt = canModerate()
        ? T('Modérateur catalogue', 'Catalog moderator')
        : roleLabelFr(sess.active_team_role);
      card.classList.add('is-ok');
      pill.className = 'sc-pill-status ok';
      pill.innerHTML = `<span class="sc-dot"></span>${esc(T('Compte connecté', 'Account connected'))}`;
      desc.textContent = `${sess.email || sess.display_name || T('Compte connecté', 'Connected account')} · ${T('Équipe', 'Team')} : ${teamTxt} · ${roleTxt}`;
      acts.appendChild(mkBtn(T('Ouvrir Prospection', 'Open Prospection'), 'btn-primary', () => {
        if (typeof goTab === 'function') goTab('directory');
        chooseScope(true);
      }));
      if (resumeImportAfterConnect && sess.active_team_id) {
        acts.appendChild(mkBtn(T('Reprendre l’import', 'Resume import'), 'btn-secondary', () => {
          resumeImportAfterConnect = false;
          openImportWizard();
        }));
      }
    } else if (kind === 'forbidden') {
      card.classList.add('is-bad');
      pill.className = 'sc-pill-status bad';
      pill.innerHTML = `<span class="sc-dot"></span>${esc(T('Accès refusé (403)', 'Access denied (403)'))}`;
      desc.textContent = st?.message || st?.error || T(
        'Votre compte est identifié mais ne dispose pas des droits requis pour cet espace ou cette équipe.',
        'Your account is recognized but lacks the required permissions for this workspace or team.'
      );
      acts.appendChild(mkBtn(T('Vérifier mon accès', 'Check access'), 'btn-secondary', () => refreshStatusAndOverview()));
    } else if (kind === 'service_down') {
      card.classList.add('is-bad');
      pill.className = 'sc-pill-status bad';
      pill.innerHTML = `<span class="sc-dot"></span>${esc(T('Service indisponible / hors ligne', 'Service unavailable / offline'))}`;
      desc.textContent = st?.error || T(
        'Le serveur catalogue est momentanément injoignable. Aucune opération automatique n’est lancée.',
        'The catalog server is temporarily unreachable. No automatic operation is running.'
      );
      acts.appendChild(mkBtn(T('Réessayer', 'Retry'), 'btn-secondary', () => refreshStatusAndOverview()));
    } else {
      card.classList.add('is-warn');
      pill.className = 'sc-pill-status warn';
      pill.innerHTML = `<span class="sc-dot"></span>${esc(T('Session expirée ou non connectée', 'Session expired or signed out'))}`;
      desc.textContent = T(
        'Connectez-vous manuellement avec votre compte individuel pour accéder au catalogue partagé.',
        'Sign in manually with your individual account to access the shared catalog.'
      );
      acts.appendChild(mkBtn(T('Se connecter', 'Sign in'), 'btn-primary', () => {
        if (typeof goTab === 'function') goTab('directory');
        chooseScope(true);
        $('sc-login-btn')?.focus();
      }));
    }
  }

  function renderConnectionBar() {
    const pill = $('sc-conn-pill');
    const userMeta = $('sc-user-meta');
    const teamSel = $('sc-team-select');
    const loginBtn = $('sc-login-btn');
    const logoutBtn = $('sc-logout-btn');
    const st = state.status;
    renderSettingsConnectionState();

    if (!pill) return;
    teamSel.removeAttribute('title');
    const kind = getConnectionStateKind(st);
    if (kind === 'server_absent') {
      pill.className = 'sc-pill-status';
      pill.innerHTML = `<span class="sc-dot"></span>${esc(T('Serveur non configuré', 'Server not configured'))}`;
      userMeta.textContent = T(
        'Aucun serveur catalogue configuré sur ce poste (base privée locale utilisable sans réseau).',
        'No catalog server configured on this PC (local private base works offline).'
      );
      teamSel.hidden = true;
      loginBtn.hidden = true;
      logoutBtn.hidden = true;
      renderChips();
      return;
    }

    if (kind === 'authenticated') {
      const sess = activeSession();
      pill.className = 'sc-pill-status ok';
      pill.innerHTML = `<span class="sc-dot"></span>${esc(T('Connecté', 'Connected'))}`;
      const roleLabel = canModerate()
        ? T('Modérateur catalogue', 'Catalog moderator')
        : (sess.active_team_role === 'team_admin' ? T('Administrateur d’équipe', 'Team admin') : T('Membre', 'Member'));
      userMeta.textContent = `${sess.email || sess.display_name || T('Compte connecté', 'Connected account')} · ${roleLabel}`;
      const teams = Array.isArray(sess.teams) ? sess.teams : [];
      teamSel.hidden = false;
      teamSel.innerHTML = teams.map(t => (
        `<option value="${esc(t.team_id)}" ${t.team_id === sess.active_team_id ? 'selected' : ''}>`
        + `${esc(t.team_name || t.team_id)}</option>`
      )).join('');
      if (!sess.active_team_id && teams.length) {
        teamSel.insertAdjacentHTML('afterbegin', `<option value="" selected>${esc(T('Choisir une équipe…', 'Choose a team…'))}</option>`);
      }
      teamSel.title = teamSel.selectedOptions[0]?.textContent || '';
      loginBtn.hidden = true;
      logoutBtn.hidden = false;
    } else if (kind === 'forbidden') {
      pill.className = 'sc-pill-status bad';
      pill.innerHTML = `<span class="sc-dot"></span>${esc(T('Accès refusé (403)', 'Access denied (403)'))}`;
      userMeta.textContent = st?.message || st?.error || T(
        'Droits insuffisants pour accéder à ce catalogue ou à cette équipe.',
        'Insufficient permissions to access this catalog or team.'
      );
      teamSel.hidden = true;
      loginBtn.hidden = false;
      logoutBtn.hidden = true;
    } else if (kind === 'service_down') {
      pill.className = 'sc-pill-status bad';
      pill.innerHTML = `<span class="sc-dot"></span>${esc(T('Service indisponible', 'Service unavailable'))}`;
      userMeta.textContent = st?.error || T(
        'Le serveur catalogue est momentanément injoignable.',
        'The catalog server is temporarily unreachable.'
      );
      teamSel.hidden = true;
      loginBtn.hidden = true;
      logoutBtn.hidden = true;
    } else {
      pill.className = 'sc-pill-status warn';
      pill.innerHTML = `<span class="sc-dot"></span>${esc(T('Session expirée ou déconnectée', 'Session expired or signed out'))}`;
      userMeta.textContent = T(
        'Connectez-vous avec votre compte individuel pour accéder au catalogue partagé.',
        'Sign in with your individual account to access the shared catalog.'
      );
      teamSel.hidden = true;
      loginBtn.hidden = false;
      logoutBtn.hidden = true;
    }
    renderChips();
  }

  function renderOverview() {
    const box = $('sc-kpis');
    if (!box) return;
    const ov = state.overview;
    if (!ov) {
      box.innerHTML = '';
      return;
    }
    const metric = (n, one, many) => [n, Number(n) === 1 ? one : many];
    box.innerHTML = [
      metric(ov.shared_decision_makers, T('Décideur', 'Decision maker'), T('Décideurs', 'Decision makers')),
      metric(ov.shared_companies, T('Entreprise', 'Company'), T('Entreprises', 'Companies')),
      metric(ov.open_conflicts, T('Conflit à examiner', 'Conflict to review'), T('Conflits à examiner', 'Conflicts to review')),
      metric(ov.team_import_batches, T('Lot importé (équipe)', 'Team import'), T('Lots importés (équipe)', 'Team imports')),
      metric(ov.team_collection_jobs, T('Collecte lancée', 'Collection started'), T('Collectes lancées', 'Collections started')),
    ].map(([n, label]) => `<div class="sc-kpi"><strong>${fmtNum(n)}</strong><span>${esc(label)}</span></div>`).join('');
  }

  function renderRecoveryBanner() {
    const el = $('sc-recovery-banner');
    if (!el) return;
    const ops = Array.isArray(state.recoveredOps) ? state.recoveredOps : [];
    if (!ops.length) {
      el.innerHTML = '';
      el.hidden = true;
      return;
    }
    const confirmedCnt = ops.filter(o => o.status === 'completed').length;
    const runningCnt = ops.filter(o => o.status === 'running' || o.status === 'paused').length;
    const unrecCnt = ops.filter(o => o.status === 'not_received').length;
    const errCnt = ops.filter(o => o.status === 'failed' || o.status === 'error').length;
    const previewOps = ops.slice(0, 5);
    const itemsHtml = previewOps.map(op => {
      const kindLabel = op.kind === 'import' ? 'Import' : 'Collecte';
      let badge = `<span class="sc-badge">${esc(op.status)}</span>`;
      if (op.status === 'completed') badge = '<span class="sc-badge good">Confirmé côté serveur</span>';
      else if (op.status === 'running' || op.status === 'paused') badge = '<span class="sc-badge accent">En cours côté serveur</span>';
      else if (op.status === 'failed' || op.status === 'error') badge = '<span class="sc-badge bad">En erreur</span>';
      else if (op.status === 'not_received') badge = '<span class="sc-badge warn">Non reçu par le serveur</span>';
      const c = op.counters || {};
      const stats = op.found_on_server
        ? (op.kind === 'import'
          ? `Créées : ${fmtNum(c.created)} · Complétées : ${fmtNum(c.enriched)} · Erreurs : ${fmtNum(c.errors)}`
          : `Pages : ${fmtNum(op.last_completed_page)}/${fmtNum(op.total_pages)} · Créés : ${fmtNum(c.created)} · Enrichis : ${fmtNum(c.enriched)}`)
        : 'Aucune écriture enregistrée côté serveur.';
      const errTxt = op.error_message ? ` — ${esc(op.error_message)}` : '';
      return `<div style="margin-top:4px">${kindLabel} (${esc(sourceLabelFr(op.source_code))}) · ${badge} · ${stats}${errTxt}</div>`;
    }).join('');
    const extraHtml = ops.length > 5
      ? `<details style="margin-top:6px"><summary style="cursor:pointer;font-size:var(--fs-caption)">Voir le détail de toutes les opérations (${fmtNum(ops.length)} au total : ${fmtNum(confirmedCnt)} confirmée(s), ${fmtNum(runningCnt)} en cours, ${fmtNum(unrecCnt)} non reçue(s), ${fmtNum(errCnt)} en erreur)</summary>${itemsHtml}</details>`
      : itemsHtml;
    el.hidden = false;
    el.className = 'sc-banner';
    el.innerHTML = `<div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap">`
      + `<strong>Reprise vérifiée après redémarrage (${fmtNum(ops.length)} opération(s))</strong>`
      + `<button type="button" class="btn btn-ghost btn-sm" id="sc-dismiss-recovery">Masquer</button></div>`
      + extraHtml;
    const dismissBtn = $('sc-dismiss-recovery');
    if (dismissBtn) {
      dismissBtn.onclick = () => {
        state.recoveredOps = [];
        renderRecoveryBanner();
      };
    }
  }

  function isRateLimitDecision(job) {
    if (!job) return false;
    if (job.decision === 'rate_limited') return true;
    const txt = `${job.decision_reason || ''} ${job.error_message || ''} ${job.source_limitation || ''}`;
    return /plafond|quota|limite|24\s*h|24\s*heures|429|rate.?limit/i.test(txt);
  }

  function classifyCollectionJob(job) {
    const status = String(job?.status || '').toLowerCase();
    const decision = String(job?.decision || '').toLowerCase();
    const src = String(job?.source_code || '').toLowerCase();

    if (decision === 'unavailable') {
      if (isRateLimitDecision(job)) {
        return {
          key: 'rate_limited',
          tone: 'warn',
          badge: T('Catalogue uniquement', 'Catalog only'),
          plain: T(
            'Plafond atteint : résultats internes affichés sans nouvel appel externe.',
            'Limit reached: internal catalog results shown with no new external call.'
          ),
        };
      }
      return {
        key: 'unavailable',
        tone: 'warn',
        badge: T('Catalogue uniquement', 'Catalog only'),
        plain: T(
          'Source externe indisponible : résultats internes affichés sans nouvel appel.',
          'External source unavailable: internal catalog results shown with no new call.'
        ),
      };
    }
    if (decision === 'skipped_sufficient') {
      return {
        key: 'skipped_sufficient',
        tone: 'good',
        badge: T('Catalogue suffisant', 'Catalog sufficient'),
        plain: T(
          'Le catalogue couvre déjà ces critères. Aucun nouvel appel externe.',
          'The catalog already covers these criteria. No new external call.'
        ),
      };
    }
    if (job?.mutualized === true || decision === 'mutualized') {
      return {
        key: 'mutualized',
        tone: 'good',
        badge: T('Recherche récente réutilisée', 'Recent search reused'),
        plain: T(
          'Une recherche récente couvre déjà ces critères. Aucun nouvel appel à la source.',
          'A recent search already covers these criteria. No new call to the source.'
        ),
      };
    }
    if (status === 'running') {
      return {
        key: 'running',
        tone: 'accent',
        badge: T('Collecte en cours', 'Collection in progress'),
        plain: T(
          'Une collecte serveur gratuite complète les résultats. Les fiches déjà connues restent consultables.',
          'A free server collection is enriching results. Known records stay readable.'
        ),
      };
    }
    if (status === 'paused') {
      return {
        key: 'paused',
        tone: 'warn',
        badge: T('En attente serveur', 'Waiting on server'),
        plain: T(
          'La collecte serveur attend une reprise. Aucune nouvelle collecte n’est lancée depuis votre poste.',
          'The server collection is waiting to resume. No new collection is started from your PC.'
        ),
      };
    }
    if (status === 'failed' || status === 'error') {
      return {
        key: 'failed',
        tone: 'bad',
        badge: T('Collecte interrompue', 'Collection interrupted'),
        plain: T(
          'La collecte n’a pas abouti. Les résultats déjà disponibles sont conservés.',
          'The collection did not complete. Available results are preserved.'
        ),
      };
    }
    if (job?.partial_response === true || status === 'partial') {
      return {
        key: 'partial',
        tone: 'warn',
        badge: T('Collecte partielle', 'Partial collection'),
        plain: T(
          'Résultat partiel (non exhaustif) : certains éléments n’ont pas pu être récupérés.',
          'Partial (non-exhaustive) result: some items could not be retrieved.'
        ),
      };
    }
    if (src === 'internal' && decision !== 'launched') {
      return {
        key: 'internal',
        tone: '',
        badge: T('Catalogue interne', 'Internal catalog'),
        plain: T(
          'Consultation du catalogue validé uniquement, sans appel externe.',
          'Validated internal catalog only, no external call.'
        ),
      };
    }
    if (status === 'completed') {
      return {
        key: 'completed',
        tone: 'good',
        badge: T('Collecte terminée', 'Collection completed'),
        plain: T(
          'Ces chiffres concernent les fiches traitées avant application de vos filtres.',
          'These figures cover the records processed before your filters were applied.'
        ),
      };
    }
    return {
      key: `unknown:${status}`,
      tone: 'warn',
      badge: status || T('Statut inconnu', 'Unknown status'),
      plain: T('État renvoyé par le serveur sans confirmation de fin.', 'Server status returned without completion confirmation.'),
    };
  }

  function announceCollectionStateOnce(sig, message) {
    const live = $('sc-collection-live');
    if (!live || sig === lastLiveAnnouncementSig) return;
    lastLiveAnnouncementSig = sig;
    live.textContent = message;
  }

  function renderCollectionSummary() {
    const el = $('sc-collection-summary');
    if (!el) return;
    const job = state.lastCollection;
    if (!job) {
      el.innerHTML = '';
      el.hidden = true;
      lastLiveAnnouncementSig = '';
      return;
    }
    const prevDetails = el.querySelector('details.sc-col-details');
    const keepDetailsOpen = Boolean(prevDetails && prevDetails.open);

    const c = job.counters || {};
    const cls = classifyCollectionJob(job);
    const stBadge = `<span class="sc-badge ${cls.tone}">${esc(cls.badge)}</span>`;
    const srcName = job.source_code ? sourceLabelHonest(job.source_code, '') : T('Source non renseignée', 'Source not provided');

    const visibleTotal = state.searchResult && typeof state.searchResult.total === 'number'
      ? state.searchResult.total
      : null;
    const visibleLabel = visibleTotal !== null
      ? `<span>${esc(T('Résultats visibles (filtrés)', 'Visible results (filtered)'))} : <b>${fmtOptNum(visibleTotal)}</b></span>`
      : '';

    const metricsHtml = `<div class="sc-col-metrics">`
      + visibleLabel
      + `<span>${esc(T('Apports de la collecte', 'Collection changes'))} — `
      + `${esc(T('Créées', 'Created'))} : <b>${fmtOptNum(c.created)}</b> · `
      + `${esc(T('Complétées', 'Enriched'))} : <b>${fmtOptNum(c.enriched)}</b> · `
      + `${esc(T('Confirmées', 'Confirmed'))} : <b>${fmtOptNum(c.confirmed)}</b> · `
      + `${esc(T('Conflits', 'Conflicts'))} : <b>${fmtOptNum(c.conflicts)}</b></span>`
      + `</div>`;

    const pollNotice = collectionPollState === 'limited'
      ? `<div class="sc-col-actions"><span>${esc(T('Suivi automatique arrivé à sa limite. Les résultats affichés sont conservés ; ni réussite ni abandon ne sont annoncés.', 'Automatic tracking reached its limit. Displayed results are kept; neither success nor failure is assumed.'))}</span>`
        + (job.job_id ? `<button type="button" class="btn btn-secondary btn-sm" id="sc-poll-refresh-btn">${esc(T('Actualiser le suivi', 'Refresh status'))}</button>` : '')
        + `</div>`
      : collectionPollState === 'interrupted'
        ? `<div class="sc-col-actions"><span>${esc(T('Suivi interrompu (connexion perdue). Les résultats affichés sont conservés ; la collecte peut encore avancer côté serveur.', 'Tracking interrupted (connection lost). Displayed results are kept; the collection may still progress on the server.'))}</span>`
          + (job.job_id ? `<button type="button" class="btn btn-secondary btn-sm" id="sc-poll-refresh-btn">${esc(T('Actualiser le suivi', 'Refresh status'))}</button>` : '')
          + `</div>`
        : '';

    const limText = String(job.source_limitation || '');
    const companyOnlyLim = /établissement|aucun décideur|no decision|companies only/i.test(limText);
    const discCompCount = typeof job.discovered_companies_count === 'number' ? job.discovered_companies_count : null;
    const showCompJump = state.tab === 'decision_makers' && ((discCompCount !== null && discCompCount > 0) || companyOnlyLim);
    const compJumpHtml = showCompJump
      ? `<div class="sc-col-actions">`
        + `<span>${discCompCount !== null && discCompCount > 0
            ? esc(discCompCount === 1
              ? T('La source a identifié une entreprise. Consultez sa fiche pour voir les coordonnées disponibles.', 'The source found one company. Open its record to see available contact details.')
              : T(`La source a identifié ${fmtNum(discCompCount)} entreprises. Consultez leurs fiches pour voir les coordonnées disponibles.`, `The source found ${fmtNum(discCompCount)} companies. Open their records to see available contact details.`))
            : esc(T('Cette source renseigne des établissements, pas des décideurs nominatifs.', 'This source provides establishments, not named decision-makers.'))}</span>`
        + `<button type="button" class="btn btn-secondary btn-sm" id="sc-jump-companies-btn">${esc(T('Voir les entreprises', 'View companies'))}</button>`
        + `</div>`
      : '';

    const decHtml = job.decision_reason
      ? `<div><strong>${esc(T('Décision serveur', 'Server decision'))} :</strong> ${esc(job.decision_reason)}</div>`
      : '';
    const limHtml = job.source_limitation
      ? `<div><span class="sc-badge warn">${esc(T('Limite source', 'Source limitation'))}</span> ${esc(job.source_limitation)}</div>`
      : '';
    const covHtml = job.coverage_note
      ? `<div><span class="sc-badge">${esc(T('Couverture', 'Coverage'))}</span> ${esc(job.coverage_note)}</div>`
      : '';
    const errHtml = job.error_message && job.status !== 'completed'
      ? `<div><span class="sc-badge bad">${esc(job.error_message)}</span></div>`
      : '';
    const replayDiag = job.replayed
      ? `<div><span class="sc-badge">${esc(T('Diagnostic', 'Diagnostic'))}</span> ${esc(T('Rejeu idempotent (même clé d’opération)', 'Idempotent replay (same operation key)'))}</div>`
      : '';

    const siteDecs = Array.isArray(c.site_decisions) ? c.site_decisions : [];
    const siteChanges = Array.isArray(c.site_changes) ? c.site_changes : [];
    let siteDetailsHtml = '';
    if (siteDecs.length || siteChanges.length) {
      const decList = siteDecs.map(d => (
        `<div><span class="sc-badge ${d.mutualized ? 'good' : (d.status === 'ok' || d.status === 'cache_hit' ? 'accent' : 'warn')}" data-no-i18n>${esc(d.domain)}</span> ${esc(d.reason || d.decision)}</div>`
      )).join('');
      const chList = siteChanges.slice(0, 12).map(ch => {
        const modTxt = fmtDateHonest(ch.published_at) ? `${T('Modifié source', 'Source modified')} : ${fmtDateHonest(ch.published_at)}` : T('Source non datée', 'Source undated');
        const obsTxt = fmtDateHonest(ch.observed_at) ? `${T('Observation', 'Observed')} : ${fmtDateHonest(ch.observed_at)}` : '';
        const origTxt = ch.original_value && ch.original_value !== ch.after ? ` · ${T('Valeur d’origine', 'Original value')} : ${ch.original_value}` : '';
        return `<div class="sc-proof-item">
          <div><b>${esc(ch.field_label || fieldLabelFr(ch.field_name))}</b> · <span class="sc-badge">${esc(changeStatusLabel(ch.status))}</span></div>
          <div><span data-no-i18n>${esc(ch.before || '—')}</span> → <strong data-no-i18n>${esc(ch.after || '—')}</strong>${origTxt ? `<span data-no-i18n>${esc(origTxt)}</span>` : ''}</div>
          <div class="sc-proof-meta">${ch.evidence_url ? `<span>${renderSafeUrl(ch.evidence_url)}</span>` : ''}<span>${esc(modTxt)}</span>${obsTxt ? `<span>${esc(obsTxt)}</span>` : ''}</div>
        </div>`;
      }).join('');
      siteDetailsHtml = `<div class="sc-diff-list">${decList}${chList}</div>`;
    }

    el.hidden = false;
    el.innerHTML = `<div class="sc-col-head">`
      + `<div class="sc-col-status"><strong>${esc(T('Bilan', 'Summary'))}</strong> ${stBadge} <span class="sc-badge">${esc(srcName)}</span></div>`
      + `</div>`
      + `<p class="sc-col-plain">${esc(cls.plain)}</p>`
      + metricsHtml
      + pollNotice
      + compJumpHtml
      + `<details class="sc-col-details"${keepDetailsOpen ? ' open' : ''}>`
      + `<summary>${esc(T('Détails, sources et limites', 'Details, sources and limits'))}`
      + (job.total_pages > 1 ? ` (${fmtOptNum(job.last_completed_page)}/${fmtOptNum(job.total_pages)} pages)` : '')
      + '</summary>'
      + `<div class="sc-col-details-body">`
      + `<div>${esc(T('Appels fournisseur', 'Provider calls'))} : <b>${fmtOptNum(job.provider_calls_made)}</b> · `
      + `${esc(T('Inchangées', 'Unchanged'))} : <b>${fmtOptNum(c.unchanged)}</b> · `
      + `${esc(T('Protégées', 'Protected'))} : <b>${fmtOptNum(c.human_locked)}</b> · `
      + `${esc(T('Doublons', 'Duplicates'))} : <b>${fmtOptNum(c.duplicates)}</b> · `
      + `${esc(T('Exclusions', 'Excluded'))} : <b>${fmtOptNum(c.excluded)}</b></div>`
      + decHtml + replayDiag + limHtml + covHtml + siteDetailsHtml + errHtml
      + `</div></details>`;

    if ($('sc-jump-companies-btn')) {
      $('sc-jump-companies-btn').onclick = () => switchToCompaniesWithSameFilters();
    }
    if ($('sc-poll-refresh-btn')) {
      $('sc-poll-refresh-btn').onclick = () => refreshCollectionPollOnce(job.job_id);
    }

    const sig = `${job.job_id || ''}|${cls.key}|${collectionPollState}`;
    announceCollectionStateOnce(sig, `${cls.badge}. ${cls.plain}`);
  }

  function switchToCompaniesWithSameFilters() {
    resetSearchView();
    state.tab = 'companies';
    document.querySelectorAll('#sc-workspace .sc-tab').forEach(b => {
      b.setAttribute('aria-selected', String(b.dataset.scTab === 'companies'));
    });
    const roleWrap = $('sc-f-role-wrap');
    if (roleWrap) roleWrap.hidden = true;
    const geoLbl = $('sc-geo-label');
    if (geoLbl) geoLbl.textContent = T('Pays de l’établissement', 'Establishment country');
    renderChips();
    updateSourceHint();
    // Strictly internal catalog lookup (zero new external collection).
    runSearch(1, false, true);
  }

  async function refreshCollectionPollOnce(jobId) {
    if (!jobId || collectionPollInFlight) return;
    if (!state.status?.authenticated || !activeSession().active_team_id) return;
    const epochAtStart = state.contextEpoch;
    const teamAtStart = activeSession().active_team_id;
    const serial = state.searchSerial;
    const myPollSerial = ++collectionPollSerial;
    collectionPollInFlight = true;
    const btn = $('sc-poll-refresh-btn');
    if (btn) btn.disabled = true;
    try {
      // Strictly read-only status check: NEVER restarts a collection!
      const updated = await req('/api/shared-catalog/collections/' + encodeURIComponent(jobId));
      if (myPollSerial !== collectionPollSerial) return;
      if (epochAtStart !== state.contextEpoch || teamAtStart !== activeSession().active_team_id || serial !== state.searchSerial) return;
      collectionPollState = (updated.status === 'running' || updated.status === 'paused') ? 'polling' : 'idle';
      collectionPollError = '';
      state.lastCollection = updated;
      renderCollectionSummary();
      if (updated.status === 'completed' || updated.status === 'failed' || updated.status === 'error') {
        stopCollectionPoll();
        await refreshStatusAndOverview();
        if (updated.status === 'completed' && serial === state.searchSerial && epochAtStart === state.contextEpoch && teamAtStart === activeSession().active_team_id) {
          const curPage = state.searchResult?.page || 1;
          await runSearch(curPage, curPage > 1, true);
        }
      } else {
        startCollectionPollIfNeeded(updated, epochAtStart);
      }
    } catch (e) {
      if (myPollSerial !== collectionPollSerial) return;
      collectionPollState = 'interrupted';
      collectionPollError = e.message || '';
      renderCollectionSummary();
    } finally {
      if (myPollSerial === collectionPollSerial) collectionPollInFlight = false;
    }
  }

  function startCollectionPollIfNeeded(job, epochAtStart) {
    stopCollectionPoll();
    collectionPollState = 'idle';
    collectionPollError = '';
    if (!job || !job.job_id || (job.status !== 'running' && job.status !== 'paused')) return;
    if (!document.querySelector('#directory.active')) return;
    const teamAtStart = activeSession().active_team_id || '';
    const serial = state.searchSerial;
    const myPollSerial = collectionPollSerial;
    const maxTicks = Math.max(1, Number(window.__scPollConfig?.maxTicks || 30));
    const intervalMs = Math.max(25, Number(window.__scPollConfig?.intervalMs || 800));
    let ticks = 0;
    collectionPollState = 'polling';
    const timer = state.collectionPollTimer = setInterval(async () => {
      if (collectionPollInFlight || timer !== state.collectionPollTimer || myPollSerial !== collectionPollSerial) return;
      if (epochAtStart !== state.contextEpoch || teamAtStart !== (activeSession().active_team_id || '') || serial !== state.searchSerial || !document.querySelector('#directory.active')) {
        stopCollectionPoll();
        return;
      }
      ticks++;
      if (ticks > maxTicks) {
        stopCollectionPoll();
        collectionPollState = 'limited';
        renderCollectionSummary();
        return;
      }
      collectionPollInFlight = true;
      try {
        // Read-only poll: NEVER triggers a new external collection!
        const updated = await req('/api/shared-catalog/collections/' + encodeURIComponent(job.job_id));
        if (timer !== state.collectionPollTimer || myPollSerial !== collectionPollSerial) return;
        if (epochAtStart !== state.contextEpoch || teamAtStart !== (activeSession().active_team_id || '') || serial !== state.searchSerial) {
          stopCollectionPoll();
          return;
        }
        state.lastCollection = updated;
        if (updated.status === 'completed' || updated.status === 'failed' || updated.status === 'error') {
          collectionPollState = 'idle';
          stopCollectionPoll();
          renderCollectionSummary();
          await refreshStatusAndOverview();
          if (updated.status === 'completed' && serial === state.searchSerial && epochAtStart === state.contextEpoch && teamAtStart === (activeSession().active_team_id || '')) {
            const curPage = state.searchResult?.page || 1;
            await runSearch(curPage, curPage > 1, true);
          }
        } else {
          renderCollectionSummary();
        }
      } catch (e) {
        if (timer === state.collectionPollTimer && myPollSerial === collectionPollSerial) {
          stopCollectionPoll();
          collectionPollState = 'interrupted';
          collectionPollError = e.message || '';
          renderCollectionSummary();
        }
      } finally {
        if (myPollSerial === collectionPollSerial) collectionPollInFlight = false;
      }
    }, intervalMs);
  }

  function renderResults() {
    const container = $('sc-results-area');
    const selBar = $('sc-selection-bar');
    const pagBar = $('sc-pagination-bar');
    const titleEl = $('sc-results-title');
    if (!container) return;

    if (state.loading) {
      if (titleEl) titleEl.textContent = 'Recherche en cours…';
      container.innerHTML = '<div class="sc-empty-box"><strong>Recherche en cours…</strong><p>Consultation du catalogue partagé en toute sécurité.</p></div>';
      if (selBar) selBar.hidden = true;
      if (pagBar) pagBar.hidden = true;
      return;
    }

    // Distinct handling of the 5 connection/error/offline/unauthenticated/empty states
    const connKind = getConnectionStateKind(state.status);
    if (state.status && connKind === 'server_absent' && !state.hasSearched) {
      if (titleEl) titleEl.textContent = state.tab === 'decision_makers' ? T('Décideurs', 'Decision makers') : T('Entreprises', 'Companies');
      container.innerHTML = `<div class="sc-empty-box"><strong>${esc(T('Aucun serveur catalogue partagé configuré', 'No shared catalog server configured'))}</strong>`
        + `<p>${esc(T('Configurez l’adresse du serveur dans Réglages ou utilisez la base privée hors connexion sur ce PC.', 'Configure the server address in Settings or use the offline private base on this PC.'))}</p>`
        + '<div class="sc-actions-group" style="justify-content:center;margin-top:10px">'
        + `<button type="button" class="btn btn-primary btn-sm" id="sc-empty-go-settings">${esc(T('Ouvrir les Réglages', 'Open Settings'))}</button></div></div>`;
      if ($('sc-empty-go-settings')) $('sc-empty-go-settings').onclick = () => { if (typeof goFix === 'function') goFix('settings', 'sc-cfg-url'); else if (typeof goTab === 'function') goTab('settings'); };
      if (selBar) selBar.hidden = true;
      if (pagBar) pagBar.hidden = true;
      return;
    }

    if (connKind === 'forbidden') {
      if (titleEl) titleEl.textContent = T('Accès refusé', 'Access denied');
      const errMsg = state.status?.message || state.status?.error || T('Votre compte ne dispose pas des droits requis pour cette équipe.', 'Your account lacks the required permissions for this team.');
      container.innerHTML = `<div class="sc-empty-box sc-error-box"><strong>${esc(T('Accès refusé (403)', 'Access denied (403)'))}</strong><p>${esc(errMsg)}</p>`
        + `<div class="sc-actions-group" style="justify-content:center;margin-top:10px">`
        + `<button type="button" class="btn btn-secondary btn-sm" id="sc-retry-status-btn">${esc(T('Vérifier à nouveau', 'Check again'))}</button>`
        + `<button type="button" class="btn btn-ghost btn-sm" id="sc-empty-go-settings">${esc(T('Ouvrir les Réglages', 'Open Settings'))}</button></div></div>`;
      if ($('sc-retry-status-btn')) $('sc-retry-status-btn').onclick = () => { state.error = ''; refreshStatusAndOverview(); renderResults(); };
      if ($('sc-empty-go-settings')) $('sc-empty-go-settings').onclick = () => { if (typeof goFix === 'function') goFix('settings', 'sc-settings-catalog-card'); };
      if (selBar) selBar.hidden = true;
      if (pagBar) pagBar.hidden = true;
      return;
    }

    if (state.error || connKind === 'service_down') {
      if (titleEl) titleEl.textContent = T('Service indisponible', 'Service unavailable');
      const errMsg = state.error || state.status?.error || T('Le serveur est temporairement injoignable.', 'The server is temporarily unreachable.');
      container.innerHTML = `<div class="sc-empty-box sc-error-box"><strong>${esc(T('Panne ou indisponibilité du serveur', 'Server outage or unavailable'))}</strong><p>${esc(errMsg)}</p>`
        + `<div class="sc-actions-group" style="justify-content:center;margin-top:10px">`
        + `<button type="button" class="btn btn-secondary btn-sm" id="sc-retry-status-btn">${esc(T('Réessayer', 'Retry'))}</button></div></div>`;
      if ($('sc-retry-status-btn')) $('sc-retry-status-btn').onclick = () => { state.error = ''; refreshStatusAndOverview(); renderResults(); };
      if (selBar) selBar.hidden = true;
      if (pagBar) pagBar.hidden = true;
      return;
    }

    if (state.status?.enabled && !state.status?.authenticated) {
      if (titleEl) titleEl.textContent = state.tab === 'decision_makers' ? T('Décideurs', 'Decision makers') : T('Entreprises', 'Companies');
      container.innerHTML = `<div class="sc-empty-box"><strong>${esc(T('Session expirée ou non connectée', 'Session expired or signed out'))}</strong>`
        + `<p>${esc(T('Connectez-vous avec votre compte individuel pour rechercher et enrichir les annuaires partagés.', 'Sign in with your individual account to search and enrich shared directories.'))}</p>`
        + '<div class="sc-actions-group" style="justify-content:center;margin-top:10px">'
        + `<button type="button" class="btn btn-primary btn-sm" id="sc-empty-login-btn">${esc(T('Se connecter', 'Sign in'))}</button></div></div>`;
      if ($('sc-empty-login-btn') && $('sc-login-btn')) $('sc-empty-login-btn').onclick = () => $('sc-login-btn').click();
      if (selBar) selBar.hidden = true;
      if (pagBar) pagBar.hidden = true;
      return;
    }

    if (!state.hasSearched || !state.searchResult) {
      if (titleEl) titleEl.textContent = state.tab === 'decision_makers' ? T('Décideurs', 'Decision makers') : T('Entreprises', 'Companies');
      container.innerHTML = `<div class="sc-empty-box"><strong>${esc(T('Qui souhaitez-vous trouver ?', 'Who would you like to find?'))}</strong>`
        + `<p>${esc(T('Choisissez vos critères, puis lancez une recherche. Aucune fiche n’est préchargée avant validation.', 'Pick your criteria, then run a search. No records are preloaded before confirmation.'))}</p>`
        + (state.tab === 'decision_makers' && !hasEffectiveCriteria()
            ? `<button type="button" class="btn btn-secondary btn-sm" id="sc-example">${esc(T('Responsable maintenance · Maroc', 'Maintenance manager · Morocco'))}</button>` : '') + '</div>';
      if ($('sc-example')) $('sc-example').onclick = () => {
        $('sc-f-role').value = 'Responsable maintenance';
        $('sc-f-country').value = 'MA';
        resetSearchView();
        renderChips();
        $('sc-search-btn').focus();
      };
      if (selBar) selBar.hidden = true;
      if (pagBar) pagBar.hidden = true;
      return;
    }

    const res = state.searchResult;
    const items = Array.isArray(res.items) ? res.items : [];
    const total = Number(res.total || 0);
    if (titleEl) {
      const noun = state.tab === 'decision_makers'
        ? (total > 1 ? 'décideurs' : 'décideur')
        : (total > 1 ? 'entreprises' : 'entreprise');
      titleEl.textContent = `${fmtNum(total)} ${noun}`;
    }

    if (!items.length) {
      const compCount = Number(state.matchingCompaniesCount || 0);
      const canTryFree = hasConfiguredFreeConnector() && ($('sc-search-mode')?.value || 'internal') === 'internal';
      const usefulBtns = [];
      usefulBtns.push('<button type="button" class="btn btn-secondary btn-sm" id="sc-empty-adjust">Modifier les filtres</button>');
      if (state.tab === 'decision_makers' && compCount > 0) {
        const label = compCount === 1
          ? T('Voir l’entreprise correspondante', 'View the matching company')
          : T(`Voir les ${fmtNum(compCount)} entreprises correspondantes`, `View ${fmtNum(compCount)} matching companies`);
        usefulBtns.push(`<button type="button" class="btn btn-primary btn-sm" id="sc-empty-see-companies">${esc(label)}</button>`);
      } else if (state.tab === 'decision_makers') {
        usefulBtns.push('<button type="button" class="btn btn-secondary btn-sm" id="sc-empty-see-companies">Voir les entreprises sans filtre de poste</button>');
      }
      if (canTryFree) {
        usefulBtns.push('<button type="button" class="btn btn-secondary btn-sm" id="sc-empty-try-free">Compléter gratuitement</button>');
      }
      container.innerHTML = `<div class="sc-empty-box"><strong>Aucun résultat pour ces critères</strong>`
        + `<p>${state.tab === 'decision_makers' ? 'Aucun décideur identifié et vérifié ne correspond encore sur ce périmètre.' : 'Aucune entreprise ne correspond à cette combinaison de filtres.'}</p>`
        + `<div class="sc-actions-group" style="justify-content:center;margin-top:10px">${usefulBtns.join('')}</div></div>`;
      if ($('sc-empty-adjust')) {
        $('sc-empty-adjust').onclick = () => {
          $('sc-filters-panel')?.classList.remove('closed');
          $('sc-filters-toggle')?.setAttribute('aria-expanded', 'true');
          (state.tab === 'decision_makers' ? $('sc-f-role') : $('sc-f-country'))?.focus();
        };
      }
      if ($('sc-empty-see-companies')) $('sc-empty-see-companies').onclick = () => switchToCompaniesWithSameFilters();
      if ($('sc-empty-try-free')) {
        $('sc-empty-try-free').onclick = () => {
          if ($('sc-search-mode')) $('sc-search-mode').value = 'auto';
          if ($('sc-source-mode')) $('sc-source-mode').value = 'auto';
          updateSourceHint();
          runSearch(1, false);
        };
      }
      if (selBar) selBar.hidden = true;
      if (pagBar) pagBar.hidden = true;
      return;
    }

    const initials = str => String(str || '?').trim().split(/\s+/).slice(0, 2).map(w => w[0] || '').join('').toUpperCase() || '?';

    if (state.tab === 'decision_makers') {
      const rowsHtml = items.map((it, idx) => {
        const id = it.person_id;
        const checked = state.selectedIds.has(id) ? 'checked' : '';
        const emails = it.shared_emails || [];
        const phones = it.shared_phones || [];
        const linkedins = it.shared_linkedin || [];
        const coordBadges = [
          emails.length ? `<span class="sc-badge good">E-mail pro</span>` : `<span class="sc-badge warn">Sans e-mail pro</span>`,
          linkedins.length ? `<span class="sc-badge accent">LinkedIn</span>` : '',
          phones.length ? `<span class="sc-badge">Standard</span>` : '',
        ].filter(Boolean).join('');
        const workCountryLabel = it.work_country || 'Pays à préciser';
        const workLoc = [it.work_city || it.establishment_city, workCountryLabel].filter(Boolean).join(', ');
        return `<tr>
          <td><input type="checkbox" class="sc-row-chk" data-id="${esc(id)}" ${checked} aria-label="Sélectionner ${esc(it.full_name)}"></td>
          <td><div class="sc-name-cell"><span class="sc-avatar" aria-hidden="true">${esc(initials(it.full_name))}</span><div><span class="sc-cell-main">${esc(it.full_name)}</span><span class="sc-cell-sub">${esc(it.title || '—')}</span></div></div></td>
          <td><span class="sc-cell-main">${esc(it.company_name || '—')}</span><span class="sc-cell-sub">${esc([workLoc, it.industry].filter(Boolean).join(' · '))}</span></td>
          <td>
            <div>${coordBadges}</div>
            <span class="sc-cell-sub">${esc(fmtDateHonest(it.verified_at) ? `${T('Observation', 'Observed')} : ${fmtDateHonest(it.verified_at)}` : T('Date non renseignée', 'Date not provided'))}</span>
          </td>
          <td>
            <button type="button" class="btn btn-secondary btn-sm" data-sc-view-person="${idx}">Voir</button>
          </td>
        </tr>`;
      }).join('');
      container.innerHTML = `<div class="sc-table-wrap"><table class="sc-table">
        <thead><tr>
          <th style="width:36px"><input type="checkbox" id="sc-chk-all" aria-label="Sélectionner la page"></th>
          <th>Décideur et fonction</th>
          <th>Entreprise et lieu</th>
          <th>Vérification</th>
          <th>Fiche</th>
        </tr></thead>
        <tbody>${rowsHtml}</tbody>
      </table></div>`;
    } else {
      const rowsHtml = items.map((it, idx) => {
        const id = it.company_id;
        const checked = state.selectedIds.has(id) ? 'checked' : '';
        const estCountryLabel = it.establishment_country || 'Pays à préciser';
        const estLoc = [it.establishment_city, estCountryLabel].filter(Boolean).join(', ');
        const roleBadge = it.is_headquarters
          ? '<span class="sc-badge good">Siège social</span>'
          : '<span class="sc-badge accent">Établissement</span>';
        const statusBadge = it.domain_status === 'needs_review'
          ? '<span class="sc-badge warn">À revoir</span>'
          : (it.domain_status === 'blocked' ? '<span class="sc-badge bad">Accès restreint</span>' : '');
        const hasMail = Array.isArray(it.generic_emails) && it.generic_emails.length > 0;
        const hasPhone = Boolean(it.shared_phone);
        const coordBadges = [
          hasPhone ? '<span class="sc-badge good">Standard</span>' : '',
          hasMail ? '<span class="sc-badge accent">E-mail générique</span>' : '',
          !hasPhone && !hasMail ? '<span class="sc-badge">Entreprise seule</span>' : '',
        ].filter(Boolean).join('');
        return `<tr>
          <td><input type="checkbox" class="sc-row-chk" data-id="${esc(id)}" ${checked} aria-label="Sélectionner ${esc(it.company_name)}"></td>
          <td><div class="sc-name-cell"><span class="sc-avatar" aria-hidden="true">${esc(initials(it.company_name))}</span><div><span class="sc-cell-main">${esc(it.company_name)}</span><div>${roleBadge}${statusBadge}</div><span class="sc-cell-sub">${esc(it.industry || it.domain || '—')}</span></div></div></td>
          <td><span class="sc-cell-main">${esc(estLoc)}</span><span class="sc-cell-sub">${esc(it.domain || '—')}</span></td>
          <td>
            <div>${coordBadges}</div>
            <span class="sc-cell-sub">${esc(fmtDateHonest(it.verified_at) ? `${T('Observation', 'Observed')} : ${fmtDateHonest(it.verified_at)}` : T('Date non renseignée', 'Date not provided'))}</span>
          </td>
          <td>
            <button type="button" class="btn btn-secondary btn-sm" data-sc-view-company="${idx}">Voir</button>
          </td>
        </tr>`;
      }).join('');
      container.innerHTML = `<div class="sc-table-wrap"><table class="sc-table">
        <thead><tr>
          <th style="width:36px"><input type="checkbox" id="sc-chk-all" aria-label="Sélectionner la page"></th>
          <th>Entreprise</th>
          <th>Établissement</th>
          <th>Vérification</th>
          <th>Fiche</th>
        </tr></thead>
        <tbody>${rowsHtml}</tbody>
      </table></div>`;
    }

    // Bind checkboxes & detail drawer open action (preserves scroll position)
    const chkAll = $('sc-chk-all');
    if (chkAll) {
      const ids = items.map(it => state.tab === 'decision_makers' ? it.person_id : it.company_id);
      chkAll.checked = ids.length > 0 && ids.every(id => state.selectedIds.has(id));
      chkAll.onchange = () => {
        ids.forEach(id => chkAll.checked ? state.selectedIds.add(id) : state.selectedIds.delete(id));
        renderResults();
      };
    }
    container.querySelectorAll('.sc-row-chk').forEach(chk => {
      chk.onchange = () => {
        if (chk.checked) state.selectedIds.add(chk.dataset.id);
        else state.selectedIds.delete(chk.dataset.id);
        updateSelectionBar();
      };
    });
    container.querySelectorAll('[data-sc-view-person]').forEach(btn => {
      btn.onclick = () => openDetailDrawer('decision_makers', items[Number(btn.dataset.scViewPerson)]);
    });
    container.querySelectorAll('[data-sc-view-company]').forEach(btn => {
      btn.onclick = () => openDetailDrawer('companies', items[Number(btn.dataset.scViewCompany)]);
    });

    updateSelectionBar();
    if (pagBar) {
      pagBar.hidden = false;
      const totalPages = Math.max(1, Math.ceil((res.total || 0) / (res.page_size || 25)));
      $('sc-page-info').textContent = `${fmtNum(res.total)} résultat(s) · Page ${res.page} / ${totalPages}`;
      $('sc-prev-page').disabled = (res.page || 1) <= 1;
      $('sc-next-page').disabled = !res.has_more;
    }
  }

  // ── Quality State: Detail Drawer, On-Demand Proofs, Corrections & Conflicts (Gemini 06) ─
  let detailSession = null;
  let drawerTriggerEl = null;
  let drawerScroll = null;
  let drawerActionBusy = false;
  let proofsSerial = 0;
  let siteAnalyzeSerial = 0;
  let conflictsSerial = 0;
  let corrSerial = 0;
  let corrBusy = false;
  let proofsState = null;
  let conflictsState = null;
  let corrState = null;

  const currentCardKey = (kind, card) => {
    if (!card) return '';
    return kind === 'decision_makers' || kind === 'person'
      ? `person:${card.person_id || ''}:${card.employment_id || ''}`
      : `company:${card.company_id || ''}:${card.establishment_id || ''}`;
  };
  const currentContextSnapshot = (cardKey = '') => ({
    epoch: state.contextEpoch,
    teamId: activeSession().active_team_id || '',
    authenticated: Boolean(state.status?.authenticated),
    cardKey,
  });
  const sameQualityContext = snap => Boolean(
    snap
    && snap.authenticated === Boolean(state.status?.authenticated)
    && snap.teamId === (activeSession().active_team_id || '')
    && snap.epoch === state.contextEpoch
  );
  const qualityContextChangedMsg = () => T(
    'La session, le compte ou l’équipe active a changé. Fermez cette fenêtre et rouvrez la fiche à jour.',
    'The session, account, or active team has changed. Close this window and reopen the updated record.'
  );
  const missingHtml = label => `<span class="sc-missing">${esc(label || T('Non renseigné', 'Not provided'))}</span>`;
  const textOrMissing = (val, label) => {
    const s = String(val ?? '').trim();
    return s ? `<span data-no-i18n>${esc(s)}</span>` : missingHtml(label);
  };
  const listOrMissing = (arr, label) => {
    const clean = (Array.isArray(arr) ? arr : []).map(x => String(x || '').trim()).filter(Boolean);
    return clean.length ? `<span data-no-i18n>${esc(clean.join(', '))}</span>` : missingHtml(label);
  };

  function clearQualityDialogs(reasonMsg = '') {
    ++proofsSerial;
    ++siteAnalyzeSerial;
    ++conflictsSerial;
    ++corrSerial;
    corrBusy = false;
    siteAnalyzeBusy = false;
    drawerActionBusy = false;
    detailSession = null;
    proofsState = null;
    conflictsState = null;
    corrState = null;

    const corrVal = $('sc-corr-value');
    if (corrVal) corrVal.value = '';
    if ($('sc-corr-label')) $('sc-corr-label').textContent = '';
    const corrErr = $('sc-corr-error');
    if (corrErr) corrErr.textContent = reasonMsg || '';
    const corrCtx = $('sc-corr-context');
    if (corrCtx) corrCtx.replaceChildren();
    const corrConf = $('sc-corr-conflict-box');
    if (corrConf) { corrConf.hidden = true; corrConf.replaceChildren(); }
    const corrSubmit = $('sc-corr-submit');
    if (corrSubmit) corrSubmit.disabled = Boolean(reasonMsg);
    if ($('sc-corr-entity-type')) $('sc-corr-entity-type').value = '';
    if ($('sc-corr-entity-id')) $('sc-corr-entity-id').value = '';
    if ($('sc-corr-field')) $('sc-corr-field').value = '';
    if ($('sc-corr-rev')) $('sc-corr-rev').value = '';

    for (const id of ['sc-proofs-body', 'sc-conflicts-body', 'sc-drawer-body']) {
      const box = $(id);
      if (!box) continue;
      if (reasonMsg && box.closest('dialog')?.open) {
        box.innerHTML = `<div class="sc-banner warn" role="alert">${esc(reasonMsg)}</div>`;
      } else {
        box.replaceChildren();
      }
    }
  }

  function restoreDrawerFocusAndScroll() {
    if (drawerScroll) {
      const { y, wrapTop } = drawerScroll;
      drawerScroll = null;
      const wrap = document.querySelector('#sc-results-area .sc-table-wrap');
      if (wrap && typeof wrapTop === 'number') wrap.scrollTop = wrapTop;
      if (typeof y === 'number') window.scrollTo({ top: y, behavior: 'auto' });
    }
    const el = drawerTriggerEl;
    drawerTriggerEl = null;
    if (el && el.isConnected && typeof el.focus === 'function') {
      setTimeout(() => {
        if (el.isConnected && !$('sc-detail-drawer')?.open && !$('sc-proofs-dialog')?.open
            && !$('sc-correct-dialog')?.open && !$('sc-conflicts-dialog')?.open) {
          el.focus({ preventScroll: true });
        }
      }, 0);
    }
  }

  function getDrawerCorrectionInfo(isPerson, card) {
    if (isPerson) {
      const rev = card.title_revision;
      const eid = card.employment_id;
      const valid = Boolean(eid) && Number.isSafeInteger(rev) && rev >= 1;
      return {
        valid,
        entityType: 'employment',
        entityId: eid || '',
        fieldName: 'title',
        currentValue: card.title || '',
        revision: rev,
        reason: valid ? '' : T(
          'Correction du poste indisponible : identifiant d’emploi ou révision vérifiable absent. Actualisez la recherche.',
          'Role correction unavailable: missing employment ID or verifiable revision. Refresh the search.'
        ),
      };
    }
    const isEst = Boolean(card.industry_from_establishment);
    const eid = isEst ? card.establishment_id : card.company_id;
    const rev = card.industry_revision;
    const valid = Boolean(eid) && Number.isSafeInteger(rev) && rev >= 1;
    return {
      valid,
      entityType: isEst ? 'establishment' : 'company',
      entityId: eid || '',
      fieldName: 'industry',
      currentValue: card.industry || '',
      revision: rev,
      reason: valid ? '' : T(
        'Correction du secteur indisponible : identifiant ou révision vérifiable absent. Actualisez la recherche.',
        'Industry correction unavailable: missing entity ID or verifiable revision. Refresh the search.'
      ),
    };
  }

  function renderDetailDrawer() {
    const dlg = $('sc-detail-drawer');
    const body = $('sc-drawer-body');
    const tag = $('sc-drawer-kind-tag');
    if (!dlg || !body || !detailSession) return;
    if (!sameQualityContext(detailSession)) {
      body.innerHTML = `<div class="sc-banner warn" role="alert">${esc(qualityContextChangedMsg())}</div>`;
      return;
    }

    const { kind, card } = detailSession;
    const isPerson = kind === 'decision_makers';
    if (tag) {
      tag.textContent = isPerson
        ? T('Décideur', 'Decision-maker')
        : (card.is_headquarters ? T('Entreprise · Siège social', 'Company · Headquarters') : T('Entreprise · Établissement', 'Company · Establishment'));
    }

    const obsDate = fmtDateHonest(card.verified_at);
    const obsLine = obsDate
      ? `${T('Observation catalogue', 'Catalog observation')} : ${obsDate}`
      : T('Date non renseignée', 'Date not provided');
    const corrInfo = getDrawerCorrectionInfo(isPerson, card);
    const workPlace = [card.work_city || card.establishment_city, card.work_country].filter(Boolean).join(', ');
    const sitePlace = [card.establishment_city, card.establishment_country].filter(Boolean).join(', ');

    const heroHtml = isPerson
      ? `<div class="sc-drawer-hero">
          <h2 id="sc-drawer-title" data-no-i18n>${esc(card.full_name || T('Personne sans nom', 'Unnamed person'))}</h2>
          <p class="sc-drawer-role">${card.title ? `<span data-no-i18n>${esc(card.title)}</span>` : missingHtml(T('Fonction actuelle non renseignée', 'Current role not provided'))}</p>
          <div class="sc-drawer-chips">
            <span class="sc-badge accent">${esc(T('Employeur', 'Employer'))} : ${card.company_name ? `<span data-no-i18n>${esc(card.company_name)}</span>` : esc(T('Non renseigné', 'Not provided'))}</span>
            <span class="sc-badge">${esc(T('Lieu de travail', 'Work location'))} : ${workPlace ? `<span data-no-i18n>${esc(workPlace)}</span>` : esc(T('Non renseigné', 'Not provided'))}</span>
            ${(card.shared_phones || []).length ? `<span class="sc-badge good">${esc(T('Standard disponible', 'Switchboard available'))}</span>` : ''}
          </div>
        </div>`
      : `<div class="sc-drawer-hero">
          <h2 id="sc-drawer-title" data-no-i18n>${esc(card.company_name || T('Entreprise sans nom', 'Unnamed company'))}</h2>
          <div class="sc-drawer-chips">
            <span class="sc-badge ${card.is_headquarters ? 'good' : 'accent'}">${esc(card.is_headquarters ? T('Siège social', 'Headquarters') : T('Établissement distinct', 'Separate establishment'))}</span>
            <span class="sc-badge">${esc(T('Lieu du site', 'Site location'))} : ${sitePlace ? `<span data-no-i18n>${esc(sitePlace)}</span>` : esc(T('Non renseigné', 'Not provided'))}</span>
            ${card.shared_phone ? `<span class="sc-badge good">${esc(T('Standard du site', 'Site switchboard'))} : <span data-no-i18n>${esc(card.shared_phone)}</span></span>` : ''}
          </div>
        </div>`;

    const sectionsHtml = isPerson
      ? `<section class="sc-drawer-section">
          <h3>${esc(T('Personne et poste actuel', 'Person and current role'))}</h3>
          <dl class="sc-drawer-dl">
            <div class="sc-drawer-row"><dt>${esc(T('Fonction actuelle', 'Current role'))}</dt><dd>${textOrMissing(card.title)}${Number.isSafeInteger(card.title_revision) ? ` <span class="sc-badge">rév. ${card.title_revision}</span>` : ''}</dd></div>
            <div class="sc-drawer-row"><dt>${esc(T('Lieu de travail (site)', 'Work location (site)'))}</dt><dd>${textOrMissing(workPlace)}</dd></div>
          </dl>
        </section>
        <section class="sc-drawer-section">
          <h3>${esc(T('Entreprise et siège', 'Company and headquarters'))}</h3>
          <dl class="sc-drawer-dl">
            <div class="sc-drawer-row"><dt>${esc(T('Entreprise', 'Company'))}</dt><dd>${textOrMissing([card.company_name, card.industry].filter(Boolean).join(' · '))}</dd></div>
            <div class="sc-drawer-row"><dt>${esc(T('Pays du siège (distinct du lieu de travail)', 'HQ country (distinct from work location)'))}</dt><dd>${textOrMissing(card.company_hq_country)}</dd></div>
            <div class="sc-drawer-row"><dt>${esc(T('Domaine web', 'Web domain'))}</dt><dd>${textOrMissing(card.company_domain)}</dd></div>
          </dl>
        </section>
        <section class="sc-drawer-section">
          <h3>${esc(T('Coordonnées partagées', 'Shared contact details'))}</h3>
          <dl class="sc-drawer-dl">
            <div class="sc-drawer-row"><dt>${esc(T('E-mail professionnel', 'Work email'))}</dt><dd>${listOrMissing(card.shared_emails, T('Non renseigné ou réservé', 'Not provided or restricted'))}</dd></div>
            <div class="sc-drawer-row"><dt>${esc(T('Téléphone standard / partagé', 'Switchboard / shared phone'))}</dt><dd>${listOrMissing(card.shared_phones)}</dd></div>
            <div class="sc-drawer-row"><dt>${esc(T('Profil LinkedIn', 'LinkedIn profile'))}</dt><dd>${(card.shared_linkedin || []).length ? (card.shared_linkedin || []).map(u => `<div>${renderSafeUrl(u)}</div>`).join('') : missingHtml()}</dd></div>
          </dl>
          <p class="sc-drawer-note">${esc(T('Les téléphones directs, notes et historiques restent privés à chaque équipe et ne sont jamais affichés dans le catalogue commun.', 'Direct phones, notes, and history stay private to each team and are never displayed in the shared catalog.'))}</p>
        </section>`
      : `<section class="sc-drawer-section">
          <h3>${esc(T('Établissement affiché (distinct du siège)', 'Displayed establishment (distinct from HQ)'))}</h3>
          <dl class="sc-drawer-dl">
            <div class="sc-drawer-row"><dt>${esc(T('Type de fiche', 'Record type'))}</dt><dd>${esc(card.is_headquarters ? T('Siège social identifié', 'Identified headquarters') : T('Établissement distinct du siège', 'Establishment distinct from HQ'))}</dd></div>
            <div class="sc-drawer-row"><dt>${esc(T('Lieu du site', 'Site location'))}</dt><dd>${textOrMissing(sitePlace)}</dd></div>
            <div class="sc-drawer-row"><dt>${esc(T('Standard du site', 'Site switchboard phone'))}</dt><dd>${textOrMissing(card.shared_phone)}</dd></div>
          </dl>
        </section>
        <section class="sc-drawer-section">
          <h3>${esc(T('Entreprise et siège', 'Company and headquarters'))}</h3>
          <dl class="sc-drawer-dl">
            <div class="sc-drawer-row"><dt>${esc(T('Pays du siège', 'HQ country'))}</dt><dd>${textOrMissing(card.hq_country)}</dd></div>
            <div class="sc-drawer-row"><dt>${esc(T('Secteur d’activité', 'Industry'))}</dt><dd>${textOrMissing(card.industry)}${Number.isSafeInteger(card.industry_revision) ? ` <span class="sc-badge">rév. ${card.industry_revision}</span>` : ''}</dd></div>
            <div class="sc-drawer-row"><dt>${esc(T('Domaine web', 'Web domain'))}</dt><dd>${textOrMissing(card.domain)}</dd></div>
            <div class="sc-drawer-row"><dt>${esc(T('E-mail générique', 'Generic email'))}</dt><dd>${listOrMissing(card.generic_emails)}</dd></div>
          </dl>
          <p class="sc-drawer-note">${esc(T('Aucun décideur n’est déduit automatiquement d’une fiche entreprise ou établissement.', 'No decision-maker is automatically inferred from a company or establishment record.'))}</p>
        </section>`;

    const provenanceHtml = `<section class="sc-drawer-section">
      <h3>${esc(T('Provenance et dates', 'Provenance and dates'))}</h3>
      <p class="sc-drawer-note">${esc(obsLine)}</p>
      <p class="sc-drawer-note">${esc(T('La date d’observation catalogue ou d’ouverture de la fiche ne prouve pas que le contact est encore joignable. Ouvrez « Sources & preuves » pour consulter l’origine par champ.', 'A catalog observation date or opening this record does not prove the contact is still reachable. Open "Sources & proofs" to inspect field-level provenance.'))}</p>
    </section>`;

    const listOpts = `<option value="">${esc(T('Choisir une liste…', 'Choose a list…'))}</option>`
      + state.lists.map(l => `<option value="${esc(l.id)}">${esc(l.name)}</option>`).join('');

    body.innerHTML = heroHtml + sectionsHtml + provenanceHtml
      + `<div class="sc-actions-group">`
      + `<button type="button" class="btn btn-primary btn-sm" id="sc-drawer-crm">${esc(T('Enregistrer dans mes contacts', 'Save to my contacts'))}</button>`
      + `<button type="button" class="btn btn-secondary btn-sm" id="sc-drawer-proofs">${esc(T('Sources & preuves', 'Sources & proofs'))}</button>`
      + `<button type="button" class="btn btn-secondary btn-sm" id="sc-drawer-correct"${corrInfo.valid ? '' : ' disabled'}>${esc(T('Corriger', 'Correct'))}</button>`
      + (canModerate() ? `<button type="button" class="btn btn-ghost btn-sm" id="sc-drawer-withdraw">${esc(T('Retirer du catalogue', 'Withdraw from catalog'))}</button>` : '')
      + `</div>`
      + (!corrInfo.valid ? `<p class="sc-drawer-note">${esc(corrInfo.reason)}</p>` : '')
      + `<div class="sc-drawer-list-row">`
      + `<select class="form-input" id="sc-drawer-list-sel" aria-label="${esc(T('Choisir une liste', 'Choose a list'))}">${listOpts}</select>`
      + `<button type="button" class="btn btn-secondary btn-sm" id="sc-drawer-add-list">${esc(T('Ajouter à une liste', 'Add to list'))}</button>`
      + `</div>`
      + `<div class="sc-banner" id="sc-drawer-feedback" role="status" aria-live="polite"></div>`;

    const setFb = (m, t = 'good') => {
      const fb = $('sc-drawer-feedback');
      if (fb) { fb.className = 'sc-banner ' + t; fb.textContent = m; }
    };
    const snap = detailSession;

    if ($('sc-drawer-crm')) {
      $('sc-drawer-crm').onclick = async () => {
        if (drawerActionBusy) return;
        if (!sameQualityContext(snap)) return setFb(qualityContextChangedMsg(), 'bad');
        drawerActionBusy = true;
        $('sc-drawer-crm').disabled = true;
        try {
          const r = await req('/api/shared-catalog/save-to-crm', postJson({kind: isPerson ? 'person' : 'company', items: [card]}));
          if (!sameQualityContext(snap)) return;
          setFb(T(`${fmtNum(r.saved_count)} fiche enregistrée dans vos contacts (provenance préservée).`, `${fmtNum(r.saved_count)} record saved to your contacts (provenance preserved).`));
        } catch (e) {
          if (!sameQualityContext(snap)) return;
          setFb(e.message, 'bad');
        } finally {
          drawerActionBusy = false;
          if ($('sc-drawer-crm')) $('sc-drawer-crm').disabled = false;
        }
      };
    }
    if ($('sc-drawer-add-list')) {
      $('sc-drawer-add-list').onclick = async () => {
        if (drawerActionBusy) return;
        if (!sameQualityContext(snap)) return setFb(qualityContextChangedMsg(), 'bad');
        const lid = $('sc-drawer-list-sel')?.value || '';
        if (!lid) { setFb(T('Sélectionnez d’abord une liste existante.', 'Select an existing list first.'), 'warn'); return; }
        drawerActionBusy = true;
        $('sc-drawer-add-list').disabled = true;
        try {
          const eid = isPerson ? card.person_id : card.company_id;
          const r = await req(`/api/shared-catalog/lists/${encodeURIComponent(lid)}/items`, postJson({
            entity_type: isPerson ? 'person' : 'company',
            entity_ids: [eid],
          }));
          if (!sameQualityContext(snap)) return;
          setFb(T(`Ajouté à la liste « ${r.name} ».`, `Added to list "${r.name}".`));
          refreshStatusAndOverview();
        } catch (e) {
          if (!sameQualityContext(snap)) return;
          setFb(e.message, 'bad');
        } finally {
          drawerActionBusy = false;
          if ($('sc-drawer-add-list')) $('sc-drawer-add-list').disabled = false;
        }
      };
    }
    if ($('sc-drawer-correct')) {
      $('sc-drawer-correct').onclick = () => {
        if (!sameQualityContext(snap)) return setFb(qualityContextChangedMsg(), 'bad');
        openCorrectionDialog(isPerson ? 'employment' : 'company', card);
      };
    }
    if ($('sc-drawer-proofs')) {
      $('sc-drawer-proofs').onclick = () => {
        if (!sameQualityContext(snap)) return setFb(qualityContextChangedMsg(), 'bad');
        openProofsDialog(isPerson ? 'person' : 'company', card);
      };
    }
    if ($('sc-drawer-withdraw')) {
      $('sc-drawer-withdraw').onclick = async () => {
        if (drawerActionBusy) return;
        if (!sameQualityContext(snap)) return setFb(qualityContextChangedMsg(), 'bad');
        drawerActionBusy = true;
        $('sc-drawer-withdraw').disabled = true;
        try {
          await withdrawFromCatalog(isPerson ? 'person' : 'company', card);
          if (sameQualityContext(snap)) dlg.close();
        } finally {
          drawerActionBusy = false;
          if ($('sc-drawer-withdraw')) $('sc-drawer-withdraw').disabled = false;
        }
      };
    }
  }

  function openDetailDrawer(kind, card) {
    const dlg = $('sc-detail-drawer');
    if (!dlg || !card) return;
    if (!dlg.open) {
      drawerTriggerEl = document.activeElement;
      const wrap = document.querySelector('#sc-results-area .sc-table-wrap');
      drawerScroll = { y: window.scrollY, wrapTop: wrap ? wrap.scrollTop : 0 };
    }
    // Switching cards invalidates any in-flight proofs/corrections bound to the previous card.
    const nextKey = currentCardKey(kind, card);
    if (detailSession && detailSession.cardKey !== nextKey) {
      ++proofsSerial;
      ++siteAnalyzeSerial;
      ++corrSerial;
      proofsState = null;
      corrState = null;
      if ($('sc-corr-value')) $('sc-corr-value').value = '';
      if ($('sc-proofs-body') && $('sc-proofs-dialog')?.open) $('sc-proofs-body').replaceChildren();
    }
    detailSession = {
      ...currentContextSnapshot(nextKey),
      kind,
      card,
    };
    renderDetailDrawer();
    if (!dlg.open) dlg.showModal();
  }

  function updateSelectionBar() {
    const selBar = $('sc-selection-bar');
    if (!selBar) return;
    selBar.hidden = !state.hasSearched || !state.searchResult?.items?.length;
    $('sc-sel-count').textContent = `${state.selectedIds.size} sélectionné(s)`;
    const disabled = state.selectedIds.size === 0;
    $('sc-add-crm-btn').disabled = disabled;
    $('sc-add-list-btn').disabled = disabled;
  }

  async function refreshAdminConfig() {
    try {
      const cfg = await req('/api/shared-catalog/config');
      if ($('sc-cfg-enabled')) $('sc-cfg-enabled').checked = Boolean(cfg.enabled);
      if ($('sc-cfg-url')) $('sc-cfg-url').value = cfg.service_url || '';
      if ($('sc-admin-config-source')) {
        const srcLabels = {
          env: 'Paramètres environnement (dév)',
          admin: 'Configuré dans Réglages',
          distribution: 'Fourni par la distribution',
          override: 'Profil actif',
          disabled: 'Non configuré',
        };
        $('sc-admin-config-source').textContent = `Source active : ${srcLabels[cfg.config_source] || cfg.config_source || 'Non configuré'}`;
      }
    } catch {}
  }

  let statusRequest = 0;
  function clearTeamView() {
    resetSearchView(false, qualityContextChangedMsg());
    setBanner('');
    state.recoveredOps = [];
    state.overview = null;
    state.lists = [];
    state.connectors = [];
    renderRecoveryBanner();
    renderOverview();
    populateListDropdowns();
    populateConnectorDropdown();
  }

  async function refreshStatusAndOverview() {
    const current = ++statusRequest;
    try {
      await refreshAdminConfig();
      const resp = await authFetch('/api/shared-catalog/status');
      if (typeof lockIfRefused === 'function' && await lockIfRefused(resp)) {
        return;
      }
      let st = await resp.json().catch(() => ({enabled: true, authenticated: false, state_kind: 'service_down'}));
      if (resp.status === 403) {
        st = {...st, enabled: true, authenticated: false, state_kind: 'forbidden', http_status: 403};
      } else if (!resp.ok) {
        st = {enabled: true, authenticated: false, state_kind: resp.status === 401 ? 'session_expired' : 'service_down'};
      }
      const prevTeamId = activeSession().active_team_id || '';
      const prevAccount = activeSession().email || '';
      const prevAuth = Boolean(state.status?.authenticated);
      const prevEpoch = state.contextEpoch;
      if (current !== statusRequest) return;
      state.status = st;
      if (!scopeChosen && (!st.enabled || st.state_kind === 'server_absent')) chooseScope(false);
      if (st.context_epoch) state.contextEpoch = st.context_epoch;
      if (prevTeamId !== (activeSession().active_team_id || '') || prevAuth !== Boolean(st.authenticated)
          || prevEpoch !== state.contextEpoch || prevAccount !== (activeSession().email || '')) {
        clearTeamView();
      }
      if ($('import-choice').open) applyImportChoiceState();
      if ($('sc-import-wizard')?.open && !sameDestination(importSession)) {
        invalidateWizardPreview();
        state.wizTemplates = [];
        state.wizBatches = [];
        for (const id of ['sc-wiz-list-select', 'sc-wiz-pre-list-select', 'sc-wiz-history']) {
          const el = $(id);
          if (el) el.replaceChildren();
        }
        renderWizardTeamBar();
        renderWizardTemplates();
        setWizardError(changedDestination(), 'bad');
        renderWizard();
      }
      renderConnectionBar();
      if (st.authenticated && activeSession().active_team_id) {
        const [ov, listsRes, connRes, recRes] = await Promise.all([
          req('/api/shared-catalog/overview').catch(() => null),
          req('/api/shared-catalog/lists').catch(() => ({items: []})),
          req('/api/shared-catalog/connectors').catch(() => ({items: []})),
          req('/api/shared-catalog/operations/reconcile', postJson({})).catch(() => ({items: []})),
        ]);
        if (current !== statusRequest) return;
        state.overview = ov;
        state.lists = Array.isArray(listsRes?.items) ? listsRes.items : [];
        state.connectors = Array.isArray(connRes?.items) ? connRes.items : [];
        const recItems = Array.isArray(recRes?.items) ? recRes.items : [];
        state.recoveredOps = recItems;
        renderRecoveryBanner();
        if (recItems.length) {
          const runningCol = recItems.find(op => op.kind === 'collection' && op.job_id && (op.status === 'running' || op.status === 'paused'));
          if (runningCol && !state.collectionPollTimer && !state.lastCollection && !state.loading && !state.hasSearched) {
            state.lastCollection = runningCol;
            renderCollectionSummary();
            startCollectionPollIfNeeded(runningCol, state.contextEpoch);
          }
        }
        renderOverview();
        populateListDropdowns();
        populateConnectorDropdown();
      } else {
        state.overview = null;
        state.connectors = [];
        state.recoveredOps = [];
        renderRecoveryBanner();
        renderOverview();
        populateConnectorDropdown();
      }
    } catch (e) {
      if (current !== statusRequest) return;
      state.status = {enabled: true, authenticated: false, state_kind: 'service_down', error: e.message};
      renderConnectionBar();
    }
    renderResults();
  }

  function populateListDropdowns() {
    const options = '<option value="">Choisir une liste existante…</option>'
      + state.lists.map(l => `<option value="${esc(l.id)}" data-name="${esc(l.name)}">${esc(l.name)} (${fmtNum(l.item_count)})</option>`).join('');
    const sel1 = $('sc-target-list-select');
    if (sel1) sel1.innerHTML = options;
    const sel2 = $('sc-wiz-list-select');
    const selPre = $('sc-wiz-pre-list-select');
    if ($('sc-import-wizard')?.open && !sameDestination(importSession)) {
      if (sel2) sel2.replaceChildren();
      if (selPre) selPre.replaceChildren();
      return;
    }
    const listOpts = `<option value="">${esc(T('Aucune liste', 'No list'))}</option>`
      + state.lists.map(l => `<option value="${esc(l.name)}">${esc(l.name)}</option>`).join('');
    if (sel2) {
      sel2.innerHTML = listOpts;
      if (state.wizListName && [...sel2.options].some(o => o.value === state.wizListName)) {
        sel2.value = state.wizListName;
      }
    }
    if (selPre) {
      selPre.innerHTML = listOpts;
      if (state.wizListName && [...selPre.options].some(o => o.value === state.wizListName)) {
        selPre.value = state.wizListName;
      }
    }
  }

  function requestPaidConfirmation(errData, onConfirm) {
    const dlg = $('sc-paid-confirm-dialog');
    const body = $('sc-paid-body');
    if (!dlg || !body) return;
    body.innerHTML = `<p>${esc(errData?.message || 'Cette option utilise une source payante externe.')}</p>`
      + `<p><strong>Coût indiqué :</strong> ${esc(errData?.estimated_cost || 'Selon fournisseur configuré')}</p>`
      + `<label class="check-line"><input type="checkbox" id="sc-paid-ack"> Je confirme explicitement vouloir lancer cette source avec son coût.</label>`
      + `<div class="sc-actions-group" style="margin-top:8px">`
      + `<button type="button" class="btn btn-primary btn-sm" id="sc-paid-go" disabled>Confirmer le lancement</button>`
      + `<button type="button" class="btn btn-ghost btn-sm" id="sc-paid-cancel">Annuler</button></div>`;
    dlg.showModal();
    $('sc-paid-ack').onchange = () => { $('sc-paid-go').disabled = !$('sc-paid-ack').checked; };
    $('sc-paid-cancel').onclick = () => dlg.close();
    $('sc-paid-go').onclick = () => {
      dlg.close();
      onConfirm();
    };
  }

  async function runSearch(page = 1, isPagination = false, refreshOnly = false, confirmPaid = false) {
    if (!state.status?.authenticated || !activeSession().active_team_id) {
      setBanner('Connectez-vous et sélectionnez une équipe avant de lancer une recherche.', 'warn');
      return;
    }
    if (!isPagination && !hasEffectiveCriteria()) {
      setBanner('Saisissez au moins un critère de recherche effectif.', 'warn');
      return;
    }
    if (!refreshOnly && !isPagination) resetSearchView();
    const serial = refreshOnly || !isPagination ? state.searchSerial : ++state.searchSerial;
    const epochAtStart = state.contextEpoch;
    if (!refreshOnly) {
      state.loading = true;
      state.error = '';
      state.matchingCompaniesCount = 0;
      setBanner('');
      renderChips();
      renderResults();
    }

    try {
      let result;
      if (isPagination && state.searchResult?.search_id) {
        const endpoint = state.tab === 'decision_makers'
          ? '/api/shared-catalog/search/decision-makers'
          : '/api/shared-catalog/search/companies';
        result = await req(endpoint, postJson({
          search_id: state.searchResult.search_id,
          page,
          context_epoch: epochAtStart,
        }));
      } else {
        let sourceMode = refreshOnly ? 'internal' : ($('sc-search-mode')?.value || $('sc-source-mode')?.value || 'internal');
        const privateNote = ($('sc-adv-private-note')?.value || '').trim();
        const crit = currentCriteria();
        if (pilotSource(sourceMode) && (!crit.country || !crit.city || crit.query)) {
          sourceMode = 'internal';
          if (!crit.city && $('sc-more')) $('sc-more').open = true;
          setBanner(T('Catalogue uniquement. Pour compléter via OpenStreetMap, indiquez le pays et la ville et laissez le champ Entreprise vide.',
            'Catalog only. To use OpenStreetMap, select a country and city and leave Company blank.'), 'warn');
        }
        const activeTeamId = activeSession().active_team_id;
        const opKey = sourceMode === 'internal'
          ? undefined
          : ('col-' + Date.now() + '-' + Math.random().toString(36).slice(2, 10));
        const resp = await req('/api/shared-catalog/collections/run', postJson({
          directory_kind: state.tab,
          source_mode: sourceMode,
          criteria: crit,
          private_note: privateNote || undefined,
          idempotency_key: opKey,
          expected_team_id: activeTeamId,
          context_epoch: epochAtStart,
          confirm_paid: Boolean(confirmPaid),
        }));
        if (serial !== state.searchSerial || epochAtStart !== state.contextEpoch) return;
        state.matchingCompaniesCount = Number(resp.matching_companies_count || 0);
        if (!refreshOnly) state.lastCollection = resp.collection || null;
        renderCollectionSummary();
        if (!refreshOnly) startCollectionPollIfNeeded(state.lastCollection, epochAtStart);
        result = resp.search;
        if (!refreshOnly) {
          // Await overview refresh BEFORE rendering results so header KPI counters match table scope!
          await req('/api/shared-catalog/overview').then(ov => {
            if (ov && serial === state.searchSerial && epochAtStart === state.contextEpoch) {
              state.overview = ov;
              renderOverview();
            }
          }).catch(() => {});
        }
      }

      if (serial !== state.searchSerial || epochAtStart !== state.contextEpoch || result?.discarded || result?.stale) {
        return; // Discard late response after filter/profile/team change!
      }
      state.hasSearched = true;
      state.searchResult = result;
      if (!refreshOnly) {
        state.selectedIds.clear();
      }
      return result;
    } catch (e) {
      if (serial !== state.searchSerial) return;
      if (e.status === 409 && e.data?.error === 'paid_confirmation_required') {
        state.loading = false;
        renderChips();
        renderResults();
        requestPaidConfirmation(e.data, () => runSearch(page, isPagination, refreshOnly, true));
        return;
      }
      state.error = e.message || 'Erreur lors de la recherche.';
      setBanner(state.error, 'bad');
    } finally {
      if (serial === state.searchSerial) {
        state.loading = false;
        renderChips();
        renderResults();
      }
    }
  }

  // ── Local FR + EN Prefix Role Suggestions with Keyboard Nav (Zero Network) ──
  function bindRoleSuggestions() {
    const input = $('sc-f-role');
    const pop = $('sc-role-pop');
    if (!input || !pop) return;
    let roleSerial = 0;
    let selectedIdx = -1;
    let titles = [];

    function closePop() {
      selectedIdx = -1;
      titles = [];
      pop.replaceChildren();
      pop.hidden = true;
      input.setAttribute('aria-expanded', 'false');
      input.removeAttribute('aria-activedescendant');
    }

    function highlightOption(nextIdx) {
      const opts = pop.querySelectorAll('.sc-role-opt');
      if (!opts.length) return;
      selectedIdx = nextIdx;
      opts.forEach((el, idx) => {
        const active = idx === selectedIdx;
        el.setAttribute('aria-selected', String(active));
      });
      if (selectedIdx >= 0 && opts[selectedIdx]) {
        input.setAttribute('aria-activedescendant', opts[selectedIdx].id);
        opts[selectedIdx].scrollIntoView({block: 'nearest'});
      }
    }

    function chooseRole(val) {
      const sep = input.value.lastIndexOf(';');
      input.value = (sep < 0 ? '' : input.value.slice(0, sep + 1) + ' ') + val;
      roleSerial++;
      closePop();
      resetSearchView();
      renderChips();
      input.focus();
    }

    async function fetchSuggestions() {
      const val = input.value.split(';').pop().trim();
      const mySerial = ++roleSerial;
      if (!val || val.length > 120) {
        closePop();
        return;
      }
      try {
        const res = await req('/api/shared-catalog/suggestions/roles?prefix=' + encodeURIComponent(val));
        if (mySerial !== roleSerial || document.activeElement !== input || input.value.split(';').pop().trim() !== val) return;
        const used = new Set([...pinned.role, ...input.value.split(';').slice(0, -1).map(s => s.trim())].map(termKey));
        titles = (res.titles || []).filter(t => typeof t === 'string' && !used.has(termKey(t)));
        selectedIdx = -1;
        if (!titles.length) {
          closePop();
          return;
        }
        pop.innerHTML = titles.map((t, i) => (
          `<div class="sc-role-opt" id="sc-role-opt-${i}" role="option" aria-selected="false" data-role-val="${esc(t)}">${esc(t)}</div>`
        )).join('');
        pop.hidden = false;
        input.setAttribute('aria-expanded', 'true');
      } catch {
        closePop();
      }
    }

    input.addEventListener('keydown', ev => {
      if (ev.key === 'Escape') {
        if (!pop.hidden) {
          ev.preventDefault();
          closePop();
        }
        return;
      }
      if (pop.hidden || !titles.length) return;
      if (ev.key === 'ArrowDown') {
        ev.preventDefault();
        highlightOption(selectedIdx < titles.length - 1 ? selectedIdx + 1 : 0);
      } else if (ev.key === 'ArrowUp') {
        ev.preventDefault();
        highlightOption(selectedIdx > 0 ? selectedIdx - 1 : titles.length - 1);
      } else if (ev.key === 'Enter' && selectedIdx >= 0 && titles[selectedIdx]) {
        ev.preventDefault();
        chooseRole(titles[selectedIdx]);
      }
    });
    input.addEventListener('input', () => {
      resetSearchView();
      renderChips();
      fetchSuggestions();
    });
    input.addEventListener('focus', () => { if (input.value.trim()) fetchSuggestions(); });
    input.addEventListener('blur', () => setTimeout(() => closePop(), 160));
    pop.addEventListener('mousedown', ev => ev.preventDefault());
    pop.addEventListener('click', ev => {
      const opt = ev.target.closest('[data-role-val]');
      if (!opt) return;
      chooseRole(opt.dataset.roleVal);
    });
  }

  // ── Manual Entry / Field Correction / Withdrawal / Conflicts (Gemini 06) ───
  function renderCorrectionContext() {
    const ctxBox = $('sc-corr-context');
    const lblEl = $('sc-corr-label');
    const submitBtn = $('sc-corr-submit');
    const valEl = $('sc-corr-value');
    if (!ctxBox || !corrState) return;
    const validTarget = Boolean(corrState.entityId) && Number.isSafeInteger(corrState.revision) && corrState.revision >= 1;
    if (lblEl) {
      lblEl.textContent = corrState.heading || `${fieldLabelFr(corrState.fieldName)} · ${corrState.entityLabel || entityLabelFr(corrState.entityType)}`;
    }
    ctxBox.innerHTML = `<div><strong>${esc(T('Entité modifiée', 'Target entity'))} :</strong> ${esc(entityLabelFr(corrState.entityType))}${corrState.entityLabel ? ` · <span data-no-i18n>${esc(corrState.entityLabel)}</span>` : ''}</div>`
      + `<div><strong>${esc(T('Champ', 'Field'))} :</strong> ${esc(fieldLabelFr(corrState.fieldName))} · <strong>${esc(T('Révision attendue', 'Expected revision'))} :</strong> ${Number.isSafeInteger(corrState.revision) && corrState.revision >= 1 ? `rév. ${corrState.revision}` : esc(T('Absente', 'Missing'))}</div>`
      + `<div><strong>${esc(T('Valeur actuelle', 'Current value'))} :</strong> ${textOrMissing(corrState.currentValue)}</div>`
      + (corrState.lockedByHuman ? `<div><span class="sc-badge good">${esc(T('Protégée par décision humaine', 'Protected by human decision'))}</span></div>` : '')
      + (!validTarget ? `<div class="dir-error">${esc(T('Écriture impossible : identifiant de la fiche ou révision vérifiable manquant.', 'Write blocked: missing record ID or verifiable revision.'))}</div>` : '');
    if (submitBtn) submitBtn.disabled = corrBusy || corrState.needsReload || !validTarget || !sameQualityContext(corrState.snap);
    if (valEl) valEl.disabled = corrBusy || !validTarget || !sameQualityContext(corrState.snap);
  }

  function renderCorrectionConflictBox(serverInfo) {
    const box = $('sc-corr-conflict-box');
    if (!box || !corrState) return;
    const draft = $('sc-corr-value')?.value ?? '';
    box.hidden = false;
    if (!serverInfo) {
      box.innerHTML = `<strong>${esc(T('Conflit de version détecté', 'Version conflict detected'))}</strong>`
        + `<span>${esc(T('Cette fiche a été modifiée par une autre équipe ou une collecte depuis son ouverture. Rien n’a été écrasé automatiquement.', 'This record was modified by another team or collection since it was opened. Nothing was overwritten automatically.'))}</span>`
        + `<div class="sc-actions-group"><button type="button" class="btn btn-secondary btn-sm" id="sc-corr-reload-btn">${esc(T('Relire la version actuelle et comparer', 'Reload current version and compare'))}</button></div>`;
    } else {
      box.innerHTML = `<strong>${esc(T('Comparaison avant nouvelle validation', 'Comparison before resubmitting'))}</strong>`
        + `<div class="sc-corr-diff">`
        + `<div><strong>${esc(T('Valeur serveur actuelle', 'Current server value'))}${Number.isSafeInteger(serverInfo.revision) ? ` (rév. ${serverInfo.revision})` : ''}</strong><span data-no-i18n>${esc(serverInfo.value || T('Non renseigné', 'Not provided'))}</span></div>`
        + `<div><strong>${esc(T('Votre proposition (brouillon conservé)', 'Your proposal (draft kept)'))}</strong><span data-no-i18n>${esc(draft || '—')}</span></div>`
        + `</div>`
        + `<span>${esc(serverInfo.canRetry ? T('Vérifiez les deux valeurs puis cliquez sur « Valider la correction » si vous souhaitez enregistrer votre proposition.', 'Compare both values, then click "Validate correction" only if you want to save your proposal.') : T('Révision actuelle introuvable : fermez la fenêtre et relancez la recherche.', 'Current revision unavailable: close this dialog and rerun the search.'))}</span>`;
    }
    if ($('sc-corr-reload-btn')) {
      $('sc-corr-reload-btn').onclick = () => reloadLatestForCorrectionConflict();
    }
  }

  async function reloadLatestForCorrectionConflict() {
    if (!corrState || !sameQualityContext(corrState.snap)) {
      if ($('sc-corr-error')) $('sc-corr-error').textContent = qualityContextChangedMsg();
      return;
    }
    const mySerial = ++corrSerial;
    const snap = corrState.snap;
    const btn = $('sc-corr-reload-btn');
    if (btn) btn.disabled = true;
    try {
      let lookupType = null;
      let lookupId = null;
      if (corrState.entityType === 'company') {
        lookupType = 'company';
        lookupId = corrState.entityId;
      } else if (corrState.entityType === 'person') {
        lookupType = 'person';
        lookupId = corrState.entityId;
      } else if (corrState.card?.company_id && corrState.entityType === 'establishment') {
        lookupType = 'company';
        lookupId = corrState.card.company_id;
      } else if (corrState.card?.person_id && corrState.entityType === 'employment') {
        lookupType = 'person';
        lookupId = corrState.card.person_id;
      }

      let found = null;
      if (lookupType && lookupId) {
        const res = await req(`/api/shared-catalog/entities/${encodeURIComponent(lookupType)}/${encodeURIComponent(lookupId)}/proofs`);
        if (mySerial !== corrSerial || !sameQualityContext(snap)) return;
        const items = Array.isArray(res.items) ? res.items : [];
        found = items.find(p => p.entity_type === corrState.entityType && p.entity_id === corrState.entityId && p.field_name === corrState.fieldName) || null;
      }
      if (!found) {
        const cres = await req('/api/shared-catalog/conflicts');
        if (mySerial !== corrSerial || !sameQualityContext(snap)) return;
        const cItems = Array.isArray(cres.items) ? cres.items : [];
        const match = cItems.find(c => c.entity_type === corrState.entityType && c.entity_id === corrState.entityId && c.field_name === corrState.fieldName);
        if (match) {
          found = { field_value: match.current_value, revision: match.revision, locked_by_human: match.locked_by_human };
        }
      }
      if (found && Number.isSafeInteger(found.revision) && found.revision >= 1) {
        corrState.needsReload = false;
        corrState.currentValue = found.field_value || '';
        corrState.revision = found.revision;
        corrState.lockedByHuman = Boolean(found.locked_by_human);
        $('sc-corr-rev').value = String(found.revision);
        $('sc-corr-error').textContent = '';
        renderCorrectionContext();
        renderCorrectionConflictBox({ value: found.field_value || '', revision: found.revision, canRetry: true });
      } else {
        renderCorrectionConflictBox({ value: T('Impossible de relire la valeur exacte pour ce champ.', 'Could not reload the exact value for this field.'), revision: null, canRetry: false });
      }
    } catch (e) {
      if (mySerial !== corrSerial || !sameQualityContext(snap)) return;
      $('sc-corr-error').textContent = T(`Relecture impossible : ${e.message}`, `Reload failed: ${e.message}`);
      if (btn) btn.disabled = false;
    }
  }

  async function openCorrectionDialog(entityTypeOrTarget, cardArg = null) {
    const dlg = $('sc-correct-dialog');
    if (!dlg) return;

    let desc;
    if (entityTypeOrTarget && typeof entityTypeOrTarget === 'object') {
      desc = entityTypeOrTarget;
    } else {
      const card = cardArg;
      if (!card) return;
      const isPerson = entityTypeOrTarget === 'employment';
      const revision = isPerson ? card.title_revision : card.industry_revision;
      if (!Number.isSafeInteger(revision) || revision < 1) {
        setBanner(T('Ce champ ne possède pas de version vérifiable. Actualisez la recherche avant de le corriger.', 'This field has no verifiable revision. Refresh the search before correcting it.'), 'warn');
        return;
      }
      const resolvedType = (!isPerson && card.industry_from_establishment) ? 'establishment' : entityTypeOrTarget;
      const eid = isPerson ? card.employment_id : (resolvedType === 'establishment' ? card.establishment_id : card.company_id);
      if (!eid) {
        setBanner(T('Identifiant de la fiche manquant. Actualisez la recherche avant de la corriger.', 'Missing record ID. Refresh the search before correcting it.'), 'warn');
        return;
      }
      const field = isPerson ? 'title' : 'industry';
      const current = isPerson ? (card.title || '') : (card.industry || '');
      desc = {
        entityType: resolvedType,
        entityId: eid,
        entityLabel: isPerson
          ? `${card.full_name || ''} (${card.company_name || ''})`
          : (resolvedType === 'establishment' ? `${card.company_name || ''} (${card.establishment_city || T('établissement', 'establishment')})` : (card.company_name || '')),
        fieldName: field,
        currentValue: current,
        proposedValue: current,
        revision,
        lockedByHuman: false,
        card,
      };
    }

    const cardKey = desc.card ? currentCardKey(desc.entityType === 'employment' || desc.entityType === 'person' ? 'person' : 'company', desc.card) : `${desc.entityType}:${desc.entityId}`;
    corrState = {
      snap: currentContextSnapshot(cardKey),
      entityType: desc.entityType,
      entityId: desc.entityId,
      entityLabel: desc.entityLabel || '',
      fieldName: desc.fieldName,
      currentValue: desc.currentValue ?? '',
      revision: desc.revision,
      needsReload: false,
      lockedByHuman: Boolean(desc.lockedByHuman),
      card: desc.card || null,
      heading: desc.heading || '',
    };

    $('sc-corr-entity-type').value = desc.entityType || '';
    $('sc-corr-entity-id').value = desc.entityId || '';
    $('sc-corr-field').value = desc.fieldName || '';
    $('sc-corr-rev').value = Number.isSafeInteger(desc.revision) ? String(desc.revision) : '';
    $('sc-corr-value').value = desc.proposedValue ?? desc.currentValue ?? '';
    $('sc-corr-error').textContent = '';
    const confBox = $('sc-corr-conflict-box');
    if (confBox) { confBox.hidden = true; confBox.replaceChildren(); }
    renderCorrectionContext();
    if (!dlg.open) dlg.showModal();
  }

  async function withdrawFromCatalog(entityType, card) {
    const eid = entityType === 'person' ? card.person_id : card.company_id;
    const label = entityType === 'person' ? card.full_name : card.company_name;
    if (!eid) {
      setBanner(T('Identifiant manquant pour le retrait.', 'Missing record ID for withdrawal.'), 'warn');
      return;
    }
    const snap = currentContextSnapshot(currentCardKey(entityType, card));
    try {
      await req('/api/shared-catalog/withdrawals', postJson({
        entity_type: entityType,
        entity_id: eid,
        reason: 'Demande de retrait du catalogue commun',
      }));
      if (!sameQualityContext(snap)) return;
      setBanner(T(`Fiche retirée du catalogue commun : ${label}. Elle ne réapparaîtra plus lors des recherches ni réimports.`, `Record withdrawn from the shared catalog: ${label}. It will no longer appear in searches or re-imports.`), 'good');
      const curPage = state.searchResult?.page || 1;
      await runSearch(curPage, curPage > 1, true);
    } catch (e) {
      if (!sameQualityContext(snap)) return;
      setBanner(e.message, 'bad');
    }
  }

  function renderConflictsView() {
    const body = $('sc-conflicts-body');
    if (!body || !conflictsState) return;
    if (!sameQualityContext(conflictsState.snap)) {
      body.innerHTML = `<div class="sc-banner warn" role="alert">${esc(qualityContextChangedMsg())}</div>`;
      return;
    }
    if (conflictsState.status === 'loading') {
      body.innerHTML = `<p class="muted">${esc(T('Chargement des conflits…', 'Loading conflicts…'))}</p>`;
      return;
    }
    if (conflictsState.status === 'forbidden') {
      body.innerHTML = `<div class="sc-banner warn" role="alert">${esc(T('Accès refusé (403) : vous n’avez pas les droits pour consulter les conflits de cette équipe.', 'Access denied (403): you do not have permission to view conflicts for this team.'))}</div>`;
      return;
    }
    if (conflictsState.status === 'error') {
      body.innerHTML = `<div class="sc-banner bad" role="alert">${esc(T(`Service indisponible ou erreur lors du chargement des conflits : ${conflictsState.error}`, `Service unavailable or error loading conflicts: ${conflictsState.error}`))}</div>`
        + `<div><button type="button" class="btn btn-secondary btn-sm" id="sc-conflicts-retry">${esc(T('Réessayer', 'Retry'))}</button></div>`;
      if ($('sc-conflicts-retry')) $('sc-conflicts-retry').onclick = () => openConflictsDialog();
      return;
    }
    const items = conflictsState.items || [];
    if (!items.length) {
      body.innerHTML = `<div class="sc-empty-box"><strong>${esc(T('Aucun conflit en attente', 'No pending conflicts'))}</strong><p>${esc(T('Toutes les preuves partagées sont cohérentes.', 'All shared proofs are consistent.'))}</p></div>`;
      return;
    }
    body.innerHTML = `<p class="sc-drawer-note">${esc(T('Aucune résolution n’est appliquée automatiquement : choisissez une proposition pour ouvrir la correction humaine protégée.', 'No conflict is resolved automatically: choose a proposal to open the protected human correction dialog.'))}</p>`
      + items.map((c, ci) => {
        const verifiedStr = fmtDateHonest(c.verified_at);
        const canEdit = Boolean(c.entity_id) && Number.isSafeInteger(c.revision) && c.revision >= 1;
        const evs = Array.isArray(c.evidences) ? c.evidences : [];
        return `<article class="sc-conflict-card">
          <h3><span class="sc-badge accent">${esc(entityLabelFr(c.entity_type))}</span> <span data-no-i18n>${esc(c.entity_label || '')}</span> · ${esc(fieldLabelFr(c.field_name))}</h3>
          <div class="sc-conflict-current">
            <div><strong>${esc(T('Valeur retenue', 'Current value'))} :</strong> ${textOrMissing(c.current_value)} ${Number.isSafeInteger(c.revision) ? `<span class="sc-badge">rév. ${c.revision}</span>` : ''} ${c.locked_by_human ? `<span class="sc-badge good">${esc(T('Protégé (décision humaine)', 'Protected (human decision)'))}</span>` : ''}</div>
            <div class="sc-proof-meta"><span>${esc(verifiedStr ? `${T('Observation', 'Observed')} : ${verifiedStr}` : T('Date non renseignée', 'Date not provided'))}</span></div>
          </div>
          <ul class="sc-conflict-alts">${evs.length ? evs.map((ev, ei) => {
            const obs = fmtDateHonest(ev.observed_at);
            const pub = fmtDateHonest(ev.published_at);
            const src = sourceLabelHonest(ev.source_code, ev.source_name);
            return `<li class="sc-conflict-alt">
              <div><strong>${esc(T('Proposition', 'Candidate'))} :</strong> <span data-no-i18n>${esc(ev.value ?? '')}</span>${ev.original_value && ev.original_value !== ev.value ? ` <span class="sc-proof-meta">(${esc(T('Valeur d’origine', 'Original value'))} : <em data-no-i18n>${esc(ev.original_value)}</em>)</span>` : ''}${ev.is_human_override ? ` <span class="sc-badge good">${esc(T('Correction humaine', 'Human correction'))}</span>` : ''}</div>
              <div class="sc-proof-meta">
                <span>${esc(T('Source', 'Source'))} : ${esc(src)}</span>
                <span>${esc(obs ? `${T('Observation', 'Observed')} : ${obs}` : T('Date d’observation non renseignée', 'Observation date missing'))}</span>
                <span>${esc(pub ? `${T('Modifié source', 'Source modified')} : ${pub}` : T('Source non datée', 'Source undated'))}</span>
              </div>
              ${ev.evidence_url ? `<div class="sc-proof-meta">${renderSafeUrl(ev.evidence_url)}</div>` : ''}
              ${canEdit ? `<div><button type="button" class="btn btn-secondary btn-sm" data-conf-propose="${ci}:${ei}">${esc(T('Proposer cette valeur…', 'Propose this value…'))}</button></div>` : ''}
            </li>`;
          }).join('') : `<li class="sc-conflict-alt muted">${esc(T('Aucune alternative détaillée fournie par le serveur.', 'No detailed alternative provided by the server.'))}</li>`}</ul>
          ${canEdit ? `<div><button type="button" class="btn btn-ghost btn-sm" data-conf-custom="${ci}">${esc(T('Saisir une autre valeur…', 'Enter another value…'))}</button></div>` : `<p class="sc-drawer-note">${esc(T('Correction indisponible : identifiant ou révision absent.', 'Correction unavailable: missing ID or revision.'))}</p>`}
        </article>`;
      }).join('');

    body.querySelectorAll('[data-conf-propose]').forEach(btn => {
      btn.onclick = () => {
        if (!sameQualityContext(conflictsState.snap)) return;
        const [ci, ei] = btn.dataset.confPropose.split(':').map(Number);
        const c = items[ci];
        const ev = (c?.evidences || [])[ei];
        if (!c || !ev) return;
        openCorrectionDialog({
          entityType: c.entity_type,
          entityId: c.entity_id,
          entityLabel: c.entity_label || '',
          fieldName: c.field_name,
          currentValue: c.current_value || '',
          proposedValue: ev.value || '',
          revision: c.revision,
          lockedByHuman: Boolean(c.locked_by_human),
        });
      };
    });
    body.querySelectorAll('[data-conf-custom]').forEach(btn => {
      btn.onclick = () => {
        if (!sameQualityContext(conflictsState.snap)) return;
        const c = items[Number(btn.dataset.confCustom)];
        if (!c) return;
        openCorrectionDialog({
          entityType: c.entity_type,
          entityId: c.entity_id,
          entityLabel: c.entity_label || '',
          fieldName: c.field_name,
          currentValue: c.current_value || '',
          proposedValue: c.current_value || '',
          revision: c.revision,
          lockedByHuman: Boolean(c.locked_by_human),
        });
      };
    });
  }

  async function openConflictsDialog() {
    const dlg = $('sc-conflicts-dialog');
    const body = $('sc-conflicts-body');
    if (!dlg || !body) return;
    const reqSerial = ++conflictsSerial;
    const snap = currentContextSnapshot('conflicts');
    conflictsState = { snap, status: 'loading', items: [], error: '' };
    renderConflictsView();
    if (!dlg.open) dlg.showModal();
    try {
      const res = await req('/api/shared-catalog/conflicts');
      if (reqSerial !== conflictsSerial || !sameQualityContext(snap)) return;
      conflictsState = { snap, status: 'ready', items: Array.isArray(res.items) ? res.items : [], error: '' };
      renderConflictsView();
    } catch (e) {
      if (reqSerial !== conflictsSerial || !sameQualityContext(snap)) return;
      conflictsState = { snap, status: e.status === 403 ? 'forbidden' : 'error', items: [], error: e.message || '' };
      renderConflictsView();
    }
  }

  function renderSingleProofItem(p, idx, groupKey) {
    const obsStr = fmtDateHonest(p.observed_at);
    const pubStr = fmtDateHonest(p.published_at);
    const srcStr = sourceLabelHonest(p.source_code, p.source_name);
    const canCorrect = Boolean(p.entity_id) && Boolean(p.field_name) && Number.isSafeInteger(p.revision) && p.revision >= 1;
    const evs = Array.isArray(p.evidences) ? p.evidences : [];
    const origHtml = p.original_value && p.original_value !== p.field_value
      ? ` <span class="sc-proof-meta">(${esc(T('Valeur d’origine', 'Original value'))} : <em data-no-i18n>${esc(p.original_value)}</em>)</span>`
      : '';
    const humanBadge = p.locked_by_human
      ? `<span class="sc-badge good">${esc(T('Protégé (décision humaine)', 'Protected (human decision)'))}</span>`
      : `<span class="sc-badge">${esc(T('Non confirmé par un humain', 'Not human-confirmed'))}</span>`;
    const conflictBadge = p.conflict_status === 'conflict'
      ? `<span class="sc-badge warn">${esc(T('Conflit ouvert', 'Open conflict'))}</span>`
      : '';
    const evHtml = evs.length
      ? `<details class="sc-proof-evidences"><summary>${esc(T(`Historique des preuves (${evs.length})`, `Evidence history (${evs.length})`))}</summary><ul>`
        + evs.map(ev => {
          const eObs = fmtDateHonest(ev.observed_at);
          const ePub = fmtDateHonest(ev.published_at);
          return `<li><b data-no-i18n>${esc(ev.value ?? '')}</b> · ${esc(sourceLabelHonest(ev.source_code, ev.source_name))}`
            + ` · ${esc(eObs ? `${T('Observation', 'Observed')} : ${eObs}` : T('Non datée', 'Undated'))}`
            + ` · ${esc(ePub ? `${T('Modifié source', 'Source modified')} : ${ePub}` : T('Source non datée', 'Source undated'))}`
            + (ev.is_human_override ? ` · <em>${esc(T('Correction humaine', 'Human correction'))}</em>` : '')
            + (ev.evidence_url ? `<div>${renderSafeUrl(ev.evidence_url)}</div>` : '')
            + `</li>`;
        }).join('')
        + `</ul></details>`
      : '';
    return `<div class="sc-proof-item">
      <div class="sc-proof-top">
        <div><strong>${esc(fieldLabelFr(p.field_name))}</strong> : <b data-no-i18n>${esc(p.field_value ?? T('Non renseigné', 'Not provided'))}</b>${origHtml}</div>
        <div class="sc-proof-badges">${humanBadge}${conflictBadge}${Number.isSafeInteger(p.revision) ? `<span class="sc-badge">rév. ${p.revision}</span>` : ''}</div>
      </div>
      <div class="sc-proof-dates">
        <span><strong>${esc(T('Observation source', 'Source observation'))} :</strong> ${esc(obsStr || T('Non datée', 'Undated'))}</span>
        <span><strong>${esc(T('Modification source', 'Source modification'))} :</strong> ${esc(pubStr || T('Non indiquée par la source', 'Not provided by source'))}</span>
        <span><strong>${esc(T('Provenance', 'Source'))} :</strong> ${esc(srcStr)}</span>
      </div>
      ${p.evidence_url ? `<div class="sc-proof-meta">${esc(T('Lien source', 'Source link'))} : ${renderSafeUrl(p.evidence_url)}</div>` : ''}
      ${canCorrect ? `<div><button type="button" class="btn btn-ghost btn-sm" data-proof-correct="${esc(groupKey)}:${idx}">${esc(T('Corriger ce champ', 'Correct this field'))}</button></div>` : ''}
      ${evHtml}
    </div>`;
  }

  function renderProofsView() {
    const body = $('sc-proofs-body');
    if (!body || !proofsState) return;
    if (!sameQualityContext(proofsState.snap)) {
      body.innerHTML = `<div class="sc-banner warn" role="alert">${esc(qualityContextChangedMsg())}</div>`;
      return;
    }
    if (proofsState.status === 'loading') {
      body.innerHTML = `<p class="muted">${esc(T('Chargement des preuves par champ…', 'Loading field-level proofs…'))}</p>`;
      return;
    }
    if (proofsState.status === 'forbidden') {
      body.innerHTML = `<div class="sc-banner warn" role="alert">${esc(T('Accès refusé (403) : vous n’avez pas les droits pour consulter les sources de cette fiche.', 'Access denied (403): you do not have permission to view sources for this record.'))}</div>`;
      return;
    }
    if (proofsState.status === 'error') {
      body.innerHTML = `<div class="sc-banner bad" role="alert">${esc(T(`Service indisponible ou erreur lors du chargement des preuves : ${proofsState.error}`, `Service unavailable or error loading proofs: ${proofsState.error}`))}</div>`
        + `<div><button type="button" class="btn btn-secondary btn-sm" id="sc-proofs-retry">${esc(T('Réessayer', 'Retry'))}</button></div>`;
      if ($('sc-proofs-retry')) $('sc-proofs-retry').onclick = () => openProofsDialog(proofsState.entityType, proofsState.card);
      return;
    }

    const { entityType, card, proofs, siteRes, companyProofs, companyStatus, companyError } = proofsState;
    const isCompany = entityType === 'company';
    const editableMap = {};

    const buildGroup = (key, title, items, emptyText) => {
      editableMap[key] = items;
      return `<section class="sc-proof-group">
        <div class="sc-proof-group-head"><h3>${esc(title)}</h3><span class="sc-badge">${fmtNum(items.length)}</span></div>
        ${items.length ? items.map((p, i) => renderSingleProofItem(p, i, key)).join('') : `<p class="muted">${esc(emptyText)}</p>`}
      </section>`;
    };

    let groupsHtml = '';
    if (isCompany) {
      const compItems = proofs.filter(p => p.entity_type === 'company');
      const estItems = proofs.filter(p => p.entity_type === 'establishment');
      const curEstItems = card.establishment_id ? estItems.filter(p => p.entity_id === card.establishment_id) : [];
      const otherEstById = new Map();
      for (const p of estItems) {
        if (card.establishment_id && p.entity_id === card.establishment_id) continue;
        if (!otherEstById.has(p.entity_id)) otherEstById.set(p.entity_id, []);
        otherEstById.get(p.entity_id).push(p);
      }
      groupsHtml += buildGroup('company', T('Entreprise', 'Company'), compItems, T('Aucune preuve enregistrée pour l’entreprise.', 'No proofs recorded for the company.'));
      if (card.establishment_id) {
        groupsHtml += buildGroup('est_current', `${T('Établissement affiché', 'Displayed establishment')}${card.establishment_city ? ` · ${card.establishment_city}` : ''}`, curEstItems, T('Aucune preuve enregistrée pour cet établissement.', 'No proofs recorded for this establishment.'));
      }
      let oi = 0;
      for (const [otherId, list] of otherEstById.entries()) {
        const cityProof = list.find(x => x.field_name === 'city')?.field_value;
        groupsHtml += buildGroup(`est_other_${oi++}`, `${T('Autre établissement', 'Other establishment')}${cityProof ? ` · ${cityProof}` : ` (${otherId.slice(0, 8)})`}`, list, '');
      }
    } else {
      const personItems = proofs.filter(p => p.entity_type === 'person');
      const empItems = proofs.filter(p => p.entity_type === 'employment'
        && card.employment_id && p.entity_id === card.employment_id && p.field_name === 'title');
      groupsHtml += buildGroup('person', T('Personne', 'Person'), personItems, T('Aucune preuve enregistrée pour cette personne.', 'No proofs recorded for this person.'));
      groupsHtml += buildGroup('employment', T('Emploi / poste', 'Employment / role'), empItems,
        T('Aucune source disponible pour ce poste.', 'No source available for this role.'));
      if (card.company_id) {
        let compExtra = '';
        if (companyStatus === 'loading') compExtra = `<p class="muted">${esc(T('Chargement des sources de l’entreprise…', 'Loading company sources…'))}</p>`;
        else if (companyStatus === 'error') compExtra = `<div class="sc-banner bad" role="alert">${esc(companyError)}</div>`;
        else if (companyStatus === 'ready') {
          const cItems = (companyProofs || []).filter(p => p.entity_type === 'company');
          const eItems = (companyProofs || []).filter(p => p.entity_type === 'establishment');
          compExtra = buildGroup('linked_company', T('Entreprise employeur', 'Employer company'), cItems, T('Aucune preuve entreprise.', 'No company proofs.'));
          const sites = new Map();
          for (const item of eItems) {
            if (!item.entity_id) continue;
            if (!sites.has(item.entity_id)) sites.set(item.entity_id, []);
            sites.get(item.entity_id).push(item);
          }
          const heading = T('Établissements de l’employeur', 'Employer establishments');
          if (!sites.size) compExtra += buildGroup('linked_est', heading, [], T('Aucune preuve établissement.', 'No establishment proofs.'));
          let index = 0;
          for (const [id, items] of sites) {
            const city = items.find(item => item.field_name === 'city')?.field_value
              || (id === card.establishment_id && card.establishment_city) || id.slice(0, 8);
            compExtra += buildGroup(`linked_est_${index++}`, `${heading} · ${city}`, items, '');
          }
        } else {
          compExtra = `<button type="button" class="btn btn-secondary btn-sm" id="sc-proofs-load-company">${esc(T('Voir les sources de l’entreprise et du site', 'View company and site sources'))}</button>`;
        }
        groupsHtml += `<section class="sc-proof-group"><h3>${esc(T('Entreprise et site (à la demande)', 'Company and site (on demand)'))}</h3>${compExtra}</section>`;
      }
    }

  function isExploitableDomain(raw) {
    const s = String(raw || '').trim();
    if (!s || /\s/.test(s) || /^[a-z]+:\/\//i.test(s) && !/^https?:\/\//i.test(s)) return false;
    if (/^(javascript|data|file|vbscript):/i.test(s)) return false;
    const host = s.replace(/^https?:\/\//i, '').split('/')[0].split('?')[0].split('#')[0].trim();
    return Boolean(host) && host.includes('.') && /^[a-z0-9.\-:\[\]]+$/i.test(host) && !host.startsWith('.') && !host.endsWith('.');
  }

  function classifySiteAnalyzeResult(res) {
    const st = String(res?.status || '').toLowerCase();
    const dec = String(res?.decision || '').toLowerCase();
    const mode = res?.mode;
    if (mode !== 'preview' && mode !== 'apply') {
      return {
        tone: 'warn',
        heading: T('Mode inconnu · aucune écriture confirmée', 'Unknown mode · no write confirmed'),
        note: '',
      };
    }
    const writes = Number(res?.created || 0) + Number(res?.enriched || 0) + Number(res?.confirmed || 0);
    const hasConfirmedCounters = (res?.created !== undefined || res?.enriched !== undefined || res?.confirmed !== undefined || res?.unchanged !== undefined || res?.human_locked_preserved !== undefined);

    if (mode === 'preview') {
      const sub = res?.cache_hit || st === 'cache_hit'
        ? T('Résultat en cache · aucune nouvelle vérification', 'Cached result · no new website check')
        : st === 'blocked' ? T('Accès bloqué par le site', 'Access blocked by website')
        : st === 'domain_mismatch' ? T('Domaine incohérent', 'Domain mismatch')
        : st === 'needs_review' ? T('Vérification manuelle requise', 'Manual review required')
        : st === 'partial' ? T('Analyse partielle', 'Partial analysis')
        : st === 'deferred' ? T('Analyse différée', 'Analysis deferred')
        : st === 'skipped' ? T('Analyse ignorée', 'Analysis skipped')
        : st === 'error' ? T('Erreur lors de l’analyse', 'Analysis error')
        : st === 'ok' ? T('Analyse prête', 'Analysis ready')
        : T(`Statut inconnu (${res?.status || 'absent'})`, `Unknown status (${res?.status || 'missing'})`);
      return {
        tone: st === 'ok' ? 'accent' : (st === 'blocked' || st === 'domain_mismatch' || st === 'error' ? 'bad' : 'warn'),
        heading: T(`Aperçu sans écriture · ${sub}`, `Preview without write · ${sub}`),
        note: '',
      };
    }

    if (st === 'domain_mismatch' || dec === 'domain_mismatch') {
      return {
        tone: 'bad',
        heading: T('Domaine incohérent · aucune écriture appliquée', 'Domain mismatch · no write applied'),
        note: T('Le domaine observé ne correspond pas à la fiche. Aucune modification n’a été écrite.', 'The observed domain does not match this record. No change was written.'),
      };
    }
    if (st === 'blocked') {
      return {
        tone: 'bad',
        heading: T('Accès bloqué par le site · aucune écriture', 'Access blocked by website · no write'),
        note: T('Un blocage ne prouve aucun changement ni aucune confirmation du site.', 'A block does not prove any change or confirmation on the site.'),
      };
    }
    if (st === 'cache_hit' || (res?.cache_hit === true && st === 'ok' && writes === 0)) {
      return {
        tone: 'accent',
        heading: T('Résultat en cache · aucune nouvelle vérification du site', 'Cached result · no new website check'),
        note: T('Cette réponse provient du cache partagé et ne constitue pas une nouvelle visite du site.', 'This response came from shared cache and is not a fresh visit to the site.'),
      };
    }
    if (st === 'needs_review') {
      return {
        tone: 'warn',
        heading: T('Vérification manuelle requise avant application', 'Manual review required before applying'),
        note: T('Les éléments trouvés doivent être vérifiés par un humain avant toute écriture.', 'Found items must be reviewed by a human before any write.'),
      };
    }
    if (st === 'deferred') {
      const retryStr = fmtDateHonest(res?.next_retry_at);
      return {
        tone: 'warn',
        heading: T('Analyse différée', 'Analysis deferred'),
        note: retryStr ? T(`Prochaine tentative prévue : ${retryStr}.`, `Next scheduled attempt: ${retryStr}.`) : T('Aucune écriture confirmée.', 'No write confirmed.'),
      };
    }
    if (st === 'skipped') {
      return {
        tone: 'warn',
        heading: T('Analyse ignorée · aucune écriture', 'Analysis skipped · no write'),
        note: '',
      };
    }
    if (st === 'error') {
      return {
        tone: 'bad',
        heading: T('Erreur lors de l’analyse · aucune écriture confirmée', 'Analysis error · no write confirmed'),
        note: res?.error_message ? String(res.error_message) : '',
      };
    }
    if (st === 'partial') {
      return {
        tone: 'warn',
        heading: writes > 0
          ? T('Analyse partielle · écritures confirmées partielles', 'Partial analysis · partial confirmed writes')
          : T('Analyse partielle · aucune écriture confirmée', 'Partial analysis · no write confirmed'),
        note: T(
          `Pages consultées : ${fmtOptNum(res?.pages_fetched)} · Restreintes ignorées : ${fmtOptNum(res?.pages_skipped_restricted)} · Supprimées ignorées : ${fmtOptNum(res?.pages_skipped_deleted)} · En échec : ${fmtOptNum(res?.pages_failed)}.`,
          `Pages fetched: ${fmtOptNum(res?.pages_fetched)} · Restricted skipped: ${fmtOptNum(res?.pages_skipped_restricted)} · Deleted skipped: ${fmtOptNum(res?.pages_skipped_deleted)} · Failed: ${fmtOptNum(res?.pages_failed)}.`
        ),
      };
    }
    if (st === 'ok') {
      return {
        tone: 'good',
        heading: hasConfirmedCounters && writes > 0
          ? T('Appliqué au catalogue', 'Applied to catalog')
          : T('Analyse terminée (aucune écriture confirmée)', 'Analysis completed (no write confirmed)'),
        note: '',
      };
    }
    return {
      tone: 'warn',
      heading: T(`Statut inconnu (${res?.status || 'absent'}) · aucune écriture confirmée`, `Unknown status (${res?.status || 'missing'}) · no write confirmed`),
      note: '',
    };
  }
    const siteConnectorReady = state.connectors.some(c => c.code === 'company_website' && c.available);
    const domainExploitable = isExploitableDomain(card.domain);
    const activeTeamName = activeSession().teams?.find(t => t.team_id === activeSession().active_team_id)?.team_name || activeSession().active_team_id || '—';
    const siteActionsHtml = isCompany && siteConnectorReady
      ? (domainExploitable
        ? `<div class="sc-site-target-bar">`
          + `<span><strong>${esc(T('Entreprise', 'Company'))} :</strong> <span data-no-i18n>${esc(card.company_name || '—')}</span></span>`
          + `<span><strong>${esc(T('Domaine', 'Domain'))} :</strong> <span data-no-i18n>${esc(card.domain)}</span></span>`
          + `<span><strong>${esc(T('Équipe', 'Team'))} :</strong> <span data-no-i18n>${esc(activeTeamName)}</span></span>`
          + `</div>`
          + `<div class="sc-actions-group">`
          + `<button type="button" class="btn btn-secondary btn-sm" id="sc-site-preview-btn"${siteAnalyzeBusy ? ' disabled' : ''}>${esc(T('Aperçu sans écriture', 'Preview without write'))}</button>`
          + `<button type="button" class="btn btn-primary btn-sm" id="sc-site-apply-btn"${siteAnalyzeBusy ? ' disabled' : ''}>${esc(T('Appliquer la vérification du site', 'Apply website check'))}</button>`
          + `</div>`
        : `<p class="sc-drawer-note">${esc(T('Aucun domaine web exploitable pour vérifier le site. Les preuves existantes restent consultables.', 'No exploitable web domain to check the website. Existing proofs remain readable.'))}</p>`)
      : '';

    let siteHtml = '';
    if (proofsState.siteErrorKind === 'unknown_result') {
      siteHtml += `<section class="sc-proof-group sc-site-result">
        <div class="sc-banner warn" role="alert"><strong>${esc(T('Résultat inconnu', 'Unknown result'))}</strong> — ${esc(T('La connexion a été interrompue avant la réponse du serveur. Aucune nouvelle écriture n’est relancée automatiquement ; relisez les preuves pour vérifier l’état réel.', 'Connection was interrupted before the server responded. No new write is retried automatically; reload proofs to check the actual state.'))}</div>
        <div><button type="button" class="btn btn-secondary btn-sm" id="sc-site-reload-proofs-btn">${esc(T('Relire les preuves', 'Reload proofs'))}</button></div>
      </section>`;
    } else if (proofsState.siteErrorMsg) {
      siteHtml += `<section class="sc-proof-group sc-site-result">
        <div class="sc-banner bad" role="alert">${esc(proofsState.siteErrorMsg)}</div>
      </section>`;
    }
    if (siteRes) {
      const sCls = classifySiteAnalyzeResult(siteRes);
      const chs = Array.isArray(siteRes.changes) ? siteRes.changes : [];
      const ests = Array.isArray(siteRes.establishments) ? siteRes.establishments : [];
      const reloadWarnHtml = proofsState.siteProofsReloadError
        ? `<div class="sc-banner warn" role="alert">${esc(T(`Résultat d’analyse conservé, mais la relecture des preuves a échoué : ${proofsState.siteProofsReloadError}`, `Analysis result preserved, but reloading proofs failed: ${proofsState.siteProofsReloadError}`))}</div>`
          + `<div><button type="button" class="btn btn-secondary btn-sm" id="sc-site-reload-proofs-btn">${esc(T('Relire les preuves', 'Reload proofs'))}</button></div>`
        : '';
      const estHtml = ests.length
        ? `<div class="sc-site-est-list"><strong>${esc(T(`Établissements observés (${ests.length})`, `Observed establishments (${ests.length})`))}</strong>`
          + ests.map(es => (
              `<div class="sc-site-est-card">`
              + `<strong data-no-i18n>${esc(es.name || es.city || T('Établissement', 'Establishment'))}</strong>`
              + `<span>${esc([es.city, es.country_code || es.country].filter(Boolean).join(', ') || T('Lieu non renseigné', 'Location not provided'))}</span>`
              + (es.address ? `<span data-no-i18n>${esc(es.address)}</span>` : '')
              + (es.shared_phone ? `<span data-no-i18n>${esc(T('Standard', 'Switchboard'))} : ${esc(es.shared_phone)}</span>` : '')
              + `</div>`
            )).join('')
          + `<p class="sc-drawer-note">${esc(T('Aucun décideur n’est créé à partir d’un standard ou d’un e-mail générique.', 'No decision-maker is created from a switchboard phone or generic email.'))}</p></div>`
        : '';
      const chRows = chs.length
        ? chs.map(ch => (
            `<div class="sc-proof-item">
              <div><strong>${esc(ch.field_label || fieldLabelFr(ch.field_name))}</strong> · <span class="sc-badge">${esc(changeStatusLabel(ch.status))}</span></div>
              <div><span data-no-i18n>${esc(ch.before || '—')}</span> → <b data-no-i18n>${esc(ch.after || '—')}</b>${ch.original_value && ch.original_value !== ch.after ? ` (${esc(T('Valeur d’origine', 'Original value'))} : <em data-no-i18n>${esc(ch.original_value)}</em>)` : ''}</div>
              <div class="sc-proof-meta">
                ${ch.evidence_url ? `<span>${renderSafeUrl(ch.evidence_url)}</span>` : ''}
                <span>${esc(fmtDateHonest(ch.published_at) ? `${T('Modifié source', 'Source modified')} : ${fmtDateHonest(ch.published_at)}` : T('Source non datée', 'Source undated'))}</span>
                ${fmtDateHonest(ch.observed_at) ? `<span>${esc(T('Observation', 'Observed'))} : ${esc(fmtDateHonest(ch.observed_at))}</span>` : ''}
              </div>
            </div>`
          )).join('')
        : `<p class="muted">${esc(T('Aucune modification détectée sur le site.', 'No changes detected on the website.'))}</p>`;
      siteHtml += `<section class="sc-proof-group sc-site-result">
        <div class="sc-site-result-head"><h3>${esc(T('Résultat de la vérification', 'Verification result'))}</h3><span class="sc-badge ${sCls.tone}">${esc(sCls.heading)}</span></div>
        ${reloadWarnHtml}
        ${sCls.note ? `<p class="sc-drawer-note">${esc(sCls.note)}</p>` : ''}
        ${siteRes.decision_reason ? `<p>${esc(siteRes.decision_reason)}</p>` : ''}
        <div class="sc-site-counters">
          <span>${esc(T('Créés', 'Created'))} : <b>${fmtOptNum(siteRes.created)}</b></span>
          <span>${esc(T('Complétés', 'Enriched'))} : <b>${fmtOptNum(siteRes.enriched)}</b></span>
          <span>${esc(T('Confirmés', 'Confirmed'))} : <b>${fmtOptNum(siteRes.confirmed)}</b></span>
          <span>${esc(T('Inchangés', 'Unchanged'))} : <b>${fmtOptNum(siteRes.unchanged)}</b></span>
          <span>${esc(T('Protégés', 'Protected'))} : <b>${fmtOptNum(siteRes.human_locked_preserved)}</b></span>
          <span>${esc(T('Conflits', 'Conflicts'))} : <b>${fmtOptNum(siteRes.conflicts)}</b></span>
        </div>
        ${estHtml}
        <div class="sc-diff-list">${chRows}</div>
      </section>`;
    }

    body.innerHTML = `<div class="sc-subcard">
      <h3 data-no-i18n>${esc(card.company_name || card.full_name || '')}${card.domain ? ` · ${esc(card.domain)}` : ''}</h3>
      <p class="sc-drawer-note">${esc(T('Aucune note privée ni donnée d’une autre équipe n’est exposée ici. Les dates d’observation ne constituent pas une confirmation humaine.', 'No private notes or other team data are exposed here. Observation dates do not constitute human confirmation.'))}</p>
      ${siteActionsHtml}
    </div>${groupsHtml}${siteHtml}`;

    body.querySelectorAll('[data-proof-correct]').forEach(btn => {
      btn.onclick = () => {
        if (!sameQualityContext(proofsState.snap)) return;
        const [gKey, idxStr] = btn.dataset.proofCorrect.split(':');
        const p = (editableMap[gKey] || [])[Number(idxStr)];
        if (!p) return;
        let label = card.company_name || '';
        if (p.entity_type === 'person' || p.entity_type === 'employment') {
          label = [card.full_name, card.company_name].filter(Boolean).join(' · ');
        } else if (p.entity_type === 'establishment') {
          const city = editableMap[gKey].find(item => item.field_name === 'city')?.field_value
            || (p.entity_id === card.establishment_id && card.establishment_city);
          label = [label, city, p.entity_id.slice(0, 8)].filter(Boolean).join(' · ');
        }
        openCorrectionDialog({
          entityType: p.entity_type,
          entityId: p.entity_id,
          entityLabel: label,
          fieldName: p.field_name,
          currentValue: p.field_value || '',
          proposedValue: p.field_value || '',
          revision: p.revision,
          lockedByHuman: Boolean(p.locked_by_human),
          card,
        });
      };
    });

    if ($('sc-proofs-load-company')) {
      $('sc-proofs-load-company').onclick = async () => {
        const mySerial = ++proofsSerial;
        const snap = proofsState.snap;
        proofsState.companyStatus = 'loading';
        proofsState.companyError = '';
        renderProofsView();
        try {
          const r = await req(`/api/shared-catalog/entities/company/${encodeURIComponent(card.company_id)}/proofs`);
          if (mySerial !== proofsSerial || !sameQualityContext(snap)) return;
          proofsState.companyProofs = Array.isArray(r.items) ? r.items : [];
          proofsState.companyStatus = 'ready';
          renderProofsView();
        } catch (err) {
          if (mySerial !== proofsSerial || !sameQualityContext(snap)) return;
          proofsState.companyStatus = 'error';
          proofsState.companyError = err.message || '';
          renderProofsView();
        }
      };
    }

    if ($('sc-site-reload-proofs-btn')) {
      $('sc-site-reload-proofs-btn').onclick = async () => {
        const myReloadSerial = ++proofsSerial;
        const snap = proofsState.snap;
        const reloadBtn = $('sc-site-reload-proofs-btn');
        if (reloadBtn) reloadBtn.disabled = true;
        try {
          const eid = isCompany ? card.company_id : card.person_id;
          const updatedProofs = await req(`/api/shared-catalog/entities/${encodeURIComponent(entityType)}/${encodeURIComponent(eid)}/proofs`);
          if (myReloadSerial !== proofsSerial || !sameQualityContext(snap)) return;
          proofsState.proofs = Array.isArray(updatedProofs.items) ? updatedProofs.items : [];
          proofsState.siteProofsReloadError = '';
          if (proofsState.siteErrorKind === 'unknown_result') proofsState.siteErrorKind = '';
          renderProofsView();
        } catch (err) {
          if (myReloadSerial !== proofsSerial || !sameQualityContext(snap)) return;
          proofsState.siteProofsReloadError = err.message || T('Erreur réseau', 'Network error');
          renderProofsView();
        }
      };
    }

    const runSite = async (mode) => {
      if (siteAnalyzeBusy) return;
      const mySiteSerial = ++siteAnalyzeSerial;
      const snap = proofsState.snap;
      if (!sameQualityContext(snap)) {
        proofsState.siteErrorMsg = qualityContextChangedMsg();
        renderProofsView();
        return;
      }
      siteAnalyzeBusy = true;
      ++proofsSerial;
      proofsState.siteRes = null;
      proofsState.siteErrorKind = '';
      proofsState.siteErrorMsg = '';
      proofsState.siteProofsReloadError = '';
      const previewBtn = $('sc-site-preview-btn');
      const applyBtn = $('sc-site-apply-btn');
      if (previewBtn) previewBtn.disabled = true;
      if (applyBtn) applyBtn.disabled = true;
      let sres;
      try {
        // Strict SiteAnalyzeRequest contract (extra="forbid"): zero private notes or personal contacts.
        sres = await req('/api/shared-catalog/sites/analyze', postJson({
          company_id: card.company_id,
          company_name: card.company_name,
          domain: card.domain,
          hq_country: card.hq_country || undefined,
          mode,
          force: false,
          expected_team_id: snap.teamId,
        }));
      } catch (err) {
        if (mySiteSerial !== siteAnalyzeSerial || !sameQualityContext(snap)) return;
        siteAnalyzeBusy = false;
        if (isTransportOrRetryableError(err)) {
          proofsState.siteErrorKind = 'unknown_result';
          proofsState.siteErrorMsg = '';
        } else {
          proofsState.siteErrorKind = 'error';
          proofsState.siteErrorMsg = err.message || T('Erreur lors de l’analyse du site.', 'Error analyzing the website.');
        }
        renderProofsView();
        return;
      }
      if (mySiteSerial !== siteAnalyzeSerial || !sameQualityContext(snap)) return;
      if (sres?.mode !== mode) {
        siteAnalyzeBusy = false;
        proofsState.siteErrorKind = 'unknown_result';
        renderProofsView();
        return;
      }
      proofsState.siteRes = sres;
      try {
        const eid = card.company_id;
        const updatedProofs = await req(`/api/shared-catalog/entities/${encodeURIComponent(entityType)}/${encodeURIComponent(eid)}/proofs`);
        if (mySiteSerial !== siteAnalyzeSerial || !sameQualityContext(snap)) return;
        proofsState.proofs = Array.isArray(updatedProofs.items) ? updatedProofs.items : [];
        proofsState.siteProofsReloadError = '';
      } catch (reloadErr) {
        if (mySiteSerial !== siteAnalyzeSerial || !sameQualityContext(snap)) return;
        proofsState.siteProofsReloadError = reloadErr.message || T('Erreur réseau', 'Network error');
      }
      siteAnalyzeBusy = false;
      renderProofsView();
      if (mode === 'apply' && String(sres?.status || '').toLowerCase() === 'ok' && !proofsState.siteProofsReloadError) {
        const curPage = state.searchResult?.page || 1;
        await runSearch(curPage, curPage > 1, true);
        refreshStatusAndOverview();
      }
    };
    if ($('sc-site-preview-btn')) $('sc-site-preview-btn').onclick = () => runSite('preview');
    if ($('sc-site-apply-btn')) $('sc-site-apply-btn').onclick = () => runSite('apply');
  }

  async function openProofsDialog(entityType, card) {
    const dlg = $('sc-proofs-dialog');
    const body = $('sc-proofs-body');
    if (!dlg || !body || !card) return;
    const eid = entityType === 'company' ? card.company_id : card.person_id;
    const reqSerial = ++proofsSerial;
    const snap = currentContextSnapshot(currentCardKey(entityType, card));
    if (!eid) {
      proofsState = { snap, entityType, card, status: 'error', proofs: [], siteRes: null, error: T('Identifiant de la fiche absent.', 'Missing record ID.') };
      renderProofsView();
      if (!dlg.open) dlg.showModal();
      return;
    }
    proofsState = {
      snap,
      entityType,
      card,
      status: 'loading',
      proofs: [],
      siteRes: null,
      companyProofs: null,
      companyStatus: 'idle',
      companyError: '',
      error: '',
    };
    renderProofsView();
    if (!dlg.open) dlg.showModal();

    try {
      const res = await req(`/api/shared-catalog/entities/${encodeURIComponent(entityType)}/${encodeURIComponent(eid)}/proofs`);
      if (reqSerial !== proofsSerial || !sameQualityContext(snap)) return;
      proofsState.proofs = Array.isArray(res.items) ? res.items : [];
      proofsState.status = 'ready';
      renderProofsView();
    } catch (e) {
      if (reqSerial !== proofsSerial || !sameQualityContext(snap)) return;
      proofsState.status = e.status === 403 ? 'forbidden' : 'error';
      proofsState.error = e.message || '';
      renderProofsView();
    }
  }

  // ── 6-Step Import Wizard (Gemini 05 hardened) ──────────────────────────────

  let importSession = null, fileRead = 0, previewSerial = 0, commitBusy = false;
  let resumeImportAfterConnect = false, lastImportTrigger = null, openingNextImportDialog = false;

  const TARGET_SCOPE_FALLBACK = {
    ignore: 'none',
    company_name: 'shared',
    domain: 'shared',
    website: 'shared',
    hq_country: 'shared',
    registry_scheme: 'shared',
    registry_id: 'shared',
    industry: 'shared',
    work_country: 'shared',
    work_city: 'shared',
    address: 'shared',
    company_phone: 'shared',
    full_name: 'shared',
    first_name: 'shared',
    last_name: 'shared',
    title: 'shared',
    email: 'shared',
    linkedin: 'shared',
    phone: 'private',
    notes: 'private',
    custom_private: 'private',
  };

  function presetLabel(code) {
    const map = {
      apollo: T('Apollo détecté', 'Apollo detected'),
      snov: T('Snov.io détecté', 'Snov.io detected'),
      explee: T('Explee détecté', 'Explee detected'),
      generic: T('Format générique', 'Generic format'),
    };
    return map[code] || code || T('Format générique', 'Generic format');
  }

  function destLabel(kind) {
    const map = {
      mixed: T('Mixte (Entreprises + Contacts)', 'Mixed (Companies + Contacts)'),
      companies: T('Entreprises uniquement', 'Companies only'),
      contacts: T('Contacts uniquement', 'Contacts only'),
    };
    return map[kind] || kind || '—';
  }

  function strategyLabel(code) {
    const map = {
      fill_empty: T('Compléter les champs vides', 'Fill empty fields'),
      skip_duplicates: T('Ignorer les doublons', 'Skip duplicates'),
      propose_newer: T('Proposer les mises à jour plus récentes', 'Propose newer updates'),
    };
    return map[code] || code || '—';
  }

  function targetFieldScope(key) {
    const fields = state.wizParsed?.target_fields || [];
    const found = fields.find(f => f.key === key);
    return found?.scope || TARGET_SCOPE_FALLBACK[key] || (key === 'ignore' ? 'none' : 'shared');
  }

  function targetFieldLabel(key, fallback) {
    const enMap = {
      ignore: 'Ignore this column',
      company_name: 'Company name',
      domain: 'Company domain',
      website: 'Website',
      hq_country: 'HQ country',
      registry_scheme: 'Legal ID type (ICE/BCE/SIREN/IDE)',
      registry_id: 'Legal ID (ICE, RC, SIREN, BCE, IDE)',
      industry: 'Industry',
      work_country: 'Work country',
      work_city: 'Work city',
      address: 'Establishment address',
      company_phone: 'Company switchboard phone',
      full_name: 'Full name',
      first_name: 'First name',
      last_name: 'Last name',
      title: 'Title / Role',
      email: 'Work email',
      linkedin: 'LinkedIn profile',
      phone: 'Direct phone (team private)',
      notes: 'Private notes (team)',
      custom_private: 'Private custom field (team)',
    };
    const frMap = {
      ignore: 'Ignorer cette colonne',
      company_name: 'Entreprise (nom)',
      domain: 'Domaine entreprise',
      website: 'Site web',
      hq_country: 'Pays du siège',
      registry_scheme: 'Type identifiant légal (ICE/BCE/SIREN/IDE)',
      registry_id: 'Identifiant légal (ICE, RC, SIREN, BCE, IDE)',
      industry: 'Secteur d’activité',
      work_country: 'Pays du lieu de travail',
      work_city: 'Ville du lieu de travail',
      address: 'Adresse établissement',
      company_phone: 'Standard entreprise',
      full_name: 'Nom complet du décideur',
      first_name: 'Prénom',
      last_name: 'Nom de famille',
      title: 'Poste / Fonction',
      email: 'E-mail professionnel',
      linkedin: 'Profil LinkedIn',
      phone: 'Téléphone direct (privé équipe)',
      notes: 'Notes privées (équipe)',
      custom_private: 'Champ personnalisé privé (équipe)',
    };
    if ((window.sellbirdI18n?.lang || 'fr') === 'en') {
      return enMap[key] || fallback || key;
    }
    return fallback || frMap[key] || key;
  }

  function previewFieldLabel(key) {
    const map = {
      company_name: T('Entreprise', 'Company'),
      domain: T('Domaine', 'Domain'),
      website: T('Site web', 'Website'),
      hq_country: T('Pays du siège', 'HQ country'),
      registry_scheme: T('Type ID légal', 'Legal ID type'),
      registry_id: T('ID légal', 'Legal ID'),
      industry: T('Secteur', 'Industry'),
      work_country: T('Pays de travail', 'Work country'),
      work_city: T('Ville de travail', 'Work city'),
      address: T('Adresse', 'Address'),
      company_phone: T('Standard entreprise', 'Company phone'),
      full_name: T('Nom complet', 'Full name'),
      first_name: T('Prénom', 'First name'),
      last_name: T('Nom', 'Last name'),
      title: T('Poste', 'Title'),
      email: T('E-mail pro', 'Work email'),
      linkedin: 'LinkedIn',
      phone: T('Téléphone direct (privé)', 'Direct phone (private)'),
      notes: T('Notes privées', 'Private notes'),
      custom_fields: T('Champs privés', 'Private fields'),
    };
    return map[key] || fieldLabelFr(key);
  }

  function scopeBadgeHtml(scope) {
    if (scope === 'private') {
      return `<span class="sc-wiz-scope-pill private">${esc(T('Privé équipe', 'Team private'))}</span>`;
    }
    if (scope === 'shared') {
      return `<span class="sc-wiz-scope-pill shared">${esc(T('Catalogue commun', 'Shared catalog'))}</span>`;
    }
    return `<span class="sc-wiz-scope-pill ignore">${esc(T('Ignoré', 'Ignored'))}</span>`;
  }

  function renderWizardTeamBar() {
    const bar = $('sc-wiz-team-bar');
    if (!bar) return;
    if (!importSession) {
      bar.className = 'sc-wiz-team-bar';
      bar.textContent = '';
      return;
    }
    const stale = !sameDestination(importSession);
    const sess = activeSession();
    const roleLbl = sess.active_team_role ? roleLabelFr(sess.active_team_role) : '';
    const email = sess.email || '';
    if (stale) {
      bar.className = 'sc-wiz-team-bar is-stale';
      bar.innerHTML = `<strong>${esc(changedDestination())}</strong>`;
      return;
    }
    bar.className = 'sc-wiz-team-bar';
    bar.innerHTML = `<span><strong>${esc(T('Équipe cible', 'Target team'))} :</strong> <span data-no-i18n>${esc(importSession.teamName)}</span>`
      + `${roleLbl ? ` · ${esc(roleLbl)}` : ''}${email ? ` · <span data-no-i18n>${esc(email)}</span>` : ''}</span>`
      + `<span>${esc(T('Transfert vers le serveur uniquement à l’aperçu (étape 2 → 3).', 'Rows are sent to the server only on preview (step 2 → 3).'))}</span>`;
  }

  function restoreImportFocus() {
    const el = lastImportTrigger;
    lastImportTrigger = null;
    if (el && el.isConnected && typeof el.focus === 'function') {
      setTimeout(() => {
        if (el.isConnected && !$('import-choice')?.open && !$('sc-import-wizard')?.open && !$('dir-uploader')?.open) {
          el.focus({preventScroll: true});
        }
      }, 0);
    }
  }

  function applyImportChoiceState() {
    const choice = $('import-choice');
    const sess = activeSession();
    const teamId = state.status?.authenticated && sess.active_team_id;
    const teamName = sess.teams?.find(t => t.team_id === teamId)?.team_name || teamId;
    const roleLabel = sess.active_team_role ? roleLabelFr(sess.active_team_role) : '';
    const epoch = state.contextEpoch;
    $('import-team').disabled = !teamId;
    $('import-team').textContent = teamId
      ? `${T('Base partagée', 'Shared base')} · ${teamName}${roleLabel ? ' (' + roleLabel + ')' : ''}`
      : T('Base partagée', 'Shared base');
    $('import-team-hint').textContent = teamId
      ? T(
        'CSV, Excel (.xlsx) ou TXT/TSV · Les lignes retenues seront transmises au serveur à l’étape d’aperçu (2 → 3) pour vérification avant confirmation.',
        'CSV, Excel (.xlsx) or TXT/TSV · Selected rows are sent to the server at the preview step (2 → 3) for verification before confirmation.'
      )
      : getConnectionStateKind(state.status) === 'forbidden'
        ? T('Accès refusé (403) pour cette équipe. Ouvrez les réglages ou changez de compte.', 'Access denied (403) for this team. Open Settings or switch account.')
        : getConnectionStateKind(state.status) === 'server_absent'
          ? T('Serveur d’équipe non configuré. Vous pouvez importer vos CSV dans Ma base privée hors connexion.', 'Team server not configured. You can import CSV files into My private base offline.')
          : T('Ouvrez l’espace partagé pour vérifier votre connexion et choisir une équipe.', 'Open the shared workspace to check your connection and choose a team.');
    $('import-connect').hidden = !!teamId;
    $('import-connect').textContent = getConnectionStateKind(state.status) === 'server_absent'
      ? T('Configurer le serveur', 'Configure server')
      : T('Accéder à la connexion', 'Go to connection');
    $('import-team').onclick = () => {
      if (!teamId || !state.status?.authenticated || activeSession().active_team_id !== teamId || state.contextEpoch !== epoch) {
        openingNextImportDialog = true;
        choice.close();
        openingNextImportDialog = false;
        openImportWizard();
        return;
      }
      resumeImportAfterConnect = false;
      openingNextImportDialog = true;
      choice.close();
      openingNextImportDialog = false;
      importSession = {teamId, epoch, teamName};
      $('sc-wiz-title').textContent = `${T('Importer', 'Import')} · ${teamName}`;
      startSharedImport();
    };
  }
  function openImportWizard() {
    const choice = $('import-choice');
    if (!$('import-choice').open && !$('sc-import-wizard').open && !$('dir-uploader')?.open) {
      lastImportTrigger = document.activeElement;
    }
    applyImportChoiceState();
    choice.showModal();
    // Direct start from Contacts/Today before Prospection was opened: check status only (never reads any file).
    if (!state.status) {
      refreshStatusAndOverview().then(() => {
        if (choice.open) applyImportChoiceState();
      }).catch(() => {});
    }
  }

  function sameDestination(session) {
    return session && session === importSession && $('sc-import-wizard').open &&
      state.status?.authenticated && session.teamId === activeSession().active_team_id &&
      session.epoch === state.contextEpoch;
  }
  const changedDestination = () => T(
    'La session ou l’équipe a changé. Fermez et choisissez à nouveau la destination.',
    'The session or team has changed. Close and choose the destination again.'
  );
  function startSharedImport() {
    const dlg = $('sc-import-wizard');
    if (!dlg) return;
    invalidateWizardPreview();
    setWizardError('');
    for (const key of ['raw-preview', 'mapping-body', 'mapping-summary', 'mapping-alerts', 'row-review',
                       'preview-meta', 'shared-preview', 'private-preview', 'exclusions',
                       'confirm-recap', 'country-summary', 'final-summary', 'error-rows', 'history',
                       'list-select', 'pre-list-select', 'sheet']) {
      const el = $('sc-wiz-' + key);
      if (el) el.replaceChildren();
    }
    if ($('sc-wiz-mapping-alerts')) $('sc-wiz-mapping-alerts').hidden = true;
    $('sc-wiz-sheet-wrap').hidden = true;
    $('sc-wiz-list-new').value = '';
    if ($('sc-wiz-pre-list-new')) $('sc-wiz-pre-list-new').value = '';
    $('sc-wiz-dest').value = state.wizDestination = 'mixed';
    if ($('sc-wiz-pre-dest')) $('sc-wiz-pre-dest').value = 'mixed';
    document.querySelector('input[name="sc-wiz-strategy"][value="fill_empty"]').checked = true;
    state.wizStrategy = 'fill_empty';
    state.wizTemplates = [];
    state.wizBatches = [];
    state.wizRepeatedHeaders = [];
    state.wizAckRepeatedHeaders = new Set();
    state.wizLocalRows = [];
    state.wizExcludedRows = new Set();
    state.wizRowSelectionLimited = false;
    state.wizCommitInterrupted = false;
    renderWizardTemplates();
    state.wizStep = 1;
    state.wizFileName = '';
    state.wizFileB64 = '';
    state.wizParsed = null;
    state.wizMapping = {};
    state.wizPreview = null;
    state.wizCommit = null;
    state.wizIdempotencyKey = '';
    if ($('sc-wiz-file')) $('sc-wiz-file').value = '';
    if ($('sc-wiz-confirm-chk')) $('sc-wiz-confirm-chk').checked = false;
    dlg.showModal();
    renderWizard();
    if (state.status?.authenticated && activeSession().active_team_id) {
      loadWizardTeamMetadata();
    }
  }

  async function loadWizardTeamMetadata() {
    const session = importSession;
    try {
      const [tplRes, batchRes, listRes] = await Promise.all([
        req('/api/shared-catalog/imports/templates').catch(() => ({items: []})),
        req('/api/shared-catalog/imports/batches').catch(() => ({items: []})),
        req('/api/shared-catalog/lists').catch(() => ({items: []})),
      ]);
      if (!sameDestination(session)) return;
      state.wizTemplates = tplRes.items || [];
      state.wizBatches = batchRes.items || [];
      state.lists = listRes.items || [];
      populateListDropdowns();
      renderWizardTemplates();
      renderWizardHistory();
    } catch {}
  }

  function renderWizardTemplates() {
    const sel = $('sc-wiz-tpl-select');
    if (!sel) return;
    sel.innerHTML = `<option value="">${esc(T('Modèle de correspondance de l’équipe…', 'Team mapping template…'))}</option>`
      + state.wizTemplates.map(t => `<option value="${esc(t.id)}">${esc(t.name)} (${esc(destLabel(t.destination_kind))})</option>`).join('');
  }

  function renderWizardHistory() {
    const box = $('sc-wiz-history');
    if (!box) return;
    if (!state.wizBatches.length) {
      box.innerHTML = `<p class="muted">${esc(T('Aucun lot importé pour cette équipe.', 'No imported batches for this team yet.'))}</p>`;
      return;
    }
    box.innerHTML = `<div class="sc-table-wrap"><table class="sc-table">
      <thead><tr>
        <th>${esc(T('Date', 'Date'))}</th>
        <th>${esc(T('Fichier', 'File'))}</th>
        <th>${esc(T('Format / Source', 'Format / Source'))}</th>
        <th>${esc(T('Bilan', 'Summary'))}</th>
        <th>${esc(T('Statut', 'Status'))}</th>
        <th>${esc(T('Action', 'Action'))}</th>
      </tr></thead>
      <tbody>${state.wizBatches.map(b => {
        const c = b.counters || {};
        const cancelled = b.status === 'cancelled';
        return `<tr>
          <td>${esc(fmtDateTime(b.created_at))}</td>
          <td data-no-i18n><b>${esc(b.file_name)}</b><span class="sc-cell-sub">${esc(b.list_name || T('Sans liste', 'No list'))}</span></td>
          <td>${esc((b.file_format || '').toUpperCase())} · ${esc(sourceLabelFr(b.source_code))}</td>
          <td>${esc(T('Créés', 'Created'))} : ${fmtOptNum(c.created)} · ${esc(T('Complétés', 'Enriched'))} : ${fmtOptNum(c.enriched)} · ${esc(T('Doublons', 'Duplicates'))} : ${fmtOptNum(c.duplicates)} · ${esc(T('Erreurs', 'Errors'))} : ${fmtOptNum(c.errors)}</td>
          <td><span class="sc-badge ${cancelled ? 'warn' : 'good'}">${esc(cancelled ? T('Annulé', 'Cancelled') : T('Validé', 'Committed'))}</span></td>
          <td>${cancelled ? '—' : `<button type="button" class="btn btn-ghost btn-sm" data-cancel-batch="${esc(b.batch_id)}">${esc(T('Annuler ce lot', 'Cancel batch'))}</button>`}</td>
        </tr>`;
      }).join('')}</tbody>
    </table></div>`;
    box.querySelectorAll('[data-cancel-batch]').forEach(btn => {
      btn.onclick = async () => {
        const session = importSession;
        if (!sameDestination(session)) return setWizardError(changedDestination(), 'bad');
        btn.disabled = true;
        try {
          const r = await req(`/api/shared-catalog/imports/batches/${encodeURIComponent(btn.dataset.cancelBatch)}/cancel`, postJson({}));
          if (!sameDestination(session)) return;
          setWizardError(
            T(
              `Lot annulé : ${fmtOptNum(r.reverted_fields)} champ(s) annulé(s), ${fmtOptNum(r.preserved_later_edits)} modification(s) ultérieure(s) préservée(s).`,
              `Batch cancelled: ${fmtOptNum(r.reverted_fields)} field(s) reverted, ${fmtOptNum(r.preserved_later_edits)} later edit(s) preserved.`
            ),
            'good'
          );
          await loadWizardTeamMetadata();
          refreshStatusAndOverview();
        } catch (e) {
          if (!sameDestination(session)) return;
          setWizardError(
            T(
              `Annulation non confirmée par le serveur : ${e.message}`,
              `Cancellation not confirmed by the server: ${e.message}`
            ),
            'bad'
          );
          btn.disabled = false;
        }
      };
    });
  }

  function setWizardError(msg, tone = 'bad') {
    const el = $('sc-wiz-status');
    if (!el) return;
    el.className = 'sc-banner' + (msg ? ' ' + tone : '');
    el.textContent = msg || '';
  }

  function foldHeaderKey(text) {
    return String(text || '')
      .normalize('NFKD')
      .replace(/[\u0300-\u036f]/g, '')
      .replace(/’/g, "'")
      .replace(/[_-]/g, ' ')
      .replace(/\s+/g, ' ')
      .trim()
      .toLowerCase();
  }

  function computeRepeatedHeaders(parsed) {
    if (!parsed || !Array.isArray(parsed.headers)) return [];
    const headerIdx = Math.max(0, (parsed.header_row || 1) - 1);
    const rawRow = Array.isArray(parsed.raw_preview_rows) && Array.isArray(parsed.raw_preview_rows[headerIdx])
      ? parsed.raw_preview_rows[headerIdx]
      : null;
    const groups = new Map();
    parsed.headers.forEach((h, i) => {
      const base = rawRow
        ? (String(rawRow[i] || '').trim() || `Colonne ${i + 1}`)
        : String(h || '').replace(/\s+\(\d+\)$/, '').trim();
      const norm = foldHeaderKey(base);
      if (!groups.has(norm)) {
        groups.set(norm, {raw_label: base, normalized: norm, positions: [], headers: []});
      }
      const g = groups.get(norm);
      g.positions.push(i + 1);
      g.headers.push(h);
    });
    return [...groups.values()].filter(g => g.positions.length > 1);
  }

  function evaluateMappingValidation() {
    const parsed = state.wizParsed;
    if (!parsed || !Array.isArray(parsed.headers)) {
      return {ok: false, errors: [], warnings: [], repeatedPending: [], conflictCols: new Set(), repeatedCols: new Set(), sharedCount: 0, privateCount: 0, ignoredCount: 0};
    }
    const targetToCols = new Map();
    const conflictCols = new Set();
    let sharedCount = 0;
    let privateCount = 0;
    let ignoredCount = 0;
    let mappedCount = 0;

    parsed.headers.forEach(col => {
      const target = state.wizMapping[col] || 'ignore';
      if (target === 'ignore') {
        ignoredCount++;
        return;
      }
      mappedCount++;
      const scope = targetFieldScope(target);
      if (scope === 'private') privateCount++;
      else sharedCount++;
      if (!targetToCols.has(target)) targetToCols.set(target, []);
      targetToCols.get(target).push(col);
    });

    const errors = [];
    for (const [target, cols] of targetToCols.entries()) {
      if (target === 'custom_private' || cols.length < 2) continue;
      cols.forEach(c => conflictCols.add(c));
      errors.push(T(
        `Plusieurs colonnes (${cols.join(', ')}) pointent vers « ${targetFieldLabel(target)} ». Choisissez une seule colonne ou sélectionnez Ignorer.`,
        `Multiple columns (${cols.join(', ')}) map to "${targetFieldLabel(target)}". Keep one column or select Ignore.`
      ));
    }

    const hasFull = targetToCols.has('full_name');
    const hasParts = targetToCols.has('first_name') || targetToCols.has('last_name');
    if (hasFull && hasParts) {
      for (const k of ['full_name', 'first_name', 'last_name']) {
        (targetToCols.get(k) || []).forEach(c => conflictCols.add(c));
      }
      errors.push(T(
        'Conflit : « Nom complet » ne peut pas être combiné avec « Prénom » ou « Nom ». Choisissez l’un ou l’autre.',
        'Conflict: "Full name" cannot be combined with "First name" or "Last name". Choose one or the other.'
      ));
    }

    if (mappedCount === 0) {
      errors.push(T(
        'Aucune colonne exploitable n’est sélectionnée. Associez au moins un champ avant de continuer.',
        'No usable column is mapped. Map at least one field before continuing.'
      ));
    }

    const repeatedCols = new Set();
    const repeatedPending = [];
    for (const grp of state.wizRepeatedHeaders) {
      grp.headers.forEach(h => repeatedCols.add(h));
      if (!state.wizAckRepeatedHeaders.has(grp.normalized)) {
        repeatedPending.push(grp);
      }
    }

    const warnings = [];
    const companyCities = parsed.headers.filter(col =>
      /^(company city|hq city|city hq|headquarters city|ville (du )?siege|ville (de l')?entreprise)$/.test(foldHeaderKey(col)));
    for (const col of companyCities) {
      const mapped = state.wizMapping[col] || 'ignore';
      if (mapped === 'ignore') warnings.push(T(
        `« ${col} » est ignorée. La ville du siège peut différer du lieu de travail. Pour la conserver dans votre équipe, choisissez « Champ personnalisé privé (équipe) ».`,
        `“${col}” is ignored. The headquarters city may differ from the workplace. To keep it for your team, choose a private custom field.`
      ));
      if (mapped === 'work_city') warnings.push(T(
        `« ${col} » sera partagée comme ville de travail. Vérifiez que le contact travaille bien dans cette ville.`,
        `“${col}” will be shared as the work city. Check that the contact actually works there.`
      ));
    }
    if (repeatedPending.length) {
      for (const grp of repeatedPending) {
        warnings.push(T(
          `En-tête répété « ${grp.raw_label} » (colonnes ${grp.positions.join(', ')}). Vérifiez chaque affectation puis confirmez ce choix.`,
          `Repeated header "${grp.raw_label}" (columns ${grp.positions.join(', ')}). Review each assignment and confirm this choice.`
        ));
      }
    }

    const sampleRows = state.wizLocalRows.length ? state.wizLocalRows.map(r => r.values) : (parsed.sample_records || []);
    const ignoredNonEmpty = parsed.headers.filter(col => {
      if ((state.wizMapping[col] || 'ignore') !== 'ignore') return false;
      return sampleRows.some(r => String(r?.[col] || '').trim() !== '');
    });
    if (ignoredNonEmpty.length) {
      warnings.push(T(
        `Colonnes non vides ignorées (${ignoredNonEmpty.length}) : ${ignoredNonEmpty.join(', ')}.`,
        `Non-empty ignored columns (${ignoredNonEmpty.length}): ${ignoredNonEmpty.join(', ')}.`
      ));
    }

    const hasOk = errors.length === 0 && repeatedPending.length === 0;
    return {ok: hasOk, errors, warnings, repeatedPending, conflictCols, repeatedCols, sharedCount, privateCount, ignoredCount};
  }

  function decodeBase64ToBytes(b64) {
    const bin = atob(b64 || '');
    const out = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
    return out;
  }

  function parseDelimitedText(text, delim) {
    const rows = [];
    let row = [];
    let cell = '';
    let inQuotes = false;
    for (let i = 0; i < text.length; i++) {
      const ch = text[i];
      if (inQuotes) {
        if (ch === '"') {
          if (text[i + 1] === '"') { cell += '"'; i++; }
          else inQuotes = false;
        } else {
          cell += ch;
        }
      } else if (ch === '"') {
        inQuotes = true;
      } else if (ch === delim) {
        row.push(cell);
        cell = '';
      } else if (ch === '\r') {
        if (text[i + 1] === '\n') i++;
        row.push(cell);
        rows.push(row);
        row = [];
        cell = '';
        if (rows.length >= 5020) break;
      } else if (ch === '\n') {
        row.push(cell);
        rows.push(row);
        row = [];
        cell = '';
        if (rows.length >= 5020) break;
      } else {
        cell += ch;
      }
    }
    if (cell.length || row.length) {
      row.push(cell);
      rows.push(row);
    }
    return rows;
  }

  function buildLocalRows(parsed) {
    state.wizReviewPage = 0;
    state.wizLocalRows = [];
    state.wizExcludedRows = new Set();
    state.wizRowSelectionLimited = false;
    if (!parsed) return;
    if (Array.isArray(parsed.review_rows)) {
      state.wizLocalRows = parsed.review_rows.map(([row_number, cells]) => ({
        row_number, values: Object.fromEntries(parsed.headers.map((name, i) => [name, cells[i]])),
      }));
      return;
    }
    if (parsed.file_format === 'xlsx') {
      const samples = Array.isArray(parsed.sample_records) ? parsed.sample_records : [];
      const hRow = Number(parsed.header_row || 1);
      state.wizLocalRows = samples.map((rec, idx) => ({row_number: hRow + 1 + idx, values: {...rec}}));
      if (Number(parsed.total_data_rows || 0) > samples.length) {
        state.wizRowSelectionLimited = true;
      }
      return;
    }
    if (!state.wizFileB64) return;
    try {
      const bytes = decodeBase64ToBytes(state.wizFileB64);
      let text;
      try {
        text = new TextDecoder('utf-8', {fatal: true}).decode(bytes);
      } catch {
        text = new TextDecoder('windows-1252').decode(bytes);
      }
      if (text.charCodeAt(0) === 0xFEFF) text = text.slice(1);
      const grid = parseDelimitedText(text, parsed.delimiter || ';');
      const hRow = Math.max(1, Number(parsed.header_row || 1));
      const headers = parsed.headers || [];
      for (let i = hRow; i < grid.length && state.wizLocalRows.length < 5000; i++) {
        const cells = grid[i];
        if (!cells.some(c => String(c || '').trim() !== '')) continue;
        const values = {};
        headers.forEach((h, cIdx) => { values[h] = String(cells[cIdx] ?? '').trim(); });
        state.wizLocalRows.push({row_number: i + 1, values});
      }
    } catch {
      const samples = Array.isArray(parsed.sample_records) ? parsed.sample_records : [];
      const hRow = Number(parsed.header_row || 1);
      state.wizLocalRows = samples.map((rec, idx) => ({row_number: hRow + 1 + idx, values: {...rec}}));
      if (Number(parsed.total_data_rows || 0) > samples.length) {
        state.wizRowSelectionLimited = true;
      }
    }
  }

  function sanitizeClientCell(val, fieldHint = '') {
    const s = String(val ?? '').trim();
    if (!s) return '';
    if (s[0] === '=' || s[0] === '@' || s[0] === '\t' || s[0] === '\r') return "'" + s;
    if (s[0] === '+') {
      if (fieldHint === 'phone' || fieldHint === 'company_phone' || /^\+\d[\d\s().\-/]{5,}$/.test(s)) return s;
      if (/^\+[A-Za-z(=]/.test(s)) return "'" + s;
    }
    if (s[0] === '-' && /^-[A-Za-z0-9(=]/.test(s)) return "'" + s;
    return s;
  }

  function buildSelectedRowsPayload() {
    const mapping = state.wizMapping || {};
    let inferredScheme = null;
    for (const [col, target] of Object.entries(mapping)) {
      if (target === 'registry_id') {
        const words = foldHeaderKey(col).split(' ');
        for (const scheme of ['ice', 'siren', 'siret', 'bce', 'ide', 'rc']) {
          if (words.includes(scheme)) { inferredScheme = scheme.toUpperCase(); break; }
        }
        if (inferredScheme) break;
      }
    }
    const out = [];
    for (const entry of state.wizLocalRows) {
      if (state.wizExcludedRows.has(entry.row_number)) continue;
      const item = {row_number: entry.row_number, custom_fields: {}, phone_private: true};
      for (const [col, target] of Object.entries(mapping)) {
        if (!target || target === 'ignore') continue;
        const cleaned = sanitizeClientCell(entry.values[col], target);
        if (!cleaned) continue;
        if (target === 'custom_private') item.custom_fields[col] = cleaned;
        else item[target] = cleaned;
      }
      if (item.registry_id && !item.registry_scheme && inferredScheme) {
        item.registry_scheme = inferredScheme;
      }
      out.push(item);
    }
    return out;
  }

  function selectedRowCount() {
    if (state.wizRowSelectionLimited) return Number(state.wizParsed?.total_data_rows || 0);
    return Math.max(0, state.wizLocalRows.length - state.wizExcludedRows.size);
  }

  function syncPreControlsToStep3() {
    if ($('sc-wiz-pre-dest') && $('sc-wiz-dest')) $('sc-wiz-dest').value = $('sc-wiz-pre-dest').value;
    if ($('sc-wiz-pre-list-select') && $('sc-wiz-list-select')) $('sc-wiz-list-select').value = $('sc-wiz-pre-list-select').value;
    if ($('sc-wiz-pre-list-new') && $('sc-wiz-list-new')) $('sc-wiz-list-new').value = $('sc-wiz-pre-list-new').value;
    state.wizDestination = $('sc-wiz-dest')?.value || 'mixed';
    state.wizListName = ($('sc-wiz-list-new')?.value || '').trim() || ($('sc-wiz-list-select')?.value || '').trim();
  }

  function syncStep3ToPreControls() {
    if ($('sc-wiz-dest') && $('sc-wiz-pre-dest')) $('sc-wiz-pre-dest').value = $('sc-wiz-dest').value;
    if ($('sc-wiz-list-select') && $('sc-wiz-pre-list-select')) $('sc-wiz-pre-list-select').value = $('sc-wiz-list-select').value;
    if ($('sc-wiz-list-new') && $('sc-wiz-pre-list-new')) $('sc-wiz-pre-list-new').value = $('sc-wiz-list-new').value;
  }

  function renderWizard() {
    const step = state.wizStep;
    const validSession = !importSession || sameDestination(importSession);
    document.querySelectorAll('#sc-import-wizard .sc-step-pill').forEach(p => {
      const n = Number(p.dataset.step);
      p.className = 'sc-step-pill' + (n === step ? ' active' : n < step ? ' done' : '');
      if (n === step) p.setAttribute('aria-current', 'step');
      else p.removeAttribute('aria-current');
    });
    for (let i = 1; i <= 6; i++) {
      const sec = $('sc-wiz-step-' + i);
      if (sec) sec.hidden = (i !== step);
    }
    const prevBtn = $('sc-wiz-prev');
    const nextBtn = $('sc-wiz-next');
    if (prevBtn) {
      prevBtn.hidden = (step <= 1 || step === 6);
      prevBtn.disabled = commitBusy;
    }
    if (nextBtn) {
      if (step === 6) {
        nextBtn.hidden = true;
      } else {
        nextBtn.hidden = false;
        if (step === 1) {
          nextBtn.textContent = T('Suivant : Correspondance →', 'Next: Mapping →');
          nextBtn.disabled = !validSession || !state.wizParsed;
        } else if (step === 2) {
          const v = evaluateMappingValidation();
          const hasRows = state.wizRowSelectionLimited || selectedRowCount() > 0;
          nextBtn.textContent = T('Suivant : Destination & aperçu →', 'Next: Destination & preview →');
          nextBtn.disabled = !validSession || !state.wizParsed || !v.ok || !hasRows;
        } else if (step === 3) {
          nextBtn.textContent = T('Suivant : Doublons →', 'Next: Duplicates →');
          nextBtn.disabled = !validSession || !state.wizPreview;
        } else if (step === 4) {
          nextBtn.textContent = T('Suivant : Bilan & confirmation →', 'Next: Summary & confirmation →');
          nextBtn.disabled = !validSession || !state.wizParsed;
        } else if (step === 5) {
          if (commitBusy) {
            nextBtn.textContent = T('Import en cours…', 'Importing…');
          } else if (state.wizCommitInterrupted) {
            nextBtn.textContent = T('Reprendre la confirmation (même clé)', 'Resume confirmation (same key)');
          } else {
            nextBtn.textContent = T('Confirmer et importer le fichier', 'Confirm and import file');
          }
          nextBtn.disabled = !validSession || commitBusy || !state.wizPreview || !state.wizPreviewHash || !$('sc-wiz-confirm-chk')?.checked;
        }
      }
    }
    renderWizardTeamBar();
  }

  function renderStep1RawPreview() {
    const box = $('sc-wiz-raw-preview');
    const parsed = state.wizParsed;
    if (!box) return;
    if (!parsed) { box.replaceChildren(); return; }
    const rawRows = parsed.raw_preview_rows || [];
    box.innerHTML = `<p class="dir-hint">${esc(T('Format', 'Format'))} : <b>${esc(String(parsed.file_format || '').toUpperCase())}</b> · `
      + `<b>${fmtOptNum(parsed.total_data_rows)}</b> ${parsed.total_data_rows === 1 ? esc(T('ligne de données', 'data row')) : esc(T('lignes de données', 'data rows'))} · `
      + `<span class="sc-badge accent">${esc(presetLabel(parsed.detected_preset))}</span></p>`
      + `<div class="sc-table-wrap"><table class="sc-table" data-no-i18n><tbody>`
      + rawRows.map((r, idx) => `<tr${idx + 1 === parsed.header_row ? ' style="background:var(--soft);font-weight:600"' : ''}>`
        + `<td>L${idx + 1}</td>` + r.slice(0, 8).map(c => `<td>${esc(c)}</td>`).join('') + '</tr>').join('')
      + `</tbody></table></div>`;
  }

  async function parseWizardFile() {
    const session = importSession, read = ++fileRead;
    if (!sameDestination(session)) return setWizardError(changedDestination());
    if (!state.wizFileName || !state.wizFileB64) return;
    setWizardError('');
    try {
      invalidateWizardPreview();
      state.wizParsed = null;
      state.wizRepeatedHeaders = [];
      state.wizAckRepeatedHeaders = new Set();
      state.wizLocalRows = [];
      state.wizExcludedRows = new Set();
      state.wizRowSelectionLimited = false;
      $('sc-wiz-raw-preview').replaceChildren();
      renderWizard();
      const payload = {
        file_name: state.wizFileName,
        content_base64: state.wizFileB64,
        sheet_name: $('sc-wiz-sheet')?.value || undefined,
        delimiter: $('sc-wiz-delim')?.value || undefined,
        header_row: Number($('sc-wiz-header-row')?.value || 0) || undefined,
      };
      payload.include_review_rows = true;
      const parsed = await req('/api/shared-catalog/imports/parse', postJson(payload));
      if (read !== fileRead || !sameDestination(session)) return;
      state.wizParsed = parsed;
      state.wizMapping = {...(parsed.suggested_mapping || {})};
      state.wizSourceCode = parsed.recommended_source_code || 'user_import_generic';
      state.wizRepeatedHeaders = computeRepeatedHeaders(parsed);
      buildLocalRows(parsed);

      const sheetWrap = $('sc-wiz-sheet-wrap');
      const sheetSel = $('sc-wiz-sheet');
      if (parsed.file_format === 'xlsx' && parsed.sheets.length) {
        sheetWrap.hidden = false;
        sheetSel.innerHTML = parsed.sheets.map(s => `<option value="${esc(s)}" ${s === parsed.selected_sheet ? 'selected' : ''}>${esc(s)}</option>`).join('');
      } else {
        sheetWrap.hidden = true;
      }
      const delimWrap = $('sc-wiz-delim-wrap');
      if (parsed.file_format !== 'xlsx') {
        delimWrap.hidden = false;
        $('sc-wiz-delim').value = parsed.delimiter || ';';
      } else {
        delimWrap.hidden = true;
      }
      $('sc-wiz-header-row').value = String(parsed.header_row || 1);

      renderStep1RawPreview();
      renderStep2Mapping();
      renderStep2RowReview();
      renderWizard();
    } catch (e) {
      if (read !== fileRead || !sameDestination(session)) return;
      state.wizParsed = null;
      setWizardError(e.message, 'bad');
      renderWizard();
    }
  }

  function renderStep2MappingAlerts(validation) {
    const sumBox = $('sc-wiz-mapping-summary');
    if (sumBox) {
      sumBox.innerHTML = `<div class="sc-wiz-legend-counts">`
        + `<span class="sc-wiz-scope-pill shared">${esc(T('Catalogue commun', 'Shared catalog'))} : ${fmtNum(validation.sharedCount)}</span>`
        + `<span class="sc-wiz-scope-pill private">${esc(T('Privé équipe', 'Team private'))} : ${fmtNum(validation.privateCount)}</span>`
        + `<span class="sc-wiz-scope-pill ignore">${esc(T('Ignorées', 'Ignored'))} : ${fmtNum(validation.ignoredCount)}</span>`
        + `</div>`
        + `<div>${esc(T(
          'Catalogue commun : entreprise, domaine, identifiant légal, pays du siège, pays/ville de travail, standard entreprise, poste, e-mail pro, LinkedIn. Privé équipe : téléphone direct/mobile, notes privées, champs personnalisés, liste d’équipe.',
          'Shared catalog: company, domain, legal ID, HQ country, work country/city, switchboard phone, title, work email, LinkedIn. Team private: direct/mobile phone, private notes, custom fields, team list.'
        ))}</div>`;
    }
    const alertBox = $('sc-wiz-mapping-alerts');
    if (!alertBox) return;
    const parts = [];
    if (validation.errors.length) {
      alertBox.className = 'sc-wiz-map-alert';
      parts.push(`<strong>${esc(T('Corrigez les points suivants avant l’aperçu distant :', 'Fix the following issues before the remote preview:'))}</strong>`);
      parts.push('<ul>' + validation.errors.map(e => `<li>${esc(e)}</li>`).join('') + '</ul>');
    }
    if (validation.warnings.length) {
      if (!validation.errors.length) alertBox.className = 'sc-wiz-map-alert is-warn';
      parts.push(`<strong>${esc(T('Points à vérifier :', 'Items to review:'))}</strong>`);
      parts.push('<ul>' + validation.warnings.map(w => `<li>${esc(w)}</li>`).join('') + '</ul>');
    }
    if (validation.repeatedPending.length) {
      parts.push(`<div class="sc-actions-group">` + validation.repeatedPending.map(grp =>
        `<button type="button" class="btn btn-secondary btn-sm" data-ack-repeat="${esc(grp.normalized)}">`
        + `${esc(T(`Confirmer le choix pour « ${grp.raw_label} »`, `Confirm choice for "${grp.raw_label}"`))}</button>`
      ).join('') + `</div>`);
    }
    if (!parts.length) {
      alertBox.hidden = true;
      alertBox.replaceChildren();
    } else {
      alertBox.hidden = false;
      alertBox.innerHTML = parts.join('');
      alertBox.querySelectorAll('[data-ack-repeat]').forEach(btn => {
        btn.onclick = () => {
          state.wizAckRepeatedHeaders.add(btn.dataset.ackRepeat);
          renderStep2Mapping();
          renderWizard();
        };
      });
    }
  }

  function renderStep2Mapping() {
    const parsed = state.wizParsed;
    if (!parsed) return;
    $('sc-wiz-preset-badge').textContent = presetLabel(parsed.detected_preset);
    const fields = parsed.target_fields || [];
    const sample = (state.wizLocalRows[0]?.values) || (parsed.sample_records && parsed.sample_records[0]) || {};
    const validation = evaluateMappingValidation();
    const alertId = (validation.errors.length || validation.warnings.length) ? 'sc-wiz-mapping-alerts' : '';

    $('sc-wiz-mapping-body').innerHTML = parsed.headers.map((h, i) => {
      const current = state.wizMapping[h] || 'ignore';
      const scope = targetFieldScope(current);
      const isConflict = validation.conflictCols.has(h);
      const isRepeated = validation.repeatedCols.has(h);
      const rowCls = isConflict ? ' class="sc-wiz-row-conflict"' : (isRepeated ? ' class="sc-wiz-row-repeated"' : '');
      const opts = fields.map(f => {
        const lbl = targetFieldLabel(f.key, f.label);
        return `<option value="${esc(f.key)}" ${f.key === current ? 'selected' : ''}>${esc(lbl)}</option>`;
      }).join('');
      const repeatBadge = isRepeated
        ? ` <span class="sc-badge warn">${esc(T('En-tête répété', 'Repeated header'))}</span>`
        : '';
      const ariaLabel = T(`Correspondance pour colonne ${i + 1} : ${h}`, `Mapping for column ${i + 1}: ${h}`);
      return `<tr${rowCls}>
        <td data-no-i18n><b>${esc(h)}</b>${repeatBadge}</td>
        <td data-no-i18n><span class="sc-cell-sub">${esc(sample[h] || '—')}</span></td>
        <td><select class="form-input" data-map-col="${esc(h)}" id="sc-map-${i}" aria-label="${esc(ariaLabel)}"${isConflict ? ' aria-invalid="true"' : ''}${alertId && (isConflict || isRepeated) ? ` aria-describedby="${alertId}"` : ''}>${opts}</select></td>
        <td>${scopeBadgeHtml(scope)}</td>
      </tr>`;
    }).join('');

    $('sc-wiz-mapping-body').querySelectorAll('select[data-map-col]').forEach(sel => {
      sel.onchange = () => {
        const col = sel.dataset.mapCol;
        state.wizMapping[col] = sel.value;
        for (const grp of state.wizRepeatedHeaders) {
          if (grp.headers.includes(col)) state.wizAckRepeatedHeaders.add(grp.normalized);
        }
        invalidateWizardPreview();
        const focusedId = sel.id;
        renderStep2Mapping();
        renderWizard();
        $(focusedId)?.focus?.({preventScroll: true});
      };
    });

    renderStep2MappingAlerts(validation);
    if ($('sc-wiz-source')) $('sc-wiz-source').value = state.wizSourceCode;
    syncStep3ToPreControls();
  }

  function renderStep2RowReview() {
    const box = $('sc-wiz-row-review');
    const parsed = state.wizParsed;
    if (!box) return;
    if (!parsed) { box.replaceChildren(); return; }
    const total = state.wizRowSelectionLimited ? Number(parsed.total_data_rows || 0) : state.wizLocalRows.length;
    const kept = selectedRowCount();
    const previewCols = (parsed.headers || []).slice(0, 4);
    const offset = (state.wizReviewPage || 0) * 40;
    const displayRows = state.wizLocalRows.slice(offset, offset + 40);

    const limitNotice = state.wizRowSelectionLimited
      ? `<p class="sc-wiz-help">${esc(T(
        `Limite du contrat local Excel : seuls les 8 premiers enregistrements sont retournés par l’analyse locale pour un classeur de ${fmtOptNum(parsed.total_data_rows)} lignes. Filtrez le fichier dans Excel ou exportez-le en CSV pour exclure des lignes précises.`,
        `Local Excel contract limit: only the first 8 rows are returned by local parsing for a ${fmtOptNum(parsed.total_data_rows)}-row workbook. Filter the file in Excel or export to CSV to exclude specific rows.`
      ))}</p>`
      : '';

    const actions = state.wizRowSelectionLimited
      ? ''
      : `<div class="sc-actions-group">
          <button type="button" class="btn btn-ghost btn-sm" id="sc-wiz-rows-all">${esc(T('Tout retenir', 'Keep all'))}</button>
          <button type="button" class="btn btn-ghost btn-sm" id="sc-wiz-rows-none">${esc(T('Tout exclure', 'Exclude all'))}</button>
        </div>`;

    box.innerHTML = `<div class="sc-wiz-row-review-head">
        <strong>${esc(T('Lignes retenues avant aperçu distant', 'Rows kept before remote preview'))} : ${fmtNum(kept)} / ${fmtOptNum(total)}</strong>
        ${actions}
      </div>
      ${limitNotice}
      <div class="sc-wiz-row-table-wrap"><table class="sc-table" data-no-i18n>
        <thead><tr>
          ${state.wizRowSelectionLimited ? '' : `<th>${esc(T('Retenir', 'Keep'))}</th>`}
          <th>${esc(T('Ligne', 'Row'))}</th>
          ${previewCols.map(c => `<th>${esc(c)}</th>`).join('')}
        </tr></thead>
        <tbody>${displayRows.map(r => {
          const checked = !state.wizExcludedRows.has(r.row_number);
          return `<tr>
            ${state.wizRowSelectionLimited ? '' : `<td><input type="checkbox" data-keep-row="${r.row_number}" ${checked ? 'checked' : ''} aria-label="${esc(T(`Retenir la ligne ${r.row_number}`, `Keep row ${r.row_number}`))}"></td>`}
            <td><b>L${r.row_number}</b></td>
            ${previewCols.map(c => `<td>${esc(r.values[c] || '—')}</td>`).join('')}
          </tr>`;
        }).join('')}</tbody>
      </table></div>
      ${state.wizLocalRows.length > 40 ? `<div class="sc-wiz-help">
        <button type="button" class="btn btn-secondary btn-sm" id="sc-rows-prev" ${offset ? '' : 'disabled'}>${T('Précédent', 'Previous')}</button>
        <span role="status">${offset + 1}–${offset + displayRows.length} / ${total}</span>
        <button type="button" class="btn btn-secondary btn-sm" id="sc-rows-next" ${offset + 40 >= total ? 'disabled' : ''}>${T('Suivant', 'Next')}</button>
      </div>` : ''}`;
    for (const [id, delta] of [['sc-rows-prev', -1], ['sc-rows-next', 1]]) {
      if ($(id)) $(id).onclick = () => {
        state.wizReviewPage += delta;
        renderStep2RowReview();
        box.querySelector('input[data-keep-row]')?.focus();
      };
    }

    if (!state.wizRowSelectionLimited) {
      box.querySelectorAll('input[data-keep-row]').forEach(chk => {
        chk.onchange = () => {
          const rn = Number(chk.dataset.keepRow);
          if (chk.checked) state.wizExcludedRows.delete(rn);
          else state.wizExcludedRows.add(rn);
          invalidateWizardPreview();
          renderStep2RowReview();
          renderWizard();
          box.querySelector(`[data-keep-row="${rn}"]`)?.focus();
        };
      });
      if ($('sc-wiz-rows-all')) {
        $('sc-wiz-rows-all').onclick = () => {
          state.wizExcludedRows.clear();
          invalidateWizardPreview();
          renderStep2RowReview();
          renderWizard();
        };
      }
      if ($('sc-wiz-rows-none')) {
        $('sc-wiz-rows-none').onclick = () => {
          state.wizExcludedRows = new Set(state.wizLocalRows.map(r => r.row_number));
          invalidateWizardPreview();
          renderStep2RowReview();
          renderWizard();
        };
      }
    }
  }

  function renderStep3Preview() {
    const prev = state.wizPreview;
    const meta = $('sc-wiz-preview-meta');
    if (meta && importSession) {
      const excludedCount = state.wizRowSelectionLimited ? 0 : state.wizExcludedRows.size;
      const keptCount = selectedRowCount();
      meta.innerHTML = `<div class="sc-wiz-recap-grid">`
        + `<span><strong>${esc(T('Équipe', 'Team'))} :</strong> <span data-no-i18n>${esc(importSession.teamName)}</span></span>`
        + `<span><strong>${esc(T('Destination', 'Destination'))} :</strong> ${esc(destLabel(state.wizDestination))}</span>`
        + `<span><strong>${esc(T('Liste', 'List'))} :</strong> <span data-no-i18n>${esc(state.wizListName || T('Aucune', 'None'))}</span></span>`
        + `<span><strong>${esc(T('Lignes retenues', 'Kept rows'))} :</strong> ${fmtOptNum(keptCount)}${excludedCount ? ` (${fmtNum(excludedCount)} ${esc(T('exclue(s) localement', 'excluded locally'))})` : ''}</span>`
        + `</div>`;
    }
    if (!prev) {
      $('sc-wiz-shared-preview').replaceChildren();
      $('sc-wiz-private-preview').replaceChildren();
      $('sc-wiz-exclusions').replaceChildren();
      return;
    }

    const sharedItems = Array.isArray(prev.shared_preview) ? prev.shared_preview : [];
    $('sc-wiz-shared-preview').innerHTML = sharedItems.length
      ? sharedItems.map(r => (
        `<div style="padding:8px;border:1px solid var(--line);border-radius:var(--r-sm);background:var(--surface)">`
        + `<span class="sc-badge ${r.status === 'nouveau' ? 'good' : 'accent'}">L${esc(r.row_number)} · ${esc(r.status)}</span> `
        + Object.entries(r.fields || {}).map(([k, v]) => `<b>${esc(previewFieldLabel(k))}</b>: ${esc(v)}`).join(' · ')
        + `</div>`
      )).join('')
      : `<p class="muted">${esc(T('Aucun champ partagé pour cet aperçu.', 'No shared fields in this preview.'))}</p>`;

    const privateItems = Array.isArray(prev.private_preview) ? prev.private_preview : [];
    $('sc-wiz-private-preview').innerHTML = privateItems.length
      ? privateItems.map(r => (
        `<div style="padding:8px;border:1px solid var(--line);border-radius:var(--r-sm);background:var(--surface)">`
        + `<span class="sc-badge">L${esc(r.row_number)}</span> `
        + Object.entries(r.fields || {}).map(([k, v]) => `<b>${esc(previewFieldLabel(k))}</b>: ${esc(v)}`).join(' · ')
        + `</div>`
      )).join('')
      : `<p class="muted">${esc(T('Aucune donnée privée spécifique.', 'No private data specified.'))}</p>`;

    const exclItems = Array.isArray(prev.exclusions) ? prev.exclusions : [];
    $('sc-wiz-exclusions').innerHTML = exclItems.length
      ? '<ul>' + exclItems.slice(0, 15).map(e => `<li>${esc(T('Ligne', 'Row'))} ${esc(e.row_number)} : ${esc(e.reason)}</li>`).join('') + '</ul>'
      : `<p class="muted">${esc(T('Aucune exclusion détectée.', 'No exclusions detected.'))}</p>`;
  }

  function renderStep5Summary() {
    const prev = state.wizPreview;
    const recap = $('sc-wiz-confirm-recap');
    if (recap && importSession) {
      const excludedCount = state.wizRowSelectionLimited ? 0 : state.wizExcludedRows.size;
      recap.innerHTML = `<div class="sc-wiz-recap-grid">`
        + `<span><strong>${esc(T('Équipe cible', 'Target team'))} :</strong> <span data-no-i18n>${esc(importSession.teamName)}</span></span>`
        + `<span><strong>${esc(T('Fichier', 'File'))} :</strong> <span data-no-i18n>${esc(state.wizFileName || '—')}</span></span>`
        + `<span><strong>${esc(T('Destination', 'Destination'))} :</strong> ${esc(destLabel(state.wizDestination))}</span>`
        + `<span><strong>${esc(T('Liste', 'List'))} :</strong> <span data-no-i18n>${esc(state.wizListName || T('Aucune', 'None'))}</span></span>`
        + `<span><strong>${esc(T('Doublons', 'Duplicates'))} :</strong> ${esc(strategyLabel(state.wizStrategy))}</span>`
        + `${excludedCount ? `<span><strong>${esc(T('Exclues localement', 'Excluded locally'))} :</strong> ${fmtNum(excludedCount)}</span>` : ''}`
        + `</div>`;
    }
    const retry = $('sc-wiz-retry-notice');
    if (retry) {
      if (state.wizCommitInterrupted) {
        retry.hidden = false;
        retry.textContent = T(
          'La connexion a été interrompue pendant la confirmation. L’import a peut-être déjà démarré côté serveur ; rien n’est annoncé comme annulé. Cliquez sur « Reprendre la confirmation (même clé) » pour relancer avec la même clé d’opération sans créer de doublon.',
          'Connection was interrupted during confirmation. The import may already have started on the server; nothing is reported as cancelled. Click "Resume confirmation (same key)" to retry safely with the same operation key without creating duplicates.'
        );
      } else {
        retry.hidden = true;
        retry.textContent = '';
      }
    }
    const summaryBox = $('sc-wiz-country-summary');
    if (!summaryBox) return;
    if (!prev) { summaryBox.replaceChildren(); return; }
    const countries = Object.entries(prev.country_breakdown || {});
    summaryBox.innerHTML = `<div class="sc-kpis">
      <div class="sc-kpi"><strong>${fmtOptNum(prev.total_rows)}</strong><span>${esc(T('Lignes totales', 'Total rows'))}</span></div>
      <div class="sc-kpi"><strong>${fmtOptNum(prev.new_rows)}</strong><span>${esc(T('Nouvelles fiches', 'New records'))}</span></div>
      <div class="sc-kpi"><strong>${fmtOptNum(prev.duplicate_rows)}</strong><span>${esc(T('Doublons détectés', 'Duplicates detected'))}</span></div>
      <div class="sc-kpi"><strong>${fmtOptNum(prev.error_count)}</strong><span>${esc(T('Lignes en erreur', 'Error rows'))}</span></div>
    </div>
    <div class="sc-table-wrap" style="margin-top:12px"><table class="sc-table">
      <thead><tr><th>${esc(T('Pays', 'Country'))}</th><th>${esc(T('Lignes', 'Rows'))}</th></tr></thead>
      <tbody>${countries.length
        ? countries.map(([cc, cnt]) => `<tr><td>${esc(countryName(cc))}</td><td><b>${fmtOptNum(cnt)}</b></td></tr>`).join('')
        : `<tr><td colspan="2" class="muted">${esc(T('Répartition par pays non communiquée.', 'Country breakdown not provided.'))}</td></tr>`}</tbody>
    </table></div>`;
  }

  async function runWizardServerPreview() {
    const session = importSession, read = fileRead, prevReq = ++previewSerial;
    if (!sameDestination(session)) throw new Error(changedDestination());
    const v = evaluateMappingValidation();
    if (!v.ok) throw new Error(v.errors[0] || T('Corrigez la correspondance des colonnes avant l’aperçu.', 'Fix column mapping before previewing.'));
    if (!state.wizRowSelectionLimited && selectedRowCount() === 0) {
      throw new Error(T('Aucune ligne retenue. Cochez au moins une ligne avant l’aperçu distant.', 'No row selected. Keep at least one row before the remote preview.'));
    }
    setWizardError('');
    const listNew = ($('sc-wiz-list-new')?.value || '').trim();
    const listSel = ($('sc-wiz-list-select')?.value || '').trim();
    state.wizListName = listNew || listSel;
    state.wizDestination = $('sc-wiz-dest')?.value || 'mixed';
    state.wizSourceCode = $('sc-wiz-source')?.value || 'user_import_generic';
    const stratChecked = document.querySelector('input[name="sc-wiz-strategy"]:checked');
    if (stratChecked) state.wizStrategy = stratChecked.value;

    const useFilteredRows = !state.wizParsed?.review_rows && !state.wizRowSelectionLimited && state.wizExcludedRows.size > 0;
    const reqBody = useFilteredRows ? {
      expected_team_id: session.teamId,
      context_epoch: session.epoch,
      file_name: state.wizFileName,
      file_format: state.wizParsed?.file_format || 'csv',
      source_code: state.wizSourceCode,
      destination_kind: state.wizDestination,
      duplicate_strategy: state.wizStrategy,
      list_name: state.wizListName || undefined,
      rows: buildSelectedRowsPayload(),
    } : {
      expected_team_id: session.teamId,
      context_epoch: session.epoch,
      file_name: state.wizFileName,
      content_base64: state.wizFileB64,
      sheet_name: state.wizParsed?.selected_sheet || undefined,
      delimiter: state.wizParsed?.delimiter || undefined,
      header_row: state.wizParsed?.header_row || 1,
      mapping: state.wizMapping,
      excluded_row_numbers: [...state.wizExcludedRows],
      source_code: state.wizSourceCode,
      destination_kind: state.wizDestination,
      duplicate_strategy: state.wizStrategy,
      list_name: state.wizListName || undefined,
    };

    let prev;
    try {
      prev = await req('/api/shared-catalog/imports/preview', postJson(reqBody));
    } catch (err) {
      if (prevReq !== previewSerial || read !== fileRead || !sameDestination(session)) return false;
      throw err;
    }
    if (prevReq !== previewSerial || read !== fileRead || !sameDestination(session)) return false;
    state.wizPreview = prev;
    state.wizPreviewHash = String(prev.preview_hash || '');
    state.wizContextEpoch = state.contextEpoch;

    renderStep3Preview();
    renderStep5Summary();
    return true;
  }

  function isTransportOrRetryableError(err) {
    if (!err) return false;
    if (!err.status) return true;
    if (err.status === 408 || err.status === 429 || err.status >= 500) return true;
    return /fetch|network|réseau|timeout|délai|connexion/i.test(String(err.message || ''));
  }

  async function runWizardCommit(overrideRows = null) {
    if (commitBusy) return;
    const session = importSession;
    if (!sameDestination(session)) throw new Error(changedDestination());
    commitBusy = true;
    renderWizard();
    setWizardError('');
    try {
      if (!overrideRows && state.wizContextEpoch !== state.contextEpoch) {
        invalidateWizardPreview();
        throw new Error(T(
          'Le compte ou l’équipe active a changé depuis l’aperçu. Actualisez l’aperçu avant de confirmer.',
          'The active account or team changed since the preview. Refresh the preview before confirming.'
        ));
      }
      if (!overrideRows && !state.wizPreviewHash) {
        const ok = await runWizardServerPreview();
        if (!ok || !sameDestination(session)) return;
      }
      if (!state.wizIdempotencyKey || overrideRows) {
        state.wizIdempotencyKey = 'imp-' + Date.now() + '-' + Math.random().toString(36).slice(2, 10);
      }
      const useFilteredRows = !state.wizParsed?.review_rows && !state.wizRowSelectionLimited && state.wizExcludedRows.size > 0;
      const body = overrideRows ? {
        file_name: state.wizFileName || 'correction.csv',
        file_format: state.wizParsed?.file_format || 'csv',
        source_code: state.wizSourceCode,
        destination_kind: state.wizDestination,
        duplicate_strategy: state.wizStrategy,
        list_name: state.wizListName || undefined,
        confirmed: true,
        rows: overrideRows,
        idempotency_key: state.wizIdempotencyKey,
        expected_team_id: session.teamId,
      } : (useFilteredRows ? {
        file_name: state.wizFileName,
        file_format: state.wizParsed?.file_format || 'csv',
        source_code: state.wizSourceCode,
        destination_kind: state.wizDestination,
        duplicate_strategy: state.wizStrategy,
        list_name: state.wizListName || undefined,
        confirmed: true,
        rows: buildSelectedRowsPayload(),
        expected_preview_hash: state.wizPreviewHash || undefined,
        idempotency_key: state.wizIdempotencyKey,
        expected_team_id: session.teamId,
      } : {
        file_name: state.wizFileName,
        content_base64: state.wizFileB64,
        sheet_name: state.wizParsed?.selected_sheet || undefined,
        delimiter: state.wizParsed?.delimiter || undefined,
        header_row: state.wizParsed?.header_row || 1,
        mapping: state.wizMapping,
        excluded_row_numbers: [...state.wizExcludedRows],
        source_code: state.wizSourceCode,
        destination_kind: state.wizDestination,
        duplicate_strategy: state.wizStrategy,
        list_name: state.wizListName || undefined,
        confirmed: true,
        expected_preview_hash: state.wizPreviewHash || undefined,
        idempotency_key: state.wizIdempotencyKey,
        expected_team_id: session.teamId,
      });

      const res = await req('/api/shared-catalog/imports/commit', postJson(body));
      if (!sameDestination(session)) return;
      state.wizCommitInterrupted = false;
      state.wizCommit = res;
      state.wizStep = 6;
      renderStep5Summary();
      renderStep6Result(res);
      await loadWizardTeamMetadata();
      refreshStatusAndOverview();
    } catch (err) {
      if (!sameDestination(session)) return;
      if (err?.status === 409) {
        invalidateWizardPreview();
        renderStep5Summary();
      } else if (!overrideRows && isTransportOrRetryableError(err)) {
        state.wizCommitInterrupted = true;
        renderStep5Summary();
      }
      throw err;
    } finally {
      if (importSession === session) {
        commitBusy = false;
        renderWizard();
      }
    }
  }

  function renderStep6Result(res) {
    if (!res) return;
    const c = res.counters || {};
    $('sc-wiz-final-summary').innerHTML = `<div class="sc-kpis">
      <div class="sc-kpi"><strong>${fmtOptNum(c.created)}</strong><span>${esc(T('Créées', 'Created'))}</span></div>
      <div class="sc-kpi"><strong>${fmtOptNum(c.enriched)}</strong><span>${esc(T('Complétées', 'Enriched'))}</span></div>
      <div class="sc-kpi"><strong>${fmtOptNum(c.confirmed)}</strong><span>${esc(T('Confirmées', 'Confirmed'))}</span></div>
      <div class="sc-kpi"><strong>${fmtOptNum(c.duplicates)}</strong><span>${esc(T('Doublons', 'Duplicates'))}</span></div>
      <div class="sc-kpi"><strong>${fmtOptNum(c.conflicts)}</strong><span>${esc(T('Conflits', 'Conflicts'))}</span></div>
      <div class="sc-kpi"><strong>${fmtOptNum(c.errors)}</strong><span>${esc(T('Erreurs', 'Errors'))}</span></div>
    </div>`;

    const errs = Array.isArray(res.error_rows) ? res.error_rows : [];
    const errBox = $('sc-wiz-error-rows');
    if (!errs.length) {
      errBox.innerHTML = `<p class="muted">${esc(T('Aucune ligne en erreur sur cet import.', 'No error rows in this import.'))}</p>`;
    } else {
      errBox.innerHTML = `<div class="sc-table-wrap"><table class="sc-table">
        <thead><tr>
          <th>${esc(T('Ligne', 'Row'))}</th>
          <th>${esc(T('Motif', 'Reason'))}</th>
          <th>${esc(T('Entreprise', 'Company'))}</th>
          <th>${esc(T('Décideur', 'Contact'))}</th>
          <th>${esc(T('E-mail', 'Email'))}</th>
        </tr></thead>
        <tbody>${errs.map((e, i) => {
          const rd = e.row_data || {};
          return `<tr>
            <td><b>L${esc(e.row_number)}</b></td>
            <td><span class="sc-badge bad">${esc(e.reason)}</span></td>
            <td><input class="form-input" data-err-idx="${i}" data-err-field="company_name" value="${esc(rd.company_name || '')}"></td>
            <td><input class="form-input" data-err-idx="${i}" data-err-field="full_name" value="${esc(rd.full_name || '')}"></td>
            <td><input class="form-input" data-err-idx="${i}" data-err-field="email" value="${esc(rd.email || '')}"></td>
          </tr>`;
        }).join('')}</tbody>
      </table></div>
      <div style="margin-top:10px"><button type="button" class="btn btn-primary btn-sm" id="sc-wiz-reimport-errors">${esc(T('Corriger et réimporter les lignes refusées', 'Fix and re-import rejected rows'))}</button></div>`;

      const reBtn = $('sc-wiz-reimport-errors');
      if (reBtn) {
        reBtn.onclick = async () => {
          const fixedRows = errs.map((e, i) => {
            const rd = {...(e.row_data || {}), row_number: e.row_number};
            errBox.querySelectorAll(`[data-err-idx="${i}"]`).forEach(inp => {
              rd[inp.dataset.errField] = inp.value.trim() || null;
            });
            return rd;
          });
          reBtn.disabled = true;
          try {
            await runWizardCommit(fixedRows);
            setWizardError(T('Lignes corrigées réimportées avec succès.', 'Fixed rows re-imported successfully.'), 'good');
          } catch (err) {
            setWizardError(err.message, 'bad');
            reBtn.disabled = false;
          }
        };
      }
    }
  }

  // ── Bind All UI Events ─────────────────────────────────────────────────────
  function bindEvents() {
    // Tabs: Entreprises / Décideurs
    document.querySelectorAll('#sc-workspace .sc-tab').forEach(btn => {
      btn.onclick = () => {
        const nextTab = btn.dataset.scTab;
        if (nextTab === state.tab) return;
        state.tab = nextTab;
        document.querySelectorAll('#sc-workspace .sc-tab').forEach(b => b.setAttribute('aria-selected', String(b === btn)));
        const roleWrap = $('sc-f-role-wrap');
        if (roleWrap) roleWrap.hidden = (state.tab !== 'decision_makers');
        const geoLbl = $('sc-geo-label');
        if (geoLbl) {
          geoLbl.textContent = state.tab === 'decision_makers'
            ? T('Pays du lieu de travail', 'Work country')
            : T('Pays de l’établissement', 'Establishment country');
        }
        resetSearchView(true);
        renderChips();
        updateSourceHint();
      };
    });

    if ($('sc-filters-toggle') && $('sc-filters-panel')) {
      $('sc-filters-toggle').onclick = () => {
        const panel = $('sc-filters-panel');
        const closed = panel.classList.toggle('closed');
        $('sc-filters-toggle').setAttribute('aria-expanded', String(!closed));
      };
    }
    if ($('sc-clear-filters') && $('sc-search-form')) {
      $('sc-clear-filters').onclick = () => $('sc-search-form').reset();
    }
    if ($('sc-go-settings-btn')) {
      $('sc-go-settings-btn').onclick = () => {
        if (typeof goTab === 'function') goTab('settings');
      };
    }
    if ($('sc-cfg-save-btn')) {
      $('sc-cfg-save-btn').onclick = async () => {
        const stEl = $('sc-cfg-status');
        try {
          const saved = await req('/api/shared-catalog/config', postJson({
            enabled: Boolean($('sc-cfg-enabled')?.checked),
            service_url: ($('sc-cfg-url')?.value || '').trim(),
          }));
          if (stEl) {
            stEl.textContent = saved.enabled
              ? `Adresse enregistrée (${saved.service_url}). Actualisation de la session…`
              : 'Service désactivé pour ce profil.';
          }
          resetSearchView(false);
          await refreshStatusAndOverview();
        } catch (e) {
          if (stEl) stEl.textContent = e.message;
        }
      };
    }

    if ($('sc-source-mode')) {
      $('sc-source-mode').onchange = () => {
        $('sc-source-mode').dataset.userChosen = '1';
        const val = $('sc-source-mode').value || 'internal';
        const modeSel = $('sc-search-mode');
        populateConnectorDropdown(val);
        if (modeSel && [...modeSel.options].some(o => o.value === val)) {
          modeSel.value = val;
        }
        updateSourceHint();
      };
    }

    if ($('sc-search-mode')) {
      $('sc-search-mode').onchange = () => {
        const modeVal = $('sc-search-mode').value || 'internal';
        const srcSel = $('sc-source-mode');
        if (srcSel && [...srcSel.options].some(o => o.value === modeVal)) {
          srcSel.value = modeVal;
          srcSel.dataset.userChosen = '1';
        }
        updateSourceHint();
      };
    }

    document.querySelectorAll('#sc-search-form [data-sc-add]').forEach(btn => {
      const key = btn.dataset.scAdd;
      const input = $('sc-f-' + key);
      btn.onclick = () => {
        if (input.disabled || !input.reportValidity()) return;
        pinned[key] = termsFor(key);
        input.value = '';
        input.dispatchEvent(new Event('input', {bubbles:true}));
        input.focus();
      };
      input.addEventListener('keydown', ev => {
        if (ev.key === 'Backspace' && !ev.isComposing && !input.value && pinned[key].length) {
          ev.preventDefault();
          input.value = pinned[key].pop();
          input.dispatchEvent(new Event('input', {bubbles:true}));
        }
      });
    });
    // Filters -> update active chips & invalidate stale in-flight searches
    ['sc-f-country', 'sc-f-city', 'sc-f-industry', 'sc-f-query'].forEach(id => {
      const el = $(id);
      if (el) el.addEventListener(el.tagName === 'SELECT' ? 'change' : 'input', () => {
        resetSearchView();
        renderChips();
      });
    });

    // Active filter chip removal (supports individual removal of semicolon-separated terms)
    const chipsWrap = $('sc-active-chips');
    if (chipsWrap) {
      chipsWrap.addEventListener('click', ev => {
        const btn = ev.target.closest('[data-clear-filter]');
        if (!btn) return;
        const map = {role: 'sc-f-role', country: 'sc-f-country', city: 'sc-f-city', industry: 'sc-f-industry', query: 'sc-f-query'};
        const key = btn.dataset.clearFilter;
        const target = $(map[key]);
        if (target) {
          const idxRaw = btn.dataset.clearIdx;
          if (idxRaw !== undefined && ['role', 'city', 'industry'].includes(key)) {
            const parts = termsFor(key);
            const idx = Number(idxRaw);
            if (!Number.isInteger(idx) || idx < 0 || idx >= parts.length) return;
            const removed = termKey(parts[idx]);
            pinned[key] = pinned[key].filter(t => termKey(t) !== removed);
            target.value = target.value.split(';').map(s => s.trim())
              .filter(s => s && termKey(s) !== removed).join('; ');
          } else {
            target.value = '';
          }
        }
        resetSearchView(true);
        renderChips();
        (chipsWrap.querySelector('[data-clear-filter]') || (target?.offsetWidth ? target : $('sc-more')?.querySelector('summary')))?.focus();
      });
    }

    // Search form submit & reset
    const form = $('sc-search-form');
    if (form) {
      form.onsubmit = ev => { ev.preventDefault(); runSearch(1, false); };
      form.onreset = () => {
        for (const key of Object.keys(pinned)) pinned[key] = [];
        queueMicrotask(() => { resetSearchView(true); renderChips(); });
      };
    }

    // Pagination
    if ($('sc-prev-page')) $('sc-prev-page').onclick = () => runSearch((state.searchResult?.page || 2) - 1, true);
    if ($('sc-next-page')) $('sc-next-page').onclick = () => runSearch((state.searchResult?.page || 1) + 1, true);

    // Login / Team Switch / Logout / Refresh
    const signIn = $('sc-sign-in');
    if (signIn) {
      const form = $('sc-sign-in-form'), error = $('sc-sign-in-error');
      const submit = $('sc-sign-in-submit'), cancel = $('sc-sign-in-cancel');
      const password = $('sc-password'), email = $('sc-email');
      signIn.oncancel = event => { if (submit.disabled) event.preventDefault(); };
      signIn.onclose = () => {
        form.reset();
        error.hidden = true;
        error.textContent = '';
      };
      cancel.onclick = () => signIn.close();
      form.onsubmit = async event => {
        event.preventDefault();
        if (submit.disabled) return;
        submit.disabled = cancel.disabled = true;
        email.readOnly = password.readOnly = true;
        submit.textContent = T('Connexion…', 'Signing in…');
        error.hidden = true;
        try {
          const options = postJson({email: email.value, password: password.value, service_url: $('sc-sign-in-server').textContent});
          password.value = '';
          await req('/api/shared-catalog/login/firebase', options);
          signIn.close();
          await refreshStatusAndOverview();
          if (state.status?.authenticated) {
            setBanner(T('Connexion réussie au catalogue partagé.', 'Signed in to the shared catalog.'), 'good');
            $('sc-logout-btn').focus();
          }
        } catch (err) {
          const messages = {
            invalid_credentials: T('Vérifiez votre adresse e-mail et votre mot de passe.', 'Check your email address and password.'),
            catalog_access_denied: T('Ce compte ne dispose pas d’un accès au catalogue.', 'This account has no catalog access.'),
            login_throttled: T('Trop de tentatives. Réessayez plus tard.', 'Too many attempts. Try again later.'),
            vault_unavailable: T('Le coffre Windows est indisponible.', 'Windows credential storage is unavailable.'),
            server_changed: T('Rouvrez le catalogue avant de vous connecter.', 'Reopen the catalog before signing in.'),
          };
          error.textContent = messages[err.data?.error] || T('Connexion indisponible. Réessayez plus tard.', 'Sign-in unavailable. Try again later.');
          error.hidden = false;
        } finally {
          email.readOnly = password.readOnly = false;
          submit.disabled = cancel.disabled = false;
          submit.textContent = T('Se connecter', 'Sign in');
          if (signIn.open) password.focus();
        }
      };
    }
    if ($('sc-login-btn')) {
      $('sc-login-btn').onclick = async () => {
        if (state.status?.auth_mode === 'firebase') {
          $('sc-sign-in-server').textContent = state.status.service_url;
          signIn.showModal();
          $('sc-email').focus();
          return;
        }
        try {
          const r = await req('/api/shared-catalog/login/browser', postJson({open_browser: true}));
          setBanner('Navigateur système ouvert pour la connexion OIDC. Terminez la connexion puis patientez…', '');
          clearInterval(state.loginPollTimer);
          let attempts = 0;
          state.loginPollTimer = setInterval(async () => {
            attempts++;
            await refreshStatusAndOverview();
            if (state.status?.authenticated || attempts > 60) {
              clearInterval(state.loginPollTimer);
              if (state.status?.authenticated) setBanner('Connexion réussie au catalogue partagé.', 'good');
            }
          }, 1500);
          if (!r.browser_opened && r.authorization_url) {
            setBanner('Ouvrez cette URL dans votre navigateur : ' + r.authorization_url, '');
          }
        } catch (e) {
          setBanner(e.message, 'bad');
        }
      };
    }

    if ($('sc-team-select')) {
      $('sc-team-select').onchange = async ev => {
        const picker = ev.target;
        const teamId = picker.value;
        if (!teamId) return;
        const hadFocus = document.activeElement === picker;
        // Display only the last confirmed team while the server processes the change.
        picker.value = activeSession().active_team_id || '';
        picker.disabled = true;
        try {
          resetSearchView(false);
          invalidateWizardPreview();
          clearQualityDialogs(qualityContextChangedMsg());
          const r = await req('/api/shared-catalog/team', postJson({team_id: teamId}));
          if (r.context_epoch) state.contextEpoch = r.context_epoch;
          state.lastCollection = null;
          state.recoveredOps = [];
          renderRecoveryBanner();
          renderCollectionSummary();
          await refreshStatusAndOverview();
          if (activeSession().active_team_id === teamId) {
            setBanner(T('Équipe active changée. Vos résultats et aperçus précédents ont été effacés.',
              'Active team changed. Previous results and previews were cleared.'), 'good');
          }
        } catch (e) {
          await refreshStatusAndOverview();
          setBanner(e.message, 'bad');
        } finally {
          picker.disabled = false;
          if (hadFocus && !picker.hidden && document.activeElement === document.body) {
            picker.focus({preventScroll: true});
          }
        }
      };
    }

    if ($('sc-logout-btn')) {
      $('sc-logout-btn').onclick = async () => {
        try {
          await req('/api/shared-catalog/logout', postJson({}));
          resetSearchView(false);
          invalidateWizardPreview();
          clearQualityDialogs(qualityContextChangedMsg());
          state.lastCollection = null;
          state.recoveredOps = [];
          renderRecoveryBanner();
          renderCollectionSummary();
          setBanner('Déconnecté du catalogue partagé.', '');
          await refreshStatusAndOverview();
        } catch (e) {
          setBanner(e.message, 'bad');
        }
      };
    }

    if ($('sc-refresh-btn')) $('sc-refresh-btn').onclick = () => refreshStatusAndOverview();
    if ($('sc-conflicts-btn')) $('sc-conflicts-btn').onclick = () => openConflictsDialog();

    // Save selected cards to CRM (preserving provenance!)
    if ($('sc-add-crm-btn')) {
      $('sc-add-crm-btn').onclick = async () => {
        const items = (state.searchResult?.items || []).filter(it =>
          state.selectedIds.has(state.tab === 'decision_makers' ? it.person_id : it.company_id)
        );
        if (!items.length) return;
        try {
          const r = await req('/api/shared-catalog/save-to-crm', postJson({
            kind: state.tab === 'decision_makers' ? 'person' : 'company',
            items,
          }));
          setBanner(`${fmtNum(r.saved_count)} fiche(s) ajoutée(s) à vos Contacts (provenance Catalogue commun préservée).`, 'good');
        } catch (e) {
          setBanner(e.message, 'bad');
        }
      };
    }

    // Add selected cards to a team list
    if ($('sc-add-list-btn')) {
      $('sc-add-list-btn').onclick = async () => {
        const newName = ($('sc-new-list-input')?.value || '').trim();
        let listId = $('sc-target-list-select')?.value || '';
        try {
          if (newName) {
            const created = await req('/api/shared-catalog/lists', postJson({name: newName}));
            listId = created.id;
            $('sc-new-list-input').value = '';
          }
          if (!listId) {
            setBanner('Choisissez une liste ou saisissez un nom de nouvelle liste.', 'warn');
            return;
          }
          const r = await req(`/api/shared-catalog/lists/${encodeURIComponent(listId)}/items`, postJson({
            entity_type: state.tab === 'decision_makers' ? 'person' : 'company',
            entity_ids: [...state.selectedIds],
          }));
          setBanner(`${fmtNum(r.added)} fiche(s) ajoutée(s) à la liste « ${r.name} ».`, 'good');
          await refreshStatusAndOverview();
        } catch (e) {
          setBanner(e.message, 'bad');
        }
      };
    }

    // Manual Entry Dialog
    if ($('sc-manual-btn')) {
      $('sc-manual-btn').onclick = () => {
        $('sc-manual-form')?.reset();
        if ($('sc-manual-error')) $('sc-manual-error').textContent = '';
        $('sc-manual-dialog')?.showModal();
      };
    }
    if ($('sc-manual-form')) {
      $('sc-manual-form').onsubmit = async ev => {
        ev.preventDefault();
        const fd = Object.fromEntries(new FormData(ev.target));
        const companyName = (fd.company_name || '').trim();
        if (!companyName) {
          $('sc-manual-error').textContent = 'Le nom de l’entreprise est obligatoire.';
          return;
        }
        const cps = [];
        if ((fd.email || '').trim()) cps.push({kind: 'email', value: fd.email.trim(), private_only: false});
        if ((fd.phone || '').trim()) cps.push({kind: 'phone', value: fd.phone.trim(), private_only: true});
        if ((fd.linkedin || '').trim()) cps.push({kind: 'linkedin', value: fd.linkedin.trim(), private_only: false});
        const payload = {
          idempotency_key: 'man-' + Date.now() + '-' + Math.random().toString(36).slice(2, 10),
          source_code: 'manual_entry',
          mode: 'manual',
          observed_at: new Date().toISOString(),
          is_human_override: true,
          company: {
            name: companyName,
            domain: (fd.domain || '').trim() || null,
            hq_country: (fd.hq_country || fd.work_country || '').trim() || null,
            registry_scheme: (fd.registry_id || '').trim() ? ((fd.registry_scheme || 'ICE').trim()) : null,
            registry_id: (fd.registry_id || '').trim() || null,
            industry: (fd.industry || '').trim() || null,
          },
          establishment: (fd.work_city || fd.work_country) ? {
            country: (fd.work_country || fd.hq_country || '').trim() || null,
            city: (fd.work_city || '').trim() || null,
            industry: (fd.industry || '').trim() || null,
          } : null,
          person: (fd.full_name || '').trim() ? {
            full_name: fd.full_name.trim(),
            title: (fd.title || '').trim() || 'Contact',
            work_country: (fd.work_country || fd.hq_country || '').trim() || null,
            work_city: (fd.work_city || '').trim() || null,
            contact_points: cps,
          } : null,
          private: (fd.notes || '').trim() ? {notes: fd.notes.trim()} : null,
          expected_team_id: activeSession().active_team_id,
        };
        try {
          await req('/api/shared-catalog/contributions', postJson(payload));
          $('sc-manual-dialog').close();
          setBanner('Saisie manuelle enregistrée au catalogue (notes et téléphone direct conservés en privé équipe).', 'good');
          await refreshStatusAndOverview();
        } catch (e) {
          $('sc-manual-error').textContent = e.message;
        }
      };
    }

    // Correction Dialog Submit (strict 7-field payload, double-submit guard, 409 compare, honest network error)
    if ($('sc-correct-dialog')) {
      $('sc-correct-dialog').oncancel = ev => { if (corrBusy) ev.preventDefault(); };
      $('sc-correct-dialog').onclose = () => {
        if ($('sc-correct-dialog').open) return;
        ++corrSerial;
        corrBusy = false;
        corrState = null;
        if ($('sc-corr-value')) $('sc-corr-value').value = '';
        if ($('sc-corr-error')) $('sc-corr-error').textContent = '';
        if ($('sc-corr-context')) $('sc-corr-context').replaceChildren();
        if ($('sc-corr-conflict-box')) { $('sc-corr-conflict-box').hidden = true; $('sc-corr-conflict-box').replaceChildren(); }
      };
    }
    if ($('sc-detail-drawer')) {
      $('sc-detail-drawer').onclose = () => {
        if ($('sc-detail-drawer').open) return;
        detailSession = null;
        restoreDrawerFocusAndScroll();
      };
    }
    if ($('sc-proofs-dialog')) {
      $('sc-proofs-dialog').onclose = () => {
        if ($('sc-proofs-dialog').open) return;
        ++proofsSerial;
        ++siteAnalyzeSerial;
        siteAnalyzeBusy = false;
        proofsState = null;
      };
    }
    if ($('sc-conflicts-dialog')) {
      $('sc-conflicts-dialog').onclose = () => {
        if ($('sc-conflicts-dialog').open) return;
        ++conflictsSerial;
        conflictsState = null;
      };
    }
    if ($('sc-correct-form')) {
      $('sc-correct-form').onsubmit = async ev => {
        ev.preventDefault();
        if (corrBusy || corrState?.needsReload) return;
        if (!corrState || !sameQualityContext(corrState.snap)) {
          $('sc-corr-error').textContent = qualityContextChangedMsg();
          renderCorrectionContext();
          return;
        }
        const entityType = $('sc-corr-entity-type').value;
        const entityId = $('sc-corr-entity-id').value;
        const fieldName = $('sc-corr-field').value;
        const expectedRevision = Number($('sc-corr-rev').value);
        const newValue = $('sc-corr-value').value.trim();
        if (!entityType || !entityId || !fieldName || !Number.isSafeInteger(expectedRevision) || expectedRevision < 1) {
          $('sc-corr-error').textContent = T('Identifiant ou révision vérifiable manquant : écriture refusée.', 'Missing ID or verifiable revision: write blocked.');
          return;
        }
        if (!newValue) {
          $('sc-corr-error').textContent = T('Saisissez une valeur non vide avant de valider.', 'Enter a non-empty value before validating.');
          return;
        }
        const snap = corrState.snap;
        const mySerial = ++corrSerial;
        corrBusy = true;
        $('sc-corr-error').textContent = '';
        renderCorrectionContext();
        try {
          await req('/api/shared-catalog/corrections', postJson({
            entity_type: entityType,
            entity_id: entityId,
            field_name: fieldName,
            new_value: newValue,
            expected_revision: expectedRevision,
            source_code: 'manual_entry',
            lock_by_human: true,
          }));
          if (mySerial !== corrSerial || !sameQualityContext(snap)) return;
          corrBusy = false;
          $('sc-correct-dialog').close();
          setBanner(T('Correction humaine enregistrée et protégée.', 'Human correction saved and protected.'), 'good');
          const curPage = state.searchResult?.page || 1;
          const drawerBeforeRefresh = detailSession;
          const proofsBeforeRefresh = proofsState;
          const refreshed = await runSearch(curPage, curPage > 1, true);
          if (!sameQualityContext(snap)) return;
          if (detailSession !== drawerBeforeRefresh || proofsState !== proofsBeforeRefresh) return;
          if (detailSession && $('sc-detail-drawer')?.open) {
            const updatedCard = refreshed?.items?.find(it =>
              currentCardKey(detailSession.kind, it) === detailSession.cardKey);
            if (updatedCard) {
              detailSession.card = updatedCard;
              renderDetailDrawer();
            } else {
              $('sc-proofs-dialog')?.close();
              $('sc-detail-drawer').close();
              setBanner(refreshed
                ? T('Correction enregistrée. La fiche ne figure plus sur cette page de résultats.',
                    'Correction saved. The record is no longer on this results page.')
                : T('Correction enregistrée. Relancez la recherche pour actualiser les résultats.',
                    'Correction saved. Search again to refresh the results.'), 'warn');
              return;
            }
          }
          if ($('sc-proofs-dialog')?.open && proofsState?.card) {
            openProofsDialog(proofsState.entityType, detailSession?.card || proofsState.card);
          }
          if ($('sc-conflicts-dialog')?.open) {
            openConflictsDialog();
          }
        } catch (e) {
          if (mySerial !== corrSerial || !sameQualityContext(snap)) return;
          if (e.status === 409 || /revision|concurrency|conflit|conflict/i.test(e.message || '')) {
            corrState.needsReload = true;
            $('sc-corr-error').textContent = T('Cette fiche a changé depuis son ouverture. Comparez les deux valeurs sans écrasement automatique.', 'This record changed since it was opened. Compare both values before overwriting.');
            renderCorrectionConflictBox(null);
            $('sc-corr-reload-btn')?.focus();
          } else if (isTransportOrRetryableError(e)) {
            $('sc-corr-error').textContent = T(
              'Connexion interrompue : la correction n’est ni confirmée ni annulée côté serveur. Votre brouillon est conservé ; relisez la fiche avant de réessayer.',
              'Connection interrupted: the correction is neither confirmed nor cancelled on the server. Your draft is kept; reload the record before retrying.'
            );
          } else {
            $('sc-corr-error').textContent = e.message;
          }
        } finally {
          if (mySerial === corrSerial) {
            corrBusy = false;
            renderCorrectionContext();
          }
        }
      };
    }

    // Open 6-Step Import Wizard from BOTH Prospection → Ma base AND Contacts
    $('contacts-private-list').onclick = () => {
      scopeChosen = true;
      chooseScope(false);
      showTab('directory');
      localDirectory.openSaved();
    };
    $('import-choice').onclose = () => {
      if (!openingNextImportDialog) restoreImportFocus();
    };
    $('import-cancel').onclick = () => $('import-choice').close();
    $('import-local').onclick = () => {
      openingNextImportDialog = true;
      $('import-choice').close();
      openingNextImportDialog = false;
      scopeChosen = true;
      chooseScope(false);
      if (!$('directory').classList.contains('active')) showTab('directory');
      localDirectory.openImport();
    };
    $('import-connect').onclick = () => {
      openingNextImportDialog = true;
      $('import-choice').close();
      openingNextImportDialog = false;
      resumeImportAfterConnect = true;
      const kind = getConnectionStateKind(state.status);
      if (kind === 'server_absent' && typeof goFix === 'function') {
        goFix('settings', 'sc-cfg-url');
        return;
      }
      scopeChosen = true;
      chooseScope(true);
      showTab('directory');
      const target = (kind === 'authenticated' && !$('sc-team-select').hidden)
        ? $('sc-team-select')
        : (!$('sc-login-btn').hidden ? $('sc-login-btn') : $('scope-shared'));
      target?.focus();
    };
    if ($('sc-wiz-open-shared')) {
      $('sc-wiz-open-shared').onclick = () => {
        openingNextImportDialog = true;
        $('sc-import-wizard').close();
        openingNextImportDialog = false;
        lastImportTrigger = null;
        scopeChosen = true;
        chooseScope(true);
        showTab('directory');
        refreshStatusAndOverview();
        $('sc-results-title')?.focus?.();
      };
    }
    $('sc-import-wizard').onclose = () => {
      if ($('sc-import-wizard').open) return;
      importSession = null;
      ++fileRead;
      ++previewSerial;
      commitBusy = false;
      $('sc-wiz-file').value = state.wizFileB64 = state.wizFileName = '';
      state.wizParsed = state.wizCommit = null;
      state.wizRepeatedHeaders = [];
      state.wizAckRepeatedHeaders = new Set();
      state.wizLocalRows = [];
      state.wizExcludedRows = new Set();
      state.wizRowSelectionLimited = false;
      state.wizTemplates = [];
      state.wizBatches = [];
      invalidateWizardPreview();
      if (!openingNextImportDialog) restoreImportFocus();
    };
    $('sc-import-wizard').oncancel = event => { if (commitBusy) event.preventDefault(); };
    document.querySelectorAll('[data-open-import-wizard]').forEach(btn => {
      btn.onclick = () => openImportWizard();
    });

    // Team-original restitution button
    document.querySelectorAll('[data-restitute-team-data]').forEach(btn => {
      btn.onclick = () => downloadCsv('/api/team-data/restitution.csv', 'restitution-donnees-equipe.csv', btn);
    });

    // Wizard Step 1 file input & re-parse triggers
    if ($('sc-wiz-file')) {
      // Keep the selected file if the picker is cancelled. Clear only failed reads.
      $('sc-wiz-file').onchange = async ev => {
        const f = ev.target.files?.[0];
        if (!f) return;
        const session = importSession, read = ++fileRead;
        if (!sameDestination(session)) return setWizardError(changedDestination());
        invalidateWizardPreview();
        state.wizFileB64 = state.wizFileName = '';
        state.wizParsed = null;
        $('sc-wiz-raw-preview').replaceChildren();
        renderWizard();
        let buf;
        try { buf = await f.arrayBuffer(); }
        catch {
          if (read !== fileRead || !sameDestination(session)) return;
          ev.target.value = '';
          return setWizardError(T('Fichier illisible. Choisissez un autre fichier.', 'Cannot read this file. Choose another file.'));
        }
        if (read !== fileRead || !sameDestination(session)) return;
        state.wizFileName = f.name;
        const bytes = new Uint8Array(buf);
        let bin = '';
        for (let i = 0; i < bytes.length; i++) bin += String.fromCharCode(bytes[i]);
        state.wizFileB64 = btoa(bin);
        if ($('sc-wiz-sheet')) $('sc-wiz-sheet').value = '';
        if ($('sc-wiz-delim')) $('sc-wiz-delim').value = '';
        if ($('sc-wiz-header-row')) $('sc-wiz-header-row').value = '';
        await parseWizardFile();
        if (sameDestination(session) && fileRead === read + 1 && !state.wizParsed) ev.target.value = '';
      };
    }
    if ($('sc-wiz-sheet')) {
      $('sc-wiz-sheet').onchange = () => {
        if ($('sc-wiz-header-row')) $('sc-wiz-header-row').value = '';
        parseWizardFile();
      };
    }
    ['sc-wiz-delim', 'sc-wiz-header-row'].forEach(id => {
      const el = $(id);
      if (el) el.onchange = () => parseWizardFile();
    });

    // Wizard blank template downloads
    document.querySelectorAll('[data-blank-tpl]').forEach(btn => {
      btn.onclick = () => {
        const ext = btn.dataset.blankTpl;
        downloadCsv(`/api/shared-catalog/templates/blank.${ext}?kind=${encodeURIComponent(state.wizDestination)}`,
          `modele-sellbird-${state.wizDestination}.${ext}`, btn);
      };
    });

    // Wizard template load / save
    if ($('sc-wiz-tpl-apply')) {
      $('sc-wiz-tpl-apply').onclick = () => {
        const session = importSession;
        if (!sameDestination(session)) return setWizardError(changedDestination(), 'bad');
        const tid = $('sc-wiz-tpl-select')?.value;
        const tpl = state.wizTemplates.find(t => t.id === tid);
        if (!tpl) return;
        state.wizMapping = {...state.wizMapping, ...(tpl.mapping || {})};
        state.wizDestination = tpl.destination_kind || state.wizDestination;
        if ($('sc-wiz-dest')) $('sc-wiz-dest').value = state.wizDestination;
        syncStep3ToPreControls();
        invalidateWizardPreview();
        renderStep2Mapping();
        renderWizard();
        setWizardError(T(`Modèle « ${tpl.name} » appliqué.`, `Template "${tpl.name}" applied.`), 'good');
      };
    }
    if ($('sc-wiz-tpl-save')) {
      $('sc-wiz-tpl-save').onclick = async () => {
        const session = importSession;
        if (!sameDestination(session)) return setWizardError(changedDestination(), 'bad');
        const name = ($('sc-wiz-tpl-name')?.value || '').trim();
        if (!name) {
          setWizardError(T('Indiquez un nom de modèle de correspondance.', 'Enter a mapping template name.'), 'warn');
          return;
        }
        try {
          await req('/api/shared-catalog/imports/templates', postJson({
            name,
            source_preset: state.wizParsed?.detected_preset || 'custom',
            destination_kind: state.wizDestination,
            mapping: state.wizMapping,
          }));
          if (!sameDestination(session)) return;
          $('sc-wiz-tpl-name').value = '';
          await loadWizardTeamMetadata();
          setWizardError(T(
            `Modèle « ${name} » enregistré pour votre équipe (aucune donnée du fichier n’est conservée).`,
            `Template "${name}" saved for your team (no file data is stored).`
          ), 'good');
        } catch (e) {
          if (!sameDestination(session)) return;
          setWizardError(e.message, 'bad');
        }
      };
    }

    // Bidirectional sync between Step 2 pre-preview controls and Step 3 controls
    ['sc-wiz-pre-dest', 'sc-wiz-pre-list-select'].forEach(id => {
      const el = $(id);
      if (el) el.onchange = () => {
        syncPreControlsToStep3();
        invalidateWizardPreview();
        renderWizard();
      };
    });
    if ($('sc-wiz-pre-list-new')) {
      $('sc-wiz-pre-list-new').oninput = () => {
        syncPreControlsToStep3();
        invalidateWizardPreview();
        renderWizard();
      };
    }

    // Wizard Step 3/4 re-preview & invalidation whenever destination/source/list/strategy changes
    async function refreshPreview() {
      invalidateWizardPreview();
      renderWizard();
      try { await runWizardServerPreview(); }
      catch (e) { setWizardError(e.message, 'bad'); }
      finally { renderWizard(); }
    }
    ['sc-wiz-dest', 'sc-wiz-source', 'sc-wiz-list-select'].forEach(id => {
      const el = $(id);
      if (el) el.onchange = () => {
        syncStep3ToPreControls();
        if (state.wizStep === 3) refreshPreview();
        else { invalidateWizardPreview(); renderWizard(); }
      };
    });
    if ($('sc-wiz-list-new')) {
      $('sc-wiz-list-new').oninput = () => {
        syncStep3ToPreControls();
        invalidateWizardPreview();
        renderWizard();
      };
    }
    document.querySelectorAll('input[name="sc-wiz-strategy"]').forEach(inp => {
      inp.onchange = () => {
        state.wizStrategy = inp.value;
        invalidateWizardPreview();
        renderWizard();
      };
    });
    if ($('sc-wiz-refresh-preview')) {
      $('sc-wiz-refresh-preview').onclick = refreshPreview;
    }

    // Wizard Step 5 confirmation checkbox
    if ($('sc-wiz-confirm-chk')) $('sc-wiz-confirm-chk').onchange = () => renderWizard();

    // Wizard Navigation (Prev / Next / Commit)
    if ($('sc-wiz-prev')) {
      $('sc-wiz-prev').onclick = () => {
        if (state.wizStep > 1 && !commitBusy) {
          ++previewSerial;
          state.wizStep--;
          setWizardError('');
          renderWizard();
        }
      };
    }
    if ($('sc-wiz-next')) {
      $('sc-wiz-next').onclick = async () => {
        const session = importSession;
        const nextBtn = $('sc-wiz-next');
        nextBtn.disabled = true;
        setWizardError('');
        try {
          if (state.wizStep === 1) {
            state.wizStep = 2;
            renderStep2Mapping();
            renderStep2RowReview();
          } else if (state.wizStep === 2) {
            syncPreControlsToStep3();
            const ok = await runWizardServerPreview();
            if (ok) state.wizStep = 3;
          } else if (state.wizStep === 3) {
            state.wizStep = 4;
          } else if (state.wizStep === 4) {
            const strat = document.querySelector('input[name="sc-wiz-strategy"]:checked');
            state.wizStrategy = strat ? strat.value : 'fill_empty';
            const ok = await runWizardServerPreview();
            if (ok) state.wizStep = 5;
          } else if (state.wizStep === 5) {
            await runWizardCommit();
          }
        } catch (e) {
          if (session === importSession) setWizardError(e.message, 'bad');
        } finally {
          renderWizard();
        }
      };
    }

    // Open SQLite Transition Assistant (Fictional 644-record simulation)
    if ($('sc-open-sqlite-transition-btn')) {
      $('sc-open-sqlite-transition-btn').onclick = () => openSqliteTransitionDialog();
    }

    // Close modals & right-side detail drawer
    document.querySelectorAll('#sc-import-wizard [data-sc-close], #sc-manual-dialog [data-sc-close], #sc-correct-dialog [data-sc-close], #sc-conflicts-dialog [data-sc-close], #sc-proofs-dialog [data-sc-close], #sc-detail-drawer [data-sc-close], #sc-paid-confirm-dialog [data-sc-close], #sc-sqlite-transition-dialog [data-sc-close]')
      .forEach(btn => { btn.onclick = () => {
        const dialog = btn.closest('dialog');
        if (dialog === $('sc-correct-dialog') && corrBusy) return;
        if (dialog !== $('sc-import-wizard') || !commitBusy) dialog?.close();
      }; });

    bindRoleSuggestions();
  }

  async function openSqliteTransitionDialog() {
    const dlg = $('sc-sqlite-transition-dialog');
    const body = $('sc-sqt-body');
    if (!dlg || !body) return;
    body.innerHTML = '<p class="muted">Préparation d’une copie fictive de 644 fiches et 2 lots d’import (zéro lecture de vos données réelles)…</p>';
    dlg.showModal();
    try {
      const prev = await req('/api/shared-catalog/sqlite-transition/preview', postJson({}));
      renderSqliteTransitionView(prev, null, null);
    } catch (e) {
      body.innerHTML = `<p class="dir-error">${esc(e.message)}</p>`;
    }
  }

  function renderSqliteTransitionView(prev, execRes = null, rollbackRes = null) {
    const body = $('sc-sqt-body');
    if (!body) return;
    const summary = prev.summary || {};
    const destRows = Array.isArray(prev.field_destinations) ? prev.field_destinations : [];
    const sampleItems = Array.isArray(prev.sample_records) ? prev.sample_records : [];
    const execHtml = execRes
      ? `<div class="sc-banner good"><strong>Migration fictive appliquée</strong> · Créés : ${fmtNum(execRes.created)} · Complétés : ${fmtNum(execRes.enriched)} · Doublons évités : ${fmtNum(execRes.duplicates)} · Privés conservés : ${fmtNum(execRes.private_kept)} · Retraits préservés : ${fmtNum(execRes.withdrawn_skipped)} · Relance idempotente : ${execRes.idempotent_replay_duplicates ? `${fmtNum(execRes.idempotent_replay_duplicates)} doublon(s) évité(s)` : '0 doublon ajouté'}</div>`
      : '';
    const rbHtml = rollbackRes
      ? `<div class="sc-banner good"><strong>Retour arrière vérifié</strong> · Fiches retirées du lot simulé : ${fmtNum(rollbackRes.reverted_records)} · Modifications ultérieures préservées : ${fmtNum(rollbackRes.preserved_later_edits)} · Annuaire personnel intact : ${rollbackRes.personal_directory_untouched ? 'Oui' : 'Non'}</div>`
      : '';

    body.innerHTML = `${execHtml}${rbHtml}
      <div class="sc-banner warn"><strong>Simulation hors données personnelles :</strong> ${esc(prev.notice || 'Copie SQLite fictive isolée uniquement (644 fiches + 2 imports synthétiques). Aucun fichier réel ni dossier surveillé n’est lu ou modifié.')}</div>
      <div class="sc-kpis">
        <div class="sc-kpi"><strong>${fmtNum(summary.total_cards)}</strong><span>Fiches simulées</span></div>
        <div class="sc-kpi"><strong>${fmtNum(summary.import_batches)}</strong><span>Lots d’import</span></div>
        <div class="sc-kpi"><strong>${fmtNum(summary.duplicates_detected)}</strong><span>${T('Doublons', 'Duplicates')}</span></div>
        <div class="sc-kpi"><strong>${fmtNum(summary.conflicts_detected)}</strong><span>${T('Conflits', 'Conflicts')}</span></div>
        <div class="sc-kpi"><strong>${fmtNum(summary.private_only_cards)}</strong><span>Fiches privées</span></div>
        <div class="sc-kpi"><strong>${fmtNum(summary.withdrawn_or_blocked)}</strong><span>Retraits / oppositions</span></div>
      </div>
      <div class="sc-subcard">
        <h3>Destination par champ avant confirmation (${Object.entries(prev.country_breakdown || {}).map(([k, v]) => `${k}: ${v}`).join(' · ')})</h3>
        <div class="sc-table-wrap"><table class="sc-table">
          <thead><tr><th>Champ source SQLite</th><th>Destination après bascule</th><th>Règle appliquée</th></tr></thead>
          <tbody>${destRows.map(d => `<tr><td><b>${esc(d.source_field)}</b></td><td><span class="sc-badge ${d.visibility === 'shared' ? 'accent' : (d.visibility === 'blocked' ? 'bad' : 'good')}">${esc(d.destination)}</span></td><td>${esc(d.rule)}</td></tr>`).join('')}</tbody>
        </table></div>
      </div>
      <div class="sc-subcard">
        <h3>Aperçu d’échantillon (${fmtNum(sampleItems.length)} fiches représentatives)</h3>
        <div class="sc-diff-list">${sampleItems.map(s => `<div><span class="sc-badge">${esc(s.country)}</span> <b>${esc(s.company)}</b> · ${esc(s.person || 'Entreprise seule')} · ${esc(s.disposition)}</div>`).join('')}</div>
      </div>
      <div class="sc-actions-group">
        <button type="button" class="btn btn-primary btn-sm" id="sc-sqt-confirm-btn">Confirmer l’import fictif + vérifier relance sans doublon</button>
        <button type="button" class="btn btn-secondary btn-sm" id="sc-sqt-rollback-btn" ${execRes ? '' : 'disabled'}>Tester le retour arrière (préserve modifs ultérieures)</button>
        <button type="button" class="btn btn-ghost btn-sm" id="sc-sqt-cancel-btn">Annuler sans écrire</button>
      </div>`;

    if ($('sc-sqt-cancel-btn')) {
      $('sc-sqt-cancel-btn').onclick = async () => {
        await req('/api/shared-catalog/sqlite-transition/cancel', postJson({sandbox_id: prev.sandbox_id})).catch(() => {});
        $('sc-sqlite-transition-dialog').close();
      };
    }
    if ($('sc-sqt-confirm-btn')) {
      $('sc-sqt-confirm-btn').onclick = async () => {
        const res = await req('/api/shared-catalog/sqlite-transition/commit', postJson({sandbox_id: prev.sandbox_id, test_idempotent_rerun: true}));
        renderSqliteTransitionView(prev, res, null);
      };
    }
    if ($('sc-sqt-rollback-btn')) {
      $('sc-sqt-rollback-btn').onclick = async () => {
        const rb = await req('/api/shared-catalog/sqlite-transition/rollback', postJson({sandbox_id: prev.sandbox_id}));
        renderSqliteTransitionView(prev, execRes, rb);
      };
    }
  }

  let scopeChosen = false;
  function chooseScope(shared) {
    if (!shared) stopCollectionPoll();
    $('scope-local').setAttribute('aria-pressed', String(!shared));
    $('scope-shared').setAttribute('aria-pressed', String(shared));
    if ($('scope-external')) $('scope-external').setAttribute('aria-pressed', 'false');
    $('private-space').hidden = shared;
    if ($('private-actions')) $('private-actions').hidden = shared;
    $('shared-actions').hidden = !shared;
    $('sc-workspace').hidden = !shared;
  }
  function init() {
    $('scope-local').onclick = () => { scopeChosen = true; chooseScope(false); };
    $('scope-shared').onclick = () => { scopeChosen = true; chooseScope(true); };
    bindEvents();
    renderChips();
    renderResults();
    renderSettingsConnectionState();
    document.addEventListener('sellbird-language-change', () => {
      renderConnectionBar();
      renderOverview();
      renderChips();
      populateConnectorDropdown();
      renderResults();
      renderCollectionSummary();
      if ($('sc-detail-drawer')?.open) renderDetailDrawer();
      if ($('sc-proofs-dialog')?.open) renderProofsView();
      if ($('sc-conflicts-dialog')?.open) renderConflictsView();
      if ($('sc-correct-dialog')?.open) renderCorrectionContext();
      if ($('import-choice')?.open) applyImportChoiceState();
      if ($('sc-import-wizard')?.open) {
        if (importSession) $('sc-wiz-title').textContent = `${T('Importer', 'Import')} · ${importSession.teamName}`;
        renderWizardTeamBar();
        populateListDropdowns();
        renderWizardTemplates();
        renderWizardHistory();
        renderStep1RawPreview();
        renderStep2Mapping();
        renderStep2RowReview();
        renderStep3Preview();
        renderStep5Summary();
        if (state.wizCommit) renderStep6Result(state.wizCommit);
        renderWizard();
      }
    });
    window.addEventListener('hashchange', () => {
      if (location.hash && location.hash !== '#directory') stopCollectionPoll();
    });
    if (document.querySelector('#directory.active')) refreshStatusAndOverview();
    else refreshAdminConfig();
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }

  window.sellbirdProspection = {
    open: () => {
      refreshStatusAndOverview();
      renderChips();
      renderResults();
    },
    openImportWizard,
    refreshStatus: refreshStatusAndOverview,
  };
})();
