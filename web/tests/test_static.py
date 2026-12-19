"""Structural checks on the page; its look is checked in a browser."""

import json
import re
from pathlib import Path

import pytest

STATIC = Path(__file__).parents[1] / "accuratum_web" / "static"
HTML = (STATIC / "index.html").read_text(encoding="utf-8")
JS = "\n".join(p.read_text(encoding="utf-8") for p in (STATIC / "js").glob("*.js"))
LOCALES = {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in (STATIC / "locales").glob("*.json")}


def _used_keys() -> set[str]:
    in_html = re.findall(r'data-i18n(?:-placeholder|-title)?="([^"]+)"', HTML)
    in_js = re.findall(r'I18N\.t\("([^"]+)"', JS)
    return set(in_html) | set(in_js) | {"page.title"}


LANGUAGES = ["pt-BR", "en", "es", "fr"]


def test_every_language_has_the_same_keys():
    assert set(LOCALES) == set(LANGUAGES)
    for lang in LANGUAGES:
        assert list(LOCALES[lang]) == list(LOCALES["pt-BR"]), lang


@pytest.mark.parametrize("lang", LANGUAGES)
def test_every_language_is_offered(lang):
    assert f'<option value="{lang}">' in HTML
    assert f'"{lang}"' in (STATIC / "js" / "i18n.js").read_text(encoding="utf-8")


@pytest.mark.parametrize("lang", LANGUAGES)
def test_every_key_in_the_page_is_translated(lang):
    assert _used_keys() <= set(LOCALES[lang])


def test_no_inline_scripts_or_styles():
    # The CSP allows neither; they would silently not run.
    assert not re.search(r"<script(?![^>]*\bsrc=)[^>]*>", HTML)
    assert "<style" not in HTML
    assert not re.search(r"\sstyle=", HTML)
    assert not re.search(r"\son[a-z]+=", HTML)


def test_no_scripts_or_styles_from_other_sites():
    for ref in re.findall(r'(?:src|href)="([^"]+)"', HTML):
        if ref.startswith("http"):
            assert ref.startswith("https://github.com/"), ref  # links only, nothing loaded


def test_always_light_on_the_logo_white():
    # Owner's choice: white like the logo, whatever the visitor's dark-mode preference.
    css = (STATIC / "css" / "site.css").read_text(encoding="utf-8")
    assert "prefers-color-scheme" not in css
    assert "color-scheme: light" in css
    assert "--bg: #ffffff" in css
    assert '<meta name="color-scheme" content="light">' in HTML


def test_the_brand_is_the_only_home_link_in_the_top_bar():
    # Owner's choice (issue #3): the clickable "Accuratum" brand already goes home,
    # so a separate "Home" link in the nav would be redundant.
    topbar = re.search(r'<header class="topbar">(.*?)</header>', HTML, re.S).group(1)
    assert '<a class="brand" href="#/">' in topbar
    assert re.findall(r'href="#/"', topbar) == ['href="#/"']
    assert "nav.home" not in HTML
    for lang in LANGUAGES:
        assert "nav.home" not in LOCALES[lang], lang


CSS = (STATIC / "css" / "site.css").read_text(encoding="utf-8")


def _image_choice(name: str) -> str:
    # From the opening tag to the closing tag of the image's whole block.
    return re.search(rf'<div class="image-choice" data-name="{name}">.*?</label>\s*</div>', HTML, re.S).group(0)


def _css_rule(selector: str) -> str:
    return re.search(rf"(?m)^{re.escape(selector)} \{{(.*?)\}}", CSS, re.S).group(1)


@pytest.mark.parametrize("name", ["logo", "compass"])
def test_each_image_button_just_says_customize(name):
    # Issue #35: the image beside it already names it, so the button says no more.
    assert 'data-i18n="details.customize"' in _image_choice(name)
    assert LOCALES["en"]["details.customize"] == "Customize"


def test_the_image_thumbnails_share_one_box_so_the_buttons_line_up():
    # Issue #35: thumbnails of different widths pushed the Customize buttons out of line.
    box = _css_rule(".thumb-box")
    assert re.search(r"(?<!-)width:\s*\d", box)
    assert re.search(r"(?<!-)height:\s*\d", box)
    # ...and the box itself is invisible: no background, no border.
    assert "background" not in box
    assert "border" not in box


