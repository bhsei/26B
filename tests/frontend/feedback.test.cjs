const assert = require('node:assert/strict');
const test = require('node:test');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const tools = require('../../app/static/feedback.js');

const root = path.resolve(__dirname, '../..');
const script = fs.readFileSync(path.join(root, 'app/static/app.js'), 'utf8');
const helper = fs.readFileSync(path.join(root, 'app/static/feedback.js'), 'utf8');
const flush = async () => { for (let i = 0; i < 80; i += 1) await Promise.resolve(); };

class Clock {
  constructor() { this.time = 100000; this.next = 1; this.tasks = new Map(); }
  setTimeout = (fn, ms) => {
    const id = this.next++;
    this.tasks.set(id, {at: this.time + ms, fn});
    return id;
  };
  clearTimeout = id => this.tasks.delete(id);
  now = () => this.time;
  async advance(ms) {
    await flush();
    const end = this.time + ms;
    while (true) {
      const next = [...this.tasks].filter(([, task]) => task.at <= end)
        .sort((a, b) => a[1].at - b[1].at || a[0] - b[0])[0];
      if (!next) break;
      this.time = next[1].at;
      this.tasks.delete(next[0]);
      next[1].fn();
      await flush();
    }
    this.time = end;
    await flush();
  }
}

function deferred() {
  let resolve, reject;
  const promise = new Promise((yes, no) => { resolve = yes; reject = no; });
  return {promise, resolve, reject};
}

function response(status, data = {}, headers = {}) {
  return {status, ok: status >= 200 && status < 300,
    headers: new Headers(headers), json: async () => data};
}

const transient = () => new tools.RequestError('Storage unavailable.', {
  status: 503, code: 'STORAGE_UNAVAILABLE', retryable: true
});

test('a hung operation times out and its late completion cannot change the result', async () => {
  const clock = new Clock();
  const slow = deferred();
  let signal;
  const result = tools.withTimeout(s => { signal = s; return slow.promise; }, 5000,
    {timers: clock}).catch(error => error);
  await clock.advance(4999);
  assert.equal(signal.aborted, false);
  await clock.advance(1);
  assert.equal((await result).code, 'REQUEST_TIMEOUT');
  assert.equal(signal.aborted, true);
  slow.resolve('too late');
  await flush();
  assert.equal((await result).code, 'REQUEST_TIMEOUT');
  assert.equal(clock.tasks.size, 0);
});

test('transient failures retry the same immutable feedback and then succeed', async () => {
  const clock = new Clock();
  const sent = [];
  const saver = tools.createSaver({timers: clock, send: async job => {
    sent.push({...job});
    if (sent.length < 3) throw transient();
  }});
  const result = saver.save('r1', 'accepted', 's1');
  await clock.advance(3000);
  assert.equal(await result, true);
  assert.deepEqual(sent, Array.from({length: 3}, () => ({
    requestId: 'r1', action: 'accepted', suggestionId: 's1'
  })));
  assert.equal(saver.snapshot().jobs.length, 0);
});

test('three timed-out attempts stop and retain the selection for manual retry', async () => {
  const clock = new Clock();
  let recovered = false;
  const signals = [];
  const saver = tools.createSaver({timers: clock, send: async (_, signal) => {
    signals.push(signal);
    if (!recovered) await new Promise(() => {});
  }});
  const result = saver.save('r1', 'accepted', 's1').catch(error => error);
  await clock.advance(18000);
  assert.equal((await result).code, 'REQUEST_TIMEOUT');
  assert.equal(signals.length, 3);
  assert.ok(signals.every(signal => signal.aborted));
  assert.equal(saver.snapshot().jobs[0].state, 'failed');
  await clock.advance(60000);
  assert.equal(signals.length, 3);
  recovered = true;
  await saver.retryFailed();
  assert.equal(signals.length, 4);
  assert.equal(saver.snapshot().jobs.length, 0);
});

