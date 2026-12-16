const el = id => document.getElementById(id);
let current = null;
let busy = false;
function status(message) { el('status').textContent = message; }
function selected() { return document.querySelector('input[name="sentence"]:checked'); }
function lock(value) {
  busy = value;
  el('context-form').querySelectorAll('input,button').forEach(node => node.disabled = value);
  document.querySelectorAll('input[name="sentence"]').forEach(node => node.disabled = value);
  el('speak').disabled = value || !selected();
  el('reject').disabled = value || !current || !current.suggestions.length;
}
const feedbackTools = globalThis.OutliersFeedback;
const REQUEST_TIMEOUT_MS = 25000;
const AUTH_TIMEOUT_MS = 5000;
const FEEDBACK_TIMEOUT_MS = 5000;
let csrfToken = null;
let signedInUser = null;
let authRequest = null;
let accountControlsShown = false;

function ensureAuth() {
  if (!authRequest) {
    authRequest = feedbackTools.withTimeout(async signal => {
      const response = await fetch('/api/auth/me', {
        credentials: 'same-origin', cache: 'no-store', signal
      });
      return feedbackTools.readResponse(response);
    }, AUTH_TIMEOUT_MS).then(data => {
      csrfToken = data.csrf_token;
      signedInUser = data.user;
      showAccountControls();
      return data;
    }).catch(error => {
      authRequest = null;
      const failure = feedbackTools.normalizeError(error);
      if (failure.status === 401) window.location.assign('/');
      throw failure;
    });
  }
  return authRequest;
}

async function api(url, options = {}, timeoutMs = REQUEST_TIMEOUT_MS) {
  try {
    return await feedbackTools.withTimeout(async signal => {
      await ensureAuth();
      if (signal.aborted) throw new feedbackTools.RequestError('Request cancelled.', {code: 'CANCELLED'});
      const headers = new Headers(options.headers || {});
      const method = (options.method || 'GET').toUpperCase();
      if (!['GET', 'HEAD', 'OPTIONS'].includes(method)) headers.set('X-CSRF-Token', csrfToken);
      const response = await fetch(url, {...options, headers, signal, credentials: 'same-origin'});
      return feedbackTools.readResponse(response);
    }, timeoutMs, {signal: options.signal});
  } catch (originalError) {
    const error = feedbackTools.normalizeError(originalError);
    if (error.status === 401 || error.code === 'CSRF_FAILED') {
      authRequest = null;
      csrfToken = null;
      error.message = error.status === 401
        ? 'Your session has ended. Sign in again.'
        : 'Your session changed. Reload the page before continuing.';
    }
    throw error;
  }
}
function payload(parent) {
  const activeTiles = [...document.querySelectorAll('.tile-btn.active')].map(btn => btn.dataset.symbol);
  const value = {
    scene_hint: el('scene').value.trim(),
    intent_text: el('intent').value.trim(),
    selected_symbols: activeTiles,
    language: 'en'
  };
  if (parent) value.parent_request_id = parent;
  return value;
}
function render(data) {
  current = data;
  el('results').replaceChildren();
  for (const suggestion of data.suggestions) {
    const label = document.createElement('label'); label.className = 'choice';
    const input = document.createElement('input'); input.type = 'radio';
    input.name = 'sentence'; input.value = suggestion.id;
    input.addEventListener('change', () => lock(busy));
    label.append(input, document.createTextNode(suggestion.text));
    el('results').append(label);
  }
  if (!data.suggestions.length) el('results').textContent = 'No new options. Change your input or start a fresh request.';
  status(data.notice || 'Choose a sentence. Nothing is spoken automatically.');
  showProviderBadge(data.provider);
}
async function generate(parent = null) {
  const photo = el('photo').files[0];
  const value = payload(parent);
  if (!value.intent_text && !value.selected_symbols.length) throw new Error('Select a symbol or enter your intention.');
  let options, url = '/api/suggestions';
  if (photo) {
    if (photo.size > 5 * 1024 * 1024) throw new Error('Photo exceeds 5 MiB.');
    const form = new FormData(); form.append('payload', JSON.stringify(value)); form.append('image', photo);
    options = {method: 'POST', body: form}; url += '/image';
  } else options = {method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify(value)};
  const resultData = await api(url, options);
  render(resultData);
  document.getElementById('tab-context').classList.remove('active');
  document.getElementById('tab-speak').classList.add('active');
}
function renderSaveState(snapshot) {
  const failed = snapshot.jobs.filter(job => job.state === 'failed');
  const active = snapshot.jobs.length - failed.length;
  const message = failed.length
    ? `${failed.length === 1 ? 'Selection not saved.' : `${failed.length} selections not saved.`} ${failed[failed.length - 1].message}`
    : active ? 'Saving your selection…' : snapshot.hasSaved ? 'Saved.' : '';
  const output = el('save-status');
  if (output && output.textContent !== message) output.textContent = message;
  const button = el('retry-save');
  if (button) {
    button.hidden = failed.length === 0;
    button.style.display = failed.length ? '' : 'none';
    button.disabled = active > 0;
    button.textContent = failed.length > 1 ? `Retry saving (${failed.length})` : 'Retry save';
  }
}