@pytest.mark.parametrize("name", ["logo", "compass"])
def test_a_remove_badge_on_the_image_replaces_the_use_default_button(name):
    # A custom image gets a red round "x" on its top right corner that brings the default back.
    choice = _image_choice(name)
    assert "details.useDefault" not in choice and "reset" not in choice
    assert all("details.useDefault" not in table for table in LOCALES.values())
    # The badge sits in a frame the size of the picture itself, inside the fixed box.
    frame = re.search(r'<div class="thumb-box">\s*<div class="thumb-frame">(.*?)</div>\s*</div>', choice, re.S)
    assert '<img class="thumb"' in frame.group(1)
    badge = re.search(r"<button[^>]*>.*?</button>", frame.group(1), re.S).group(0)
    assert 'type="button"' in badge and 'class="remove"' in badge
    assert " hidden" in badge  # shown only once an image is chosen
    assert 'data-i18n-title="details.removeImage"' in badge  # its tooltip and its accessible name
    assert '<span aria-hidden="true">×</span>' in badge


def test_the_remove_badge_is_a_red_circle_on_the_pictures_top_right_corner():
    assert "position: relative" in _css_rule(".thumb-frame")
    assert "display: inline-block" in _css_rule(".thumb-frame")  # shrinks to the picture
    thumb = _css_rule(".thumb")
    assert "max-width" in thumb and "max-height" in thumb and "display: block" in thumb
    badge = _css_rule(".thumb-frame .remove")
    assert "position: absolute" in badge
    assert re.search(r"top: -\d", badge) and re.search(r"right: -\d", badge)
    assert "border-radius: 50%" in badge
    assert re.search(r"background: #[c-f][0-9a-f][0-4][0-9a-f][0-4][0-9a-f];", badge)  # a red


def _px(value: str) -> float:
    number, unit = re.fullmatch(r"(-?[\d.]+)(px|rem)?", value.strip()).groups()  # a bare 0 has no unit
    return float(number) * (16 if unit == "rem" else 1)


def _declaration(rule: str, name: str) -> str:
    return re.search(rf"(?<![-\w]){name}:\s*([^;]+);", rule).group(1)


def test_the_remove_badge_is_big_enough_and_keeps_clear_of_the_customize_button():
    badge = _css_rule(".thumb-frame .remove")
    # WCAG 2.2, 2.5.8 Target Size (Minimum): at least 24 by 24 CSS pixels.
    assert _px(_declaration(badge, "width")) >= 24 and _px(_declaration(badge, "height")) >= 24
    # The box reserves the corner the badge sticks out into, so it never reaches the gap...
    box = _css_rule(".thumb-box")
    top, right, *_ = (_px(v) for v in _declaration(box, "padding").split())
    assert -_px(_declaration(badge, "top")) <= top and -_px(_declaration(badge, "right")) <= right
    # ...and a wide gap keeps "remove" away from "Customize".
    row_gap, column_gap = (_px(v) for v in _declaration(_css_rule(".image-choice"), "gap").split())
    assert column_gap >= 24


def test_the_remove_badge_shows_only_for_a_chosen_image_and_restores_the_default():
    setup = JS[JS.index("function setupImageChoice") : JS.index("function errorMessage")]
    assert 'box.querySelector(".reset")' not in setup
    assert "remove.hidden = false" in setup  # an image was chosen
    assert "remove.hidden = true" in setup  # back to the default
    assert "thumb.src = defaultSrc" in setup


def test_a_broken_image_widget_cannot_stop_the_page_from_showing():
    # The page routes before it wires the image choices, so an error there leaves a working page.
    assert JS.index("  route();") < JS.index('querySelectorAll(".image-choice").forEach(setupImageChoice)')


def test_the_last_details_button_says_generate():
    # Issue #6: Details is the last step, so its button generates, not "Next".
    button = re.search(r'<button id="generate".*?</button>', HTML, re.S).group(0)
    assert 'data-i18n="details.generate"' in button
    assert "common.next" not in button


