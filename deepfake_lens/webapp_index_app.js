    const sessionToken = document.querySelector('meta[name="deepfake-lens-token"]').content;
    let lastItems = [];
    let lastRoot = '';
    let lastSummaryData = {};

    initializeLanguage();

    document.querySelectorAll('[data-lang-option]').forEach((button) => {
      button.addEventListener('click', () => {
        setLanguage(button.dataset.langOption || defaultLanguage, {syncUrl: true});
        renderSummary(lastSummaryData);
      });
    });

    document.querySelectorAll('.tab').forEach((button) => {
      button.addEventListener('click', () => {
        document.querySelectorAll('.tab').forEach((tab) => tab.setAttribute('aria-selected', String(tab === button)));
        document.querySelectorAll('.panel').forEach((panel) => panel.hidden = panel.id !== button.dataset.tab);
      });
    });

    document.querySelector('#scan-form').addEventListener('submit', async (event) => {
      event.preventDefault();
      const formData = new FormData(event.target);
      const params = new URLSearchParams(formData);
      const started = await postJson('/api/job/start', formPayload(formData));
      setJob(`job=${started.job_id || '-'} ${started.status || ''}`);
      const data = await waitForJob(started.job_id);
      lastItems = data.items || [];
      lastRoot = data.folder || params.get('folder') || '';
      syncPaths(data);
      renderSummary(data);
      renderRows();
      setOutput(data);
    });

    document.querySelector('#open-form').addEventListener('submit', async (event) => {
      event.preventDefault();
      const params = new URLSearchParams(new FormData(event.target));
      const data = await fetchJson('/api/result?' + params.toString());
      lastItems = data.items || [];
      lastRoot = data.folder || document.querySelector('#scan-form [name="folder"]').value || '';
      syncPaths(data);
      renderSummary(data);
      renderRows();
      setOutput(data);
    });

    document.querySelector('#compare-button').addEventListener('click', async () => {
      const params = new URLSearchParams(new FormData(document.querySelector('#scan-form')));
      setOutput(await fetchJson('/api/compare?' + params.toString()));
    });

    document.querySelector('#download-button').addEventListener('click', () => {
      const params = new URLSearchParams(new FormData(document.querySelector('#open-form')));
      if (params.get('path')) window.location.href = '/api/download?' + params.toString();
    });

    document.querySelector('#plan-form').addEventListener('submit', async (event) => {
      event.preventDefault();
      const params = inheritScanDefaults(new URLSearchParams(new FormData(event.target)));
      const data = await postJson('/api/plan', paramsPayload(params));
      const first = (data.chunks || [])[0] || {};
      if (first.path_list) document.querySelector('#scan-form [name="path_list"]').value = first.path_list;
      if (first.cache_path) document.querySelector('#scan-form [name="cache"]').value = first.cache_path;
      if (first.progress_jsonl) {
        document.querySelector('#scan-form [name="progress_jsonl"]').value = first.progress_jsonl;
        document.querySelector('#status-form [name="progress_jsonl"]').value = first.progress_jsonl;
      }
      if (first.result_json) {
        document.querySelector('#status-form [name="scan_json"]').value = first.result_json;
        document.querySelector('#merge-form [name="reports"]').value = first.result_json;
      }
      renderSummary(data);
      setOutput(data);
    });

    document.querySelector('#status-form').addEventListener('submit', async (event) => {
      event.preventDefault();
      const data = await fetchJson('/api/status?' + new URLSearchParams(new FormData(event.target)).toString());
      renderSummary(data);
      setOutput(data);
    });

    document.querySelector('#merge-form').addEventListener('submit', async (event) => {
      event.preventDefault();
      const data = await postJson('/api/merge', formPayload(new FormData(event.target)));
      lastItems = data.items || lastItems;
      renderSummary(data);
      renderRows();
      setOutput(data);
    });

    document.querySelector('#temporal-form').addEventListener('submit', async (event) => {
      event.preventDefault();
      const data = await postJson('/api/temporal', formPayload(new FormData(event.target)));
      renderSummary(data);
      setOutput(data);
    });

    document.querySelector('#risk-filter').addEventListener('change', renderRows);

    function inheritScanDefaults(params) {
      const scan = new FormData(document.querySelector('#scan-form'));
      for (const name of ['folder', 'model_path']) {
        if (!params.get(name) && scan.get(name)) params.set(name, scan.get(name));
      }
      if (!params.get('pixel')) params.set('pixel', scan.get('pixel') || 'off');
      if (scan.get('recursive') && !params.get('recursive')) params.set('recursive', scan.get('recursive'));
      return params;
    }

    function syncPaths(data) {
      if (data.saved_to) {
        document.querySelector('#open-form [name="path"]').value = data.saved_to;
        document.querySelector('#status-form [name="scan_json"]').value = data.saved_to;
        document.querySelector('#merge-form [name="reports"]').value = data.saved_to;
        document.querySelector('#temporal-form [name="path"]').value = data.saved_to;
      }
      if (data.progress_jsonl) document.querySelector('#status-form [name="progress_jsonl"]').value = data.progress_jsonl;
      if (data.cache_path) document.querySelector('#status-form [name="cache"]').value = data.cache_path;
    }

    function renderSummary(data) {
      lastSummaryData = data || {};
      const summary = data.summary || data.finish_summary || {};
      const stats = [
        ['total', summary.total ?? data.total_files ?? data.total_items ?? 0],
        ['high', summary.high ?? 0],
        ['medium', summary.medium ?? 0],
        ['unknown', summary.unknown ?? 0],
        ['cached', summary.cached ?? data.cache_items ?? 0],
        ['chunks', data.chunk_count ?? '-'],
        ['status', data.status || (data.error ? 'error' : 'ready')],
        ['saved', data.saved_to || data.loaded_from || '-'],
      ];
      document.querySelector('#summary').innerHTML = stats.map(([label, value]) => `<div class="stat"><strong>${esc(value)}</strong><span>${esc(summaryLabel(label))}</span></div>`).join('');
      renderWorkbenchState(data, summary);
      renderClaimHonesty(data);
      renderClaimConsistency(data);
    }

    function renderRows() {
      const rows = document.querySelector('#rows');
      const filter = document.querySelector('#risk-filter').value;
      rows.innerHTML = '';
      for (const item of lastItems) {
        const result = item.result || {};
        const risk = result.band_label || item.status || '-';
        if (filter && risk !== filter) continue;
        const pixelInfo = result.pixel_analysis && result.pixel_analysis.available ? result.pixel_analysis : null;
        const modelInfo = result.model_analysis && result.model_analysis.available ? result.model_analysis : null;
        const sourceEvidence = result.model_analysis?.source_unknown_reason || (result.model_analysis?.source_top_matches || []).slice(0, 2).map((m) => `${m.source}:${m.probability ?? m.similarity ?? ''}`).join(' ');
        const reason = strongestReason(result);
        const heatmap = pixelInfo && pixelInfo.heatmap_path ? `<img alt="heatmap" src="/api/heatmap?root=${encodeURIComponent(lastRoot)}&path=${encodeURIComponent(pixelInfo.heatmap_path)}">` : '';
        const riskClass = result.band === 'high' ? 'risk-high' : result.band === 'medium' ? 'risk-medium' : result.band === 'low' ? 'risk-low' : '';
        rows.insertAdjacentHTML('beforeend', `<tr><td class="${riskClass}">${esc(risk)}</td><td>${esc(result.score ?? '-')}</td><td>${esc(result.content_class || '-')}</td><td>${esc(reason)}</td><td>${esc(result.source_attribution_label || result.source_guess?.label || '-')}<br><span class="muted">${esc(sourceEvidence || '')}</span></td><td>${esc(modelInfo ? modelInfo.score : '-')}</td><td>${esc(pixelInfo ? pixelInfo.score : '-')}</td><td>${esc(item.path)}</td><td>${heatmap}</td></tr>`);
      }
    }

    function strongestReason(result) {
      const signals = Array.isArray(result.signals) ? result.signals : [];
      const signal = signals[0] || {};
      const title = signal.title || '';
      const detail = signal.detail || '';
      if (title && detail) return `${title}: ${detail}`;
      if (title) return title;
      const limitations = Array.isArray(result.limitations) ? result.limitations : [];
      return limitations[0] || translate('table.noSignal');
    }

    function setJob(text) {
      document.querySelector('#job').textContent = text;
    }

    function setOutput(data) {
      document.querySelector('#output').textContent = JSON.stringify(data, null, 2);
      if (data.error) setJob(`error: ${data.error}`);
    }

    function esc(value) {
      return String(value).replace(/[&<>"']/g, (ch) => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;', "'":'&#39;'}[ch]));
    }

    async function fetchJson(path) {
      const response = await fetch(path);
      return await response.json();
    }

    async function postJson(path, payload) {
      const response = await fetch(path, {
        method: 'POST',
        headers: {'Content-Type': 'application/json', 'X-Deepfake-Lens-Token': sessionToken},
        body: JSON.stringify(payload),
      });
      return await response.json();
    }

    function formPayload(formData) {
      const payload = {};
      for (const [key, value] of formData.entries()) {
        if (value !== '') payload[key] = value;
      }
      return payload;
    }

    function paramsPayload(params) {
      const payload = {};
      for (const [key, value] of params.entries()) {
        if (value !== '') payload[key] = value;
      }
      return payload;
    }

    async function waitForJob(jobId, options = {}) {
      const maxPolls = positiveInteger(options.maxPolls, 120);
      const pollIntervalMs = nonNegativeInteger(options.pollIntervalMs, 250);
      if (!jobId) return jobErrorPayload('missing job id', {jobStatus: 'missing_job_id'});
      for (let poll = 0; poll < maxPolls; poll += 1) {
        await new Promise((resolve) => setTimeout(resolve, pollIntervalMs));
        let job;
        try {
          job = await fetchJson('/api/job/status?id=' + encodeURIComponent(jobId));
        } catch (error) {
          return jobErrorPayload('job status request failed', {jobId, jobStatus: 'network_error', detail: error && error.message ? error.message : String(error)});
        }
        const status = typeof job.status === 'string' ? job.status : '';
        setJob(`job=${jobId} ${status || 'unknown'}`);
        if (job.error) return jobErrorPayload(job.error, {jobId, jobStatus: status || 'error'});
        if (status === 'complete') return job.result || {};
        if (status === 'failed' || status === 'cancelled') return terminalJobPayload(job.result, status, jobId);
        if (!isPollableJobStatus(status)) {
          return jobErrorPayload(`unknown job status: ${status || 'missing'}`, {jobId, jobStatus: status || 'missing'});
        }
      }
      return jobErrorPayload('analysis pending after polling limit', {jobId, jobStatus: 'timeout', polls: maxPolls});
    }

    function positiveInteger(value, fallback) {
      const numeric = Number(value);
      return Number.isInteger(numeric) && numeric > 0 ? numeric : fallback;
    }

    function nonNegativeInteger(value, fallback) {
      const numeric = Number(value);
      return Number.isInteger(numeric) && numeric >= 0 ? numeric : fallback;
    }

    function isPollableJobStatus(status) {
      return status === 'queued' || status === 'running' || status === 'pending' || status === 'starting';
    }

    function terminalJobPayload(result, status, jobId) {
      if (!result || typeof result !== 'object') return jobErrorPayload(status, {jobId, jobStatus: status});
      return {
        ...result,
        status: result.status || 'error',
        error: result.error || status,
        job_status: result.job_status || status,
        job_id: result.job_id || jobId,
        review_required: result.review_required || 'analysis pending; verification required; detector output requires review',
      };
    }

    function jobErrorPayload(error, details = {}) {
      return {
        items: [],
        summary: {},
        status: 'error',
        error,
        job_status: details.jobStatus || 'error',
        job_id: details.jobId || '',
        polls: details.polls || 0,
        detail: details.detail || '',
        review_required: 'analysis pending; verification required; detector output requires review',
      };
    }