async function putFeedback(requestId, action, suggestionId = null, signal) {
  return api(`/api/requests/${requestId}/feedback`, {
    method: 'PUT', signal,
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({action, suggestion_id: suggestionId})
  }, FEEDBACK_TIMEOUT_MS);
}

const feedbackSaver = feedbackTools.createSaver({
  send: (job, signal) => putFeedback(job.requestId, job.action, job.suggestionId, signal),
  onChange: renderSaveState,
  timeoutMs: FEEDBACK_TIMEOUT_MS
});

function speakUtterance(text) {
  if (!('speechSynthesis' in window)) {
    status('Speech is unavailable in this browser. You can show the selected sentence instead.');
    return;
  }
  speechSynthesis.cancel();
  const utterance = new SpeechSynthesisUtterance(text);
  utterance.lang = 'en-US';
  utterance.onerror = () => status('Speech could not play; check your English voice settings.');
  utterance.onend = () => status('Finished speaking.');
  status('Speaking…');
  speechSynthesis.speak(utterance);
}

async function saveAcceptedInBackground(requestId, suggestionId) {
  try {
    await feedbackSaver.save(requestId, 'accepted', suggestionId);
  } catch {
    // The persistent save status is rendered separately from speech messages.
  }
}

el('context-form').addEventListener('input', () => {
  current = null; el('results').replaceChildren(); lock(false);
  if ('speechSynthesis' in window) speechSynthesis.cancel();
  status('Inputs changed. Generate new suggestions.');
});
el('context-form').addEventListener('submit', async event => {
  event.preventDefault(); lock(true); status('Preparing suggestions…');
  try { await generate(); } catch (error) { status(error.message); } finally { lock(false); }
});
el('reject').addEventListener('click', async () => {
  if (busy || !current?.request_id) return;

  const parent = current.request_id;
  lock(true);

  if ('speechSynthesis' in window) speechSynthesis.cancel();
  status('Looking for different options…');

  try {
    await feedbackSaver.save(parent, 'rejected');
    await generate(parent);
  } catch (error) {
    if (error.code !== 'CANCELLED') status(error.message);
  } finally {
    lock(false);
  }
});

el('speak').addEventListener('click', () => {
  const item = current?.suggestions.find(s => s.id === selected()?.value);
  if (!item || !current?.request_id) return;

  const requestId = current.request_id;
  speakUtterance(item.text);
  void saveAcceptedInBackground(requestId, item.id);
});

el('stop').addEventListener('click', () => {
  if ('speechSynthesis' in window) speechSynthesis.cancel();
  status('Speech stopped.');
});

