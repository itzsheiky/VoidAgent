// Native-only, bounded rendering telemetry. Never records prompts or message contents.
(() => {
  if (new URLSearchParams(location.search).get('native') !== '1') return;
  let count = 0;
  let lastGap = 0;
  let lastFrame = performance.now();
  const emit = (event, detail = {}) => {
    if (count++ >= 240) return;
    console.info('[native-diag] ' + JSON.stringify({at: new Date().toISOString(), event, ...detail}));
  };
  const state = () => {
    const app = document.querySelector('.app');
    const box = app?.getBoundingClientRect();
    const style = app && getComputedStyle(app);
    return {app: !!app, connected: !!app?.isConnected, children: app?.children.length || 0,
      display: style?.display, visibility: style?.visibility, opacity: style?.opacity,
      width: Math.round(box?.width || 0), height: Math.round(box?.height || 0)};
  };
  emit('loaded', {url: location.pathname, state: state()});
  addEventListener('error', e => emit('js-error', {message: String(e.message).slice(0, 160),
    source: String(e.filename).split('/').pop(), line: e.lineno}));
  addEventListener('unhandledrejection', e => emit('rejection',
    {message: String(e.reason?.message || e.reason).slice(0, 160)}));
  addEventListener('resize', () => emit('resize', {width: innerWidth, height: innerHeight}));
  document.addEventListener('visibilitychange', () => emit('visibility', {hidden: document.hidden, state: state()}));
  document.addEventListener('click', e => {
    if (e.target.closest('.nav,.top,.lv-menu')) emit('navigation-click', {state: state()});
  }, true);
  const app = document.querySelector('.app');
  if (app) new MutationObserver(records => {
    emit('app-mutation', {types: [...new Set(records.map(r => r.type))], state: state()});
  }).observe(app, {attributes: true, attributeFilter: ['class', 'style', 'hidden'], childList: true});
  new MutationObserver(records => {
    if (records.some(r => [...r.removedNodes].includes(app))) emit('app-removed', {state: state()});
  }).observe(document.body, {childList: true});
  const frame = now => {
    const gap = now - lastFrame;
    if (!document.hidden && gap > 100 && now - lastGap > 1000) {
      lastGap = now;
      emit('frame-gap', {milliseconds: Math.round(gap), state: state()});
    }
    lastFrame = now;
    requestAnimationFrame(frame);
  };
  requestAnimationFrame(frame);
  setInterval(() => {
    const current = state();
    if (!current.app || !current.connected || !current.width || current.display === 'none' ||
        current.visibility === 'hidden' || current.opacity === '0') emit('app-invisible', {state: current});
  }, 500);
})();
