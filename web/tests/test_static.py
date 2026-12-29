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
    in_html = re.findall(r'data-i18n(?:-placeholder|-title|-label)?="([^"]+)"', HTML)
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


def _css_rule(selector: str) -> str:
    return re.search(rf"(?m)^{re.escape(selector)} \{{(.*?)\}}", CSS, re.S).group(1)


def _px(value: str) -> float:
    number, unit = re.fullmatch(r"(-?[\d.]+)(px|rem)?", value.strip()).groups()  # a bare 0 has no unit
    return float(number) * (16 if unit == "rem" else 1)


def _declaration(rule: str, name: str) -> str:
    return re.search(rf"(?<![-\w]){name}:\s*([^;]+);", rule).group(1)


DETAILS = re.search(r'<section id="view-details".*?</section>', HTML, re.S).group(0)


def _fieldset(section: str) -> str:
    return re.search(rf'<fieldset class="configurable" data-section="{section}".*?</fieldset>', DETAILS, re.S).group(0)


def _radios(name: str) -> list[str]:
    return re.findall(rf'<input type="radio" name="{name}" value="([^"]+)"', DETAILS)


def _checked(name: str) -> str:
    (value,) = re.findall(rf'<input type="radio" name="{name}" value="([^"]+)" checked', DETAILS)
    return value


def _function(name: str) -> str:
    return re.search(rf"(?:async )?function {name}\(.*?\n}}", JS, re.S).group(0)


# --- the details form (issue #50): Design, Images and Texts ---------------------


def test_the_details_form_has_the_design_images_and_texts_fieldsets_in_that_order():
    sections = re.findall(r'<fieldset class="configurable" data-section="(\w+)"', DETAILS)
    assert sections == ["design", "images", "texts"]
    for section in sections:
        assert f'<legend data-i18n="{section}.legend"></legend>' in _fieldset(section)
    assert [LOCALES["en"][f"{s}.legend"] for s in sections] == ["Design", "Images", "Texts"]


def test_the_designs_are_the_servers_with_their_exact_colors_classic_checked():
    from accuratum_web.sundial import DEFAULT_DESIGN, DESIGNS

    assert _radios("design") == list(DESIGNS)
    assert _checked("design") == DEFAULT_DESIGN
    for name, design in DESIGNS.items():
        tag = re.search(rf'<input type="radio" name="design" value="{name}"[^>]*>', DETAILS, re.S).group(0)
        assert f'data-dayline-color="{design.dayline_color}"' in tag
        assert f'data-hourline-color="{design.hourline_color}"' in tag
        assert f'data-dayline-style="{design.dayline_style}"' in tag
        assert f'data-label-color-from-line="{str(design.label_color_from_line).lower()}"' in tag


def test_each_design_shows_a_sample_of_its_two_lines():
    from accuratum_web.sundial import DESIGNS

    options = re.findall(r'<label class="design-option">(.*?)</label>', _fieldset("design"), re.S)
    assert len(options) == len(DESIGNS)
    for option, (name, design) in zip(options, DESIGNS.items()):
        sample = re.search(r'<svg class="design-sample"[^>]*aria-hidden="true">(.*?)</svg>', option, re.S).group(1)
        day, hour = re.findall(r"<line [^>]*/>", sample)
        assert f'stroke="{design.dayline_color}"' in day and "stroke-dasharray" in day
        assert f'stroke="{design.hourline_color}"' in hour and "stroke-dasharray" not in hour
        assert f'data-i18n="design.{name}"' in option and f'data-i18n="design.{name}Note"' in option


def test_no_free_color_pickers_are_left():
    assert 'type="color"' not in HTML
    assert "dayline_color" not in JS and "hourline_color" not in JS


def test_the_design_settings_name_the_librarys_line_width():
    from accuratum.core.hints import RenderHints

    assert f'data-line-width="{RenderHints().line_width:g}"' in _fieldset("design")


def test_the_logo_is_unb_accuratum_custom_or_none_unb_checked():
    from accuratum_web.sundial import DEFAULT_LOGO, LOGOS

    assert _radios("logo_choice") == list(LOGOS)
    assert _checked("logo_choice") == DEFAULT_LOGO