el('retry-save')?.addEventListener('click', async () => {
  await feedbackSaver.retryFailed();
});

document.querySelectorAll('.tile-btn').forEach(btn => {
  btn.addEventListener('click', () => {
    btn.classList.toggle('active');
    
    current = null;
    el('results').replaceChildren();
    lock(false);
    if ('speechSynthesis' in window) speechSynthesis.cancel();
    status('Tiles changed. Generate new suggestions.');
  });
});

const photoInput = el('photo');
const btnCamera = el('btn-camera');
const btnGallery = el('btn-gallery');
const dropZone = el('drop-zone');
const photoPreview = el('photo-preview');
const previewImg = el('preview-img');
const removePhotoBtn = el('remove-photo');

btnCamera.addEventListener('click', () => {
  photoInput.setAttribute('capture', 'environment');
  photoInput.click();
});

btnGallery.addEventListener('click', () => {
  photoInput.removeAttribute('capture');
  photoInput.click();
});

dropZone.addEventListener('click', () => {
  photoInput.removeAttribute('capture');
  photoInput.click();
});

['dragenter', 'dragover'].forEach(eventName => {
  dropZone.addEventListener(eventName, (e) => {
    e.preventDefault();
    dropZone.classList.add('dragover');
  });
});

['dragleave', 'drop'].forEach(eventName => {
  dropZone.addEventListener(eventName, (e) => {
    e.preventDefault();
    dropZone.classList.remove('dragover');
  });
});

dropZone.addEventListener('drop', (e) => {
  const dt = e.dataTransfer;
  const files = dt.files;
  if (files && files.length > 0) {
    photoInput.files = files;
    handleFileSelect();
  }
});

photoInput.addEventListener('change', handleFileSelect);

function handleFileSelect() {
  const file = photoInput.files[0];
  if (file) {
    const reader = new FileReader();
    reader.onload = (e) => {
      previewImg.src = e.target.result;
      photoPreview.style.display = 'flex';
    };
    reader.readAsDataURL(file);
  }
}

removePhotoBtn.addEventListener('click', () => {
  photoInput.value = '';
  photoPreview.style.display = 'none';
  previewImg.src = '';
});