# Issue #62: the owner's landing phrase, and "Draw" on both buttons that start a sundial.
LANDING = {
    "pt-BR": ("Desenhe o seu Relógio de Sol!", "Desenhar"),
    "en": ("Draw your sundial!", "Draw"),
    "es": ("¡Dibuja tu reloj de sol!", "Dibujar"),
    "fr": ("Dessinez votre cadran solaire !", "Dessiner"),
}


@pytest.mark.parametrize("lang", LANGUAGES)
def test_the_landing_phrase_and_both_buttons_say_draw(lang):
    phrase, draw = LANDING[lang]
    assert LOCALES[lang]["home.tagline"] == phrase
    assert LOCALES[lang]["home.generate"] == draw
    assert LOCALES[lang]["details.generate"] == draw


@pytest.mark.parametrize("lang", LANGUAGES)
def test_the_wait_message_counts_instead_of_promising_a_time(lang):
    # Issue #6: "about 15 seconds" was a dev-machine figure; the site took a minute.
    message = LOCALES[lang]["details.computing"]
    assert not re.search(r"\d", message), message
    assert "{seconds}" in message
    assert "setInterval" in JS and "clearInterval" in JS


def test_the_result_page_says_how_long_the_sundial_took():
    # Issue #6: the owner checks future speed-ups against this figure.
    result = re.search(r'<section id="view-result".*?</section>', HTML, re.S).group(0)
    assert 'id="elapsed"' in result
    for lang in LANGUAGES:
        assert "{seconds}" in LOCALES[lang]["result.elapsed"], lang


def test_an_svg_button_sits_beside_the_pdf_button():
    # Issue #33: the two half-years as SVGs, zipped since an SVG has one page.
    downloads = re.search(r'<section id="view-result".*?<div class="downloads">(.*?)</div>', HTML, re.S).group(1)
    pdf, svg = downloads.index('id="download"'), downloads.index('id="download-svg"')
    assert pdf < svg
    assert 'data-i18n="result.downloadSvg"' in downloads
    assert "result.svg_zip" in JS and '"application/zip"' in JS
    for lang in LANGUAGES:
        assert "SVG" in LOCALES[lang]["result.downloadSvg"], lang


def test_the_footer_shows_the_site_and_library_versions():
    # So a deploy is visible on the page itself, even one without visible changes.
    footer = re.search(r'<footer class="site-footer">(.*?)</footer>', HTML, re.S).group(1)
    assert 'id="version"' in footer
    assert 'fetch("api/health")' in JS
    assert 'I18N.t("footer.version"' in JS
    for lang in LANGUAGES:
        assert {"{site}", "{library}"} <= set(re.findall(r"\{\w+\}", LOCALES[lang]["footer.version"])), lang


# --- long texts: one HTML fragment per language ---------------------------------

TEXTS = ["about", "contact", "gallery-invite"]  # translated into every language
ALLOWED_TAGS = {"p", "a", "em", "strong", "img", "hr"}
FRAGMENTS = sorted((STATIC / "locales").glob("*/*.html"))  # every long text, translated or not


def _fragment(name: str, lang: str) -> str:
    return (STATIC / "locales" / name / f"{lang}.html").read_text(encoding="utf-8")


def _paragraphs_of_html(html: str) -> list[str]:
    paragraphs = re.findall(r"<p>(.*?)</p>", html, re.S)
    return [" ".join(re.sub(r"<[^>]+>", "", p).split()) for p in paragraphs]


def _paragraphs_of_markdown(name: str) -> list[str]:
    # The owner's original in web/docs/: its paragraphs as plain text. The title, the rules,
    # the images and the list bullets are layout, not words.
    markdown = (Path(__file__).parents[1] / "docs" / f"{name}.md").read_text(encoding="utf-8")
    plain = re.sub(r"^(#.*|---|!\[.*)$", "", markdown, flags=re.M)
    plain = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", plain).replace("*", "")
    return [" ".join(p.split()).removeprefix("- ") for p in plain.split("\n\n") if p.strip()]


@pytest.mark.parametrize("name", TEXTS)
@pytest.mark.parametrize("lang", LANGUAGES)
def test_every_long_text_exists_in_every_language(name, lang):
    assert _fragment(name, lang).strip()


