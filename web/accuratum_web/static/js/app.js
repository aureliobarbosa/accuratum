// The four views of web/docs/UX.md: home → location → details → result,
// plus the About, Gallery and Contact pages of the top bar.
// Hash routing keeps the browser's Back button working.
"use strict";

const MAX_LATITUDE = 75;
const MAX_IMAGE_BYTES = 2 * 1024 * 1024;
const NOMINATIM = "https://nominatim.openstreetmap.org";
const NOMINATIM_GAP_MS = 1100; // Nominatim allows 1 request per second

const state = {
  place: null, // {lat, lon, name}
  result: null, // {pngs: [...], pdf: "...", svg_zip: "..."}
  resultPages: null, // the two half-years of the result
  halfYears: null, // [{year, period, start, end}] at the place, from api/half-years
  seconds: null, // how long the last sundial took, request to response
  images: { logo: null, compass: null }, // File, or null for the default
  downloadUrls: [], // blob: URLs of the PDF and the SVG ZIP, revoked on the next result
};

const $ = (selector) => document.querySelector(selector);

// --- routing -----------------------------------------------------------------

const VIEWS = ["home", "location", "details", "result", "about", "gallery", "contact"];

function route() {
  let view = location.hash.replace(/^#\/?/, "") || "home";
  if (!VIEWS.includes(view)) view = "home";
  if (view === "details" && !state.place) view = "location";
  if (view === "result" && !state.result) view = state.place ? "details" : "location";
  if (location.hash !== `#/${view === "home" ? "" : view}`) {
    history.replaceState(null, "", `#/${view === "home" ? "" : view}`);
  }
  VIEWS.forEach((name) => ($(`#view-${name}`).hidden = name !== view));
  if (view === "location") showMap();
  if (view === "details") fillDetails();
  window.scrollTo(0, 0);
}

// --- location: map and search ------------------------------------------------

let map = null;
let marker = null;
let lastNominatim = 0;

function showMap() {
  if (!map) {
    map = L.map("map", { worldCopyJump: true }).setView([0, -20], 2);
    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 18,
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
    }).addTo(map);
    map.on("click", (event) => {
      const { lat, lng } = event.latlng.wrap();
      choosePlace(lat, lng, null);
      reverseGeocode(lat, lng);
    });
  }
  map.invalidateSize(); // the container was hidden until now
  $("#place").textContent = state.place ? I18N.t("location.chosen", { place: placeLabel() }) : I18N.t("location.hint");
}

function formatCoords(lat, lon) {
  // The library's default title: 15.78° S, 47.92° W
  const ns = lat < 0 ? "S" : "N";
  const ew = lon < 0 ? "W" : "E";
  return `${Math.abs(lat).toFixed(2)}° ${ns}, ${Math.abs(lon).toFixed(2)}° ${ew}`;
}

function placeLabel() {
  return state.place.name || formatCoords(state.place.lat, state.place.lon);
}

function choosePlace(lat, lon, name) {
  if (Math.abs(lat) > MAX_LATITUDE) {
    $("#place").textContent = I18N.t("location.outOfRange", { lat: lat.toFixed(1) });
    return false;
  }
  const changed = !state.place || state.place.lat !== lat || state.place.lon !== lon;
  state.place = { lat, lon, name };
  if (changed) {
    state.result = null;
    forgetHalfYears();
    loadHalfYears(); // ready by the time the visitor reaches the details
  }
  if (marker) marker.setLatLng([lat, lon]);
  else marker = L.marker([lat, lon]).addTo(map);
  $("#place").textContent = I18N.t("location.chosen", { place: placeLabel() });
  $("#to-details").disabled = false;
  resetTitles();
  return true;
}

async function nominatim(path, params) {
  const wait = lastNominatim + NOMINATIM_GAP_MS - Date.now();
  if (wait > 0) await new Promise((resolve) => setTimeout(resolve, wait));
  lastNominatim = Date.now();
  const query = new URLSearchParams({ format: "jsonv2", "accept-language": I18N.lang, ...params });
  const response = await fetch(`${NOMINATIM}/${path}?${query}`);
  if (!response.ok) throw new Error(`Nominatim ${response.status}`);
  return response.json();
}

async function reverseGeocode(lat, lon) {
  try {
    const found = await nominatim("reverse", { lat, lon, zoom: 16 });
    const a = found.address || {};
    const name = found.name || a.city || a.town || a.village || a.county || null;
    if (name && state.place && state.place.lat === lat && state.place.lon === lon) {
      state.place.name = name;
      $("#place").textContent = I18N.t("location.chosen", { place: placeLabel() });
      resetTitles();
    }
  } catch {
    // No name: the title falls back to the coordinates.
  }
}

