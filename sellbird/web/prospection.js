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
    config: null,
    overview: null,
    tab: 'decision_makers', // decision_makers | companies
    searchSerial: 0,
    contextEpoch: 1,
    hasSearched: false,
    loading: false,
    error: '',
    quotaError: '',
    searchResult: null,
    trialResult: null,
    trialError: null,
    trialMode: false,
    hadAuthenticatedSession: false,
    pendingHandoff: null,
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
      const message = T('Recherche gratuite parmi les fiches déjà disponibles dans Lodége, sans consulter d’autres sites.', 'Search existing Lodége records for free without checking other websites.');
      if (hint) hint.textContent = message;
      if (modeHint) modeHint.textContent = message;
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
      opts.push('<option value="internal">' + T('Base Lodége uniquement', 'Lodége database only') + '</option>');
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
      const modeOpts = ['<option value="internal">' + T('Base Lodége uniquement', 'Lodége database only') + '</option>'];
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

    const searchButtons = document.querySelectorAll('.sc-search-submit');
    if (searchButtons.length) {
      const sess = activeSession();
      const connKind = getConnectionStateKind(state.status);
      const blockedByAuthState = connKind === 'logout_incomplete' || connKind === 'vault_unavailable';
      const canRunAuth = Boolean(state.status?.authenticated && sess.active_team_id);
      const canRunGuest = Boolean(!state.status?.authenticated && !blockedByAuthState);
      const canRun = Boolean((canRunAuth || canRunGuest) && hasEffectiveCriteria() && !state.loading);
      for (const btn of searchButtons) btn.disabled = !canRun;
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
    state.quotaError = '';
    state.selectedIds.clear();
    clearReviewState(true);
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
    if (st.state_kind === 'logout_incomplete' || st.cleanup_pending) return 'logout_incomplete';
    if (st.state_kind === 'vault_unavailable' || st.error === 'vault_unavailable') return 'vault_unavailable';
    if (st.state_kind === 'forbidden' || st.reason === 'forbidden' || st.http_status === 403 || st.status_code === 403) return 'forbidden';
    if (st.state_kind === 'service_down' || st.error) return 'service_down';
    if (st.authenticated) return 'authenticated';
    return 'session_expired';
  }

  function logoutIncompleteDesc(st) {
    const remoteTxt = st?.remote_revocation === 'confirmed'
      ? T('Révocation distante confirmée.', 'Remote revocation confirmed.')
      : st?.remote_revocation === 'uncertain'
        ? T('Révocation distante incertaine.', 'Remote revocation uncertain.')
        : '';
    if (st?.persistence_ok === false) {
      return T(
        'Session bloquée en mémoire uniquement : le disque local et le coffre Windows ont refusé l’enregistrement. Vos contacts privés restent accessibles.',
        'Session blocked in memory only: local disk and Windows vault refused to save the cleanup state. Your private contacts remain accessible.'
      ) + (remoteTxt ? ' ' + remoteTxt : '');
    }
    return T(
      'Nettoyage du coffre Windows incomplet. La reprise silencieuse est bloquée au redémarrage. Vos contacts privés restent accessibles.',
      'Windows vault cleanup is incomplete. Silent reuse on restart is blocked. Your private contacts remain accessible.'
    ) + (remoteTxt ? ' ' + remoteTxt : '');
  }

  async function applyLogoutOrCleanup(url) {
    const resp = await authFetch(url, postJson({}));
    if (typeof lockIfRefused === 'function' && await lockIfRefused(resp)) return;
    const data = await resp.json().catch(() => ({}));
    if (data.noop && data.authenticated) {
      await refreshStatusAndOverview();
      return;
    }
    resetSearchView(false);
    invalidateWizardPreview();
    clearQualityDialogs(qualityContextChangedMsg());
    state.lastCollection = null;
    state.recoveredOps = [];
    renderRecoveryBanner();
    renderCollectionSummary();
    if (!resp.ok || data.cleanup_pending || data.persistence_ok === false) {
      setBanner(logoutIncompleteDesc(data), 'bad');
    } else if (data.remote_revocation === 'uncertain') {
      setBanner(
        T(
          'Déconnecté localement (coffre effacé), mais révocation distante incertaine : le serveur n’a pas pu confirmer la fermeture.',
          'Signed out locally (vault cleared), but remote revocation is uncertain: the server could not confirm closure.'
        ),
        'warn'
      );
    } else {
      setBanner(T('Déconnecté du catalogue partagé.', 'Signed out from the shared catalog.'), '');
    }
    await refreshStatusAndOverview();
  }

  async function runPendingCleanup() {
    try {
      await applyLogoutOrCleanup('/api/shared-catalog/cleanup');
    } catch (e) {
      setBanner(e.message, 'bad');
    }
  }

  function catalogConnectLabel() {
    if (state.config?.has_custom_config) {
      return state.status?.auth_mode === 'firebase'
        ? T('Connexion au serveur personnalisé', 'Sign in to custom server')
        : T('Configurer le serveur', 'Configure server');
    }
    return T('Se connecter', 'Sign in');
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
    const mkBtn = (label, cls, onClick, id = '') => {
      const b = document.createElement('button');
      b.type = 'button';
      if (id) b.id = id;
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
      acts.appendChild(mkBtn(catalogConnectLabel(), 'btn-primary', () => connectToLodegeCatalog(), 'sc-settings-connect-lodege-btn'));
      acts.appendChild(mkBtn(T('Configurer l’adresse', 'Configure address'), 'btn-secondary', () => $('sc-cfg-url')?.focus()));
    } else if (kind === 'authenticated') {
      const sess = activeSession();
      const teams = Array.isArray(sess.teams) ? sess.teams : [];
      const teamObj = teams.find(t => t.team_id === sess.active_team_id);
      const teamTxt = !teams.length
        ? T('Aucune équipe attribuée', 'No team assigned')
        : (teamObj ? (teamObj.team_name || teamObj.team_id) : (sess.active_team_id || T('Aucune équipe active', 'No active team')));
      const roleTxt = !teams.length
        ? T('En attente d’attribution', 'Pending assignment')
        : (canModerate()
          ? T('Modérateur catalogue', 'Catalog moderator')
          : roleLabelFr(sess.active_team_role));
      card.classList.add(teams.length ? 'is-ok' : 'is-warn');
      pill.className = teams.length ? 'sc-pill-status ok' : 'sc-pill-status warn';
      pill.innerHTML = `<span class="sc-dot"></span>${esc(teams.length ? T('Compte connecté', 'Account connected') : T('Connecté · sans équipe', 'Connected · no team'))}`;
      desc.textContent = `${sess.email || sess.display_name || T('Compte connecté', 'Connected account')} · ${T('Équipe', 'Team')} : ${teamTxt} · ${roleTxt}`;
      acts.appendChild(mkBtn(T('Ouvrir Prospection', 'Open Prospection'), 'btn-primary', () => {
        if (typeof goTab === 'function') goTab('directory');
        chooseScope(true);
      }));
      acts.appendChild(mkBtn(T('Déconnexion', 'Sign out'), 'btn-ghost', () => {
        applyLogoutOrCleanup('/api/shared-catalog/logout').catch(e => setBanner(e.message, 'bad'));
      }, 'sc-settings-logout-btn'));
      if (resumeImportAfterConnect && sess.active_team_id) {
        acts.appendChild(mkBtn(T('Reprendre l’import', 'Resume import'), 'btn-secondary', () => {
          resumeImportAfterConnect = false;
          openImportOptions();
        }));
      }
    } else if (kind === 'logout_incomplete') {
      card.classList.add('is-bad');
      pill.className = 'sc-pill-status bad';
      pill.innerHTML = `<span class="sc-dot"></span>${esc(T('Nettoyage incomplet', 'Cleanup incomplete'))}`;
      desc.textContent = logoutIncompleteDesc(st);
      acts.appendChild(mkBtn(T('Terminer le nettoyage', 'Finish cleanup'), 'btn-primary', () => runPendingCleanup()));
    } else if (kind === 'vault_unavailable') {
      card.className = 'settings-conn-card is-bad';
      pill.className = 'sc-pill-status bad';
      pill.innerHTML = `<span class="sc-dot"></span>${esc(T('Coffre indisponible', 'Vault unavailable'))}`;
      desc.textContent = T(
        'Le coffre Windows est temporairement inaccessible. Déverrouillez-le puis réessayez. Vos contacts privés restent accessibles.',
        'Windows credential storage is temporarily unavailable. Unlock it and retry. Your private contacts remain accessible.'
      );
      acts.appendChild(mkBtn(T('Réessayer', 'Retry'), 'btn-secondary', () => refreshStatusAndOverview()));
    } else if (kind === 'forbidden') {
      card.classList.add('is-bad');
      pill.className = 'sc-pill-status bad';
      pill.innerHTML = `<span class="sc-dot"></span>${esc(T('Accès refusé (403)', 'Access denied (403)'))}`;
      desc.textContent = st?.message || st?.error || T(
        'Votre compte est identifié mais ne dispose pas des droits requis pour cet espace ou cette équipe.',
        'Your account is recognized but lacks the required permissions for this workspace or team.'
      );
      acts.appendChild(mkBtn(catalogConnectLabel(), 'btn-primary', () => connectToLodegeCatalog(), 'sc-settings-connect-lodege-btn'));
      acts.appendChild(mkBtn(T('Vérifier mon accès', 'Check access'), 'btn-secondary', () => refreshStatusAndOverview()));
    } else if (kind === 'service_down') {
      card.classList.add('is-bad');
      pill.className = 'sc-pill-status bad';
      pill.innerHTML = `<span class="sc-dot"></span>${esc(T('Service indisponible / hors ligne', 'Service unavailable / offline'))}`;
      desc.textContent = st?.message || st?.error || T(
        'Le serveur catalogue est momentanément injoignable. Aucune opération automatique n’est lancée.',
        'The catalog server is temporarily unreachable. No automatic operation is running.'
      );
      acts.appendChild(mkBtn(T('Réessayer', 'Retry'), 'btn-secondary', () => refreshStatusAndOverview()));
    } else {
      card.classList.add('is-warn');
      pill.className = 'sc-pill-status warn';
      pill.innerHTML = `<span class="sc-dot"></span>${esc(T('Rechercher dans Lodége', 'Search Lodége'))}`;
      desc.textContent = T(
        'Connectez-vous manuellement avec votre compte individuel pour accéder au catalogue partagé.',
        'Sign in manually with your individual account to access the shared catalog.'
      );
      acts.appendChild(mkBtn(catalogConnectLabel(), 'btn-primary', () => connectToLodegeCatalog(), 'sc-settings-connect-lodege-btn'));
    }
  }

  function remainingDiscoveries() {
    const value = state.trialResult?.remaining ?? state.status?.trial_remaining;
    return Number.isInteger(value) && value >= 0 ? value : null;
  }

  function renderConnectionBar() {
    const pill = $('sc-conn-pill');
    const userMeta = $('sc-user-meta');
    const teamSel = $('sc-team-select');
    const loginBtn = $('sc-login-btn');
    const cleanupBtn = $('sc-cleanup-btn');
    const logoutBtn = $('sc-logout-btn');
    const st = state.status;
    renderSettingsConnectionState();
    renderAdminConfigSource();

    if (!pill) return;
    teamSel.removeAttribute('title');
    if (cleanupBtn) cleanupBtn.hidden = true;
    const kind = getConnectionStateKind(st);
    if (kind === 'authenticated') state.hadAuthenticatedSession = true;
    const isVisitorDiscovery = (
      kind === 'server_absent'
      || (kind === 'session_expired' && !st?.reason && !state.hadAuthenticatedSession && st?.visitor_mode !== false && !st?.had_session)
    );
    const connectBannerBtn = $('sc-connect-lodege-btn');
    if (connectBannerBtn) {
      connectBannerBtn.hidden = (kind === 'authenticated' || kind === 'logout_incomplete' || kind === 'vault_unavailable');
      connectBannerBtn.textContent = catalogConnectLabel();
    }
    const actBtn = $('sc-open-activity-btn');
    const listsBtn = $('sc-open-lists-btn');
    const manualBtn = $('sc-manual-btn');
    const isGuestMode = kind !== 'authenticated';
    if ($('sc-history')) $('sc-history').hidden = !isGuestMode;
    if (actBtn) actBtn.hidden = isGuestMode;
    if (listsBtn) listsBtn.hidden = isGuestMode;
    if (manualBtn) manualBtn.hidden = isGuestMode;
    if (isVisitorDiscovery) {
      const rem = remainingDiscoveries();
      const lim = Number(st?.trial_limit || state.trialResult?.trial_limit || 20);
      pill.className = 'sc-pill-status';
      pill.innerHTML = `<span class="sc-dot"></span>${esc(T('Mode découverte', 'Discovery mode'))}`;
      userMeta.textContent = rem === 0
        ? T(`Vous avez consulté vos ${lim} fiches gratuites. Retrouvez-les dans « Mes découvertes » ou connectez-vous pour en découvrir d’autres.`,
            `You’ve viewed all ${lim} free contacts. Open My discoveries to see them again or sign in to find new contacts.`)
        : rem !== null
        ? T(
          `Il vous reste ${rem} fiche${rem > 1 ? 's' : ''} gratuite${rem > 1 ? 's' : ''} sur ${lim}.`,
          `You have ${rem} of ${lim} free contacts remaining.`
        )
        : T(
          `Testez jusqu’à ${lim} fiches professionnelles sans compte. Vos contacts privés restent disponibles hors connexion.`,
          `Preview up to ${lim} business cards without an account. Your private contacts stay available offline.`
        );
      teamSel.hidden = true;
      loginBtn.hidden = true;
      logoutBtn.hidden = true;
      if (actBtn) actBtn.disabled = true;
      if (listsBtn) listsBtn.disabled = true;
      if (manualBtn) {
        manualBtn.disabled = true;
        manualBtn.title = T(
          'Connectez-vous pour ajouter au catalogue partagé, ou utilisez Mes contacts → + Nouvelle fiche.',
          'Sign in to add to the shared catalog, or use My contacts → + New card.'
        );
      }
      renderChips();
      return;
    }
    if (manualBtn) {
      manualBtn.disabled = false;
      manualBtn.removeAttribute('title');
    }

    if (kind === 'authenticated') {
      const sess = activeSession();
      const teams = Array.isArray(sess.teams) ? sess.teams : [];
      if (!teams.length) {
        pill.className = 'sc-pill-status warn';
        pill.innerHTML = `<span class="sc-dot"></span>${esc(T('Connecté · sans équipe', 'Connected · no team'))}`;
        userMeta.textContent = `${sess.email || sess.display_name || T('Compte connecté', 'Connected account')} · ${T('Aucune équipe attribuée', 'No team assigned')}`;
        teamSel.hidden = true;
      } else {
        pill.className = 'sc-pill-status ok';
        pill.innerHTML = `<span class="sc-dot"></span>${esc(T('Connecté', 'Connected'))}`;
        const roleLabel = canModerate()
          ? T('Modérateur catalogue', 'Catalog moderator')
          : (sess.active_team_role === 'team_admin' ? T('Administrateur d’équipe', 'Team admin') : T('Membre', 'Member'));
        userMeta.textContent = `${sess.email || sess.display_name || T('Compte connecté', 'Connected account')} · ${roleLabel}`;
        teamSel.hidden = false;
        teamSel.innerHTML = teams.map(t => (
          `<option value="${esc(t.team_id)}" ${t.team_id === sess.active_team_id ? 'selected' : ''}>`
          + `${esc(t.team_name || t.team_id)}</option>`
        )).join('');
        if (!sess.active_team_id && teams.length) {
          teamSel.insertAdjacentHTML('afterbegin', `<option value="" selected>${esc(T('Choisir une équipe…', 'Choose a team…'))}</option>`);
        }
        teamSel.title = teamSel.selectedOptions[0]?.textContent || '';
      }
      loginBtn.hidden = true;
      logoutBtn.hidden = false;
      if (actBtn) actBtn.disabled = !sess.active_team_id;
      if (listsBtn) listsBtn.disabled = !sess.active_team_id;
    } else if (kind === 'logout_incomplete') {
      pill.className = 'sc-pill-status bad';
      pill.innerHTML = `<span class="sc-dot"></span>${esc(T('Nettoyage incomplet', 'Cleanup incomplete'))}`;
      userMeta.textContent = logoutIncompleteDesc(st);
      teamSel.hidden = true;
      loginBtn.hidden = true;
      if (cleanupBtn) cleanupBtn.hidden = false;
      logoutBtn.hidden = true;
      if (actBtn) actBtn.disabled = true;
      if (listsBtn) listsBtn.disabled = true;
    } else if (kind === 'vault_unavailable') {
      pill.className = 'sc-pill-status bad';
      pill.innerHTML = `<span class="sc-dot"></span>${esc(T('Coffre indisponible', 'Vault unavailable'))}`;
      userMeta.textContent = T(
        'Le coffre Windows est temporairement inaccessible. Déverrouillez-le puis réessayez.',
        'Windows credential storage is temporarily unavailable. Unlock it and retry.'
      );
      teamSel.hidden = true;
      loginBtn.hidden = true;
      logoutBtn.hidden = true;
      if (actBtn) actBtn.disabled = true;
      if (listsBtn) listsBtn.disabled = true;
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
      if (actBtn) actBtn.disabled = true;
      if (listsBtn) listsBtn.disabled = true;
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
      if (actBtn) actBtn.disabled = true;
      if (listsBtn) listsBtn.disabled = true;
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
      if (actBtn) actBtn.disabled = true;
      if (listsBtn) listsBtn.disabled = true;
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
      if ($('sc-review-bar')) $('sc-review-bar').hidden = true;
      if (selBar) selBar.hidden = true;
      if (pagBar) pagBar.hidden = true;
      return;
    }

    // Distinct handling of the 5 connection/error/offline/unauthenticated/empty states
    const connKind = getConnectionStateKind(state.status);
    const discoveriesView = currentTab === 'contacts-discoveries';
    if (discoveriesView && state.status?.authenticated) {
      if (titleEl) titleEl.textContent = T('Mes découvertes', 'My discoveries');
      container.textContent = T('Les fiches découverte sont accessibles en mode visiteur sur ce PC.',
        'Discovery contacts are available in guest mode on this PC.');
      return;
    }
    if (!state.status?.authenticated && [state.trialResult, state.trialError].some(
      result => result && Boolean(result.history) === discoveriesView)) {
      renderTrialResults(container, titleEl, selBar, pagBar);
      return;
    }
    if (state.status && connKind === 'server_absent' && !state.hasSearched) {
      if (titleEl) titleEl.textContent = state.tab === 'decision_makers' ? T('Décideurs', 'Decision makers') : T('Entreprises', 'Companies');
      container.innerHTML = `<div class="sc-empty-box"><strong>${esc(T('Rechercher dans Lodége', 'Search Lodége'))}</strong>`
        + `<p>${esc(T('Saisissez un poste, un pays, une ville ou un secteur puis cliquez sur Rechercher (aperçu jusqu’à 20 fiches), ou importez votre fichier pour préparer une campagne.', 'Enter a job title, country, city or industry and click Search (preview up to 20 cards), or import your file to prepare a campaign.'))}</p>`
        + '<div class="sc-actions-group" style="justify-content:center;margin-top:10px">'
        + `<button type="button" class="btn btn-primary btn-sm" id="sc-empty-import">${esc(T('Importer un fichier', 'Import a file'))}</button>`
        + `<button type="button" class="btn btn-secondary btn-sm" id="sc-empty-local">${esc(T('Mes contacts', 'My contacts'))}</button></div></div>`;
      if ($('sc-empty-import')) $('sc-empty-import').onclick = openImportWizard;
      if ($('sc-empty-local')) $('sc-empty-local').onclick = () => chooseScope(false);
      if (selBar) selBar.hidden = true;
      if (pagBar) pagBar.hidden = true;
      return;
    }

    if (connKind === 'logout_incomplete') {
      if (titleEl) titleEl.textContent = T('Nettoyage incomplet', 'Cleanup incomplete');
      container.innerHTML = `<div class="sc-empty-box sc-error-box"><strong>${esc(T('Déconnexion incomplète — nettoyage requis', 'Incomplete sign-out — cleanup required'))}</strong><p>${esc(logoutIncompleteDesc(state.status))}</p>`
        + `<div class="sc-actions-group" style="justify-content:center;margin-top:10px">`
        + `<button type="button" class="btn btn-primary btn-sm" id="sc-empty-cleanup-btn">${esc(T('Terminer le nettoyage', 'Finish cleanup'))}</button></div></div>`;
      if ($('sc-empty-cleanup-btn')) $('sc-empty-cleanup-btn').onclick = () => runPendingCleanup();
      if (selBar) selBar.hidden = true;
      if (pagBar) pagBar.hidden = true;
      return;
    }

    if (connKind === 'vault_unavailable') {
      if (titleEl) titleEl.textContent = T('Coffre indisponible', 'Vault unavailable');
      container.innerHTML = `<div class="sc-empty-box sc-error-box"><strong>${esc(T('Coffre Windows indisponible', 'Windows vault unavailable'))}</strong>`
        + `<p>${esc(T('Déverrouillez le coffre Windows puis réessayez. Aucune session n’a été effacée.', 'Unlock Windows credential storage and retry. No session was erased.'))}</p>`
        + `<div class="sc-actions-group" style="justify-content:center;margin-top:10px">`
        + `<button type="button" class="btn btn-secondary btn-sm" id="sc-retry-status-btn">${esc(T('Réessayer', 'Retry'))}</button></div></div>`;
      if ($('sc-retry-status-btn')) $('sc-retry-status-btn').onclick = () => { state.error = ''; refreshStatusAndOverview(); renderResults(); };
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

    if (state.quotaError) {
      if (titleEl) titleEl.textContent = T('Limite atteinte', 'Limit reached');
      container.innerHTML = `<div class="sc-empty-box sc-error-box"><strong>${esc(T('Limite atteinte sur le catalogue partagé', 'Shared catalog limit reached'))}</strong>`
        + `<p>${esc(state.quotaError)}</p>`
        + `<p>${esc(T('Vos contacts privés sur ce PC restent consultables hors connexion.', 'Your private contacts on this PC remain available offline.'))}</p>`
        + `<div class="sc-actions-group" style="justify-content:center;margin-top:10px">`
        + `<button type="button" class="btn btn-secondary btn-sm" id="sc-retry-status-btn">${esc(T('Réessayer', 'Retry'))}</button></div></div>`;
      if ($('sc-retry-status-btn')) $('sc-retry-status-btn').onclick = () => { state.quotaError = ''; state.error = ''; renderResults(); };
      if (selBar) selBar.hidden = true;
      if (pagBar) pagBar.hidden = true;
      return;
    }

    if (state.error || connKind === 'service_down') {
      if (titleEl) titleEl.textContent = T('Service indisponible', 'Service unavailable');
      const errMsg = state.error || state.status?.message || state.status?.error || T('Le serveur est temporairement injoignable.', 'The server is temporarily unreachable.');
      container.innerHTML = `<div class="sc-empty-box sc-error-box"><strong>${esc(T('Panne ou indisponibilité du serveur', 'Server outage or unavailable'))}</strong><p>${esc(errMsg)}</p>`
        + `<div class="sc-actions-group" style="justify-content:center;margin-top:10px">`
        + `<button type="button" class="btn btn-secondary btn-sm" id="sc-retry-status-btn">${esc(T('Réessayer', 'Retry'))}</button></div></div>`;
      if ($('sc-retry-status-btn')) $('sc-retry-status-btn').onclick = () => { state.error = ''; refreshStatusAndOverview(); renderResults(); };
      if (selBar) selBar.hidden = true;
      if (pagBar) pagBar.hidden = true;
      return;
    }

    if (state.status?.authenticated) {
      const sess = activeSession();
      const teams = Array.isArray(sess.teams) ? sess.teams : [];
      if (!teams.length) {
        if (titleEl) titleEl.textContent = T('Aucune équipe attribuée', 'No team assigned');
        container.innerHTML = `<div class="sc-empty-box"><strong>${esc(T('Compte connecté, mais aucune équipe attribuée', 'Account connected, but no team assigned'))}</strong>`
          + `<p>${esc(T('Votre compte est reconnu par le serveur, mais n’appartient à aucune équipe active. Demandez une attribution à votre administrateur.', 'Your account is recognized by the server, but does not belong to any active team. Ask your administrator to assign a team.'))}</p>`
          + `<div class="sc-actions-group" style="justify-content:center;margin-top:10px">`
          + `<button type="button" class="btn btn-secondary btn-sm" id="sc-retry-status-btn">${esc(T('Actualiser mon accès', 'Refresh access'))}</button></div></div>`;
        if ($('sc-retry-status-btn')) $('sc-retry-status-btn').onclick = () => refreshStatusAndOverview();
        if (selBar) selBar.hidden = true;
        if (pagBar) pagBar.hidden = true;
        return;
      }
      if (!sess.active_team_id) {
        if (titleEl) titleEl.textContent = T('Choisir une équipe', 'Choose a team');
        container.innerHTML = `<div class="sc-empty-box"><strong>${esc(T('Sélectionnez votre équipe active', 'Select your active team'))}</strong>`
          + `<p>${esc(T('Choisissez une équipe dans le menu en haut pour lancer une recherche dans le catalogue partagé.', 'Choose a team in the top bar before searching the shared catalog.'))}</p></div>`;
        if (selBar) selBar.hidden = true;
        if (pagBar) pagBar.hidden = true;
        return;
      }
    }

    if (state.status?.enabled && !state.status?.authenticated) {
      if (titleEl) titleEl.textContent = state.tab === 'decision_makers' ? T('Décideurs', 'Decision makers') : T('Entreprises', 'Companies');
      container.innerHTML = `<div class="sc-empty-box"><strong>${esc(T('Rechercher dans Lodége', 'Search Lodége'))}</strong>`
        + `<p>${esc(T('Saisissez un critère puis cliquez sur Rechercher pour découvrir jusqu’à 20 fiches professionnelles, ou connectez-vous avec votre compte Lodége.', 'Enter a criterion and click Search to discover up to 20 business cards, or sign in with your Lodége account.'))}</p>`
        + '<div class="sc-actions-group" style="justify-content:center;margin-top:10px">'
        + `<button type="button" class="btn btn-primary btn-sm" id="sc-empty-login-btn">${esc(T('Se connecter', 'Sign in'))}</button>`
        + `<button type="button" class="btn btn-secondary btn-sm" id="sc-empty-import">${esc(T('Importer un fichier', 'Import a file'))}</button></div></div>`;
      if ($('sc-empty-login-btn')) $('sc-empty-login-btn').onclick = () => connectToLodegeCatalog();
      if ($('sc-empty-import')) $('sc-empty-import').onclick = openImportWizard;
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
        ? (T(total > 1 ? 'décideurs' : 'décideur', total === 1 ? 'decision maker' : 'decision makers'))
        : (T(total > 1 ? 'entreprises' : 'entreprise', total === 1 ? 'company' : 'companies'));
      titleEl.textContent = `${fmtNum(total)} ${noun}`;
    }

    if (!items.length) {
      if ($('sc-review-bar')) $('sc-review-bar').hidden = true;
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
    const viewInfo = getVisibleResultItems();
    const visibleItems = viewInfo.visibleItems;
    renderReviewBar(viewInfo);

    if (reviewState.active && !visibleItems.length) {
      const emptyLabel = reviewState.reason === 'all'
        ? T('Aucune fiche signalée à vérifier sur cette page', 'No records flagged for review on this page')
        : T('Aucune fiche ne correspond à ce motif sur cette page', 'No records match this reason on this page');
      container.innerHTML = `<div class="sc-empty-box"><strong>${esc(emptyLabel)}</strong>`
        + `<p>${esc(T('Vos sélections et filtres de recherche sont conservés. Ce constat concerne uniquement la page affichée.', 'Your selections and search filters are preserved. This applies only to the displayed page.'))}</p>`
        + `<div class="sc-actions-group" style="justify-content:center;margin-top:10px">`
        + `<button type="button" class="btn btn-secondary btn-sm" id="sc-review-show-all">${esc(T('Voir toute la page', 'Show full page'))}</button>`
        + `</div></div>`;
      if ($('sc-review-show-all')) {
        $('sc-review-show-all').onclick = () => {
          reviewState.active = false;
          reviewState.reason = 'all';
          renderResults();
        };
      }
      updateSelectionBar();
      if (pagBar) {
        pagBar.hidden = false;
        const totalPages = Math.max(1, Math.ceil((res.total || 0) / (res.page_size || 25)));
        $('sc-page-info').textContent = `${fmtNum(res.total)} résultat(s) · Page ${res.page} / ${totalPages}`;
        $('sc-prev-page').disabled = (res.page || 1) <= 1;
        $('sc-next-page').disabled = !res.has_more;
      }
      return;
    }

    const renderReasonBadges = cardKey => {
      const entry = viewInfo.reviewEntriesByKey.get(cardKey);
      if (!entry || !entry.reasons.length) return '';
      // Avoid duplicating the pre-existing "Sans e-mail pro" chip already shown on decision-maker rows.
      const badges = state.tab === 'decision_makers'
        ? entry.reasons.filter(rs => rs.key !== 'no_work_email')
        : entry.reasons;
      if (!badges.length) return '';
      return `<div class="sc-review-reasons">${badges.slice(0, 3).map(rs => (
        `<span class="sc-badge ${esc(rs.tone)}" title="${esc(rs.detail)}">${esc(rs.label)}</span>`
      )).join('')}${badges.length > 3 ? `<span class="sc-badge">+${badges.length - 3}</span>` : ''}</div>`;
    };

    if (state.tab === 'decision_makers') {
      const rowsHtml = visibleItems.map((it, idx) => {
        const id = it.person_id;
        const cardKey = currentCardKey('decision_makers', it);
        const checked = state.selectedIds.has(cardKey) ? 'checked' : '';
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
        const provLabel = (it.source_code || it.source_name || it.provenance)
          ? sourceLabelHonest(it.source_code, it.source_name || it.provenance)
          : '';
        const freshDate = fmtDateHonest(it.verified_at || it.observed_at || it.updated_at);
        const provFreshLine = [
          provLabel ? `${T('Source', 'Source')} : ${provLabel}` : '',
          freshDate ? `${T('Observé', 'Observed')} : ${freshDate}` : T('Date non renseignée', 'Date not provided'),
        ].filter(Boolean).join(' · ');
        return `<tr>
          <td><input type="checkbox" class="sc-row-chk" data-id="${esc(id)}" ${checked} aria-label="Sélectionner ${esc(it.full_name)}"></td>
          <td><div class="sc-name-cell"><span class="sc-avatar" aria-hidden="true">${esc(initials(it.full_name))}</span><div><span class="sc-cell-main" data-no-i18n>${esc(it.full_name)}</span><span class="sc-cell-sub" data-no-i18n>${esc(it.title || '—')}</span></div></div></td>
          <td><span class="sc-cell-main" data-no-i18n>${esc(it.company_name || '—')}</span><span class="sc-cell-sub" data-no-i18n>${esc([workLoc, it.industry].filter(Boolean).join(' · '))}</span></td>
          <td>
            <div>${coordBadges}</div>
            <span class="sc-cell-sub">${esc(provFreshLine)}</span>
            ${renderReasonBadges(cardKey)}
          </td>
          <td>
            <button type="button" class="btn btn-secondary btn-sm" data-sc-view-person="${idx}">${T('Voir', 'View')}</button>
          </td>
        </tr>`;
      }).join('');
      container.innerHTML = `<div class="sc-table-wrap"><table class="sc-table">
        <thead><tr>
          <th style="width:36px"><input type="checkbox" id="sc-chk-all" aria-label="${T('Sélectionner la page', 'Select page')}"></th>
          <th>${T('Décideur et fonction', 'Decision maker and role')}</th>
          <th>${T('Entreprise et lieu', 'Company and location')}</th>
          <th>${T('Vérification', 'Verification')}</th>
          <th>${T('Fiche', 'Record')}</th>
        </tr></thead>
        <tbody>${rowsHtml}</tbody>
      </table></div>`;
    } else {
      const rowsHtml = visibleItems.map((it, idx) => {
        const id = it.company_id;
        const cardKey = currentCardKey('companies', it);
        const checked = state.selectedIds.has(cardKey) ? 'checked' : '';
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
        const provLabel = (it.source_code || it.source_name || it.provenance)
          ? sourceLabelHonest(it.source_code, it.source_name || it.provenance)
          : '';
        const freshDate = fmtDateHonest(it.verified_at || it.observed_at || it.updated_at);
        const provFreshLine = [
          provLabel ? `${T('Source', 'Source')} : ${provLabel}` : '',
          freshDate ? `${T('Observé', 'Observed')} : ${freshDate}` : T('Date non renseignée', 'Date not provided'),
        ].filter(Boolean).join(' · ');
        return `<tr>
          <td><input type="checkbox" class="sc-row-chk" data-id="${esc(id)}" ${checked} aria-label="Sélectionner ${esc(it.company_name)}"></td>
          <td><div class="sc-name-cell"><span class="sc-avatar" aria-hidden="true">${esc(initials(it.company_name))}</span><div><span class="sc-cell-main" data-no-i18n>${esc(it.company_name)}</span><div>${roleBadge}${statusBadge}</div><span class="sc-cell-sub" data-no-i18n>${esc(it.industry || it.domain || '—')}</span></div></div></td>
          <td><span class="sc-cell-main" data-no-i18n>${esc(estLoc)}</span><span class="sc-cell-sub" data-no-i18n>${esc(it.domain || '—')}</span></td>
          <td>
            <div>${coordBadges}</div>
            <span class="sc-cell-sub">${esc(provFreshLine)}</span>
            ${renderReasonBadges(cardKey)}
          </td>
          <td>
            <button type="button" class="btn btn-secondary btn-sm" data-sc-view-company="${idx}">${T('Voir', 'View')}</button>
          </td>
        </tr>`;
      }).join('');
      container.innerHTML = `<div class="sc-table-wrap"><table class="sc-table">
        <thead><tr>
          <th style="width:36px"><input type="checkbox" id="sc-chk-all" aria-label="${T('Sélectionner la page', 'Select page')}"></th>
          <th>${T('Entreprise', 'Company')}</th>
          <th>${T('Établissement', 'Establishment')}</th>
          <th>${T('Vérification', 'Verification')}</th>
          <th>${T('Fiche', 'Record')}</th>
        </tr></thead>
        <tbody>${rowsHtml}</tbody>
      </table></div>`;
    }

    // Bind checkboxes & detail drawer open action (preserves scroll position & hidden selections)
    const chkAll = $('sc-chk-all');
    if (chkAll) {
      const visIds = visibleItems.map(it => currentCardKey(state.tab, it));
      chkAll.checked = visIds.length > 0 && visIds.every(id => state.selectedIds.has(id));
      chkAll.onchange = () => {
        visIds.forEach(id => chkAll.checked ? state.selectedIds.add(id) : state.selectedIds.delete(id));
        renderResults();
      };
    }
    container.querySelectorAll('.sc-row-chk').forEach((chk, index) => {
      const key = currentCardKey(state.tab, visibleItems[index]);
      chk.onchange = () => {
        if (chk.checked) state.selectedIds.add(key);
        else state.selectedIds.delete(key);
        if (chkAll) chkAll.checked = visibleItems.every(it => state.selectedIds.has(currentCardKey(state.tab, it)));
        updateSelectionBar();
      };
    });
    container.querySelectorAll('[data-sc-view-person]').forEach(btn => {
      btn.onclick = () => openDetailDrawer('decision_makers', visibleItems[Number(btn.dataset.scViewPerson)], visibleItems);
    });
    container.querySelectorAll('[data-sc-view-company]').forEach(btn => {
      btn.onclick = () => openDetailDrawer('companies', visibleItems[Number(btn.dataset.scViewCompany)], visibleItems);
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

  // ── Quality Review on Current Page & Walkthrough (Gemini 09) ──────────────────────────
  let reviewSerial = 0;
  let reviewState = createEmptyReviewState();

  function createEmptyReviewState() {
    return {
      active: false,
      reason: 'all',
      conflictsStatus: 'idle', // idle | loading | ready | forbidden | error | malformed
      conflictsItems: [],
      conflictsError: '',
      conflictsCheckedAt: null,
    };
  }

  // ── Team Lists Panel, Members Viewer & Confirmed 2-Step List Addition (Missions 10–11) ──
  const LISTS_SERVER_LIMIT = 100;
  const LISTS_PAGE_SIZE = 25;
  const LIST_MEMBERS_PAGE_SIZE = 25;
  let listsPanelSerial = 0;
  let listsSearchTimer = null;
  let listsTriggerEl = null;
  let listsScroll = null;
  let listsPanelState = createEmptyListsPanelState();

  let listMembersSerial = 0;
  let listMembersTriggerEl = null;
  let listMembersSaveBusy = false;
  let listMembersState = createEmptyListMembersState();

  let addListSerial = 0;
  let addListBusy = false;
  let addListTriggerEl = null;
  let addListCtx = null;

  function createEmptyListsPanelState() {
    return {
      status: 'idle', // idle | loading | ready | forbidden | error | malformed
      items: [],
      error: '',
      checkedAt: null,
      snap: null,
      teamName: '',
      search: '',
      sort: 'date_desc',
      page: 1,
      pageSize: LISTS_PAGE_SIZE,
      total: null,
      hasMore: false,
      serverPaged: false,
    };
  }

  function createEmptyListMembersState() {
    return {
      listId: '',
      listName: '',
      status: 'idle', // idle | loading | ready | forbidden | missing | error | malformed
      items: [],
      error: '',
      checkedAt: null,
      snap: null,
      teamName: '',
      entityType: '',
      page: 1,
      pageSize: LIST_MEMBERS_PAGE_SIZE,
      total: 0,
      hasMore: false,
      selectedMap: new Map(), // key `${entity_type}:${entity_id}` -> card snapshot
      confirmOpen: false,
      saveResult: null,
    };
  }

  function memberSelectionKey(it) {
    return `${it.entity_type}:${it.entity_id}`;
  }

  function foldListName(s) {
    return String(s || '')
      .normalize('NFKD')
      .replace(/[\u0300-\u036f]/g, '')
      .toLowerCase()
      .replace(/\s+/g, ' ')
      .trim();
  }

  function isValidTeamListItem(it) {
    return Boolean(
      it && typeof it === 'object'
      && typeof it.id === 'string' && it.id.trim()
      && typeof it.name === 'string'
    );
  }

  function isValidListMemberItem(it) {
    return Boolean(
      it && typeof it === 'object'
      && (it.entity_type === 'person' || it.entity_type === 'company')
      && typeof it.entity_id === 'string' && it.entity_id.trim()
      && typeof it.available === 'boolean'
    );
  }

  function clearListMembersDialog(reasonMsg = '') {
    ++listMembersSerial;
    listMembersSaveBusy = false;
    listMembersState = createEmptyListMembersState();
    if ($('sc-list-members-filter')) $('sc-list-members-filter').value = '';
    const mm = $('sc-list-members-meta');
    if (mm) mm.replaceChildren();
    const me = $('sc-list-members-errors');
    if (me) { me.hidden = true; me.replaceChildren(); }
    const mb = $('sc-list-members-body');
    if (mb) {
      if (reasonMsg && $('sc-list-members-dialog')?.open) {
        mb.innerHTML = `<div class="sc-banner warn" role="alert">${esc(reasonMsg)}</div>`;
      } else {
        mb.replaceChildren();
      }
    }
    const mp = $('sc-list-members-pagination');
    if (mp) mp.hidden = true;
    const mc = $('sc-list-members-confirm-box');
    if (mc) { mc.hidden = true; mc.replaceChildren(); }
    const mr = $('sc-list-members-result');
    if (mr) { mr.hidden = true; mr.className = 'sc-banner'; mr.textContent = ''; }
    const ms = $('sc-list-members-sel-info');
    if (ms) ms.textContent = '';
    const sb = $('sc-list-members-save-btn');
    if (sb) { sb.disabled = true; sb.textContent = T('Enregistrer dans mes contacts', 'Save to my contacts'); }
    const cc = $('sc-list-members-cancel-confirm');
    if (cc) cc.hidden = true;
    const rf = $('sc-list-members-refresh');
    if (rf) rf.disabled = Boolean(reasonMsg);
  }

  function clearListsAndAddListDialogs(reasonMsg = '') {
    ++listsPanelSerial;
    if (listsSearchTimer) { clearTimeout(listsSearchTimer); listsSearchTimer = null; }
    ++addListSerial;
    addListBusy = false;
    listsPanelState = createEmptyListsPanelState();
    addListCtx = null;

    if ($('sc-lists-search')) $('sc-lists-search').value = '';
    if ($('sc-lists-sort')) $('sc-lists-sort').value = 'date_desc';
    const lm = $('sc-lists-meta');
    if (lm) lm.replaceChildren();
    const le = $('sc-lists-errors');
    if (le) { le.hidden = true; le.replaceChildren(); }
    const lb = $('sc-lists-body');
    if (lb) {
      if (reasonMsg && $('sc-lists-dialog')?.open) {
        lb.innerHTML = `<div class="sc-banner warn" role="alert">${esc(reasonMsg)}</div>`;
      } else {
        lb.replaceChildren();
      }
    }
    const lp = $('sc-lists-pagination');
    if (lp) lp.hidden = true;
    const lr = $('sc-lists-refresh');
    if (lr) lr.disabled = Boolean(reasonMsg);

    clearListMembersDialog(reasonMsg);

    const as = $('sc-add-list-summary');
    if (as) {
      if (reasonMsg && $('sc-add-list-dialog')?.open) {
        as.innerHTML = `<div class="sc-banner warn" role="alert">${esc(reasonMsg)}</div>`;
      } else {
        as.replaceChildren();
      }
    }
    const am = $('sc-add-list-matches');
    if (am) { am.hidden = true; am.replaceChildren(); }
    const ast = $('sc-add-list-status');
    if (ast) { ast.hidden = true; ast.className = 'sc-banner'; ast.textContent = ''; }
    const ar = $('sc-add-list-refresh-btn');
    if (ar) { ar.hidden = true; ar.disabled = false; }
    const ac = $('sc-add-list-confirm');
    if (ac) ac.disabled = true;
  }

  function restoreListsFocusAndScroll() {
    if ($('sc-list-members-dialog')?.open) return;
    if (listsScroll) {
      const { y, wrapTop } = listsScroll;
      listsScroll = null;
      const wrap = document.querySelector('#sc-results-area .sc-table-wrap');
      if (wrap && typeof wrapTop === 'number') wrap.scrollTop = wrapTop;
      if (typeof y === 'number') window.scrollTo({ top: y, behavior: 'auto' });
    }
    const el = listsTriggerEl;
    listsTriggerEl = null;
    if (el && el.isConnected && typeof el.focus === 'function') {
      setTimeout(() => {
        if (el.isConnected && !$('sc-lists-dialog')?.open && !$('sc-add-list-dialog')?.open && !$('sc-list-members-dialog')?.open) {
          el.focus({ preventScroll: true });
        }
      }, 0);
    }
  }

  function openListsDialog() {
    const dlg = $('sc-lists-dialog');
    if (!dlg || !state.status?.authenticated || !activeSession().active_team_id) return;
    if (!dlg.open) {
      listsTriggerEl = document.activeElement;
      const wrap = document.querySelector('#sc-results-area .sc-table-wrap');
      listsScroll = { y: window.scrollY, wrapTop: wrap ? wrap.scrollTop : null };
    }
    listsPanelState.search = $('sc-lists-search')?.value || '';
    listsPanelState.sort = $('sc-lists-sort')?.value || 'date_desc';
    listsPanelState.page = 1;
    listsPanelState.snap = currentContextSnapshot('lists');
    listsPanelState.teamName = activeTeamDisplayName();
    if (!dlg.open) dlg.showModal();
    loadTeamListsReadOnly({ page: 1 });
  }

  async function loadTeamListsReadOnly(opts = {}) {
    const snap = currentContextSnapshot('lists');
    if (!snap.authenticated || !snap.teamId) {
      clearListsAndAddListDialogs(qualityContextChangedMsg());
      return;
    }
    if (typeof opts.page === 'number' && opts.page >= 1) {
      listsPanelState.page = opts.page;
    }
    const rawQ = $('sc-lists-search') ? $('sc-lists-search').value.trim() : (listsPanelState.search || '');
    const sortVal = $('sc-lists-sort') ? ($('sc-lists-sort').value || 'date_desc') : (listsPanelState.sort || 'date_desc');
    listsPanelState.search = rawQ;
    listsPanelState.sort = sortVal;

    const serial = ++listsPanelSerial;
    listsPanelState.snap = snap;
    listsPanelState.teamName = activeTeamDisplayName();
    listsPanelState.status = 'loading';
    listsPanelState.error = '';
    renderListsDialog();

    const params = new URLSearchParams();
    if (rawQ) params.set('q', rawQ);
    params.set('sort', sortVal);
    params.set('page', String(listsPanelState.page || 1));
    params.set('page_size', String(LISTS_PAGE_SIZE));
    const url = `/api/shared-catalog/lists?${params.toString()}`;

    try {
      const res = await req(url);
      if (serial !== listsPanelSerial || !sameQualityContext(snap)) return;
      if (!res || typeof res !== 'object' || !Array.isArray(res.items) || !res.items.every(isValidTeamListItem)) {
        listsPanelState.status = 'malformed';
        listsPanelState.items = [];
        listsPanelState.serverPaged = false;
        listsPanelState.total = null;
        listsPanelState.hasMore = false;
        listsPanelState.error = T(
          'Réponse serveur mal formée : impossible d’afficher les listes.',
          'Malformed server response: unable to display lists.'
        );
      } else {
        const isServerPaged = (
          typeof res.total === 'number'
          && typeof res.page === 'number'
          && typeof res.has_more === 'boolean'
        );
        listsPanelState.status = 'ready';
        listsPanelState.items = res.items;
        listsPanelState.serverPaged = isServerPaged;
        listsPanelState.total = isServerPaged ? res.total : null;
        listsPanelState.page = isServerPaged ? Math.max(1, res.page) : 1;
        listsPanelState.pageSize = (isServerPaged && typeof res.page_size === 'number' && res.page_size > 0)
          ? res.page_size
          : LISTS_PAGE_SIZE;
        listsPanelState.hasMore = isServerPaged ? Boolean(res.has_more) : false;
        listsPanelState.checkedAt = new Date().toISOString();
        if (!rawQ && (!isServerPaged || listsPanelState.page === 1)) {
          state.lists = res.items;
          populateListDropdowns();
        }
      }
    } catch (e) {
      if (serial !== listsPanelSerial || !sameQualityContext(snap)) return;
      listsPanelState.items = [];
      listsPanelState.serverPaged = false;
      listsPanelState.total = null;
      listsPanelState.hasMore = false;
      if (e.status === 403) {
        listsPanelState.status = 'forbidden';
        listsPanelState.error = T(
          'Accès refusé (403) : vous n’avez pas les droits pour consulter les listes de cette équipe.',
          'Access denied (403): you do not have permission to view lists for this team.'
        );
      } else {
        listsPanelState.status = 'error';
        listsPanelState.error = e.message || T('Service indisponible.', 'Service unavailable.');
      }
    }
    if (serial === listsPanelSerial && sameQualityContext(snap)) {
      renderListsDialog();
    }
  }

  function renderListsDialog() {
    const dlg = $('sc-lists-dialog');
    const metaEl = $('sc-lists-meta');
    const errEl = $('sc-lists-errors');
    const bodyEl = $('sc-lists-body');
    const refreshBtn = $('sc-lists-refresh');
    const pagEl = $('sc-lists-pagination');
    if (!dlg || !metaEl || !errEl || !bodyEl) return;

    if (listsPanelState.snap && !sameQualityContext(listsPanelState.snap)) {
      clearListsAndAddListDialogs(qualityContextChangedMsg());
      return;
    }

    if (refreshBtn) refreshBtn.disabled = listsPanelState.status === 'loading';
    const metaParts = [];
    const teamLbl = listsPanelState.teamName || activeTeamDisplayName();
    if (teamLbl) {
      metaParts.push(`<span><strong>${esc(T('Équipe', 'Team'))} :</strong> <span data-no-i18n>${esc(teamLbl)}</span></span>`);
    }
    if (listsPanelState.status === 'loading') {
      metaParts.push(`<span>${esc(T('Chargement des listes…', 'Loading lists…'))}</span>`);
    } else if (listsPanelState.checkedAt) {
      metaParts.push(`<span><strong>${esc(T('Actualisé à', 'Refreshed at'))} :</strong> ${esc(fmtDateTime(listsPanelState.checkedAt))}</span>`);
    }
    if (listsPanelState.status === 'ready') {
      if (listsPanelState.serverPaged && typeof listsPanelState.total === 'number') {
        const totalPages = Math.max(1, Math.ceil(listsPanelState.total / (listsPanelState.pageSize || LISTS_PAGE_SIZE)));
        metaParts.push(`<span>${esc(T(
          `Page ${fmtNum(listsPanelState.page)} / ${fmtNum(totalPages)} · ${fmtNum(listsPanelState.total)} liste(s)`,
          `Page ${fmtNum(listsPanelState.page)} / ${fmtNum(totalPages)} · ${fmtNum(listsPanelState.total)} list(s)`
        ))}</span>`);
      } else {
        metaParts.push(`<span>${esc(T(`${fmtNum(listsPanelState.items.length)} liste(s) affichée(s)`, `${fmtNum(listsPanelState.items.length)} list(s) shown`))}</span>`);
        if (listsPanelState.items.length >= LISTS_SERVER_LIMIT) {
          metaParts.push(`<span><strong>${esc(T(
            `Limite atteinte : au maximum ${LISTS_SERVER_LIMIT} listes récentes retournées (total non garanti).`,
            `Limit reached: at most ${LISTS_SERVER_LIMIT} recent lists returned (total not guaranteed).`
          ))}</strong></span>`);
        }
      }
    }
    metaEl.innerHTML = metaParts.join('');

    if (listsPanelState.status === 'forbidden' || listsPanelState.status === 'error' || listsPanelState.status === 'malformed') {
      errEl.hidden = false;
      errEl.innerHTML = `<strong>${esc(T('Impossible de lire les listes :', 'Unable to read lists:'))}</strong> <span data-no-i18n>${esc(listsPanelState.error)}</span>`;
      bodyEl.innerHTML = `<div class="sc-activity-empty"><strong>${esc(T('Listes indisponibles', 'Lists unavailable'))}</strong><span>${esc(T('Une erreur de lecture ne signifie pas que votre équipe n’a aucune liste.', 'A read error does not mean your team has no lists.'))}</span></div>`;
      if (pagEl) pagEl.hidden = true;
      return;
    }
    errEl.hidden = true;
    errEl.replaceChildren();

    if (listsPanelState.status === 'loading' && !listsPanelState.items.length) {
      bodyEl.innerHTML = `<div class="sc-activity-empty">${esc(T('Chargement des listes de votre équipe…', 'Loading your team lists…'))}</div>`;
      if (pagEl) pagEl.hidden = true;
      return;
    }

    const rawSearch = $('sc-lists-search') ? $('sc-lists-search').value : (listsPanelState.search || '');
    const sortKey = $('sc-lists-sort') ? ($('sc-lists-sort').value || 'date_desc') : (listsPanelState.sort || 'date_desc');
    let displayed = listsPanelState.items.slice();

    if (!listsPanelState.serverPaged) {
      // Legacy server fallback (no total/page/has_more): client-side filter & sort
      const q = foldListName(rawSearch);
      displayed = displayed.filter(l => !q || foldListName(l.name).includes(q));
      const listCountSort = val => (val === null || val === undefined || val === '' || Number.isNaN(Number(val))) ? -1 : Number(val);
      displayed.sort((a, b) => {
        if (sortKey === 'name_asc') {
          return foldListName(a.name).localeCompare(foldListName(b.name), loc());
        }
        if (sortKey === 'count_desc') {
          const ca = listCountSort(a.item_count);
          const cb = listCountSort(b.item_count);
          return cb - ca || foldListName(a.name).localeCompare(foldListName(b.name), loc());
        }
        const ta = a.created_at ? Date.parse(a.created_at) : NaN;
        const tb = b.created_at ? Date.parse(b.created_at) : NaN;
        if (Number.isNaN(ta) && Number.isNaN(tb)) return 0;
        if (Number.isNaN(ta)) return 1;
        if (Number.isNaN(tb)) return -1;
        return tb - ta;
      });
    }

    if (!listsPanelState.items.length) {
      if (rawSearch.trim()) {
        bodyEl.innerHTML = `<div class="sc-activity-empty"><strong>${esc(T('Aucune liste ne correspond à cette recherche', 'No lists match this search'))}</strong></div>`;
      } else {
        bodyEl.innerHTML = `<div class="sc-activity-empty"><strong>${esc(T('Aucune liste enregistrée pour cette équipe', 'No lists saved for this team yet'))}</strong><span>${esc(T('Sélectionnez des fiches puis saisissez un nom de liste pour en créer une.', 'Select records then enter a list name to create one.'))}</span></div>`;
      }
      if (pagEl) pagEl.hidden = true;
      return;
    }

    if (!displayed.length) {
      bodyEl.innerHTML = `<div class="sc-activity-empty"><strong>${esc(T('Aucune liste ne correspond à cette recherche', 'No lists match this search'))}</strong></div>`;
      if (pagEl) pagEl.hidden = true;
      return;
    }

    bodyEl.innerHTML = `<div class="sc-lists-grid">${displayed.map((l, idx) => {
      const countTxt = fmtOptNum(l.item_count);
      const dateTxt = fmtDateHonest(l.created_at) || T('Date non renseignée', 'Date not provided');
      return `<div class="sc-list-card">
        <div class="sc-list-card-main">
          <strong data-no-i18n>${esc(l.name)}</strong>
          <div class="sc-list-card-meta">${esc(T('Membres', 'Members'))} : <b>${esc(countTxt)}</b> · ${esc(T('Créée le', 'Created'))} : ${esc(dateTxt)}</div>
        </div>
        <div class="sc-list-card-actions">
          <button type="button" class="btn btn-secondary btn-sm" data-open-list-members="${idx}">${esc(T('Ouvrir les membres', 'Open members'))}</button>
          <button type="button" class="btn btn-ghost btn-sm" data-pick-list="${idx}">${esc(T('Choisir cette liste', 'Select this list'))}</button>
        </div>
      </div>`;
    }).join('')}</div>`;

    if (pagEl) {
      if (listsPanelState.serverPaged && typeof listsPanelState.total === 'number') {
        const totalPages = Math.max(1, Math.ceil(listsPanelState.total / (listsPanelState.pageSize || LISTS_PAGE_SIZE)));
        pagEl.hidden = false;
        const info = $('sc-lists-page-info');
        if (info) {
          info.textContent = T(
            `Page ${fmtNum(listsPanelState.page)} / ${fmtNum(totalPages)} · ${fmtNum(listsPanelState.total)} liste(s)`,
            `Page ${fmtNum(listsPanelState.page)} / ${fmtNum(totalPages)} · ${fmtNum(listsPanelState.total)} list(s)`
          );
        }
        if ($('sc-lists-prev')) $('sc-lists-prev').disabled = listsPanelState.page <= 1 || listsPanelState.status === 'loading';
        if ($('sc-lists-next')) $('sc-lists-next').disabled = !listsPanelState.hasMore || listsPanelState.status === 'loading';
      } else {
        pagEl.hidden = true;
      }
    }

    bodyEl.querySelectorAll('[data-open-list-members]').forEach(btn => {
      btn.onclick = () => {
        const picked = displayed[Number(btn.dataset.openListMembers)];
        if (!picked) return;
        openListMembersDialog(picked, btn);
      };
    });

    bodyEl.querySelectorAll('[data-pick-list]').forEach(btn => {
      btn.onclick = () => {
        const picked = displayed[Number(btn.dataset.pickList)];
        if (!picked) return;
        const sel = $('sc-target-list-select');
        if (sel) {
          if (![...sel.options].some(o => o.value === picked.id)) {
            sel.insertAdjacentHTML('beforeend', `<option value="${esc(picked.id)}" data-name="${esc(picked.name)}">${esc(picked.name)} (${fmtOptNum(picked.item_count)})</option>`);
          }
          sel.value = picked.id;
        }
        if ($('sc-new-list-input')) $('sc-new-list-input').value = '';
        dlg.close();
      };
    });
  }

  function openListMembersDialog(listObj, triggerEl = null) {
    const dlg = $('sc-list-members-dialog');
    if (!dlg || !listObj || !state.status?.authenticated || !activeSession().active_team_id) return;
    listMembersTriggerEl = triggerEl || document.activeElement;
    listMembersState = createEmptyListMembersState();
    listMembersState.listId = listObj.id;
    listMembersState.listName = listObj.name;
    listMembersState.snap = currentContextSnapshot('lists');
    listMembersState.teamName = activeTeamDisplayName();
    if ($('sc-list-members-filter')) $('sc-list-members-filter').value = '';
    if (!dlg.open) dlg.showModal();
    loadListMembers({ page: 1 });
  }

  async function loadListMembers(opts = {}) {
    const snap = listMembersState.snap || currentContextSnapshot('lists');
    if (!snap.authenticated || !snap.teamId || !sameQualityContext(snap)) {
      clearListsAndAddListDialogs(qualityContextChangedMsg());
      return;
    }
    if (!listMembersState.listId) return;
    if (typeof opts.page === 'number' && opts.page >= 1) {
      listMembersState.page = opts.page;
    }
    const entityType = $('sc-list-members-filter') ? $('sc-list-members-filter').value : listMembersState.entityType;
    listMembersState.entityType = (entityType === 'person' || entityType === 'company') ? entityType : '';
    listMembersState.confirmOpen = false;
    const serial = ++listMembersSerial;
    listMembersState.status = 'loading';
    listMembersState.error = '';
    renderListMembersDialog();

    const params = new URLSearchParams();
    params.set('page', String(listMembersState.page || 1));
    params.set('page_size', String(LIST_MEMBERS_PAGE_SIZE));
    if (listMembersState.entityType) params.set('entity_type', listMembersState.entityType);
    const url = `/api/shared-catalog/lists/${encodeURIComponent(listMembersState.listId)}/items?${params.toString()}`;

    try {
      const res = await req(url);
      if (serial !== listMembersSerial || !sameQualityContext(snap)) return;
      if (!res || typeof res !== 'object' || !Array.isArray(res.items) || !res.items.every(isValidListMemberItem)) {
        listMembersState.status = 'malformed';
        listMembersState.items = [];
        listMembersState.error = T(
          'Réponse serveur mal formée : impossible d’afficher les membres.',
          'Malformed server response: unable to display members.'
        );
      } else {
        listMembersState.status = 'ready';
        listMembersState.items = res.items;
        if (typeof res.name === 'string' && res.name) listMembersState.listName = res.name;
        listMembersState.total = typeof res.total === 'number' ? res.total : res.items.length;
        listMembersState.page = typeof res.page === 'number' ? Math.max(1, res.page) : (listMembersState.page || 1);
        listMembersState.pageSize = typeof res.page_size === 'number' && res.page_size > 0 ? res.page_size : LIST_MEMBERS_PAGE_SIZE;
        listMembersState.hasMore = typeof res.has_more === 'boolean' ? res.has_more : false;
        listMembersState.checkedAt = new Date().toISOString();
      }
    } catch (e) {
      if (serial !== listMembersSerial || !sameQualityContext(snap)) return;
      listMembersState.items = [];
      if (e.status === 429) {
        listMembersState.status = 'quota';
        listMembersState.error = T(
          'Limite de consultation de fiches distinctes atteinte (429). Aucune donnée de cette page n’a été chargée ; aucune relance automatique n’est effectuée.',
          'Distinct-card consultation limit reached (429). No data from this page was loaded; no automatic retry will occur.'
        );
      } else if (e.status === 409) {
        listMembersState.status = 'error';
        listMembersState.error = T(
          'Conflit d’équipe active (409) : l’équipe a changé sur le serveur. Actualisez les listes avant de réessayer.',
          'Active team conflict (409): the team changed on the server. Refresh lists before retrying.'
        );
      } else if (e.status === 403) {
        listMembersState.status = 'forbidden';
        listMembersState.error = T(
          'Accès refusé (403) : vous n’avez pas les droits pour lire les membres de cette liste.',
          'Access denied (403): you do not have permission to read members of this list.'
        );
      } else if (e.status === 404 || e.status === 405) {
        listMembersState.status = 'missing';
        listMembersState.error = T(
          'Endpoint des membres indisponible ou liste introuvable (404/405). Un ancien serveur peut ne pas encore exposer les membres.',
          'Members endpoint unavailable or list not found (404/405). An older server may not expose list members yet.'
        );
      } else {
        listMembersState.status = 'error';
        listMembersState.error = e.message || T('Service indisponible.', 'Service unavailable.');
      }
    }
    if (serial === listMembersSerial && sameQualityContext(snap)) {
      renderListMembersDialog();
    }
  }

  function getVisibleSelectedMembers() {
    const visibleAvailKeys = new Set(
      listMembersState.items.filter(it => it.available).map(memberSelectionKey)
    );
    const out = [];
    for (const [k, card] of listMembersState.selectedMap.entries()) {
      if (visibleAvailKeys.has(k)) out.push(card);
    }
    return out;
  }

  function renderListMembersDialog() {
    const dlg = $('sc-list-members-dialog');
    if (!dlg) return;
    if (listMembersState.snap && !sameQualityContext(listMembersState.snap)) {
      clearListsAndAddListDialogs(qualityContextChangedMsg());
      return;
    }

    const titleEl = $('sc-list-members-title');
    if (titleEl) {
      titleEl.textContent = listMembersState.listName
        ? `${T('Membres', 'Members')} · ${listMembersState.listName}`
        : T('Membres de la liste', 'List members');
    }

    const metaEl = $('sc-list-members-meta');
    const errEl = $('sc-list-members-errors');
    const bodyEl = $('sc-list-members-body');
    const pagEl = $('sc-list-members-pagination');
    const selInfoEl = $('sc-list-members-sel-info');
    const selPageEl = $('sc-list-members-select-page');
    const clearBtn = $('sc-list-members-clear-sel');
    const saveBtn = $('sc-list-members-save-btn');
    const confirmBox = $('sc-list-members-confirm-box');
    const cancelConfirmBtn = $('sc-list-members-cancel-confirm');
    const resultEl = $('sc-list-members-result');
    const refreshBtn = $('sc-list-members-refresh');

    if (refreshBtn) refreshBtn.disabled = listMembersState.status === 'loading' || listMembersSaveBusy;

    const metaParts = [];
    if (listMembersState.teamName) {
      metaParts.push(`<span><strong>${esc(T('Équipe', 'Team'))} :</strong> <span data-no-i18n>${esc(listMembersState.teamName)}</span></span>`);
    }
    if (listMembersState.status === 'loading') {
      metaParts.push(`<span>${esc(T('Chargement des membres…', 'Loading members…'))}</span>`);
    } else if (listMembersState.checkedAt) {
      metaParts.push(`<span><strong>${esc(T('Actualisé à', 'Refreshed at'))} :</strong> ${esc(fmtDateTime(listMembersState.checkedAt))}</span>`);
    }
    if (listMembersState.status === 'ready') {
      metaParts.push(`<span>${esc(T(`${fmtNum(listMembersState.total)} membre(s)`, `${fmtNum(listMembersState.total)} member(s)`))}</span>`);
    }
    if (metaEl) metaEl.innerHTML = metaParts.join('');

    if (resultEl) {
      if (listMembersState.saveResult) {
        const sr = listMembersState.saveResult;
        const parts = [];
        if (sr.created > 0) parts.push(T(`${fmtNum(sr.created)} créé(e)(s)`, `${fmtNum(sr.created)} created`));
        if (sr.existing > 0) parts.push(T(`${fmtNum(sr.existing)} déjà présent(e)(s) / complété(e)(s)`, `${fmtNum(sr.existing)} already present / merged`));
        if (sr.failed > 0) parts.push(T(`${fmtNum(sr.failed)} en échec`, `${fmtNum(sr.failed)} failed`));
        if (sr.error) parts.push(sr.error);
        resultEl.hidden = false;
        resultEl.className = `sc-banner ${sr.tone}`;
        resultEl.textContent = `${T('Résultat contacts privés :', 'Private contacts result:')} ${parts.join(' · ')}`;
      } else {
        resultEl.hidden = true;
        resultEl.textContent = '';
      }
    }

    const visAvail = listMembersState.items.filter(it => it.available);
    const visSelected = getVisibleSelectedMembers();
    const totalSelected = listMembersState.selectedMap.size;
    const hiddenSelected = Math.max(0, totalSelected - visSelected.length);

    if (selPageEl) {
      selPageEl.disabled = !visAvail.length || listMembersSaveBusy || listMembersState.status !== 'ready';
      selPageEl.checked = visAvail.length > 0 && visSelected.length === visAvail.length;
      selPageEl.indeterminate = visSelected.length > 0 && visSelected.length < visAvail.length;
    }
    if (clearBtn) clearBtn.disabled = totalSelected === 0 || listMembersSaveBusy;
    if (selInfoEl) {
      if (totalSelected === 0) {
        selInfoEl.textContent = T('Aucune fiche sélectionnée.', 'No record selected.');
      } else {
        let msg = T(
          `${fmtNum(visSelected.length)} sélectionnée(s) sur cette page`,
          `${fmtNum(visSelected.length)} selected on this page`
        );
        if (hiddenSelected > 0) {
          msg += ` · ${T(
            `${fmtNum(hiddenSelected)} hors vue actuelle (non incluse(s) dans l’action tant qu’elle(s) ne sont pas visibles)`,
            `${fmtNum(hiddenSelected)} outside current view (excluded from action while hidden)`
          )}`;
        }
        selInfoEl.textContent = msg;
      }
    }

    if (saveBtn) {
      saveBtn.disabled = visSelected.length === 0 || listMembersSaveBusy || listMembersState.status !== 'ready';
      saveBtn.textContent = listMembersState.confirmOpen
        ? T('Confirmer l’enregistrement', 'Confirm save')
        : T('Enregistrer dans mes contacts', 'Save to my contacts');
    }
    if (cancelConfirmBtn) {
      cancelConfirmBtn.hidden = !listMembersState.confirmOpen || listMembersSaveBusy;
    }
    if (confirmBox) {
      if (listMembersState.confirmOpen && visSelected.length > 0) {
        const nbPeople = visSelected.filter(c => c.entity_type === 'person').length;
        const nbCompanies = visSelected.filter(c => c.entity_type === 'company').length;
        confirmBox.hidden = false;
        confirmBox.innerHTML = `<strong>${esc(T('Confirmation avant enregistrement dans vos contacts privés', 'Confirm before saving to your private contacts'))}</strong>
          <div>${esc(T(
            `${fmtNum(visSelected.length)} fiche(s) visible(s) sélectionnée(s) : ${fmtNum(nbPeople)} personne(s), ${fmtNum(nbCompanies)} entreprise(s).`,
            `${fmtNum(visSelected.length)} visible selected record(s): ${fmtNum(nbPeople)} people, ${fmtNum(nbCompanies)} companies.`
          ))}</div>
          ${hiddenSelected > 0 ? `<div class="sc-member-meta">${esc(T(
            `Attention : ${fmtNum(hiddenSelected)} sélection(s) masquée(s) par le filtre ou la pagination ne seront PAS enregistrées lors de cette validation.`,
            `Note: ${fmtNum(hiddenSelected)} selection(s) hidden by filter or pagination will NOT be saved in this confirmation.`
          ))}</div>` : ''}
          <div class="sc-member-meta">${esc(T('Provenance « Catalogue commun » conservée. Aucun e-mail envoyé.', 'Shared catalog provenance preserved. No email sent.'))}</div>`;
      } else {
        confirmBox.hidden = true;
        confirmBox.replaceChildren();
      }
    }

    if (listMembersState.status === 'forbidden' || listMembersState.status === 'missing' || listMembersState.status === 'quota' || listMembersState.status === 'error' || listMembersState.status === 'malformed') {
      if (errEl) {
        errEl.hidden = false;
        errEl.innerHTML = `<strong>${esc(T('Impossible de lire les membres :', 'Unable to read members:'))}</strong> <span data-no-i18n>${esc(listMembersState.error)}</span>`;
      }
      if (bodyEl) {
        const emptyHeading = listMembersState.status === 'quota'
          ? T('Quota de consultation atteint', 'Consultation quota reached')
          : T('Membres indisponibles', 'Members unavailable');
        const emptySub = listMembersState.status === 'quota'
          ? T('Votre recherche, vos filtres et votre contexte restent intacts. Attendez la fin de la fenêtre de quota avant de réessayer.', 'Your search, filters, and context remain intact. Wait for the quota window to reset before retrying.')
          : T('Une erreur de lecture ne signifie pas que cette liste est vide.', 'A read error does not mean this list is empty.');
        bodyEl.innerHTML = `<div class="sc-activity-empty"><strong>${esc(emptyHeading)}</strong><span>${esc(emptySub)}</span></div>`;
      }
      if (pagEl) pagEl.hidden = true;
      return;
    }
    if (errEl) { errEl.hidden = true; errEl.replaceChildren(); }

    if (listMembersState.status === 'loading' && !listMembersState.items.length) {
      if (bodyEl) bodyEl.innerHTML = `<div class="sc-activity-empty">${esc(T('Chargement des membres…', 'Loading members…'))}</div>`;
      if (pagEl) pagEl.hidden = true;
      return;
    }

    if (!listMembersState.items.length) {
      if (bodyEl) {
        bodyEl.innerHTML = `<div class="sc-activity-empty"><strong>${esc(T('Aucun membre dans cette vue', 'No members in this view'))}</strong><span>${esc(T(
          listMembersState.entityType ? 'Essayez le filtre « Tous ».' : 'Ajoutez des fiches depuis la recherche pour remplir cette liste.',
          listMembersState.entityType ? 'Try the "All" filter.' : 'Add records from search to populate this list.'
        ))}</span></div>`;
      }
      if (pagEl) pagEl.hidden = true;
      return;
    }

    if (bodyEl) {
      bodyEl.innerHTML = `<div class="sc-member-list">${listMembersState.items.map((it, idx) => {
        const key = memberSelectionKey(it);
        const typeLbl = it.entity_type === 'person' ? T('Personne', 'Person') : T('Entreprise', 'Company');
        if (!it.available) {
          return `<div class="sc-member-row is-unavailable">
            <input type="checkbox" class="sc-member-check" disabled aria-label="${esc(T('Fiche indisponible', 'Unavailable record'))}">
            <div class="sc-member-main">
              <div class="sc-member-title-line">
                <strong>${esc(T('Fiche retirée ou indisponible', 'Withdrawn or unavailable record'))}</strong>
                <span class="sc-badge">${esc(typeLbl)}</span>
                <span class="sc-badge bad">${esc(T('Indisponible', 'Unavailable'))}</span>
              </div>
              <div class="sc-member-meta">${esc(T('Les données de cette fiche ne sont plus exposées.', 'This record data is no longer exposed.'))}</div>
            </div>
          </div>`;
        }
        const checked = listMembersState.selectedMap.has(key);
        const heading = it.entity_type === 'person' ? (it.full_name || T('Nom non renseigné', 'Unnamed')) : (it.company_name || it.domain || T('Entreprise', 'Company'));
        const details = [];
        if (it.entity_type === 'person') {
          if (it.title) details.push(it.title);
          if (it.company_name) details.push(it.company_name);
          const locTxt = [it.work_city || it.establishment_city, it.work_country || it.company_hq_country].filter(Boolean).join(', ');
          if (locTxt) details.push(locTxt);
          if (Array.isArray(it.shared_emails) && it.shared_emails.length) details.push(it.shared_emails[0]);
        } else {
          if (it.domain) details.push(it.domain);
          const locTxt = [it.establishment_city, it.establishment_country || it.hq_country].filter(Boolean).join(', ');
          if (locTxt) details.push(locTxt);
          if (it.industry) details.push(it.industry);
          if (Array.isArray(it.generic_emails) && it.generic_emails.length) details.push(it.generic_emails[0]);
        }
        return `<div class="sc-member-row">
          <input type="checkbox" class="sc-member-check" data-member-idx="${idx}" ${checked ? 'checked' : ''} ${listMembersSaveBusy ? 'disabled' : ''} aria-label="${esc(T(`Sélectionner ${heading}`, `Select ${heading}`))}">
          <div class="sc-member-main">
            <div class="sc-member-title-line">
              <strong data-no-i18n>${esc(heading)}</strong>
              <span class="sc-badge ${it.entity_type === 'person' ? 'accent' : ''}">${esc(typeLbl)}</span>
            </div>
            ${details.length ? `<div class="sc-member-meta" data-no-i18n>${esc(details.join(' · '))}</div>` : ''}
          </div>
        </div>`;
      }).join('')}</div>`;

      bodyEl.querySelectorAll('[data-member-idx]').forEach(cb => {
        cb.onchange = () => {
          const it = listMembersState.items[Number(cb.dataset.memberIdx)];
          if (!it || !it.available) return;
          const k = memberSelectionKey(it);
          if (cb.checked) listMembersState.selectedMap.set(k, it);
          else listMembersState.selectedMap.delete(k);
          listMembersState.confirmOpen = false;
          renderListMembersDialog();
        };
      });
    }

    if (pagEl) {
      const totalPages = Math.max(1, Math.ceil((listMembersState.total || 0) / (listMembersState.pageSize || LIST_MEMBERS_PAGE_SIZE)));
      pagEl.hidden = false;
      const info = $('sc-list-members-page-info');
      if (info) {
        info.textContent = T(
          `Page ${fmtNum(listMembersState.page)} / ${fmtNum(totalPages)} · ${fmtNum(listMembersState.total)} membre(s)`,
          `Page ${fmtNum(listMembersState.page)} / ${fmtNum(totalPages)} · ${fmtNum(listMembersState.total)} member(s)`
        );
      }
      if ($('sc-list-members-prev')) $('sc-list-members-prev').disabled = listMembersState.page <= 1 || listMembersState.status === 'loading' || listMembersSaveBusy;
      if ($('sc-list-members-next')) $('sc-list-members-next').disabled = !listMembersState.hasMore || listMembersState.status === 'loading' || listMembersSaveBusy;
    }
  }

  async function handleListMembersSaveAction() {
    if (listMembersSaveBusy) return;
    const visSelected = getVisibleSelectedMembers();
    if (!visSelected.length) return;
    if (!listMembersState.confirmOpen) {
      listMembersState.confirmOpen = true;
      listMembersState.saveResult = null;
      renderListMembersDialog();
      return;
    }
    const snap = listMembersState.snap || currentContextSnapshot('lists');
    if (!snap.authenticated || !snap.teamId || !sameQualityContext(snap)) {
      clearListsAndAddListDialogs(qualityContextChangedMsg());
      return;
    }
    listMembersSaveBusy = true;
    listMembersState.saveResult = null;
    renderListMembersDialog();

    const people = visSelected.filter(it => it.entity_type === 'person');
    const companies = visSelected.filter(it => it.entity_type === 'company');
    let createdCount = 0;
    let existingCount = 0;
    let failedCount = 0;
    const failMessages = [];

    for (const group of [{ kind: 'person', items: people }, { kind: 'company', items: companies }]) {
      if (!group.items.length) continue;
      try {
        const res = await req('/api/shared-catalog/save-to-crm', postJson({ kind: group.kind, items: group.items }));
        if (!sameQualityContext(snap)) { listMembersSaveBusy = false; return; }
        const results = Array.isArray(res?.results) ? res.results : [];
        if (results.length > 0) {
          for (const rr of results) {
            if (rr && rr.created === true) createdCount += 1;
            else existingCount += 1;
          }
          if (results.length < group.items.length) {
            failedCount += group.items.length - results.length;
          }
        } else if (typeof res?.saved_count === 'number') {
          existingCount += res.saved_count;
          if (res.saved_count < group.items.length) failedCount += group.items.length - res.saved_count;
        } else {
          failedCount += group.items.length;
        }
        group.items.forEach(it => listMembersState.selectedMap.delete(memberSelectionKey(it)));
      } catch (e) {
        if (!sameQualityContext(snap)) { listMembersSaveBusy = false; return; }
        failedCount += group.items.length;
        failMessages.push(e.message || T('Erreur d’enregistrement.', 'Save failed.'));
      }
    }

    listMembersSaveBusy = false;
    listMembersState.confirmOpen = false;
    listMembersState.saveResult = {
      tone: failedCount > 0 ? (createdCount + existingCount > 0 ? 'warn' : 'bad') : 'good',
      created: createdCount,
      existing: existingCount,
      failed: failedCount,
      error: failMessages[0] || '',
    };
    renderListMembersDialog();
  }

  function findSimilarLists(newName) {
    const folded = foldListName(newName);
    if (!folded) return { exact: [], similar: [] };
    const exact = [];
    const similar = [];
    const tokens = folded.split(' ').filter(t => t.length >= 4);
    for (const l of (Array.isArray(state.lists) ? state.lists : [])) {
      if (!isValidTeamListItem(l)) continue;
      const lf = foldListName(l.name);
      if (lf === folded) {
        exact.push(l);
      } else if (
        (folded.length >= 3 && lf.includes(folded))
        || (lf.length >= 3 && folded.includes(lf))
        || (tokens.length > 0 && tokens.some(tok => lf.includes(tok)))
      ) {
        similar.push(l);
      }
    }
    return { exact, similar: similar.slice(0, 5) };
  }

  function openAddListDialog() {
    const dlg = $('sc-add-list-dialog');
    if (!dlg || addListBusy) return;
    if (!state.status?.authenticated || !activeSession().active_team_id) {
      setBanner(T('Connectez-vous et sélectionnez une équipe active.', 'Sign in and select an active team.'), 'warn');
      return;
    }
    const visCards = getVisibleSelectedCards();
    if (!visCards.length) return;
    const entityType = state.tab === 'decision_makers' ? 'person' : 'company';
    const idKey = entityType === 'person' ? 'person_id' : 'company_id';
    const entityIds = [...new Set(visCards.map(it => it[idKey]).filter(Boolean))];
    if (!entityIds.length) {
      setBanner(T('Identifiants manquants sur les lignes sélectionnées.', 'Missing IDs on the selected rows.'), 'warn');
      return;
    }
    const newName = ($('sc-new-list-input')?.value || '').trim();
    const selListId = $('sc-target-list-select')?.value || '';
    const selListObj = state.lists.find(l => l.id === selListId) || null;
    const selListName = selListObj?.name || ($('sc-target-list-select')?.selectedOptions?.[0]?.dataset?.name || '');

    if (!newName && !selListId) {
      setBanner(T('Choisissez une liste ou saisissez un nom de nouvelle liste.', 'Choose a list or enter a new list name.'), 'warn');
      return;
    }

    ++addListSerial;
    addListTriggerEl = document.activeElement;
    const hiddenSelectedCount = Math.max(0, state.selectedIds.size - visCards.length);
    addListCtx = {
      snap: currentContextSnapshot('add_list'),
      teamName: activeTeamDisplayName(),
      entityType,
      entityIds,
      visibleRowCount: visCards.length,
      hiddenSelectedCount,
      newName,
      resolvedList: (!newName && selListId) ? { id: selListId, name: selListName || selListId } : null,
      step1Done: false,
      allowConfirm: true,
      showRefresh: false,
      statusMsg: '',
      statusTone: '',
      done: false,
    };
    renderAddListDialog();
    if (!dlg.open) dlg.showModal();
  }

  function renderAddListDialog() {
    const dlg = $('sc-add-list-dialog');
    const sumEl = $('sc-add-list-summary');
    const matchEl = $('sc-add-list-matches');
    const statusEl = $('sc-add-list-status');
    const confirmBtn = $('sc-add-list-confirm');
    const refreshBtn = $('sc-add-list-refresh-btn');
    if (!dlg || !sumEl || !matchEl || !statusEl || !confirmBtn || !refreshBtn) return;

    const ctx = addListCtx;
    if (!ctx) {
      sumEl.replaceChildren();
      matchEl.hidden = true;
      statusEl.hidden = true;
      refreshBtn.hidden = true;
      confirmBtn.disabled = true;
      return;
    }
    if (!sameQualityContext(ctx.snap)) {
      clearListsAndAddListDialogs(qualityContextChangedMsg());
      return;
    }

    const typeLbl = ctx.entityType === 'person'
      ? T('personne(s) distincte(s)', 'distinct person(s)')
      : T('entreprise(s) distincte(s)', 'distinct company(ies)');
    const destLabelHtml = ctx.resolvedList
      ? `<strong data-no-i18n>${esc(ctx.resolvedList.name)}</strong> <span class="sc-badge good">${esc(ctx.step1Done ? T('Destination vérifiée', 'Verified destination') : T('Liste existante', 'Existing list'))}</span>`
      : `<strong data-no-i18n>${esc(ctx.newName)}</strong> <span class="sc-badge accent">${esc(T('Création ou réutilisation côté serveur', 'Server create or reuse'))}</span>`;

    const dedupNote = ctx.visibleRowCount > ctx.entityIds.length
      ? T(
        `${fmtNum(ctx.visibleRowCount)} ligne(s) visible(s) sélectionnée(s) → ${fmtNum(ctx.entityIds.length)} ${typeLbl} (doublons d’identifiant regroupés, homonymes distincts conservés).`,
        `${fmtNum(ctx.visibleRowCount)} visible row(s) selected → ${fmtNum(ctx.entityIds.length)} ${typeLbl} (duplicate IDs merged, distinct homonyms kept).`
      )
      : T(
        `${fmtNum(ctx.visibleRowCount)} ligne(s) visible(s) sélectionnée(s) → ${fmtNum(ctx.entityIds.length)} ${typeLbl}.`,
        `${fmtNum(ctx.visibleRowCount)} visible row(s) selected → ${fmtNum(ctx.entityIds.length)} ${typeLbl}.`
      );

    sumEl.innerHTML = `<dl class="sc-cancel-dl">
      <div><dt>${esc(T('Destination', 'Destination'))}</dt><dd>${destLabelHtml}</dd></div>
      <div><dt>${esc(T('Équipe', 'Team'))}</dt><dd data-no-i18n>${esc(ctx.teamName || ctx.snap.teamId)}</dd></div>
      <div><dt>${esc(T('Sélection transmise', 'Selection to add'))}</dt><dd>${esc(dedupNote)}</dd></div>
      <div><dt>${esc(T('Sélections masquées', 'Hidden selections'))}</dt><dd>${ctx.hiddenSelectedCount > 0 ? esc(T(`${fmtNum(ctx.hiddenSelectedCount)} autre(s) ligne(s) hors filtre (préservée(s), non envoyée(s))`, `${fmtNum(ctx.hiddenSelectedCount)} other row(s) outside filter (preserved, not sent)`)) : esc(T('Aucune', 'None'))}</dd></div>
    </dl>
    <div class="sc-drawer-note">${esc(T('Aucune donnée privée de suivi (envoi, brouillon) n’est synchronisée vers le catalogue partagé. Aucune action n’est effectuée avant confirmation.', 'No private outreach data (sent mail, drafts) is synced to the shared catalog. No write occurs before confirmation.'))}</div>`;

    if (!ctx.resolvedList && ctx.newName && !ctx.done) {
      const { exact, similar } = findSimilarLists(ctx.newName);
      if (exact.length || similar.length) {
        matchEl.hidden = false;
        const rows = [
          ...exact.map(l => `<div class="sc-list-match-row"><span><strong data-no-i18n>${esc(l.name)}</strong> · ${esc(T('Nom identique', 'Exact match'))} (${fmtOptNum(l.item_count)})</span><button type="button" class="btn btn-secondary btn-sm" data-reuse-list="${esc(l.id)}">${esc(T('Réutiliser cette liste', 'Reuse this list'))}</button></div>`),
          ...similar.map(l => `<div class="sc-list-match-row"><span><strong data-no-i18n>${esc(l.name)}</strong> · ${esc(T('Nom ressemblant', 'Similar name'))} (${fmtOptNum(l.item_count)})</span><button type="button" class="btn btn-ghost btn-sm" data-reuse-list="${esc(l.id)}">${esc(T('Réutiliser', 'Reuse'))}</button></div>`),
        ];
        matchEl.innerHTML = `<strong>${esc(exact.length ? T('Une liste de même nom existe déjà :', 'A list with the same name already exists:') : T('Listes existantes proches :', 'Similar existing lists:'))}</strong>${rows.join('')}`;
        matchEl.querySelectorAll('[data-reuse-list]').forEach(btn => {
          btn.onclick = () => {
            if (addListBusy) return;
            const found = state.lists.find(l => l.id === btn.dataset.reuseList);
            if (!found) return;
            ctx.resolvedList = { id: found.id, name: found.name };
            ctx.newName = '';
            renderAddListDialog();
          };
        });
      } else {
        matchEl.hidden = true;
        matchEl.replaceChildren();
      }
    } else {
      matchEl.hidden = true;
      matchEl.replaceChildren();
    }

    if (ctx.statusMsg) {
      statusEl.hidden = false;
      statusEl.className = 'sc-banner' + (ctx.statusTone ? ' ' + ctx.statusTone : '');
      statusEl.textContent = ctx.statusMsg;
    } else {
      statusEl.hidden = true;
      statusEl.textContent = '';
    }

    confirmBtn.disabled = addListBusy || !ctx.allowConfirm || ctx.done;
    confirmBtn.textContent = ctx.step1Done && !ctx.done
      ? T('Réessayer l’ajout des fiches', 'Retry adding records')
      : T('Confirmer l’ajout', 'Confirm addition');
    refreshBtn.hidden = !ctx.showRefresh;
    refreshBtn.disabled = addListBusy;
    dlg.querySelectorAll('[data-sc-close]').forEach(btn => { btn.disabled = addListBusy; });
  }

  async function submitAddList() {
    const ctx = addListCtx;
    if (!ctx || addListBusy || !ctx.allowConfirm || ctx.done) return;
    if (!sameQualityContext(ctx.snap)) {
      clearListsAndAddListDialogs(qualityContextChangedMsg());
      return;
    }
    const serial = ++addListSerial;
    addListBusy = true;
    ctx.statusMsg = T('Envoi vers le serveur en cours…', 'Sending to server…');
    ctx.statusTone = '';
    ctx.showRefresh = false;
    renderAddListDialog();

    try {
      // Step 1: Create or retrieve existing team list ONLY when resolvedList is not yet verified.
      if (!ctx.resolvedList) {
        const created = await req('/api/shared-catalog/lists', postJson({ name: ctx.newName, expected_team_id: ctx.snap.teamId }));
        if (serial !== addListSerial || ctx !== addListCtx || !sameQualityContext(ctx.snap)) return;
        if (!isValidTeamListItem(created) || created.name.trim() !== ctx.newName.trim()) {
          ctx.allowConfirm = false;
          ctx.showRefresh = true;
          ctx.statusMsg = T(
            'Réponse mal formée lors de l’ouverture/création de la liste. Aucune relance automatique ; actualisez les listes avant de réessayer.',
            'Malformed response when creating/opening the list. No automatic retry; refresh lists before retrying.'
          );
          ctx.statusTone = 'warn';
          return;
        }
        ctx.resolvedList = { id: created.id, name: created.name };
        ctx.step1Done = true;
        if (!state.lists.some(l => l.id === created.id)) {
          state.lists = [created, ...state.lists];
          populateListDropdowns();
        }
        if ($('sc-new-list-input')) $('sc-new-list-input').value = '';
        if ($('sc-target-list-select')) $('sc-target-list-select').value = created.id;
      }

      // Step 2: Re-check context strictly before sending items to the resolved destination.
      if (serial !== addListSerial || ctx !== addListCtx || !sameQualityContext(ctx.snap)) return;
      const targetId = ctx.resolvedList.id;
      const r = await req(`/api/shared-catalog/lists/${encodeURIComponent(targetId)}/items`, postJson({
        entity_type: ctx.entityType,
        entity_ids: ctx.entityIds,
        expected_team_id: ctx.snap.teamId,
      }));
      if (serial !== addListSerial || ctx !== addListCtx || !sameQualityContext(ctx.snap)) return;

      const sentCount = ctx.entityIds.length;
      const hasCounts = r?.already_present !== undefined || r?.skipped_unavailable !== undefined;
      const validCounts = !hasCounts || (
        Number.isSafeInteger(r.already_present) && r.already_present >= 0 &&
        Number.isSafeInteger(r.skipped_unavailable) && r.skipped_unavailable >= 0 &&
        r.added + r.already_present + r.skipped_unavailable === sentCount
      );
      if (!r || typeof r !== 'object'
          || !validCounts
          || String(r.list_id) !== String(targetId)
          || typeof r.name !== 'string'
          || !Number.isSafeInteger(r.added)
          || r.added < 0 || r.added > sentCount) {
        ctx.allowConfirm = false;
        ctx.showRefresh = true;
        ctx.statusMsg = T(
          `Réponse mal formée après l’ajout dans « ${ctx.resolvedList.name} ». Aucune relance automatique ; actualisez les listes pour vérifier.`,
          `Malformed response after adding to "${ctx.resolvedList.name}". No automatic retry; refresh lists to verify.`
        );
        ctx.statusTone = 'warn';
        return;
      }

      const alreadyPresent = r.already_present ?? 0;
      const unavailable = r.skipped_unavailable ?? 0;
      ctx.done = true;
      ctx.allowConfirm = false;
      ctx.showRefresh = false;
      ctx.statusMsg = alreadyPresent > 0
        ? T(
          `Liste « ${r.name} » : ${fmtNum(r.added)} ajoutée(s), ${fmtNum(alreadyPresent)} déjà présente(s).`,
          `List "${r.name}": ${fmtNum(r.added)} added, ${fmtNum(alreadyPresent)} already present.`
        )
        : T(
          `Liste « ${r.name} » : ${fmtNum(r.added)} fiche(s) ajoutée(s).`,
          `List "${r.name}": ${fmtNum(r.added)} record(s) added.`
        );
      if (unavailable) ctx.statusMsg += T(
        ` ${fmtNum(unavailable)} fiche(s) indisponible(s).`,
        ` ${fmtNum(unavailable)} unavailable record(s).`
      );
      if (!hasCounts && sentCount > r.added) ctx.statusMsg += T(
        ' Le serveur ne précise pas pourquoi les autres fiches n’ont pas été ajoutées.',
        ' The server did not specify why the remaining records were not added.'
      );
      ctx.statusTone = unavailable || (!hasCounts && sentCount > r.added) ? 'warn' : 'good';
      setBanner(ctx.statusMsg, ctx.statusTone);
      if ($('sc-target-list-select')) $('sc-target-list-select').value = targetId;
      refreshStatusAndOverview();
    } catch (e) {
      if (serial !== addListSerial || ctx !== addListCtx || !sameQualityContext(ctx.snap)) return;
      const st = Number(e?.status || 0);
      const listHint = ctx.step1Done && ctx.resolvedList
        ? T(` La liste vérifiée « ${ctx.resolvedList.name} » est conservée et ne sera pas recréée.`, ` Verified list "${ctx.resolvedList.name}" is kept and will not be recreated.`)
        : '';
      if (st === 403) {
        ctx.allowConfirm = false;
        ctx.showRefresh = false;
        ctx.statusMsg = T(
          `Accès refusé (403) : vous n’avez pas les droits pour modifier cette liste.${listHint}`,
          `Access denied (403): you do not have permission to modify this list.${listHint}`
        );
        ctx.statusTone = 'bad';
      } else if (st === 409) {
        ctx.allowConfirm = false;
        ctx.showRefresh = true;
        ctx.statusMsg = T(
          `Conflit (409) signalé par le serveur.${listHint} Actualisez les listes avant de réessayer.`,
          `Conflict (409) reported by the server.${listHint} Refresh lists before retrying.`
        );
        ctx.statusTone = 'warn';
      } else if (!st || st >= 500 || st === 502 || st === 503 || st === 504) {
        ctx.allowConfirm = false;
        ctx.showRefresh = true;
        ctx.statusMsg = T(
          `Résultat inconnu : la réponse du serveur a été perdue ou interrompue. Aucune relance automatique.${listHint} Cliquez sur « Actualiser les listes » pour vérifier.`,
          `Unknown result: the server response was lost or interrupted. No automatic retry.${listHint} Click "Refresh lists" to verify.`
        );
        ctx.statusTone = 'warn';
      } else {
        ctx.allowConfirm = true;
        ctx.showRefresh = true;
        ctx.statusMsg = `${e.message || T('Ajout refusé.', 'Addition refused.')}${listHint}`;
        ctx.statusTone = 'bad';
      }
    } finally {
      if (serial === addListSerial && ctx === addListCtx) {
        addListBusy = false;
        renderAddListDialog();
      }
    }
  }

  async function refreshListsForAddDialog() {
    const ctx = addListCtx;
    if (!ctx || addListBusy) return;
    if (!sameQualityContext(ctx.snap)) {
      clearListsAndAddListDialogs(qualityContextChangedMsg());
      return;
    }
    const serial = ++addListSerial;
    addListBusy = true;
    ctx.statusMsg = T('Actualisation des listes en lecture seule…', 'Refreshing lists read-only…');
    ctx.statusTone = '';
    renderAddListDialog();
    try {
      const res = await req('/api/shared-catalog/lists');
      if (serial !== addListSerial || ctx !== addListCtx || !sameQualityContext(ctx.snap)) return;
      if (!res || typeof res !== 'object' || !Array.isArray(res.items) || !res.items.every(isValidTeamListItem)) {
        ctx.statusMsg = T('Réponse mal formée lors de la relecture des listes.', 'Malformed response while reloading lists.');
        ctx.statusTone = 'warn';
        return;
      }
      state.lists = res.items;
      populateListDropdowns();
      const target = ctx.resolvedList ? res.items.find(l => l.id === ctx.resolvedList.id) : null;
      ctx.statusMsg = target
        ? T(
          `Liste « ${target.name} » retrouvée (${fmtOptNum(target.item_count)} membre(s) actuellement).`,
          `List "${target.name}" found (${fmtOptNum(target.item_count)} member(s) currently).`
        )
        : T('Listes actualisées. Vérifiez la destination avant de confirmer.', 'Lists refreshed. Check the destination before confirming.');
      ctx.statusTone = 'good';
      if (target) ctx.allowConfirm = true;
    } catch (e) {
      if (serial !== addListSerial || ctx !== addListCtx || !sameQualityContext(ctx.snap)) return;
      ctx.statusMsg = T(`Actualisation impossible : ${e.message}`, `Refresh failed: ${e.message}`);
      ctx.statusTone = 'warn';
    } finally {
      if (serial === addListSerial && ctx === addListCtx) {
        addListBusy = false;
        renderAddListDialog();
      }
    }
  }

  function clearReviewState(resetFilter = true) {
    ++reviewSerial;
    if (resetFilter) {
      reviewState = createEmptyReviewState();
    } else {
      reviewState.conflictsStatus = 'idle';
      reviewState.conflictsItems = [];
      reviewState.conflictsError = '';
      reviewState.conflictsCheckedAt = null;
    }
    const bar = $('sc-review-bar');
    if (bar && resetFilter) bar.hidden = true;
    const strip = $('sc-review-team-conflicts-strip');
    if (strip && resetFilter) {
      strip.hidden = true;
      strip.className = 'sc-review-strip';
      strip.replaceChildren();
    }
  }

  function reviewReasonOptions(kind) {
    if (kind === 'companies') {
      return [
        ['all', T('Tous les motifs', 'All reasons')],
        ['conflict', T('Désaccord attesté', 'Attested conflict')],
        ['inaccessible', T('Site inaccessible / à revoir', 'Site inaccessible / needs review')],
        ['no_contact', T('Aucun contact partagé fourni', 'No shared contact provided')],
        ['empty_field', T('Champ explicitement vide', 'Explicitly empty field')],
        ['missing_date', T('Date non renseignée', 'Date not provided')],
      ];
    }
    return [
      ['all', T('Tous les motifs', 'All reasons')],
      ['conflict', T('Désaccord attesté', 'Attested conflict')],
      ['no_contact', T('Aucun contact partagé fourni', 'No shared contact provided')],
      ['no_work_email', T('E-mail pro absent', 'Work email missing')],
      ['empty_field', T('Champ explicitement vide', 'Explicitly empty field')],
      ['missing_date', T('Date non renseignée', 'Date not provided')],
    ];
  }

  function isValidConflictItem(c) {
    return Boolean(
      c && typeof c === 'object'
      && typeof c.entity_type === 'string' && c.entity_type.trim()
      && typeof c.entity_id === 'string' && c.entity_id.trim()
      && typeof c.field_name === 'string' && c.field_name.trim()
    );
  }

  function matchConflictsForCard(kind, card) {
    if (reviewState.conflictsStatus !== 'ready' || !Array.isArray(reviewState.conflictsItems) || !card) {
      return [];
    }
    const pairs = kind === 'decision_makers'
      ? [
        card.person_id ? ['person', String(card.person_id)] : null,
        card.employment_id ? ['employment', String(card.employment_id)] : null,
      ].filter(Boolean)
      : [
        card.company_id ? ['company', String(card.company_id)] : null,
        card.establishment_id ? ['establishment', String(card.establishment_id)] : null,
      ].filter(Boolean);
    if (!pairs.length) return [];
    return reviewState.conflictsItems.filter(c => pairs.some(([t, id]) => c.entity_type === t && String(c.entity_id) === id));
  }

  function classifyCardReviewReasons(kind, card, matchedConflicts = []) {
    const reasons = [];
    const seen = new Set();
    const push = (key, label, detail, tone = 'warn') => {
      if (seen.has(key)) return;
      seen.add(key);
      reasons.push({ key, label, detail, tone });
    };

    if (matchedConflicts.length > 0) {
      const fields = matchedConflicts.map(c => fieldLabelFr(c.field_name)).join(', ');
      push(
        'conflict',
        T(`Désaccord (${matchedConflicts.length})`, `Conflict (${matchedConflicts.length})`),
        T(`Désaccord attesté par le serveur sur : ${fields}.`, `Server-attested conflict on: ${fields}.`),
        'bad'
      );
    }

    if (kind === 'decision_makers') {
      const emails = Array.isArray(card.shared_emails) ? card.shared_emails.filter(x => String(x || '').trim()) : [];
      const phones = Array.isArray(card.shared_phones) ? card.shared_phones.filter(x => String(x || '').trim()) : [];
      const linkedins = Array.isArray(card.shared_linkedin) ? card.shared_linkedin.filter(x => String(x || '').trim()) : [];
      if (!emails.length && !phones.length && !linkedins.length) {
        push(
          'no_contact',
          T('Aucun contact partagé', 'No shared contact'),
          T(
            'Aucun moyen de contact partagé fourni (e-mail pro, standard ou LinkedIn). Les téléphones directs restent privés par équipe et ne sont pas supposés absents en base.',
            'No shared contact channel provided (work email, switchboard, or LinkedIn). Direct phones stay private per team and are not assumed missing in the database.'
          ),
          'warn'
        );
      } else if (!emails.length) {
        push(
          'no_work_email',
          T('Sans e-mail pro', 'No work email'),
          T('Aucun e-mail professionnel partagé sur ce contrat.', 'No shared work email returned on this contract.'),
          'warn'
        );
      }
      const emptyFields = [];
      if (!String(card.title || '').trim()) emptyFields.push(T('fonction', 'role'));
      if (!String(card.work_country || '').trim()) emptyFields.push(T('pays du lieu de travail (distinct du siège)', 'work country (distinct from HQ)'));
      if (!String(card.work_city || card.establishment_city || '').trim()) emptyFields.push(T('ville de travail', 'work city'));
      if (!String(card.company_domain || '').trim()) emptyFields.push(T('domaine entreprise', 'company domain'));
      if (emptyFields.length) {
        push(
          'empty_field',
          T('Champ vide', 'Empty field'),
          T(`Champ(s) explicitement vide(s) : ${emptyFields.join(', ')}.`, `Explicitly empty field(s): ${emptyFields.join(', ')}.`),
          'warn'
        );
      }
    } else {
      const hasMail = Array.isArray(card.generic_emails) && card.generic_emails.some(x => String(x || '').trim());
      const hasPhone = Boolean(String(card.shared_phone || '').trim());
      if (!hasPhone && !hasMail) {
        push(
          'no_contact',
          T('Aucun contact standard', 'No shared contact'),
          T(
            'Aucun téléphone standard ni e-mail générique partagé fourni pour cet établissement (les contacts directs privés ne sont pas visibles ici).',
            'No shared switchboard phone or generic email provided for this establishment (private direct contacts are not visible here).'
          ),
          'warn'
        );
      }
      if (card.domain_status === 'blocked' || card.domain_status === 'needs_review') {
        push(
          'inaccessible',
          card.domain_status === 'blocked' ? T('Site inaccessible', 'Site inaccessible') : T('Domaine à revoir', 'Domain needs review'),
          card.domain_status === 'blocked'
            ? T('Accès au site restreint ou bloqué lors de la vérification serveur.', 'Website access was restricted or blocked during server check.')
            : T('Statut de domaine signalé « à revoir » par le serveur.', 'Domain status flagged as "needs review" by the server.'),
          card.domain_status === 'blocked' ? 'bad' : 'warn'
        );
      }
      const emptyFields = [];
      if (!String(card.industry || '').trim()) emptyFields.push(T('secteur', 'industry'));
      if (!String(card.domain || '').trim()) emptyFields.push(T('domaine web', 'web domain'));
      if (!String(card.establishment_country || '').trim()) emptyFields.push(T('pays de l’établissement (distinct du siège)', 'establishment country (distinct from HQ)'));
      if (!String(card.establishment_city || '').trim()) emptyFields.push(T('ville de l’établissement', 'establishment city'));
      if (emptyFields.length) {
        push(
          'empty_field',
          T('Champ vide', 'Empty field'),
          T(`Champ(s) explicitement vide(s) : ${emptyFields.join(', ')}.`, `Explicitly empty field(s): ${emptyFields.join(', ')}.`),
          'warn'
        );
      }
    }

    if (!fmtDateHonest(card.verified_at)) {
      push(
        'missing_date',
        T('Date absente', 'Date missing'),
        T('Date d’observation catalogue non renseignée.', 'Catalog observation date not provided.'),
        'warn'
      );
    }

    return reasons;
  }

  function getVisibleResultItems() {
    const allItems = Array.isArray(state.searchResult?.items) ? state.searchResult.items : [];
    const kind = state.tab;
    const reviewEntriesByKey = new Map();
    const matchedConflictIds = new Set();
    const reasonCounts = {};
    let flaggedCount = 0;

    for (const card of allItems) {
      const key = currentCardKey(kind, card);
      const matched = matchConflictsForCard(kind, card);
      matched.forEach(c => matchedConflictIds.add(`${c.entity_type}:${c.entity_id}:${c.field_name}`));
      const reasons = classifyCardReviewReasons(kind, card, matched);
      reviewEntriesByKey.set(key, { key, card, reasons, conflicts: matched });
      if (reasons.length > 0) {
        flaggedCount += 1;
        for (const r of reasons) {
          reasonCounts[r.key] = (reasonCounts[r.key] || 0) + 1;
        }
      }
    }

    const validReasons = new Set(reviewReasonOptions(kind).map(([v]) => v));
    if (!validReasons.has(reviewState.reason)) reviewState.reason = 'all';

    const visibleItems = reviewState.active
      ? allItems.filter(card => {
        const entry = reviewEntriesByKey.get(currentCardKey(kind, card));
        if (!entry || !entry.reasons.length) return false;
        if (reviewState.reason === 'all') return true;
        return entry.reasons.some(r => r.key === reviewState.reason);
      })
      : allItems;

    const outsideConflictsCount = reviewState.conflictsStatus === 'ready'
      ? reviewState.conflictsItems.filter(c => !matchedConflictIds.has(`${c.entity_type}:${c.entity_id}:${c.field_name}`)).length
      : 0;

    return {
      allItems,
      visibleItems,
      reviewEntriesByKey,
      flaggedCount,
      reasonCounts,
      pageConflictsCount: matchedConflictIds.size,
      outsideConflictsCount,
    };
  }

  async function loadReviewConflictsReadOnly() {
    const snap = currentContextSnapshot('review_conflicts');
    if (!snap.authenticated || !snap.teamId) {
      clearReviewState(true);
      return;
    }
    const serial = ++reviewSerial;
    reviewState.conflictsStatus = 'loading';
    reviewState.conflictsError = '';
    renderReviewBar();
    try {
      const res = await req('/api/shared-catalog/conflicts');
      if (serial !== reviewSerial || !sameQualityContext(snap)) return;
      if (!res || typeof res !== 'object' || !Array.isArray(res.items) || !res.items.every(isValidConflictItem)) {
        reviewState.conflictsStatus = 'malformed';
        reviewState.conflictsItems = [];
        reviewState.conflictsError = T(
          'Réponse serveur mal formée : impossible de vérifier les conflits.',
          'Malformed server response: unable to verify conflicts.'
        );
      } else {
        reviewState.conflictsStatus = 'ready';
        reviewState.conflictsItems = res.items;
        reviewState.conflictsError = '';
        reviewState.conflictsCheckedAt = new Date().toISOString();
      }
    } catch (e) {
      if (serial !== reviewSerial || !sameQualityContext(snap)) return;
      reviewState.conflictsItems = [];
      if (e.status === 403) {
        reviewState.conflictsStatus = 'forbidden';
        reviewState.conflictsError = T(
          'Accès refusé (403) : vous n’avez pas les droits pour lire les conflits de cette équipe.',
          'Access denied (403): you do not have permission to read conflicts for this team.'
        );
      } else {
        reviewState.conflictsStatus = 'error';
        reviewState.conflictsError = e.message || T('Service indisponible.', 'Service unavailable.');
      }
    }
    if (serial === reviewSerial && sameQualityContext(snap)) {
      if (state.hasSearched) renderResults();
      else renderReviewBar();
      if ($('sc-detail-drawer')?.open) renderDetailDrawer();
    }
  }

  function renderReviewBar(precomputed = null) {
    const bar = $('sc-review-bar');
    const toggleBtn = $('sc-review-toggle');
    const reasonSel = $('sc-review-reason');
    const refreshBtn = $('sc-review-refresh-conflicts-btn');
    const teamBtn = $('sc-review-team-conflicts-btn');
    const strip = $('sc-review-team-conflicts-strip');
    if (!bar || !toggleBtn || !reasonSel || !strip) return;

    const allItems = Array.isArray(state.searchResult?.items) ? state.searchResult.items : [];
    if (!state.hasSearched || !allItems.length) {
      bar.hidden = true;
      return;
    }

    const info = precomputed || getVisibleResultItems();
    bar.hidden = false;
    toggleBtn.setAttribute('aria-pressed', String(reviewState.active));
    toggleBtn.textContent = T(
      `À vérifier (sur cette page) : ${fmtNum(info.flaggedCount)} fiche(s)`,
      `To review (this page): ${fmtNum(info.flaggedCount)} record(s)`
    );

    const opts = reviewReasonOptions(state.tab);
    reasonSel.hidden = !reviewState.active;
    reasonSel.innerHTML = opts.map(([val, lbl]) => {
      const cnt = val === 'all' ? info.flaggedCount : (info.reasonCounts[val] || 0);
      return `<option value="${esc(val)}"${reviewState.reason === val ? ' selected' : ''}>${esc(lbl)} (${fmtNum(cnt)})</option>`;
    }).join('');

    if (refreshBtn) {
      refreshBtn.disabled = reviewState.conflictsStatus === 'loading';
      refreshBtn.textContent = reviewState.conflictsStatus === 'loading'
        ? T('Vérification…', 'Checking…')
        : T('Vérifier les conflits', 'Check conflicts');
    }
    if (teamBtn) {
      const totalC = reviewState.conflictsStatus === 'ready' ? reviewState.conflictsItems.length : null;
      teamBtn.textContent = totalC !== null
        ? T(`Conflits d’équipe (${fmtNum(totalC)})`, `Team conflicts (${fmtNum(totalC)})`)
        : T('Conflits d’équipe', 'Team conflicts');
    }

    strip.className = 'sc-review-strip';
    if (reviewState.conflictsStatus === 'loading') {
      strip.hidden = false;
      strip.innerHTML = `<span>${esc(T('Lecture des conflits d’équipe côté serveur…', 'Reading team conflicts from server…'))}</span>`;
    } else if (reviewState.conflictsStatus === 'forbidden') {
      strip.hidden = false;
      strip.classList.add('is-warn');
      strip.innerHTML = `<span>${esc(reviewState.conflictsError)}</span>`;
    } else if (reviewState.conflictsStatus === 'error' || reviewState.conflictsStatus === 'malformed') {
      strip.hidden = false;
      strip.classList.add('is-bad');
      strip.innerHTML = `<span>${esc(T(`Conflits non vérifiés : ${reviewState.conflictsError} Cela ne signifie pas que les fiches sont complètes.`, `Conflicts not verified: ${reviewState.conflictsError} This does not mean records are complete.`))}</span>`;
    } else if (reviewState.conflictsStatus === 'ready') {
      strip.hidden = false;
      const parts = [
        T(
          `${fmtNum(info.pageConflictsCount)} conflit(s) sur cette page`,
          `${fmtNum(info.pageConflictsCount)} conflict(s) on this page`
        ),
        T(
          `${fmtNum(info.outsideConflictsCount)} conflit(s) d’équipe hors de cette page`,
          `${fmtNum(info.outsideConflictsCount)} team conflict(s) outside this page`
        ),
      ];
      if (reviewState.conflictsCheckedAt) {
        parts.push(`${T('Lu à', 'Read at')} ${fmtDateTime(reviewState.conflictsCheckedAt)}`);
      }
      strip.innerHTML = `<span>${esc(parts.join(' · '))}</span>`
        + `<span>${esc(T('Portée serveur indépendante des filtres de recherche.', 'Server scope independent of search filters.'))}</span>`;
    } else {
      const ovConf = state.overview && Number.isFinite(Number(state.overview.open_conflicts))
        ? Number(state.overview.open_conflicts)
        : null;
      if (ovConf !== null && ovConf > 0) {
        strip.hidden = false;
        strip.innerHTML = `<span>${esc(T(
          `${fmtNum(ovConf)} conflit(s) ouvert(s) signalé(s) sur l’équipe (portée équipe, pas uniquement cette page).`,
          `${fmtNum(ovConf)} open conflict(s) reported for the team (team scope, not just this page).`
        ))}</span>`;
      } else {
        strip.hidden = true;
        strip.replaceChildren();
      }
    }
  }

  // ── Team Activity & Centralized Batch Cancellation (Gemini 08) ────────────────────────
  const ACTIVITY_LIST_LIMIT = 30;
  let activitySerial = 0;
  let activityLoading = false;
  let activityTriggerEl = null;
  let activityScroll = null;
  let activitySession = null;
  let activityState = createEmptyActivityState();

  let cancelBatchSerial = 0;
  let cancelBatchBusy = false;
  let cancelBatchTriggerEl = null;
  let cancelBatchCtx = null;

  function createEmptyActivityState() {
    return {
      items: [],
      loaded: false,
      lastSuccessAt: null,
      limited: false,
      hasUnownedLegacy: false,
      errors: [],
      sourcesOk: 0,
      filterType: 'all',
      filterStatus: 'all',
      teamName: '',
      colDetailBusy: {},
      colDetailErrors: {},
    };
  }

  function formatOperationStatus(op) {
    const raw = String(op?.status || '').trim().toLowerCase();
    const kind = op?.kind === 'collection' ? 'collection' : 'import';
    const decision = String(op?.decision || '').trim().toLowerCase();
    if (kind === 'collection' && decision === 'unavailable' && (!raw || raw === 'completed')) {
      return {
        key: 'unavailable',
        group: 'attention',
        tone: 'warn',
        label: T('Source indisponible', 'Source unavailable'),
        note: '',
      };
    }
    switch (raw) {
      case 'committed':
      case 'completed':
        return {
          key: 'completed',
          group: 'completed',
          tone: 'good',
          label: kind === 'import' ? T('Validé', 'Committed') : T('Terminée', 'Completed'),
          note: '',
        };
      case 'partial':
        return {
          key: 'partial',
          group: 'attention',
          tone: 'warn',
          label: T('Partiel', 'Partial'),
          note: T('Une partie seulement des éléments a été traitée.', 'Only part of the items were processed.'),
        };
      case 'cancelled':
      case 'canceled':
        return {
          key: 'cancelled',
          group: 'cancelled',
          tone: 'warn',
          label: kind === 'import' ? T('Annulé', 'Cancelled') : T('Annulée', 'Cancelled'),
          note: '',
        };
      case 'running':
        return {
          key: 'running',
          group: 'running',
          tone: 'accent',
          label: T('En cours', 'Running'),
          note: '',
        };
      case 'paused':
        return {
          key: 'paused',
          group: 'attention',
          tone: 'warn',
          label: T('En pause', 'Paused'),
          note: '',
        };
      case 'pending':
      case 'queued':
        return {
          key: 'pending',
          group: 'running',
          tone: 'accent',
          label: T('En attente', 'Pending'),
          note: '',
        };
      case 'not_received':
        return {
          key: 'not_received',
          group: 'attention',
          tone: 'warn',
          label: T('Non retrouvée côté serveur', 'Not found on server'),
          note: T(
            'Non retrouvée côté serveur — ne prouve pas une absence d’écriture.',
            'Not found on server — does not prove nothing was written.'
          ),
        };
      case 'failed':
      case 'error':
        return {
          key: 'failed',
          group: 'attention',
          tone: 'bad',
          label: T('Échec', 'Failed'),
          note: '',
        };
      case 'conflict':
        return {
          key: 'conflict',
          group: 'attention',
          tone: 'warn',
          label: T('Conflit à examiner', 'Conflict to review'),
          note: '',
        };
      case 'skipped_sufficient':
        return {
          key: 'skipped_sufficient',
          group: 'completed',
          tone: 'good',
          label: T('Ignorée (couverture suffisante)', 'Skipped (sufficient coverage)'),
          note: '',
        };
      case 'unavailable':
        return {
          key: 'unavailable',
          group: 'attention',
          tone: 'warn',
          label: T('Source indisponible', 'Source unavailable'),
          note: '',
        };
      case 'mutualized':
        return {
          key: 'mutualized',
          group: 'completed',
          tone: 'good',
          label: T('Mutualisée', 'Mutualized'),
          note: '',
        };
      default:
        return {
          key: raw || 'unknown',
          group: 'attention',
          tone: 'warn',
          label: raw
            ? T(`Statut inconnu (${raw})`, `Unknown status (${raw})`)
            : T('Statut non renseigné', 'Status not provided'),
          note: '',
        };
    }
  }

  function parseOpTime(op) {
    const raw = op?.updated_at || op?.created_at || op?.cancelled_at || op?.completed_at || op?.started_at || '';
    if (!raw) return null;
    const ms = Date.parse(raw);
    return Number.isNaN(ms) ? null : ms;
  }

  function buildActivityTimeline({ batches = [], collections = [], pendingOps = [], recoveredOps = [], activeTeamId = '' }) {
    const entries = [];
    const byPrimary = new Map();
    const byIdem = new Map();

    const register = (entry, primaryKey, idemKey) => {
      if (primaryKey) byPrimary.set(primaryKey, entry);
      if (idemKey) byIdem.set(idemKey, entry);
      entries.push(entry);
    };

    const normalizeBatch = (b, origin) => ({
      kind: 'import',
      origin,
      batch_id: b.batch_id || '',
      job_id: '',
      _idemKey: b.idempotency_key ? `import:${b.idempotency_key}` : '',
      file_name: b.file_name || '',
      file_format: b.file_format || '',
      source_code: b.source_code || '',
      destination_kind: b.destination_kind || '',
      list_name: b.list_name || '',
      status: b.status || '',
      counters: b.counters && typeof b.counters === 'object' ? {...b.counters} : null,
      created_at: b.created_at || b.updated_at || '',
      updated_at: b.updated_at || b.cancelled_at || b.created_at || '',
      cancelled_at: b.cancelled_at || '',
      error_message: b.error_message || '',
      error_rows_count: Array.isArray(b.error_rows) ? b.error_rows.length : (typeof b.error_rows === 'number' ? b.error_rows : null),
      country_breakdown: b.country_breakdown && typeof b.country_breakdown === 'object' ? b.country_breakdown : null,
      raw: b,
    });

    const normalizeCollection = (c, origin) => ({
      kind: 'collection',
      origin,
      batch_id: '',
      job_id: c.job_id || '',
      _idemKey: c.idempotency_key ? `collection:${c.idempotency_key}` : '',
      source_code: c.source_code || '',
      directory_kind: c.directory_kind || '',
      status: c.status || '',
      decision: c.decision || '',
      decision_reason: c.decision_reason || '',
      source_limitation: c.source_limitation || '',
      counters: c.counters && typeof c.counters === 'object' ? {...c.counters} : null,
      last_completed_page: c.last_completed_page,
      total_pages: c.total_pages,
      created_at: c.created_at || c.started_at || c.updated_at || '',
      updated_at: c.updated_at || c.completed_at || c.created_at || '',
      error_message: c.error_message || '',
      raw: c,
    });

    const mergeNonAuthoritative = (target, extra, originLabel) => {
      if (!target.origins.includes(originLabel)) target.origins.push(originLabel);
      if (!target.error_message && extra.error_message) target.error_message = extra.error_message;
      if (!target.created_at && extra.created_at) target.created_at = extra.created_at;
      if (!target.updated_at && extra.updated_at) target.updated_at = extra.updated_at;
      if (!target.source_code && extra.source_code) target.source_code = extra.source_code;
      if (!target.directory_kind && extra.directory_kind) target.directory_kind = extra.directory_kind;
      if (target.kind === 'collection') {
        if (target.last_completed_page === undefined && extra.last_completed_page !== undefined) {
          target.last_completed_page = extra.last_completed_page;
        }
        if (target.total_pages === undefined && extra.total_pages !== undefined) {
          target.total_pages = extra.total_pages;
        }
      }
      if (!target.counters && extra.counters && typeof extra.counters === 'object') {
        target.counters = {...extra.counters};
      }
      target.timeMs = parseOpTime(target);
    };

    for (const b of (Array.isArray(batches) ? batches : [])) {
      if (!b || typeof b !== 'object') continue;
      const entry = normalizeBatch(b, 'server_batches');
      entry.authoritative = true;
      entry.origins = ['server_batches'];
      entry.timeMs = parseOpTime(entry);
      const pk = entry.batch_id ? `import:${entry.batch_id}` : '';
      const ik = entry._idemKey;
      if ((pk && byPrimary.has(pk)) || (ik && byIdem.has(ik))) continue;
      register(entry, pk, ik);
    }

    for (const c of (Array.isArray(collections) ? collections : [])) {
      if (!c || typeof c !== 'object') continue;
      const entry = normalizeCollection(c, 'server_collections');
      entry.authoritative = true;
      entry.origins = ['server_collections'];
      entry.timeMs = parseOpTime(entry);
      const pk = entry.job_id ? `collection:${entry.job_id}` : '';
      const ik = entry._idemKey;
      if ((pk && byPrimary.has(pk)) || (ik && byIdem.has(ik))) continue;
      register(entry, pk, ik);
    }

    const ingestPendingLike = (list, originLabel) => {
      for (const op of (Array.isArray(list) ? list : [])) {
        if (!op || typeof op !== 'object') continue;
        if (op.expected_team_id && activeTeamId && op.expected_team_id !== activeTeamId) continue;
        const kind = op.kind === 'collection' ? 'collection' : 'import';
        const pk = kind === 'import'
          ? (op.batch_id ? `import:${op.batch_id}` : '')
          : (op.job_id ? `collection:${op.job_id}` : '');
        const ik = op.idempotency_key ? `${kind}:${op.idempotency_key}` : '';
        const existing = (pk && byPrimary.get(pk)) || (ik && byIdem.get(ik)) || null;
        if (existing) {
          mergeNonAuthoritative(existing, op, originLabel);
          continue;
        }
        const entry = kind === 'import' ? normalizeBatch(op, originLabel) : normalizeCollection(op, originLabel);
        entry.authoritative = false;
        entry.origins = [originLabel];
        entry.found_on_server = Boolean(op.found_on_server);
        entry.timeMs = parseOpTime(entry);
        register(entry, pk, ik);
      }
    };

    ingestPendingLike(pendingOps, 'pending');
    ingestPendingLike(recoveredOps, 'recovered');

    entries.sort((a, b) => {
      if (a.timeMs === null && b.timeMs === null) return 0;
      if (a.timeMs === null) return 1;
      if (b.timeMs === null) return -1;
      return b.timeMs - a.timeMs;
    });
    return entries;
  }

  function clearActivityAndCancelDialogs(reasonMsg = '') {
    ++activitySerial;
    ++cancelBatchSerial;
    activityLoading = false;
    cancelBatchBusy = false;
    activitySession = null;
    cancelBatchCtx = null;
    activityState = createEmptyActivityState();

    const actRefresh = $('sc-activity-refresh');
    if (actRefresh) actRefresh.disabled = Boolean(reasonMsg);
    const actMeta = $('sc-activity-meta');
    if (actMeta) actMeta.textContent = '';
    const actErr = $('sc-activity-errors');
    if (actErr) { actErr.hidden = true; actErr.replaceChildren(); }
    const actList = $('sc-activity-list');
    if (actList) {
      if (reasonMsg && $('sc-activity-dialog')?.open) {
        actList.innerHTML = `<div class="sc-banner warn" role="alert">${esc(reasonMsg)}</div>`;
      } else {
        actList.replaceChildren();
      }
    }

    const cbBody = $('sc-cancel-batch-body');
    if (cbBody) {
      if (reasonMsg && $('sc-cancel-batch-dialog')?.open) {
        cbBody.innerHTML = `<div class="sc-banner warn" role="alert">${esc(reasonMsg)}</div>`;
      } else {
        cbBody.replaceChildren();
      }
    }
    const cbStatus = $('sc-cancel-batch-status');
    if (cbStatus) {
      cbStatus.hidden = true;
      cbStatus.className = 'sc-banner';
      cbStatus.textContent = '';
    }
    const cbReload = $('sc-cancel-batch-reload');
    if (cbReload) { cbReload.hidden = true; cbReload.disabled = false; }
    const cbConfirm = $('sc-cancel-batch-confirm');
    if (cbConfirm) cbConfirm.disabled = true;
    if ($('sc-activity-filter-type')) $('sc-activity-filter-type').value = 'all';
    if ($('sc-activity-filter-status')) $('sc-activity-filter-status').value = 'all';
  }

  function restoreActivityFocusAndScroll() {
    if (activityScroll) {
      const { y, wrapTop } = activityScroll;
      activityScroll = null;
      const wrap = document.querySelector('#sc-results-area .sc-table-wrap');
      if (wrap && typeof wrapTop === 'number') wrap.scrollTop = wrapTop;
      if (typeof y === 'number') window.scrollTo({ top: y, behavior: 'auto' });
    }
    const el = activityTriggerEl;
    activityTriggerEl = null;
    if (el && el.isConnected && typeof el.focus === 'function') {
      setTimeout(() => {
        if (el.isConnected && !$('sc-activity-dialog')?.open && !$('sc-cancel-batch-dialog')?.open) {
          el.focus({ preventScroll: true });
        }
      }, 0);
    }
  }

  function activeTeamDisplayName() {
    const sess = activeSession();
    const found = (Array.isArray(sess.teams) ? sess.teams : []).find(t => t.team_id === sess.active_team_id);
    return found?.team_name || sess.active_team_id || '';
  }

  function openActivityDialog() {
    const dlg = $('sc-activity-dialog');
    if (!dlg) return;
    if (!state.status?.authenticated || !activeSession().active_team_id) return;
    if (!dlg.open) {
      activityTriggerEl = document.activeElement;
      const wrap = document.querySelector('#sc-results-area .sc-table-wrap');
      activityScroll = {
        y: window.scrollY,
        wrapTop: wrap ? wrap.scrollTop : null,
      };
    }
    activitySession = currentContextSnapshot();
    activityState.teamName = activeTeamDisplayName();
    activityState.filterType = $('sc-activity-filter-type')?.value || 'all';
    activityState.filterStatus = $('sc-activity-filter-status')?.value || 'all';
    if (!dlg.open) dlg.showModal();
    loadTeamActivity();
  }

  async function loadTeamActivity() {
    const dlg = $('sc-activity-dialog');
    if (!dlg) return;
    const snap = currentContextSnapshot();
    if (!snap.authenticated || !snap.teamId) {
      clearActivityAndCancelDialogs(qualityContextChangedMsg());
      return;
    }
    activitySession = snap;
    activityState.teamName = activeTeamDisplayName();
    const serial = ++activitySerial;
    activityLoading = true;
    renderActivityDialog();

    const [batchSettled, colSettled, pendSettled] = await Promise.allSettled([
      req('/api/shared-catalog/imports/batches'),
      req('/api/shared-catalog/collections'),
      req('/api/shared-catalog/operations/pending'),
    ]);
    if (serial !== activitySerial || !sameQualityContext(snap)) return;
    activityLoading = false;

    const errors = [];
    let batches = [];
    let collections = [];
    let pendingOps = [];
    let hasUnownedLegacy = false;
    let sourcesOk = 0;

    const hasItems = result => result.status === 'fulfilled'
      && Array.isArray(result.value?.items)
      && result.value.items.every(row => row && typeof row === 'object' && !Array.isArray(row));
    if (hasItems(batchSettled)) {
      batches = batchSettled.value.items;
      sourcesOk += 1;
    } else {
      errors.push({
        source: T('Lots importés', 'Imported batches'),
        message: batchSettled.reason?.message || T('Indisponible', 'Unavailable'),
      });
    }

    if (hasItems(colSettled)) {
      collections = colSettled.value.items;
      sourcesOk += 1;
    } else {
      errors.push({
        source: T('Collectes', 'Collections'),
        message: colSettled.reason?.message || T('Indisponible', 'Unavailable'),
      });
    }

    if (hasItems(pendSettled)) {
      pendingOps = pendSettled.value.items;
      hasUnownedLegacy = Boolean(pendSettled.value?.has_unowned_legacy_entries);
      sourcesOk += 1;
    } else {
      errors.push({
        source: T('Opérations en attente', 'Pending operations'),
        message: pendSettled.reason?.message || T('Indisponible', 'Unavailable'),
      });
    }

    const ov = state.overview;
    const ovBatches = ov && Number.isFinite(Number(ov.team_import_batches)) ? Number(ov.team_import_batches) : null;
    const ovCols = ov && Number.isFinite(Number(ov.team_collection_jobs)) ? Number(ov.team_collection_jobs) : null;
    const limited = Boolean(
      errors.length
      || batches.length >= ACTIVITY_LIST_LIMIT
      || collections.length >= ACTIVITY_LIST_LIMIT
      || (ovBatches !== null && batchSettled.status === 'fulfilled' && ovBatches > batches.length)
      || (ovCols !== null && colSettled.status === 'fulfilled' && ovCols > collections.length)
    );

    const recovered = Array.isArray(state.recoveredOps) ? state.recoveredOps : [];
    const items = buildActivityTimeline({
      batches,
      collections,
      pendingOps,
      recoveredOps: recovered,
      activeTeamId: snap.teamId,
    });

    activityState.items = items;
    activityState.loaded = true;
    activityState.errors = errors;
    activityState.sourcesOk = sourcesOk;
    activityState.limited = limited;
    activityState.hasUnownedLegacy = hasUnownedLegacy;
    activityState.colDetailErrors = {};
    if (sourcesOk > 0) {
      activityState.lastSuccessAt = new Date().toISOString();
    }
    renderActivityDialog();
  }

  async function refreshActivityCollectionDetail(jobId) {
    if (!jobId) return;
    const snap = activitySession || currentContextSnapshot();
    if (!sameQualityContext(snap)) {
      clearActivityAndCancelDialogs(qualityContextChangedMsg());
      return;
    }
    const serial = activitySerial;
    activityState.colDetailBusy[jobId] = true;
    delete activityState.colDetailErrors[jobId];
    renderActivityDialog(true);
    try {
      const detail = await req(`/api/shared-catalog/collections/${encodeURIComponent(jobId)}`);
      if (serial !== activitySerial || !sameQualityContext(snap)) return;
      const idx = activityState.items.findIndex(it => it.kind === 'collection' && it.job_id === jobId);
      if (idx >= 0 && detail && typeof detail === 'object') {
        const prev = activityState.items[idx];
        const updated = {
          ...prev,
          status: detail.status ?? prev.status,
          decision: detail.decision ?? prev.decision,
          decision_reason: detail.decision_reason ?? prev.decision_reason,
          source_limitation: detail.source_limitation ?? prev.source_limitation,
          source_code: detail.source_code || prev.source_code,
          directory_kind: detail.directory_kind || prev.directory_kind,
          counters: detail.counters && typeof detail.counters === 'object' ? {...detail.counters} : prev.counters,
          last_completed_page: detail.last_completed_page ?? prev.last_completed_page,
          total_pages: detail.total_pages ?? prev.total_pages,
          updated_at: detail.updated_at || detail.completed_at || prev.updated_at,
          error_message: detail.error_message ?? prev.error_message,
          authoritative: true,
          raw: detail,
        };
        updated.timeMs = parseOpTime(updated);
        activityState.items[idx] = updated;
      }
      activityState.lastSuccessAt = new Date().toISOString();
    } catch (e) {
      if (serial !== activitySerial || !sameQualityContext(snap)) return;
      activityState.colDetailErrors[jobId] = e.message || T('Actualisation indisponible.', 'Refresh unavailable.');
    } finally {
      if (serial === activitySerial && sameQualityContext(snap)) {
        delete activityState.colDetailBusy[jobId];
        renderActivityDialog(true);
      }
    }
  }

  function applyCancelledBatchLocally(batchId, cancelledAt) {
    if (!batchId) return;
    if (Array.isArray(state.wizBatches)) {
      const wb = state.wizBatches.find(b => b.batch_id === batchId);
      if (wb) {
        wb.status = 'cancelled';
        if (cancelledAt) wb.cancelled_at = cancelledAt;
      }
      if ($('sc-import-wizard')?.open) renderWizardHistory();
    }
    const ai = activityState.items.find(it => it.kind === 'import' && it.batch_id === batchId);
    if (ai) {
      ai.status = 'cancelled';
      if (cancelledAt) ai.cancelled_at = cancelledAt;
      if (ai.raw && typeof ai.raw === 'object') ai.raw.status = 'cancelled';
      if ($('sc-activity-dialog')?.open) renderActivityDialog(true);
    }
  }

  function renderActivityDialog(preserveScroll = false) {
    const dlg = $('sc-activity-dialog');
    const metaEl = $('sc-activity-meta');
    const errEl = $('sc-activity-errors');
    const listEl = $('sc-activity-list');
    const refreshBtn = $('sc-activity-refresh');
    if (!dlg || !listEl || !metaEl || !errEl) return;

    const bodyEl = dlg.querySelector('.sc-modal-body');
    const savedScrollTop = preserveScroll && bodyEl ? bodyEl.scrollTop : null;
    if (refreshBtn) refreshBtn.disabled = activityLoading || !sameQualityContext(activitySession || currentContextSnapshot());

    if (activitySession && !sameQualityContext(activitySession)) {
      clearActivityAndCancelDialogs(qualityContextChangedMsg());
      return;
    }

    const parts = [];
    const teamLabel = activityState.teamName || activeTeamDisplayName();
    if (teamLabel) {
      parts.push(`<span><strong>${esc(T('Équipe', 'Team'))} :</strong> <span data-no-i18n>${esc(teamLabel)}</span></span>`);
    }
    if (activityLoading) {
      parts.push(`<span>${esc(T('Actualisation en cours…', 'Refreshing…'))}</span>`);
    } else if (activityState.lastSuccessAt) {
      parts.push(`<span><strong>${esc(T('Dernière actualisation réussie', 'Last successful refresh'))} :</strong> ${esc(fmtDateTime(activityState.lastSuccessAt))}</span>`);
    } else if (activityState.loaded) {
      parts.push(`<span>${esc(T('Aucune actualisation réussie pour le moment', 'No successful refresh yet'))}</span>`);
    }
    if (activityState.limited) {
      parts.push(`<span>${esc(T(
        `Liste potentiellement partielle (limite serveur de ${ACTIVITY_LIST_LIMIT} éléments par source).`,
        `List may be partial (server limit of ${ACTIVITY_LIST_LIMIT} items per source).`
      ))}</span>`);
    }
    if (activityState.hasUnownedLegacy) {
      parts.push(`<span>${esc(T(
        'Certaines anciennes opérations sans équipe propriétaire ne sont pas affichées.',
        'Some legacy operations without an owning team are hidden.'
      ))}</span>`);
    }
    metaEl.innerHTML = parts.join('');

    if (activityState.errors.length) {
      errEl.hidden = false;
      errEl.innerHTML = `<strong>${esc(T(
        'Certaines sources n’ont pas répondu :',
        'Some sources did not respond:'
      ))}</strong><ul>${activityState.errors.map(er => (
        `<li><strong>${esc(er.source)} :</strong> <span data-no-i18n>${esc(er.message)}</span></li>`
      )).join('')}</ul>`;
    } else {
      errEl.hidden = true;
      errEl.replaceChildren();
    }

    if (activityLoading && !activityState.loaded) {
      listEl.innerHTML = `<div class="sc-activity-empty">${esc(T('Chargement de l’activité de votre équipe…', 'Loading your team activity…'))}</div>`;
      return;
    }

    if (activityState.loaded && activityState.sourcesOk === 0) {
      listEl.innerHTML = `<div class="sc-activity-empty"><strong>${esc(T(
        'Impossible de charger l’activité de l’équipe',
        'Unable to load team activity'
      ))}</strong><span>${esc(T(
        'Aucune source serveur n’a répondu. Votre base locale sur ce PC reste accessible.',
        'No server source responded. Your local base on this PC remains accessible.'
      ))}</span></div>`;
      return;
    }

    const typeFilter = $('sc-activity-filter-type')?.value || activityState.filterType || 'all';
    const statusFilter = $('sc-activity-filter-status')?.value || activityState.filterStatus || 'all';
    activityState.filterType = typeFilter;
    activityState.filterStatus = statusFilter;

    const filtered = activityState.items.filter(op => {
      if (typeFilter !== 'all' && op.kind !== typeFilter) return false;
      if (statusFilter !== 'all') {
        const st = formatOperationStatus(op);
        if (st.group !== statusFilter) return false;
      }
      return true;
    });

    if (!activityState.items.length) {
      listEl.innerHTML = `<div class="sc-activity-empty"><strong>${esc(T(
        'Aucune activité enregistrée pour cette équipe',
        'No recorded activity for this team'
      ))}</strong><span>${esc(T(
        'Les imports et collectes de cette équipe apparaîtront ici dès leur lancement.',
        'Imports and collections for this team will appear here once started.'
      ))}</span></div>`;
      return;
    }

    if (!filtered.length) {
      listEl.innerHTML = `<div class="sc-activity-empty"><strong>${esc(T(
        'Aucune opération ne correspond aux filtres sélectionnés',
        'No operations match the selected filters'
      ))}</strong></div>`;
      return;
    }

    listEl.innerHTML = filtered.map((op, idx) => {
      const st = formatOperationStatus(op);
      const isImport = op.kind === 'import';
      const title = isImport
        ? (op.file_name || T('Import sans nom de fichier', 'Import without file name'))
        : `${T('Collecte', 'Collection')} · ${sourceLabelFr(op.source_code)}`;
      const dateStr = op.created_at ? fmtDateTime(op.created_at) : (op.updated_at ? fmtDateTime(op.updated_at) : '—');
      const subParts = [dateStr];
      if (isImport) {
        if (op.file_format) subParts.push(String(op.file_format).toUpperCase());
        subParts.push(sourceLabelFr(op.source_code));
        subParts.push(op.list_name || T('Sans liste', 'No list'));
      } else {
        subParts.push(entityLabelFr(op.directory_kind));
      }

      const c = op.counters || null;
      const countersHtml = isImport
        ? `<span>${esc(T('Créés', 'Created'))} : <b>${fmtOptNum(c?.created)}</b></span>`
          + `<span>${esc(T('Complétés', 'Enriched'))} : <b>${fmtOptNum(c?.enriched)}</b></span>`
          + `<span>${esc(T('Doublons', 'Duplicates'))} : <b>${fmtOptNum(c?.duplicates)}</b></span>`
          + `<span>${esc(T('Erreurs', 'Errors'))} : <b>${fmtOptNum(c?.errors)}</b></span>`
        : `<span>${esc(T('Pages', 'Pages'))} : <b>${fmtOptNum(op.last_completed_page)}</b> / <b>${fmtOptNum(op.total_pages)}</b></span>`
          + `<span>${esc(T('Créés', 'Created'))} : <b>${fmtOptNum(c?.created)}</b></span>`
          + `<span>${esc(T('Enrichis', 'Enriched'))} : <b>${fmtOptNum(c?.enriched)}</b></span>`
          + `<span>${esc(T('Erreurs', 'Errors'))} : <b>${fmtOptNum(c?.errors)}</b></span>`;

      const originLabels = [];
      if (op.origins?.includes('server_batches') || op.origins?.includes('server_collections')) {
        originLabels.push(T('Serveur', 'Server'));
      } else if (op.origins?.includes('pending')) {
        originLabels.push(T('Suivi local / en attente', 'Local / pending tracker'));
      } else if (op.origins?.includes('recovered')) {
        originLabels.push(T('Reprise de session', 'Session recovery'));
      }

      const canCancel = isImport && Boolean(op.batch_id) && st.key !== 'cancelled';
      const canRefreshCol = !isImport && Boolean(op.job_id);
      const colBusy = canRefreshCol && Boolean(activityState.colDetailBusy[op.job_id]);
      const colErr = canRefreshCol ? activityState.colDetailErrors[op.job_id] : '';

      const detailLines = [];
      if (st.note) detailLines.push(`<div><strong>${esc(T('À savoir', 'Note'))} :</strong> ${esc(st.note)}</div>`);
      if (op.error_message) detailLines.push(`<div><strong>${esc(T('Message', 'Message'))} :</strong> <span data-no-i18n>${esc(op.error_message)}</span></div>`);
      if (op.decision_reason) detailLines.push(`<div><strong>${esc(T('Motif', 'Reason'))} :</strong> <span data-no-i18n>${esc(op.decision_reason)}</span></div>`);
      if (op.source_limitation) detailLines.push(`<div><strong>${esc(T('Limite de source', 'Source limitation'))} :</strong> <span data-no-i18n>${esc(op.source_limitation)}</span></div>`);
      if (op.cancelled_at) detailLines.push(`<div><strong>${esc(T('Annulé le', 'Cancelled on'))} :</strong> ${esc(fmtDateTime(op.cancelled_at))}</div>`);
      if (isImport && op.error_rows_count !== null) {
        detailLines.push(`<div><strong>${esc(T('Lignes refusées détaillées', 'Detailed error rows'))} :</strong> ${fmtOptNum(op.error_rows_count)}</div>`);
      }
      if (originLabels.length) {
        detailLines.push(`<div><strong>${esc(T('Origine', 'Origin'))} :</strong> ${esc(originLabels.join(' · '))}</div>`);
      }

      const actionsHtml = (canCancel || canRefreshCol)
        ? `<div class="sc-activity-actions">`
          + (canRefreshCol
            ? `<button type="button" class="btn btn-secondary btn-sm" data-act-refresh-col="${esc(op.job_id)}" ${colBusy ? 'disabled' : ''}>${esc(colBusy ? T('Actualisation…', 'Refreshing…') : T('Actualiser cette collecte', 'Refresh this collection'))}</button>`
            : '')
          + (canCancel
            ? `<button type="button" class="btn btn-ghost btn-sm" data-act-cancel-batch="${idx}">${esc(T('Annuler ce lot', 'Cancel batch'))}</button>`
            : '')
          + `</div>`
        : '';

      return `<article class="sc-activity-card" data-op-kind="${esc(op.kind)}" data-op-status="${esc(st.key)}">
        <div class="sc-activity-card-head">
          <div class="sc-activity-card-title">
            <strong data-no-i18n>${esc(title)}</strong>
            <div class="sc-activity-card-sub" data-no-i18n>${esc(subParts.join(' · '))}</div>
          </div>
          <div class="sc-activity-badges">
            <span class="sc-badge">${esc(isImport ? T('Import', 'Import') : T('Collecte', 'Collection'))}</span>
            <span class="sc-badge ${esc(st.tone)}">${esc(st.label)}</span>
          </div>
        </div>
        ${st.note ? `<div class="sc-activity-card-sub">${esc(st.note)}</div>` : ''}
        <div class="sc-activity-counters">${countersHtml}</div>
        ${colErr ? `<div class="sc-banner warn" role="alert" data-no-i18n>${esc(colErr)}</div>` : ''}
        ${actionsHtml}
        ${detailLines.length ? `<details class="sc-activity-details"><summary>${esc(T('Détails', 'Details'))}</summary><div class="sc-activity-details-body">${detailLines.join('')}</div></details>` : ''}
      </article>`;
    }).join('');

    listEl.querySelectorAll('[data-act-refresh-col]').forEach(btn => {
      btn.onclick = () => refreshActivityCollectionDetail(btn.dataset.actRefreshCol);
    });
    listEl.querySelectorAll('[data-act-cancel-batch]').forEach(btn => {
      btn.onclick = () => {
        const op = filtered[Number(btn.dataset.actCancelBatch)];
        if (op && op.kind === 'import' && op.batch_id) {
          openCancelBatchDialog(op.raw || op, 'activity', btn);
        }
      };
    });

    if (savedScrollTop !== null && bodyEl) bodyEl.scrollTop = savedScrollTop;
  }

  function openCancelBatchDialog(batch, source = 'activity', triggerEl = null) {
    const dlg = $('sc-cancel-batch-dialog');
    if (!dlg || !batch || !batch.batch_id) return;
    if (cancelBatchBusy) return;
    const snap = currentContextSnapshot();
    if (!snap.authenticated || !snap.teamId) {
      clearActivityAndCancelDialogs(qualityContextChangedMsg());
      return;
    }
    ++cancelBatchSerial;
    cancelBatchTriggerEl = triggerEl || document.activeElement;
    cancelBatchCtx = {
      batch: {...batch},
      snap,
      source,
      teamName: activeTeamDisplayName(),
      outcome: 'confirm',
      statusMsg: '',
      statusTone: '',
      allowConfirm: true,
      showReload: false,
    };
    renderCancelBatchDialog();
    if (!dlg.open) dlg.showModal();
  }

  function renderCancelBatchDialog() {
    const dlg = $('sc-cancel-batch-dialog');
    const bodyEl = $('sc-cancel-batch-body');
    const statusEl = $('sc-cancel-batch-status');
    const confirmBtn = $('sc-cancel-batch-confirm');
    const reloadBtn = $('sc-cancel-batch-reload');
    if (!dlg || !bodyEl || !statusEl || !confirmBtn || !reloadBtn) return;

    const ctx = cancelBatchCtx;
    if (!ctx) {
      bodyEl.replaceChildren();
      statusEl.hidden = true;
      statusEl.textContent = '';
      reloadBtn.hidden = true;
      confirmBtn.disabled = true;
      return;
    }
    if (!sameQualityContext(ctx.snap)) {
      clearActivityAndCancelDialogs(qualityContextChangedMsg());
      return;
    }

    const b = ctx.batch;
    const c = b.counters || {};
    const st = formatOperationStatus({ kind: 'import', status: b.status });
    bodyEl.innerHTML = `<div class="sc-banner warn">${esc(T(
      'Cette action demande au serveur d’annuler ce lot. Les champs apportés par ce lot seront retirés, tandis que les modifications humaines ou ultérieures seront préservées.',
      'This asks the server to cancel this batch. Fields added by this batch will be reverted, while human or later edits will be preserved.'
    ))}</div>
    <dl class="sc-cancel-dl">
      <div><dt>${esc(T('Fichier', 'File'))}</dt><dd data-no-i18n><strong>${esc(b.file_name || T('Import sans nom de fichier', 'Import without file name'))}</strong></dd></div>
      <div><dt>${esc(T('Équipe', 'Team'))}</dt><dd data-no-i18n>${esc(ctx.teamName || ctx.snap.teamId)}</dd></div>
      <div><dt>${esc(T('Liste', 'List'))}</dt><dd data-no-i18n>${esc(b.list_name || T('Sans liste', 'No list'))}</dd></div>
      <div><dt>${esc(T('Date', 'Date'))}</dt><dd>${esc(fmtDateTime(b.created_at))}</dd></div>
      <div><dt>${esc(T('Statut actuel', 'Current status'))}</dt><dd><span class="sc-badge ${esc(st.tone)}">${esc(st.label)}</span></dd></div>
      <div><dt>${esc(T('Bilan du lot', 'Batch summary'))}</dt><dd>${esc(T('Créés', 'Created'))} : ${fmtOptNum(c.created)} · ${esc(T('Complétés', 'Enriched'))} : ${fmtOptNum(c.enriched)} · ${esc(T('Doublons', 'Duplicates'))} : ${fmtOptNum(c.duplicates)} · ${esc(T('Erreurs', 'Errors'))} : ${fmtOptNum(c.errors)}</dd></div>
    </dl>`;

    if (ctx.statusMsg) {
      statusEl.hidden = false;
      statusEl.className = 'sc-banner' + (ctx.statusTone ? ' ' + ctx.statusTone : '');
      statusEl.textContent = ctx.statusMsg;
    } else {
      statusEl.hidden = true;
      statusEl.textContent = '';
    }

    confirmBtn.disabled = cancelBatchBusy || !ctx.allowConfirm;
    reloadBtn.hidden = !ctx.showReload;
    reloadBtn.disabled = cancelBatchBusy;
    dlg.querySelectorAll('[data-sc-close]').forEach(btn => {
      btn.disabled = cancelBatchBusy;
    });
  }

  async function submitCancelBatch() {
    const ctx = cancelBatchCtx;
    if (!ctx || cancelBatchBusy || !ctx.allowConfirm) return;
    if (!sameQualityContext(ctx.snap)) {
      clearActivityAndCancelDialogs(qualityContextChangedMsg());
      return;
    }
    const serial = ++cancelBatchSerial;
    cancelBatchBusy = true;
    ctx.statusMsg = T('Envoi de la demande d’annulation au serveur…', 'Sending cancellation request to the server…');
    ctx.statusTone = '';
    ctx.showReload = false;
    renderCancelBatchDialog();

    try {
      const r = await req(`/api/shared-catalog/imports/batches/${encodeURIComponent(ctx.batch.batch_id)}/cancel`, postJson({expected_team_id: ctx.snap.teamId}));
      if (serial !== cancelBatchSerial || ctx !== cancelBatchCtx || !sameQualityContext(ctx.snap)) return;
      if (r?.batch_id !== ctx.batch.batch_id || r.status !== 'cancelled') throw new Error('Unconfirmed cancellation');
      ctx.batch.status = 'cancelled';
      ctx.outcome = 'done';
      ctx.allowConfirm = false;
      ctx.showReload = false;
      const deactivated = r.deactivated_private_records !== undefined && r.deactivated_private_records !== null
        ? T(
          `, ${fmtOptNum(r.deactivated_private_records)} fiche(s) privée(s) désactivée(s)`,
          `, ${fmtOptNum(r.deactivated_private_records)} private record(s) deactivated`
        )
        : '';
      ctx.statusMsg = T(
        `Lot annulé : ${fmtOptNum(r.reverted_fields)} champ(s) retiré(s), ${fmtOptNum(r.preserved_later_edits)} modification(s) ultérieure(s) préservée(s)${deactivated}.`,
        `Batch cancelled: ${fmtOptNum(r.reverted_fields)} field(s) reverted, ${fmtOptNum(r.preserved_later_edits)} later edit(s) preserved${deactivated}.`
      );
      ctx.statusTone = 'good';
      applyCancelledBatchLocally(ctx.batch.batch_id, new Date().toISOString());
      if ($('sc-import-wizard')?.open) {
        setWizardError(ctx.statusMsg, 'good');
        loadWizardTeamMetadata();
      }
      refreshStatusAndOverview();
    } catch (e) {
      if (serial !== cancelBatchSerial || ctx !== cancelBatchCtx || !sameQualityContext(ctx.snap)) return;
      const st = Number(e?.status || 0);
      if (st === 403) {
        ctx.outcome = 'forbidden';
        ctx.allowConfirm = false;
        ctx.showReload = false;
        ctx.statusMsg = T(
          `Droits insuffisants (403) pour annuler ce lot : ${e.message || 'demande réservée à un administrateur d’équipe.'}`,
          `Insufficient permissions (403) to cancel this batch: ${e.message || 'requires team administrator access.'}`
        );
        ctx.statusTone = 'bad';
      } else if (!st || st >= 500 || st === 502 || st === 503 || st === 504) {
        ctx.outcome = 'unknown';
        ctx.allowConfirm = false;
        ctx.showReload = true;
        ctx.statusMsg = T(
          'Résultat inconnu : la réponse du serveur a été perdue ou interrompue. Aucune relance automatique n’est effectuée. Cliquez sur « Recharger les lots » pour vérifier l’état réel côté serveur.',
          'Unknown result: the server response was lost or interrupted. No automatic retry is performed. Click "Reload batches" to check the real status on the server.'
        );
        ctx.statusTone = 'warn';
      } else {
        ctx.outcome = 'error';
        ctx.allowConfirm = true;
        ctx.showReload = true;
        ctx.statusMsg = T(
          `Annulation non confirmée par le serveur : ${e.message}`,
          `Cancellation not confirmed by the server: ${e.message}`
        );
        ctx.statusTone = 'bad';
      }
    } finally {
      if (serial === cancelBatchSerial && ctx === cancelBatchCtx) {
        cancelBatchBusy = false;
        renderCancelBatchDialog();
      }
    }
  }

  async function reloadCancelBatchStatus() {
    const ctx = cancelBatchCtx;
    if (!ctx || cancelBatchBusy) return;
    if (!sameQualityContext(ctx.snap)) {
      clearActivityAndCancelDialogs(qualityContextChangedMsg());
      return;
    }
    const serial = ++cancelBatchSerial;
    cancelBatchBusy = true;
    ctx.statusMsg = T('Vérification en lecture seule auprès du serveur…', 'Checking batch status read-only on server…');
    ctx.statusTone = '';
    renderCancelBatchDialog();
    try {
      const res = await req('/api/shared-catalog/imports/batches');
      if (serial !== cancelBatchSerial || ctx !== cancelBatchCtx || !sameQualityContext(ctx.snap)) return;
      const items = Array.isArray(res?.items) ? res.items : [];
      const found = items.find(it => it.batch_id === ctx.batch.batch_id);
      if (found) {
        ctx.batch = {...found};
        if (String(found.status || '').toLowerCase() === 'cancelled') {
          ctx.outcome = 'done';
          ctx.allowConfirm = false;
          ctx.showReload = false;
          ctx.statusMsg = T(
            'État confirmé après rechargement : ce lot est annulé côté serveur.',
            'Confirmed after reload: this batch is cancelled on the server.'
          );
          ctx.statusTone = 'good';
          applyCancelledBatchLocally(ctx.batch.batch_id, found.cancelled_at || '');
        } else {
          ctx.outcome = 'confirm';
          ctx.allowConfirm = true;
          ctx.showReload = true;
          ctx.statusMsg = T(
            `Ce lot apparaît encore avec le statut « ${formatOperationStatus({ kind: 'import', status: found.status }).label} » côté serveur.`,
            `This batch still shows status "${formatOperationStatus({ kind: 'import', status: found.status }).label}" on the server.`
          );
          ctx.statusTone = 'warn';
        }
      } else {
        ctx.allowConfirm = false;
        ctx.showReload = true;
        ctx.statusMsg = T(
          `Ce lot n’apparaît pas dans les ${ACTIVITY_LIST_LIMIT} derniers lots retournés par le serveur. Vérifiez votre historique avant toute nouvelle action.`,
          `This batch was not found in the last ${ACTIVITY_LIST_LIMIT} batches returned by the server. Check your history before retrying.`
        );
        ctx.statusTone = 'warn';
      }
      if ($('sc-activity-dialog')?.open) loadTeamActivity();
    } catch (e) {
      if (serial !== cancelBatchSerial || ctx !== cancelBatchCtx || !sameQualityContext(ctx.snap)) return;
      ctx.statusMsg = T(
        `Impossible de vérifier le statut pour le moment : ${e.message}`,
        `Unable to verify batch status right now: ${e.message}`
      );
      ctx.statusTone = 'warn';
      ctx.showReload = true;
    } finally {
      if (serial === cancelBatchSerial && ctx === cancelBatchCtx) {
        cancelBatchBusy = false;
        renderCancelBatchDialog();
      }
    }
  }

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
    clearActivityAndCancelDialogs(reasonMsg);
    clearListsAndAddListDialogs(reasonMsg);
    clearReviewState(true);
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

    const matchedConflicts = matchConflictsForCard(kind, card);
    const reviewReasons = classifyCardReviewReasons(kind, card, matchedConflicts);
    const conflictHtml = matchedConflicts.length
      ? matchedConflicts.map((c, ci) => {
        const canEditConflict = Boolean(c.entity_id) && Number.isSafeInteger(c.revision) && c.revision >= 1;
        const evs = Array.isArray(c.evidences) ? c.evidences : [];
        return `<div class="sc-review-conflict-box" data-drawer-conflict="${ci}">
          <div><strong>${esc(fieldLabelFr(c.field_name))}</strong> · <span class="sc-badge accent">${esc(T('Catalogue partagé', 'Shared catalog'))}</span> ${Number.isSafeInteger(c.revision) ? `<span class="sc-badge">rév. ${c.revision}</span>` : ''}</div>
          <div>${esc(T('Valeur actuelle', 'Current value'))} : ${textOrMissing(c.current_value)}</div>
          ${evs.map((ev, ei) => {
            const eObs = fmtDateHonest(ev.observed_at);
            const ePub = fmtDateHonest(ev.published_at);
            return `<div class="sc-review-conflict-alt">
              <div><strong data-no-i18n>${esc(ev.value ?? '')}</strong> · ${esc(sourceLabelHonest(ev.source_code, ev.source_name))}</div>
              <div class="sc-proof-meta">${esc(eObs ? `${T('Observation', 'Observed')} : ${eObs}` : T('Observation non datée', 'Observation undated'))} · ${esc(ePub ? `${T('Source', 'Source')} : ${ePub}` : T('Source non datée', 'Source undated'))}</div>
              ${canEditConflict ? `<div><button type="button" class="btn btn-secondary btn-sm" data-drawer-conf-propose="${ci}:${ei}">${esc(T('Proposer cette valeur…', 'Propose this value…'))}</button></div>` : ''}
            </div>`;
          }).join('')}
          ${!canEditConflict ? `<p class="sc-drawer-note">${esc(T('Résolution directe impossible : identifiant ou révision vérifiable absent dans le contrat actuel. Le désaccord reste consultable.', 'Direct resolution unavailable: missing ID or verifiable revision in the current contract. The disagreement remains consultable.'))}</p>` : ''}
        </div>`;
      }).join('')
      : '';
    const reviewSectionHtml = (reviewReasons.length || reviewState.conflictsStatus === 'error' || reviewState.conflictsStatus === 'malformed')
      ? `<section class="sc-drawer-section" id="sc-drawer-review-section">
          <h3>${esc(T('Points à vérifier sur cette fiche', 'Items to review on this record'))}</h3>
          ${reviewReasons.length ? `<ul class="sc-review-list">${reviewReasons.map(rs => `<li><span class="sc-badge ${esc(rs.tone)}">${esc(rs.label)}</span> ${esc(rs.detail)}</li>`).join('')}</ul>` : ''}
          ${conflictHtml}
          ${reviewState.conflictsStatus === 'idle' ? `<p class="sc-drawer-note">${esc(T('Les conflits serveur n’ont pas encore été lus. Utilisez « Vérifier les conflits » pour les contrôler en lecture seule.', 'Server conflicts have not been loaded yet. Use "Check conflicts" to inspect them read-only.'))}</p>` : ''}
          ${(reviewState.conflictsStatus === 'error' || reviewState.conflictsStatus === 'malformed') ? `<p class="sc-drawer-note">${esc(T('Conflits serveur non vérifiés (échec de lecture).', 'Server conflicts not verified (read failure).'))}</p>` : ''}
        </section>`
      : '';

    const navEl = $('sc-drawer-nav');
    const prevBtn = $('sc-drawer-prev');
    const nextBtn = $('sc-drawer-next');
    const posEl = $('sc-drawer-pos');
    const walkList = Array.isArray(detailSession.walkKeys) ? detailSession.walkKeys : [];
    const walkIdx = walkList.indexOf(detailSession.cardKey);
    if (navEl && prevBtn && nextBtn && posEl) {
      if (walkList.length > 1 && walkIdx >= 0) {
        navEl.hidden = false;
        posEl.textContent = `${walkIdx + 1} / ${walkList.length}`;
        prevBtn.disabled = walkIdx <= 0;
        nextBtn.disabled = walkIdx >= walkList.length - 1;
        prevBtn.onclick = () => stepDetailDrawer(-1);
        nextBtn.onclick = () => stepDetailDrawer(1);
      } else {
        navEl.hidden = true;
      }
    }

    const listOpts = `<option value="">${esc(T('Choisir une liste…', 'Choose a list…'))}</option>`
      + state.lists.map(l => `<option value="${esc(l.id)}">${esc(l.name)}</option>`).join('');

    body.innerHTML = heroHtml + reviewSectionHtml + sectionsHtml + provenanceHtml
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
            expected_team_id: snap.teamId,
          }));
          if (!sameQualityContext(snap)) return;
          if (r?.list_id !== lid || typeof r.name !== 'string' || ![0, 1].includes(r.added)) {
            setFb(T('Ajout non confirmé. Actualisez la liste.', 'Addition unconfirmed. Refresh the list.'), 'warn');
            return;
          }
          setFb(r.added === 0
            ? T(`Déjà dans la liste « ${r.name} ».`, `Already in list "${r.name}".`)
            : T(`Ajouté à la liste « ${r.name} ».`, `Added to list "${r.name}".`));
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
    body.querySelectorAll('[data-drawer-conf-propose]').forEach(btn => {
      btn.onclick = () => {
        if (!sameQualityContext(snap)) return setFb(qualityContextChangedMsg(), 'bad');
        const [ci, ei] = btn.dataset.drawerConfPropose.split(':').map(Number);
        const c = matchedConflicts[ci];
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
          card,
        });
      };
    });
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

  function stepDetailDrawer(delta) {
    if (!detailSession || !Array.isArray(detailSession.walkKeys)) return;
    if (!sameQualityContext(detailSession)) {
      renderDetailDrawer();
      return;
    }
    const idx = detailSession.walkKeys.indexOf(detailSession.cardKey);
    const nextIdx = idx + delta;
    if (idx < 0 || nextIdx < 0 || nextIdx >= detailSession.walkKeys.length) return;
    const nextKey = detailSession.walkKeys[nextIdx];
    const items = Array.isArray(state.searchResult?.items) ? state.searchResult.items : [];
    const nextCard = items.find(it => currentCardKey(detailSession.kind, it) === nextKey);
    if (!nextCard) return;
    openDetailDrawer(detailSession.kind, nextCard, null, detailSession.walkKeys);
  }

  function openDetailDrawer(kind, card, walkItems = null, explicitWalkKeys = null) {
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
    const walkKeys = Array.isArray(explicitWalkKeys)
      ? explicitWalkKeys
      : (Array.isArray(walkItems) ? walkItems.map(it => currentCardKey(kind, it)) : (detailSession?.walkKeys || [nextKey]));
    detailSession = {
      ...currentContextSnapshot(nextKey),
      kind,
      card,
      walkKeys,
    };
    renderDetailDrawer();
    if (!dlg.open) dlg.showModal();
  }

  function trialCardRef(card) {
    if (card?.selection_ref) return String(card.selection_ref);
    if (card?.person_id) return `person:${String(card.person_id).trim()}`;
    const email = (Array.isArray(card?.shared_emails) && card.shared_emails[0]) ? String(card.shared_emails[0]).trim().toLowerCase() : '';
    return `trial:${[email, card?.full_name || '', card?.company_name || '', card?.title || '', card?.work_city || '', card?.work_country || ''].map(x => String(x).trim().toLowerCase()).join('|')}`;
  }

  function isTrialSelectionView() {
    return Boolean(!state.status?.authenticated && Array.isArray(state.trialResult?.items) && state.trialResult.items.length > 0 && !state.trialError);
  }

  function getVisibleSelectablePeopleCards() {
    if (isTrialSelectionView()) return state.trialResult.items;
    if (state.hasSearched && state.tab === 'decision_makers') return getVisibleResultItems().visibleItems;
    return [];
  }

  function cardSelectionKey(card) {
    if (isTrialSelectionView()) return trialCardRef(card);
    return currentCardKey(state.tab, card);
  }

  function getVisibleSelectedCards() {
    if (isTrialSelectionView()) {
      return state.trialResult.items.filter(it => state.selectedIds.has(trialCardRef(it)));
    }
    const { visibleItems } = getVisibleResultItems();
    return visibleItems.filter(it => state.selectedIds.has(currentCardKey(state.tab, it)));
  }

  function updateSelectionBar() {
    const selBar = $('sc-selection-bar');
    if (!selBar) return;
    const trialView = isTrialSelectionView();
    const hasAuthResults = Boolean(state.hasSearched && state.searchResult?.items?.length);
    selBar.hidden = !(trialView || hasAuthResults);
    if (selBar.hidden) return;

    const visItems = trialView ? state.trialResult.items : getVisibleResultItems().visibleItems;
    const visSelectedCards = getVisibleSelectedCards();
    const visSelected = visSelectedCards.length;
    const hiddenSelected = Math.max(0, state.selectedIds.size - visSelected);

    const selAllChk = $('sc-select-all-visible');
    if (selAllChk) {
      selAllChk.disabled = visItems.length === 0;
      selAllChk.checked = visItems.length > 0 && visSelected === visItems.length;
      selAllChk.indeterminate = visSelected > 0 && visSelected < visItems.length;
    }

    const selCountEl = $('sc-sel-count');
    if (selCountEl) {
      if (reviewState.active && !trialView && hiddenSelected > 0) {
        selCountEl.innerHTML = `${esc(T(`${fmtNum(visSelected)} sélectionné(s) dans cette vue`, `${fmtNum(visSelected)} selected in this view`))} <span class="sc-sel-hidden-note">· ${esc(T(`${fmtNum(hiddenSelected)} autre(s) hors filtre (préservé(s))`, `${fmtNum(hiddenSelected)} outside filter (preserved)`))}</span>`;
      } else {
        selCountEl.textContent = `${fmtNum(visSelected)} ${T(visSelected > 1 ? 'sélectionnés' : 'sélectionné', 'selected')}`;
      }
    }
    const clearBtn = $('sc-clear-selection-btn');
    if (clearBtn) clearBtn.disabled = state.selectedIds.size === 0;

    const disabled = visSelected === 0;
    const isPeople = trialView || state.tab === 'decision_makers';
    const campBtn = $('sc-create-campaign-btn');
    if (campBtn) {
      campBtn.hidden = !isPeople;
      campBtn.disabled = disabled;
    }
    if ($('sc-add-crm-btn')) $('sc-add-crm-btn').disabled = disabled;
    if ($('sc-add-list-btn')) $('sc-add-list-btn').disabled = disabled;
    const listSel = $('sc-target-list-select');
    const newList = $('sc-new-list-input');
    if (listSel) listSel.hidden = trialView;
    if (newList) newList.hidden = trialView;
  }

  function showAuthContextNote(msg) {
    const el = $('sc-auth-context-note');
    if (!el) return;
    if (msg) {
      el.textContent = msg;
      el.hidden = false;
    } else {
      el.textContent = '';
      el.hidden = true;
    }
  }

  async function launchDraftFromCards(cards, origin = 'shared_catalog') {
    const payload = {
      name: '',
      objective: 'commercial',
      source_origin: origin,
      lang: window.sellbirdI18n?.lang || 'fr',
      recipients: cards.map(c => ({
        selection_ref: c.selection_ref || trialCardRef(c),
        person_id: c.person_id || null,
        full_name: c.full_name || '',
        title: c.title || '',
        company_name: c.company_name || '',
        work_country: c.work_country || '',
        work_city: c.work_city || '',
        shared_emails: Array.isArray(c.shared_emails) ? c.shared_emails : [],
        shared_phones: Array.isArray(c.shared_phones) ? c.shared_phones : [],
        shared_linkedin: Array.isArray(c.shared_linkedin) ? c.shared_linkedin : [],
        verified_at: c.verified_at || null,
        email_status: c.email_status || '',
        email_verified: c.email_verified === true,
        provenance: c.provenance || origin,
      })),
    };
    const draft = await req('/api/campaigns/draft-from-selection', postJson(payload));
    if (window.sellbirdCampaignWorkbench?.openDraft) {
      await window.sellbirdCampaignWorkbench.openDraft(draft.campaign_id, {
        onReturnSelection: () => {
          if (typeof goTab === 'function') goTab('directory');
          chooseScope(true);
        },
      });
    }
  }

  async function handleSelectionAction(action) {
    const cards = getVisibleSelectedCards();
    if (!cards.length) return;
    if (state.status?.authenticated && activeSession().active_team_id) {
      if (action === 'create_campaign') {
        try {
          await launchDraftFromCards(cards, 'shared_catalog');
        } catch (e) {
          setBanner(e.message || T('Impossible de préparer la campagne.', 'Unable to prepare campaign.'), 'bad');
        }
        return;
      }
      if (action === 'save_to_crm') {
        $('sc-add-crm-btn')?.dispatchEvent(new Event('sc-run-crm'));
        return;
      }
      if (action === 'add_to_list') {
        openAddListDialog();
        return;
      }
    }
    // Visitor flow: store opaque temporary snapshot in Python (zero PII in URL/localStorage)
    try {
      const refs = cards.map(c => c.selection_ref || trialCardRef(c));
      const prep = await req('/api/shared-catalog/selection/prepare', postJson({
        action,
        refs,
        filters: currentCriteria(),
        items: cards,
      }));
      state.pendingHandoff = {handoff_id: prep.handoff_id, action, count: prep.count};
      const actionLabel = action === 'create_campaign'
        ? T('créer votre campagne', 'create your campaign')
        : (action === 'save_to_crm'
          ? T('enregistrer ces fiches dans vos contacts', 'save these contacts')
          : T('ajouter ces fiches à une liste', 'add these records to a list'));
      showAuthContextNote(T(
        `Connectez-vous ou créez un compte pour ${actionLabel}. Vos ${prep.count} fiche(s) sélectionnée(s) et vos filtres sont conservés sans relancer la recherche.`,
        `Sign in or create an account to ${actionLabel}. Your ${prep.count} selected card(s) and filters are preserved without re-running the search.`
      ));
      await connectToLodegeCatalog();
    } catch (e) {
      setBanner(e.message || T('Impossible de préparer le transfert de votre sélection.', 'Unable to prepare selection handoff.'), 'bad');
    }
  }

  async function resumePendingHandoffAfterAuth() {
    const pending = state.pendingHandoff;
    if (!pending?.handoff_id) return false;
    const snapshot = currentContextSnapshot();
    state.pendingHandoff = null;
    try {
      const res = await req(`/api/shared-catalog/selection/${encodeURIComponent(pending.handoff_id)}/consume`, postJson({}));
      if (!sameQualityContext(snapshot) || !snapshot.authenticated || !snapshot.teamId) return true;
      const items = Array.isArray(res.items) ? res.items : [];
      if (!items.length) return false;
      if (res.action === 'create_campaign') {
        await launchDraftFromCards(items, res.origin === 'visitor' ? 'shared_catalog_trial' : 'shared_catalog');
        return true;
      }
      if (res.action === 'save_to_crm') {
        const saved = await req('/api/shared-catalog/save-to-crm', postJson({kind: 'person', items}));
        setBanner(T(
          `${fmtNum(saved.saved_count)} fiche(s) enregistrée(s) dans vos contacts (provenance préservée).`,
          `${fmtNum(saved.saved_count)} card(s) saved to your contacts (provenance preserved).`
        ), 'good');
        return true;
      }
      if (res.action === 'add_to_list') {
        if (res.server_contract_missing || items.some(card => !card.person_id)) {
          setBanner(res.notice || T(
            'Ces fiches issues de l’aperçu découverte ne peuvent pas encore être ajoutées directement à une liste d’équipe. Vous pouvez toutefois créer une campagne dès maintenant ou enregistrer ces contacts dans votre carnet privé.',
            'These preview cards cannot yet be added directly to a team list. You can still create a campaign right away or save these contacts privately.'
          ), 'warn');
          return true;
        }
        // Restore only the consumed cards, never the entire visitor preview.
        state.tab = 'decision_makers';
        state.hasSearched = true;
        state.searchResult = {items, total: items.length, page: 1, has_more: false};
        state.selectedIds.clear();
        items.forEach(card => state.selectedIds.add(currentCardKey(state.tab, card)));
        setBanner(T(
          `${items.length} fiche(s) récupérée(s). Choisissez votre liste d’équipe.`,
          `${items.length} card(s) recovered. Choose your team list.`
        ), 'good');
        return true;
      }
    } catch (e) {
      setBanner(e.message || T('Impossible de reprendre la sélection après connexion.', 'Unable to resume selection after sign-in.'), 'bad');
    }
    return false;
  }

  function renderAdminConfigSource() {
    const el = $('sc-admin-config-source');
    const cfg = state.config;
    if (!el || !cfg) return;
    const srcLabels = {
      env: T('Paramètres environnement (dév)', 'Environment settings (dev)'),
      admin: cfg.is_official_profile
        ? T('Profil officiel Lodége Prospection', 'Official Lodége Prospection profile')
        : T('Configuré dans Configuration', 'Configured in Settings'),
      distribution: T('Fourni par la distribution', 'Supplied by distribution'),
      override: T('Profil actif', 'Active profile'),
      disabled: T('Non configuré', 'Not configured'),
    };
    el.textContent = `${T('Source active', 'Active source')} : ${srcLabels[cfg.config_source] || cfg.config_source || T('Non configuré', 'Not configured')}`;
  }

  async function refreshAdminConfig() {
    try {
      const cfg = await req('/api/shared-catalog/config');
      state.config = cfg;
      if ($('sc-cfg-enabled')) $('sc-cfg-enabled').checked = Boolean(cfg.enabled);
      if ($('sc-cfg-url')) $('sc-cfg-url').value = cfg.service_url || '';
      renderAdminConfigSource();
    } catch {}
  }

  let statusRequest = 0;
  function clearTeamView() {
    resetSearchView(false, qualityContextChangedMsg());
    setBanner('');
    state.error = '';
    state.quotaError = '';
    state.recoveredOps = [];
    state.overview = null;
    state.lists = [];
    state.connectors = [];
    if ($('sc-target-list-select')) $('sc-target-list-select').value = '';
    if ($('sc-new-list-input')) $('sc-new-list-input').value = '';
    renderRecoveryBanner();
    renderOverview();
    populateListDropdowns();
    populateConnectorDropdown();
    clearActivityAndCancelDialogs(qualityContextChangedMsg());
    clearListsAndAddListDialogs(qualityContextChangedMsg());
    clearReviewState(true);
  }

  function openFirebaseSignInDialog(initialMode = 'login') {
    const signIn = $('sc-sign-in');
    if (!signIn) return;
    $('sc-sign-in-server').textContent = state.status?.service_url || state.config?.service_url || '';
    $('sc-sign-in-server').hidden = !state.config?.has_custom_config;
    if (typeof signIn._setAuthMode === 'function') signIn._setAuthMode(initialMode);
    const googleWrap = $('sc-auth-google-wrap');
    if (googleWrap) googleWrap.hidden = !Boolean(state.status?.google_auth_available || state.config?.google_auth_available);
    const signupTab = $('sc-auth-tab-signup');
    if (signupTab) {
      const canSignup = state.status?.signup_available !== false && state.config?.signup_available !== false;
      signupTab.hidden = !canSignup;
    }
    signIn.showModal();
    $('sc-email')?.focus();
  }

  async function connectToLodegeCatalog() {
    if (typeof goTab === 'function' && !document.querySelector('#directory.active')) {
      goTab('directory');
    }
    chooseScope(true);
    if (!state.status) {
      await refreshStatusAndOverview();
    }
    const kind = getConnectionStateKind(state.status);
    if (kind === 'authenticated') return;
    if (kind === 'logout_incomplete') {
      setBanner(logoutIncompleteDesc(state.status), 'bad');
      return;
    }
    // Preserve an already configured Firebase server (official or test/custom) without overwriting it.
    if (state.status?.enabled && state.status?.auth_mode === 'firebase') {
      openFirebaseSignInDialog();
      return;
    }
    if (state.config?.has_custom_config) {
      goFix('settings', 'sc-settings-catalog-card');
      return;
    }
    try {
      const res = await req('/api/shared-catalog/config/official', postJson({}));
      await refreshStatusAndOverview();
      if (state.status?.enabled && (state.status?.auth_mode === 'firebase' || res?.auth_mode === 'firebase')) {
        openFirebaseSignInDialog();
      } else {
        setBanner(T('Profil officiel activé. Confirmez votre connexion avec votre compte invité.', 'Official profile enabled. Sign in with your invited account.'), '');
      }
    } catch (e) {
      const msg = e.data?.error === 'official_profile_not_packaged'
        ? T(
          'Le profil officiel du catalogue Lodége n’est pas encore activé dans cette version. Votre mode hors ligne local reste intact.',
          'The official Lodége catalog profile is not yet packaged in this build. Your offline local mode remains untouched.'
        )
        : (e.message || T('Impossible d’activer le profil officiel Lodége.', 'Unable to enable the official Lodége profile.'));
      setBanner(msg, 'warn');
      if ($('sc-cfg-status')) $('sc-cfg-status').textContent = msg;
    }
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
        const preservedKind = (st?.state_kind === 'logout_incomplete' || st?.state_kind === 'vault_unavailable')
          ? st.state_kind
          : (resp.status === 401 ? 'session_expired' : 'service_down');
        st = {...st, enabled: true, authenticated: false, state_kind: preservedKind};
      }
      const prevTeamId = activeSession().active_team_id || '';
      const prevUserId = activeSession().user_id || '';
      const prevAccount = activeSession().email || '';
      const prevAuth = Boolean(state.status?.authenticated);
      const prevEpoch = state.contextEpoch;
      if (current !== statusRequest) return;
      state.status = st;
      // Stay in the selected view even when offline.
      if (st.context_epoch != null) state.contextEpoch = st.context_epoch;
      if (prevTeamId !== (activeSession().active_team_id || '') || prevAuth !== Boolean(st.authenticated)
          || prevEpoch !== state.contextEpoch || prevAccount !== (activeSession().email || '')
          || prevUserId !== (activeSession().user_id || '')) {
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
    const options = `<option value="">${T('Choisir une liste existante…', 'Choose an existing list…')}</option>`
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

  function renderTrialResults(container, titleEl, selBar, pagBar) {
    if (selBar) selBar.hidden = true;
    if (pagBar) pagBar.hidden = true;
    if ($('sc-review-bar')) $('sc-review-bar').hidden = true;

    if (state.trialError) {
      const te = state.trialError;
      if (titleEl) titleEl.textContent = te.history ? T('Mes découvertes', 'My discoveries') : T('Recherche interrompue', 'Search interrupted');
      const exhausted = remainingDiscoveries() === 0;
      const showAccountCta = exhausted || [401, 403, 429].includes(Number(te.status));
      const showOfflineLocal = !te.status || Number(te.status) >= 500 || Number(te.status) === 404;
      container.innerHTML = `<div class="sc-empty-box sc-error-box"><strong>${esc(te.title || T('Recherche indisponible', 'Search unavailable'))}</strong>`
        + `<p>${esc(te.message || '')}</p>`
        + `<div class="sc-actions-group" style="justify-content:center;margin-top:10px">`
        + (exhausted && !te.history ? `<button type="button" class="btn btn-primary btn-sm" id="sc-show-history">${esc(T('Voir mes découvertes', 'View my discoveries'))}</button>` : '')
        + (showAccountCta ? `<button type="button" class="btn btn-primary btn-sm" id="sc-trial-err-account">${esc(T('Mon compte Lodége', 'Your Lodége account'))}</button>` : '')
        + (showOfflineLocal ? `<button type="button" class="btn btn-secondary btn-sm" id="sc-trial-err-local">${esc(T('Mes contacts', 'My contacts'))}</button>` : '')
        + `<button type="button" class="btn btn-ghost btn-sm" id="sc-trial-err-retry">${esc(T('Réessayer', 'Retry'))}</button></div></div>`;
      if ($('sc-show-history')) $('sc-show-history').onclick = () => goTab('contacts-discoveries');
      if ($('sc-trial-err-account')) $('sc-trial-err-account').onclick = () => connectToLodegeCatalog();
      if ($('sc-trial-err-local')) $('sc-trial-err-local').onclick = () => chooseScope(false);
      if ($('sc-trial-err-retry')) $('sc-trial-err-retry').onclick = () => runTrialSearch(!!state.trialError?.history);
      return;
    }

    const tr = state.trialResult;
    const items = Array.isArray(tr?.items) ? tr.items : [];
    const remaining = Number.isFinite(Number(tr?.remaining)) ? Math.max(0, Number(tr.remaining)) : 20;
    const exhausted = Boolean(tr?.account_required || remaining === 0);
    if (titleEl) {
      titleEl.textContent = tr?.history ? T(`Mes découvertes · ${items.length}`, `My discoveries · ${items.length}`) : items.length
        ? T(`Aperçu découverte · ${items.length} affichée${items.length > 1 ? 's' : ''}`, `Discovery preview · ${items.length} shown`)
        : T('Aperçu découverte', 'Discovery preview');
    }

    const bannerTitle = tr?.history ? T('Vos fiches déjà consultées', 'Previously viewed contacts') : exhausted
      ? T('Vous avez atteint les 20 fiches découvertes.', 'You have reached the 20 discovery cards.')
      : T(`Aperçu découverte · Il vous reste ${remaining} fiche${remaining > 1 ? 's' : ''} sur 20`, `Discovery preview · ${remaining} of 20 cards remaining`);
    const bannerSub = tr?.history
      ? T('Tous les postes et pays, sans utiliser de crédit. Seules les fiches encore disponibles sont affichées.', 'All roles and countries, at no extra credit. Only available contacts are shown.')
      : exhausted
      ? T('Retrouvez vos fiches gratuitement ou connectez-vous pour découvrir de nouveaux contacts.', 'Revisit your contacts for free or sign in to discover more.')
      : T('Consultation seule (aucun export, aucun envoi, aucune donnée privée).', 'Read-only preview (no export, no sending, no private data).');
    const bannerHtml = `<div class="sc-trial-banner${exhausted ? ' is-exhausted' : ''}" role="status" aria-live="polite">`
      + `<div class="sc-trial-banner-copy"><strong>${esc(bannerTitle)}</strong><span>${esc(bannerSub)}</span></div>`
      + (exhausted && !tr?.history ? `<button type="button" class="btn btn-primary btn-sm" id="sc-show-history">${esc(T('Voir mes découvertes', 'View my discoveries'))}</button>` : '')
      + `<button type="button" class="btn btn-secondary btn-sm" id="sc-trial-account-cta">${esc(T('Mon compte Lodége', 'Your Lodége account'))}</button>`
      + `</div>`;

    const cardsHtml = items.length
      ? `<div class="sc-trial-list">${items.map(card => {
          const ref = trialCardRef(card);
          const isChecked = state.selectedIds.has(ref);
          const emails = Array.isArray(card.shared_emails) ? card.shared_emails : [];
          const phones = Array.isArray(card.shared_phones) ? card.shared_phones : [];
          const linkedins = Array.isArray(card.shared_linkedin) ? card.shared_linkedin : [];
          const loc = [card.work_city, card.work_country ? countryName(card.work_country) : ''].filter(Boolean).join(', ');
          const metaParts = [card.company_name, card.company_domain, card.industry, loc].filter(Boolean);
          const coords = [
            ...emails.map(e => `<span>${esc(e)}</span>`),
            ...phones.map(p => `<span>${esc(p)}</span>`),
            ...linkedins.filter(u => isSafeHttpsUrl(u)).map(u => `<a href="${esc(u)}" target="_blank" rel="noopener noreferrer">LinkedIn ↗</a>`),
          ];
          const displayName = card.full_name || card.company_name || T('Contact professionnel', 'Business contact');
          return `<article class="sc-trial-card${isChecked ? ' is-selected' : ''}" data-no-i18n data-trial-ref="${esc(ref)}">`
            + `<div class="sc-trial-card-chk-wrap"><input type="checkbox" class="sc-trial-card-chk" data-trial-ref="${esc(ref)}" ${isChecked ? 'checked' : ''} aria-label="${esc(T('Sélectionner', 'Select'))} ${esc(displayName)}"></div>`
            + `<div class="sc-trial-card-body">`
            + `<div class="sc-trial-card-head"><strong>${esc(displayName)}</strong>`
            + `<span class="sc-trial-card-role">${esc(card.title || '')}</span></div>`
            + (metaParts.length ? `<div class="sc-trial-card-meta">${metaParts.map(m => `<span>${esc(m)}</span>`).join('')}</div>` : '')
            + (coords.length ? `<div class="sc-trial-card-coords">${coords.join('')}</div>` : `<div class="sc-trial-card-meta"><span>${esc(T('Aucune coordonnée publique partagée sur cette fiche.', 'No shared public contact details on this card.'))}</span></div>`)
            + `</div></article>`;
        }).join('')}</div>`
      : `<div class="sc-empty-box"><strong>${exhausted ? esc(T('Quota découverte atteint (20 fiches)', 'Discovery quota reached (20 cards)')) : esc(T('Aucun résultat pour ces critères', 'No results for these criteria'))}</strong>`
        + `<p>${exhausted ? esc(T('Créez votre compte ou connectez-vous pour continuer vos recherches.', 'Create your account or sign in to continue searching.')) : esc(T('Modifiez vos critères (poste, pays, ville ou secteur) et réessayez.', 'Adjust your criteria (role, country, city or industry) and retry.'))}</p>`
        + `<div class="sc-actions-group" style="justify-content:center;margin-top:10px">`
        + `<button type="button" class="btn btn-secondary btn-sm" id="sc-trial-adjust">${esc(T('Modifier les filtres', 'Modify filters'))}</button>`
        + `</div></div>`;

    container.innerHTML = bannerHtml + (items.length ? cardsHtml : tr?.history
      ? '<p>' + esc(T('Aucune fiche disponible dans votre historique.', 'No available contacts in your history.')) + '</p>'
      : exhausted ? '' : cardsHtml);
    if ($('sc-show-history')) $('sc-show-history').onclick = () => goTab('contacts-discoveries');
    container.querySelectorAll('.sc-trial-card-chk').forEach(chk => {
      chk.onchange = () => {
        const ref = chk.dataset.trialRef;
        if (!ref) return;
        if (chk.checked) state.selectedIds.add(ref);
        else state.selectedIds.delete(ref);
        chk.closest('.sc-trial-card')?.classList.toggle('is-selected', chk.checked);
        updateSelectionBar();
      };
    });
    if ($('sc-trial-account-cta')) $('sc-trial-account-cta').onclick = () => connectToLodegeCatalog();

    if ($('sc-trial-adjust')) $('sc-trial-adjust').onclick = () => $('sc-f-role')?.focus();
    updateSelectionBar();
  }

  async function runTrialSearch(history = false) {
    if (state.loading || state.status?.authenticated) return;
    if (!history && !hasEffectiveCriteria()) {
      setBanner(T('Saisissez au moins un critère de recherche effectif.', 'Enter at least one effective search criterion.'), 'warn');
      return;
    }
    const raw = currentCriteria();
    const body = {};
    for (const key of ['role', 'country', 'city', 'industry', 'query']) {
      const val = typeof raw[key] === 'string' ? raw[key].trim() : '';
      if (!val) continue;
      if (key === 'country' && !/^[A-Za-z]{2}$/.test(val)) continue;
      body[key] = key === 'country' ? val.toUpperCase() : val;
    }
    if (!history && !Object.keys(body).length) {
      setBanner(T('Choisissez au moins un critère effectif (poste, pays ISO2, ville, secteur ou entreprise).', 'Choose at least one effective criterion (role, ISO2 country, city, industry or company).'), 'warn');
      return;
    }
    state.loading = true;
    state.trialError = null;
    state.trialMode = true;
    state.selectedIds.clear();
    setBanner('');
    renderChips();
    renderResults();
    try {
      const resp = await req('/api/shared-catalog/trial/search', postJson(history ? {history:true} : body));
      if (state.status?.authenticated || (currentTab === 'contacts-discoveries') !== history) return;
      state.trialResult = {
        history,
        items: Array.isArray(resp.items) ? resp.items : [],
        remaining: Number(resp.remaining ?? 0),
        account_required: Boolean(resp.account_required),
        trial_limit: Number(resp.trial_limit || 20),
      };
      state.trialError = null;
      if (state.status) state.status.trial_remaining = state.trialResult.remaining;
      renderConnectionBar();
      if (!state.status?.enabled) {
        refreshStatusAndOverview().catch(() => {});
      }
      return resp;
    } catch (e) {
      const status = Number(e.status || 0);
      const titles = {
        401: T('Session découverte expirée', 'Discovery session expired'),
        403: T('Accès refusé', 'Access denied'),
        404: T('Recherche découverte indisponible', 'Discovery search unavailable'),
        429: T('Limite temporaire atteinte', 'Temporary limit reached'),
        503: T('Catalogue Lodége inaccessible', 'Lodége catalog unreachable'),
      };
      const connectionTitle = {
        trial_timeout: T('Délai de réponse dépassé', 'Response timed out'),
        trial_connection_error: T('Connexion à Lodége interrompue', 'Connection to Lodége interrupted'),
      }[e.data?.error];
      state.trialError = {
        history,
        status,
        title: connectionTitle || titles[status] || T('Recherche indisponible', 'Search unavailable'),
        message: e.message || T('Impossible de joindre le catalogue. Vos contacts privés restent utilisables hors ligne.', 'Unable to reach the catalog. Your private contacts stay available offline.'),
      };
    } finally {
      state.loading = false;
      renderChips();
      renderResults();
      if (!history && currentTab === 'contacts-discoveries') runTrialSearch(true);
    }
  }

  let savedRunSerial = 0;
  async function runSearch(page = 1, isPagination = false, refreshOnly = false, confirmPaid = false) {
    savedRunSerial++;
    if ($('sc-saved-search-diff')) $('sc-saved-search-diff').hidden = true;
    if (!state.status?.authenticated) {
      return runTrialSearch();
    }
    if (!activeSession().active_team_id) {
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
    const teamAtStart = activeSession().active_team_id || '';
    const userAtStart = activeSession().user_id || '';
    if (!refreshOnly) {
      state.loading = true;
      state.error = '';
      state.quotaError = '';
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
        if (serial !== state.searchSerial || epochAtStart !== state.contextEpoch
            || teamAtStart !== (activeSession().active_team_id || '')
            || userAtStart !== (activeSession().user_id || '')) return;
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

      if (serial !== state.searchSerial || epochAtStart !== state.contextEpoch
          || teamAtStart !== (activeSession().active_team_id || '')
          || userAtStart !== (activeSession().user_id || '')
          || result?.discarded || result?.stale) {
        return; // Discard late response after filter/profile/team change!
      }
      state.hasSearched = true;
      state.searchResult = result;
      state.selectedIds.clear();
      return result;
    } catch (e) {
      if (serial !== state.searchSerial || epochAtStart !== state.contextEpoch
          || teamAtStart !== (activeSession().active_team_id || '')
          || userAtStart !== (activeSession().user_id || '')) return;
      if (e.status === 409 && e.data?.error === 'paid_confirmation_required') {
        state.loading = false;
        renderChips();
        renderResults();
        requestPaidConfirmation(e.data, () => runSearch(page, isPagination, refreshOnly, true));
        return;
      }
      if (e.status === 429 || e.data?.error === 'quota_exceeded') {
        state.quotaError = e.message || T('Limite de consultation atteinte. Patientez avant de réessayer.', 'Consultation limit reached. Wait before retrying.');
        setBanner(state.quotaError, 'warn');
        return;
      }
      if (!refreshOnly) {
        state.error = e.message || T('Erreur lors de la recherche.', 'Error while searching.');
        setBanner(state.error, 'bad');
      }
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
      + `<div class="sc-proof-meta">${esc(T('Statut : proposition non envoyée. Une proposition seule ne clôt pas un conflit tant qu’elle n’est pas acceptée puis relue côté serveur.', 'Status: proposal not yet sent. A proposal alone does not close a conflict until accepted and re-read from the server.'))}</div>`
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
          ? T('Configurez la connexion à Lodége pour importer un fichier.', 'Configure your connection to Lodége to import a file.')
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
        openImportOptions();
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
    const picker = $('import-picker');
    picker.accept = '.csv,.xlsx,.txt,.tsv,text/csv,text/plain,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet';
    picker.value = '';
    picker.click();
  }
  function communityContext() {
    const s = activeSession();
    if (!state.status?.authenticated || !s.active_team_id || !s.user_id) {
      return {teamId: '', userId: '', epoch: state.contextEpoch || 0, mode: 'visitor'};
    }
    return {teamId: s.active_team_id, userId: s.user_id, epoch: state.contextEpoch, mode: 'member'};
  }
  function startFileImport(files) {
    if (!files?.length) return;
    chooseScope(false);
    localDirectory.openImport(files, communityContext);
  }
  function openImportOptions() {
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
      <tbody>${state.wizBatches.map((b, idx) => {
        const c = b.counters || {};
        const st = formatOperationStatus({ kind: 'import', status: b.status });
        const cancelled = st.key === 'cancelled';
        return `<tr>
          <td>${esc(fmtDateTime(b.created_at))}</td>
          <td data-no-i18n><b>${esc(b.file_name)}</b><span class="sc-cell-sub">${esc(b.list_name || T('Sans liste', 'No list'))}</span></td>
          <td>${esc((b.file_format || '').toUpperCase())} · ${esc(sourceLabelFr(b.source_code))}</td>
          <td>${esc(T('Créés', 'Created'))} : ${fmtOptNum(c.created)} · ${esc(T('Complétés', 'Enriched'))} : ${fmtOptNum(c.enriched)} · ${esc(T('Doublons', 'Duplicates'))} : ${fmtOptNum(c.duplicates)} · ${esc(T('Erreurs', 'Errors'))} : ${fmtOptNum(c.errors)}</td>
          <td><span class="sc-badge ${esc(st.tone)}">${esc(st.label)}</span></td>
          <td>${cancelled ? '—' : `<button type="button" class="btn btn-ghost btn-sm" data-cancel-batch="${idx}">${esc(T('Annuler ce lot', 'Cancel batch'))}</button>`}</td>
        </tr>`;
      }).join('')}</tbody>
    </table></div>`;
    box.querySelectorAll('[data-cancel-batch]').forEach(btn => {
      btn.onclick = () => {
        const session = importSession;
        if (!sameDestination(session)) return setWizardError(changedDestination(), 'bad');
        const batch = state.wizBatches[Number(btn.dataset.cancelBatch)];
        if (batch && batch.batch_id) {
          openCancelBatchDialog(batch, 'wizard', btn);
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
      state.wizCommittedContacts = Array.isArray(body.rows) ? body.rows : buildSelectedRowsPayload();
      state.wizCommittedListName = state.wizListName || state.wizFileName || '';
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

    const prepBtn = $('sc-wiz-prepare-campaign');
    const campStatus = $('sc-wiz-campaign-status');
    if (prepBtn) {
      prepBtn.disabled = false;
      if (campStatus) { campStatus.hidden = true; campStatus.textContent = ''; }
      prepBtn.onclick = async () => {
        const rawRows = Array.isArray(state.wizCommittedContacts) ? state.wizCommittedContacts : [];
        const contacts = rawRows
          .map(r => ({
            email: String(r.email || '').trim(),
            full_name: String(r.full_name || '').trim(),
            company: String(r.company_name || r.company || '').trim(),
            title: String(r.title || '').trim(),
          }))
          .filter(c => c.email && c.email.includes('@'));
        if (!contacts.length) {
          if (campStatus) {
            campStatus.textContent = T('Aucun contact avec e-mail professionnel exploitable dans cet import.', 'No contact with a usable work email in this import.');
            campStatus.hidden = false;
          }
          return;
        }
        prepBtn.disabled = true;
        try {
          const listLabel = state.wizCommittedListName || state.wizListName || state.wizFileName || T('Campagne importée', 'Imported campaign');
          const draft = await req('/api/campaigns/draft-from-import', postJson({
            name: listLabel,
            list_name: listLabel,
            source_scope: 'team',
            contacts,
          }));
          $('sc-import-wizard')?.close();
          if (window.sellbirdCampaignWorkbench?.openDraft) {
            await window.sellbirdCampaignWorkbench.openDraft(draft.campaign_id);
          } else if (typeof goTab === 'function') {
            goTab('campaigns');
          }
          if (typeof showToast === 'function') {
            showToast(T(
              `Brouillon créé (${draft.recipient_count} contact(s), aucun envoi automatique).`,
              `Draft created (${draft.recipient_count} contact(s), no automatic sending).`
            ), 'success');
          }
        } catch (err) {
          if (campStatus) {
            campStatus.textContent = err.message || T('Impossible de créer le brouillon de campagne.', 'Unable to create draft campaign.');
            campStatus.hidden = false;
          }
          prepBtn.disabled = false;
        }
      };
    }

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
    // Clear stale hidden selections on filter change (zero hidden recipients)
    ['sc-f-country', 'sc-f-city', 'sc-f-industry', 'sc-f-query'].forEach(id => {
      const el = $(id);
      if (el) el.addEventListener(el.tagName === 'SELECT' ? 'change' : 'input', () => {
        state.selectedIds.clear();
        state.trialResult = null;
        state.trialError = null;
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
      form.onsubmit = ev => {
        ev.preventDefault();
        if (state.loading) return;
        runSearch(1, false);
        if (ev.submitter === $('sc-search-bottom')) {
          const head = $('sc-results-head');
          const bounds = head.getBoundingClientRect();
          if (bounds.top < 0 || bounds.bottom > window.innerHeight / 2) {
            head.scrollIntoView({block: 'start'});
          }
        }
      };
      form.onreset = () => {
        for (const key of Object.keys(pinned)) pinned[key] = [];
        state.selectedIds.clear();
        state.trialResult = null;
        state.trialError = null;
        queueMicrotask(() => { resetSearchView(true); renderChips(); updateSourceHint(); });
      };
    }

    // Pagination
    if ($('sc-prev-page')) $('sc-prev-page').onclick = () => runSearch((state.searchResult?.page || 2) - 1, true);
    if ($('sc-next-page')) $('sc-next-page').onclick = () => runSearch((state.searchResult?.page || 1) + 1, true);

    // Login / Team Switch / Logout / Refresh
    if ($('sc-connect-lodege-btn')) {
      $('sc-connect-lodege-btn').onclick = () => connectToLodegeCatalog();
    }
    const signIn = $('sc-sign-in');
    if (signIn) {
      const form = $('sc-sign-in-form'), error = $('sc-sign-in-error');
      const submit = $('sc-sign-in-submit'), cancel = $('sc-sign-in-cancel');
      const password = $('sc-password'), email = $('sc-email');
      const pwToggle = $('sc-password-toggle');
      const tabLogin = $('sc-auth-tab-login'), tabSignup = $('sc-auth-tab-signup');
      const tabsWrap = $('sc-auth-tabs'), modeHint = $('sc-auth-mode-hint');
      const googleWrap = $('sc-auth-google-wrap'), googleBtn = $('sc-google-login-btn');
      const verifyPanel = $('sc-auth-verify-panel'), verifyText = $('sc-auth-verify-text');
      const verifyErr = $('sc-auth-verify-error'), verifyStatus = $('sc-auth-verify-status');
      const verifyBtn = $('sc-auth-verify-btn'), resendBtn = $('sc-auth-resend-btn'), verifyBack = $('sc-auth-verify-back');
      let authMode = 'login'; // login | signup | verify
      let pendingVerifyEmail = '';
      let resendTimer = null;
      let resendLeft = 0;
      let pwHideTimer = null;
      const stopResendTimer = () => {
        if (resendTimer) { clearInterval(resendTimer); resendTimer = null; }
        resendLeft = 0;
        if (resendBtn) { resendBtn.disabled = false; resendBtn.textContent = T('Renvoyer l’e-mail', 'Resend email'); }
      };
      const startResendCooldown = secs => {
        stopResendTimer();
        resendLeft = Math.max(1, Number(secs || 60));
        if (resendBtn) {
          resendBtn.disabled = true;
          resendBtn.textContent = T(`Renvoyer (${resendLeft} s)`, `Resend (${resendLeft} s)`);
        }
        resendTimer = setInterval(() => {
          resendLeft -= 1;
          if (resendLeft <= 0) {
            stopResendTimer();
          } else if (resendBtn) {
            resendBtn.textContent = T(`Renvoyer (${resendLeft} s)`, `Resend (${resendLeft} s)`);
          }
        }, 1000);
      };
      const setAuthMode = mode => {
        authMode = mode;
        const isVerify = mode === 'verify';
        if (tabsWrap) tabsWrap.hidden = isVerify;
        form.hidden = isVerify;
        if (verifyPanel) verifyPanel.hidden = !isVerify;
        if (googleWrap) {
          const googleOn = Boolean(state.status?.google_auth_available || state.config?.google_auth_available);
          googleWrap.hidden = isVerify || !googleOn;
        }
        if (tabLogin) tabLogin.setAttribute('aria-selected', String(mode === 'login'));
        if (tabSignup) tabSignup.setAttribute('aria-selected', String(mode === 'signup'));
        if (modeHint) {
          modeHint.textContent = mode === 'signup'
            ? T('Créez votre compte Lodége (mot de passe de 8 caractères minimum). Un lien de confirmation vous sera envoyé.', 'Create your Lodége account (at least 8 characters). A verification link will be sent.')
            : T('Utilisez l’adresse e-mail de votre compte existant.', 'Sign in with your existing account.');
        }
        submit.textContent = mode === 'signup' ? T('Créer mon compte', 'Create account') : T('Se connecter', 'Sign in');
        error.hidden = true;
        error.textContent = '';
        if (verifyErr) { verifyErr.hidden = true; verifyErr.textContent = ''; }
        if (verifyStatus) { verifyStatus.hidden = true; verifyStatus.textContent = ''; }
      };
      signIn._setAuthMode = setAuthMode;
      if (tabLogin) tabLogin.onclick = () => { setAuthMode('login'); email.focus(); };
      if (tabSignup) tabSignup.onclick = () => { setAuthMode('signup'); email.focus(); };
      if (verifyBack) verifyBack.onclick = () => { stopResendTimer(); setAuthMode('login'); };

      const resetPasswordVisibility = () => {
        if (pwHideTimer) { clearTimeout(pwHideTimer); pwHideTimer = null; }
        password.type = 'password';
        if (pwToggle) {
          pwToggle.setAttribute('aria-pressed', 'false');
          pwToggle.textContent = T('Afficher', 'Show');
        }
      };
      if (pwToggle) {
        pwToggle.onclick = () => {
          const showing = password.type === 'text';
          if (showing) {
            resetPasswordVisibility();
          } else {
            password.type = 'text';
            pwToggle.setAttribute('aria-pressed', 'true');
            pwToggle.textContent = T('Masquer', 'Hide');
            pwHideTimer = setTimeout(resetPasswordVisibility, 15000);
          }
          password.focus({preventScroll: true});
        };
      }
      signIn.oncancel = event => { if (submit.disabled) event.preventDefault(); };
      signIn.onclose = () => {
        resetPasswordVisibility();
        stopResendTimer();
        password.value = '';
        form.reset();
        setAuthMode('login');
        showAuthContextNote('');
        error.hidden = true;
        error.textContent = '';
        // If user cancelled before completing auth, discard server handoff while keeping UI selection intact.
        if (!state.status?.authenticated && state.pendingHandoff?.handoff_id && !state._consumingHandoff) {
          const hid = state.pendingHandoff.handoff_id;
          state.pendingHandoff = null;
          req(`/api/shared-catalog/selection/${encodeURIComponent(hid)}`, {method: 'DELETE'}).catch(() => {});
        }
      };
      cancel.onclick = () => signIn.close();

      if (googleBtn) {
        googleBtn.onclick = async () => {
          googleBtn.disabled = true;
          error.hidden = true;
          try {
            await req('/api/shared-catalog/login/google/start', postJson({open_browser: true}));
            setBanner(T('Navigateur système ouvert pour Continuer avec Google. Terminez la validation puis revenez ici.', 'System browser opened for Continue with Google. Complete verification then return here.'), '');
            clearInterval(state.loginPollTimer);
            let attempts = 0;
            state.loginPollTimer = setInterval(async () => {
              attempts++;
              await refreshStatusAndOverview();
              if (state.status?.authenticated) {
                clearInterval(state.loginPollTimer);
                state.hadAuthenticatedSession = true;
                state._consumingHandoff = true;
                if (signIn.open) signIn.close();
                const resumed = await resumePendingHandoffAfterAuth();
                state._consumingHandoff = false;
                state.trialResult = null;
                state.trialError = null;
                state.trialMode = false;
                if (!resumed) setBanner(T('Connexion Google réussie.', 'Signed in with Google.'), 'good');
                renderChips();
                renderResults();
              } else if (attempts > 90) {
                clearInterval(state.loginPollTimer);
              }
            }, 2000);
          } catch (err) {
            error.textContent = err.message || T('Connexion Google indisponible.', 'Google sign-in unavailable.');
            error.hidden = false;
          } finally {
            googleBtn.disabled = false;
          }
        };
      }

      if (resendBtn) {
        resendBtn.onclick = async () => {
          if (resendBtn.disabled || !pendingVerifyEmail) return;
          if (verifyErr) verifyErr.hidden = true;
          if (verifyStatus) verifyStatus.hidden = true;
          try {
            const r = await req('/api/shared-catalog/account/resend-verification', postJson({
              email: pendingVerifyEmail,
              service_url: $('sc-sign-in-server').textContent,
            }));
            if (verifyStatus) {
              verifyStatus.textContent = T('Un nouvel e-mail de confirmation a été envoyé.', 'A new verification email has been sent.');
              verifyStatus.hidden = false;
            }
            startResendCooldown(r.cooldown_seconds || 60);
          } catch (err) {
            if (verifyErr) {
              verifyErr.textContent = err.message || T('Impossible de renvoyer l’e-mail.', 'Could not resend email.');
              verifyErr.hidden = false;
            }
          }
        };
      }

      if (verifyBtn) {
        verifyBtn.onclick = async () => {
          if (!pendingVerifyEmail) return;
          verifyBtn.disabled = true;
          if (verifyErr) verifyErr.hidden = true;
          try {
            await req('/api/shared-catalog/account/verify-and-connect', postJson({
              email: pendingVerifyEmail,
              service_url: $('sc-sign-in-server').textContent,
            }));
            stopResendTimer();
            state._consumingHandoff = true;
            signIn.close();
            await refreshStatusAndOverview();
            if (state.status?.authenticated) {
              state.hadAuthenticatedSession = true;
              const resumed = await resumePendingHandoffAfterAuth();
              state._consumingHandoff = false;
              state.trialResult = null;
              state.trialError = null;
              state.trialMode = false;
              if (!resumed) {
                setBanner(T('Compte vérifié et connecté. Vos filtres ont été conservés.', 'Account verified and connected. Your filters were preserved.'), 'good');
              }
              renderChips();
              renderResults();
              $('sc-logout-btn')?.focus();
            } else {
              state._consumingHandoff = false;
            }
          } catch (err) {
            if (verifyErr) {
              verifyErr.textContent = err.message || T('Votre adresse e-mail n’est pas encore vérifiée.', 'Your email address is not verified yet.');
              verifyErr.hidden = false;
            }
          } finally {
            verifyBtn.disabled = false;
          }
        };
      }

      form.onsubmit = async event => {
        event.preventDefault();
        if (submit.disabled) return;
        resetPasswordVisibility();
        submit.disabled = cancel.disabled = true;
        if (pwToggle) pwToggle.disabled = true;
        email.readOnly = password.readOnly = true;
        const isSignup = authMode === 'signup';
        submit.textContent = isSignup ? T('Création…', 'Creating…') : T('Connexion…', 'Signing in…');
        error.hidden = true;
        try {
          const payload = {email: email.value, password: password.value, service_url: $('sc-sign-in-server').textContent};
          password.value = '';
          if (isSignup) {
            const res = await req('/api/shared-catalog/account/signup', postJson(payload));
            pendingVerifyEmail = res.email || email.value.trim();
            if (verifyText) {
              verifyText.textContent = res.delivery_confirmed === false ? T(
                'Compte créé. Vérifiez votre boîte de réception. Si aucun lien ne vous parvient, utilisez « Renvoyer l’e-mail » après le délai indiqué.',
                'Account created. Check your inbox. If no link arrives, use “Resend email” after the countdown.'
              ) : T(
                `Un lien de vérification a été envoyé à ${pendingVerifyEmail}. Cliquez dessus puis validez ci-dessous.`,
                `A verification link has been sent to ${pendingVerifyEmail}. Click it, then confirm below.`
              );
            }
            setAuthMode('verify');
            startResendCooldown(res.cooldown_seconds || 60);
            verifyBtn?.focus();
            return;
          }
          await req('/api/shared-catalog/login/firebase', postJson(payload));
          state._consumingHandoff = true;
          signIn.close();
          await refreshStatusAndOverview();
          if (state.status?.authenticated) {
            state.hadAuthenticatedSession = true;
            const resumed = await resumePendingHandoffAfterAuth();
            state._consumingHandoff = false;
            state.trialResult = null;
            state.trialError = null;
            state.trialMode = false;
            if (!resumed) {
              setBanner(T('Connexion réussie au catalogue partagé.', 'Signed in to the shared catalog.'), 'good');
            }
            renderChips();
            renderResults();
            $('sc-logout-btn')?.focus();
          } else {
            state._consumingHandoff = false;
          }
        } catch (err) {
          const messages = {
            invalid_credentials: T('Vérifiez votre adresse e-mail et votre mot de passe, ou si votre compte est activé.', 'Check your email address and password, or whether your account is enabled.'),
            email_exists: T('Un compte existe déjà avec cette adresse. Utilisez « Se connecter ».', 'An account already exists with this email. Use Sign in.'),
            weak_password: T('Le mot de passe doit contenir au moins 8 caractères.', 'Password must be at least 8 characters long.'),
            signup_disabled: T('La création de compte par e-mail n’est pas encore activée sur ce serveur.', 'Email account creation is not yet enabled on this server.'),
            invitation_required: T('Aucune invitation active n’est associée à ce compte pour ce catalogue. Demandez une invitation à votre administrateur.', 'No active invitation is associated with this account for this catalog. Ask your administrator for an invitation.'),
            email_not_verified: T('Votre adresse e-mail n’est pas encore vérifiée. Validez le lien reçu puis réessayez.', 'Your email address is not verified yet. Confirm the verification link and try again.'),
            catalog_access_denied: T('Accès refusé pour ce compte. Vérifiez votre invitation auprès de votre administrateur.', 'Access denied for this account. Check your invitation with your administrator.'),
            login_throttled: T('Limite atteinte. Patientez quelques minutes avant de réessayer.', 'Limit reached. Wait a few minutes before trying again.'),
            quota_exceeded: T('Limite atteinte. Patientez quelques minutes avant de réessayer.', 'Limit reached. Wait a few minutes before trying again.'),
            unauthorized: T('Session expirée ou jeton refusé par le serveur. Reconnectez-vous.', 'Session expired or token rejected by the server. Please sign in again.'),
            service_down: T('Serveur catalogue inaccessible pour le moment. Vos contacts privés sur ce PC restent utilisables hors ligne.', 'Catalog server is currently unreachable. Your private contacts on this PC remain usable offline.'),
            login_unavailable: T('Serveur catalogue inaccessible pour le moment. Vos contacts privés sur ce PC restent utilisables hors ligne.', 'Catalog server is currently unreachable. Your private contacts on this PC remain usable offline.'),
            vault_unavailable: T('Le coffre Windows est temporairement inaccessible.', 'Windows credential storage is temporarily unavailable.'),
            server_changed: T('La configuration du serveur a changé. Rouvrez le catalogue avant de vous connecter.', 'Server configuration changed. Reopen the catalog before signing in.'),
          };
          error.textContent = messages[err.data?.error] || T('Connexion impossible pour le moment. Réessayez plus tard.', 'Unable to sign in right now. Please try again later.');
          error.hidden = false;
        } finally {
          email.readOnly = password.readOnly = false;
          submit.disabled = cancel.disabled = false;
          if (pwToggle) pwToggle.disabled = false;
          submit.textContent = authMode === 'signup' ? T('Créer mon compte', 'Create account') : T('Se connecter', 'Sign in');
          if (signIn.open && authMode !== 'verify') password.focus();
        }
      };
    }
    if ($('sc-login-btn')) {
      $('sc-login-btn').onclick = async () => {
        if (state.status?.auth_mode === 'firebase') {
          openFirebaseSignInDialog();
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
          invalidateManualEntry();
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
          await applyLogoutOrCleanup('/api/shared-catalog/logout');
        } catch (e) {
          setBanner(e.message, 'bad');
        }
      };
    }

    if ($('sc-cleanup-btn')) {
      $('sc-cleanup-btn').onclick = () => runPendingCleanup();
    }

    if ($('sc-refresh-btn')) $('sc-refresh-btn').onclick = () => refreshStatusAndOverview();
    if ($('sc-conflicts-btn')) $('sc-conflicts-btn').onclick = () => openConflictsDialog();

    // Unified sticky selection bar actions (Mission 17)
    if ($('sc-select-all-visible')) {
      $('sc-select-all-visible').onchange = () => {
        const chk = $('sc-select-all-visible');
        const visItems = isTrialSelectionView() ? state.trialResult.items : getVisibleResultItems().visibleItems;
        visItems.forEach(it => {
          const key = cardSelectionKey(it);
          if (chk.checked) state.selectedIds.add(key);
          else state.selectedIds.delete(key);
        });
        renderResults();
      };
    }
    if ($('sc-clear-selection-btn')) {
      $('sc-clear-selection-btn').onclick = () => {
        state.selectedIds.clear();
        renderResults();
      };
    }
    if ($('sc-create-campaign-btn')) {
      $('sc-create-campaign-btn').onclick = () => handleSelectionAction('create_campaign');
    }

    // Save visible selected cards to CRM (preserving provenance; never extends to hidden filtered rows)
    const runSaveToCrm = async () => {
      if (!state.status?.authenticated || !activeSession().active_team_id) {
        await handleSelectionAction('save_to_crm');
        return;
      }
      const items = getVisibleSelectedCards();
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
    if ($('sc-add-crm-btn')) {
      $('sc-add-crm-btn').onclick = runSaveToCrm;
      $('sc-add-crm-btn').addEventListener('sc-run-crm', runSaveToCrm);
    }

    // Add visible selected cards to a team list via explicit recap dialog (Gemini 10)
    if ($('sc-add-list-btn')) {
      $('sc-add-list-btn').onclick = () => {
        if (!state.status?.authenticated || !activeSession().active_team_id) {
          handleSelectionAction('add_to_list');
          return;
        }
        openAddListDialog();
      };
    }

    // Manual Entry Dialog (21A: prepare-first idempotence, retry without duplicate,
    // strict HQ vs work/establishment separation, is_human_override: false, company-only industry)
    let manualBusy = false;
    let manualSerial = 0;
    let manualPending = null; // In-memory only: never persisted to localStorage/sessionStorage
    function invalidateManualEntry() {
      ++manualSerial;
      manualPending = null;
      if (manualBusy) {
        manualBusy = false;
        const sb = $('sc-manual-submit') || $('sc-manual-form')?.querySelector('button[type="submit"]');
        if (sb) sb.disabled = false;
        if ($('sc-manual-retry-btn')) $('sc-manual-retry-btn').disabled = false;
        if ($('sc-manual-discard-btn')) $('sc-manual-discard-btn').disabled = false;
      }
      const box = $('sc-manual-recovery');
      if (box) box.hidden = true;
      if ($('sc-manual-dialog')?.open && $('sc-manual-error')) {
        $('sc-manual-error').textContent = T(
          'L’équipe active a changé. Aucun envoi n’a été effectué.',
          'The active team changed. Nothing was sent.'
        );
      }
    }

    const captureManualOwner = () => {
      const sess = activeSession();
      const userId = String(sess.user_id || sess.email || '');
      const teamId = String(sess.active_team_id || '');
      const sel = $('sc-team-select');
      const selectedTeamId = (sel && !sel.hidden && sel.value) ? String(sel.value) : teamId;
      const serviceUrl = String(state.status?.service_url || '');
      return {userId, teamId, selectedTeamId, serviceUrl, authenticated: getConnectionStateKind(state.status) === 'authenticated'};
    };
    const sameManualOwner = (a, b) => Boolean(
      a && b && a.authenticated && b.authenticated
      && a.teamId && b.teamId && a.teamId === b.teamId
      && a.selectedTeamId === b.selectedTeamId
      && a.userId === b.userId && a.serviceUrl === b.serviceUrl
    );
    const setManualBusy = (busy) => {
      manualBusy = busy;
      const submitBtn = $('sc-manual-submit') || $('sc-manual-form')?.querySelector('button[type="submit"]');
      if (submitBtn) submitBtn.disabled = busy;
      if ($('sc-manual-retry-btn')) $('sc-manual-retry-btn').disabled = busy;
      if ($('sc-manual-discard-btn')) $('sc-manual-discard-btn').disabled = busy;
    };
    const renderManualRecovery = () => {
      const box = $('sc-manual-recovery');
      const msg = $('sc-manual-recovery-msg');
      if (!box || !msg) return;
      const owner = captureManualOwner();
      if (manualPending && manualPending.state === 'uncertain' && sameManualOwner(manualPending.owner, owner)) {
        msg.textContent = T(
          'La réponse du serveur a été interrompue : la création peut déjà être enregistrée. Réessayez la même opération (même clé, aucun doublon) ou recommencez une nouvelle fiche.',
          'The server response was interrupted: the entry may already be saved. Retry the same operation (same key, no duplicate) or start a new entry.'
        );
        box.hidden = false;
      } else {
        box.hidden = true;
        msg.textContent = '';
      }
    };
    const clearManualInvalid = () => {
      $('sc-manual-form')?.querySelectorAll('.sc-field.is-invalid').forEach(f => f.classList.remove('is-invalid'));
      $('sc-manual-form')?.querySelectorAll('[aria-invalid="true"]').forEach(el => el.removeAttribute('aria-invalid'));
    };
    const flagManualInvalid = (input, msg) => {
      if ($('sc-manual-error')) $('sc-manual-error').textContent = msg;
      const field = input?.closest('.sc-field');
      if (field) field.classList.add('is-invalid');
      if (input) {
        input.setAttribute('aria-invalid', 'true');
        const body = $('sc-manual-form');
        if (body && field) {
          const bodyRect = body.getBoundingClientRect();
          const fieldRect = field.getBoundingClientRect();
          const targetTop = body.scrollTop + (fieldRect.top - bodyRect.top) - 16;
          body.scrollTop = Math.max(0, targetTop);
        }
        input.focus({preventScroll: true});
      }
    };
    const buildManualPayloadCore = (form) => {
      const fd = Object.fromEntries(new FormData(form));
      const companyName = (fd.company_name || '').trim();
      if (!companyName) {
        flagManualInvalid(
          form.elements.namedItem('company_name'),
          T('Le nom de l’entreprise est obligatoire.', 'Company name is required.')
        );
        return null;
      }
      const hqRaw = (fd.hq_country || '').trim().toUpperCase();
      if (hqRaw && !/^[A-Z]{2}$/.test(hqRaw)) {
        flagManualInvalid(
          form.elements.namedItem('hq_country'),
          T('Le pays du siège doit être un code ISO2 à 2 lettres (ex. FR, MA).', 'HQ country must be a 2-letter ISO2 code (e.g. FR, MA).')
        );
        return null;
      }
      const workRaw = (fd.work_country || '').trim().toUpperCase();
      if (workRaw && !/^[A-Z]{2}$/.test(workRaw)) {
        flagManualInvalid(
          form.elements.namedItem('work_country'),
          T('Le pays de travail doit être un code ISO2 à 2 lettres (ex. MA, FR).', 'Work country must be a 2-letter ISO2 code (e.g. MA, FR).')
        );
        return null;
      }
      const workCity = (fd.work_city || '').trim() || null;
      if (workCity && !workRaw) {
        flagManualInvalid(
          form.elements.namedItem('work_country'),
          T('Indiquez le pays de travail (ISO2) pour la ville saisie.', 'Enter the work country (ISO2) for the provided city.')
        );
        return null;
      }
      const emailVal = (fd.email || '').trim();
      if (emailVal && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(emailVal)) {
        flagManualInvalid(
          form.elements.namedItem('email'),
          T('L’adresse e-mail professionnelle semble invalide.', 'Work email address looks invalid.')
        );
        return null;
      }
      const hqCountry = hqRaw || null;
      const workCountry = workRaw || null;
      const companyIndustry = (fd.industry || '').trim() || null;
      const cps = [];
      if (emailVal) cps.push({kind: 'email', value: emailVal, private_only: false});
      if ((fd.phone || '').trim()) cps.push({kind: 'phone', value: fd.phone.trim(), private_only: true});
      if ((fd.linkedin || '').trim()) cps.push({kind: 'linkedin', value: fd.linkedin.trim(), private_only: false});
      const fullName = (fd.full_name || '').trim();
      return {
        source_code: 'manual_entry',
        mode: 'manual',
        is_human_override: false,
        company: {
          name: companyName,
          domain: (fd.domain || '').trim() || null,
          hq_country: hqCountry,
          registry_scheme: (fd.registry_id || '').trim() ? ((fd.registry_scheme || 'ICE').trim()) : null,
          registry_id: (fd.registry_id || '').trim() || null,
          industry: companyIndustry,
        },
        establishment: (workCountry || workCity) ? {
          country: workCountry,
          city: workCity,
        } : null,
        person: fullName ? {
          full_name: fullName,
          title: (fd.title || '').trim() || 'Contact',
          work_country: workCountry,
          work_city: workCity,
          contact_points: cps,
        } : null,
        private: (fd.notes || '').trim() ? {notes: fd.notes.trim()} : null,
      };
    };
    const submitManualEntry = async (isRetry = false) => {
      const form = $('sc-manual-form');
      if (!form || manualBusy) return;
      clearManualInvalid();
      if ($('sc-manual-error')) $('sc-manual-error').textContent = '';

      const owner = captureManualOwner();
      if (!owner.authenticated || !owner.teamId) {
        if ($('sc-manual-error')) {
          $('sc-manual-error').textContent = T(
            'Connectez-vous et sélectionnez une équipe active avant d’enregistrer.',
            'Sign in and select an active team before saving.'
          );
        }
        return;
      }
      if (manualPending && !sameManualOwner(manualPending.owner, owner)) {
        manualPending = null;
        renderManualRecovery();
      }

      const core = buildManualPayloadCore(form);
      if (!core) return;
      const fingerprint = JSON.stringify({owner, core});

      // Lock immediately BEFORE any async operation (blocks double-click & Enter)
      setManualBusy(true);
      const mySerial = ++manualSerial;
      let payload;
      try {
        if (manualPending && manualPending.state === 'uncertain') {
          if (manualPending.fingerprint !== fingerprint) {
            setManualBusy(false);
            if ($('sc-manual-error')) {
              $('sc-manual-error').textContent = T(
                'Une opération précédente attend une confirmation. Réessayez-la sans modifier les champs ou cliquez sur « Recommencer une nouvelle fiche ».',
                'A previous operation is awaiting confirmation. Retry it unchanged or click "Start a new entry".'
              );
            }
            renderManualRecovery();
            return;
          }
          // Explicit or matching retry: reuse exact same idempotency_key, observed_at, and payload
          payload = manualPending.payload;
          manualPending.state = 'sending';
        } else if (isRetry) {
          setManualBusy(false);
          return;
        } else {
          const prep = await req('/api/shared-catalog/contributions/prepare', postJson({
            expected_team_id: owner.teamId,
          }));
          if (mySerial !== manualSerial) return;
          const afterPrepOwner = captureManualOwner();
          if (!sameManualOwner(owner, afterPrepOwner)) {
            setManualBusy(false);
            if ($('sc-manual-error')) {
              $('sc-manual-error').textContent = T(
                'Le compte ou l’équipe a changé pendant la préparation. Aucun envoi n’a été effectué.',
                'Account or team changed during preparation. Nothing was sent.'
              );
            }
            return;
          }
          const key = (prep && typeof prep.idempotency_key === 'string') ? prep.idempotency_key.trim() : '';
          const prepTeam = (prep && typeof prep.expected_team_id === 'string') ? prep.expected_team_id.trim() : '';
          if (!key || prepTeam !== owner.teamId) {
            setManualBusy(false);
            if ($('sc-manual-error')) {
              $('sc-manual-error').textContent = T(
                'Préparation de la clé d’opération incomplète ou incohérente. Aucun envoi n’a été effectué.',
                'Incomplete or mismatched operation preparation. Nothing was sent.'
              );
            }
            return;
          }
          payload = {
            ...core,
            idempotency_key: key,
            observed_at: new Date().toISOString(),
            expected_team_id: owner.teamId,
          };
          manualPending = {
            owner,
            fingerprint,
            idempotencyKey: key,
            observedAt: payload.observed_at,
            payload,
            state: 'sending',
          };
        }

        const resp = await req('/api/shared-catalog/contributions', postJson(payload));
        if (mySerial !== manualSerial) return;
        const respOutcome = (resp && typeof resp === 'object' && typeof resp.outcome === 'string') ? resp.outcome.trim() : '';
        const respKey = (resp && typeof resp === 'object' && typeof resp.idempotency_key === 'string') ? resp.idempotency_key.trim() : '';
        const respTeam = (resp && typeof resp === 'object' && typeof resp.expected_team_id === 'string') ? resp.expected_team_id.trim() : '';
        if (
          !resp || typeof resp !== 'object' || resp.success === false
          || respOutcome !== 'confirmed'
          || respKey !== payload.idempotency_key
          || respTeam !== payload.expected_team_id
        ) {
          const badErr = new Error(T(
            'Réponse serveur vide, illisible, incomplète ou incohérente : la création peut déjà être enregistrée. Réessayez avec la même clé.',
            'Empty, unreadable, incomplete, or mismatched server response: the entry may already be saved. Retry with the same key.'
          ));
          badErr.status = 502;
          throw badErr;
        }
        // Confirmed success — clear pending state BEFORE refreshing UI so refresh failure never re-sends!
        manualPending = null;
        renderManualRecovery();
        setManualBusy(false);
        $('sc-manual-dialog').close();
        setBanner(T(
          'Fiche enregistrée au catalogue (notes et téléphone direct conservés en privé équipe).',
          'Entry saved to catalog (notes and direct phone kept team-private).'
        ), 'good');
        try {
          await refreshStatusAndOverview();
        } catch {
          setBanner(T(
            'Fiche enregistrée, mais la mise à jour de la vue a échoué. Inutile de renvoyer la saisie.',
            'Entry saved, but refreshing the view failed. Do not resubmit.'
          ), 'warn');
        }
      } catch (e) {
        if (mySerial !== manualSerial) return;
        setManualBusy(false);
        const status = Number(e?.status || 0);
        // Confirmed client/business refusal (4xx excluding 408 timeout): safe to clear pending key for correction
        if (status >= 400 && status < 500 && status !== 408) {
          manualPending = null;
          renderManualRecovery();
          if ($('sc-manual-error')) $('sc-manual-error').textContent = e.message || T('Saisie refusée.', 'Entry refused.');
          return;
        }
        // Network error / lost response / 5xx / 408: preserve exact payload & key for safe retry
        if (manualPending) {
          manualPending.state = 'uncertain';
          renderManualRecovery();
        }
        if ($('sc-manual-error')) {
          $('sc-manual-error').textContent = e?.message || T('Réponse perdue : statut incertain.', 'Lost response: uncertain status.');
        }
      }
    };
    if ($('sc-manual-dialog')) {
      $('sc-manual-dialog').oncancel = ev => { if (manualBusy) ev.preventDefault(); };
    }
    if ($('sc-manual-btn')) {
      $('sc-manual-btn').onclick = () => {
        if ($('sc-manual-btn').disabled) return;
        const owner = captureManualOwner();
        if (manualPending && manualPending.state === 'uncertain' && sameManualOwner(manualPending.owner, owner)) {
          // Reopening preserves the uncertain operation & form values (prevents silent second creation)
          clearManualInvalid();
          if ($('sc-manual-error')) $('sc-manual-error').textContent = '';
          renderManualRecovery();
          $('sc-manual-dialog')?.showModal();
          return;
        }
        manualPending = null;
        $('sc-manual-form')?.reset();
        clearManualInvalid();
        if ($('sc-manual-error')) $('sc-manual-error').textContent = '';
        renderManualRecovery();
        $('sc-manual-dialog')?.showModal();
      };
    }
    if ($('sc-manual-retry-btn')) {
      $('sc-manual-retry-btn').onclick = () => submitManualEntry(true);
    }
    if ($('sc-manual-discard-btn')) {
      $('sc-manual-discard-btn').onclick = () => {
        if (manualBusy) return;
        manualPending = null;
        $('sc-manual-form')?.reset();
        clearManualInvalid();
        if ($('sc-manual-error')) $('sc-manual-error').textContent = '';
        renderManualRecovery();
      };
    }
    if ($('sc-manual-form')) {
      $('sc-manual-form').addEventListener('input', ev => {
        const field = ev.target?.closest('.sc-field');
        if (field?.classList.contains('is-invalid')) {
          field.classList.remove('is-invalid');
          ev.target.removeAttribute('aria-invalid');
        }
      });
      $('sc-manual-form').onsubmit = ev => {
        ev.preventDefault();
        submitManualEntry(false);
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
          const corrRes = await req('/api/shared-catalog/corrections', postJson({
            entity_type: entityType,
            entity_id: entityId,
            field_name: fieldName,
            new_value: newValue,
            expected_revision: expectedRevision,
            source_code: 'manual_entry',
            lock_by_human: true,
          }));
          if (mySerial !== corrSerial || !sameQualityContext(snap)) return;
          if (!corrRes || typeof corrRes !== 'object'
              || !Number.isSafeInteger(corrRes.revision) || corrRes.revision !== expectedRevision + 1
              || corrRes.entity_id !== entityId || corrRes.entity_type !== entityType
              || corrRes.field_name !== fieldName || typeof corrRes.new_value !== 'string'
              || !corrRes.new_value.trim()) {
            $('sc-corr-error').textContent = T(
              'Réponse serveur incohérente ou mal formée : résultat non confirmé. Aucune nouvelle tentative automatique n’est lancée ; relisez la fiche avant de réessayer.',
              'Malformed or inconsistent server response: result not confirmed. No automatic retry was sent; reload the record before retrying.'
            );
            return;
          }
          const acceptedRev = corrRes.revision;
          corrBusy = false;
          $('sc-correct-dialog').close();
          setBanner(
            T(
              `Correction acceptée par le serveur (rév. ${acceptedRev}). Relecture de confirmation en cours…`,
              `Correction accepted by server (rev. ${acceptedRev}). Confirming via read-only reload…`
            ),
            ''
          );
          const curPage = state.searchResult?.page || 1;
          const drawerBeforeRefresh = detailSession;
          const proofsBeforeRefresh = proofsState;
          const hadReviewConflicts = reviewState.conflictsStatus !== 'idle';
          const refreshed = await runSearch(curPage, curPage > 1, true);
          if (hadReviewConflicts) await loadReviewConflictsReadOnly();
          if (!sameQualityContext(snap)) return;
          if (detailSession !== drawerBeforeRefresh || proofsState !== proofsBeforeRefresh) return;
          const rows = Array.isArray(refreshed?.items) ? refreshed.items.filter(Boolean) : [];
          const updatedCard = rows.find(it =>
            detailSession && currentCardKey(detailSession.kind, it) === detailSession.cardKey);
          // A matching row alone does not establish which field version was read.
          const rereadOk = (detailSession ? (updatedCard ? [updatedCard] : []) : rows).some(card => {
            const field = getDrawerCorrectionInfo(entityType === 'employment', card);
            return field.valid && field.entityType === entityType && field.entityId === entityId
              && field.fieldName === fieldName && field.revision === acceptedRev
              && field.currentValue === corrRes.new_value;
          });
          if (detailSession && $('sc-detail-drawer')?.open) {
            if (updatedCard) {
              detailSession.card = updatedCard;
              renderDetailDrawer();
            } else {
              $('sc-proofs-dialog')?.close();
              $('sc-detail-drawer').close();
              setBanner(refreshed
                ? T(
                  `Correction acceptée côté serveur (rév. ${acceptedRev}), mais la fiche ne figure plus sur cette page : relecture non confirmée.`,
                  `Correction accepted on server (rev. ${acceptedRev}), but the record is no longer on this page: re-read not confirmed.`
                )
                : T(
                  `Correction acceptée côté serveur (rév. ${acceptedRev}), mais relecture non confirmée. Relancez la recherche pour vérifier.`,
                  `Correction accepted on server (rev. ${acceptedRev}), but re-read not confirmed. Search again to verify.`
                ), 'warn');
              return;
            }
          }
          setBanner(
            rereadOk
              ? T(
                `Correction acceptée par le serveur et relue (rév. ${acceptedRev}).`,
                `Correction accepted by server and re-read (rev. ${acceptedRev}).`
              )
              : T(
                `Correction acceptée côté serveur (rév. ${acceptedRev}), mais relecture non confirmée.`,
                `Correction accepted on server (rev. ${acceptedRev}), but re-read not confirmed.`
              ),
            rereadOk ? 'good' : 'warn'
          );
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
          } else if (e.status === 403) {
            $('sc-corr-error').textContent = T(
              'Accès refusé (403) : vous n’avez pas les droits pour corriger cette fiche.',
              'Access denied (403): you do not have permission to correct this record.'
            );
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
      goTab('contacts-local');
    };
    $('import-choice').onclose = () => {
      if (!openingNextImportDialog) restoreImportFocus();
    };
    $('import-cancel').onclick = () => $('import-choice').close();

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
      if (window.sellbirdImportBatch && $('sc-wiz-batch-panel')) {
        window.sellbirdImportBatch.clear($('sc-wiz-batch-panel'));
      }
      if ($('sc-wiz-raw-preview')) $('sc-wiz-raw-preview').hidden = false;
      invalidateWizardPreview();
      if (!openingNextImportDialog) restoreImportFocus();
    };
    $('sc-import-wizard').oncancel = event => { if (commitBusy) event.preventDefault(); };
    document.querySelectorAll('[data-open-import-wizard]').forEach(btn => {
      btn.onclick = () => openImportWizard();
    });
    $('import-picker').onchange = async event => {
      const picker = event.currentTarget;
      const files = picker.files;
      if (files && files.length) {
        if (!state.status) {
          try { await refreshStatusAndOverview(); } catch (_) { /* offline import stays available */ }
        }
        startFileImport(files);
      }
      picker.value = '';
    };
    document.querySelectorAll('[data-import-options]').forEach(btn => {
      btn.onclick = openImportOptions;
    });

    // Team-original restitution button
    document.querySelectorAll('[data-restitute-team-data]').forEach(btn => {
      btn.onclick = () => downloadCsv('/api/team-data/restitution.csv', 'restitution-donnees-equipe.csv', btn);
    });

    // Wizard Step 1 file input & re-parse triggers
    function openSharedBatch(fileList) {
      const bp = $('sc-wiz-batch-panel');
      if (!bp || !window.sellbirdImportBatch) return false;
      const session = importSession;
      if (!sameDestination(session)) return setWizardError(changedDestination());
      if ($('sc-wiz-raw-preview')) $('sc-wiz-raw-preview').hidden = true;
      window.sellbirdImportBatch.mount(bp, fileList, {
        destination: 'community',
        getContext: () => ({
          teamId: activeSession().active_team_id || '',
          userId: activeSession().user_id || '',
          epoch: state.contextEpoch || 0,
        }),
        onExit: () => {
          window.sellbirdImportBatch.clear(bp);
          if ($('sc-wiz-raw-preview')) $('sc-wiz-raw-preview').hidden = false;
        },
        onCommitted: () => {
          loadWizardTeamMetadata();
          refreshStatusAndOverview();
        },
        onCloseDialog: () => { $('sc-import-wizard')?.close(); },
      });
      return true;
    }
    if ($('sc-wiz-dropzone')) {
      $('sc-wiz-dropzone').ondragover = e => { e.preventDefault(); $('sc-wiz-dropzone').classList.add('is-over'); };
      $('sc-wiz-dropzone').ondragleave = () => $('sc-wiz-dropzone').classList.remove('is-over');
      $('sc-wiz-dropzone').ondrop = e => {
        e.preventDefault();
        $('sc-wiz-dropzone').classList.remove('is-over');
        const fl = e.dataTransfer?.files;
        if (!fl || !fl.length) return;
        if (fl.length > 1) {
          openSharedBatch(fl);
        } else {
          const dt = new DataTransfer();
          dt.items.add(fl[0]);
          $('sc-wiz-file').files = dt.files;
          $('sc-wiz-file').dispatchEvent(new Event('change'));
        }
      };
    }
    if ($('sc-wiz-file')) {
      // Keep the selected file if the picker is cancelled. Clear only failed reads.
      $('sc-wiz-file').onchange = async ev => {
        if (ev.target.files && ev.target.files.length > 1) {
          openSharedBatch(ev.target.files);
          ev.target.value = '';
          return;
        }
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

    // Current-page Quality Review Bar (Gemini 09 — read-only, no auto-fetch on search)
    if ($('sc-review-toggle')) {
      $('sc-review-toggle').onclick = () => {
        reviewState.active = !reviewState.active;
        if (reviewState.active && reviewState.conflictsStatus === 'idle') {
          loadReviewConflictsReadOnly();
        }
        renderResults();
      };
    }
    if ($('sc-review-reason')) {
      $('sc-review-reason').onchange = ev => {
        reviewState.reason = ev.target.value || 'all';
        renderResults();
      };
    }
    if ($('sc-review-refresh-conflicts-btn')) {
      $('sc-review-refresh-conflicts-btn').onclick = () => loadReviewConflictsReadOnly();
    }
    if ($('sc-review-team-conflicts-btn')) {
      $('sc-review-team-conflicts-btn').onclick = () => openConflictsDialog();
    }

    // Team Activity Panel & Centralized Batch Cancellation (Gemini 08)
    if ($('sc-open-activity-btn')) {
      $('sc-open-activity-btn').onclick = () => openActivityDialog();
    }
    if ($('sc-activity-refresh')) {
      $('sc-activity-refresh').onclick = () => loadTeamActivity();
    }
    ['sc-activity-filter-type', 'sc-activity-filter-status'].forEach(id => {
      const el = $(id);
      if (el) el.onchange = () => renderActivityDialog();
    });
    if ($('sc-activity-dialog')) {
      $('sc-activity-dialog').addEventListener('close', () => {
        ++activitySerial;
        activityLoading = false;
        restoreActivityFocusAndScroll();
      });
    }
    if ($('sc-cancel-batch-confirm')) {
      $('sc-cancel-batch-confirm').onclick = () => submitCancelBatch();
    }
    if ($('sc-cancel-batch-reload')) {
      $('sc-cancel-batch-reload').onclick = () => reloadCancelBatchStatus();
    }
    if ($('sc-cancel-batch-dialog')) {
      $('sc-cancel-batch-dialog').addEventListener('cancel', ev => {
        if (cancelBatchBusy) ev.preventDefault();
      });
      $('sc-cancel-batch-dialog').addEventListener('close', () => {
        if (!cancelBatchBusy) {
          ++cancelBatchSerial;
          cancelBatchCtx = null;
          const el = cancelBatchTriggerEl;
          cancelBatchTriggerEl = null;
          if (el && el.isConnected && typeof el.focus === 'function') {
            setTimeout(() => {
              if (el.isConnected && !$('sc-cancel-batch-dialog')?.open) {
                el.focus({ preventScroll: true });
              }
            }, 0);
          }
        }
      });
    }

    // Team Lists Panel, Members Viewer & Confirmed Add-to-List Dialog (Missions 10–11)
    if ($('sc-open-lists-btn')) {
      $('sc-open-lists-btn').onclick = () => openListsDialog();
    }
    if ($('sc-lists-refresh')) {
      $('sc-lists-refresh').onclick = () => loadTeamListsReadOnly({ page: listsPanelState.page || 1 });
    }
    if ($('sc-lists-search')) {
      $('sc-lists-search').oninput = () => {
        if (listsPanelState.serverPaged) {
          if (listsSearchTimer) clearTimeout(listsSearchTimer);
          listsSearchTimer = setTimeout(() => {
            listsSearchTimer = null;
            loadTeamListsReadOnly({ page: 1 });
          }, 180);
        } else {
          renderListsDialog();
        }
      };
    }
    if ($('sc-lists-sort')) {
      $('sc-lists-sort').onchange = () => {
        if (listsPanelState.serverPaged) loadTeamListsReadOnly({ page: 1 });
        else renderListsDialog();
      };
    }
    if ($('sc-lists-prev')) {
      $('sc-lists-prev').onclick = () => {
        if (listsPanelState.page > 1) loadTeamListsReadOnly({ page: listsPanelState.page - 1 });
      };
    }
    if ($('sc-lists-next')) {
      $('sc-lists-next').onclick = () => {
        if (listsPanelState.hasMore) loadTeamListsReadOnly({ page: listsPanelState.page + 1 });
      };
    }
    if ($('sc-lists-dialog')) {
      $('sc-lists-dialog').addEventListener('close', () => {
        ++listsPanelSerial;
        if (listsSearchTimer) { clearTimeout(listsSearchTimer); listsSearchTimer = null; }
        restoreListsFocusAndScroll();
      });
    }
    if ($('sc-list-members-refresh')) {
      $('sc-list-members-refresh').onclick = () => loadListMembers({ page: listMembersState.page || 1 });
    }
    if ($('sc-list-members-filter')) {
      $('sc-list-members-filter').onchange = () => loadListMembers({ page: 1 });
    }
    if ($('sc-list-members-prev')) {
      $('sc-list-members-prev').onclick = () => {
        if (listMembersState.page > 1) loadListMembers({ page: listMembersState.page - 1 });
      };
    }
    if ($('sc-list-members-next')) {
      $('sc-list-members-next').onclick = () => {
        if (listMembersState.hasMore) loadListMembers({ page: listMembersState.page + 1 });
      };
    }
    if ($('sc-list-members-select-page')) {
      $('sc-list-members-select-page').onchange = ev => {
        const checked = Boolean(ev.target.checked);
        listMembersState.items.filter(it => it.available).forEach(it => {
          const k = memberSelectionKey(it);
          if (checked) listMembersState.selectedMap.set(k, it);
          else listMembersState.selectedMap.delete(k);
        });
        listMembersState.confirmOpen = false;
        renderListMembersDialog();
      };
    }
    if ($('sc-list-members-clear-sel')) {
      $('sc-list-members-clear-sel').onclick = () => {
        listMembersState.selectedMap.clear();
        listMembersState.confirmOpen = false;
        renderListMembersDialog();
      };
    }
    if ($('sc-list-members-save-btn')) {
      $('sc-list-members-save-btn').onclick = () => handleListMembersSaveAction();
    }
    if ($('sc-list-members-cancel-confirm')) {
      $('sc-list-members-cancel-confirm').onclick = () => {
        if (listMembersSaveBusy) return;
        listMembersState.confirmOpen = false;
        renderListMembersDialog();
      };
    }
    if ($('sc-list-members-dialog')) {
      $('sc-list-members-dialog').addEventListener('cancel', ev => {
        if (listMembersSaveBusy) ev.preventDefault();
      });
      $('sc-list-members-dialog').addEventListener('close', () => {
        if (!listMembersSaveBusy) {
          ++listMembersSerial;
          listMembersState.confirmOpen = false;
          const el = listMembersTriggerEl;
          listMembersTriggerEl = null;
          if (el && el.isConnected && typeof el.focus === 'function') {
            setTimeout(() => {
              if (el.isConnected && !$('sc-list-members-dialog')?.open) el.focus({ preventScroll: true });
            }, 0);
          }
        }
      });
    }
    if ($('sc-add-list-confirm')) {
      $('sc-add-list-confirm').onclick = () => submitAddList();
    }
    if ($('sc-add-list-refresh-btn')) {
      $('sc-add-list-refresh-btn').onclick = () => refreshListsForAddDialog();
    }
    if ($('sc-add-list-dialog')) {
      $('sc-add-list-dialog').addEventListener('cancel', ev => {
        if (addListBusy) ev.preventDefault();
      });
      $('sc-add-list-dialog').addEventListener('close', () => {
        if (!addListBusy) {
          ++addListSerial;
          addListCtx = null;
          const el = addListTriggerEl;
          addListTriggerEl = null;
          if (el && el.isConnected && typeof el.focus === 'function') {
            setTimeout(() => {
              if (el.isConnected && !$('sc-add-list-dialog')?.open) el.focus({ preventScroll: true });
            }, 0);
          }
        }
      });
    }

    // Close modals & right-side detail drawer
    document.querySelectorAll('#sc-import-wizard [data-sc-close], #sc-manual-dialog [data-sc-close], #sc-correct-dialog [data-sc-close], #sc-conflicts-dialog [data-sc-close], #sc-proofs-dialog [data-sc-close], #sc-detail-drawer [data-sc-close], #sc-paid-confirm-dialog [data-sc-close], #sc-sqlite-transition-dialog [data-sc-close], #sc-activity-dialog [data-sc-close], #sc-cancel-batch-dialog [data-sc-close], #sc-lists-dialog [data-sc-close], #sc-list-members-dialog [data-sc-close], #sc-add-list-dialog [data-sc-close], #sc-saved-searches-dialog [data-sc-close]')
      .forEach(btn => { btn.onclick = () => {
        const dialog = btn.closest('dialog');
        if (dialog === $('sc-correct-dialog') && corrBusy) return;
        if (dialog === $('sc-cancel-batch-dialog') && cancelBatchBusy) return;
        if (dialog === $('sc-add-list-dialog') && addListBusy) return;
        if (dialog === $('sc-list-members-dialog') && listMembersSaveBusy) return;
        if (dialog !== $('sc-import-wizard') || !commitBusy) dialog?.close();
      }; });

    bindRoleSuggestions();

    // Mission 21C: Private saved searches for Prospection (stored strictly on this PC via /api/directory/*).
    let scSavedSearches = [];
    let scActiveSavedSearchId = '';
    const scSetSsError = (msg) => {
      const el = $('sc-saved-searches-error');
      if (!el) return;
      el.textContent = msg || '';
      el.hidden = !msg;
    };
    const scSetSsDiff = (diff) => {
      const box = $('sc-saved-search-diff');
      if (!box) return;
      if (!diff) { box.hidden = true; box.textContent = ''; return; }
      const name = diff.search?.name || '';
      box.textContent = diff.is_first_run
        ? T(`Recherche « ${name} » : ${diff.unchanged_count} fiche(s) mémorisées comme référence.`,
            `Saved search "${name}": ${diff.unchanged_count} card(s) recorded as baseline.`)
        : T(`Recherche « ${name} » : ${diff.new_count} nouvelle(s) · ${diff.updated_count} mise(s) à jour · ${diff.unchanged_count} inchangée(s).`,
            `Saved search "${name}": ${diff.new_count} new · ${diff.updated_count} updated · ${diff.unchanged_count} unchanged.`);
      box.hidden = false;
    };
    const scRenderSavedSearches = () => {
      const wrap = $('sc-saved-searches-items');
      if (!wrap) return;
      if (!scSavedSearches.length) {
        wrap.innerHTML = `<div class="sc-empty-box"><strong>${esc(T('Aucune recherche enregistrée', 'No saved searches yet'))}</strong><p>${esc(T('Enregistrez vos critères ci-dessus pour les relancer explicitement plus tard.', 'Save your criteria above to relaunch them explicitly later.'))}</p></div>`;
        return;
      }
      wrap.innerHTML = scSavedSearches.map(s => `
        <div class="dir-list-row" data-sc-ss-row="${esc(s.id)}">
          <div class="dir-list-row-main">
            <strong dir="auto">${esc(s.name)}</strong>
            <span class="dir-hint">${s.last_run_at ? esc(T(`Dernier lancement : ${fmtDateHonest(s.last_run_at) || s.last_run_at} · ${s.last_total} fiche(s)`, `Last run: ${fmtDateHonest(s.last_run_at) || s.last_run_at} · ${s.last_total} card(s)`)) : esc(T('Pas encore relancée', 'Not run yet'))}</span>
          </div>
          <div class="dir-list-row-actions">
            <button type="button" class="btn btn-primary btn-sm" data-sc-ss-run="${esc(s.id)}">${esc(T('Relancer', 'Relaunch'))}</button>
            <button type="button" class="btn btn-ghost btn-sm" data-sc-ss-delete="${esc(s.id)}">${esc(T('Supprimer', 'Delete'))}</button>
          </div>
        </div>
      `).join('');
    };
    const scOpenSavedSearches = async () => {
      scSetSsError('');
      if ($('sc-saved-searches-status')) { $('sc-saved-searches-status').hidden = true; $('sc-saved-searches-status').textContent = ''; }
      try {
        const res = await req('/api/directory/saved_searches', postJson({scope: 'catalog'}));
        scSavedSearches = Array.isArray(res.searches) ? res.searches : [];
      } catch (e) { scSetSsError(e.message); }
      scRenderSavedSearches();
      $('sc-saved-searches-dialog')?.showModal();
      $('sc-saved-searches-title')?.focus?.({preventScroll: true});
    };
    if ($('sc-save-search-btn')) $('sc-save-search-btn').onclick = () => scOpenSavedSearches();
    if ($('sc-saved-searches-btn')) $('sc-saved-searches-btn').onclick = () => scOpenSavedSearches();
    if ($('sc-saved-search-create-form')) $('sc-saved-search-create-form').onsubmit = async ev => {
      ev.preventDefault();
      scSetSsError('');
      try {
        const crit = currentCriteria();
        const res = await req('/api/directory/saved_search_create', postJson({
          scope: 'catalog',
          name: $('sc-saved-search-name')?.value || '',
          criteria: crit,
        }));
        if ($('sc-saved-search-name')) $('sc-saved-search-name').value = '';
        scSavedSearches.unshift(res.search);
        if ($('sc-saved-searches-status')) {
          $('sc-saved-searches-status').textContent = T(`Recherche « ${res.search.name} » enregistrée (0 appel réseau).`, `Saved search "${res.search.name}" stored (0 network calls).`);
          $('sc-saved-searches-status').hidden = false;
        }
        scRenderSavedSearches();
      } catch (err) { scSetSsError(err.message); }
    };
    if ($('sc-saved-searches-items')) $('sc-saved-searches-items').onclick = async ev => {
      const runBtn = ev.target.closest('[data-sc-ss-run]');
      if (runBtn) {
        const s = scSavedSearches.find(x => x.id === runBtn.dataset.scSsRun);
        if (!s) return;
        const c = s.criteria || {};
        pinned.role = []; pinned.city = []; pinned.industry = [];
        if ($('sc-f-role')) $('sc-f-role').value = Array.isArray(c.roles) ? c.roles.join('; ') : (c.role || '');
        if ($('sc-f-country')) $('sc-f-country').value = c.country || '';
        if ($('sc-f-city')) $('sc-f-city').value = Array.isArray(c.cities) ? c.cities.join('; ') : (c.city || '');
        if ($('sc-f-industry')) $('sc-f-industry').value = Array.isArray(c.industries) ? c.industries.join('; ') : (c.industry || '');
        if ($('sc-f-query')) $('sc-f-query').value = c.query || '';
        if ((c.city || c.cities?.length || c.industry || c.industries?.length) && $('sc-more')) $('sc-more').open = true;
        renderChips();
        scActiveSavedSearchId = s.id;
        $('sc-saved-searches-dialog')?.close();
        const serial = savedRunSerial + 1;
        const searchResp = await runSearch(1);
        const items = searchResp?.items;
        const failed = serial !== savedRunSerial || (searchResp?.account_required && !items?.length) || searchResp?.success === false;
        if (!failed && Array.isArray(items) && scActiveSavedSearchId === s.id) {
          try {
            const diff = await req('/api/directory/saved_search_record_run', postJson({
              id: s.id,
              items,
              total: Number(searchResp?.total ?? items.length),
            }));
            if (serial === savedRunSerial && scActiveSavedSearchId === s.id) scSetSsDiff(diff);
          } catch { /* ignore local diff failure */ }
        }
        return;
      }
      const delBtn = ev.target.closest('[data-sc-ss-delete]');
      if (delBtn) {
        const s = scSavedSearches.find(x => x.id === delBtn.dataset.scSsDelete);
        if (!s) return;
        try {
          await req('/api/directory/saved_search_delete', postJson({id: s.id, revision: s.revision}));
          scSavedSearches = scSavedSearches.filter(x => x.id !== s.id);
          if (scActiveSavedSearchId === s.id) { scActiveSavedSearchId = ''; scSetSsDiff(null); }
          scRenderSavedSearches();
        } catch (err) { scSetSsError(err.message); }
      }
    };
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

  let localContactsOpened = false;
  function syncScopeUI() {
    const shared = currentTab !== 'contacts-local';
    const signals = !!document.querySelector('#signals.active');
    const external = !!document.querySelector('#discover.active');
    const current = signals ? 'prospection-signals-link' : external ? 'scope-external'
      : shared ? 'scope-shared' : 'scope-local';
    for (const button of document.querySelectorAll('#prospection-head .sb-scope button')) {
      const active = button.id === current;
      button.setAttribute('aria-pressed', String(active));
      if (active) button.setAttribute('aria-current', 'page');
      else button.removeAttribute('aria-current');
    }
    $('external-actions').hidden = !external;
    if (external || signals) {
      $('private-actions').hidden = true;
      $('shared-actions').hidden = true;
      return;
    }
    $('private-space').hidden = shared;
    if ($('private-actions')) $('private-actions').hidden = shared;
    $('shared-actions').hidden = !shared;
    $('sc-workspace').hidden = !shared;
  }
  function chooseScope(shared) {
    if (!shared) stopCollectionPoll();
    const route = shared ? 'directory' : 'contacts-local';
    if (currentTab !== route) goTab(route);
    else syncScopeUI();
  }
  function openContacts(discoveries) {
    syncScopeUI();
    if (discoveries) {
      runTrialSearch(true);
      return;
    }
    if (!localContactsOpened) {
      localContactsOpened = true;
      localDirectory.openSaved(false);
    }
  }

  function init() {
    if (currentTab === 'contacts-local' || currentTab === 'contacts-discoveries') {
      openContacts(currentTab === 'contacts-discoveries');
    }
    $('scope-local').onclick = () => { chooseScope(false); };
    $('sc-history').onclick = () => goTab('contacts-discoveries');
    $('scope-shared').onclick = () => {
      chooseScope(true);
      if (state.trialResult?.history || state.trialError?.history) {
        state.trialResult = state.trialError = null;
        state.selectedIds.clear();
        renderChips();
        renderResults();
      }
    };
    bindEvents();
    renderChips();
    renderResults();
    renderSettingsConnectionState();
    if ($('sc-admin-config-source')) $('sc-admin-config-source').setAttribute('data-no-i18n', '');
    document.addEventListener('sellbird-language-change', () => {
      renderConnectionBar();
      renderAdminConfigSource();
      const listPrompt = $('sc-target-list-select')?.querySelector('option[value=""]');
      if (listPrompt) listPrompt.textContent = T('Choisir une liste existante…', 'Choose an existing list…');
      const pwToggle = $('sc-password-toggle');
      const pwInput = $('sc-password');
      if (pwToggle && pwInput) {
        pwToggle.textContent = pwInput.type === 'text' ? T('Masquer', 'Hide') : T('Afficher', 'Show');
      }
      renderOverview();
      renderChips();
      populateConnectorDropdown();
      renderResults();
      renderReviewBar();
      renderCollectionSummary();
      if ($('sc-detail-drawer')?.open) renderDetailDrawer();
      if ($('sc-proofs-dialog')?.open) renderProofsView();
      if ($('sc-conflicts-dialog')?.open) renderConflictsView();
      if ($('sc-correct-dialog')?.open) renderCorrectionContext();
      if ($('sc-activity-dialog')?.open) renderActivityDialog(true);
      if ($('sc-cancel-batch-dialog')?.open) renderCancelBatchDialog();
      if ($('sc-lists-dialog')?.open) renderListsDialog();
      if ($('sc-list-members-dialog')?.open) renderListMembersDialog();
      if ($('sc-add-list-dialog')?.open) renderAddListDialog();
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
    async function refreshSyncBadge(tryFlush = false) {
      const badge = $('ib-global-sync-badge');
      try {
        if (tryFlush) {
          await req('/api/imports/sync/flush', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({force_due: false})});
        }
        const info = await req('/api/imports/sync/status');
        if (!badge) return;
        const p = Number(info?.summary?.pending_rows || 0);
        const err = Number(info?.summary?.needs_correction_rows || 0);
        if (p > 0) {
          badge.hidden = false;
          badge.className = 'ib-sync-pill warn';
          badge.textContent = T(`Synchronisation en attente (${p})`, `Sync pending (${p})`);
        } else if (err > 0) {
          badge.hidden = false;
          badge.className = 'ib-sync-pill bad';
          badge.textContent = T(`À corriger (${err})`, `Needs review (${err})`);
        } else {
          badge.hidden = true;
          badge.textContent = '';
        }
      } catch (_) { /* silently skip when offline or locked */ }
    }
    window.addEventListener('online', () => { refreshSyncBadge(true); });
    if (document.querySelector('#directory.active')) {
      refreshStatusAndOverview();
      refreshSyncBadge(false);
    } else {
      refreshAdminConfig();
    }
    window.sellbirdRefreshSyncBadge = refreshSyncBadge;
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
    syncScopeUI,
    chooseScope,
    returnToSelection: () => {
      if (typeof goTab === 'function') goTab('directory');
      chooseScope(true);
      renderChips();
      renderResults();
    },
    getScope: () => (currentTab === 'contacts-local' ? 'local' : 'shared'),
    openContacts,
  };
})();