@pytest.mark.parametrize("path", FRAGMENTS, ids=lambda p: f"{p.parent.name}/{p.stem}")
def test_long_texts_use_only_plain_markup(path):
    # The fragment goes in with innerHTML: no scripts, styles or handlers; links go to https
    # or to a view of the page; images are the site's own files, named for screen readers.
    html = path.read_text(encoding="utf-8")
    assert set(re.findall(r"<([a-z0-9]+)", html)) <= ALLOWED_TAGS
    assert not re.search(r"\s(on[a-z]+|style)=", html)
    for attrs in re.findall(r"<a\s([^>]*)>", html):
        assert re.fullmatch(r'href="(https://[^"]+|#/[a-z]+)"', attrs), attrs
    for view in re.findall(r'href="#/([a-z]+)"', html):
        assert f'id="view-{view}"' in HTML, view
    for attrs in re.findall(r"<img\s([^>]*)>", html):
        image = re.fullmatch(r'src="(img/[\w-]+\.(?:jpeg|png))" alt="[^"]+"', attrs)
        assert image, attrs
        assert (STATIC / image.group(1)).is_file(), attrs


@pytest.mark.parametrize("name", TEXTS)
@pytest.mark.parametrize("lang", LANGUAGES)
def test_translations_keep_the_shape_of_the_original(name, lang):
    original, translated = _fragment(name, "pt-BR"), _fragment(name, lang)
    assert len(_paragraphs_of_html(translated)) == len(_paragraphs_of_html(original))
    for tag in ALLOWED_TAGS:
        assert translated.count(f"<{tag}") == original.count(f"<{tag}"), tag
    assert "https://github.com/aureliobarbosa/accuratum" in translated


@pytest.mark.parametrize("name", ["about", "contact"])
def test_the_portuguese_text_is_the_owners_word_for_word(name):
    # web/docs/<name>.md is the owner's hand-written text; the page must not drift from it.
    assert _paragraphs_of_html(_fragment(name, "pt-BR")) == _paragraphs_of_markdown(name)


def test_the_contact_page_shows_both_authors_in_the_owners_order():
    # web/docs/contact.md: a rule, the photo and the text of each, then a rule and how to reach us.
    html = _fragment("contact", "pt-BR")
    assert re.findall(r'<img src="img/(\w+)\.jpeg"', html) == ["paulo", "marco"]
    assert re.findall(r"<(hr|img)", html) == ["hr", "img", "hr", "img", "hr"]
    assert 'href="https://github.com/aureliobarbosa/accuratum/issues"' in html
    assert 'href="#/gallery"' in html


def test_the_contact_view_loads_its_long_text():
    contact = re.search(r'<section id="view-contact".*?</section>', HTML, re.S).group(0)
    assert 'data-i18n-html="contact"' in contact
    assert "common.wip" not in HTML + JS
    assert all("common.wip" not in LOCALES[lang] for lang in LANGUAGES)


def test_the_about_view_loads_its_long_text():
    about = re.search(r'<section id="view-about".*?</section>', HTML, re.S).group(0)
    assert 'data-i18n-html="about"' in about
    assert "common.wip" not in about
    assert "locales/${name}/${lang}.html" in JS


@pytest.mark.parametrize(
    ("lang", "pattern"),
    [("pt-BR", "dd/mm/yyyy"), ("en", "mm/dd/yyyy"), ("es", "dd/mm/yyyy"), ("fr", "dd/mm/yyyy")],
)
def test_the_default_subtitle_writes_dates_the_local_way(lang, pattern):
    # Issue #19: each language's usual numeric date (fr and es put the day first, like pt-BR).
    assert LOCALES[lang]["details.dateFormat"] == pattern
    assert 'I18N.t("details.dateFormat")' in JS


def test_the_default_subtitle_joins_its_dates_with_an_arrow():
    # Issue #19: "21/06/2026 → 21/12/2026", not "2026-06-21 / 2026-12-21".
    body = re.search(r"function subtitleFor\(.*?\n}", JS, re.S).group(0)
    assert " → " in body
    assert " / " not in body


def test_a_language_change_rewrites_the_untouched_subtitles():
    handler = re.search(r'addEventListener\("languagechange", \(\) => \{.*?\}\);', JS, re.S).group(0)
    assert "resetTitles()" in handler


