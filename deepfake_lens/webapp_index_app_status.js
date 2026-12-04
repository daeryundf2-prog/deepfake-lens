    function renderWorkbenchState(data, summary) {
      const total = summary.total ?? data.total_files ?? data.total_items ?? lastItems.length ?? 0;
      const high = Number(summary.high ?? 0);
      const medium = Number(summary.medium ?? 0);
      const unknown = Number(summary.unknown ?? 0);
      const saved = data.saved_to || data.loaded_from || '';
      const status = data.status || (data.error ? 'error' : '');
      const hasRows = Number(total) > 0 || lastItems.length > 0;
      const decisionStatus = hasRows && status !== 'error' ? 'detector output requires review' : 'analysis pending';
      const decisionCount = hasRows
        ? `${summaryLabel('high')}=${high} ${summaryLabel('medium')}=${medium} ${summaryLabel('unknown')}=${unknown}`
        : translate('decision.emptyCount');
      const decisionReason = status === 'error'
        ? translate('decision.errorReason')
        : hasRows
          ? translate('decision.reviewReason')
          : translate('decision.pendingReason');
      updateText('#candidate-count', total);
      updateText('#decision-count', decisionCount);
      updateText('#decision-reason', decisionReason);
      updateStatusText('#decision-state', decisionStatus);
      updateStatusText('#candidate-state', 'candidate-unvalidated', hasRows ? String(total) : '');
      updateStatusText('#analysis-state', hasRows && status !== 'error' ? 'detector output requires review' : 'analysis pending');
      updateStatusText('#verification-state', 'verification required');
      updateStatusText('#export-state', saved ? 'export draft ready' : 'export draft');
      updateStatusText('#report-state', 'report not court-ready until reviewed');
    }

    function hasReviewData(data, summary) {
      const total = summary.total ?? data.total_files ?? data.total_items ?? 0;
      return lastItems.length > 0 || (Array.isArray(data.items) && data.items.length > 0) || Number(total) > 0;
    }

    function renderReviewOutcome(data, summary, reviewDataAvailable) {
      const progressToken = reviewDataAvailable ? 'detector output requires review' : 'analysis pending';
      updateStatusText('.workbench-head .status-strip .status-chip.review', progressToken);
      updateStatusText('.operator-flow-item:nth-child(4) strong', progressToken);
      if (!reviewDataAvailable) return;

      const items = Array.isArray(data.items) && data.items.length ? data.items : lastItems;
      const counts = ['high', 'medium', 'unknown', 'low']
        .map((band) => [band, Number(summary[band] ?? items.filter((item) => item.result?.band === band).length)])
        .filter(([, count]) => count > 0)
        .map(([band, count]) => `${translate(`result.risk.${band}`)}=${count}`);
      const scores = items.map((item) => Number(item.result?.score)).filter(Number.isFinite);
      const score = scores.length ? Math.max(...scores) : null;
      const outcome = score === null ? counts.join(' ') : `${counts.join(' ')} · ${translate('table.score')}=${score}`;
      if (outcome) updateText('#decision-count', outcome);
    }

    function updateText(selector, value) {
      const target = document.querySelector(selector);
      if (target) target.textContent = String(value);
    }

    function updateStatusText(selector, token, prefix = '') {
      const target = document.querySelector(selector);
      if (!target) return;
      target.dataset.statusToken = token;
      if (prefix) {
        target.dataset.statusPrefix = prefix;
      } else {
        delete target.dataset.statusPrefix;
      }
      renderStatusPhrase(target, token, prefix);
    }

    function renderClaimHonesty(data) {
      const honesty = data.claim_honesty || {};
      const boundary = data.claim_boundary || honesty.claim_boundary || {};
      const target = document.querySelector('#claim-honesty');
      if (!honesty.version && !boundary.version) {
        target.textContent = '';
        return;
      }
      const lanes = (honesty.detector_lanes || []).map((lane) => `${lane.lane}=${lane.status}`).join(', ');
      const unsupported = listValue(honesty.unsupported_lanes || []);
      const sampleOnly = listValue(boundary.sample_only_lanes || honesty.sample_only_lanes || []);
      const claimStrength = boundary.claim_strength_level || honesty.confidence_claim_level?.claim_strength || '-';
      const why = (boundary.why_not_stronger || honesty.why_not_stronger || []).slice(0, 3).join('; ');
      target.innerHTML = [
        `<strong>${esc(translate('claimHonesty.title'))}</strong>`,
        `${esc(translate('claimHonesty.claim'))}: ${esc(claimStrength)}`,
        `${esc(translate('claimHonesty.lanes'))}: ${esc(lanes || translate('claim.none'))}`,
        `${esc(translate('claimHonesty.sampleOnly'))}: ${esc(sampleOnly)}`,
        `${esc(translate('claimHonesty.unsupported'))}: ${esc(unsupported)}`,
        `${esc(translate('claimHonesty.whyNotStronger'))}: ${esc(why || translate('claim.none'))}`,
      ].join('<br>');
    }

    function renderClaimConsistency(data) {
      const consistency = data.claim_consistency || {};
      const target = document.querySelector('#claim-consistency');
      if (!consistency.version) {
        target.textContent = '';
        return;
      }
      const hashes = consistency.hashes || {};
      const evidence = consistency.evidence || {};
      const missing = (consistency.missing_evidence || []).slice(0, 4).join('; ');
      const why = (consistency.why_not_stronger || []).slice(0, 3).join('; ');
      const gates = (consistency.strong_claim_gates || []).join('; ') || translate('claimConsistency.blockedNotApplicable');
      const support = (consistency.support_artifacts || []).map((row) => `${row.name}:${row.role}:not-verdict`).join(', ');
      const metadata = JSON.stringify(evidence.metadata || {});
      const provenance = JSON.stringify(evidence.provenance_watermark_result || {});
      const thresholds = JSON.stringify(evidence.thresholds || {});
      const sourceLimits = (evidence.limitations || []).slice(0, 3).join('; ');
      target.innerHTML = [
        `<strong>${esc(translate('claimConsistency.title'))}</strong>`,
        `${esc(translate('claimConsistency.claimCeiling'))}: ${esc(consistency.claim_level || '-')}`,
        `${esc(translate('claimConsistency.whyNotStronger'))}: ${esc(why || translate('claim.none'))}`,
        `${esc(translate('claimConsistency.missingEvidence'))}: ${esc(missing || translate('claim.none'))}`,
        `${esc(translate('claimConsistency.strongClaimGates'))}: ${esc(gates)}`,
        `${esc(translate('claimConsistency.fileSha256'))}: ${esc(hashes.file_sha256 || '-')}`,
        `${esc(translate('claimConsistency.normalizedAnalysisHash'))}: ${esc(hashes.normalized_analysis_hash || '-')}`,
        `${esc(translate('claimConsistency.detectorBasis'))}: ${esc(thresholds)}`,
        `${esc(translate('claimConsistency.metadataProvenanceBasis'))}: ${esc(metadata)} ${esc(provenance)}`,
        `${esc(translate('claimConsistency.sourceHintLimits'))}: ${esc(sourceLimits || translate('claimConsistency.sourceHintFallback'))}`,
        `${esc(translate('claimConsistency.supportArtifacts'))}: ${esc(support || translate('claim.none'))}`,
      ].join('<br>');
    }

    function listValue(values) {
      return values.join(', ') || translate('claim.none');
    }
