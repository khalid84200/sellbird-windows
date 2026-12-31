// Lodége Prospection — Unified Multi-File Batch Import Assistant (Mission 18)
// File import for My contacts (with or without a community contribution) and team workspaces.
// Reuses /api/imports/batch/* backed by sellbird.import_batch + sellbird.import_parser + sellbird.directory + Mission 17B workbench.
(() => {
  const esc = s => (typeof escHtml === 'function' ? escHtml(s) : String(s ?? '')
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;'));
  const T = (fr, en) => (window.sbT ? window.sbT(fr, en) : fr);
  const fmt = n => (Number(n) || 0).toLocaleString(window.sellbirdI18n?.lang === 'en' ? 'en-US' : 'fr-FR');

  const jsonReq = body => ({
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify(body),
  });

  async function apiJson(url, body) {
    const resp = await authFetch(url, jsonReq(body));
    if (typeof lockIfRefused === 'function' && await lockIfRefused(resp)) {
      throw new Error(T('Tableau de bord verrouillé.', 'Dashboard locked.'));
    }
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok || data.success === false) {
      const err = new Error(data.message || data.detail || T('Opération impossible.', 'Operation failed.'));
      err.status = resp.status;
      err.data = data;
      throw err;
    }
    return data;
  }

  function bytesToBase64(buf) {
    const bytes = new Uint8Array(buf);
    const chunk = 0x8000;
    let bin = '';
    for (let i = 0; i < bytes.length; i += chunk) {
      bin += String.fromCharCode(...bytes.subarray(i, i + chunk));
    }
    return btoa(bin);
  }

  function createSession(mountEl, opts) {
    const session = {
      mountEl,
      destination: opts.destination || 'private',
      draftName: '',
      getContext: typeof opts.getContext === 'function' ? opts.getContext : () => ({}),
      onExit: typeof opts.onExit === 'function' ? opts.onExit : () => {},
      onCommitted: typeof opts.onCommitted === 'function' ? opts.onCommitted : () => {},
      onCloseDialog: typeof opts.onCloseDialog === 'function' ? opts.onCloseDialog : () => {},
      files: [],          // [{id, file_name, content_base64, size_bytes, mapping: null}]
      resolutions: {},    // {conflict_id: 'keep_a' | 'keep_b' | 'keep_both' | 'ignore'}
      analysis: null,
      serverPreview: null,
      serverDisclosureOpen: false,
      confirmChecked: false,
      busy: false,
      progressMsg: '',
      errorMsg: '',
      idempotencyKey: '',
      commitResult: null,
      expandedMapIdx: -1,
      boundCtx: null,
      uid: 0,
      abortSerial: 0,
    };
    session.boundCtx = session.getContext();

    function contextChanged() {
      if (session.destination === 'private') return false;
      const cur = session.getContext() || {};
      const b = session.boundCtx || {};
      if ((b.mode === 'visitor' || (!b.teamId && !b.userId)) && (cur.mode === 'visitor' || (!cur.teamId && !cur.userId))) {
        return false;
      }
      return (
        String(cur.teamId || '') !== String(b.teamId || '')
        || String(cur.userId || '') !== String(b.userId || '')
        || Number(cur.epoch || 0) !== Number(b.epoch || 0)
      );
    }

    function payloadFiles() {
      return session.files.map(f => ({
        file_name: f.file_name,
        content_base64: f.content_base64,
        ...(f.mapping ? {mapping: f.mapping} : {}),
      }));
    }

    function resetConfirmation() {
      session.confirmChecked = false;
      session.idempotencyKey = '';
      session.serverPreview = null;
      session.serverDisclosureOpen = false;
    }

    async function addFileObjects(fileList) {
      if (session.busy) return;
      session.errorMsg = '';
      const arr = Array.from(fileList || []);
      if (!arr.length) return;
      for (const f of arr) {
        if (!/\.(csv|xlsx|txt|tsv)$/i.test(f.name)) {
          session.errorMsg = T(
            `Format non pris en charge pour « ${f.name} » (utilisez CSV, XLSX, TXT ou TSV).`,
            `Unsupported format for "${f.name}" (use CSV, XLSX, TXT or TSV).`
          );
          continue;
        }
        if (f.size > 10 * 1024 * 1024) {
          session.errorMsg = T(
            `Le fichier « ${f.name} » dépasse 10 Mo.`,
            `File "${f.name}" exceeds 10 MB.`
          );
          continue;
        }
        const buf = await f.arrayBuffer();
        session.files.push({
          id: ++session.uid,
          file_name: f.name,
          content_base64: bytesToBase64(buf),
          size_bytes: f.size,
          mapping: null,
        });
      }
      session.commitResult = null;
      resetConfirmation();
      if (!session.files.length) return render();
      await runAnalyze();
    }

    async function runAnalyze() {
      const serial = ++session.abortSerial;
      if (!session.files.length) {
        session.analysis = null;
        session.errorMsg = '';
        render();
        return;
      }
      if (contextChanged()) {
        session.analysis = null;
        session.errorMsg = T(
          'Le compte ou l’équipe active a changé. Fermez et choisissez à nouveau votre destination.',
          'The active account or team changed. Close and choose your destination again.'
        );
        render();
        return;
      }
      session.busy = true;
      session.progressMsg = T(
        `Analyse de ${session.files.length} fichier(s) sur ce PC (aucune écriture ni envoi)…`,
        `Analyzing ${session.files.length} file(s) on this PC (no write or upload)…`
      );
      render();
      try {
        const res = await apiJson('/api/imports/batch/analyze', {
          destination: session.destination,
          files: payloadFiles(),
          resolutions: session.resolutions,
        });
        if (serial !== session.abortSerial) return;
        session.analysis = res;
      } catch (e) {
        if (serial !== session.abortSerial) return;
        session.errorMsg = e.message;
      } finally {
        if (serial === session.abortSerial) {
          session.busy = false;
          session.progressMsg = '';
          render();
        }
      }
    }

    async function runServerPreview() {
      if (session.busy || !session.analysis) return;
      if (contextChanged()) {
        session.errorMsg = T(
          'Le compte ou l’équipe active a changé. Aperçu invalidé.',
          'The active account or team changed. Preview invalidated.'
        );
        render();
        return;
      }
      const ctx = session.getContext() || {};
      session.busy = true;
      session.errorMsg = '';
      const serial = session.abortSerial;
      session.progressMsg = T('Comparaison avec Lodége en lecture seule…', 'Comparing with Lodége in read-only mode…');
      render();
      try {
        const res = await apiJson('/api/imports/batch/server-preview', {
          destination: session.destination,
          files: payloadFiles(),
          resolutions: session.resolutions,
          expected_team_id: ctx.teamId || undefined,
          expected_user_id: ctx.userId || undefined,
          context_epoch: ctx.epoch ?? undefined,
        });
        if (serial !== session.abortSerial || contextChanged()) return;
        session.serverPreview = res;
        session.serverDisclosureOpen = false;
      } catch (e) {
        session.serverPreview = {
          available: false,
          status: 'unavailable',
          label: T('Comparaison Lodége indisponible', 'Lodége comparison unavailable'),
          message: e.message,
        };
      } finally {
        session.busy = false;
        session.progressMsg = '';
        render();
      }
    }

    function termsAccepted() {
      return session.destination === 'community' && session.analysis?.import_terms_accepted === true;
    }

    async function runCommit(prepareCampaign) {
      if (session.busy || !session.analysis || !(termsAccepted() || session.confirmChecked)) return;
      if (contextChanged()) {
        session.errorMsg = T(
          'Le compte ou l’équipe active a changé. Relancez l’analyse avant de confirmer.',
          'The active account or team changed. Re-run analysis before confirming.'
        );
        render();
        return;
      }
      if (!session.idempotencyKey) {
        session.idempotencyKey = 'bat-' + Date.now() + '-' + Math.random().toString(36).slice(2, 10);
      }
      const ctx = session.getContext() || {};
      session.busy = true;
      session.errorMsg = '';
      session.progressMsg = prepareCampaign
        ? T('Import des contacts et préparation du brouillon…', 'Importing contacts and preparing your draft…')
        : T('Import des contacts…', 'Importing contacts…');
      render();
      try {
        const res = await apiJson('/api/imports/batch/commit', {
          destination: session.destination,
          files: payloadFiles(),
          resolutions: session.resolutions,
          confirmed: true,
          expected_batch_hash: session.analysis.batch_hash,
          idempotency_key: session.idempotencyKey,
          prepare_campaign: Boolean(prepareCampaign),
          campaign_name: session.draftName.trim(),
          expected_team_id: ctx.teamId || undefined,
          expected_user_id: ctx.userId || undefined,
          context_epoch: ctx.epoch ?? undefined,
        });
        session.commitResult = res;
        session.onCommitted(res);
        if (prepareCampaign && res.campaign_draft?.campaign_id && window.sellbirdCampaignWorkbench?.openDraft) {
          session.onCloseDialog();
          await window.sellbirdCampaignWorkbench.openDraft(res.campaign_draft.campaign_id);
          return;
        }
      } catch (e) {
        if (e.data?.error === 'batch_preview_stale') {
          resetConfirmation();
          session.errorMsg = e.message;
          await runAnalyze();
          return;
        }
        session.errorMsg = session.destination === 'community'
          ? e.message + T(' L’import est incomplet. Certaines fiches ont pu être reçues par Lodége. Réessayez dans cette fenêtre pour reprendre le même lot.',
                          ' Import incomplete. Some records may have reached Lodége. Retry in this window to resume the same batch.')
          : e.message;
      } finally {
        session.busy = false;
        session.progressMsg = '';
        render();
      }
    }

    async function retryCampaignDraftOnly() {
      const res = session.commitResult;
      const contacts = Array.isArray(res?.campaign_contacts) ? res.campaign_contacts : [];
      if (!contacts.length || session.busy) return;
      session.busy = true;
      session.errorMsg = '';
      render();
      try {
        const draft = await apiJson('/api/campaigns/draft-from-import', {
          name: session.draftName.trim()
            || T(`Lot importé (${res.summary?.valid_files_count || session.files.length} fichiers)`, `Imported batch (${res.summary?.valid_files_count || session.files.length} files)`),
          source_scope: session.destination !== 'private' ? 'team' : 'private',
          contacts,
        });
        session.commitResult = {...res, campaign_draft: draft, campaign_error: ''};
        if (window.sellbirdCampaignWorkbench?.openDraft) {
          session.onCloseDialog();
          await window.sellbirdCampaignWorkbench.openDraft(draft.campaign_id);
          return;
        }
      } catch (e) {
        session.errorMsg = e.message;
      } finally {
        session.busy = false;
        render();
      }
    }

    async function retrySyncNow() {
      const res = session.commitResult;
      if (!res || session.busy) return;
      session.busy = true;
      session.errorMsg = '';
      session.progressMsg = T('Synchronisation en cours…', 'Sync in progress…');
      render();
      try {
        const fl = await apiJson('/api/imports/sync/flush', {
          batch_id: res.idempotency_key || undefined,
          force_due: true,
        });
        session.commitResult = {
          ...res,
          sync_state: fl.state || res.sync_state,
          sync_summary: fl.summary || res.sync_summary,
          shared_result: fl.receipt || res.shared_result,
        };
        window.sellbirdRefreshSyncBadge?.(false);
      } catch (e) {
        session.errorMsg = e.message;
      } finally {
        session.busy = false;
        session.progressMsg = '';
        render();
      }
    }

    function renderDone() {
      const res = session.commitResult;
      const lr = res.local_result || {};
      const receipt = res.shared_result;
      const stats = receipt?.counters || {};
      const syncState = res.sync_state || (receipt?.status === 'committed' ? 'synced' : 'idle');
      const syncSum = res.sync_summary || {};
      const skipped = (stats.excluded || 0) + (stats.withdrawn_skipped || 0);
      const review = skipped || stats.errors || stats.conflicts || stats.rejected;
      const isVisitor = receipt?.scope_kind === 'visitor' || res.sync_scope === 'visitor';
      const syncBadgeHtml = session.destination !== 'community' ? ''
        : syncState === 'synced'
          ? `<div class="ib-sync-card is-ok" data-ib-sync-state="synced"><strong>${esc(T('Synchronisé', 'Synced'))}</strong><span>${esc(
              isVisitor
                ? T(`${fmt(receipt?.accepted)} fiche(s) acceptée(s) · ${fmt(receipt?.rejected)} écartée(s)`,
                    `${fmt(receipt?.accepted)} record(s) accepted · ${fmt(receipt?.rejected)} skipped`)
                : T(`${fmt(receipt?.submitted)} transmise(s) · ${fmt(stats.created)} créée(s) · ${fmt(stats.enriched)} enrichie(s) · ${fmt(stats.duplicates)} doublon(s)`,
                    `${fmt(receipt?.submitted)} sent · ${fmt(stats.created)} created · ${fmt(stats.enriched)} enriched · ${fmt(stats.duplicates)} duplicate(s)`)
            )}</span></div>`
          : syncState === 'pending'
            ? `<div class="ib-sync-card is-pending" data-ib-sync-state="pending"><strong>${esc(T('En attente de synchronisation', 'Pending sync'))}</strong><span>${esc(T(
                `${fmt(syncSum.pending_rows)} fiche(s) seront envoyées automatiquement dès que la connexion sera disponible.`,
                `${fmt(syncSum.pending_rows)} record(s) will sync automatically once back online.`
              ))}</span></div>`
            : syncState === 'needs_correction'
              ? `<div class="ib-sync-card is-err" data-ib-sync-state="needs_correction"><strong>${esc(T('À corriger', 'Needs review'))}</strong><span>${esc(T(
                  'Certaines fiches nécessitent une correction avant synchronisation.',
                  'Some records need review before syncing.'
                ))}</span></div>`
              : `<div class="ib-sync-card" data-ib-sync-state="idle"><strong>${esc(T('Synchronisation non requise', 'Sync not required'))}</strong><span>${esc(T(
                  'Aucune nouvelle fiche professionnelle admissible à transmettre.',
                  'No eligible business records to send.'
                ))}</span></div>`;

      const summary = session.destination === 'community' && receipt?.status === 'committed'
        ? isVisitor
          ? T(`Base commune Lodége · Fiches transmises ${fmt(receipt.submitted)} · Acceptées ${fmt(receipt.accepted)}`,
              `Lodége database · Sent ${fmt(receipt.submitted)} · Accepted ${fmt(receipt.accepted)}`)
            + (receipt.rejected ? T(` · Écartées ${fmt(receipt.rejected)}`, ` · Rejected ${fmt(receipt.rejected)}`) : '')
          : T(`Base commune Lodége · Fiches reçues ${fmt(receipt.submitted)} · Créées ${fmt(stats.created)} · Enrichies ${fmt(stats.enriched)} · Confirmées ${fmt(stats.confirmed)} · Doublons ${fmt(stats.duplicates)}`,
              `Lodége database · Received ${fmt(receipt.submitted)} · Created ${fmt(stats.created)} · Enriched ${fmt(stats.enriched)} · Confirmed ${fmt(stats.confirmed)} · Duplicates ${fmt(stats.duplicates)}`)
            + (review ? T(` · Écartées ${fmt(skipped)} · Conflits ${fmt(stats.conflicts)} · Erreurs ${fmt(stats.errors)}`,
                          ` · Excluded ${fmt(skipped)} · Conflicts ${fmt(stats.conflicts)} · Errors ${fmt(stats.errors)}`) : '')
        : '';

      const campErr = res.campaign_error
        ? `<div class="ib-notice warn" role="alert"><strong>${esc(T('Import enregistré, brouillon à reprendre', 'Import saved, draft needs retry'))}</strong><div>${esc(res.campaign_error)}</div>`
          + `<button type="button" class="btn btn-secondary btn-sm" data-ib-retry-draft style="margin-top:6px">${esc(T('Réessayer le brouillon sans réimporter', 'Retry draft without re-importing'))}</button></div>`
        : '';
      const syncErrHtml = session.errorMsg ? `<div class="ib-notice bad" role="alert">${esc(session.errorMsg)}</div>` : '';
      const syncProgHtml = session.progressMsg ? `<div class="ib-notice" role="status">${esc(session.progressMsg)}</div>` : '';

      mountEl.innerHTML = `<div class="ib-root">`
        + `<div class="ib-notice good" role="status"><strong>${esc(
            res.replayed
              ? T('Import déjà validé (aucun doublon créé).', 'Import already committed (zero duplicates created).')
              : T('Import terminé — vos contacts sont prêts (zéro envoi lancé).', 'Import complete — contacts ready (zero emails sent).')
          )}</strong></div>`
        + syncErrHtml
        + syncProgHtml
        + (session.destination === 'community'
          ? `<div class="ib-sync-grid">`
            + `<div class="ib-sync-card is-ok" data-ib-local-state="imported"><strong>${esc(T('Importé', 'Imported'))}</strong><span>${esc(T('Enregistré sur ce PC et prêt pour vos campagnes.', 'Saved on this PC and ready for campaigns.'))}</span></div>`
            + syncBadgeHtml
            + `</div>`
          : '')
        + (summary ? `<div class="ib-notice${review ? ' warn' : ''}" data-ib-receipt>${esc(summary)}</div>` : '')
        + `<div class="ib-kpis">`
        + `<div class="ib-kpi ok"><strong>${fmt(lr.added)}</strong><span>${esc(T('Ajoutés', 'Added'))}</span></div>`
        + `<div class="ib-kpi"><strong>${fmt(lr.updated)}</strong><span>${esc(T('Enrichis', 'Enriched'))}</span></div>`
        + `<div class="ib-kpi"><strong>${fmt(lr.unchanged)}</strong><span>${esc(T('Inchangés', 'Unchanged'))}</span></div>`
        + `<div class="ib-kpi warn"><strong>${fmt(lr.conflicts)}</strong><span>${esc(T('Conflits ignorés', 'Conflicts held'))}</span></div>`
        + `<div class="ib-kpi"><strong>${fmt(res.summary?.campaign_admissible_count)}</strong><span>${esc(T('Admissibles campagne', 'Campaign eligible'))}</span></div>`
        + `</div>`
        + campErr
        + `<div class="ib-actions">`
        + (syncState === 'pending'
          ? `<button type="button" class="btn btn-secondary btn-sm" data-ib-retry-sync ${session.busy ? 'disabled' : ''}>${esc(T('Synchroniser maintenant', 'Sync now'))}</button>`
          : '')
        + `<button type="button" class="btn btn-primary btn-sm" data-ib-done-close>${esc(T('Fermer et voir mes contacts', 'Close and view contacts'))}</button>`
        + `<button type="button" class="btn btn-secondary btn-sm" data-ib-reset>${esc(T('Importer un autre lot', 'Import another batch'))}</button>`
        + `</div></div>`;
      mountEl.querySelector('[data-ib-retry-sync]')?.addEventListener('click', retrySyncNow);
      mountEl.querySelector('[data-ib-retry-draft]')?.addEventListener('click', retryCampaignDraftOnly);
      mountEl.querySelector('[data-ib-done-close]')?.addEventListener('click', () => session.onCloseDialog());
      mountEl.querySelector('[data-ib-reset]')?.addEventListener('click', () => {
        session.files = [];
        session.draftName = '';
        session.resolutions = {};
        session.analysis = null;
        session.commitResult = null;
        resetConfirmation();
        render();
      });
    }

    function render() {
      if (session.commitResult) {
        renderDone();
        return;
      }
      const a = session.analysis;
      const sum = a?.summary || null;
      const files = a?.files || [];
      const conflicts = a?.conflicts || [];
      const rejected = a?.rejected_rows || [];
      const srv = session.serverPreview || a?.server_comparison || null;

      const dropzoneHtml = `<div class="ib-dropzone" data-ib-dropzone tabindex="0" role="button" aria-label="${esc(T('Déposer plusieurs fichiers CSV, XLSX ou TXT', 'Drop multiple CSV, XLSX or TXT files'))}">`
        + `<strong>${esc(T('Glissez-déposez vos fichiers ici ou cliquez pour en ajouter', 'Drag and drop files here or click to add'))}</strong>`
        + `<span class="muted">${esc(T('CSV, Excel (.xlsx), TXT ou TSV · Plusieurs fichiers pris en charge · Aucun envoi à la sélection', 'CSV, Excel (.xlsx), TXT or TSV · Multiple files supported · Nothing sent on selection'))}</span>`
        + `<input type="file" data-ib-add-input multiple accept=".csv,.xlsx,.txt,.tsv,text/csv,text/plain,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" hidden>`
        + `</div>`;

      const filesHtml = session.files.length
        ? `<div class="ib-file-list">${session.files.map((f, idx) => {
            const rep = files.find(r => r.index === idx) || null;
            const format = rep?.file_format === 'xlsx' ? 'Excel (.xlsx)' : f.file_name.split('.').pop().toUpperCase();
            const badge = !rep ? `<span class="sc-badge">${esc(T('En attente', 'Pending'))}</span>`
              : rep.status === 'error' ? `<span class="sc-badge bad">${esc(T('Erreur', 'Error'))}</span>`
              : rep.status === 'redundant' ? `<span class="sc-badge warn">${esc(T('Fichier redondant', 'Redundant file'))}</span>`
              : `<span class="sc-badge good">${esc(rep.preset === 'generic' || !rep.preset_label ? format : format + ' · ' + rep.preset_label)}</span>`;
            const metaTxt = !rep ? `${Math.round(f.size_bytes / 1024)} Ko`
              : rep.status === 'error' ? rep.error
              : rep.status === 'redundant'
                ? T(`${fmt(rep.rows)} lignes · identique à ${rep.duplicate_of}`, `${fmt(rep.rows)} rows · identical to ${rep.duplicate_of}`)
                : T(`${fmt(rep.rows)} lignes · ${fmt(rep.column_count)} colonnes`, `${fmt(rep.rows)} rows · ${fmt(rep.column_count)} columns`);
            const mapPanel = (session.expandedMapIdx === idx && rep && rep.headers?.length)
              ? `<div class="ib-map-mini" data-no-i18n>${rep.headers.slice(0, 24).map(h => {
                  const cur = (f.mapping && f.mapping[h]) || rep.mapping?.[h] || 'ignore';
                  const opts = (a.target_fields || []).map(tf =>
                    `<option value="${esc(tf.key)}" ${tf.key === cur ? 'selected' : ''}>${esc(tf.label)}</option>`
                  ).join('');
                  return `<label class="ib-map-item"><span>${esc(h)}</span><select class="form-input" data-ib-map-f="${idx}" data-ib-map-col="${esc(h)}">${opts}</select></label>`;
                }).join('')}</div>`
              : '';
            return `<div class="ib-file-card ${rep?.status === 'error' ? 'is-err' : rep?.status === 'redundant' ? 'is-dup' : ''}">`
              + `<div class="ib-file-head">`
              + `<div class="ib-file-meta"><strong data-no-i18n>${esc(f.file_name)}</strong> ${badge}<div class="muted" data-no-i18n>${esc(metaTxt)}</div></div>`
              + `<div class="ib-actions">`
              + (rep && rep.status !== 'error' ? `<button type="button" class="btn btn-ghost btn-sm" data-ib-toggle-map="${idx}">${esc(T('Colonnes', 'Columns'))}</button>` : '')
              + `<button type="button" class="btn btn-ghost btn-sm" data-ib-rm-file="${idx}" aria-label="${esc(T('Retirer', 'Remove'))} ${esc(f.file_name)}">${esc(T('Retirer', 'Remove'))}</button>`
              + `</div></div>${mapPanel}</div>`;
          }).join('')}</div>`
        : '';

      const kpiHtml = sum
        ? `<div class="ib-kpis">`
          + `<div class="ib-kpi" title="${esc(T('Nombre total de fichiers sélectionnés dans ce lot.', 'Total number of selected files in this batch.'))}"><strong>${fmt(sum.files_count)}</strong><span>${esc(T('Fichiers', 'Files'))}</span></div>`
          + `<div class="ib-kpi" title="${esc(T('Nombre total de lignes lues avant dédoublonnage.', 'Total rows read before deduplication.'))}"><strong>${fmt(sum.total_rows)}</strong><span>${esc(T('Lignes analysées', 'Rows analyzed'))}</span></div>`
          + `<div class="ib-kpi warn" title="${esc(T('Occurrences en double détectées dans et entre les fichiers.', 'Duplicate occurrences detected within and across files.'))}"><strong>${fmt(sum.duplicate_occurrences)}</strong><span>${esc(T('Doublons détectés', 'Duplicates found'))}</span></div>`
          + `<div class="ib-kpi warn" title="${esc(T('Lignes rejetées (format invalide, adresse jetable ou incohérente).', 'Rejected rows (invalid format, disposable or incoherent data).'))}"><strong>${fmt(sum.rejected_rows_count)}</strong><span>${esc(T('Fiches invalides', 'Invalid rows'))}</span></div>`
          + `<div class="ib-kpi ok" title="${esc(T('Fiches uniques après regroupement intelligent.', 'Unique records after smart deduplication.'))}"><strong>${fmt(sum.distinct_contacts)}</strong><span>${esc(T('Contacts distincts', 'Distinct contacts'))}</span></div>`
          + `<div class="ib-kpi ok" title="${esc(T('Adresses e-mail individuelles uniques.', 'Unique individual email addresses.'))}"><strong>${fmt(sum.distinct_emails)}</strong><span>${esc(T('E-mails distincts', 'Distinct emails'))}</span></div>`
          + `<div class="ib-kpi" title="${esc(T('Numéros de standard conservés.', 'Company switchboard numbers kept.'))}"><strong>${fmt(sum.switchboards_preserved)}</strong><span>${esc(T('Standards conservés', 'Switchboards kept'))}</span></div>`
          + `<div class="ib-kpi ok" title="${esc(T('Fiches inexistantes dans Mes contacts.', 'Records not yet in My contacts.'))}"><strong>${fmt(sum.new_count)}</strong><span>${esc(T('Nouveaux contacts', 'New contacts'))}</span></div>`
          + `<div class="ib-kpi" title="${esc(T('Fiches locales déjà connues à compléter.', 'Existing local records with new fields to fill.'))}"><strong>${fmt(sum.to_enrich_count)}</strong><span>${esc(T('À enrichir', 'To enrich'))}</span></div>`
          + `<div class="ib-kpi" title="${esc(T('Fiches déjà identiques sur ce PC.', 'Records already identical on this PC.'))}"><strong>${fmt(sum.unchanged_count)}</strong><span>${esc(T('Inchangés', 'Unchanged'))}</span></div>`
          + `<div class="ib-kpi ok" title="${esc(T('Fiches prêtes pour une campagne (aucun e-mail envoyé automatiquement).', 'Records eligible for a campaign (no email sent automatically).'))}"><strong>${fmt(sum.campaign_admissible_count)}</strong><span>${esc(T('Contacts admissibles', 'Eligible contacts'))}</span></div>`
          + `<div class="ib-kpi warn" title="${esc(T('Conflits d’identité ou de téléphone soumis à votre choix.', 'Identity or phone conflicts needing review.'))}"><strong>${fmt(sum.conflicts_count + sum.local_conflict_count)}</strong><span>${esc(T('Conflits', 'Conflicts'))}</span></div>`
          + `</div>`
        : '';

      const disclosureHtml = session.serverDisclosureOpen
        ? `<div class="ib-notice warn" style="margin-top:8px">`
          + `<div>${esc(session.destination === 'community'
            ? T('Lodége comparera les fiches admissibles sans les enregistrer. Le partage aura lieu à la confirmation de l’import. Les téléphones, notes et fichiers restent sur ce PC.', 'Lodége will compare eligible records without saving them. Sharing takes place when you confirm the import. Phone numbers, notes and files stay on this PC.')
            : T('Lodége vérifiera les données professionnelles (nom, entreprise, poste, lieu, e-mail professionnel, LinkedIn et standard) dans la base partagée, sans les enregistrer. Les notes, téléphones directs, mobiles et fichiers bruts restent sur ce PC.', 'Lodége will compare professional details (name, company, role, location, business email, LinkedIn and switchboard) with the shared database without saving them. Notes, direct and mobile numbers and raw files stay on this PC.'))}</div>`
          + `<div class="ib-actions" style="margin-top:6px"><button type="button" class="btn btn-primary btn-sm" data-ib-confirm-srv>${esc(T('Lancer la comparaison', 'Compare now'))}</button>`
          + `<button type="button" class="btn btn-ghost btn-sm" data-ib-cancel-srv>${esc(T('Annuler', 'Cancel'))}</button></div></div>`
        : '';

      const compHtml = sum
        ? `<div class="ib-comp-grid">`
          + `<div class="ib-card"><strong>${esc(T('Comparaison locale (ce PC)', 'Local comparison (this PC)'))}</strong>`
          + `<div class="muted">${esc(T(`Nouveaux : ${fmt(sum.new_count)} · À enrichir : ${fmt(sum.to_enrich_count)} · Inchangés : ${fmt(sum.unchanged_count)} · Conflits : ${fmt(sum.local_conflict_count)}`, `New: ${fmt(sum.new_count)} · Enrich: ${fmt(sum.to_enrich_count)} · Unchanged: ${fmt(sum.unchanged_count)} · Conflicts: ${fmt(sum.local_conflict_count)}`))}</div></div>`
          + `<div class="ib-card"><strong>${esc(T('Comparaison Lodége', 'Lodége comparison'))}</strong>`
          + `<div class="muted">${esc(
              srv?.status === 'not_requested' || srv?.label === 'Comparaison Lodége indisponible'
                ? T('Comparaison Lodége indisponible', 'Lodége comparison unavailable')
                : (srv?.label || T('Comparaison Lodége indisponible', 'Lodége comparison unavailable'))
            )}</div>`
          + (srv?.available && srv?.preview ? (() => {
              const p = srv.preview;
              const unknown = Number(p.unmatched_without_id || 0);
              const unmatched = Math.max(0, Number(p.new_rows || 0) - unknown);
              const review = unknown + Number(p.error_count || 0);
              const known = Number(p.duplicate_rows || 0);
              const excluded = Number(p.withdrawn_rows || 0);
              return `<div role="status" data-ib-comparison-counts>${esc(T(
                `${known} déjà connus · ${unmatched} sans correspondance · ${review} à vérifier · ${excluded} retirés`,
                `${known} known · ${unmatched} unmatched · ${review} to review · ${excluded} withdrawn`
              ))}</div>` + (p.row_errors || []).slice(0,5).map(e =>
                `<div class="muted">${esc(T('Fiche','Record'))} ${esc(String(e.row_number))} · ${esc(e.reason)}</div>`).join('');
            })() : '')
          + (srv?.available && srv?.status === 'ready'
            ? `<button type="button" class="btn btn-secondary btn-sm" data-ib-ask-srv style="margin-top:6px">${esc(T('Comparer avec Lodége', 'Compare with Lodége'))}</button>`
            : '')
          + disclosureHtml
          + `</div></div>`
        : '';

      const conflictsHtml = conflicts.length
        ? `<div class="ib-card"><strong>${esc(T(`Arbitrages demandés (${conflicts.length})`, `Conflicts to review (${conflicts.length})`))}</strong>`
          + conflicts.slice(0, 20).map(c => (
            `<div class="ib-conflict" data-no-i18n>`
            + `<div><strong>${esc(c.record_label)}</strong> — ${esc(c.label)}</div>`
            + `<div class="ib-conflict-opts">`
            + `<label><input type="radio" name="ib-c-${esc(c.conflict_id)}" data-ib-res="${esc(c.conflict_id)}" value="keep_a" ${session.resolutions[c.conflict_id] === 'keep_a' ? 'checked' : ''}> <b>A :</b> ${esc(c.value_a)} <span class="muted">(${esc(c.source_a)})</span></label>`
            + `<label><input type="radio" name="ib-c-${esc(c.conflict_id)}" data-ib-res="${esc(c.conflict_id)}" value="keep_b" ${session.resolutions[c.conflict_id] === 'keep_b' ? 'checked' : ''}> <b>B :</b> ${esc(c.value_b)} <span class="muted">(${esc(c.source_b)})</span></label>`
            + (c.kind === 'phone_conflict'
              ? `<label><input type="radio" name="ib-c-${esc(c.conflict_id)}" data-ib-res="${esc(c.conflict_id)}" value="keep_both" ${session.resolutions[c.conflict_id] === 'keep_both' ? 'checked' : ''}> ${esc(T('Garder les deux numéros', 'Keep both numbers'))}</label>`
              : `<label><input type="radio" name="ib-c-${esc(c.conflict_id)}" data-ib-res="${esc(c.conflict_id)}" value="ignore" ${session.resolutions[c.conflict_id] === 'ignore' ? 'checked' : ''}> ${esc(T('Écarter en attente', 'Skip for now'))}</label>`)
            + `</div></div>`
          )).join('')
          + `</div>`
        : '';

      const rejectedHtml = rejected.length
        ? `<details class="ib-card"><summary style="cursor:pointer">${esc(T(`Voir les ${rejected.length} ligne(s) rejetée(s) et motifs`, `View ${rejected.length} rejected row(s) and reasons`))}</summary>`
          + `<ul class="ib-rej-list" data-no-i18n>${rejected.slice(0, 15).map(r =>
            `<li><b>${esc(r.file_name)} · L${esc(r.row_number)}</b> : ${esc(r.reason)}</li>`
          ).join('')}</ul></details>`
        : '';

      const contactCount = sum?.distinct_contacts === 1 ? '1 contact' : `${fmt(sum?.distinct_contacts)} contacts`;
      const contribution = a?.community_count === 1 ? T('1 fiche admissible', '1 eligible record')
        : T(`${fmt(a?.community_count)} fiches admissibles`, `${fmt(a?.community_count)} eligible records`);
      const confirmHtml = sum && sum.distinct_contacts > 0
        ? `<div class="ib-confirm-box">`
          + `<div class="ib-field"><label for="ib-camp-name">${esc(T('Nom du brouillon (si vous préparez une campagne)', 'Draft name (if preparing a campaign)'))}</label>`
          + `<input id="ib-camp-name" data-ib-camp-name class="form-input" maxlength="120" value="${esc(session.draftName)}" placeholder="${esc(T(`Lot importé (${sum.valid_files_count} fichiers)`, `Imported batch (${sum.valid_files_count} files)`))}"></div>`
          + (termsAccepted()
            ? `<div class="ib-notice" data-ib-sharing>${esc(T(
                `Synchronisation automatique avec la base commune Lodége · ${contribution}. Les fichiers originaux, notes et téléphones restent sur ce PC. Aucun e-mail ne sera envoyé.`,
                `Automatic sync with the Lodége database · ${contribution}. Original files, notes and phone numbers stay on this PC. No email will be sent.`
              ))}</div>`
            : `<label class="ib-chk"><input type="checkbox" data-ib-confirm-chk ${session.confirmChecked ? 'checked' : ''} ${session.busy ? 'disabled' : ''}> `
          + `<span>${esc(session.destination === 'community' && a.community_count
              ? T(`Je confirme l’import de ${contactCount} et la synchronisation automatique de ${contribution} dans la base commune Lodége (les fichiers originaux, notes et téléphones restent privés). Aucun e-mail ne sera envoyé.`,
                  `I confirm importing ${contactCount} and automatically syncing ${contribution} to the Lodége database (original files, notes and phone numbers stay private). No email will be sent.`)
              : T(`Je confirme l’import de ${contactCount}. Aucun e-mail ne sera envoyé.`,
                  `I confirm importing ${contactCount}. No email will be sent.`)
                + (session.destination === 'community' ? T(' Aucune fiche admissible au partage.', ' No records are eligible for sharing.') : ''))}</span></label>`)
          + `<div class="ib-actions">`
          + `<button type="button" class="btn btn-secondary" data-ib-commit-only ${!(termsAccepted() || session.confirmChecked) || session.busy ? 'disabled' : ''}>${esc(T('Importer les contacts', 'Import contacts'))}</button>`
          + `<button type="button" class="btn btn-primary" data-ib-commit-camp ${!(termsAccepted() || session.confirmChecked) || session.busy || !sum.campaign_admissible_count ? 'disabled' : ''}>${esc(T(`Importer et préparer une campagne (${fmt(sum.campaign_admissible_count)})`, `Import and prepare campaign (${fmt(sum.campaign_admissible_count)})`))}</button>`
          + `<button type="button" class="btn btn-ghost btn-sm" data-ib-exit>${esc(T('Annuler', 'Cancel'))}</button>`
          + `</div></div>`
        : `<div class="ib-actions"><button type="button" class="btn btn-ghost btn-sm" data-ib-exit>${esc(T('Retour import unitaire', 'Back to single-file import'))}</button></div>`;

      mountEl.innerHTML = `<div class="ib-root">`
        + (session.errorMsg ? `<div class="ib-notice bad" role="alert">${esc(session.errorMsg)}</div>` : '')
        + (session.progressMsg ? `<div class="ib-notice" role="status">${esc(session.progressMsg)}</div>` : '')
        + dropzoneHtml
        + filesHtml
        + kpiHtml
        + compHtml
        + conflictsHtml
        + rejectedHtml
        + confirmHtml
        + `</div>`;

      const dz = mountEl.querySelector('[data-ib-dropzone]');
      const addInput = mountEl.querySelector('[data-ib-add-input]');
      if (dz && addInput) {
        dz.onclick = () => addInput.click();
        dz.onkeydown = e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); addInput.click(); } };
        dz.ondragover = e => { e.preventDefault(); dz.classList.add('is-over'); };
        dz.ondragleave = () => dz.classList.remove('is-over');
        dz.ondrop = e => { e.preventDefault(); dz.classList.remove('is-over'); addFileObjects(e.dataTransfer?.files); };
        addInput.onchange = () => { addFileObjects(addInput.files); addInput.value = ''; };
      }
      mountEl.querySelectorAll('[data-ib-rm-file]').forEach(btn => {
        btn.onclick = () => {
          session.files.splice(Number(btn.dataset.ibRmFile), 1);
          session.expandedMapIdx = -1;
          resetConfirmation();
          runAnalyze();
        };
      });
      mountEl.querySelectorAll('[data-ib-toggle-map]').forEach(btn => {
        btn.onclick = () => {
          const i = Number(btn.dataset.ibToggleMap);
          session.expandedMapIdx = session.expandedMapIdx === i ? -1 : i;
          render();
        };
      });
      mountEl.querySelectorAll('[data-ib-map-f]').forEach(sel => {
        sel.onchange = () => {
          const i = Number(sel.dataset.ibMapF);
          const col = sel.dataset.ibMapCol;
          const rep = (session.analysis?.files || []).find(r => r.index === i);
          if (!session.files[i].mapping) session.files[i].mapping = {...(rep?.mapping || {})};
          session.files[i].mapping[col] = sel.value;
          resetConfirmation();
          runAnalyze();
        };
      });
      mountEl.querySelectorAll('[data-ib-res]').forEach(r => {
        r.onchange = () => {
          session.resolutions[r.dataset.ibRes] = r.value;
          resetConfirmation();
          runAnalyze();
        };
      });
      mountEl.querySelector('[data-ib-ask-srv]')?.addEventListener('click', () => { session.serverDisclosureOpen = true; render(); });
      mountEl.querySelector('[data-ib-cancel-srv]')?.addEventListener('click', () => { session.serverDisclosureOpen = false; render(); });
      mountEl.querySelector('[data-ib-confirm-srv]')?.addEventListener('click', runServerPreview);
      mountEl.querySelector('[data-ib-camp-name]')?.addEventListener('input', ev => { session.draftName = ev.target.value; });
      mountEl.querySelector('[data-ib-confirm-chk]')?.addEventListener('change', ev => {
        session.confirmChecked = Boolean(ev.target.checked);
        const c1 = mountEl.querySelector('[data-ib-commit-only]');
        const c2 = mountEl.querySelector('[data-ib-commit-camp]');
        if (c1) c1.disabled = !(termsAccepted() || session.confirmChecked) || session.busy;
        if (c2) c2.disabled = !(termsAccepted() || session.confirmChecked) || session.busy || !(sum?.campaign_admissible_count);
      });
      mountEl.querySelector('[data-ib-commit-only]')?.addEventListener('click', () => runCommit(false));
      mountEl.querySelector('[data-ib-commit-camp]')?.addEventListener('click', () => runCommit(true));
      mountEl.querySelector('[data-ib-exit]')?.addEventListener('click', () => session.onExit());
    }

    session.addFiles = addFileObjects;
    session.render = render;
    return session;
  }

  let activeSessions = new WeakMap();

  function mount(mountEl, fileList, opts = {}) {
    if (!mountEl) return null;
    let sess = activeSessions.get(mountEl);
    if (!sess || sess.destination !== (opts.destination || 'private')) {
      sess = createSession(mountEl, opts);
      activeSessions.set(mountEl, sess);
    }
    mountEl.hidden = false;
    sess.addFiles(fileList);
    return sess;
  }

  function clear(mountEl) {
    if (!mountEl) return;
    activeSessions.delete(mountEl);
    mountEl.hidden = true;
    mountEl.replaceChildren();
  }

  function rerender(mountEl) {
    const sess = mountEl ? activeSessions.get(mountEl) : null;
    if (sess && !mountEl.hidden) sess.render();
  }

  window.sellbirdImportBatch = {mount, clear, rerender};
})();