def test_the_compass_is_standard_custom_or_none_with_an_orientation_south_up_first():
    from accuratum.core.spec import DEFAULT_ORIENTATION, ORIENTATIONS
    from accuratum_web.sundial import COMPASSES, DEFAULT_COMPASS

    assert _radios("compass_choice") == list(COMPASSES)
    assert _checked("compass_choice") == DEFAULT_COMPASS
    assert _radios("orientation") == list(ORIENTATIONS)
    assert _checked("orientation") == DEFAULT_ORIENTATION
    # The standard compass follows the orientation, as the library's does (ADR-0013).
    assert 'data-src="api/image/compass_S" data-src-north-up="api/image/compass_N"' in _fieldset("images")


@pytest.mark.parametrize("name", ["logo", "compass"])
def test_a_custom_image_has_its_own_choose_button_beside_its_choice(name):
    block = re.search(rf'<div class="image-choice" data-name="{name}".*?</div>\s*</div>', DETAILS, re.S).group(0)
    custom = re.search(r'<span class="custom-choice">(.*?)</span>\s*<label>', block, re.S).group(1)
    assert f'name="{name}_choice" value="custom"' in custom
    assert 'type="file" accept="image/png,image/jpeg"' in custom
    assert 'data-i18n="images.choose"' in custom
    assert '<img class="thumb"' in block


def test_the_image_sizes_shown_are_the_librarys():
    from accuratum.defaults.overlays import DEFAULT_OVERLAYS

    for name in ("logo", "compass"):
        size = round(DEFAULT_OVERLAYS[name].rect[2] * 100)
        assert f'data-name="{name}" data-size="{size}"' in _fieldset("images")


def test_the_image_thumbnails_share_one_box_so_the_choices_line_up():
    # Issue #35: thumbnails of different widths pushed the buttons out of line.
    box = _css_rule(".thumb-box")
    assert re.search(r"(?<!-)width:\s*\d", box)
    assert re.search(r"(?<!-)height:\s*\d", box)


def test_choosing_a_file_picks_the_custom_choice_and_shows_it():
    setup = _function("setupImageChoice")
    assert "custom.checked = true" in setup
    assert "readAsDataURL" in setup  # a data: URI; the CSP allows no blob: images


def test_a_broken_image_widget_cannot_stop_the_page_from_showing():
    # The page routes before it wires the image choices, so an error there leaves a working page.
    assert JS.index("  route();") < JS.index('querySelectorAll(".image-choice[data-name]").forEach(setupImageChoice)')


def test_one_title_and_a_subtitle_kind_for_both_pages():
    from accuratum.defaults.titles import DEFAULT_SUBTITLE_KIND, SUBTITLE_KINDS

    texts = _fieldset("texts")
    assert re.findall(r'<input name="(\w+)"', texts) == ["title"]
    assert 'maxlength="80"' in texts
    select = re.search(r'<select name="subtitle_kind">(.*?)</select>', texts, re.S).group(1)
    assert re.findall(r'<option value="(\w+)"', select) == list(SUBTITLE_KINDS)
    assert re.search(r'<option value="(\w+)" selected', select).group(1) == DEFAULT_SUBTITLE_KIND
    assert not re.search(r'name="(sub)?title[01]"', HTML)


def test_the_months_and_the_solstices_are_grouped_as_the_period():
    # The owner's grouping (issue #50): location | period (months, solstice dates) | none.
    select = re.search(r'<select name="subtitle_kind">(.*?)</select>', _fieldset("texts"), re.S).group(1)
    group = re.search(r'<optgroup data-i18n-label="texts.period">(.*?)</optgroup>', select, re.S).group(1)
    assert re.findall(r'<option value="(\w+)"', group) == ["months", "solstices"]
    assert "data-i18n-label" in (STATIC / "js" / "i18n.js").read_text(encoding="utf-8")


def test_no_subtitle_lists_no_page_subtitles_in_the_settings():
    assert 'kind.value !== "none"' in _function("textRows")


def test_the_text_settings_name_the_librarys_font_sizes():
    from accuratum.core.hints import RenderHints

    hints = RenderHints()
    assert f'data-title-size="{hints.title_fontsize:g}" data-subtitle-size="{hints.subtitle_fontsize:g}"' in (
        _fieldset("texts")
    )


