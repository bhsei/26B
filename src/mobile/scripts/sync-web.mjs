// Copies what both clients share from the web page (app/static), so they stay the same:
//   src/tiles.json     the places and symbols, `contextRules` in app.js
//   src/tutorial.json  the tutorial texts, `TUTORIAL_STEPS` in tutorial.js
// Run it after one of them changes:
//   npm run sync-web            writes the files
//   npm run sync-web -- --check only reports a difference (exit code 1)
import { readFileSync, writeFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import vm from 'node:vm';

const web = file => readFileSync(new URL(`../../../app/static/${file}`, import.meta.url), 'utf8');
const mobile = file => new URL(`../src/${file}`, import.meta.url);

// The part of the board that stands for each section of the web page.
const TARGETS = {
  '.scene-input-group': 'place',
  '#suggest-for-me': 'ideas',
  '#tiles-container': 'symbols',
  '#intent': 'intent',
  '.photo-upload-container': 'photo',
  '#generate': 'generate',
  '#results': 'sentences',
  '.actions': 'speak',
};

function readConst(source, name, file) {
  const match = source.match(new RegExp(`const ${name} = (\\[[\\s\\S]*?\\r?\\n\\]);`));
  if (!match) throw new Error(`${name} was not found in app/static/${file}.`);
  // The JSON step turns the values of the sandbox into plain arrays and objects.
  return JSON.parse(vm.runInNewContext(`JSON.stringify(${match[1]})`));
}

export function readWebTiles(source = web('app.js')) {
  return readConst(source, 'contextRules', 'app.js').map(rule => ({
    keywords: rule.keywords,
    tiles: rule.tiles.map(({ symbol, label, png }) => ({ symbol, label, image: png })),
  }));
}

export function readWebTutorial(source = web('tutorial.js')) {
  return readConst(source, 'TUTORIAL_STEPS', 'tutorial.js').map(({ target, tab, title, text }) => {
    if (!TARGETS[target]) throw new Error(`Add the new tutorial section ${target} to the app.`);
    return { target: TARGETS[target], pane: tab === 'tab-speak' ? 'speak' : 'context', title, text };
  });
}

export const FILES = { 'tiles.json': readWebTiles, 'tutorial.json': readWebTutorial };

export const readMobile = file => JSON.parse(readFileSync(mobile(file), 'utf8'));

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  for (const [file, read] of Object.entries(FILES)) {
    const wanted = read();
    if (!process.argv.includes('--check')) {
      writeFileSync(mobile(file), `${JSON.stringify(wanted, null, 2)}\n`);
      console.log(`Wrote src/${file}.`);
    } else if (JSON.stringify(wanted) === JSON.stringify(readMobile(file))) {
      console.log(`src/${file} matches the web page.`);
    } else {
      console.error(`src/${file} differs from the web page. Run: npm run sync-web`);
      process.exitCode = 1;
    }
  }
}
