// "Suggest for me": proposes symbols for the current place. It only selects a tile;
// the user still asks for the sentences, and nothing is spoken here.
const SYMBOL_IDEAS_TIMEOUT_MS = 5000;
const NO_IDEAS = 'No ideas for this place yet. Try café, restaurant or post office, or type what you want to say.';
const ideasButton = el('suggest-for-me');
const ideasPanel = el('suggest-panel');

function ideasMessage(text) { el('suggest-message').textContent = text; }

function showIdeasPanel(visible) {
  ideasPanel.hidden = !visible;
  ideasButton.setAttribute('aria-expanded', String(visible));
}

function placeTiles() {
  return [...el('tiles-container').querySelectorAll('.tile-btn')]
    .filter(tile => tile.dataset.symbol !== 'help');
}

function pickIdea(symbol, label) {
  // The first tile of a place is preselected, so the other tiles must be switched off
  // or it would be sent together with the picked one.
  for (const tile of placeTiles()) {
    const wanted = tile.dataset.symbol === symbol;
    if (tile.classList.contains('active') !== wanted) tile.click();
  }
  showIdeasPanel(false);
  ideasMessage('');
  status(`${label} selected. Press Suggest sentences.`);
  el('generate').focus();
}

function ideaOption(tile, acceptedBefore) {
  const label = tile.querySelector('span').textContent;
  const option = document.createElement('button');
  option.type = 'button';
  option.className = 'suggest-option';
  const image = document.createElement('img');
  image.src = tile.querySelector('img').src;
  image.alt = '';
  const name = document.createElement('span');
  name.className = 'suggest-label';
  name.textContent = label;
  const badge = document.createElement('span');
  badge.className = 'suggest-badge';
  badge.textContent = acceptedBefore ? 'Chosen before' : 'New';
  // The space keeps the two texts apart when a screen reader joins them.
  option.append(image, name, ' ', badge);
  option.addEventListener('click', () => pickIdea(tile.dataset.symbol, label));
  return option;
}

async function suggestSymbols() {
  if (busy) return;
  showIdeasPanel(false);
  const place = el('scene').value;
  const symbols = placeTiles().map(tile => tile.dataset.symbol);
  if (!place.trim()) { ideasMessage('First type where you are, for example café.'); return; }
  if (!symbols.length) { ideasMessage(NO_IDEAS); return; }

  let options = [], message;
  lock(true);
  ideasMessage('Looking for ideas…');
  try {
    const data = await api('/api/suggestions/symbols', {
      method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({symbols})
    }, SYMBOL_IDEAS_TIMEOUT_MS);
    const tiles = new Map(placeTiles().map(tile => [tile.dataset.symbol, tile]));
    options = data.symbols.filter(idea => tiles.has(idea.symbol))
      .map(idea => ideaOption(tiles.get(idea.symbol), idea.accepted_before));
    message = options.length ? 'Pick one, or choose None of these. Nothing is spoken.' : NO_IDEAS;
  } catch (error) {
    message = error.message;
  } finally {
    lock(false);
  }
  if (el('scene').value !== place) return;
  ideasMessage(message);
  el('suggest-options').replaceChildren(...options);
  showIdeasPanel(options.length > 0);
  // Focus only now: a disabled or hidden button cannot receive it.
  (options[0] || ideasButton).focus();
}

ideasButton.addEventListener('click', suggestSymbols);
el('suggest-none').addEventListener('click', () => {
  showIdeasPanel(false);
  ideasMessage('');
  ideasButton.focus();
});
el('scene').addEventListener('input', () => {
  showIdeasPanel(false);
  ideasMessage('');
});