async function search(event) {
  event.preventDefault();
  const q = $("#search-q").value.trim();
  if (!q) return;
  const button = $("#search-form button");
  const list = $("#search-results");
  button.disabled = true;
  list.replaceChildren();
  $("#search-status").textContent = I18N.t("location.searching");
  try {
    const results = await nominatim("search", { q, limit: 5 });
    $("#search-status").textContent = results.length ? "" : I18N.t("location.noResults");
    for (const r of results) {
      const item = document.createElement("li");
      const pick = document.createElement("button");
      pick.type = "button";
      pick.className = "link";
      pick.textContent = r.display_name;
      pick.addEventListener("click", () => {
        const lat = Number(r.lat);
        const lon = Number(r.lon);
        if (choosePlace(lat, lon, r.name || r.display_name.split(",")[0])) {
          map.setView([lat, lon], 14);
          list.replaceChildren();
        }
      });
      item.append(pick);
      list.append(item);
    }
  } catch {
    $("#search-status").textContent = I18N.t("location.searchFailed");
  } finally {
    button.disabled = false;
  }
}

// --- details -----------------------------------------------------------------

const form = () => $("#details-form");
const edited = new Set(); // title/subtitle fields the visitor has typed in

let halfYearsFor = null; // "lat,lon" of the half-years loaded or on their way

function formatDate(iso) {
  // An ISO date (yyyy-mm-dd) written the language's usual way (details.dateFormat, e.g. dd/mm/yyyy).
  const [year, month, day] = iso.split("-");
  return I18N.t("details.dateFormat").replace("dd", day).replace("mm", month).replace("yyyy", year);
}

function subtitleFor(half) {
  // The exact solstices' local dates, from the server, written the visitor's way (issue #19).
  return `${formatDate(half.start)} → ${formatDate(half.end)}`;
}

function halfYearName(half) {
  const years = { from: half.start.slice(0, 4), to: half.end.slice(0, 4) };
  return half.period === 0 ? I18N.t("details.halfYear0", years) : I18N.t("details.halfYear1", years);
}

function forgetHalfYears() {
  state.halfYears = null;
  halfYearsFor = null;
  form().first_half_year.replaceChildren();
}

async function loadHalfYears() {
  // The half-year in progress at the place and the ones after it (issue #5),
  // with their solstices' local dates. The server knows the place's timezone.
  const { lat, lon } = state.place;
  const key = `${lat},${lon}`;
  if (halfYearsFor === key) return;
  halfYearsFor = key;
  const status = $("#details-status");
  try {
    const response = await fetch(`api/half-years?${new URLSearchParams({ lat, lon })}`);
    if (!response.ok) throw new Error(`${response.status}`);
    const body = await response.json();
    if (halfYearsFor !== key) return; // another place was chosen meanwhile
    state.halfYears = body.half_years;
    if (status.textContent === I18N.t("details.network")) status.textContent = "";
    fillHalfYears();
  } catch {
    if (halfYearsFor !== key) return;
    halfYearsFor = null; // tried again on the next visit to the details
    status.textContent = I18N.t("details.network");
  }
}

function fillHalfYears() {
  // Each half-year followed by another in the list can start the two pages.
  // The first one, the default, is the half-year in progress.
  const select = form().first_half_year;
  const choices = state.halfYears.slice(0, -1);
  select.replaceChildren(...choices.map((half, i) => new Option(halfYearName(half), String(i))));
  select.value = "0";
  resetTitles();
}

function chosenPages() {
  // The two half-years drawn: the chosen one and the next.
  const value = form().first_half_year.value;
  if (!state.halfYears || value === "") return null;
  return [state.halfYears[Number(value)], state.halfYears[Number(value) + 1]];
}

function labelPages() {
  // Names follow the language; the headings follow the pages' order.
  if (state.halfYears) {
    for (const option of form().first_half_year.options) {
      option.textContent = halfYearName(state.halfYears[Number(option.value)]);
    }
  }
  const pages = chosenPages();
  [0, 1].forEach((i) => ($(`#page-label${i}`).textContent = pages ? halfYearName(pages[i]) : ""));
  if (state.resultPages) {
    [0, 1].forEach((i) => ($(`#preview-label${i}`).textContent = halfYearName(state.resultPages[i])));
  }
}

function fillDetails() {
  if (!state.halfYears) loadHalfYears();
  resetTitles();
}

function resetTitles() {
  const f = form();
  const pages = chosenPages();
  for (const i of [0, 1]) {
    if (state.place && !edited.has(`title${i}`)) f[`title${i}`].value = placeLabel();
    if (pages && !edited.has(`subtitle${i}`)) f[`subtitle${i}`].value = subtitleFor(pages[i]);
  }
  labelPages();
}

