const assert = require('node:assert/strict');
const test = require('node:test');
const {open, response, flush, TUTORIAL_KEY} = require('./page.cjs');

const noCalls = async () => { throw new Error('The tutorial must not call the server.'); };
const firstVisit = (place = '', options = {}) => open(noCalls, place, {storage: {}, ...options});
const visible = page => !page.get('tutorial').hidden;
const tab = page => ['tab-context', 'tab-speak'].filter(id => page.get(id).classList.contains('active'));
const symbols = page => page.get('tiles-container').children.map(tile => tile.dataset.symbol);

async function walk(page) {
  const seen = [];
  while (visible(page)) {
    seen.push({title: page.text('tutorial-title'), progress: page.text('tutorial-progress'),
      target: page.scrolled, tab: tab(page).join(), next: page.text('tutorial-next')});
    assert.ok(seen.length < 20, 'the tutorial must end');
    await page.click('tutorial-next');
  }
  return seen;
}

test('the first sign-in opens the tutorial and the page behind it is blocked', async () => {
  const page = await firstVisit();
  assert.ok(visible(page));
  assert.equal(page.text('tutorial-title'), 'Where are you?');
  assert.equal(page.text('tutorial-progress'), 'Step 1 of 8');
  assert.equal(page.get('tutorial-back').hidden, true);
  assert.equal(page.focused, page.get('tutorial-next'));
  await page.click('suggest-for-me');
  assert.equal(page.calls.length, 0);
  assert.equal(page.text('suggest-message'), '');
});

test('the steps circle the important sections in the order of use', async () => {
  const page = await firstVisit();
  const steps = await walk(page);
  assert.deepEqual(steps.map(step => step.target.id || step.target.className), [
    'scene-input-group', 'suggest-for-me', 'tiles-container', 'intent', 'photo-upload-container',
    'generate', 'results', 'actions']);
  assert.deepEqual(steps.map(step => step.tab),
    [...Array(6).fill('tab-context'), 'tab-speak', 'tab-speak']);
  assert.deepEqual(steps.map(step => step.progress), steps.map((_, i) => `Step ${i + 1} of 8`));
  assert.deepEqual([...new Set(steps.map(step => step.next))], ['Next', 'Start using the app']);
  // The Confirm button row, not the button row of the tutorial card.
  assert.equal(steps[7].target.querySelectorAll('button')[0].id, 'speak');
});

test('example symbols and sentences are shown, then everything is put back', async () => {
  const page = await firstVisit();
  const status = page.text('status');
  assert.equal(page.get('scene').value, 'café');
  assert.ok(symbols(page).includes('coffee'));
  assert.match(page.text('results'), /^Example/);
  assert.equal(page.get('results').querySelectorAll('input').length, 0);
  await walk(page);
  assert.equal(page.get('scene').value, '');
  assert.deepEqual(symbols(page), ['help']);
  assert.match(page.text('results'), /Your sentence options will appear here/);
  assert.deepEqual(tab(page), ['tab-context']);
  assert.equal(page.get('show-tutorial').blocked('inert'), false);
  assert.equal(page.focused, page.get('show-tutorial'));
  assert.equal(page.text('status'), status);
  assert.deepEqual([page.calls, page.spoken], [[], []]);
});

test('Back returns to the step before', async () => {
  const page = await firstVisit();
  await page.click('tutorial-next');
  assert.equal(page.get('tutorial-back').hidden, false);
  await page.click('tutorial-back');
  assert.equal(page.text('tutorial-title'), 'Where are you?');
  assert.equal(page.focused, page.get('tutorial-next'));
});

for (const [name, close] of [
  ['Skip', page => page.click('tutorial-skip')],
  ['Escape', page => page.fire('keydown', {key: 'Escape'})],
  ['the last step', page => walk(page)]
]) {
  test(`${name} closes the tutorial and it does not open again by itself`, async () => {
    const storage = {};
    const page = await firstVisit('', {storage});
    await close(page);
    assert.equal(visible(page), false);
    assert.deepEqual(storage, {[TUTORIAL_KEY]: 'seen'});
    assert.equal(visible(await firstVisit('', {storage})), false);
  });
}

test('another account on the same browser gets the tutorial, and no email is stored', async () => {
  const storage = {[TUTORIAL_KEY]: 'seen'};
  const page = await firstVisit('', {storage,
    me: response(200, {csrf_token: 'csrf-test', user: {id: 'u2', email: 'second@example.test'}})});
  assert.ok(visible(page));
  await page.click('tutorial-skip');
  assert.equal(JSON.stringify(storage).includes('@'), false);
});

test('Show tutorial opens it again and keeps the symbols and words of the user', async () => {
  const page = await open(noCalls, 'post office');
  assert.equal(visible(page), false);
  page.tile('parcel').click();
  page.get('intent').value = 'two parcels';
  await page.click('show-tutorial');
  assert.ok(visible(page));
  assert.equal(page.get('scene').value, 'post office');
  await walk(page);
  assert.deepEqual(page.active(), ['parcel']);
  assert.equal(page.get('intent').value, 'two parcels');
});

test('sentences the user already has stay, with their choice and their page', async () => {
  const page = await open(async () => response(201, {request_id: 'r1', provider: 'mock', notice: '',
    suggestions: [{id: 's1', text: 'Coffee, please.'}]}));
  page.tile('coffee').click();
  page.get('context-form').dispatch('submit');
  await flush();
  assert.deepEqual(tab(page), ['tab-speak']);
  const [choice] = page.get('results').querySelectorAll('input');
  choice.checked = true;
  await page.click('show-tutorial');
  assert.deepEqual(tab(page), ['tab-context']);
  assert.equal(page.text('results'), 'Coffee, please.');
  await page.click('tutorial-skip');
  assert.deepEqual(tab(page), ['tab-speak']);
  assert.equal(page.get('results').querySelectorAll('input')[0], choice);
  assert.equal(choice.checked, true);
});

test('leaving halfway removes the example place, and the tutorial opens again next time', async () => {
  const storage = {};
  const page = await firstVisit('', {storage});
  page.fire('pagehide');
  assert.equal(page.get('scene').value, '');
  assert.deepEqual(storage, {});
});

test('it does not open while the app is working', async () => {
  let finish;
  const page = await open(() => new Promise(resolve => { finish = resolve; }));
  page.tile('coffee').click();
  page.get('context-form').dispatch('submit');
  await flush();
  await page.click('show-tutorial');
  assert.equal(visible(page), false);
  finish(response(503, {error_code: 'X', message: 'Unavailable.'}));
  await flush();
});

test('without a session or browser storage the page still works', async () => {
  const signedOut = await firstVisit('', {me: response(401, {error_code: 'AUTH', message: 'Sign in.'})});
  assert.equal(visible(signedOut), false);
  const blocked = await firstVisit('', {storage: null});
  assert.ok(visible(blocked));
  await blocked.click('tutorial-skip');
  assert.equal(visible(blocked), false);
});
