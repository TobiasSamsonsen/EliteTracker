/* Internationalisation (i18n) support — English (en) and Norwegian Bokmål (no).
   Language tables live in public/i18n/en.js and public/i18n/no.js, with the words only some views use in
   sets beside them (-club, -tools, -review, -predict); and the loader of what a view brings (below). */

/* A table is its own words and the sets the views bring (no-club.js, ...); the tests read them all. */
const allWords = (code) => (typeof require === 'undefined' ? null
  : Object.assign({}, ...['', '-club', '-tools', '-review', '-predict'].map((set) => require(`./i18n/${code}${set}.js`))));
const translations = {
  en: typeof translationsEn !== 'undefined' ? translationsEn : allWords('en'),
  no: typeof translationsNo !== 'undefined' ? translationsNo : allWords('no'),
};

/* ---------- code on demand ---------------------------------------------

   index.html loads the scripts every page needs and names the rest view by view (VIEW_CODE, in its head,
   where the address's own view is asked for at once). `needCode('team')` brings a view's files, `codeReady`
   says whether they have run, and `withCode` runs a call that needs them: now when they are in, else as soon
   as they are. After the first draw app.js brings the other views' while the page is idle (warmViews). */
const loadedScripts = new Map();
const codeRun = new Set();                  // the files that have run
/* A deploy names a file by its content (/assets/app/team.1a2b3c4d.js) and takes the old names away: a page
   from before it falls back on the plain address, which always holds the latest. */
const plainAddress = (src) => src.replace(/^\/assets\/(.+)\.[0-9a-f]{8}\.(js|css)$/, '/$1.$2');

function loadTag(make, src) {
  return new Promise((resolve, reject) => {
    const add = (from) => {
      const tag = make(from);
      tag.onload = () => { codeRun.add(src); resolve(); };
      tag.onerror = () => {
        tag.remove();
        if (from !== plainAddress(from)) { add(plainAddress(from)); return; }
        loadedScripts.delete(src);
        reject(new Error(`${src} did not load`));
      };
      // The page's own sheets go where its stylesheets are written, before those a view adds (predict.css).
      document.head.insertBefore(tag, typeof SHEETS !== 'undefined' && [SHEETS.own, SHEETS.all].includes(src) ? document.querySelector('[data-sheets]') : null);
    };
    add(src);
  });
}

function loadScript(src) {
  if (!loadedScripts.has(src)) {
    loadedScripts.set(src, loadTag((from) => Object.assign(document.createElement('script'), { src: from, async: false }), src));
  }
  return loadedScripts.get(src);
}

function loadStyle(href) {
  if (!loadedScripts.has(href)) {
    loadedScripts.set(href, loadTag((from) => Object.assign(document.createElement('link'), { rel: 'stylesheet', href: from }), href));
  }
  return loadedScripts.get(href);
}

function preloadFile(href) {
  if (loadedScripts.has(href) || document.querySelector(`link[rel="preload"][href="${href}"]`)) return;
  document.head.appendChild(Object.assign(document.createElement('link'), { rel: 'preload', as: href.endsWith('.css') ? 'style' : 'script', href }));
}

function loadScriptsInOrder(files) {
  files.forEach(preloadFile);
  return files.reduce((chain, src) => chain.then(() => loadScript(src)), Promise.resolve());
}

/* The word sets asked for so far; a change of language brings the same ones. */
const wordSets = new Set(['core']);
const langCode = (lang) => (lang === 'en' ? 'en' : 'no');
const wordFile = (set) => WORDS[langCode(currentLang)][set];
const codeFile = (name) => (name.startsWith('words:') ? wordFile(name.slice(6)) : name);

/* A deployed page carries the rules its view needs in a sheet of its own (SHEETS, publish.py); any other
   view waits for the whole stylesheet, which then takes that sheet's place. A local site has no SHEETS:
   its stylesheets are in the page. */
