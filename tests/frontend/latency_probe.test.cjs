const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const source = fs.readFileSync(path.join(__dirname, '../../scripts/latency_probe.js'), 'utf8');

function fixture({status = 201, body = {provider: 'mock', request_id: 'r1', suggestions: [{}]}, json} = {}) {
  let click, mutation, clock = 0;
  const queue = [];
  const button = {disabled: true};
  let visible = false;
  const response = {status, json: json || (async () => body)};
  const window = {fetch: async () => response};
  const document = {
    addEventListener(name, callback) { if (name === 'click') click = callback; },
    getElementById(id) {
      return id === 'generate' ? button : id === 'tab-speak'
        ? {classList: {contains: () => visible}} : null;
    }
  };
  vm.runInNewContext(source, {
    window, document, URL, location: {href: 'http://127.0.0.1/app'},
    performance: {now: () => clock},
    requestAnimationFrame: callback => queue.push(callback),
    setTimeout: callback => queue.push(callback),
    MutationObserver: class { constructor(callback) { mutation = callback; } observe() {} }
  });
  return {
    window, response,
    click() { click({target: {closest: () => true}}); },
    render(time = 150) { clock = time; visible = true; button.disabled = false; mutation(); },
    unlock(time = 150) { clock = time; button.disabled = false; mutation(); },
    flush() { while (queue.length) queue.shift()(); },
    get sample() { return window.__latencyProbe.sample; }
  };
}

test('a successful timing waits for body parsing, visible results and unlocked controls', async () => {
  const f = fixture(); f.click();
  const response = await f.window.fetch('/api/suggestions');
  f.flush(); assert.equal(f.sample.done, false);
  await response.json(); f.flush(); assert.equal(f.sample.done, false);
  f.render(125); f.flush();
  assert.equal(f.sample.outcome, 'success');
  assert.equal(f.sample.elapsed_ms, 125);
  assert.equal(f.sample.requests, 1);
  assert.equal(f.sample.provider, 'mock');
  assert.equal(f.sample.result_visible, true);
});

test('a fast HTTP 503 is an error, even if its message is hidden by the page', async () => {
  const f = fixture({status: 503, body: {error_code: 'STORAGE_UNAVAILABLE', detail: 'private text'}});
  f.click(); const response = await f.window.fetch('/api/suggestions'); await response.json();
  f.unlock(10); f.flush();
  assert.equal(f.sample.outcome, 'http_error');
  assert.equal(f.sample.http_status, 503);
  assert.equal(f.sample.error_code, 'STORAGE_UNAVAILABLE');
  assert.equal(f.sample.result_visible, false);
  assert.equal(JSON.stringify(f.sample).includes('private text'), false);
});

test('headers alone do not turn an indefinitely stalled body into a successful timing', async () => {
  const f = fixture({json: () => new Promise(() => {})}); f.click();
  const response = await f.window.fetch('/api/suggestions'); void response.json();
  f.render(200); f.flush();
  assert.equal(f.sample.done, false);
  assert.equal(f.sample.elapsed_ms, undefined);
});

test('a malformed response keeps its original error and is not reported as success', async () => {
  const error = new SyntaxError('not JSON');
  const f = fixture({json: async () => { throw error; }}); f.click();
  const response = await f.window.fetch('/api/suggestions');
  await assert.rejects(response.json(), e => e === error);
  f.unlock(); f.flush(); assert.equal(f.sample.outcome, 'body_error');
});

test('an old scheduled rendering callback cannot complete a newer generation', async () => {
  const f = fixture(); f.click();
  const response = await f.window.fetch('/api/suggestions'); await response.json();
  f.render(); const old = f.sample;
  f.click(); const current = f.sample; f.flush();
  assert.notEqual(current, old);
  assert.equal(current.done, false);
});