def test_the_page_writes_no_subtitle_of_its_own():
    # The server sends each kind's text with the half-years, in the page's language.
    assert "lang: I18N.lang" in _function("loadHalfYears")
    assert ".subtitles[" in JS
    assert "dateFormat" not in JS and all("details.dateFormat" not in table for table in LOCALES.values())


def test_a_language_change_reloads_the_subtitles():
    handlers = re.findall(r'addEventListener\("languagechange", \(\) => \{.*?\}\);', JS, re.S)
    assert any("loadHalfYears()" in handler for handler in handlers)


@pytest.mark.parametrize("section", ["design", "images", "texts"])
def test_each_fieldset_has_a_badge_that_opens_its_settings(section):
    fieldset = _fieldset(section)
    badge = re.search(r'<button type="button" class="config-badge"[^>]*>.*?</button>', fieldset, re.S).group(0)
    assert f'data-config="{section}"' in badge
    assert 'aria-haspopup="dialog"' in badge and 'aria-controls="config-dialog"' in badge
    assert f'<span class="visually-hidden" data-i18n="config.{section}"></span>' in badge  # its accessible name


def test_the_settings_open_in_a_modal_dialog_closed_by_esc_or_its_button():
    dialog = re.search(r'<dialog id="config-dialog"[^>]*>.*?</dialog>', HTML, re.S).group(0)
    assert 'aria-labelledby="config-heading"' in dialog and 'id="config-heading"' in dialog
    assert 'data-i18n="config.close"' in dialog
    opener = _function("openConfig")
    assert ".showModal()" in opener  # modal: the page behind is inert, Esc closes it
    assert "focus()" in JS[JS.index("function setupConfig") :]  # focus goes back to the badge


def test_the_badge_is_big_enough_to_tap():
    badge = _css_rule(".config-badge")
    # WCAG 2.2, 2.5.8 Target Size (Minimum): at least 24 by 24 CSS pixels.
    assert _px(_declaration(badge, "width")) >= 24 and _px(_declaration(badge, "height")) >= 24


def test_every_design_and_line_style_has_its_words_in_every_language():
    from accuratum_web.sundial import DESIGNS

    for lang in LANGUAGES:
        for name, design in DESIGNS.items():
            assert f"design.{name}" in LOCALES[lang] and f"design.{name}Note" in LOCALES[lang], (lang, name)
            assert f"config.{design.dayline_style}" in LOCALES[lang], lang
        assert "config.solid" in LOCALES[lang]


def test_the_sundial_request_sends_every_choice_by_name():
    body = _function("generate")
    names = re.search(r"for \(const name of \[(.*?)\]\)", body).group(1)
    for name in ("title", "subtitle_kind", "design", "orientation", "logo_choice", "compass_choice"):
        assert f'"{name}"' in names, name
    assert '"paper"' not in names  # chosen at the download step (issue #50)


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


def test_the_github_icon_is_in_the_footer_with_the_versions():
    # Owner's choice (issue #72): next to the site version, no longer in the top bar.
    topbar = re.search(r'<header class="topbar">(.*?)</header>', HTML, re.S).group(1)
    footer = re.search(r'<footer class="site-footer">(.*?)</footer>', HTML, re.S).group(1)
    assert "github" not in topbar
    link = re.search(r'<a class="github"[^>]*>', footer).group(0)
    assert 'href="https://github.com/aureliobarbosa/accuratum"' in link
    assert 'data-i18n-title="nav.github"' in link  # its accessible name
    assert HTML.count('class="github"') == 1


def test_the_footer_has_the_copyright_and_open_source_lines():
    # Owner's wording (issue #72): versions, copyright, then the icon ending the last line.
    footer = re.search(r'<footer class="site-footer">(.*?)</footer>', HTML, re.S).group(1)
    lines = re.findall(r"<p\b.*?</p>", footer, re.S)
    assert len(lines) == 3
    assert 'id="version"' in lines[0]
    assert 'data-i18n="footer.copyright"' in lines[1]
    assert lines[2].index('data-i18n="footer.openSource"') < lines[2].index('class="github"')
    assert LOCALES["en"]["footer.copyright"] == "Copyright by Paulo Brito and Marco Barbosa, 2026."
    assert LOCALES["en"]["footer.openSource"] == "Open Source at"


