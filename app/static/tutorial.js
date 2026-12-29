// Tutorial after sign-in: circles one section at a time and explains it. The page behind
// it cannot be used meanwhile, and everything the tutorial changes is put back at the end.
const TUTORIAL_PLACE = 'café';
const TUTORIAL_GAP = 16;
const TUTORIAL_STEPS = [
  {target: '.scene-input-group', title: 'Where are you?',
    text: 'Type the place, for example café. The symbols change to match the place. Symbol Table explains each symbol.'},
  {target: '#suggest-for-me', title: 'Need an idea?',
    text: 'Suggest for me shows up to four symbols for this place. The ones you used before come first.'},
  {target: '#tiles-container', title: 'Choose your symbols',
    text: 'Press one or more symbols to show what you want. Press a symbol again to remove it.'},
  {target: '#intent', title: 'Or use your own words',
    text: 'You can also type what you want, for example: I do not want sugar.'},
  {target: '.photo-upload-container', title: 'Add a photo, if you like',
    text: 'A photo of the place is optional. The app does not save it.'},
  {target: '#generate', title: 'Get your sentences',
    text: 'Press Suggest sentences. You get up to three sentences.'},
  {target: '#results', tab: 'tab-speak', title: 'Choose a sentence',
    text: 'Pick the sentence that says what you mean.'},
  {target: '.actions', tab: 'tab-speak', title: 'Say it out loud',
    text: 'Confirm and speak reads your sentence aloud. Reject and try again gives you new sentences. Nothing is spoken until you confirm.'}
];
const tutorialPage = document.querySelector('main');
const tutorialRing = el('tutorial-ring');
const tutorialCard = el('tutorial-card');
let tutorialStep = -1;  // -1: closed
let undoTutorial = [];

function tutorialKey() { return `outliers.tutorial.${signedInUser.id}`; }

function tutorialSeen() {
  try { return localStorage.getItem(tutorialKey()) !== null; } catch { return false; }
}

function rememberTutorial() {
  // Without browser storage the tutorial only opens again at the next visit.
  try { if (signedInUser) localStorage.setItem(tutorialKey(), 'seen'); } catch { /* see above */ }
}

function openTab(id) {
  for (const tab of ['tab-context', 'tab-speak']) {
    if (tab === id) el(tab).classList.add('active');
    else el(tab).classList.remove('active');
  }
}

function showExamples() {
  // Only where the user has nothing yet: their own symbols and sentences stay.
  if (!placeTiles().length) {
    const place = el('scene').value;
    el('scene').value = TUTORIAL_PLACE;
    updateTiles();
    undoTutorial.push(() => { el('scene').value = place; updateTiles(); });
  }
  if (!current?.suggestions.length) {
    const before = [...el('results').childNodes];
    const note = document.createElement('p');
    note.className = 'help';
    note.textContent = 'Example';
    const examples = ['I would like a coffee, please.', 'Could I have a coffee, please?'].map(text => {
      const choice = document.createElement('div');
      choice.className = 'choice';
      choice.textContent = text;
      return choice;
    });
    el('results').replaceChildren(note, ...examples);
    undoTutorial.push(() => el('results').replaceChildren(...before));
  }
  const tab = el('tab-speak').classList.contains('active') ? 'tab-speak' : 'tab-context';
  undoTutorial.push(() => openTab(tab));
}

function placeTutorial() {
  if (tutorialStep < 0) return;
  const pad = 6;
  const box = document.querySelector(TUTORIAL_STEPS[tutorialStep].target).getBoundingClientRect();
  const card = tutorialCard.getBoundingClientRect();
  const {clientWidth: width, clientHeight: height} = document.documentElement;
  Object.assign(tutorialRing.style, {left: `${box.left - pad}px`, top: `${box.top - pad}px`,
    width: `${box.width + 2 * pad}px`, height: `${box.height + 2 * pad}px`});
  const below = box.bottom + pad + TUTORIAL_GAP;
  const above = box.top - pad - TUTORIAL_GAP - card.height;
  const lowest = height - card.height - TUTORIAL_GAP;
  // Under the section, else over it, else at the bottom of the screen.
  const top = below <= lowest ? below : above >= TUTORIAL_GAP ? above : lowest;
  const left = Math.min(box.left, width - card.width - TUTORIAL_GAP);
  Object.assign(tutorialCard.style, {top: `${Math.max(top, TUTORIAL_GAP)}px`,
    left: `${Math.max(left, TUTORIAL_GAP)}px`});
}

function showTutorialStep(index) {
  tutorialStep = index;
  const step = TUTORIAL_STEPS[index];
  const last = index === TUTORIAL_STEPS.length - 1;
  openTab(step.tab || 'tab-context');
  el('tutorial-progress').textContent = `Step ${index + 1} of ${TUTORIAL_STEPS.length}`;
  el('tutorial-title').textContent = step.title;
  el('tutorial-text').textContent = step.text;
  el('tutorial-back').hidden = index === 0;
  el('tutorial-skip').hidden = last;
  el('tutorial-next').textContent = last ? 'Start using the app' : 'Next';
  const target = document.querySelector(step.target);
  const tall = target.getBoundingClientRect().height > document.documentElement.clientHeight / 2;
  target.scrollIntoView({block: tall ? 'start' : 'center'});
  placeTutorial();
  // Reading the size between the two changes restarts the drawing animation.
  tutorialRing.classList.remove('draw');
  tutorialRing.getBoundingClientRect();
  tutorialRing.classList.add('draw');
  el('tutorial-next').focus();
}

function startTutorial() {
  if (tutorialStep >= 0 || busy) return;
  showExamples();
  el('tutorial').hidden = false;
  tutorialPage.inert = true;
  showTutorialStep(0);
}

function closeTutorial() {
  if (tutorialStep < 0) return;
  tutorialStep = -1;
  el('tutorial').hidden = true;
  tutorialPage.inert = false;
  undoTutorial.reverse().forEach(undo => undo());
  undoTutorial = [];
}

function endTutorial() {
  closeTutorial();
  rememberTutorial();
  el('show-tutorial').focus();
}

el('show-tutorial').addEventListener('click', startTutorial);
el('tutorial-skip').addEventListener('click', endTutorial);
el('tutorial-back').addEventListener('click', () => showTutorialStep(tutorialStep - 1));
el('tutorial-next').addEventListener('click', () => {
  if (tutorialStep === TUTORIAL_STEPS.length - 1) endTutorial();
  else showTutorialStep(tutorialStep + 1);
});
document.addEventListener('keydown', event => {
  if (event.key === 'Escape' && tutorialStep >= 0) endTutorial();
});
window.addEventListener('resize', placeTutorial);
window.addEventListener('scroll', placeTutorial, {passive: true});
// Leaving halfway must not keep the example place in the field when the browser restores it.
window.addEventListener('pagehide', closeTutorial);

// The first time an account signs in on this browser. app.js reports a failed sign-in check.
void ensureAuth().then(() => { if (!tutorialSeen()) startTutorial(); }).catch(() => {});
