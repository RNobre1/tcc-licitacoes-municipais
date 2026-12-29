import re
from pathlib import Path
from types import SimpleNamespace

from django.conf import settings
from django.contrib.staticfiles import finders
from django.template.loader import render_to_string
from django.test import RequestFactory
from django.urls import reverse


def _render_base(user=None) -> str:
    context = {"user": user} if user is not None else {}
    return render_to_string("base.html", context, request=RequestFactory().get("/"))


def test_declares_brazilian_portuguese():
    assert '<html lang="pt-br">' in _render_base()


def test_default_title_is_the_system_name():
    assert settings.SYSTEM_NAME, "settings.SYSTEM_NAME must not be empty"
    rendered = _render_base()
    assert f"<title>{settings.SYSTEM_NAME}</title>" in rendered


def test_stylesheet_link_resolves_to_a_vendored_file():
    rendered = _render_base()
    match = re.search(r'<link rel="stylesheet" href="/static/([^"]+)">', rendered)
    assert match, "base.html has no stylesheet link under /static/"
    assert finders.find(match.group(1)), f"{match.group(1)} is not a static file"


def test_app_stylesheet_and_local_fonts_resolve_via_staticfiles():
    rendered = _render_base()
    links = re.findall(r'<link rel="stylesheet" href="/static/([^"]+)">', rendered)
    assert links == ["vendor/pico-2.0.6/pico.min.css", "css/app.css"]
    for static_path in (
        "css/app.css",
        "vendor/archivo/Archivo-latin.woff2",
        "vendor/archivo/Archivo-latin-ext.woff2",
        "vendor/archivo/OFL.txt",
    ):
        assert finders.find(static_path), f"{static_path} is not a static file"


def test_header_links_system_name_to_home():
    rendered = _render_base()
    home_url = reverse("procurement:home")
    assert re.search(
        rf'<header\b[^>]*>.*?<a\s+[^>]*href="{re.escape(home_url)}"[^>]*>.*?{re.escape(settings.SYSTEM_NAME)}.*?</a>.*?</header>',
        rendered,
        re.DOTALL,
    )


def test_header_nav_links_to_procurement_list():
    rendered = _render_base(user=SimpleNamespace(is_authenticated=True, get_username="servidora"))
    list_url = reverse("procurement:list")
    assert re.search(
        rf'<header\b[^>]*>.*?<nav\b[^>]*>.*?<a\s+[^>]*href="{re.escape(list_url)}"[^>]*>\s*Processos\s*</a>.*?</nav>.*?</header>',
        rendered,
        re.DOTALL,
    )


def _css_rule(css: str, selector: str) -> str:
    match = re.search(rf"^{re.escape(selector)} \{{(.*?)^\}}", css, re.DOTALL | re.MULTILINE)
    assert match, f"{selector} has no rule in app.css"
    return match.group(1)


def test_candidate_price_never_breaks_between_its_digits():
    """A price of a thousand or more must stay on one line: "1." over "234,56" reads as 1."""
    css = Path(finders.find("css/app.css")).read_text(encoding="utf-8")
    price_rule = _css_rule(css, ".col-price")
    assert "white-space: nowrap;" in price_rule
    assert "overflow-wrap" not in price_rule


def test_candidate_description_absorbs_a_long_unbroken_word():
    css = Path(finders.find("css/app.css")).read_text(encoding="utf-8")
    assert "overflow-wrap: anywhere;" in _css_rule(css, ".cand-desc")


def test_app_css_includes_s8_1_layout_contrast_and_print_rules():
    css_path = Path(finders.find("css/app.css"))
    css = css_path.read_text(encoding="utf-8")
    assert '"Archivo"' in css
    assert "--input-border: #7F9196;" in css
    assert "min-width: 254px;" in css
    assert "@media print" in css
    assert "attr(href)" in css


# The brand

BRAND = Path(settings.BASE_DIR, "templates", "brand", "wordmark.svg")
ICON = Path(settings.BASE_DIR, "static", "brand", "icon.svg")


def test_the_header_shows_the_brand_with_the_name_for_who_does_not_see_it():
    rendered = _render_base()

    (link,) = re.findall(r'<a href="[^"]*" class="brand">.*?</a>', rendered, re.DOTALL)
    assert f'<svg role="img" aria-label="{settings.SYSTEM_NAME}"' in link


def test_the_word_that_was_drawn_is_the_name_of_the_system():
    """The letters are outlines: with another name in the settings, they have to be drawn again."""
    assert f'data-word="{settings.SYSTEM_NAME}"' in BRAND.read_text()


def test_the_icon_of_the_tab_is_the_same_mark():
    rendered = _render_base()
    assert re.search(
        r'<link rel="icon" href="[^"]*brand/icon[^"]*\.svg" type="image/svg\+xml">', rendered
    )

    marks = [
        re.findall(r'data-part="(\w+)" d="([^"]+)"', path.read_text()) for path in (BRAND, ICON)
    ]
    assert marks[0] == marks[1]
    assert [part for part, _drawing in marks[0]] == ["stem", "equals"]