def test_the_github_icon_is_as_big_as_the_footer_text():
    icon = _css_rule(".github svg")
    assert _declaration(icon, "width") == _declaration(icon, "height") == "1em"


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


def test_the_site_languages_are_the_label_languages():
    # Issue #18: the page sends its language and the library must know it.
    from accuratum.defaults.labels import LABEL_LANGUAGES

    in_js = re.search(r"const LANGUAGES = \[(.*?)\];", JS).group(1)
    assert list(LABEL_LANGUAGES) == LANGUAGES == re.findall(r'"([^"]+)"', in_js)


def test_the_sundial_request_sends_the_page_language():
    body = re.search(r"async function generate\(.*?\n}", JS, re.S).group(0)
    assert 'data.set("lang", I18N.lang)' in body


# --- the PDF's paper (issues #37, #50) --------------------------------------------


def _result_view() -> str:
    return re.search(r'<section id="view-result".*?</section>', HTML, re.S).group(0)


def test_the_paper_is_chosen_at_the_download_step_a4_first():
    # The owner's #37 review notes on issue #50: the paper belongs to the
    # download, next to "Download PDF", not to the details form.
    from accuratum_web.sundial import DEFAULT_PAPER, PAPERS

    downloads = re.search(r'<div class="downloads">(.*?)</div>', _result_view(), re.S).group(1)
    select = re.search(r'<select id="paper"[^>]*>(.*?)</select>', downloads, re.S)
    assert select, "no paper dropdown next to the downloads"
    assert re.findall(r'<option value="([^"]+)"', select.group(1)) == list(PAPERS)
    assert PAPERS[0] == DEFAULT_PAPER  # the first option is the one shown
    assert downloads.index('id="paper"') < downloads.index('id="download"')
    assert 'data-i18n="result.paper"' in downloads
    details = re.search(r'<section id="view-details".*?</section>', HTML, re.S).group(0)
    assert "paper" not in details


@pytest.mark.parametrize("lang", LANGUAGES)
def test_every_paper_is_named_landscape_in_every_language(lang):
    # Pages are always landscape (ADR-0010): each option gives the sheet wider than tall.
    from accuratum_web.sundial import PAPERS

    for paper in PAPERS:
        text = LOCALES[lang][f"result.paper{paper.capitalize()}"]
        width, height = (float(n) for n in re.search(r"\(([\d.]+) × ([\d.]+) (?:mm|in)\)", text).groups())
        assert width > height, (lang, text)


def test_the_pdf_link_follows_the_chosen_paper():
    # Every sheet's PDF came with the drawing, so a change of paper only swaps the link.
    assert re.search(r'\$\("#paper"\)\.addEventListener\("change", showPdf\)', JS)
    body = _function("showPdf")
    assert "state.result.pdfs[paper]" in body
    assert "URL.revokeObjectURL" in body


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
        assert f'id="preview-label{i}"' in HTML
    assert 'I18N.t("details.halfYear0"' in JS and 'I18N.t("details.halfYear1"' in JS


@pytest.mark.parametrize("lang", LANGUAGES)
def test_half_year_names_carry_both_years(lang):
    for key in ("details.halfYear0", "details.halfYear1"):
        assert set(re.findall(r"\{\w+\}", LOCALES[lang][key])) == {"{from}", "{to}"}, (lang, key)
        assert " → " in LOCALES[lang][key]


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
    # The PDF's also names its paper (issue #50): "pdf:a3".
    for link, fmt in (("#download", r"`pdf:\$\{\$\(\"#paper\"\)\.value\}`"), ("#download-svg", '"svg"')):
        assert re.search(rf'\$\("{link}"\)\.addEventListener\("click", \(\) => countDownload\({fmt}\)\)', JS), link
    body = re.search(r"function countDownload\(.*?\n}", JS, re.S).group(0)
    assert 'navigator.sendBeacon("api/download", format)' in body
    assert "Storage" not in body
    assert "document.cookie" not in JS  # localStorage holds only the chosen language, on the visitor's machine