function setupImageChoice(box) {
  const name = box.dataset.name;
  const thumb = box.querySelector("img");
  const input = box.querySelector("input[type=file]");
  const remove = box.querySelector(".remove"); // the red badge: shown only on a chosen image
  const defaultSrc = thumb.src;
  input.addEventListener("change", () => {
    const file = input.files[0];
    const status = $("#details-status");
    status.textContent = "";
    if (!file) return;
    if (!["image/png", "image/jpeg"].includes(file.type)) {
      status.textContent = I18N.t("details.imageType");
    } else if (file.size > MAX_IMAGE_BYTES) {
      status.textContent = I18N.t("details.imageTooBig");
    } else {
      state.images[name] = file;
      state.result = null;
      const reader = new FileReader(); // a data: URI; the CSP allows no blob: images
      reader.onload = () => {
        thumb.src = reader.result;
        remove.hidden = false;
      };
      reader.readAsDataURL(file);
    }
    input.value = "";
  });
  remove.addEventListener("click", () => {
    state.images[name] = null;
    state.result = null;
    thumb.src = defaultSrc;
    remove.hidden = true;
  });
}

function errorMessage(status, body) {
  if (status === 429) return I18N.t("details.tooMany");
  if (status === 504 || status === 503) return I18N.t("details.busy");
  return I18N.t("details.failed", { reason: (body && body.detail) || status });
}

async function generate(event) {
  event.preventDefault();
  const f = form();
  const button = $("#generate");
  const status = $("#details-status");
  const pages = chosenPages();
  if (!pages) {
    status.textContent = I18N.t("details.network"); // the half-years never arrived
    return;
  }
  const data = new FormData();
  data.set("lat", state.place.lat);
  data.set("lon", state.place.lon);
  data.set("year", pages[0].year); // the first page; the server adds the next half-year
  data.set("period", pages[0].period);
  for (const name of ["paper", "dayline_color", "hourline_color", "title0", "subtitle0", "title1", "subtitle1"]) {
    data.set(name, f[name].value);
  }
  data.set("lang", I18N.lang); // the date labels follow the page's language
  for (const [name, file] of Object.entries(state.images)) if (file) data.set(name, file);

  button.disabled = true;
  button.classList.add("busy");
  // A live count, so a long wait reads as progress, not a hang.
  const started = performance.now();
  const tick = () => {
    const seconds = Math.floor((performance.now() - started) / 1000);
    status.textContent = I18N.t("details.computing", { seconds });
  };
  tick();
  const counter = setInterval(tick, 1000);
  try {
    const response = await fetch("api/sundial", { method: "POST", body: data });
    const body = await response.json().catch(() => null);
    if (!response.ok) {
      status.textContent = errorMessage(response.status, body);
      return;
    }
    status.textContent = "";
    state.seconds = (performance.now() - started) / 1000;
    showResult(body, f.title0.value, pages);
  } catch {
    status.textContent = I18N.t("details.network");
  } finally {
    clearInterval(counter);
    button.disabled = false;
    button.classList.remove("busy");
  }
}

// --- result ------------------------------------------------------------------

function slug(text) {
  const s = text.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
  return s.replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || "accuratum";
}

function setDownload(selector, base64, type, filename) {
  const bytes = Uint8Array.from(atob(base64), (c) => c.charCodeAt(0));
  const url = URL.createObjectURL(new Blob([bytes], { type }));
  const link = $(selector);
  link.href = url;
  link.download = filename;
  return url;
}

// Counts a click on a download link (issue #54, ADR-0016). The body is the
// format and nothing else: no cookie, no id. The download never waits for it.
function countDownload(format) {
  try {
    navigator.sendBeacon("api/download", format);
  } catch {
    // an old browser without sendBeacon: the download still happens
  }
}

function showResult(result, title, pages) {
  state.result = result;
  state.resultPages = pages;
  result.pngs.forEach((png, i) => ($(`#preview${i}`).src = `data:image/png;base64,${png}`));
  state.downloadUrls.forEach((url) => URL.revokeObjectURL(url));
  // From the first page's start to the second's end, e.g. accuratum-brasilia-2026-06-2027-06.pdf
  const name = `accuratum-${slug(title)}-${pages[0].start.slice(0, 7)}-${pages[1].end.slice(0, 7)}`;
  state.downloadUrls = [
    setDownload("#download", result.pdf, "application/pdf", `${name}.pdf`),
    // One SVG per half-year, zipped: an SVG has only one page.
    setDownload("#download-svg", result.svg_zip, "application/zip", `${name}-svg.zip`),
  ];
  labelPages();
  showElapsed();
  location.hash = "#/result";
}

function showElapsed() {
  // Kept on the page so speed-ups of the computation are easy to check.
  if (state.seconds === null) return;
  const seconds = state.seconds.toLocaleString(I18N.lang, { minimumFractionDigits: 1, maximumFractionDigits: 1 });
  $("#elapsed").textContent = I18N.t("result.elapsed", { seconds });
}

