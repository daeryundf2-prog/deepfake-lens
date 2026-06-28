    const defaultLanguage = document.documentElement.dataset.defaultLanguage || 'en';
    const supportedLanguages = new Set(['en', 'ko']);
    let currentLanguage = defaultLanguage;

    const messages = globalThis.DEEPFAKE_LENS_I18N_MESSAGES || {en: {}, ko: {}};

    const statusLabels = globalThis.DEEPFAKE_LENS_I18N_STATUS_LABELS || {en: {}, ko: {}};
    const riskFilterOptions = globalThis.DEEPFAKE_LENS_I18N_RISK_FILTER_OPTIONS || {en: {}, ko: {}};
    const riskFilterValues = globalThis.DEEPFAKE_LENS_I18N_RISK_FILTER_VALUES || {};

    const summaryLabels = {
      ko: {
        total: '전체',
        high: '높음',
        medium: '주의',
        unknown: '판단 어려움',
        cached: '캐시됨',
        chunks: '청크',
        status: '상태',
        saved: '저장 위치',
      },
    };

    function initializeLanguage() {
      const params = new URLSearchParams(window.location.search);
      setLanguage(params.get('lang') || defaultLanguage, {syncUrl: false});
    }

    function setLanguage(language, options = {}) {
      currentLanguage = supportedLanguages.has(language) ? language : defaultLanguage;
      document.documentElement.lang = currentLanguage;
      document.documentElement.dataset.activeLanguage = currentLanguage;
      document.title = translate('app.documentTitle');
      applyTranslations();
      applyStatusTokens();
      applyRiskFilterOptions();
      updateLanguageButtons();
      if (options.syncUrl) syncLanguageUrl();
    }

    function applyTranslations() {
      document.querySelectorAll('[data-i18n]').forEach((target) => {
        target.textContent = translate(target.dataset.i18n || '');
      });
      document.querySelectorAll('[data-i18n-aria-label]').forEach((target) => {
        target.setAttribute('aria-label', translate(target.dataset.i18nAriaLabel || ''));
      });
    }

    function applyStatusTokens() {
      document.querySelectorAll('[data-status-token]').forEach((target) => {
        target.textContent = statusText(target.dataset.statusToken || '', target.dataset.statusPrefix || '');
      });
    }

    function updateLanguageButtons() {
      document.querySelectorAll('[data-lang-option]').forEach((button) => {
        button.setAttribute('aria-pressed', String(button.dataset.langOption === currentLanguage));
      });
    }

    function syncLanguageUrl() {
      const url = new URL(window.location.href);
      if (currentLanguage === defaultLanguage) {
        url.searchParams.delete('lang');
      } else {
        url.searchParams.set('lang', currentLanguage);
      }
      window.history.replaceState({}, '', url);
    }

    function translate(key) {
      return (messages[currentLanguage] && messages[currentLanguage][key]) || messages.en[key] || key;
    }

    function statusText(token, prefix = '') {
      const label = statusLabels[currentLanguage] && statusLabels[currentLanguage][token];
      const text = currentLanguage === 'ko' && label && label !== token ? `${token} / ${label}` : token;
      return prefix ? `${prefix} ${text}` : text;
    }

    function applyRiskFilterOptions() {
      const riskFilter = document.querySelector('#risk-filter');
      if (!riskFilter) return;
      const selectedValue = riskFilter.value;
      riskFilter.innerHTML = Object.entries(riskFilterOptions[currentLanguage] || riskFilterOptions.en).map(([key, label]) => {
        const value = riskFilterValues[key] || '';
        const selected = value === selectedValue ? ' selected' : '';
        const i18n = key === 'all' ? ' data-i18n="risk.all"' : '';
        return `<option value="${esc(value)}" data-risk-option="${esc(key)}"${i18n}${selected}>${esc(label)}</option>`;
      }).join('');
    }

    function summaryLabel(label) {
      return currentLanguage === 'ko' ? (summaryLabels.ko[label] || label) : label;
    }