const contextRules = [
  {
    keywords: ["café", "cafe", "coffee shop", "starbucks", "coffee", "pay"],
    tiles: [
      { symbol: "water", label: "Water", png: "/static/symbols/water.png" },
      { symbol: "coffee", label: "Coffee", png: "/static/symbols/coffee.png" },
      { symbol: "sugar", label: "Sugar", png: "/static/symbols/sugar.png" },
      { symbol: "milk", label: "Milk", png: "/static/symbols/milk.png" },
      { symbol: "hot", label: "Hot", png: "/static/symbols/hot.png"},
      { symbol: "cold", label: "Cold", png: "/static/symbols/cold.png"},
      { symbol: "take_away", label: "Take away", png: "/static/symbols/takeaway.png"},
      { symbol: "eat_in", label: "Eat in", png: "/static/symbols/eatin.png"}
    ]
  },
  {
    keywords: ["post office", "poste", "mail", "package", "letter", "ship"],
    tiles: [
      { symbol: "parcel", label: "Parcel", png: "/static/symbols/parcel.png" },
      { symbol: "letter", label: "Letter", png: "/static/symbols/letter.png" },
      { symbol: "retrieve", label: "Retrieve", png: "/static/symbols/retreive.png" },
      { symbol: "deliver", label: "Deliver", png: "/static/symbols/deliver.png" }
    ]
  },
  {
    keywords: ["restaurant", "resto", "diner", "lunch", "eat", "breakfast", "brunch", "bill", "pay"],
    tiles: [
      { symbol: "order", label: "Order", png: "/static/symbols/order.png" },
      { symbol: "bill", label: "Bill", png: "/static/symbols/bill.png" },
      { symbol: "pay", label: "Pay", png: "/static/symbols/pay.png" },
      { symbol: "menus", label: "Menus", png: "/static/symbols/menu.png" },
      { symbol: "reservation", label: "Reservation", png: "/static/symbols/reservation.png" },
      { symbol: "drinks", label: "Drinks", png: "/static/symbols/drinks.png" },
      { symbol: "main courses", label: "Main courses", png: "/static/symbols/maincourses.png" }
    ]
  },
  {
    keywords: ["street", "outside", "direction", "location", "way", "subway", "bus", "find", "information", "stop", "hospital", "police"],
    tiles: [
      { symbol: "subway_station", label: "Subway station", png: "/static/symbols/subway.png" },
      { symbol: "bus_stop", label: "Bus stop", png: "/static/symbols/bus.png" },
      { symbol: "police_station", label: "Police station", png: "/static/symbols/police.png" },
      { symbol: "info_center", label: "Information center", png: "/static/symbols/infocenter.png" },
      { symbol: "city_center", label: "City center", png: "/static/symbols/citycenter.png" },
      { symbol: "hospital", label: "Hospital", png: "/static/symbols/hospital.png" }
    ]
  },
  {
    keywords: ["clothes", "shopping", "mall", "store", "outlet", "size", "shoes", "snickers", "price", "pricetag"],
    tiles: [
      { symbol: "item", label: "Item", png: "/static/symbols/item.png" },
      { symbol: "sizeup", label: "Size +", png: "/static/symbols/sizeup.png" },
      { symbol: "sizedown", label: "Size -", png: "/static/symbols/sizedown.png" },
      { symbol: "pricetag", label: "Pricetag", png: "/static/symbols/pricetag.png" },
      { symbol: "color", label: "Color", png: "/static/symbols/color.png" }
    ]
  }
];

const defaultTiles = [
  { symbol: "help", label: "Help", svg: '<line x1="12" y1="5" x2="12" y2="13" stroke-width="2.5" stroke-linecap="round"/><circle cx="12" cy="19" r="1.3" fill="currentColor"/>' }
];

function updateTiles() {
  const sceneValue = el('scene').value.trim().toLowerCase();
  const container = el('tiles-container');
  container.replaceChildren();

  const matchedRules = contextRules.filter(rule => 
    rule.keywords.some(keyword => sceneValue.includes(keyword))
  );

  let tiles = [];
  if (matchedRules.length > 0) {
    matchedRules.forEach(rule => {
      tiles = tiles.concat(rule.tiles);
    });
  } else {
    tiles = defaultTiles;
  }

  const uniqueTiles = [];
  const seenSymbols = new Set();
  tiles.forEach(t => {
    if (!seenSymbols.has(t.symbol)) {
      seenSymbols.add(t.symbol);
      uniqueTiles.push(t);
    }
  });

  uniqueTiles.forEach((t, index) => {
    const btn = document.createElement('button');
    btn.type = 'button';
    const isActive = (index === 0 && t.symbol !== 'help') ? 'active' : '';
    btn.className = `tile-btn ${isActive}`;
    btn.dataset.symbol = t.symbol;

    const iconHtml = t.png 
        ? `<img src="${t.png}" alt="${t.label}" class="tile-img">`
        : `<svg viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="currentColor" stroke-width="2">${t.svg}</svg>`;

    btn.innerHTML = `
        ${iconHtml}
        <span>${t.label}</span>
    `;

    btn.addEventListener('click', () => {
      if (t.symbol === 'help') {
        el('help-modal').style.display = 'flex';
        return;
      }

      btn.classList.toggle('active');
      current = null;
      el('results').replaceChildren();
      lock(false);
      if ('speechSynthesis' in window) speechSynthesis.cancel();
      status('Tiles changed. Generate new suggestions.');
    });

    container.append(btn);
  });
}

document.addEventListener('DOMContentLoaded', updateTiles);

