"""Install a reversible user menu extension without rewriting other JSONC rows."""
import json
import os
from pathlib import Path
import re
import sys
import tempfile

CONFIG = Path.home() / ".config/omarchy"
MENU = CONFIG / "extensions/omarchy-menu.jsonc"
BEGIN = "\n  // BEGIN OmaChrono\n"
END = "  // END OmaChrono\n"
PROFILE = 'test -s "$HOME/.local/state/omachrono/panel.json"'
VISIBLE = """jq -e 'any(.bar.layout[][]; .id == "kuraeow.omachrono")' "$HOME/.config/omarchy/shell.json" >/dev/null"""
LAUNCH = 'omarchy-launch-tui --title=OmaChrono --app-id=org.omarchy.omachrono "$HOME/.local/lib/omachrono/panel" '


def parse(text):
    clean = re.sub(r"(?m)^\s*//[^\n]*", "", text)
    return json.loads(re.sub(r",(\s*[}\]])", r"\1", clean))


def rows(ru):
    def label(en, russian):
        return russian if ru else en

    result = {"omachrono": {"icon": "󰔟", "title": "OmaChrono", "label": label("Backup", "Резервные копии"),
                            "searchTerms": ["OmaChrono", "backup", "бэкап", "резервное копирование"]}}
    words = json.loads((Path(__file__).parent / "plugin/kuraeow.omachrono/i18n" /
                        ("ru.json" if ru else "en.json")).read_text())
    if ru:
        words.update(connect="Подключить", restore="Восстановить", check="Проверить")
    else:
        words.update(connect="Open repository", restore="Restore")
    for key, icon in [("backup","󰁯"), ("list","󰋚"), ("restore","󰦛"), ("check","󰳈"), ("schedule","󰥔"),
                      ("init","󱘳"), ("connect","󰷏")]:
        row = {"icon": icon, "label": words[key], "action": LAUNCH + key}
        if key not in ("init", "connect"):
            row["when"] = PROFILE
        result["omachrono." + key] = row
    result["omachrono.indicator"] = {
        "icon": "󰔟", "label": label("Show on bar", "На панели"), "checked": VISIBLE,
        "action": "if " + VISIBLE + "; then omarchy plugin disable kuraeow.omachrono; "
                  "else omarchy plugin enable kuraeow.omachrono --after omarchy.system-update "
                  "|| omarchy plugin enable kuraeow.omachrono --section centerEnd; fi"}
    return result


def render(text, ru, remove=False):
    if BEGIN in text or END in text:
        if text.count(BEGIN) != 1 or text.count(END) != 1 or text.index(END) < text.index(BEGIN):
            raise ValueError("Incomplete OmaChrono menu block")
        text = text.split(BEGIN)[0] + text.split(END)[1]
    if remove:
        return text
    existing = parse(text)
    if "items" in existing or any(k.split(".")[0] == "omachrono" for k in existing):
        raise ValueError("Conflicting menu layout, keeping the original file")
    start = re.search(r"(?m)^[ \t]*\{", text)
    if not start:
        raise ValueError("Expected an Omarchy JSONC object")
    pos = start.end()
    entries = rows(ru)
    block = "".join(f'  "{k}": {json.dumps(v, ensure_ascii=False)},\n' for k, v in entries.items())
    out = text[:pos] + BEGIN + block + END + text[pos:]
    if parse(out) != {**entries, **existing}:
        raise ValueError("Invalid generated menu")
    return out


if __name__ == "__main__":
    language = CONFIG / "language"
    ru = language.exists() and language.read_text().strip().startswith("ru")
    path = MENU.resolve()
    original = path.read_text() if path.exists() else "{}\n"
    new = render(original, ru, "--remove" in sys.argv)
    if new != original:
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False) as tmp:
            tmp.write(new)
        os.replace(tmp.name, path)