// --- gallery: the Gallery page and the landing carousel ----------------------
// Sundials generated beforehand (accuratum_web/gallery.py), listed in gallery/index.json.

const CAROUSEL_MS = 6000;
const CAROUSEL_SIZE = 6; // gallery images in the landing carousel, a fresh pick on each page load

function pickRandom(items, count) {
  // A Fisher–Yates shuffle of a copy, stopped after `count` swaps: each item at most once.
  const pool = items.slice();
  const n = Math.min(count, pool.length);
  for (let i = 0; i < n; i++) {
    const j = i + Math.floor(Math.random() * (pool.length - i));
    [pool[i], pool[j]] = [pool[j], pool[i]];
  }
  return pool.slice(0, n);
}

const CAROUSEL_FIRST = "brasilia.png"; // always in the carousel, and shown first (owner, 2026-12-10)

function pickCarousel(entries) {
  // Brasília first, then the others at random from the rest; all at random if it's missing.
  const first = entries.find((entry) => entry.image === CAROUSEL_FIRST);
  if (!first) return pickRandom(entries, CAROUSEL_SIZE);
  const rest = entries.filter((entry) => entry !== first);
  return [first, ...pickRandom(rest, CAROUSEL_SIZE - 1)];
}

async function setupGallery() {
  let entries;
  try {
    const response = await fetch("gallery/index.json");
    if (!response.ok) return;
    entries = await response.json();
  } catch {
    return;
  }
  if (!entries.length) return;
  fillGalleryPage(entries);
  setupCarousel(pickCarousel(entries));
}

function fillGalleryPage(entries) {
  // Every image, in the manifest's order, each a link to its own PNG to see it full size.
  // Lazy: the images load only once the Gallery page is shown.
  const items = entries.map((entry) => {
    const img = document.createElement("img");
    img.src = `gallery/${entry.image}`;
    img.alt = entry.name;
    img.loading = "lazy";
    const link = document.createElement("a");
    link.href = `gallery/${entry.image}`;
    link.append(img);
    const item = document.createElement("li");
    item.append(link);
    return item;
  });
  $("#gallery-grid").replaceChildren(...items);
}

function setupCarousel(entries) {
  // One sundial at a time on the landing page, cycling through the picked ones only.
  let index = 0;
  let timer = null;
  const show = (i) => {
    index = (i + entries.length) % entries.length;
    const entry = entries[index];
    $("#carousel-img").src = `gallery/${entry.image}`;
    $("#carousel-img").alt = entry.name;
  };
  document.querySelectorAll(".carousel-step").forEach((button) =>
    button.addEventListener("click", () => {
      clearInterval(timer); // the visitor took over
      show(index + Number(button.dataset.step));
    }),
  );
  show(0);
  $("#carousel").hidden = false;
  if (!matchMedia("(prefers-reduced-motion: reduce)").matches) {
    timer = setInterval(() => show(index + 1), CAROUSEL_MS);
  }
}

// --- footer ------------------------------------------------------------------
// The deployed versions, so a deploy shows on the page even without visible changes.

let versions = null;

async function loadVersions() {
  try {
    const response = await fetch("api/health");
    if (!response.ok) return;
    versions = await response.json();
  } catch {
    return; // the footer just stays empty
  }
  showVersions();
}

function showVersions() {
  if (!versions) return;
  $("#version").textContent = I18N.t("footer.version", { site: versions.site, library: versions.library });
}

// --- start -------------------------------------------------------------------

document.addEventListener("DOMContentLoaded", async () => {
  const lang = $("#lang");
  await I18N.use(I18N.initial());
  lang.value = I18N.lang;
  lang.addEventListener("change", () => I18N.use(lang.value));
  document.addEventListener("languagechange", () => {
    if (!$("#view-location").hidden) showMap();
    showElapsed();
    showVersions();
    resetTitles(); // untouched subtitles follow the language's date format; half-year names too
  });

  $("#search-form").addEventListener("submit", search);
  $("#to-details").addEventListener("click", () => (location.hash = "#/details"));
  form().addEventListener("submit", generate);
  $("#download").addEventListener("click", () => countDownload("pdf"));
  $("#download-svg").addEventListener("click", () => countDownload("svg"));
  form().addEventListener("input", (event) => {
    const name = event.target.name || "";
    if (/^(sub)?title[01]$/.test(name)) edited.add(name);
    if (name === "first_half_year") resetTitles();
    if (name) state.result = null;
  });
  window.addEventListener("hashchange", route);
  route();
  // After routing: a broken image choice (say, a stale cached file) must not leave a blank page.
  document.querySelectorAll(".image-choice").forEach(setupImageChoice);
  setupGallery();
  loadVersions();
});
