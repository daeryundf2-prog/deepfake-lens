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
      applyPhraseTranslations();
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
        renderStatusPhrase(target, target.dataset.statusToken || '', target.dataset.statusPrefix || '');
      });
    }

    function applyPhraseTranslations() {
      document.querySelectorAll('[data-i18n-phrase]').forEach((target) => {
        const key = target.dataset.i18nPhrase || '';
        const english = messages.en[key] || key;
        const localized = translate(key);
        const korean = localized.startsWith(`${english} / `) ? localized.slice(english.length + 3) : localized;
        renderBilingualPhrase(target, english, korean);
      });
    }

    function phraseSpan(className, language, text) {
      const span = document.createElement('span');
      span.className = className;
      span.lang = language;
      span.textContent = text;
      return span;
    }

    function renderBilingualPhrase(target, english, korean, prefix = '') {
      const prefixNode = prefix ? document.createTextNode(`${prefix} `) : null;
      const englishNode = phraseSpan('phrase-en', 'en', english);
      if (currentLanguage !== 'ko' || korean === english) {
        target.classList.remove('bilingual-phrase');
        target.classList.remove('protect-ko-phrase');
        target.removeAttribute('aria-label');
        target.replaceChildren(...(prefixNode ? [prefixNode, englishNode] : [englishNode]));
        return;
      }
      const separator = phraseSpan('phrase-separator', 'en', ' / ');
      separator.setAttribute('aria-hidden', 'true');
      englishNode.append(separator);
      const koreanNode = phraseSpan('phrase-ko', 'ko', korean);
      target.classList.add('bilingual-phrase');
      target.classList.toggle('protect-ko-phrase', target.dataset.protectKoPhrase !== undefined);
      target.setAttribute('aria-label', `${prefix ? `${prefix} ` : ''}${english} / ${korean}`);
      target.replaceChildren(...(prefixNode ? [prefixNode, englishNode, koreanNode] : [englishNode, koreanNode]));
    }

    function renderStatusPhrase(target, token, prefix = '') {
      const label = statusLabels[currentLanguage] && statusLabels[currentLanguage][token];
      if (target.dataset.bilingualStatus !== undefined && label && label !== token) {
        renderBilingualPhrase(target, token, label, prefix);
        return;
      }
      target.classList?.remove('bilingual-phrase');
      target.classList?.remove('protect-ko-phrase');
      target.removeAttribute?.('aria-label');
      target.textContent = statusText(token, prefix);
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

    function localizedRiskLabel(result, fallback) {
      const knownBands = new Set(['high', 'medium', 'unknown', 'low']);
      return knownBands.has(result.band) ? translate(`result.risk.${result.band}`) : fallback;
    }

    function localizedSourceLabel(result) {
      const sourceGuess = result.source_guess || {};
      const hasNoSourceClue = sourceGuess.confidence === 'unknown' && !sourceGuess.key && !sourceGuess.family;
      if (hasNoSourceClue) return translate('result.source.none');
      return result.source_attribution_label || sourceGuess.label || '-';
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
