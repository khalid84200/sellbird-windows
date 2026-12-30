// Lodége Prospection — Unified Campaign Workbench Editor (Mission 17)
// Connects strictly to /api/campaigns/{id}/* backed by the single existing native Outbox/Sender engine.
(() => {
  const esc = s => (typeof escHtml === 'function' ? escHtml(s) : String(s ?? '')
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;'));
  const T = (fr, en) => (window.sbT ? window.sbT(fr, en) : fr);
  const lang = () => (window.sellbirdI18n?.lang || 'fr');
  const $ = id => document.getElementById(id);

  const jsonReq = (method, body) => ({
    method,
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify(body),
  });

  async function apiJson(url, opts = {}) {
    const resp = await authFetch(url, opts);
    if (typeof lockIfRefused === 'function' && await lockIfRefused(resp)) {
      throw new Error(T('Tableau de bord verrouillé.', 'Dashboard locked.'));
    }
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok || data.success === false) {
      const err = new Error(data.message || data.detail || `HTTP ${resp.status}`);
      err.status = resp.status;
      err.data = data;
      throw err;
    }
    return data;
  }

  const STATE_LABELS = {
    draft: ['Brouillon · non confirmé', 'Draft · unconfirmed', ''],
    pending_review: ['En attente de validation', 'Awaiting review', 'warn'],
    scheduled: ['Planifié', 'Scheduled', 'accent'],
    queued: ['En file d’envoi', 'Queued to send', 'accent'],
    sent: ['Envoyé', 'Sent', 'good'],
    failed: ['Échec', 'Failed', 'bad'],
  };
  const stateBadge = st => {
    const info = STATE_LABELS[st] || [st || 'Brouillon', st || 'Draft', ''];
    const label = lang() === 'en' ? info[1] : info[0];
    return `<span class="sc-badge ${esc(info[2])}">${esc(label)}</span>`;
  };

  let active = null; // current workbench payload from server
  let previewIdx = 0;
  let previewData = null;
  let saveTimer = null;
  let confirmBusy = false;
  let confirmChecked = false;
  let confirmIdemKey = '';
  let statusBanner = null; // {msg, tone}
  let returnDraftId = '';
  let onReturnSelection = null;

  function container() { return $('cw-container'); }
  function listEl() { return $('campaigns-list'); }

  function isOpen() {
    const c = container();
    return Boolean(c && !c.hidden && active);
  }

  function close() {
    clearTimeout(saveTimer);
    active = null;
    previewData = null;
    confirmChecked = false;
    confirmIdemKey = '';
    statusBanner = null;
    const c = container();
    if (c) { c.hidden = true; c.replaceChildren(); }
    if (listEl()) listEl().hidden = false;
    if (typeof loadCampaigns === 'function') loadCampaigns();
  }

  function resetConfirmState() {
    confirmChecked = false;
    confirmIdemKey = '';
    const chk = $('cw-confirm-chk');
    if (chk) chk.checked = false;
    const btn = $('cw-confirm-btn');
    if (btn) btn.disabled = true;
  }

  function collectFormUpdates() {
    if (!active) return null;
    const seq = [{
      step: 1,
      delay_days: 0,
      subject: ($('cw-subject')?.value || '').trim(),
      body: $('cw-body')?.value || '',
    }];
    const followEnabled = Boolean($('cw-followups-toggle')?.checked);
    const fuRows = document.querySelectorAll('#cw-followups-list .cw-followup-card');
    fuRows.forEach((row, i) => {
      seq.push({
        step: i + 2,
        delay_days: Math.max(1, Number(row.querySelector('[data-fu-delay]')?.value || 3)),
        subject: (row.querySelector('[data-fu-subject]')?.value || '').trim(),
        body: row.querySelector('[data-fu-body]')?.value || '',
      });
    });
    return {
      name: ($('cw-name')?.value || '').trim() || active.name,
      objective: $('cw-objective')?.value || active.objective || 'commercial',
      sender_mailbox_id: $('cw-sender')?.value ?? active.sender_mailbox_id ?? '',
      schedule_mode: document.querySelector('input[name="cw-schedule-mode"]:checked')?.value || 'immediate',
      scheduled_local: $('cw-scheduled-local')?.value || '',
      scheduled_timezone: $('cw-scheduled-tz')?.value || active.scheduled_timezone || 'UTC',
      follow_ups_enabled: followEnabled,
      sequence: seq,
    };
  }

  async function saveNow(quiet = false) {
    if (!active || active.status !== 'draft') return null;
    clearTimeout(saveTimer);
    const updates = collectFormUpdates();
    if (!updates) return null;
    try {
      const updated = await apiJson(`/api/campaigns/${encodeURIComponent(active.campaign_id)}/workbench`, jsonReq('PATCH', updates));
      active = updated;
      const saveSt = $('cw-save-status');
      if (saveSt && !quiet) saveSt.textContent = T('Brouillon enregistré.', 'Draft saved.');
      updateRecapOnly();
      await loadPreview(previewIdx, true);
      return updated;
    } catch (e) {
      statusBanner = {msg: e.message, tone: 'bad'};
      renderBannerOnly();
      return null;
    }
  }

  function scheduleSave() {
    resetConfirmState();
    const saveSt = $('cw-save-status');
    if (saveSt) saveSt.textContent = T('Modifications non enregistrées…', 'Unsaved changes…');
    clearTimeout(saveTimer);
    saveTimer = setTimeout(() => saveNow(false), 350);
  }

  async function loadPreview(idx = 0, silent = false) {
    if (!active) return;
    const eligible = active.eligibility?.eligible || [];
    if (!eligible.length) {
      previewData = null;
      renderPreviewOnly();
      return;
    }
    previewIdx = Math.max(0, Math.min(eligible.length - 1, idx));
    try {
      const pv = await apiJson(
        `/api/campaigns/${encodeURIComponent(active.campaign_id)}/preview`,
        jsonReq('POST', {index: previewIdx, lang: lang()}),
      );
      previewData = pv;
      renderPreviewOnly();
    } catch (e) {
      if (!silent) {
        statusBanner = {msg: e.message, tone: 'warn'};
        renderBannerOnly();
      }
    }
  }

  function renderBannerOnly() {
    const el = $('cw-banner');
    if (!el) return;
    if (!statusBanner || !statusBanner.msg) {
      el.hidden = true;
      el.textContent = '';
      return;
    }
    el.hidden = false;
    el.className = 'cw-notice ' + (statusBanner.tone || '');
    el.textContent = statusBanner.msg;
  }

  function renderPreviewOnly() {
    const box = $('cw-preview-box');
    const lbl = $('cw-preview-who');
    if (!box) return;
    const eligible = active?.eligibility?.eligible || [];
    if (!eligible.length || !previewData) {
      if (lbl) lbl.textContent = T('Aucun destinataire éligible', 'No eligible recipients');
      box.innerHTML = `<span class="muted">${esc(T('Ajoutez au moins un destinataire éligible pour afficher l’aperçu personnalisé.', 'Add at least one eligible recipient to preview personalization.'))}</span>`;
      return;
    }
    const r = previewData.recipient || {};
    if (lbl) {
      lbl.textContent = `${previewIdx + 1} / ${eligible.length} · ${r.full_name || r.email}${r.company ? ' — ' + r.company : ''}`;
    }
    const steps = Array.isArray(previewData.steps) ? previewData.steps : [];
    box.innerHTML = steps.map(s => {
      const warn = (s.leftover_tags || []).length
        ? `<div class="cw-notice warn">${esc(T('Variables non reconnues détectées : ', 'Unrecognized tags detected: '))}${esc(s.leftover_tags.join(', '))}</div>`
        : '';
      const gateWarn = (s.gate_warnings || []).length
        ? `<div class="cw-notice warn">${esc(T('Vérification avant envoi : ', 'Pre-send check: '))}${esc(s.gate_warnings.join(' · '))}</div>`
        : '';
      return `<div>`
        + (steps.length > 1 ? `<div class="muted" style="font-size:var(--fs-caption);margin-bottom:4px">${s.step === 1 ? esc(T('Message principal', 'Initial email')) : esc(T(`Relance ${s.step - 1} (+${s.delay_days} j)`, `Follow-up ${s.step - 1} (+${s.delay_days} d)`))}</div>` : '')
        + `<div class="cw-preview-subj" data-no-i18n>${esc(s.subject || '—')}</div>`
        + `<div data-no-i18n style="padding-top:6px">${esc(s.body || '')}</div>`
        + (s.footer ? `<div class="cw-preview-footer" data-no-i18n>${esc(s.footer)}</div>` : '')
        + warn
        + gateWarn
        + `</div>`;
    }).join('<hr style="border:0;border-top:1px solid var(--line);margin:8px 0">');
    if ($('cw-pv-prev')) $('cw-pv-prev').disabled = previewIdx <= 0;
    if ($('cw-pv-next')) $('cw-pv-next').disabled = previewIdx >= eligible.length - 1;
  }

  function updateRecapOnly() {
    const recap = $('cw-confirm-recap');
    const btn = $('cw-confirm-btn');
    if (!recap || !active) return;
    const caps = active.capabilities || {};
    const elig = active.eligibility || {};
    const mb = (caps.available_mailboxes || []).find(m => m.id === active.sender_mailbox_id);
    const senderTxt = mb ? mb.label : T('Aucune boîte active', 'No active mailbox');
    const schedTxt = active.schedule_mode === 'scheduled' && active.scheduled_local
      ? `${active.scheduled_local.replace('T', ' ')} (${active.scheduled_timezone || caps.default_timezone})`
      : T('Immédiat (dès le prochain cycle)', 'Immediate (next send cycle)');
    const nextStateTxt = caps.require_approval
      ? T('En attente de validation dans Messages sortants (aucun envoi immédiat)', 'Pending review in Outbound (no immediate send)')
      : (active.schedule_mode === 'scheduled'
        ? T('Planifié dans la file d’envoi', 'Scheduled in the send queue')
        : T('En file d’envoi (sera traité par le moteur local)', 'Queued for the local sending engine'));
    const activeFollowUps = active.follow_ups_enabled ? Math.max(0, (active.sequence || []).length - 1) : 0;
    const mainStep = (active.sequence || [])[0] || {};
    recap.innerHTML =
      `<div><strong>${esc(T('Expéditeur', 'Sender'))} :</strong> <span data-no-i18n>${esc(senderTxt)}</span></div>`
      + `<div><strong>${esc(T('Destinataires éligibles', 'Eligible recipients'))} :</strong> ${elig.eligible_count || 0} (${T('exclus', 'excluded')} : ${elig.excluded_count || 0})</div>`
      + `<div><strong>${esc(T('Objet', 'Subject'))} :</strong> <span data-no-i18n>${esc(mainStep.subject || '—')}</span></div>`
      + `<div><strong>${esc(T('Échéance', 'Schedule'))} :</strong> ${esc(schedTxt)}</div>`
      + `<div><strong>${esc(T('Relances', 'Follow-ups'))} :</strong> ${activeFollowUps ? esc(T(`${activeFollowUps} relance(s) (arrêt sur réponse ou opposition)`, `${activeFollowUps} follow-up(s) (stops on reply or opt-out)`)) : esc(T('Aucune', 'None'))}</div>`
      + `<div><strong>${esc(T('État après confirmation', 'State after confirmation'))} :</strong> ${esc(nextStateTxt)}</div>`;

    const chk = $('cw-confirm-chk');
    const canConfirm = Boolean(
      active.status === 'draft'
      && caps.can_send_now
      && (elig.eligible_count || 0) > 0
      && mb && !mb.paused
    );
    if (chk) chk.disabled = !canConfirm || confirmBusy;
    if (btn) btn.disabled = !canConfirm || !confirmChecked || confirmBusy;
  }

  function insertVar(varToken) {
    const bodyEl = $('cw-body');
    if (!bodyEl) return;
    const start = bodyEl.selectionStart ?? bodyEl.value.length;
    const end = bodyEl.selectionEnd ?? bodyEl.value.length;
    const before = bodyEl.value.slice(0, start);
    const after = bodyEl.value.slice(end);
    bodyEl.value = before + varToken + after;
    bodyEl.focus();
    bodyEl.setSelectionRange(start + varToken.length, start + varToken.length);
    scheduleSave();
  }

  function render() {
    const c = container();
    if (!c || !active) return;
    c.hidden = false;
    if (listEl()) listEl().hidden = true;

    const isDraft = active.status === 'draft';
    const caps = active.capabilities || {};
    const elig = active.eligibility || {};
    const eligible = elig.eligible || [];
    const excluded = elig.excluded || [];
    const seq = Array.isArray(active.sequence) && active.sequence.length
      ? active.sequence
      : [{step: 1, delay_days: 0, subject: '', body: ''}];
    const mainStep = seq[0];
    const followSteps = seq.slice(1);
    const mailboxes = caps.available_mailboxes || [];
    const blockers = caps.blockers || [];

    const tzList = [...new Set([
      active.scheduled_timezone || caps.default_timezone || 'UTC',
      caps.default_timezone || 'UTC',
      'Africa/Casablanca', 'Europe/Paris', 'Europe/Brussels', 'Europe/Zurich', 'UTC',
    ])];

    const blockersHtml = (isDraft && blockers.length)
      ? `<div class="cw-notice warn" role="alert">`
        + `<strong>${esc(T('Envoi bloqué — votre brouillon est conservé', 'Sending blocked — your draft is preserved'))}</strong>`
        + `<ul style="margin:6px 0 6px 18px;padding:0">${blockers.map(b => `<li>${esc(b.message)}</li>`).join('')}</ul>`
        + `<div class="cw-topbar-left">`
        + (blockers.some(b => b.code === 'no_mailbox_connected')
          ? `<button type="button" class="btn btn-secondary btn-sm" id="cw-goto-inboxes">${esc(T('Configurer une boîte d’envoi', 'Configure a mailbox'))}</button>`
          : '')
        + (blockers.some(b => b.code === 'sending_paused')
          ? `<button type="button" class="btn btn-secondary btn-sm" id="cw-goto-outbox-pause">${esc(T('Voir Messages sortants', 'View Outbound'))}</button>`
          : '')
        + `</div></div>`
      : '';

    const confirmedSummaryHtml = !isDraft
      ? `<div class="cw-card">`
        + `<div class="cw-topbar-left"><h2>${esc(T('État de la campagne', 'Campaign status'))}</h2> ${stateBadge(active.display_state)}</div>`
        + `<div class="cw-notice good" role="status">${esc(
            active.display_state === 'pending_review'
              ? T('Campagne enregistrée en attente de validation dans Messages sortants. Aucun e-mail n’a encore été envoyé.', 'Campaign staged for review in Outbound. No email has been sent yet.')
              : active.display_state === 'scheduled'
                ? T('Campagne planifiée dans la file locale. Aucun e-mail n’a encore été envoyé.', 'Campaign scheduled in the local queue. No email has been sent yet.')
                : active.display_state === 'queued'
                  ? T('Campagne mise en file d’envoi locale (traitement selon vos horaires et plafonds). Aucun envoi n’est annoncé comme réussi avant confirmation du serveur mail.', 'Campaign queued locally (subject to schedule and caps). No send is claimed successful before mail server confirmation.')
                  : T('Suivi mis à jour depuis la file d’envoi locale.', 'Status refreshed from the local send queue.')
          )}</div>`
        + `<div class="cw-counters">`
        + `<span class="cw-kpi"><strong>${active.outbox_counts?.pending_review || 0}</strong> ${esc(T('en attente', 'pending'))}</span>`
        + `<span class="cw-kpi"><strong>${active.outbox_counts?.scheduled || 0}</strong> ${esc(T('planifié(s)', 'scheduled'))}</span>`
        + `<span class="cw-kpi"><strong>${active.outbox_counts?.queued || 0}</strong> ${esc(T('en file', 'queued'))}</span>`
        + `<span class="cw-kpi ok"><strong>${active.outbox_counts?.sent || 0}</strong> ${esc(T('envoyé(s)', 'sent'))}</span>`
        + `<span class="cw-kpi warn"><strong>${active.outbox_counts?.failed || 0}</strong> ${esc(T('échec(s)', 'failed'))}</span>`
        + `</div>`
        + `<div class="cw-topbar-left">`
        + `<button type="button" class="btn btn-primary btn-sm" id="cw-open-outbox">${esc(T('Ouvrir Messages sortants', 'Open Outbound'))}</button>`
        + `<button type="button" class="btn btn-secondary btn-sm" id="cw-back-campaigns-done">${esc(T('Retour aux campagnes', 'Back to campaigns'))}</button>`
        + `</div></div>`
      : '';

    const eligibleListHtml = eligible.length
      ? eligible.map(r => (
        `<div class="cw-rec-item" data-no-i18n>`
        + `<div class="cw-rec-meta"><strong>${esc(r.full_name || r.email)}</strong>`
        + `<span>${esc([r.title, r.company, r.email].filter(Boolean).join(' · '))}</span></div>`
        + (isDraft ? `<button type="button" class="btn btn-ghost btn-sm" data-cw-remove="${esc(r.ref)}" aria-label="${esc(T('Retirer', 'Remove'))} ${esc(r.full_name || r.email)}">${esc(T('Retirer', 'Remove'))}</button>` : '')
        + `</div>`
      )).join('')
      : `<div class="cw-notice warn"><strong>${esc(T('Aucun destinataire éligible', 'No eligible recipients'))}</strong> `
        + `${esc(T('Tous les contacts sélectionnés sont exclus ou sans adresse valide. Revenez à la sélection pour en choisir d’autres.', 'All selected contacts are excluded or lack a valid email. Return to selection to choose others.'))}`
        + `<div style="margin-top:8px"><button type="button" class="btn btn-secondary btn-sm" id="cw-back-selection-empty">${esc(T('Revenir à la sélection', 'Return to selection'))}</button></div></div>`;

    const excludedListHtml = excluded.length
      ? `<details ${eligible.length === 0 ? 'open' : ''}>`
        + `<summary style="cursor:pointer;font-size:var(--fs-caption)">${esc(T(`Voir les ${excluded.length} exclu(s) et motifs`, `View ${excluded.length} excluded and reasons`))}</summary>`
        + `<div class="cw-rec-list" style="margin-top:8px">${excluded.map(r => (
          `<div class="cw-rec-item is-excluded" data-no-i18n>`
          + `<div class="cw-rec-meta"><strong>${esc(r.full_name || r.email || T('Contact sans e-mail', 'No email'))}</strong>`
          + `<span>${esc(r.email || '—')} · ${esc(r.exclusion_reason || r.exclusion_code)}</span></div>`
          + `</div>`
        )).join('')}</div></details>`
      : '';

    const followUpsHtml = followSteps.map((fs, i) => (
      `<div class="cw-followup-card" data-fu-idx="${i}">`
      + `<div class="cw-topbar-left" style="justify-content:space-between">`
      + `<strong>${esc(T(`Relance ${i + 1}`, `Follow-up ${i + 1}`))}</strong>`
      + `<div class="cw-topbar-left"><label style="font-size:var(--fs-caption)">${esc(T('Délai (jours)', 'Delay (days)'))} <input type="number" class="form-input" data-fu-delay min="1" max="60" value="${Number(fs.delay_days || 3)}" style="width:72px"></label>`
      + `<button type="button" class="btn btn-ghost btn-sm" data-fu-remove="${i}">${esc(T('Supprimer', 'Remove'))}</button></div></div>`
      + `<input class="form-input" data-fu-subject maxlength="200" placeholder="${esc(T('Objet de la relance', 'Follow-up subject'))}" value="${esc(fs.subject || '')}">`
      + `<textarea class="form-input" data-fu-body style="min-height:80px">${esc(fs.body || '')}</textarea>`
      + `</div>`
    )).join('');

    c.innerHTML = `<div class="cw-shell">`
      + `<div class="cw-topbar">`
      + `<div class="cw-topbar-left">`
      + `<button type="button" class="btn btn-ghost btn-sm" id="cw-back-campaigns">${esc(T('← Campagnes', '← Campaigns'))}</button>`
      + `<button type="button" class="btn btn-ghost btn-sm" id="cw-back-selection">${esc(T('← Sélection', '← Selection'))}</button>`
      + stateBadge(active.display_state)
      + `<span id="cw-save-status" class="muted" style="font-size:var(--fs-caption)"></span>`
      + `</div>`
      + `<div class="cw-topbar-right">`
      + (isDraft ? `<button type="button" class="btn btn-secondary btn-sm" id="cw-save-btn">${esc(T('Enregistrer le brouillon', 'Save draft'))}</button>` : '')
      + `</div></div>`
      + `<div id="cw-banner" hidden role="alert"></div>`
      + blockersHtml
      + confirmedSummaryHtml
      + `<div class="cw-grid">`
      + `<div style="display:grid;gap:14px">`
      // Editor Card
      + `<div class="cw-card">`
      + `<h2>${esc(T('Paramètres et message', 'Settings and message'))}</h2>`
      + `<div class="cw-row-2">`
      + `<div class="cw-field"><label for="cw-name">${esc(T('Nom de la campagne', 'Campaign name'))}</label><input id="cw-name" class="form-input" maxlength="120" value="${esc(active.name)}" ${isDraft ? '' : 'disabled'}></div>`
      + `<div class="cw-field"><label for="cw-objective">${esc(T('Objectif', 'Objective'))}</label><select id="cw-objective" class="form-input" ${isDraft ? '' : 'disabled'}>`
      + `<option value="commercial" ${active.objective !== 'application' ? 'selected' : ''}>${esc(T('Prospection commerciale', 'Commercial outreach'))}</option>`
      + `<option value="application" ${active.objective === 'application' ? 'selected' : ''}>${esc(T('Candidature spontanée', 'Spontaneous application'))}</option>`
      + `</select></div></div>`
      + `<div class="cw-field"><label for="cw-sender">${esc(T('Expéditeur', 'Sender'))}</label><select id="cw-sender" class="form-input" ${isDraft ? '' : 'disabled'}>`
      + (mailboxes.length
        ? mailboxes.map(m => `<option value="${esc(m.id)}" ${m.id === active.sender_mailbox_id ? 'selected' : ''} ${m.paused ? 'disabled' : ''}>${esc(m.label)}${m.paused ? ' — ' + esc(T('en pause', 'paused')) : ''}</option>`).join('')
        : `<option value="">${esc(T('Aucune boîte connectée', 'No mailbox connected'))}</option>`)
      + `</select></div>`
      + `<div class="cw-field"><label for="cw-subject">${esc(T('Objet', 'Subject'))}</label><input id="cw-subject" class="form-input" maxlength="200" value="${esc(mainStep.subject || '')}" ${isDraft ? '' : 'disabled'}></div>`
      + `<div class="cw-field"><label for="cw-body">${esc(T('Message', 'Message'))}</label>`
      + (isDraft ? `<div class="cw-vars"><span>${esc(T('Insérer :', 'Insert:'))}</span>`
        + `<button type="button" class="btn btn-ghost btn-sm" data-cw-var="{{first_name}}" title="${esc(T('Remplacé proprement si absent (Bonjour,)', 'Cleanly collapsed when missing (Hello,)'))}">{{first_name}}</button>`
        + `<button type="button" class="btn btn-ghost btn-sm" data-cw-var="{{company}}" title="${esc(T('Repli : « votre entreprise »', 'Fallback: "your company"'))}">{{company}}</button>`
        + `<button type="button" class="btn btn-ghost btn-sm" data-cw-var="{{title}}" title="${esc(T('Repli : « votre poste »', 'Fallback: "your role"'))}">{{title}}</button>`
        + `</div>` : '')
      + `<textarea id="cw-body" class="form-input" ${isDraft ? '' : 'disabled'}>${esc(mainStep.body || '')}</textarea>`
      + `<span class="muted">${esc(caps.ai_available ? T('Rédaction IA facultative disponible (aucun appel automatique).', 'Optional AI drafting available (no automatic call).') : T('Fonctionne intégralement sans agent IA.', 'Works completely without an AI agent.'))}</span></div>`
      + `</div>`
      // Schedule & Follow-ups Card
      + `<div class="cw-card">`
      + `<h2>${esc(T('Planification et relances', 'Schedule and follow-ups'))}</h2>`
      + `<div class="cw-topbar-left">`
      + `<label style="font-size:var(--fs-caption)"><input type="radio" name="cw-schedule-mode" value="immediate" ${active.schedule_mode !== 'scheduled' ? 'checked' : ''} ${isDraft ? '' : 'disabled'}> ${esc(T('Envoi immédiat', 'Immediate'))}</label>`
      + `<label style="font-size:var(--fs-caption)"><input type="radio" name="cw-schedule-mode" value="scheduled" ${active.schedule_mode === 'scheduled' ? 'checked' : ''} ${isDraft ? '' : 'disabled'}> ${esc(T('Planifier', 'Schedule'))}</label>`
      + `</div>`
      + `<div class="cw-row-2" id="cw-schedule-fields" ${active.schedule_mode === 'scheduled' ? '' : 'hidden'}>`
      + `<div class="cw-field"><label for="cw-scheduled-local">${esc(T('Date et heure', 'Date and time'))}</label><input id="cw-scheduled-local" type="datetime-local" class="form-input" value="${esc(active.scheduled_local || '')}" ${isDraft ? '' : 'disabled'}></div>`
      + `<div class="cw-field"><label for="cw-scheduled-tz">${esc(T('Fuseau horaire', 'Time zone'))}</label><select id="cw-scheduled-tz" class="form-input" ${isDraft ? '' : 'disabled'}>${tzList.map(tz => `<option value="${esc(tz)}" ${tz === active.scheduled_timezone ? 'selected' : ''}>${esc(tz)}</option>`).join('')}</select></div>`
      + `</div>`
      + `<label style="font-size:var(--fs-caption)"><input type="checkbox" id="cw-followups-toggle" ${active.follow_ups_enabled ? 'checked' : ''} ${isDraft && caps.follow_ups_supported ? '' : 'disabled'}> ${esc(T('Activer des relances automatiques (arrêt sur réponse ou opposition)', 'Enable follow-ups (stops on reply or opt-out)'))}</label>`
      + `<div id="cw-followups-wrap" ${active.follow_ups_enabled ? '' : 'hidden'} style="display:grid;gap:8px">`
      + `<div id="cw-followups-list" style="display:grid;gap:8px">${followUpsHtml}</div>`
      + (isDraft && followSteps.length < 3 ? `<button type="button" class="btn btn-secondary btn-sm" id="cw-add-followup">${esc(T('+ Ajouter une relance', '+ Add follow-up'))}</button>` : '')
      + `</div>`
      + `<div class="cw-notice">`
      + `<div><strong>${esc(T('Mode actuel', 'Current mode'))} :</strong> ${esc(caps.require_approval ? T('Validation manuelle requise dans Messages sortants', 'Manual review required in Outbound') : T('Envoi automatique (après votre confirmation ci-dessous)', 'Autopilot (after your confirmation below)'))}</div>`
      + `<div><strong>${esc(T('Plafond quotidien', 'Daily cap'))} :</strong> ${caps.sent_today || 0} / ${caps.daily_cap || 0}</div>`
      + (caps.pc_must_stay_active ? `<div>${esc(T('Ce PC et Lodége Prospection doivent rester actifs pour exécuter les envois planifiés.', 'This PC and Lodége Prospection must stay active to process scheduled sends.'))}</div>` : '')
      + `</div></div>`
      + `</div>`
      // Right Column: Recipients, Preview & Confirm
      + `<div style="display:grid;gap:14px">`
      + `<div class="cw-card">`
      + `<h2>${esc(T('Destinataires et vérifications', 'Recipients and checks'))}</h2>`
      + `<div class="cw-counters">`
      + `<span class="cw-kpi"><strong>${elig.selected_count || 0}</strong> ${esc(T('sélectionné(s)', 'selected'))}</span>`
      + `<span class="cw-kpi ok"><strong>${elig.eligible_count || 0}</strong> ${esc(T('éligible(s)', 'eligible'))}</span>`
      + `<span class="cw-kpi warn"><strong>${elig.excluded_count || 0}</strong> ${esc(T('exclu(s)', 'excluded'))}</span>`
      + `</div>`
      + `<div class="cw-rec-list">${eligibleListHtml}</div>`
      + excludedListHtml
      + `</div>`
      + `<div class="cw-card">`
      + `<div class="cw-topbar-left" style="justify-content:space-between">`
      + `<h2>${esc(T('Aperçu par personne', 'Per-person preview'))}</h2>`
      + `<div class="cw-topbar-left">`
      + `<button type="button" class="btn btn-ghost btn-sm" id="cw-pv-prev">←</button>`
      + `<span id="cw-preview-who" class="muted" style="font-size:var(--fs-caption)"></span>`
      + `<button type="button" class="btn btn-ghost btn-sm" id="cw-pv-next">→</button>`
      + `</div></div>`
      + `<div class="cw-preview-box" id="cw-preview-box"></div>`
      + `</div>`
      + (isDraft
        ? `<div class="cw-confirm-box">`
          + `<h3>${esc(T('Récapitulatif et confirmation', 'Summary and confirmation'))}</h3>`
          + `<div class="cw-confirm-recap" id="cw-confirm-recap"></div>`
          + `<label style="display:flex;gap:8px;align-items:flex-start;font-size:var(--fs-caption);cursor:pointer">`
          + `<input type="checkbox" id="cw-confirm-chk" style="margin-top:2px"> `
          + `<span>${esc(T(`Je confirme la mise en envoi de cette campagne pour ces ${elig.eligible_count || 0} destinataire(s) éligible(s).`, `I confirm staging this campaign for these ${elig.eligible_count || 0} eligible recipient(s).`))}</span></label>`
          + `<button type="button" class="btn btn-primary" id="cw-confirm-btn" disabled>${esc(T('Confirmer la mise en envoi', 'Confirm staging'))}</button>`
          + `</div>`
        : '')
      + `</div></div></div>`;

    bindEvents();
    renderBannerOnly();
    updateRecapOnly();
    renderPreviewOnly();
  }

  function bindEvents() {
    $('cw-back-campaigns')?.addEventListener('click', () => close());
    $('cw-back-campaigns-done')?.addEventListener('click', () => close());
    const goBackSel = () => {
      close();
      if (typeof onReturnSelection === 'function') onReturnSelection();
      else if (window.sellbirdProspection?.returnToSelection) window.sellbirdProspection.returnToSelection();
      else if (typeof goTab === 'function') goTab('directory');
    };
    $('cw-back-selection')?.addEventListener('click', goBackSel);
    $('cw-back-selection-empty')?.addEventListener('click', goBackSel);
    $('cw-open-outbox')?.addEventListener('click', () => { if (typeof goTab === 'function') goTab('outbox'); });
    $('cw-goto-inboxes')?.addEventListener('click', () => {
      returnDraftId = active?.campaign_id || '';
      if (typeof goTab === 'function') goTab('inboxes');
    });
    $('cw-goto-outbox-pause')?.addEventListener('click', () => {
      returnDraftId = active?.campaign_id || '';
      if (typeof goTab === 'function') goTab('outbox');
    });

    $('cw-save-btn')?.addEventListener('click', () => saveNow(false));
    ['cw-name', 'cw-objective', 'cw-sender', 'cw-subject', 'cw-body', 'cw-scheduled-local', 'cw-scheduled-tz'].forEach(id => {
      const el = $(id);
      if (!el) return;
      el.addEventListener(el.tagName === 'SELECT' || el.type === 'datetime-local' ? 'change' : 'input', scheduleSave);
    });
    document.querySelectorAll('input[name="cw-schedule-mode"]').forEach(r => {
      r.addEventListener('change', () => {
        if ($('cw-schedule-fields')) $('cw-schedule-fields').hidden = r.value !== 'scheduled' || !r.checked;
        scheduleSave();
      });
    });
    $('cw-followups-toggle')?.addEventListener('change', ev => {
      if ($('cw-followups-wrap')) $('cw-followups-wrap').hidden = !ev.target.checked;
      scheduleSave();
    });
    $('cw-add-followup')?.addEventListener('click', async () => {
      await saveNow(true);
      if (!active) return;
      const nextSeq = [...(active.sequence || [])];
      if (nextSeq.length >= 4) return;
      nextSeq.push({
        step: nextSeq.length + 1,
        delay_days: 3,
        subject: nextSeq[0]?.subject || '',
        body: lang() === 'en'
          ? 'Hello {{first_name}},\n\nFollowing up briefly on my previous message for {{company}}.\n\nBest regards,'
          : 'Bonjour {{first_name}},\n\nJe me permets une courte relance suite à mon précédent message pour {{company}}.\n\nBien cordialement,',
      });
      active = await apiJson(`/api/campaigns/${encodeURIComponent(active.campaign_id)}/workbench`, jsonReq('PATCH', {sequence: nextSeq, follow_ups_enabled: true}));
      resetConfirmState();
      render();
      loadPreview(previewIdx, true);
    });
    document.querySelectorAll('[data-fu-remove]').forEach(btn => {
      btn.addEventListener('click', async () => {
        const idx = Number(btn.dataset.fuRemove);
        await saveNow(true);
        if (!active) return;
        const nextSeq = [...(active.sequence || [])];
        nextSeq.splice(idx + 1, 1);
        active = await apiJson(`/api/campaigns/${encodeURIComponent(active.campaign_id)}/workbench`, jsonReq('PATCH', {sequence: nextSeq}));
        resetConfirmState();
        render();
        loadPreview(previewIdx, true);
      });
    });
    document.querySelectorAll('[data-fu-delay], [data-fu-subject], [data-fu-body]').forEach(el => {
      el.addEventListener('input', scheduleSave);
    });
    document.querySelectorAll('[data-cw-var]').forEach(btn => {
      btn.addEventListener('click', () => insertVar(btn.dataset.cwVar));
    });
    document.querySelectorAll('[data-cw-remove]').forEach(btn => {
      btn.addEventListener('click', async () => {
        const ref = btn.dataset.cwRemove;
        try {
          active = await apiJson(`/api/campaigns/${encodeURIComponent(active.campaign_id)}/recipients/${encodeURIComponent(ref)}`, {method: 'DELETE'});
          resetConfirmState();
          previewIdx = 0;
          render();
          loadPreview(0, true);
        } catch (e) {
          statusBanner = {msg: e.message, tone: 'bad'};
          renderBannerOnly();
        }
      });
    });
    $('cw-pv-prev')?.addEventListener('click', () => loadPreview(previewIdx - 1));
    $('cw-pv-next')?.addEventListener('click', () => loadPreview(previewIdx + 1));
    $('cw-confirm-chk')?.addEventListener('change', ev => {
      confirmChecked = Boolean(ev.target.checked);
      updateRecapOnly();
    });
    $('cw-confirm-btn')?.addEventListener('click', async () => {
      if (confirmBusy || !active || !confirmChecked) return;
      confirmBusy = true;
      updateRecapOnly();
      try {
        // Flush any pending unsaved edit first and refuse stale confirmation if hash moved
        clearTimeout(saveTimer);
        if (!confirmIdemKey) {
          confirmIdemKey = 'cfm-' + Date.now() + '-' + Math.random().toString(36).slice(2, 10);
        }
        const res = await apiJson(
          `/api/campaigns/${encodeURIComponent(active.campaign_id)}/confirm`,
          jsonReq('POST', {
            confirm: true,
            confirmation_hash: active.confirmation_hash,
            idempotency_key: confirmIdemKey,
            lang: lang(),
          }),
        );
        statusBanner = {
          msg: res.display_state === 'pending_review'
            ? T(`${res.staged_messages} message(s) placé(s) en attente de validation dans Messages sortants.`, `${res.staged_messages} message(s) staged for review in Outbound.`)
            : T(`${res.staged_messages} message(s) mis en file d’envoi locale.`, `${res.staged_messages} message(s) queued locally.`),
          tone: 'good',
        };
        active = await apiJson(`/api/campaigns/${encodeURIComponent(active.campaign_id)}/workbench`);
        render();
        loadPreview(0, true);
        if (typeof window.scrollTo === 'function') window.scrollTo({top: 0, behavior: 'auto'});
        container()?.scrollIntoView?.({block: 'start'});
      } catch (e) {
        if (e.data?.error === 'confirmation_stale') {
          active = await apiJson(`/api/campaigns/${encodeURIComponent(active.campaign_id)}/workbench`).catch(() => active);
          resetConfirmState();
          statusBanner = {msg: e.message, tone: 'warn'};
          render();
          loadPreview(0, true);
        } else {
          statusBanner = {msg: e.message, tone: 'bad'};
          renderBannerOnly();
        }
      } finally {
        confirmBusy = false;
        updateRecapOnly();
      }
    });
  }

  async function openDraft(campaignId, opts = {}) {
    if (!campaignId) return;
    onReturnSelection = typeof opts.onReturnSelection === 'function' ? opts.onReturnSelection : null;
    if (typeof goTab === 'function' && !document.querySelector('#campaigns.active')) {
      goTab('campaigns');
    }
    statusBanner = null;
    confirmChecked = false;
    confirmIdemKey = '';
    previewIdx = 0;
    try {
      active = await apiJson(`/api/campaigns/${encodeURIComponent(campaignId)}/workbench`);
      render();
      await loadPreview(0, true);
    } catch (e) {
      const c = container();
      if (c) {
        c.hidden = false;
        c.innerHTML = `<div class="cw-notice bad">${esc(e.message)}</div>`;
      }
    }
  }

  window.sellbirdCampaignWorkbench = {
    openDraft,
    close,
    isOpen,
    consumeReturnDraftId: () => {
      const id = returnDraftId;
      returnDraftId = '';
      return id;
    },
  };
})();
