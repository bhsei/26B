// Test page for the client tests: the real index.html and scripts in a small DOM.
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const root = path.resolve(__dirname, '../..');
const read = name => fs.readFileSync(path.join(root, 'app/static', name), 'utf8');
const html = read('index.html');
const TUTORIAL_KEY = 'outliers.tutorial.u1';
const flush = async () => { for (let i = 0; i < 80; i += 1) await Promise.resolve(); };

// A small DOM built from the real index.html, so the tests also cover the markup:
// disabled and hidden controls refuse clicks and focus, and events bubble to the form.
class Element {
  constructor(tag, page) {
    Object.assign(this, {tag, page, parent: null, children: [], listeners: {}, attributes: {},
      id: '', className: '', name: '', type: '', value: '', src: '', alt: '', disabled: false,
      hidden: false, inert: false, checked: false, style: {}, dataset: {}, files: [], htmlWrites: 0});
  }
  setAttribute(name, value) { this.attributes[name] = value; }
  get classList() {
    const names = () => this.className.split(/\s+/).filter(Boolean);
    const set = (name, on) => {
      this.className = [...names().filter(item => item !== name), ...(on ? [name] : [])].join(' ');
    };
    return {contains: name => names().includes(name), add: name => set(name, true),
      remove: name => set(name, false), toggle: name => set(name, !names().includes(name))};
  }
  append(...items) {
    for (const item of items) {
      if (item instanceof Element) item.parent = this;
      this.children.push(item);
    }
  }
  prepend(...items) {
    const old = this.children;
    this.children = [];
    this.append(...items, ...old);
  }
  replaceChildren(...items) { this.children = []; this.append(...items); }
  get textContent() {
    return this.children.map(item => item instanceof Element ? item.textContent : item).join('');
  }
  set textContent(text) { this.replaceChildren(String(text)); }
  set innerHTML(source) {
    this.htmlWrites += 1;
    this.children = [];
    parse(source, this, this.page);
  }
  get childNodes() { return this.children; }
  getBoundingClientRect() { return {left: 100, top: 100, right: 300, bottom: 150, width: 200, height: 50}; }
  scrollIntoView() { this.page.scrolled = this; }
  all() {
    return this.children.filter(item => item instanceof Element)
      .flatMap(item => [item, ...item.all()]);
  }
  matches(selector) {
    return selector.split(',').some(part => {
      const [, tag, rest] = part.trim().match(/^([\w-]*)(.*)$/);
      return (!tag || tag === this.tag) && (rest.match(/[.#][\w-]+|\[[^\]]+\]|:\w+/g) || [])
        .every(rule => rule[0] === '.' ? this.classList.contains(rule.slice(1))
          : rule[0] === '#' ? this.id === rule.slice(1)
          : rule === ':checked' ? this.checked
          : this.name === rule.match(/^\[name="(.*)"\]$/)[1]);
    });
  }
  querySelectorAll(selector) { return this.all().filter(item => item.matches(selector)); }
  querySelector(selector) { return this.querySelectorAll(selector)[0] || null; }
  addEventListener(type, fn) { (this.listeners[type] ||= []).push(fn); }
  dispatch(type) {
    const event = {target: this, preventDefault() {}};
    for (let node = this; node; node = node.parent) {
      (node.listeners[type] || []).forEach(fn => fn(event));
    }
  }
  blocked(name) {
    for (let node = this; node; node = node.parent) if (node[name]) return true;
    return false;
  }
  click() { if (!this.disabled && !this.blocked('inert')) this.dispatch('click'); }
  focus() {
    if (this.blocked('hidden') || this.blocked('inert')) return;
    if (!this.disabled) this.page.focused = this;
  }
}

function parse(source, parent, page) {
  let node = parent;
  for (const [, end, tag, attributes, text] of
    source.matchAll(/<!--[^]*?-->|<(\/?)([\w-]+)([^>]*)>|([^<]+)/g)) {
    if (text) { node.children.push(text); continue; }
    if (!tag) continue;
    if (end) { node = node.parent; continue; }
    const child = new Element(tag, page);
    for (const [, name, value = ''] of attributes.matchAll(/([\w-]+)(?:="([^"]*)")?/g)) {
      child.attributes[name] = value;
      if (name === 'class') child.className = value;
      else if (['disabled', 'hidden'].includes(name)) child[name] = true;
      else if (['id', 'name', 'type', 'value', 'src', 'alt'].includes(name)) child[name] = value;
    }
    node.append(child);
    if (!attributes.endsWith('/') && !['meta', 'link', 'input', 'img'].includes(tag)) node = child;
  }
}

function response(status, data) {
  return {status, ok: status < 300, headers: new Headers(), json: async () => data};
}

// `storage` stands for localStorage. By default the user has already seen the tutorial.
async function open(handler, place = 'café', {storage = {[TUTORIAL_KEY]: 'seen'}, me} = {}) {
  const page = {focused: null, calls: [], spoken: [], timers: [], ready: [], storage, events: {}};
  const listen = (name, fn) => { (page.events[name] ||= []).push(fn); };
  const document = new Element('document', page);
  parse(html, document, page);
  const get = id => document.all().find(item => item.id === id) || null;
  Object.assign(document, {getElementById: get, createElement: tag => new Element(tag, page),
    createTextNode: text => text,
    documentElement: {clientWidth: 1200, clientHeight: 800},
    addEventListener: (name, fn) => name === 'DOMContentLoaded' ? page.ready.push(fn) : listen(name, fn)});
  const localStorage = {
    getItem: key => { if (!page.storage) throw new Error('blocked'); return page.storage[key] ?? null; },
    setItem: (key, value) => { if (!page.storage) throw new Error('blocked'); page.storage[key] = value; }
  };
  const speechSynthesis = {cancel() {}, speak: value => page.spoken.push(value)};
  const context = vm.createContext({Headers, AbortController, document, speechSynthesis, localStorage,
    setTimeout: (fn, ms) => page.timers.push({fn, ms}), clearTimeout() {},
    SpeechSynthesisUtterance: class {},
    window: {speechSynthesis, addEventListener: listen, location: {assign() {}}},
    fetch: async (url, options = {}) => {
      if (url === '/api/auth/me') {
        return me || response(200, {csrf_token: 'csrf-test', user: {id: 'u1', email: 'owner@example.test'}});
      }
      page.calls.push({url, options});
      return handler(url, options);
    }});
  // Load the scripts named by the page, in its order.
  for (const [, name] of html.matchAll(/<script src="\/static\/([\w.]+)" defer>/g)) {
    vm.runInContext(read(name), context);
  }
  page.ready.forEach(fn => fn());
  await flush();
  Object.assign(page, {get,
    fire: (name, event = {}) => (page.events[name] || []).forEach(fn => fn(event)),
    text: id => get(id).textContent,
    options: () => get('suggest-options').children,
    active: () => document.querySelectorAll('.tile-btn.active').map(tile => tile.dataset.symbol),
    tile: symbol => document.querySelectorAll('.tile-btn').find(tile => tile.dataset.symbol === symbol),
    disabled: () => get('context-form').querySelectorAll('input,button').filter(item => item.disabled),
    async type(value) { get('scene').value = value; get('scene').dispatch('input'); await flush(); },
    async click(id) { get(id).click(); await flush(); }});
  if (place) await page.type(place);
  return page;
}

module.exports = {open, response, flush, read, TUTORIAL_KEY};