for (const status of [400, 401, 403, 404, 409, 422]) {
  test(`HTTP ${status} is not automatically retried`, async () => {
    const clock = new Clock();
    let attempts = 0;
    const saver = tools.createSaver({timers: clock, send: async () => {
      attempts += 1;
      return tools.readResponse(response(status, {detail: 'Permanent failure.'}));
    }});
    const result = saver.save('r1', 'accepted', 's1').catch(error => error);
    await clock.advance(60000);
    assert.equal((await result).status, status);
    assert.equal(attempts, 1);
  });
}

test('network failures are retried only three times', async () => {
  const clock = new Clock();
  let attempts = 0;
  const saver = tools.createSaver({timers: clock, send: async () => {
    attempts += 1;
    throw new TypeError('fetch failed');
  }});
  const result = saver.save('r1', 'accepted', 's1').catch(error => error);
  await clock.advance(60000);
  assert.equal((await result).code, 'NETWORK_ERROR');
  assert.equal(attempts, 3);
});

test('a duplicate click shares the already running save', async () => {
  const clock = new Clock();
  const slow = deferred();
  let attempts = 0;
  const saver = tools.createSaver({timers: clock, send: () => {
    attempts += 1;
    return slow.promise;
  }});
  const first = saver.save('r1', 'accepted', 's1');
  const second = saver.save('r1', 'accepted', 's1');
  assert.equal(first, second);
  await flush();
  assert.equal(attempts, 1);
  slow.resolve();
  await first;
});

test('Reject cancels an older Accept retry before it can be sent', async () => {
  const clock = new Clock();
  const sent = [];
  const saver = tools.createSaver({timers: clock, send: async job => {
    sent.push(job.action);
    if (job.action === 'accepted') throw transient();
  }});
  const old = saver.save('r1', 'accepted', 's1').catch(error => error);
  await flush();
  const rejection = saver.save('r1', 'rejected');
  await clock.advance(30000);
  assert.equal((await old).code, 'CANCELLED');
  assert.equal(await rejection, true);
  assert.deepEqual(sent, ['accepted', 'rejected']);
});

test('a late old response cannot erase a newer pending selection', async () => {
  const clock = new Clock();
  const first = deferred(), second = deferred();
  const saver = tools.createSaver({timers: clock, send: job =>
    job.suggestionId === 's1' ? first.promise : second.promise});
  const old = saver.save('r1', 'accepted', 's1').catch(error => error);
  await flush();
  const latest = saver.save('r1', 'accepted', 's2');
  await flush();
  first.resolve();
  await flush();
  assert.equal((await old).code, 'CANCELLED');
  assert.equal(saver.snapshot().jobs[0].suggestionId, 's2');
  second.resolve();
  assert.equal(await latest, true);
});

test('saving another request does not discard an earlier failed save', async () => {
  const clock = new Clock();
  const saver = tools.createSaver({timers: clock, maxAttempts: 1, send: async job => {
    if (job.requestId === 'r1') throw transient();
  }});
  await saver.save('r1', 'accepted', 's1').catch(() => {});
  await saver.save('r2', 'accepted', 's2');
  assert.equal(saver.snapshot().jobs.length, 1);
  assert.equal(saver.snapshot().jobs[0].requestId, 'r1');
});

test('Retry-After is respected without an unbounded automatic wait', async () => {
  const clock = new Clock();
  let attempts = 0;
  const saver = tools.createSaver({timers: clock, send: async () => {
    attempts += 1;
    if (attempts === 1) throw new tools.RequestError('Wait.', {
      status: 429, retryable: true, retryAfterMs: 30000
    });
  }});
  await saver.save('r1', 'accepted', 's1').catch(() => {});
  await saver.retryFailed();
  assert.equal(attempts, 1);
  await clock.advance(30000);
  await saver.retryFailed();
  assert.equal(attempts, 2);
  assert.equal(saver.snapshot().jobs.length, 0);
});

