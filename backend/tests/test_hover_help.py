"""Tıklanabilen her düğmenin açıklaması var (hover-help.js) ve Yuri'nin istediği yazılar."""
import re

from test_tab_and_formula_save import JS

PAGE = (JS.parents[1] / "templates/index.html").read_text(encoding="utf-8")
HELP = (JS / "hover-help.js").read_text(encoding="utf-8")


def test_every_static_button_has_a_text():
    ids = set(re.findall(r"#(\w+)", HELP))
    actions = re.findall(r'data-action(\^?)="([^"]+)"', HELP)
    missing = []
    for tag in re.findall(r"<(?:button|a|select|textarea)\b[^>]*>", PAGE):
        name = re.search(r'\bid="(\w+)"', tag)
        action = re.search(r'data-action="([^"]+)"', tag)
        known = "title=" in tag or "hidden" in tag or 'class="menu-button"' in tag or "data-cal-to" in tag \
            or (name and name.group(1) in ids) \
            or (action and any(action.group(1).startswith(a) if start else action.group(1) == a for start, a in actions))
        if not known:
            missing.append(tag)
    assert missing == []


def test_texts_asked_for():
    start = (JS / "browser-backend.js").read_text(encoding="utf-8")
    assert re.findall(r'banner\("([^"]+)"\)', start) == ["Starting HyperSheet"]
    assert "Number format" not in PAGE + (JS / "cell-menu.js").read_text(encoding="utf-8")
    assert "theme-dot" not in (JS / "theme-switch.js").read_text(encoding="utf-8")