el('scene').addEventListener('input', () => {
  updateTiles();
});

el('close-modal-btn').addEventListener('click', () => {
  el('help-modal').style.display = 'none';
});

document.getElementById('back-to-context').addEventListener('click', () => {
  document.getElementById('tab-speak').classList.remove('active');
  document.getElementById('tab-context').classList.add('active');
});

document.addEventListener('DOMContentLoaded', () => {
    const lexiconBtn = document.getElementById('lexicon-btn');
    const lexiconModal = document.getElementById('lexicon-modal');
    const closeLexicon = document.getElementById('close-lexicon');
    const lexiconList = document.getElementById('lexicon-list');

    if (lexiconBtn && lexiconModal) {
        lexiconBtn.addEventListener('click', async () => {
            lexiconModal.style.display = 'flex';
            lexiconList.innerHTML = "<p>Loading symbol table...</p>";

            try {
                const sceneInput = document.getElementById('scene');
                const queryVal = sceneInput ? sceneInput.value : '';
                
                const data = await api(`/api/lexicon?query=${encodeURIComponent(queryVal)}`, {
                    cache: 'no-store'
                });
                lexiconList.innerHTML = "";

                if (data.length === 0) {
                    lexiconList.innerHTML = "<p>No symbols found for this context.</p>";
                    return;
                }

                data.forEach(item => {
                    const div = document.createElement('div');
                    div.className = 'lexicon-item';
                    div.innerHTML = `
                        <img src="${item.image}" alt="${item.name}" style="width: 48px; height: 48px; object-fit: contain;">
                        <div>
                            <strong>${item.name}</strong>
                            <p style="margin: 4px 0 0 0; color: #64748b; font-size: 14px;">${item.description}</p>
                        </div>
                    `;
                    lexiconList.appendChild(div);
                });
            } catch (err) {
                console.error('Error:', err);
                lexiconList.innerHTML = "<p style='color: red;'>Unable to load the symbol table.</p>";
            }
        });
    }

    if (closeLexicon) {
        closeLexicon.addEventListener('click', () => {
            lexiconModal.style.display = 'none';
        });
    }

    window.addEventListener('click', (e) => {
        if (e.target === lexiconModal) {
            lexiconModal.style.display = 'none';
        }
    });
});


// Server session controls; no password or session token is stored in JavaScript.
function showAccountControls() {
  if (accountControlsShown) return;
  accountControlsShown = true;
  const bar = document.createElement('div');
  bar.className = 'account-controls';
  const label = document.createElement('span');
  label.textContent = signedInUser.email;
  const logoutButton = document.createElement('button');
  logoutButton.type = 'button';
  logoutButton.textContent = 'Sign out';
  logoutButton.addEventListener('click', async () => {
    logoutButton.disabled = true;
    try {
      await api('/api/auth/logout', {method: 'POST'});
      feedbackSaver.clear();
      current = null;
      if ('speechSynthesis' in window) speechSynthesis.cancel();
      window.location.assign('/');
    } catch (error) {
      status(error.message);
      logoutButton.disabled = false;
    }
  });
  bar.append(label, logoutButton);
  document.querySelector('main').prepend(bar);

}

// A failed connection may be retried on the next action; only 401 redirects.
void ensureAuth().catch(error => status(error.message));

// The page says "Demo mode" only while the mock provider answers. With a real model
// the badge tells users that the sentences are written by AI (EU AI Act Art. 50).
// It uses the provider name of each answer, so no extra request is made.
function showProviderBadge(provider) {
  const badge = el('provider-badge');
  if (!badge || !provider || provider === 'mock' || badge.dataset.provider === provider) return;
  badge.dataset.provider = provider;
  const title = document.createElement('strong');
  title.textContent = 'AI suggestions';
  badge.replaceChildren(title,
    ' · Sentences are written by an AI model and can be wrong. Nothing is spoken until you choose.');
}