test('a short Retry-After controls the automatic retry delay', async () => {
  const clock = new Clock();
  const times = [];
  const saver = tools.createSaver({timers: clock, send: async () => {
    times.push(clock.now());
    if (times.length === 1) throw new tools.RequestError('Wait.', {
      status: 429, retryable: true, retryAfterMs: 2000
    });
  }});
  const result = saver.save('r1', 'accepted', 's1');
  await clock.advance(2000);
  await result;
  assert.deepEqual(times, [100000, 102000]);
});

test('HTTP error metadata survives a non-JSON response', async () => {
  const res = response(503);
  res.json = async () => { throw new SyntaxError('HTML response'); };
  await assert.rejects(tools.readResponse(res), error => error.status === 503 && error.retryable);
  const invalid = response(200);
  invalid.json = res.json;
  await assert.rejects(tools.readResponse(invalid), error => error.code === 'INVALID_RESPONSE');
});

test('Retry-After accepts seconds and HTTP dates', () => {
  const now = Date.parse('2026-12-08T15:00:00Z');
  assert.equal(tools.retryAfter('2', now), 2000);
  assert.equal(tools.retryAfter('Tue, 08 Dec 2026 15:00:03 GMT', now), 3000);
  assert.equal(tools.retryAfter('invalid', now), 0);
});

test('sign-out cleanup aborts pending requests and future retries', async () => {
  const clock = new Clock();
  let attempts = 0;
  const saver = tools.createSaver({timers: clock, send: async () => {
    attempts += 1;
    throw transient();
  }});
  const result = saver.save('r1', 'accepted', 's1').catch(error => error);
  await flush();
  saver.clear();
  await clock.advance(60000);
  assert.equal((await result).code, 'CANCELLED');
  assert.equal(attempts, 1);
  assert.deepEqual(saver.snapshot(), {hasSaved: false, jobs: []});
});

function browser(fetchHandler, {full = false, auth = () => response(200, {
  csrf_token: 'csrf-test', user: {id: 'u1', email: 'owner@example.test'}
})} = {}) {
  const clock = new Clock();
  const elements = new Map();
  const events = [];
  const calls = [];
  const documentEvents = {};
  let utterance;
  function element(id = '') {
    return {id, value: '', textContent: '', disabled: false, hidden: false,
      style: {}, dataset: {}, files: [], listeners: {}, children: [],
      classList: {add() {}, remove() {}, toggle() {}},
      querySelectorAll: () => [], replaceChildren() { this.children = []; },
      append(...items) { this.children.push(...items); },
      prepend(...items) { this.children.unshift(...items); },
      addEventListener(name, fn) { this.listeners[name] = fn; }};
  }
  const get = id => {
    if (!elements.has(id)) elements.set(id, element(id));
    return elements.get(id);
  };
  const speech = {cancel() {}, speak(value) { utterance = value; events.push('speech'); }};
  const sandbox = {Headers, AbortController, setTimeout: clock.setTimeout,
    clearTimeout: clock.clearTimeout,
    Date: class extends Date { static now() { return clock.now(); } },
    window: {speechSynthesis: speech, addEventListener() {},
      location: {assign(value) { events.push(`navigate:${value}`); }}},
    speechSynthesis: speech, SpeechSynthesisUtterance: class { constructor(text) { this.text = text; } },
    document: {getElementById: get, createElement: () => element(), createTextNode: text => text,
      addEventListener(name, fn) { (documentEvents[name] ||= []).push(fn); },
      querySelector: selector => selector === 'main' ? get('main') : ({value: 's1'}),
      querySelectorAll: selector =>
        selector === '.tile-btn.active' ? [{dataset: {symbol: 'water'}}] : []},
    showAccountControls() {},
    fetch: async (url, options = {}) => {
      calls.push({url, options});
      if (url === '/api/auth/me') return auth(url, options);
      return fetchHandler(url, options, {events, calls});
    }};
  const context = vm.createContext(sandbox);
  vm.runInContext(helper, context);
  vm.runInContext(full ? script : script.slice(0,
    script.indexOf("document.querySelectorAll('.tile-btn')")), context);
  return {clock, calls, events, get, context, utterance: () => utterance,
    run: code => vm.runInContext(code, context),
    click: id => get(id).listeners.click(),
    fireDocument: name => (documentEvents[name] || []).forEach(fn => fn()),
    prepare() {
      vm.runInContext("current={request_id:'r1',suggestions:[{id:'s1',text:'Water, please.'}]};", context);
    }};
}

