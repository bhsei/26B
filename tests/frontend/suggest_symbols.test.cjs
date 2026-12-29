const assert = require('node:assert/strict');
const test = require('node:test');
const {open, response, flush, read} = require('./page.cjs');

const html = read('index.html');

const ideas = (...items) => response(200, {symbols: items.map(([symbol, accepted_before = false]) =>
  ({symbol, accepted_before}))});

test('one press sends one protected request and neither generates nor speaks', async () => {
  const page = await open(async () => ideas(['coffee', true], ['water']));
  // The sign-in check at page load also uses 5000 ms.
  const earlier = page.timers.length;
  await page.click('suggest-for-me');
  assert.equal(page.calls.length, 1);
  const {url, options} = page.calls[0];
  assert.equal(url, '/api/suggestions/symbols');
  assert.equal(options.method, 'POST');
  assert.equal(options.headers.get('X-CSRF-Token'), 'csrf-test');
  assert.equal(options.headers.get('Content-Type'), 'application/json');
  assert.deepEqual(JSON.parse(options.body), {symbols:
    ['water', 'coffee', 'sugar', 'milk', 'hot', 'cold', 'take_away', 'eat_in']});
  assert.ok(page.timers.slice(earlier).some(timer => timer.ms === 5000));
  assert.deepEqual(page.spoken, []);
  assert.deepEqual(page.active(), []);
  assert.equal(page.get('suggest-panel').hidden, false);
  assert.equal(page.get('suggest-for-me').attributes['aria-expanded'], 'true');
  assert.equal(page.text('suggest-message'), 'Pick one, or choose None of these. Nothing is spoken.');
  assert.deepEqual(page.options().map(item => item.textContent), ['Coffee Chosen before', 'Water New']);
  assert.equal(page.focused, page.options()[0]);
  assert.deepEqual(page.disabled(), []);
});

test('labels are shown as text, and ideas without a tile are ignored', async () => {
  const page = await open(async () => ideas(['unknown'], ['coffee']));
  page.tile('coffee').querySelector('span').textContent = '<img src=x>';
  await page.click('suggest-for-me');
  assert.equal(page.options().length, 1);
  const [option] = page.options();
  assert.equal(option.querySelector('.suggest-label').textContent, '<img src=x>');
  assert.equal(option.querySelectorAll('img').length, 1);
  assert.equal(option.querySelector('img').src, '/static/symbols/coffee.png');
  assert.equal(option.querySelector('img').alt, '');
  assert.ok([option, ...option.all()].every(item => item.htmlWrites === 0));
  assert.equal(option.classList.contains('tile-btn'), false);
});

test('a place starts with no symbol selected and nothing is sent without a choice', async () => {
  const page = await open(async () => ideas(['water']));
  assert.deepEqual(page.active(), []);
  page.get('context-form').dispatch('submit');
  await flush();
  assert.equal(page.calls.length, 0);
  assert.equal(page.text('status'), 'Select a symbol or enter your intention.');
});

test('picking Coffee while Water is selected leaves only Coffee selected', async () => {
  const page = await open(async url => url.endsWith('/symbols') ? ideas(['coffee'])
    : response(201, {request_id: 'r1', suggestions: [], notice: 'Done.'}));
  page.tile('water').click();
  assert.deepEqual(page.active(), ['water']);
  await page.click('suggest-for-me');
  page.options()[0].click();
  await flush();
  assert.deepEqual(page.active(), ['coffee']);
  assert.equal(page.get('suggest-panel').hidden, true);
  assert.equal(page.text('status'), 'Coffee selected. Press Suggest sentences.');
  assert.equal(page.focused, page.get('generate'));
  assert.equal(page.calls.length, 1);
  page.get('context-form').dispatch('submit');
  await flush();
  assert.equal(page.calls[1].url, '/api/suggestions');
  assert.deepEqual(JSON.parse(page.calls[1].options.body).selected_symbols, ['coffee']);
});

