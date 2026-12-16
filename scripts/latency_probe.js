// Installed only by the performance runner; the production page does not load it.
(() => {
  let active = null;
  const nativeFetch = window.fetch.bind(window);
  window.__latencyProbe = {sample: null};
  const finish = () => {
    if (!active || active.done || active.scheduled || !active.requests) return;
    const button = document.getElementById('generate');
    if (!button || button.disabled) return;
    const results = document.getElementById('tab-speak');
    const visible = Boolean(results && results.classList.contains('active'));
    if (active.http_status === 201 && !active.body_error && (!active.body_read || !visible)) return;
    if (!active.http_status && !active.network_error) return;
    active.scheduled = true;
    const sample = active;
    // rAF precedes paint. A following task records a rendering opportunity,
    // not a claim about physical pixels reaching the display.
    requestAnimationFrame(() => setTimeout(() => {
      if (sample !== active || sample.done) return;
      sample.elapsed_ms = performance.now() - sample.started;
      sample.outcome = sample.network_error ? 'network_error' : sample.body_error ? 'body_error' :
        sample.http_status === 201 ? 'success' : 'http_error';
      sample.result_visible = visible;
      sample.done = true;
    }, 0));
  };
  document.addEventListener('click', event => {
    if (!event.target.closest?.('#generate')) return;
    active = {started: performance.now(), done: false, requests: 0,
      http_status: null, provider: null, request_id: null, suggestion_count: null};
    window.__latencyProbe.sample = active;
  }, true);
  window.fetch = async (...args) => {
    const url = new URL(typeof args[0] === 'string' ? args[0] : args[0].url, location.href);
    if (!active || !/^\/api\/suggestions(?:\/image)?$/.test(url.pathname)) {
      return nativeFetch(...args);
    }
    const sample = active;
    sample.requests += 1;
    try {
      const response = await nativeFetch(...args);
      sample.http_status = response.status;
      const originalJson = response.json.bind(response);
      response.json = async () => {
        try {
          const data = await originalJson();
          const object = data && typeof data === 'object' ? data : {};
          sample.body_read = true;
          sample.provider = typeof object.provider === 'string' ? object.provider : null;
          sample.error_code = typeof object.error_code === 'string' ? object.error_code : null;
          sample.request_id = typeof object.request_id === 'string' ? object.request_id : null;
          sample.suggestion_count = Array.isArray(object.suggestions) ? object.suggestions.length : null;
          return data;
        } catch (error) {
          sample.body_error = true;
          throw error;
        }
      };
      return response;
    } catch (error) {
      sample.network_error = true;
      throw error;
    } finally {
      // The app unlocks controls after JSON parsing and rendering.
      setTimeout(finish, 0);
    }
  };
  new MutationObserver(finish).observe(document, {
    subtree: true, childList: true, attributes: true, characterData: true
  });
})();