def test_the_site_languages_are_the_label_languages():
    # Issue #18: the page sends its language and the library must know it.
    from accuratum.defaults.labels import LABEL_LANGUAGES

    in_js = re.search(r"const LANGUAGES = \[(.*?)\];", JS).group(1)
    assert list(LABEL_LANGUAGES) == LANGUAGES == re.findall(r'"([^"]+)"', in_js)


def test_the_sundial_request_sends_the_page_language():
    body = re.search(r"async function generate\(.*?\n}", JS, re.S).group(0)
    assert 'data.set("lang", I18N.lang)' in body


# --- the PDF's paper (issue #37) ---------------------------------------------------


def test_the_paper_dropdown_offers_the_sites_papers_a4_first():
    from accuratum_web.sundial import DEFAULT_PAPER, PAPERS

    details = re.search(r'<section id="view-details".*?</section>', HTML, re.S).group(0)
    select = re.search(r'<select name="paper"[^>]*>(.*?)</select>', details, re.S)
    assert select, "no paper dropdown in the details form"
    assert re.findall(r'<option value="([^"]+)"', select.group(1)) == list(PAPERS)
    assert PAPERS[0] == DEFAULT_PAPER  # the first option is the one shown
    assert 'data-i18n="details.paper"' in details


def test_the_sundial_request_sends_the_paper():
    body = re.search(r"async function generate\(.*?\n}", JS, re.S).group(0)
    names = re.search(r"for \(const name of \[(.*?)\]\)", body).group(1)
    assert '"paper"' in names


# --- the first half-year (issue #5) ---------------------------------------------


def test_a_first_half_year_dropdown_replaces_the_year_field():
    details = re.search(r'<section id="view-details".*?</section>', HTML, re.S).group(0)
    assert re.search(r'<select name="first_half_year"[^>]*\brequired\b', details)
    assert 'data-i18n="details.firstHalfYear"' in details
    assert 'name="year"' not in details
    assert "fetch(`api/half-years?" in JS


def test_the_page_headings_follow_the_order_of_the_pages():
    # The first page may be June → December, so no heading is fixed in the markup.
    assert "details.period" not in HTML + JS
    for i in (0, 1):
        assert f'id="page-label{i}"' in HTML
        assert f'id="preview-label{i}"' in HTML
    assert 'I18N.t("details.halfYear0"' in JS and 'I18N.t("details.halfYear1"' in JS


@pytest.mark.parametrize("lang", LANGUAGES)
def test_half_year_names_carry_both_years(lang):
    for key in ("details.halfYear0", "details.halfYear1"):
        assert set(re.findall(r"\{\w+\}", LOCALES[lang][key])) == {"{from}", "{to}"}, (lang, key)
        assert " → " in LOCALES[lang][key]


def test_the_default_subtitles_use_the_servers_exact_dates():
    # Issue #21: the solstices' local dates come from api/half-years, not the 21st.
    body = re.search(r"function subtitleFor\(.*?\n}", JS, re.S).group(0)
    assert "21" not in body
    assert ".start" in body and ".end" in body


def test_the_request_names_the_first_half_year():
    generate = re.search(r"async function generate\(.*?\n}", JS, re.S).group(0)
    assert 'data.set("year"' in generate and 'data.set("period"' in generate
    assert "f.year" not in JS


# --- the gallery (issue #22) ------------------------------------------------------


def test_the_gallery_sits_between_about_and_contact():
    nav = re.search(r'<nav class="nav">(.*?)</nav>', HTML, re.S).group(1)
    assert re.findall(r'href="#/(\w+)"', nav) == ["about", "gallery", "contact"]
    assert '<a href="#/gallery" data-i18n="nav.gallery"></a>' in nav
    views = re.search(r"const VIEWS = \[(.*?)\];", JS).group(1)
    assert '"gallery"' in views


@pytest.mark.parametrize(
    ("lang", "word"), [("pt-BR", "Galeria"), ("en", "Gallery"), ("es", "Galería"), ("fr", "Galerie")]
)
def test_the_gallery_link_is_translated(lang, word):
    keys = list(LOCALES[lang])
    assert LOCALES[lang]["nav.gallery"] == word
    assert keys.index("nav.about") < keys.index("nav.gallery") < keys.index("nav.contact")