test('speech starts before saving, and its end cannot hide an unsaved notice', async () => {
  const page = browser(async () => response(503, {detail: 'Storage unavailable.'}));
  page.prepare();
  page.click('speak');
  assert.deepEqual(page.events, ['speech']);
  await page.clock.advance(3000);
  assert.match(page.get('save-status').textContent, /not saved/i);
  assert.equal(page.get('retry-save').hidden, false);
  page.utterance().onend();
  assert.equal(page.get('status').textContent, 'Finished speaking.');
  assert.match(page.get('save-status').textContent, /not saved/i);
  assert.equal(page.calls.filter(call => call.url.endsWith('/feedback')).length, 3);
  assert.equal(page.calls.some(call => call.url === '/api/suggestions'), false);
});

test('manual Retry saves the original selection without speaking again', async () => {
  let recovered = false;
  const page = browser(async () => response(recovered ? 200 : 503, {detail: 'Unavailable.'}));
  page.prepare();
  page.click('speak');
  await page.clock.advance(3000);
  recovered = true;
  await page.click('retry-save');
  assert.equal(page.get('save-status').textContent, 'Saved.');
  assert.equal(page.get('retry-save').hidden, true);
  assert.deepEqual(page.events, ['speech']);
  const request = page.calls.filter(call => call.url.endsWith('/feedback')).at(-1);
  assert.deepEqual(JSON.parse(request.options.body), {action: 'accepted', suggestion_id: 's1'});
  assert.equal(request.options.headers.get('X-CSRF-Token'), 'csrf-test');
  assert.equal(request.options.credentials, 'same-origin');
});

test('Reject persists rejection before exactly one generation', async () => {
  const order = [];
  const page = browser(async (url, options) => {
    if (url.endsWith('/feedback')) {
      order.push(JSON.parse(options.body).action);
      return response(200);
    }
    order.push('generation');
    assert.equal(JSON.parse(options.body).parent_request_id, 'r1');
    return response(201, {request_id: 'r2', suggestions: [], notice: 'No new options.'});
  });
  page.prepare();
  const first = page.click('reject');
  const second = page.click('reject');
  await first;
  await second;
  assert.deepEqual(order, ['rejected', 'generation']);
});

test('failed rejection never spends a generation request', async () => {
  const page = browser(async () => response(503, {detail: 'Storage unavailable.'}));
  page.prepare();
  const action = page.click('reject');
  await page.clock.advance(3000);
  await action;
  assert.equal(page.calls.filter(call => call.url.endsWith('/feedback')).length, 3);
  assert.equal(page.calls.some(call => call.url === '/api/suggestions'), false);
  assert.equal(page.run('busy'), false);
  assert.match(page.get('save-status').textContent, /not saved/i);
});

test('a hung response body times out and leaves a visible Retry control', async () => {
  const page = browser(async () => ({status: 200, ok: true,
    json: () => new Promise(() => {})}));
  page.prepare();
  page.click('speak');
  await page.clock.advance(18000);
  assert.match(page.get('save-status').textContent, /not saved/i);
  assert.equal(page.get('retry-save').hidden, false);
  const sent = page.calls.filter(call => call.url.endsWith('/feedback'));
  assert.equal(sent.length, 3);
  assert.ok(sent.every(call => call.options.signal.aborted));
});

test('a hung generation unlocks the form and is never automatically repeated', async () => {
  const page = browser(() => new Promise(() => {}));
  const action = page.get('context-form').listeners.submit({preventDefault() {}});
  await page.clock.advance(25000);
  await action;
  assert.equal(page.run('busy'), false);
  assert.match(page.get('status').textContent, /timed out/i);
  assert.equal(page.calls.filter(call => call.url === '/api/suggestions').length, 1);
});

