(() => {
  const viewport = {width: window.innerWidth, height: window.innerHeight};
  const isVisible = (element) => {
    if (!element) return false;
    const style = getComputedStyle(element);
    const rect = element.getBoundingClientRect();
    return style.display !== 'none' && style.visibility !== 'hidden' && rect.width > 0 && rect.height > 0;
  };
  const measure = (selector) => {
    const element = document.querySelector(selector);
    if (!element) return {visible: false, inViewport: false, text: '', selector};
    const rect = element.getBoundingClientRect();
    return {
      visible: isVisible(element),
      inViewport: rect.bottom > 0 && rect.right > 0 && rect.top < viewport.height && rect.left < viewport.width,
      text: (element.textContent || '').trim(),
      selector,
      rect: {x: rect.x, y: rect.y, width: rect.width, height: rect.height},
    };
  };
  const requiredFlow = {
    evidenceSource: measure('.operator-flow-item:nth-child(1)'),
    mediaVideoCandidates: measure('.operator-flow-item:nth-child(2)'),
    candidateSuspicion: measure('.operator-flow-item:nth-child(3)'),
    analysis: measure('.operator-flow-item:nth-child(4)'),
    verification: measure('.operator-flow-item:nth-child(5)'),
    export: measure('.operator-flow-item:nth-child(6)'),
    report: measure('.operator-flow-item:nth-child(7)'),
  };
  const controls = [...document.querySelectorAll('button, input, select, textarea')].filter(isVisible);
  const controlRows = controls.map((element) => {
    const rect = element.getBoundingClientRect();
    const id = element.id ? `#${element.id}` : '';
    const name = element.getAttribute('name') ? `[name=${element.getAttribute('name')}]` : '';
    return {element, label: `${element.tagName.toLowerCase()}${id}${name}`, rect};
  });
  const pushedOffControls = controlRows
    .filter(({rect}) => rect.left < -0.5 || rect.right > viewport.width + 0.5)
    .map(({label}) => label);
  const overlaps = [];
  for (let leftIndex = 0; leftIndex < controlRows.length; leftIndex += 1) {
    for (let rightIndex = leftIndex + 1; rightIndex < controlRows.length; rightIndex += 1) {
      const left = controlRows[leftIndex];
      const right = controlRows[rightIndex];
      const width = Math.min(left.rect.right, right.rect.right) - Math.max(left.rect.left, right.rect.left);
      const height = Math.min(left.rect.bottom, right.rect.bottom) - Math.max(left.rect.top, right.rect.top);
      if (width > 2 && height > 2) overlaps.push(`${left.label}|${right.label}`);
    }
  }
  const textElements = [...document.querySelectorAll('h1, h2, h3, p, button, label span, [data-status-token], code')].filter(isVisible);
  const clipped = textElements
    .filter((element) => element.scrollWidth > element.clientWidth + 1 || element.scrollHeight > element.clientHeight + 1)
    .map((element) => `${element.tagName.toLowerCase()}#${element.id || ''}:${(element.textContent || '').trim().slice(0, 80)}`);
  const cjkClipping = document.documentElement.lang === 'ko' ? clipped : [];
  const primaryCta = measure('.operator-flow-action');
  primaryCta.inViewport = primaryCta.inViewport && primaryCta.rect.y >= 0
    && primaryCta.rect.y + primaryCta.rect.height <= viewport.height
    && primaryCta.rect.x >= 0 && primaryCta.rect.x + primaryCta.rect.width <= viewport.width;
  const stateTexts = ['#candidate-state', '#analysis-state', '#verification-state']
    .map((selector) => (document.querySelector(selector)?.textContent || '').trim());
  const analysisElement = document.querySelector('#analysis-state');
  const reportElement = document.querySelector('#report-state');
  const bodyText = document.body.innerText.toLowerCase();
  const documentWidth = Math.max(document.body.scrollWidth, document.documentElement.scrollWidth);
  return {
    viewport,
    horizontalOverflow: documentWidth > document.documentElement.clientWidth,
    documentWidth,
    clientWidth: document.documentElement.clientWidth,
    scrollWidth: document.documentElement.scrollWidth,
    primaryCta,
    requiredFlowVisible: Object.values(requiredFlow).every(({visible}) => visible),
    requiredFlowInViewport: Object.values(requiredFlow).every(({visible, inViewport}) => visible && inViewport),
    requiredFlow,
    candidateAnalysisVerificationDistinct: new Set(stateTexts).size === stateTexts.length,
    states: {candidate: stateTexts[0], analysis: stateTexts[1], verification: stateTexts[2]},
    claims: {
      candidateSignalExpertReview: false,
      candidateUnvalidatedOrVerificationRequired: bodyText.includes('candidate-unvalidated') || bodyText.includes('verification required'),
      exportDraft: bodyText.includes('export draft'),
      reportNotCourtReadyExpertReview: false,
      forbiddenConfirmation: false,
    },
    claimEvidence: {
      bodyText,
      analysisText: (analysisElement?.textContent || '').trim(),
      analysisToken: analysisElement?.dataset.statusToken || '',
      reportText: (reportElement?.textContent || '').trim(),
      reportToken: reportElement?.dataset.statusToken || '',
    },
    overlapClippingChecks: {
      overlaps,
      clipped,
      pushedOffControls,
      cjkClipping,
      passed: overlaps.length === 0 && clipped.length === 0 && pushedOffControls.length === 0 && cjkClipping.length === 0,
    },
    workbenchAtAGlance: {
      workbench: measure('.workbench'),
      decisionPanel: measure('.decision-panel'),
      candidatePanel: measure('.queue-panel'),
    },
    deprecatedDiagnostics: {
      pageHorizontalOverflow: document.documentElement.scrollWidth > document.documentElement.clientWidth,
    },
  };
})()
