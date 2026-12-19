// Translations: one JSON table per language in locales/. Markup carries only
// keys (data-i18n, data-i18n-placeholder, data-i18n-title, data-i18n-label); adding a language
// means adding one table and one <option>. Long texts (About, Contact, the gallery's invitation) are one HTML
// fragment per language in locales/<name>/<lang>.html, put in elements that
// carry data-i18n-html="<name>"; a missing translation falls back to pt-BR.
"use strict";

const I18N = (() => {
  const LANGUAGES = ["pt-BR", "en", "es", "fr"];
  const DEFAULT = "pt-BR";
  let table = {};
  let current = DEFAULT;

  function stored() {
    try {
      return localStorage.getItem("lang");
    } catch {
      return null;
    }
  }

  function remember(lang) {
    try {
      localStorage.setItem("lang", lang);
    } catch {
      // Private windows may refuse storage; the choice then lasts the visit.
    }
  }

  function t(key, vars = {}) {
    const text = table[key] ?? key;
    return text.replace(/\{(\w+)\}/g, (_, name) => vars[name] ?? `{${name}}`);
  }

  function apply(root = document) {
    root.querySelectorAll("[data-i18n]").forEach((el) => (el.textContent = t(el.dataset.i18n)));
    root.querySelectorAll("[data-i18n-placeholder]").forEach((el) => (el.placeholder = t(el.dataset.i18nPlaceholder)));
    root.querySelectorAll("[data-i18n-title]").forEach((el) => (el.title = t(el.dataset.i18nTitle)));
    root.querySelectorAll("[data-i18n-label]").forEach((el) => (el.label = t(el.dataset.i18nLabel))); // <optgroup>
    root.querySelectorAll("[data-i18n-html]").forEach(loadText);
    document.documentElement.lang = current;
    document.title = t("page.title");
  }

  async function fetchText(name, lang) {
    const response = await fetch(`locales/${name}/${lang}.html`);
    if (!response.ok) throw new Error(`${response.status}`);
    return response.text();
  }

  async function loadText(el) {
    const name = el.dataset.i18nHtml;
    const lang = current;
    let html;
    try {
      html = await fetchText(name, lang);
    } catch {
      try {
        html = await fetchText(name, DEFAULT);
      } catch {
        return; // keep whatever is there
      }
    }
    if (lang === current) el.innerHTML = html; // our own same-origin file; a newer language wins
  }

  async function use(lang) {
    if (!LANGUAGES.includes(lang)) lang = DEFAULT;
    const response = await fetch(`locales/${lang}.json`);
    table = await response.json();
    current = lang;
    remember(lang);
    apply();
    document.dispatchEvent(new CustomEvent("languagechange"));
  }

  return { t, use, apply, get lang() { return current; }, initial: () => stored() || DEFAULT };
})();
