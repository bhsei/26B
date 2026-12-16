(function (root, factory) {
  const api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  else root.OutliersFeedback = api;
})(globalThis, function () {
  'use strict';

  const systemTimers = {
    setTimeout: (callback, ms) => globalThis.setTimeout(callback, ms),
    clearTimeout: id => globalThis.clearTimeout(id),
    now: () => Date.now()
  };

  class RequestError extends Error {
    constructor(message, {status = 0, code = '', retryable = false, retryAfterMs = 0} = {}) {
      super(message);
      this.name = 'RequestError';
      this.status = status;
      this.code = code;
      this.retryable = retryable;
      this.retryAfterMs = retryAfterMs;
    }
  }

  function cancelled() {
    return new RequestError('The older save was replaced by a newer choice.', {code: 'CANCELLED'});
  }

  function withTimeout(operation, timeoutMs, {signal, timers = systemTimers} = {}) {
    return new Promise((resolve, reject) => {
      const controller = new AbortController();
      let settled = false;
      let timer;
      const finish = (error, value) => {
        if (settled) return;
        settled = true;
        timers.clearTimeout(timer);
        signal?.removeEventListener('abort', onAbort);
        if (error) reject(error);
        else resolve(value);
      };
      const onAbort = () => {
        finish(cancelled());
        controller.abort();
      };
      if (signal?.aborted) { onAbort(); return; }
      signal?.addEventListener('abort', onAbort, {once: true});
      timer = timers.setTimeout(() => {
        finish(new RequestError('The request timed out. Please try again.', {
          code: 'REQUEST_TIMEOUT', retryable: true
        }));
        controller.abort();
      }, timeoutMs);
      Promise.resolve().then(() => {
        if (controller.signal.aborted) throw cancelled();
        return operation(controller.signal);
      }).then(value => finish(null, value), error => finish(error));
    });
  }

  function pause(ms, signal, timers) {
    return new Promise((resolve, reject) => {
      if (signal.aborted) { reject(cancelled()); return; }
      const stop = () => {
        timers.clearTimeout(timer);
        reject(cancelled());
      };
      const timer = timers.setTimeout(() => {
        signal.removeEventListener('abort', stop);
        resolve();
      }, ms);
      signal.addEventListener('abort', stop, {once: true});
    });
  }

  function retryAfter(value, now = Date.now()) {
    if (!value) return 0;
    if (/^\d+(?:\.\d+)?$/.test(value.trim())) return Number(value) * 1000;
    const date = Date.parse(value);
    return Number.isFinite(date) ? Math.max(0, date - now) : 0;
  }

  async function readResponse(response) {
    if (response.status === 204) return null;
    let data;
    try { data = await response.json(); }
    catch {
      if (response.ok) {
        throw new RequestError('The server returned an unreadable response. Please try again.', {
          status: response.status, code: 'INVALID_RESPONSE'
        });
      }
    }
    if (!response.ok) {
      const detail = data?.detail;
      const message = Array.isArray(detail)
        ? detail.map(item => item.msg).filter(Boolean).join(' ')
        : (typeof detail === 'string' ? detail : 'The server could not complete the request.');
      throw new RequestError(message || 'Request failed.', {
        status: response.status,
        code: data?.error_code || '',
        retryable: [408, 429, 500, 502, 503, 504].includes(response.status),
        retryAfterMs: retryAfter(response.headers?.get('Retry-After'))
      });
    }
    return data;
  }

  function normalizeError(error) {
    if (error instanceof RequestError) return error;
    if (error instanceof TypeError || error?.name === 'TypeError') {
      return new RequestError('Could not reach the server. Please try again.', {
        code: 'NETWORK_ERROR', retryable: true
      });
    }
    return new RequestError(error?.message || 'The save failed. Please try again.');
  }

  function createSaver({send, onChange = () => {}, timeoutMs = 5000, maxAttempts = 3,
                        delays = [1000, 2000], maxAutomaticWaitMs = 5000,
                        timers = systemTimers}) {
    const jobs = new Map();
    let hasSaved = false;
    const snapshot = () => ({hasSaved, jobs: Array.from(jobs.values(), job => ({
      requestId: job.requestId, action: job.action, suggestionId: job.suggestionId,
      state: job.state, attempt: job.attempt,
      message: job.error?.message || '', retryAt: job.retryAt
    }))});
    const notify = () => onChange(snapshot());
    const current = job => jobs.get(job.requestId) === job;

    function run(job) {
      if (job.running) return job.promise;
      if (job.retryAt > timers.now()) {
        job.error = new RequestError(
          `Please wait ${Math.ceil((job.retryAt - timers.now()) / 1000)} seconds before retrying.`,
          {status: 429, code: 'RETRY_LATER'}
        );
        notify();
        return Promise.reject(job.error);
      }
      job.running = true;
      job.state = 'saving';
      job.error = null;
      job.retryAt = 0;
      job.controller = new AbortController();
      job.promise = (async () => {
        try {
          for (let attempt = 1; attempt <= maxAttempts; attempt += 1) {
            if (!current(job) || job.controller.signal.aborted) throw cancelled();
            job.attempt = attempt;
            job.state = 'saving';
            notify();
            try {
              await withTimeout(signal => send({
                requestId: job.requestId, action: job.action, suggestionId: job.suggestionId
              }, signal), timeoutMs, {signal: job.controller.signal, timers});
              if (!current(job) || job.controller.signal.aborted) throw cancelled();
              jobs.delete(job.requestId);
              hasSaved = true;
              notify();
              return true;
            } catch (originalError) {
              if (!current(job) || job.controller.signal.aborted) throw cancelled();
              const error = normalizeError(originalError);
              job.retryAt = error.retryAfterMs ? timers.now() + error.retryAfterMs : 0;
              if (!error.retryable || attempt === maxAttempts
                  || error.retryAfterMs > maxAutomaticWaitMs) throw error;
              job.state = 'waiting';
              notify();
              await pause(Math.max(delays[attempt - 1] || 0, error.retryAfterMs),
                job.controller.signal, timers);
            }
          }
        } catch (error) {
          if (!current(job) || job.controller.signal.aborted) throw cancelled();
          job.state = 'failed';
          job.error = normalizeError(error);
          notify();
          throw job.error;
        } finally {
          job.running = false;
        }
      })();
      return job.promise;
    }

    function save(requestId, action, suggestionId = null) {
      const old = jobs.get(requestId);
      if (old && old.action === action && old.suggestionId === suggestionId) return run(old);
      old?.controller?.abort();
      const job = {requestId, action, suggestionId, state: 'saving', running: false,
        attempt: 0, error: null, retryAt: 0, controller: null, promise: null};
      jobs.set(requestId, job);
      return run(job);
    }

    async function retryFailed() {
      const failed = Array.from(jobs.values()).filter(job => job.state === 'failed');
      return Promise.allSettled(failed.map(run));
    }

    function clear() {
      for (const job of jobs.values()) job.controller?.abort();
      jobs.clear();
      hasSaved = false;
      notify();
    }

    return {save, retryFailed, snapshot, clear};
  }

  return {RequestError, withTimeout, readResponse, retryAfter, normalizeError, createSaver};
});