function stylesReady(key) {
  return typeof SHEETS === 'undefined' || codeRun.has(SHEETS.all) || (key === SHEETS.landing && codeRun.has(SHEETS.own));
}
function needStyles(key) {
  if (stylesReady(key)) return null;
  if (key === SHEETS.landing) return loadStyle(SHEETS.own);
  return loadStyle(SHEETS.all).then(() => {
    document.querySelectorAll('style[data-early], head > link[rel="stylesheet"]').forEach((sheet) => {
      if (sheet.dataset.early !== undefined || sheet.getAttribute('href') === SHEETS.own) sheet.remove();
    });
  });
}

function codeReady(key) {
  return stylesReady(key) && (VIEW_CODE[key] || []).every((name) => codeRun.has(codeFile(name)));
}

function needCode(key) {
  const names = VIEW_CODE[key] || [];
  for (const name of names) if (name.startsWith('words:')) wordSets.add(name.slice(6));
  // A word set adds to the language's own table, so that comes first.
  const files = [...(names.some((name) => name.startsWith('words:')) ? [wordFile('core')] : []), ...names.map(codeFile)];
  files.forEach(preloadFile);
  return Promise.all([
    needStyles(key),
    ...files.filter((file) => file.endsWith('.css')).map(loadStyle),
    loadScriptsInOrder(files.filter((file) => file.endsWith('.js'))),
  ]);
}

function withCode(key, run) {
  if (codeReady(key)) return run();
  return needCode(key).then(run, (error) => console.warn(`[Code] ${key} did not load`, error));
}

async function ensureLang(lang) {
  const code = langCode(lang);
  await loadScriptsInOrder([...wordSets].map((set) => WORDS[code][set]));
  translations[code] = code === 'en' ? translationsEn : translationsNo;
}

let currentLang = (() => { try { return localStorage.getItem('lang') || 'no'; } catch (error) { return 'no'; } })();

function getLang() {
  return currentLang;
}


function t(key, params = {}) {
  const str = (translations[currentLang] && translations[currentLang][key])
    || (translations.en && translations.en[key])
    || key;
  return Object.keys(params).reduce((s, k) => s.replaceAll(`{${k}}`, () => String(params[k])), str);
}

/* The stored key is 'no', but the page's language tag is 'nb' (Bokmål): 'no'
   is the macrolanguage, and screen readers and hyphenation pick their
   dictionary from the tag. */
function htmlLang(lang) {
  return lang === 'no' ? 'nb' : lang;
}

function setLang(lang) {
  currentLang = lang;
  try { localStorage.setItem('lang', lang); } catch (error) { /* kept for this visit only */ }
  document.documentElement.lang = htmlLang(lang);
  applyTranslations();
}

/* Walk every element with data-i18n and set its text content.
   Elements with data-i18n-attr get the translation set as that attribute
   instead (skipping textContent so child nodes are preserved). */
function applyTranslations() {
  document.querySelectorAll('[data-i18n]').forEach((node) => {
    if (node.hasAttribute('data-i18n-attr')) return;
    const key = node.getAttribute('data-i18n');
    node.textContent = t(key);
  });
  document.querySelectorAll('[data-i18n-attr]').forEach((node) => {
    const key = node.getAttribute('data-i18n');
    const attr = node.getAttribute('data-i18n-attr');
    if (key && attr) node.setAttribute(attr, t(key));
  });
  // The page's own HTML is Norwegian with its English beside it (static_html.py).
  document.querySelectorAll('#static [data-en]').forEach((node) => {
    if (node.dataset.no === undefined) node.dataset.no = node.textContent;
    node.textContent = getLang() === 'en' ? node.dataset.en : node.dataset.no;
  });
  /* Footer contains an <a> — textContent would strip it. */
  const footer = document.getElementById('footer-text');
  if (footer) footer.innerHTML = t('footer.text');
}


if (typeof module !== 'undefined') {
  module.exports = { translations, getLang, ensureLang, t, htmlLang, setLang, applyTranslations };
}
