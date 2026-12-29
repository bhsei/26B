import assert from 'node:assert/strict';
import { existsSync } from 'node:fs';
import { createRequire } from 'node:module';
import test from 'node:test';

import { FILES, readMobile, readWebTiles, readWebTutorial } from '../scripts/sync-web.mjs';

for (const [file, readWeb] of Object.entries(FILES)) {
  test(`${file} is the same as on the web page`, () => {
    assert.deepEqual(readMobile(file), readWeb());
  });
}

test('a missing list is an error, not an empty board or tutorial', () => {
  assert.throws(() => readWebTiles('const other = [];'), /contextRules was not found/);
  assert.throws(() => readWebTutorial('const other = [];'), /TUTORIAL_STEPS was not found/);
});

test('a tutorial section the app does not know is an error', () => {
  const source = "const TUTORIAL_STEPS = [\n  {target: '#new', title: 'New', text: 'New'}\n];";
  assert.throws(() => readWebTutorial(source), /Add the new tutorial section #new/);
});

test('the tutorial has the steps of REQ-FUNC-015 in order', () => {
  assert.deepEqual(readWebTutorial().map(step => step.target),
    ['place', 'ideas', 'symbols', 'intent', 'photo', 'generate', 'sentences', 'speak']);
});

test('every picture exists and the symbols fit the server rules', () => {
  const tiles = readWebTiles().flatMap(rule => rule.tiles);
  for (const { image } of tiles) {
    assert.ok(existsSync(new URL(`../../../app${image}`, import.meta.url)), image);
  }
  // docs/API.md: a symbol belongs to one place, and at most 40 are sent for ideas.
  assert.equal(new Set(tiles.map(tile => tile.symbol)).size, tiles.length);
  assert.ok(tiles.length <= 40);
});

test('the web page still offers the save and retry functions the app imports', () => {
  const feedback = createRequire(import.meta.url)('../../../app/static/feedback.js');
  for (const name of ['RequestError', 'withTimeout', 'readResponse', 'normalizeError', 'createSaver']) {
    assert.equal(typeof feedback[name], 'function', name);
  }
});