test('save and speech statuses stay outside both tab panels', () => {
  const html = fs.readFileSync(path.join(root, 'app/static/index.html'), 'utf8');
  const lastSection = html.lastIndexOf('</section>');
  assert.ok(html.indexOf('id="status"') > lastSection);
  assert.ok(html.indexOf('id="save-status"') > lastSection);
  assert.ok(html.indexOf('id="retry-save"') > lastSection);
  assert.ok(html.indexOf('/static/feedback.js') < html.indexOf('/static/app.js'));
});

test('a stalled sign-in clears the password and re-enables the button without retries', async () => {
  const page = browser(() => new Promise(() => {}));
  const login = fs.readFileSync(path.join(root, 'app/static/login.js'), 'utf8');
  page.get('email').value = 'owner@example.test';
  page.get('password').value = 'synthetic-password';
  vm.runInContext(login, page.context);
  const submit = page.get('login-form').listeners.submit({preventDefault() {}});
  await page.clock.advance(5000);
  await submit;
  assert.equal(page.get('password').value, '');
  assert.equal(page.get('login-btn').disabled, false);
  assert.match(page.get('login-status').textContent, /timed out/i);
  assert.equal(page.calls.filter(call => call.url === '/api/auth/login').length, 1);
  const html = fs.readFileSync(path.join(root, 'app/static/login.html'), 'utf8');
  assert.ok(html.indexOf('/static/feedback.js') < html.indexOf('/static/login.js'));
});

test('the full page still displays the account and signs out with CSRF protection', async () => {
  const page = browser(async () => response(204), {full: true});
  await flush();
  const bar = page.get('main').children.find(item => item.className === 'account-controls');
  assert.ok(bar);
  assert.equal(bar.children[0].textContent, 'owner@example.test');
  await bar.children[1].listeners.click();
  const logout = page.calls.find(call => call.url === '/api/auth/logout');
  assert.equal(logout.options.method, 'POST');
  assert.equal(logout.options.headers.get('X-CSRF-Token'), 'csrf-test');
  assert.equal(page.run('current'), null);
  assert.ok(page.events.includes('navigate:/'));
});

test('a session lookup timeout does not redirect and can recover on the next action', async () => {
  let recovered = false;
  const page = browser(async () => response(201, {
    request_id: 'r2', suggestions: [], notice: 'No new options.'
  }), {full: true, auth: () => recovered ? response(200, {
    csrf_token: 'csrf-test', user: {id: 'u1', email: 'owner@example.test'}
  }) : new Promise(() => {})});
  await page.clock.advance(5000);
  assert.match(page.get('status').textContent, /timed out/i);
  assert.equal(page.events.some(item => item.startsWith('navigate:')), false);
  recovered = true;
  await page.get('context-form').listeners.submit({preventDefault() {}});
  assert.equal(page.calls.filter(call => call.url === '/api/auth/me').length, 2);
  assert.equal(page.calls.filter(call => call.url === '/api/suggestions').length, 1);
  assert.equal(page.run('busy'), false);
});

test('an expired session redirects to sign-in without generating anything', async () => {
  const page = browser(async () => { throw new Error('Must not generate.'); }, {
    full: true, auth: () => response(401, {detail: 'Sign in to continue.'})
  });
  await flush();
  assert.ok(page.events.includes('navigate:/'));
  assert.equal(page.calls.length, 1);
});

test('a stalled symbol-table request ends its loading state without automatic retries', async () => {
  const page = browser(() => new Promise(() => {}), {full: true});
  await flush();
  page.fireDocument('DOMContentLoaded');
  const request = page.click('lexicon-btn');
  await page.clock.advance(25000);
  await request;
  assert.match(page.get('lexicon-list').innerHTML, /Unable to load/i);
  assert.equal(page.calls.filter(call => call.url.startsWith('/api/lexicon?')).length, 1);
});