@pytest.mark.parametrize("lang", LANGUAGES)
def test_the_gallery_invites_photos_in_the_contact_pages_words(lang):
    # The owner's call (2026-12-09): the gallery repeats the Contact page's invitation word
    # for word, without the link to the gallery itself.
    invite = _fragment("gallery-invite", lang)
    assert _paragraphs_of_html(invite) == _paragraphs_of_html(_fragment("contact", lang))[-1:]
    assert 'href="#/gallery"' not in invite


def test_the_gallery_view_shows_the_invitation_above_the_images():
    section = re.search(r'<section id="view-gallery".*?</section>', HTML, re.S).group(0)
    assert section.index('data-i18n-html="gallery-invite"') < section.index('id="gallery-grid"')


def test_the_gallery_view_lists_every_image_linked_full_size():
    # All images of gallery/index.json in its order, each a plain link to its own PNG.
    # No captions for now: they would need translating (owner, issue #22).
    section = re.search(r'<section id="view-gallery".*?</section>', HTML, re.S).group(0)
    assert '<h2 data-i18n="nav.gallery"></h2>' in section
    assert '<ul id="gallery-grid" class="gallery-grid"></ul>' in section
    body = re.search(r"function fillGalleryPage\(.*?\n}", JS, re.S).group(0)
    assert "entries.map(" in body  # every entry, in the manifest's order
    assert "link.href = `gallery/${entry.image}`" in body
    assert "img.src = `gallery/${entry.image}`" in body
    assert "img.alt = entry.name" in body
    assert 'img.loading = "lazy"' in body
    assert "figcaption" not in body and "subtitle" not in body


def test_the_carousel_shows_six_gallery_images_picked_at_random():
    # Issue #22: on each page load, six different images of the gallery, chosen at random.
    assert re.search(r"^const CAROUSEL_SIZE = 6;", JS, re.M)
    pick = re.search(r"function pickRandom\(.*?\n}", JS, re.S).group(0)
    assert "Math.random()" in pick
    assert "items.slice()" in pick  # shuffles a copy: the Gallery page keeps the manifest's order
    assert "[pool[i], pool[j]] = [pool[j], pool[i]]" in pick  # Fisher–Yates swaps: no image twice
    setup = re.search(r"async function setupGallery\(.*?\n}", JS, re.S).group(0)
    assert "fillGalleryPage(entries)" in setup
    assert "setupCarousel(pickCarousel(entries))" in setup


def test_the_carousel_always_opens_on_brasilia():
    # Owner, 2026-12-10: Brasília is always in the carousel and shown first; the other
    # five are picked at random from the rest. Without it in the manifest, all six are random.
    assert re.search(r'^const CAROUSEL_FIRST = "brasilia\.png";', JS, re.M)
    pick = re.search(r"function pickCarousel\(.*?\n}", JS, re.S).group(0)
    assert "entries.find((entry) => entry.image === CAROUSEL_FIRST)" in pick
    assert "if (!first) return pickRandom(entries, CAROUSEL_SIZE);" in pick
    assert "entries.filter((entry) => entry !== first)" in pick
    assert "return [first, ...pickRandom(rest, CAROUSEL_SIZE - 1)];" in pick
    # gallery.py names Brasília's PNG so (test_gallery.py), the file the constant points at
    assert (STATIC / "gallery" / "brasilia.png").is_file()


def test_gallery_images_are_named_by_their_place():
    # The manifest's "name" (gallery.py): screen readers can't read the title inside the PNG.
    assert "entry.city" not in JS
    assert '$("#carousel-img").alt = entry.name' in JS


# --- usage counters (issue #54, ADR-0016) -------------------------------------


def test_each_download_link_sends_a_beacon_with_its_format_only():
    # The downloads are blob: links, so the server learns of a click only
    # from this beacon; its body is the format, nothing about the visitor.
    for link, fmt in (("#download", "pdf"), ("#download-svg", "svg")):
        assert re.search(rf'\$\("{link}"\)\.addEventListener\("click", \(\) => countDownload\("{fmt}"\)\)', JS), link
    body = re.search(r"function countDownload\(.*?\n}", JS, re.S).group(0)
    assert 'navigator.sendBeacon("api/download", format)' in body
    assert "Storage" not in body
    assert "document.cookie" not in JS  # localStorage holds only the chosen language, on the visitor's machine
