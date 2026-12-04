"""Generate the static catalog from the Awesome list in README.md."""

import argparse
import csv
from html import escape
import json
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit


ROOT = Path(__file__).resolve().parents[1]
START = "<!-- catalogo:inizio -->"
END = "<!-- catalogo:fine -->"
ROWS = "<!-- RIGHE_CATALOGO -->"
SUBGROUPS = {"Gratuiti:", "Commerciali:"}
LINK = r"\[([^\[\]]+)\]\((\S+)\)"
ENTRY = re.compile(r"[-*+] (\*\*)?" + LINK + r"(?(1)\*\*) - (.+)")
LIST_ITEM = re.compile(r"(?:[-*+]|\d+[.)])\s+\S")
EXTRA_LINK = re.compile(LINK)
PLATFORMS = re.compile(r"💻 (.+)")
LANGUAGES = re.compile(r"🗣\ufe0f? (.+)")
COST_LICENSE = re.compile(r"💶 (.+?) · 📜 (.+)")


def catalog_lines(text):
    lines = text.splitlines()
    markers = [[index for index, line in enumerate(lines) if line.strip() == marker]
               for marker in (START, END)]
    if not all(len(positions) == 1 for positions in markers):
        raise ValueError("attesi un marcatore di inizio e uno di fine catalogo")
    start, end = [positions[0] for positions in markers]
    if start >= end:
        raise ValueError("il marcatore di fine precede l’inizio del catalogo")
    return ((index + 1, lines[index].strip()) for index in range(start + 1, end))


def checked_url(value, line):
    try:
        parts = urlsplit(value)
        if parts.scheme in {"http", "https"} and parts.hostname and not parts.username:
            return value
    except ValueError:
        pass
    raise ValueError(f"riga {line}: serve un URL HTTP(S) valido")


def split_field(value, line):
    values = [part.strip() for part in value.split(",")]
    if not all(values):
        raise ValueError(f"riga {line}: piattaforme e lingue richiedono valori separati da virgole")
    return values


def parse_catalog(text):
    entries = []
    category = None
    current = None
    seen_metadata = False
    seen_links = False
    for line, content in catalog_lines(text):
        if not content:
            continue
        if content in SUBGROUPS:
            if current is not None and not seen_metadata:
                raise ValueError(f"riga {current_line}: mancano i campi per {current['nome']}")
            current = None
            continue
        if content.startswith("## ") or LIST_ITEM.match(content):
            if current is not None and not seen_metadata:
                raise ValueError(f"riga {current_line}: mancano i campi per {current['nome']}")
            if content.startswith("## "):
                category = content[3:]
                current = None
                continue
            match = ENTRY.fullmatch(content)
            if category is None or match is None:
                raise ValueError(f"riga {line}: voce fuori categoria o formato della voce non valido")
            _, name, url, description = match.groups()
            current = {
                "nome": name,
                "url": checked_url(url, line),
                "descrizione": description,
                "categoria": category,
                "link_correlati": [],
            }
            entries.append(current)
            current_line = line
            seen_metadata = False
            seen_links = False
            continue
        if current is None:
            continue
        if not seen_metadata:
            if "piattaforme" not in current:
                match = PLATFORMS.fullmatch(content)
                if match:
                    current["piattaforme"] = split_field(match[1], line)
                    continue
            elif "lingue" not in current:
                match = LANGUAGES.fullmatch(content)
                if match:
                    current["lingue"] = split_field(match[1], line)
                    continue
            else:
                match = COST_LICENSE.fullmatch(content)
                if match:
                    current.update(licenza=match[2], costo=match[1])
                    seen_metadata = True
                    continue
        if seen_metadata and not seen_links:
            links = [EXTRA_LINK.fullmatch(item) for item in content.split(" · ")]
            if all(links):
                current["link_correlati"] = [
                    {"titolo": item[1], "url": checked_url(item[2], line)} for item in links
                ]
                seen_links = True
                continue
        raise ValueError(f"riga {line}: formato inatteso nella voce {current['nome']}")
    if current is not None and not seen_metadata:
        raise ValueError(f"riga {current_line}: mancano i campi per {current['nome']}")
    if not entries:
        raise ValueError("il catalogo non contiene voci")
    return entries


def link(label, url):
    return f'<a href="{escape(url)}">{escape(label)}</a>'


def render_row(entry):
    related = "".join(link(item["titolo"], item["url"]) for item in entry["link_correlati"])
    related_html = f'<span class="links">{related}</span>' if related else ""
    cell_values = [
        entry["categoria"], ", ".join(entry["piattaforme"]), ", ".join(entry["lingue"]),
        entry["licenza"],
    ]
    cells = "".join(f"<td>{escape(value)}</td>" for value in cell_values)
    cost_group = entry["costo"].partition(" (")[0]
    return (
        '          <tr>\n'
        '            <th scope="row">\n'
        f'              {link(entry["nome"], entry["url"])}\n'
        f'              <span class="description">{escape(entry["descrizione"])}</span>\n'
        f'              {related_html}\n'
        '            </th>\n'
        f'            {cells}<td data-filter="{escape(cost_group)}">{escape(entry["costo"])}</td>\n'
        '          </tr>'
    )


def build(output):
    entries = parse_catalog((ROOT / "README.md").read_text(encoding="utf-8"))
    template = (ROOT / "site" / "template.html").read_text(encoding="utf-8")
    if template.count(ROWS) != 1:
        raise ValueError("il modello HTML deve contenere un solo segnaposto per le righe")
    page = template.replace(ROWS, "\n".join(map(render_row, entries)))
    output.mkdir(parents=True, exist_ok=True)
    (output / "index.html").write_text(page, encoding="utf-8")
    (output / "catalogo.json").write_text(
        json.dumps(entries, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    fields = ["nome", "url", "descrizione", "categoria", "piattaforme",
              "lingue", "licenza", "costo", "link_correlati"]
    with (output / "catalogo.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, delimiter=";")
        writer.writeheader()
        for entry in entries:
            writer.writerow({
                **entry,
                "piattaforme": ", ".join(entry["piattaforme"]),
                "lingue": ", ".join(entry["lingue"]),
                "link_correlati": json.dumps(entry["link_correlati"], ensure_ascii=False),
            })
    return len(entries)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "_site")
    args = parser.parse_args()
    try:
        count = build(args.out)
    except ValueError as error:
        sys.exit(f"README.md: {error}")
    print(f"Catalogo generato con {count} voci in {args.out}")
