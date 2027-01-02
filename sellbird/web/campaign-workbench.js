// Lodége Prospection — Unified Campaign Workbench Editor (Mission 17 + 21E)
// Connects strictly to /api/campaigns/{id}/* and /api/campaign-templates backed by the single native Outbox/Sender engine.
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
    paused: ['En pause', 'Paused', 'warn'],
    cancelled: ['Annulée', 'Cancelled', 'bad'],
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
  let cancelConfirmOpen = false;
  let lifecycleBusy = false;
  let returnDraftId = '';
  let onReturnSelection = null;
  let templatesCache = [];
  let tplFilterObj = '';
  let tplSelectedId = '';
  let tplTriggerEl = null;
  let lastFocusedFieldId = 'cw-body';

  function container() { return $('cw-container'); }
  function listEl() { return $('campaigns-list'); }
  function toolbarEl() { return $('campaigns-toolbar'); }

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
    cancelConfirmOpen = false;
    const c = container();
    if (c) { c.hidden = true; c.replaceChildren(); }
    if (toolbarEl()) toolbarEl().hidden = false;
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

  function fmtRate(pct) {
    if (pct === null || pct === undefined) return '—';
    return `${pct} %`;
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
      ab_test_enabled: Boolean($('cw-ab-toggle')?.checked),
      subject_b: ($('cw-subject-b')?.value || '').trim(),
      sequence: seq,
    };
  }

  async function saveNow(quiet = false) {
    if (!active || active.status !== 'draft') return null;
    clearTimeout(saveTimer);
    const updates = collectFormUpdates();
    if (!updates) return null;
    try {
      const prevObj = active.objective;
      const updated = await apiJson(`/api/campaigns/${encodeURIComponent(active.campaign_id)}/workbench`, jsonReq('PATCH', updates));
      active = updated;
      const saveSt = $('cw-save-status');
      if (saveSt && !quiet) saveSt.textContent = T('Brouillon enregistré.', 'Draft saved.');
      if (prevObj !== active.objective) {
        populateTemplateSelect();
      }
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

  async function loadTemplates(objective = '') {
    try {
      const qs = new URLSearchParams({lang: lang()});
      if (objective) qs.set('objective', objective);
      const data = await apiJson(`/api/campaign-templates?${qs.toString()}`);
      templatesCache = Array.isArray(data.templates) ? data.templates : [];
      return templatesCache;
    } catch (_e) {
      return templatesCache;
    }
  }

  function populateTemplateSelect() {
    const sel = $('cw-template-select');
    if (!sel || !active) return;
    const obj = $('cw-objective')?.value || active.objective || 'commercial';
    const matching = templatesCache.filter(t => !obj || t.objective === obj);
    const list = matching.length ? matching : templatesCache;
    const prev = sel.value;
    sel.innerHTML = `<option value="">${esc(T('Choisir un modèle…', 'Choose a template…'))}</option>`
      + list.map(t => `<option value="${esc(t.id)}">${esc(t.name)}${t.modified ? ' (' + esc(T('modifié', 'edited')) + ')' : (!t.builtin ? ' (' + esc(T('perso', 'custom')) + ')' : '')}</option>`).join('');
    if (prev && list.some(t => t.id === prev)) sel.value = prev;
  }

  function applyTemplateToDraft(tpl) {
    if (!tpl || !active || active.status !== 'draft') return;
    if ($('cw-subject')) $('cw-subject').value = tpl.subject || '';
    if ($('cw-body')) $('cw-body').value = tpl.body || '';
    if ($('cw-objective') && (tpl.objective === 'commercial' || tpl.objective === 'application')) {
      $('cw-objective').value = tpl.objective;
    }
    resetConfirmState();
    statusBanner = {
      msg: T(`Modèle « ${tpl.name} » appliqué au brouillon.`, `Template "${tpl.name}" applied to draft.`),
      tone: 'good',
    };
    renderBannerOnly();
    saveNow(false);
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
      const variantBadge = s.ab_variant
        ? ` <span class="sc-badge accent">${esc(T(`Variante ${s.ab_variant}`, `Variant ${s.ab_variant}`))}</span>`
        : '';
      const warn = (s.leftover_tags || []).length
        ? `<div class="cw-notice warn">${esc(T('Variables non reconnues détectées : ', 'Unrecognized tags detected: '))}${esc(s.leftover_tags.join(', '))}</div>`
        : '';
      const gateWarn = (s.gate_warnings || []).length
        ? `<div class="cw-notice warn">${esc(T('Vérification avant envoi : ', 'Pre-send check: '))}${esc(s.gate_warnings.join(' · '))}</div>`
        : '';
      return `<div>`
        + (steps.length > 1 || s.ab_variant
          ? `<div class="muted" style="font-size:var(--fs-caption);margin-bottom:4px">${s.step === 1 ? esc(T('Message principal', 'Initial email')) : esc(T(`Relance ${s.step - 1} (+${s.delay_days} j)`, `Follow-up ${s.step - 1} (+${s.delay_days} d)`))}${variantBadge}</div>`
          : '')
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
    const abTxt = active.ab_test_enabled
      ? (active.subject_b
        ? T(`Oui (A : « ${mainStep.subject || '—'} » / B : « ${active.subject_b} »)`, `Yes (A: "${mainStep.subject || '—'}" / B: "${active.subject_b}")`)
        : T('Activé — variante B manquante', 'Enabled — variant B missing'))
      : T('Non', 'No');
    recap.innerHTML =
      `<div><strong>${esc(T('Expéditeur', 'Sender'))} :</strong> <span data-no-i18n>${esc(senderTxt)}</span></div>`
      + `<div><strong>${esc(T('Destinataires éligibles', 'Eligible recipients'))} :</strong> ${elig.eligible_count || 0} (${T('exclus', 'excluded')} : ${elig.excluded_count || 0})</div>`
      + `<div><strong>${esc(T('Objet', 'Subject'))} :</strong> <span data-no-i18n>${esc(mainStep.subject || '—')}</span></div>`
      + `<div><strong>${esc(T('Test A/B d’objet', 'A/B subject test'))} :</strong> <span data-no-i18n>${esc(abTxt)}</span></div>`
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
    const allowed = new Set(['cw-subject', 'cw-subject-b', 'cw-body']);
    const targetId = allowed.has(lastFocusedFieldId) ? lastFocusedFieldId : 'cw-body';
    const field = $(targetId) || $('cw-body');
    if (!field || field.disabled) return;
    const start = field.selectionStart ?? field.value.length;
    const end = field.selectionEnd ?? field.value.length;
    field.value = field.value.slice(0, start) + varToken + field.value.slice(end);
    field.focus();
    field.setSelectionRange(start + varToken.length, start + varToken.length);
    scheduleSave();
  }

  function renderStageBarHtml(status, caps) {
    const isDraft = status === 'draft';
    const isCancelled = status === 'cancelled';
    const isPaused = status === 'paused';
    const modeLabel = caps.require_approval
      ? T('Validation manuelle requise avant envoi', 'Manual approval required before send')
      : T('Envoi automatique (après confirmation)', 'Autopilot (after confirmation)');
    return `<div class="cw-stage-bar" role="list" aria-label="${esc(T('Étapes de la campagne', 'Campaign stages'))}">`
      + `<div class="cw-stage-pill ${isDraft ? 'is-active' : (isCancelled ? 'is-cancelled' : 'is-done')}" role="listitem">`
      + `<strong>${esc(T('1. Préparation (brouillon)', '1. Preparation (draft)'))}</strong>`
      + `<span>${esc(isDraft ? T('Édition libre · aucun envoi', 'Editable · zero sending') : T('Verrouillé après engagement', 'Locked after staging'))}</span></div>`
      + `<div class="cw-stage-pill ${isCancelled ? 'is-cancelled' : (isDraft ? '' : 'is-done')}" role="listitem">`
      + `<strong>${esc(T('2. Confirmation explicite', '2. Explicit confirmation'))}</strong>`
      + `<span>${esc(isCancelled ? T('Campagne annulée définitivement', 'Campaign permanently cancelled') : (isDraft ? T('En attente de votre case de confirmation', 'Waiting for your confirmation checkbox') : T('Confirmation enregistrée', 'Confirmation recorded')))}</span></div>`
      + `<div class="cw-stage-pill ${isCancelled ? 'is-cancelled' : (isPaused ? 'is-active' : (!isDraft ? 'is-active' : ''))}" role="listitem">`
      + `<strong>${esc(T('3. Mode d’approbation / File', '3. Approval mode / Queue'))}</strong>`
      + `<span>${esc(isPaused ? T('En pause · file conservée', 'Paused · queue preserved') : modeLabel)}</span></div>`
      + `</div>`;
  }

  function renderStepStatsHtml(stepStats) {
    const steps = Array.isArray(stepStats?.steps) ? stepStats.steps : [];
    if (!steps.length) return '';
    const rowsHtml = steps.map(s => {
      const waitCount = (s.pending_review || 0) + (s.scheduled || 0) + (s.queued || 0) + (s.sending || 0);
      const stopCount = (s.opted_out || 0) + (s.bounced || 0);
      const stepLabel = s.step === 1
        ? T('Étape 1 (initial)', 'Step 1 (initial)')
        : T(`Relance ${s.step - 1} (+${s.delay_days} j)`, `Follow-up ${s.step - 1} (+${s.delay_days} d)`);
      return `<tr>`
        + `<td><strong>${esc(stepLabel)}</strong></td>`
        + `<td>${s.unique_recipients_sent || 0}</td>`
        + `<td>${waitCount}</td>`
        + `<td>${s.failed || 0} / ${s.cancelled || 0}</td>`
        + `<td>${s.replied || 0}</td>`
        + `<td><strong>${esc(fmtRate(s.reply_rate_pct))}</strong></td>`
        + `<td>${stopCount}</td>`
        + `</tr>`;
    }).join('');
    const ab = stepStats?.ab_test;
    const abHtml = ab?.enabled && ab.variants
      ? `<div style="display:grid;gap:6px;margin-top:8px">`
        + `<strong>${esc(T('Comparaison A/B d’objet (étape 1)', 'A/B subject comparison (step 1)'))}</strong>`
        + `<div class="cw-step-stats-wrap"><table class="cw-step-stats-table">`
        + `<thead><tr><th>${esc(T('Variante', 'Variant'))}</th><th>${esc(T('Objet', 'Subject'))}</th><th>${esc(T('Envoyés', 'Sent'))}</th><th>${esc(T('Réponses', 'Replies'))}</th><th>${esc(T('Taux', 'Rate'))}</th><th>${esc(T('Stop / rebond', 'Opt-out / bounce'))}</th></tr></thead>`
        + `<tbody>${['A', 'B'].map(k => {
          const v = ab.variants[k] || {};
          return `<tr><td><span class="sc-badge ${k === 'A' ? 'accent' : ''}">${k}</span></td>`
            + `<td data-no-i18n>${esc(v.subject || '—')}</td>`
            + `<td>${v.unique_recipients_sent || 0}</td>`
            + `<td>${v.replied || 0}</td>`
            + `<td><strong>${esc(fmtRate(v.reply_rate_pct))}</strong></td>`
            + `<td>${(v.opted_out || 0) + (v.bounced || 0)}</td></tr>`;
        }).join('')}</tbody></table></div>`
        + (ab.sample_warning ? `<div class="cw-notice warn">${esc(ab.sample_warning)}</div>` : '')
        + `</div>`
      : '';
    return `<div class="cw-card" id="cw-step-stats-card">`
      + `<h2>${esc(T('Statistiques par étape', 'Per-step statistics'))}</h2>`
      + `<div class="cw-step-stats-wrap"><table class="cw-step-stats-table">`
      + `<thead><tr>`
      + `<th>${esc(T('Étape', 'Step'))}</th>`
      + `<th>${esc(T('Envoyés', 'Sent'))}</th>`
      + `<th>${esc(T('Attente / plan.', 'Wait / sched.'))}</th>`
      + `<th>${esc(T('Échecs / ann.', 'Fail / cancel.'))}</th>`
      + `<th>${esc(T('Réponses', 'Replies'))}</th>`
      + `<th>${esc(T('Taux rép.', 'Reply rate'))}</th>`
      + `<th>${esc(T('Stop / reb.', 'Opt-out / bnc.'))}</th>`
      + `</tr></thead><tbody>${rowsHtml}</tbody></table></div>`
      + `<span class="muted">${esc(T('Dénominateur : réponses / destinataires uniques envoyés sur l’étape (« — » si 0 envoyé). Aucun pixel d’ouverture.', 'Denominator: replies / unique recipients sent on this step ("—" if 0 sent). Zero open-tracking pixels.'))}</span>`
      + abHtml
      + `</div>`;
  }

  function renderCancelConfirmHtml(isDraft) {
    if (!cancelConfirmOpen) return '';
    return `<div class="cw-cancel-confirm" id="cw-cancel-confirm-box" role="alertdialog" aria-labelledby="cw-cancel-confirm-title">`
      + `<strong id="cw-cancel-confirm-title">${esc(isDraft ? T('Annuler définitivement ce brouillon ?', 'Permanently cancel this draft?') : T('Annuler définitivement cette campagne ?', 'Permanently cancel this campaign?'))}</strong>`
      + `<span>${esc(isDraft
        ? T('Le brouillon sera marqué comme annulé et ne pourra plus être confirmé. Utilisez « Enregistrer » pour le garder en préparation.', 'The draft will be marked cancelled and cannot be confirmed anymore.')
        : T('Contrairement à la pause, l’annulation est définitive : tous les messages en attente, planifiés ou en file seront annulés et aucun autre e-mail ne partira.', 'Unlike pausing, cancellation is permanent: all pending, scheduled, or queued messages will be cancelled and no further email will be sent.'))}</span>`
      + `<div class="cw-topbar-left">`
      + `<button type="button" class="btn btn-primary btn-sm" id="cw-cancel-confirm-yes" ${lifecycleBusy ? 'disabled' : ''}>${esc(T('Confirmer l’annulation définitive', 'Confirm permanent cancellation'))}</button>`
      + `<button type="button" class="btn btn-secondary btn-sm" id="cw-cancel-confirm-no" ${lifecycleBusy ? 'disabled' : ''}>${esc(T('Conserver', 'Keep'))}</button>`
      + `</div></div>`;
  }

  function render() {
    const c = container();
    if (!c || !active) return;
    c.hidden = false;
    if (toolbarEl()) toolbarEl().hidden = true;
    if (listEl()) listEl().hidden = true;

    const isDraft = active.status === 'draft';
    const isActive = active.status === 'active';
    const isPaused = active.status === 'paused';
    const isCancelled = active.status === 'cancelled';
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
        + `<div class="cw-notice ${isCancelled ? 'bad' : (isPaused ? 'warn' : 'good')}" role="status">${esc(
            isCancelled
              ? T('Campagne annulée définitivement — aucun autre e-mail ne partira. Les messages déjà envoyés restent consignés dans l’historique.', 'Campaign permanently cancelled — no further email will be sent. Previously sent messages remain recorded in history.')
              : isPaused
                ? T('Campagne en pause — les messages en file sont conservés et aucun envoi ne partira tant que vous ne reprenez pas.', 'Campaign paused — queued messages are preserved and nothing sends until you resume.')
                : active.display_state === 'pending_review'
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
        + `<span class="cw-kpi"><strong>${active.outbox_counts?.cancelled || 0}</strong> ${esc(T('annulé(s)', 'cancelled'))}</span>`
        + `</div>`
        + `<div class="cw-lifecycle-bar">`
        + (isActive ? `<button type="button" class="btn btn-secondary btn-sm" id="cw-pause-btn" ${lifecycleBusy ? 'disabled' : ''}>${esc(T('Mettre en pause', 'Pause campaign'))}</button>` : '')
        + (isPaused ? `<button type="button" class="btn btn-primary btn-sm" id="cw-resume-btn" ${lifecycleBusy ? 'disabled' : ''}>${esc(T('Reprendre', 'Resume'))}</button>` : '')
        + ((isActive || isPaused) ? `<button type="button" class="btn btn-ghost btn-sm" id="cw-cancel-btn" ${lifecycleBusy ? 'disabled' : ''}>${esc(isPaused ? T('Annuler définitivement', 'Cancel permanently') : T('Annuler la campagne', 'Cancel campaign'))}</button>` : '')
        + `<button type="button" class="btn btn-primary btn-sm" id="cw-open-outbox">${esc(T('Ouvrir Messages sortants', 'Open Outbound'))}</button>`
        + `<button type="button" class="btn btn-secondary btn-sm" id="cw-back-campaigns-done">${esc(T('Retour aux campagnes', 'Back to campaigns'))}</button>`
        + `</div>`
        + renderCancelConfirmHtml(false)
        + `</div>`
        + renderStepStatsHtml(active.step_stats)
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
      + `<div class="cw-topbar-left"><label style="font-size:var(--fs-caption)">${esc(T('Délai (jours)', 'Delay (days)'))} <input type="number" class="form-input" data-fu-delay min="1" max="60" value="${Number(fs.delay_days || 3)}" style="width:72px" ${isDraft ? '' : 'disabled'}></label>`
      + (isDraft ? `<button type="button" class="btn btn-ghost btn-sm" data-fu-remove="${i}">${esc(T('Supprimer', 'Remove'))}</button>` : '')
      + `</div></div>`
      + `<input class="form-input" data-fu-subject maxlength="200" placeholder="${esc(T('Objet de la relance', 'Follow-up subject'))}" value="${esc(fs.subject || '')}" ${isDraft ? '' : 'disabled'}>`
      + `<textarea class="form-input" data-fu-body style="min-height:80px" ${isDraft ? '' : 'disabled'}>${esc(fs.body || '')}</textarea>`
      + `</div>`
    )).join('');

    const templateBarHtml = isDraft
      ? `<div class="cw-tpl-bar">`
        + `<label for="cw-template-select" style="font-size:var(--fs-caption);font-weight:600">${esc(T('Modèle :', 'Template:'))}</label>`
        + `<select id="cw-template-select" class="form-input"></select>`
        + `<button type="button" class="btn btn-secondary btn-sm" id="cw-template-apply">${esc(T('Appliquer', 'Apply'))}</button>`
        + `<button type="button" class="btn btn-ghost btn-sm" id="cw-template-save-as">${esc(T('Enregistrer comme modèle', 'Save as template'))}</button>`
        + `<button type="button" class="btn btn-ghost btn-sm" id="cw-template-manage">${esc(T('Gérer / modifier', 'Manage / edit'))}</button>`
        + `</div>`
      : '';

    c.innerHTML = `<div class="cw-shell">`
      + `<div class="cw-topbar">`
      + `<div class="cw-topbar-left">`
      + `<button type="button" class="btn btn-ghost btn-sm" id="cw-back-campaigns">${esc(T('← Campagnes', '← Campaigns'))}</button>`
      + `<button type="button" class="btn btn-ghost btn-sm" id="cw-back-selection">${esc(T('← Sélection', '← Selection'))}</button>`
      + stateBadge(active.display_state)
      + `<span id="cw-save-status" class="muted" style="font-size:var(--fs-caption)"></span>`
      + `</div>`
      + `<div class="cw-topbar-right">`
      + (isDraft ? `<button type="button" class="btn btn-ghost btn-sm" id="cw-cancel-btn" ${lifecycleBusy ? 'disabled' : ''}>${esc(T('Annuler le brouillon', 'Cancel draft'))}</button>` : '')
      + (isDraft ? `<button type="button" class="btn btn-secondary btn-sm" id="cw-save-btn">${esc(T('Enregistrer le brouillon', 'Save draft'))}</button>` : '')
      + `</div></div>`
      + renderStageBarHtml(active.status, caps)
      + (isDraft ? renderCancelConfirmHtml(true) : '')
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
      + templateBarHtml
      + `<div class="cw-field"><label for="cw-sender">${esc(T('Expéditeur', 'Sender'))}</label><select id="cw-sender" class="form-input" ${isDraft ? '' : 'disabled'}>`
      + (mailboxes.length
        ? mailboxes.map(m => `<option value="${esc(m.id)}" ${m.id === active.sender_mailbox_id ? 'selected' : ''} ${m.paused ? 'disabled' : ''}>${esc(m.label)}${m.paused ? ' — ' + esc(T('en pause', 'paused')) : ''}</option>`).join('')
        : `<option value="">${esc(T('Aucune boîte connectée', 'No mailbox connected'))}</option>`)
      + `</select></div>`
      + `<div class="cw-field"><label for="cw-subject">${esc(T('Objet', 'Subject'))}${active.ab_test_enabled ? ' (A)' : ''}</label><input id="cw-subject" class="form-input" maxlength="200" value="${esc(mainStep.subject || '')}" ${isDraft ? '' : 'disabled'}></div>`
      + `<div class="cw-ab-box">`
      + `<label style="display:flex;gap:8px;align-items:center;cursor:pointer;font-weight:600">`
      + `<input type="checkbox" id="cw-ab-toggle" ${active.ab_test_enabled ? 'checked' : ''} ${isDraft ? '' : 'disabled'}> `
      + `<span>${esc(T('Tester un deuxième objet (A/B)', 'Test a second subject (A/B)'))}</span></label>`
      + `<div id="cw-ab-wrap" ${active.ab_test_enabled ? '' : 'hidden'} style="display:grid;gap:6px">`
      + `<div class="cw-field"><label for="cw-subject-b">${esc(T('Objet — Variante B', 'Subject — Variant B'))}</label><input id="cw-subject-b" class="form-input" maxlength="200" value="${esc(active.subject_b || '')}" placeholder="${esc(T('Ex. Question rapide sur {{company}}', 'e.g. Quick question about {{company}}'))}" ${isDraft ? '' : 'disabled'}></div>`
      + `<span class="muted">${esc(T('Répartition équilibrée 50/50 sur l’étape 1. Comparaison basée sur les réponses réelles (aucun pixel d’ouverture). En dessous de 20 destinataires, l’écart reste indicatif.', 'Balanced 50/50 split on step 1. Compared using real replies (zero open-tracking pixels). Under 20 recipients, results are indicative only.'))}</span>`
      + `</div></div>`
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

    populateTemplateSelect();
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

    ['cw-subject', 'cw-subject-b', 'cw-body'].forEach(id => {
      $(id)?.addEventListener('focus', () => { lastFocusedFieldId = id; });
    });

    $('cw-save-btn')?.addEventListener('click', () => saveNow(false));
    ['cw-name', 'cw-objective', 'cw-sender', 'cw-subject', 'cw-subject-b', 'cw-body', 'cw-scheduled-local', 'cw-scheduled-tz'].forEach(id => {
      const el = $(id);
      if (!el) return;
      el.addEventListener(el.tagName === 'SELECT' || el.type === 'datetime-local' ? 'change' : 'input', scheduleSave);
    });
    $('cw-ab-toggle')?.addEventListener('change', ev => {
      if ($('cw-ab-wrap')) $('cw-ab-wrap').hidden = !ev.target.checked;
      scheduleSave();
    });
    $('cw-template-apply')?.addEventListener('click', () => {
      const tid = $('cw-template-select')?.value || '';
      const tpl = templatesCache.find(t => t.id === tid);
      if (tpl) applyTemplateToDraft(tpl);
    });
    $('cw-template-manage')?.addEventListener('click', e => {
      openTemplatesModal(active?.objective || '', e.currentTarget);
    });
    $('cw-template-save-as')?.addEventListener('click', e => {
      openTemplatesModal(active?.objective || '', e.currentTarget, {
        prefill: {
          id: '',
          name: ($('cw-name')?.value || '').trim() || T('Modèle personnalisé', 'Custom template'),
          objective: $('cw-objective')?.value || active?.objective || 'commercial',
          subject: ($('cw-subject')?.value || '').trim(),
          body: $('cw-body')?.value || '',
        },
      });
    });

    $('cw-pause-btn')?.addEventListener('click', async () => {
      if (!active || lifecycleBusy) return;
      lifecycleBusy = true;
      render();
      try {
        active = await apiJson(`/api/campaigns/${encodeURIComponent(active.campaign_id)}/pause`, jsonReq('POST', {}));
        statusBanner = {
          msg: T('Campagne mise en pause. Les messages en file sont conservés.', 'Campaign paused. Queued messages are preserved.'),
          tone: 'warn',
        };
      } catch (e) {
        statusBanner = {msg: e.message, tone: 'bad'};
      } finally {
        lifecycleBusy = false;
        render();
        loadPreview(previewIdx, true);
      }
    });
    $('cw-resume-btn')?.addEventListener('click', async () => {
      if (!active || lifecycleBusy) return;
      lifecycleBusy = true;
      render();
      try {
        active = await apiJson(`/api/campaigns/${encodeURIComponent(active.campaign_id)}/resume`, jsonReq('POST', {}));
        statusBanner = {
          msg: T('Campagne reprise. La file d’envoi suit à nouveau vos horaires et plafonds.', 'Campaign resumed. Queue continues under your schedule and caps.'),
          tone: 'good',
        };
      } catch (e) {
        statusBanner = {msg: e.message, tone: 'bad'};
      } finally {
        lifecycleBusy = false;
        render();
        loadPreview(previewIdx, true);
      }
    });
    $('cw-cancel-btn')?.addEventListener('click', () => {
      cancelConfirmOpen = true;
      render();
      $('cw-cancel-confirm-no')?.focus?.();
    });
    $('cw-cancel-confirm-no')?.addEventListener('click', () => {
      cancelConfirmOpen = false;
      render();
      $('cw-cancel-btn')?.focus?.();
    });
    $('cw-cancel-confirm-yes')?.addEventListener('click', async () => {
      if (!active || lifecycleBusy) return;
      lifecycleBusy = true;
      render();
      try {
        const res = await apiJson(
          `/api/campaigns/${encodeURIComponent(active.campaign_id)}/cancel`,
          jsonReq('POST', {confirm: true}),
        );
        active = res;
        cancelConfirmOpen = false;
        statusBanner = {
          msg: T(
            `Campagne annulée définitivement (${res.cancelled_outbox_count || 0} message(s) non envoyé(s) annulé(s)). Aucun autre e-mail ne partira.`,
            `Campaign permanently cancelled (${res.cancelled_outbox_count || 0} unsent message(s) cancelled). No further email will be sent.`
          ),
          tone: 'bad',
        };
      } catch (e) {
        statusBanner = {msg: e.message, tone: 'bad'};
      } finally {
        lifecycleBusy = false;
        render();
        loadPreview(previewIdx, true);
      }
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

  // ── Editable Templates Modal ──

  function setTplFeedback(msg, tone = '') {
    const fb = $('cw-tpl-feedback');
    if (!fb) return;
    if (!msg) {
      fb.hidden = true;
      fb.textContent = '';
      return;
    }
    fb.hidden = false;
    fb.className = 'cw-notice ' + tone;
    fb.textContent = msg;
  }

  function fillTplForm(tpl) {
    tplSelectedId = tpl?.id || '';
    if ($('cw-tpl-id')) $('cw-tpl-id').value = tplSelectedId;
    if ($('cw-tpl-name')) $('cw-tpl-name').value = tpl?.name || '';
    if ($('cw-tpl-objective')) $('cw-tpl-objective').value = tpl?.objective === 'application' ? 'application' : 'commercial';
    if ($('cw-tpl-subject')) $('cw-tpl-subject').value = tpl?.subject || '';
    if ($('cw-tpl-body')) $('cw-tpl-body').value = tpl?.body || '';
    const delBtn = $('cw-tpl-delete');
    if (delBtn) {
      const canDel = Boolean(tplSelectedId && (!tpl?.builtin || tpl?.modified));
      delBtn.hidden = !canDel;
      delBtn.textContent = tpl?.builtin
        ? T('Réinitialiser par défaut', 'Reset to default')
        : T('Supprimer', 'Delete');
    }
    const useBtn = $('cw-tpl-use');
    if (useBtn) useBtn.hidden = !(active && active.status === 'draft');
    document.querySelectorAll('#cw-tpl-list .cw-tpl-item').forEach(btn => {
      btn.classList.toggle('is-selected', btn.dataset.tplId === tplSelectedId);
    });
  }

  function renderTplList() {
    const listElDom = $('cw-tpl-list');
    if (!listElDom) return;
    const filtered = tplFilterObj
      ? templatesCache.filter(t => t.objective === tplFilterObj)
      : templatesCache;
    document.querySelectorAll('[data-cw-tpl-filter]').forEach(btn => {
      const on = (btn.dataset.cwTplFilter || '') === tplFilterObj;
      btn.classList.toggle('btn-secondary', on);
      btn.classList.toggle('btn-ghost', !on);
    });
    if (!filtered.length) {
      listElDom.innerHTML = `<p class="muted" style="font-size:var(--fs-caption)">${esc(T('Aucun modèle dans cette catégorie.', 'No templates in this category.'))}</p>`;
      return;
    }
    listElDom.innerHTML = filtered.map(t => {
      const objLbl = t.objective === 'application'
        ? T('Candidature', 'Application')
        : T('Commercial', 'Commercial');
      const tag = t.modified
        ? T('modifié', 'edited')
        : (t.builtin ? T('intégré', 'built-in') : T('perso', 'custom'));
      return `<button type="button" class="cw-tpl-item ${t.id === tplSelectedId ? 'is-selected' : ''}" data-tpl-id="${esc(t.id)}">`
        + `<strong data-no-i18n>${esc(t.name)}</strong>`
        + `<span class="muted">${esc(objLbl)} · ${esc(tag)}</span>`
        + `</button>`;
    }).join('');
    listElDom.querySelectorAll('.cw-tpl-item').forEach(btn => {
      btn.addEventListener('click', () => {
        setTplFeedback('');
        const found = templatesCache.find(t => t.id === btn.dataset.tplId);
        if (found) fillTplForm(found);
      });
    });
  }

  let tplBound = false;
  function bindTemplatesDialogOnce() {
    if (tplBound) return;
    const dlg = $('cw-templates-dialog');
    if (!dlg) return;
    tplBound = true;
    $('cw-tpl-close')?.addEventListener('click', () => dlg.close());
    dlg.addEventListener('close', () => {
      const target = tplTriggerEl;
      tplTriggerEl = null;
      if (target && typeof target.focus === 'function') target.focus();
    });
    document.querySelectorAll('[data-cw-tpl-filter]').forEach(btn => {
      btn.addEventListener('click', () => {
        tplFilterObj = btn.dataset.cwTplFilter || '';
        renderTplList();
      });
    });
    $('cw-tpl-new')?.addEventListener('click', () => {
      setTplFeedback('');
      fillTplForm({id: '', name: '', objective: tplFilterObj || 'commercial', subject: '', body: ''});
      $('cw-tpl-name')?.focus();
    });
    $('cw-tpl-form')?.addEventListener('submit', async e => {
      e.preventDefault();
      setTplFeedback('');
      try {
        const res = await apiJson('/api/campaign-templates', jsonReq('POST', {
          id: $('cw-tpl-id')?.value || '',
          name: ($('cw-tpl-name')?.value || '').trim(),
          objective: $('cw-tpl-objective')?.value || 'commercial',
          subject: ($('cw-tpl-subject')?.value || '').trim(),
          body: $('cw-tpl-body')?.value || '',
          lang: lang(),
        }));
        await loadTemplates('');
        renderTplList();
        populateTemplateSelect();
        fillTplForm(res.template);
        setTplFeedback(T('Modèle enregistré.', 'Template saved.'), 'good');
      } catch (err) {
        setTplFeedback(err.message, 'bad');
      }
    });
    $('cw-tpl-delete')?.addEventListener('click', async () => {
      const tid = $('cw-tpl-id')?.value || '';
      if (!tid) return;
      setTplFeedback('');
      try {
        const res = await apiJson(`/api/campaign-templates/${encodeURIComponent(tid)}?lang=${encodeURIComponent(lang())}`, {method: 'DELETE'});
        await loadTemplates('');
        renderTplList();
        populateTemplateSelect();
        if (res.reset && res.template) {
          fillTplForm(res.template);
          setTplFeedback(T('Modèle réinitialisé par défaut.', 'Template reset to default.'), 'good');
        } else {
          fillTplForm(templatesCache[0] || {id: '', name: '', objective: 'commercial', subject: '', body: ''});
          setTplFeedback(T('Modèle supprimé.', 'Template deleted.'), 'good');
        }
      } catch (err) {
        setTplFeedback(err.message, 'bad');
      }
    });
    $('cw-tpl-use')?.addEventListener('click', () => {
      applyTemplateToDraft({
        name: ($('cw-tpl-name')?.value || '').trim() || T('Modèle', 'Template'),
        objective: $('cw-tpl-objective')?.value || 'commercial',
        subject: ($('cw-tpl-subject')?.value || '').trim(),
        body: $('cw-tpl-body')?.value || '',
      });
      dlg.close();
    });
  }

  async function openTemplatesModal(objective = '', triggerEl = null, opts = {}) {
    bindTemplatesDialogOnce();
    const dlg = $('cw-templates-dialog');
    if (!dlg) return;
    tplTriggerEl = triggerEl || document.activeElement;
    tplFilterObj = objective === 'commercial' || objective === 'application' ? objective : '';
    setTplFeedback('');
    const title = $('cw-tpl-title');
    if (title) title.textContent = T('Modèles de messages', 'Message templates');
    if ($('cw-tpl-close')) $('cw-tpl-close').textContent = T('Fermer', 'Close');
    if ($('cw-tpl-new')) $('cw-tpl-new').textContent = T('+ Nouveau modèle', '+ New template');
    if ($('cw-tpl-save')) $('cw-tpl-save').textContent = T('Enregistrer le modèle', 'Save template');
    if ($('cw-tpl-use')) $('cw-tpl-use').textContent = T('Appliquer au brouillon', 'Apply to draft');
    await loadTemplates('');
    renderTplList();
    if (opts.prefill) {
      fillTplForm(opts.prefill);
    } else {
      const first = (tplFilterObj ? templatesCache.filter(t => t.objective === tplFilterObj) : templatesCache)[0];
      fillTplForm(first || {id: '', name: '', objective: tplFilterObj || 'commercial', subject: '', body: ''});
    }
    dlg.showModal();
    $('cw-tpl-title')?.focus({preventScroll: true});
  }

  async function openDraft(campaignId, opts = {}) {
    if (!campaignId) return;
    onReturnSelection = typeof opts.onReturnSelection === 'function' ? opts.onReturnSelection : null;
    if (typeof goTab === 'function' && !document.querySelector('#campaigns.active')) {
      goTab('campaigns');
    }
    statusBanner = null;
    cancelConfirmOpen = false;
    confirmChecked = false;
    confirmIdemKey = '';
    previewIdx = 0;
    try {
      await loadTemplates('');
      active = await apiJson(`/api/campaigns/${encodeURIComponent(campaignId)}/workbench`);
      render();
      await loadPreview(0, true);
    } catch (e) {
      const c = container();
      if (c) {
        c.hidden = false;
        if (toolbarEl()) toolbarEl().hidden = true;
        c.innerHTML = `<div class="cw-notice bad">${esc(e.message)}</div>`;
      }
    }
  }

  window.sellbirdCampaignWorkbench = {
    openDraft,
    openTemplatesModal,
    close,
    isOpen,
    consumeReturnDraftId: () => {
      const id = returnDraftId;
      returnDraftId = '';
      return id;
    },
  };
})();