test('picking the tile that is already selected keeps it selected', async () => {
  const page = await open(async () => ideas(['water']));
  page.tile('water').click();
  page.tile('milk').click();
  await page.click('suggest-for-me');
  page.options()[0].click();
  assert.deepEqual(page.active(), ['water']);
});

test('None of these hides the ideas and keeps the selection', async () => {
  const page = await open(async () => ideas(['coffee']));
  page.tile('milk').click();
  await page.click('suggest-for-me');
  await page.click('suggest-none');
  assert.deepEqual(page.active(), ['milk']);
  assert.equal(page.get('suggest-panel').hidden, true);
  assert.equal(page.get('suggest-for-me').attributes['aria-expanded'], 'false');
  assert.equal(page.focused, page.get('suggest-for-me'));
  assert.equal(page.calls.length, 1);
});

test('a double press sends one request', async () => {
  let finish;
  const page = await open(() => new Promise(resolve => { finish = resolve; }));
  const [press] = page.get('suggest-for-me').listeners.click;
  press();
  press();
  await flush();
  assert.equal(page.calls.length, 1);
  assert.equal(page.get('suggest-for-me').disabled, true);
  finish(ideas(['coffee']));
  await flush();
  assert.equal(page.options().length, 1);
  assert.deepEqual(page.disabled(), []);
});

test('an error is shown and the button works again', async () => {
  let failed = false;
  const page = await open(async () => {
    if (failed) return ideas(['coffee']);
    failed = true;
    return response(503, {detail: 'Storage unavailable.'});
  });
  await page.click('suggest-for-me');
  assert.equal(page.text('suggest-message'), 'Storage unavailable.');
  assert.equal(page.get('suggest-panel').hidden, true);
  assert.equal(page.focused, page.get('suggest-for-me'));
  assert.deepEqual(page.disabled(), []);
  await page.click('suggest-for-me');
  assert.equal(page.options().length, 1);
});

test('an empty or unknown place sends nothing', async () => {
  const page = await open(async () => { throw new Error('Must not be called.'); }, '');
  await page.click('suggest-for-me');
  assert.equal(page.text('suggest-message'), 'First type where you are, for example café.');
  await page.type('moon');
  assert.equal(page.text('suggest-message'), '');
  await page.click('suggest-for-me');
  assert.equal(page.text('suggest-message'),
    'No ideas for this place yet. Try café, restaurant or post office, or type what you want to say.');
  assert.equal(page.calls.length, 0);
  assert.deepEqual(page.disabled(), []);
});

test('editing the place hides the ideas', async () => {
  const page = await open(async () => ideas(['coffee']));
  await page.click('suggest-for-me');
  await page.type('post office');
  assert.equal(page.get('suggest-panel').hidden, true);
  assert.equal(page.text('suggest-message'), '');
  assert.ok(page.tile('parcel'));
  assert.deepEqual(page.active(), []);
});

test('a late answer for a previous place is ignored', async () => {
  let finish;
  const page = await open(() => new Promise(resolve => { finish = resolve; }));
  await page.click('suggest-for-me');
  await page.type('restaurant');
  finish(ideas(['coffee']));
  await flush();
  assert.equal(page.get('suggest-panel').hidden, true);
  assert.equal(page.options().length, 0);
  assert.equal(page.text('suggest-message'), '');
  assert.ok(page.tile('order'));
  assert.deepEqual(page.active(), []);
  assert.deepEqual(page.disabled(), []);
});

test('the page keeps its script order and places the ideas inside the form', async () => {
  const page = await open(async () => ideas());
  assert.ok(html.indexOf('/static/app.js') < html.indexOf('/static/suggest.js'));
  const parts = page.get('context-form').all().map(item => item.id);
  const order = ['scene', 'suggest-for-me', 'suggest-message', 'suggest-panel', 'tiles-container']
    .map(id => parts.indexOf(id));
  assert.ok(order.every((at, i) => at > (i ? order[i - 1] : -1)));
});
