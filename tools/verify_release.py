"""Verify the classroom release, its frozen evidence and the root SHA-256 manifest.

Run with Python 3.12 and pypdf. No Office installation, model or network is used.
This checks document structure and content, not visual rendering or the proof.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import logging
import posixpath
import re
import sys
import unicodedata
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import unquote
from zipfile import ZipFile

from pypdf import PdfReader

CLASSROOM = Path("MoonshineThermalLab/classroom")
TALK = "Moonshine热仿真课堂汇报"
SPEECH = "Moonshine课堂汇报_逐字稿"
PRESENTER = ("徐楷沅", "2352163")
COURSE = "人工智能与数学"
REL_ID = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
METHODS = {
    "原分块双端点界": "two_endpoint",
    "最优倍数界": "sharp_factor",
    "边界修正界": "boundary_range",
}
FIELDS = (("fixed", "alarms"), ("fixed", "false_alarms"), ("adaptive", "fallbacks"))
CASE_90 = re.compile(r"第?(?:90|九十)组|399(?:/|除以?)?538|0\.74[12]|零点七四二|0\.799|零点七九九")
# Compare against the old template without republishing the other student's identity.
TEMPLATE_IDS = {
    "a46b0e94a0cb25e14a6b81e9483a513b2d7bde113512dbc837030dd004470265",
    "18ac53bceba5bc515dd8dcfa0c6ec32271db9541d6b135878b9852fc4949bf21",
}
LOCAL_PATH = re.compile(r"(?i)(?<![a-z])[a-z]:[\\/]|file:[\\/]|\\\\[^\\\s]+\\|/(?:Users|home|mnt)/")
SYMBOLS = str.maketrans({
    **dict.fromkeys("−‑‐–﹣", "-"), **dict.fromkeys("∕⁄", "/"),
    "〔": "[", "〕": "]", "【": "[", "】": "]", "。": ".",
    "“": '"', "”": '"', "‘": "'", "’": "'",
})


class ReleaseError(Exception):
    pass


def check(ok, message):
    if not ok:
        raise ReleaseError(message)


def compact(value):
    text = unicodedata.normalize("NFKC", value).translate(SYMBOLS)
    return re.sub(r"[\s\u00ad\u200b-\u200f\u2060\ufeff]", "", text)


def check_public(value, where):
    decoded = unquote(value)
    check(not LOCAL_PATH.search(decoded), f"{where}: local file reference")
    text = compact(decoded).lower()
    check("ht-researcher" not in text and "diamonds-rust" not in text,
          f"{where}: old project reference")
    tokens = re.finditer(r"(?=([\u4e00-\u9fff]{3}|[0-9]{7}))", text)
    check(not any(hashlib.sha256(m[1].encode()).hexdigest() in TEMPLATE_IDS for m in tokens),
          f"{where}: template identity")


def digest(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def manifest(root):
    path = root / "SHA256SUMS.txt"
    if (root / ".git").exists():
        from git_manifest import indexed_hashes
        check(indexed_hashes(root) == path.read_bytes(),
              "Root manifest differs from tracked paths or indexed bytes")
    seen = set()
    for i, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
        match = re.fullmatch(r"([a-fA-F0-9]{64})  (\S.*)", line)
        check(match, f"Malformed SHA256SUMS.txt line {i}")
        expected, name = match.groups()
        check(not re.search(r"[:\\\x00-\x1f]", name) and
              not {"", ".", "..", ".git"}.intersection(name.split("/")),
              f"Invalid manifest path on line {i}")
        target = (root / name).resolve()
        check(target.is_relative_to(root) and target != path and target not in seen,
              f"Unsafe, duplicate or self-referential manifest entry on line {i}")
        seen.add(target)
        check(target.is_file() and digest(target) == expected.lower(),
              f"Missing file or SHA-256 mismatch on line {i} ({name})")
    check(seen, "Empty SHA256SUMS.txt")
    return len(seen)


def text_of(node):
    # Includes native Office Math m:t as well as DrawingML a:t and Word w:t.
    return "".join(t.text or "" for t in node.iterfind(".//{*}t"))


def office(path):
    parts = {}
    with ZipFile(path) as z:
        check(not z.testzip() and len(z.namelist()) == len(set(z.namelist())),
              f"{path.name}: invalid ZIP or repeated member")
        for name in z.namelist():
            check("vbaproject" not in name.lower(), f"{path.name}: macro project")
            if name.endswith((".xml", ".rels")):
                part = parts[name] = ET.fromstring(z.read(name))
                values = list(part.itertext()) + [v for el in part.iter() for v in el.attrib.values()]
                check_public("\n".join(values), f"{path.name}, {name}")
    return parts


def relations(parts, source, kind):
    directory, file = posixpath.split(source)
    rels = parts[f"{directory}/_rels/{file}.rels"]
    links = {}
    for link in rels:
        if link.get("Type", "").endswith("/" + kind):
            target = posixpath.normpath(posixpath.join(directory, link.get("Target"))).lstrip("/")
            check(target in parts and link.get("TargetMode") != "External",
                  f"{source}: missing or external {kind}")
            links[link.get("Id")] = target
    return links


def slides(path):
    parts = office(path)
    source = "ppt/presentation.xml"
    targets = relations(parts, source, "slide")
    order = [targets[s.get(REL_ID)] for s in parts[source].findall("./{*}sldIdLst/{*}sldId")]
    check(len(order) == len(set(order)) == 11, "PPTX: expected 11 distinct slides")
    # Relationship order matters. Slide/notes filenames may be renumbered by PowerPoint.
    for name in order:
        slide = parts[name]
        notes = list(relations(parts, name, "notesSlide").values())
        check(len(notes) == 1 and list(relations(parts, notes[0], "slide").values()) == [name],
              f"{name}: broken notes link")
        check(slide.get("show") not in ("0", "false"), f"{name}: hidden slide")
        body = [s for s in parts[notes[0]].findall(".//{*}sp")
                if s.find(".//{*}ph[@type='body']") is not None]
        check(len(body) == 1, f"{name}: missing or duplicate notes body")
        yield slide, text_of(body[0])


def read_pdf(path, count):
    reader = PdfReader(path)
    check(len(reader.pages) == count, f"{path.name}: expected {count} pages")
    check_public(str(reader.metadata or {}), f"{path.name} metadata")
    pages = []
    for i, page in enumerate(reader.pages, 1):
        where = f"{path.name} page {i}"
        content = page.get_contents()
        check(content is not None, f"{where}: missing content")
        raw = page.extract_text() or ""
        check_public(raw, where)
        for annotation in page.get("/Annots", []):
            check_public(str(annotation.get_object()), f"{where} annotation")
        text = compact(raw)
        check(text, f"{where}: missing text")
        # Compare decoded page instructions too, so a graphical edit cannot
        # be hidden merely by keeping the same extracted words after merging.
        pages.append((text, tuple(page.mediabox), tuple(page.cropbox), page.rotation,
                      hashlib.sha256(content.get_data()).digest()))
    return pages


def cues(item):
    beats = item["beats"]
    check(beats and all(isinstance(b[key], str) and compact(b[key])
                        for b in beats for key in ("point", "say")),
          f"script.json: empty cue or speech on slide {item['n']}")
    return compact("".join("[" + b["point"] + "]" + b["say"] for b in beats))


def script_sections(text, label, items):
    # A printed page may contain several slide sections. Do not hard-code page breaks.
    text = compact(text)
    heads = list(re.finditer(r"第0*(\d+)页", text))
    check([int(h[1]) for h in heads] == list(range(1, 12)), f"{label}: slide section order")
    for i, head in enumerate(heads):
        section = text[head.end():heads[i + 1].start() if i + 1 < len(heads) else None]
        expected = cues(items[i])
        check(expected in section and section.count("[") == expected.count("["),
              f"{label}: cue or narration mismatch on slide {i+1}")
        if label == "DOCX":
            check(section.endswith(expected), f"{label}: extra text on slide {i+1}")
        if i < 8:
            check(not CASE_90.search(section), f"{label}: early counterexample on slide {i+1}")


def holdout(base):
    result = json.loads((base / "results/grid_summary.json").read_text(encoding="utf-8"))
    protocol = base / "protocol.json"
    spec = json.loads(protocol.read_text(encoding="utf-8"))
    grids = result["grids"]
    check(result["protocol_sha256"] == digest(protocol) and set(grids) == set(map(str, spec["n"])),
          "Grid study: inconsistent protocol or grid sizes")
    expected = {}
    for name, method in METHODS.items():
        values = []
        for group, field in FIELDS:
            records = [grid["holdout"][group][method] for grid in grids.values()]
            check(all(r["cases"] == spec["holdout"]["count"] for r in records),
                  f"Grid study: {method} holdout size")
            summed = sum(r[field] for r in records)
            check(summed == result["totals"]["holdout"][group][method][field],
                  f"Grid study: {method} {group}.{field} total")
            values.append(str(summed))
        expected[name] = values
    return expected


def table_check(slide, pdf_text, expected):
    tables = []
    for table in slide.findall(".//{*}tbl"):
        rows = [[compact(text_of(c)) for c in row.findall("./{*}tc")]
                for row in table.findall("./{*}tr")]
        if rows and len(rows[0]) == 4 and all(k in h for k, h in zip(("方法", "报警", "误报", "重算"), rows[0])):
            tables.append(rows[1:])
    check(len(tables) == 1 and len(tables[0]) == len(expected), "Slide 10: holdout table header or size")
    for name, values in expected.items():
        check([name, *values] in tables[0], f"Slide 10: {METHODS[name]} counts differ from holdout")
        check(re.search(re.escape(name + "".join(values)) + r"(?!\d)", pdf_text),
              f"Slide PDF page 10: {METHODS[name]} counts differ from holdout")


def presentation_page(text, n, where):
    text = compact(text)
    if n == 1:
        check(all(x in text for x in (*PRESENTER, COURSE, "最优误差放大系数")), f"{where}: cover")
    elif n == 11:
        check("ENDING" in text.upper(), f"{where}: closing slide")
    else:
        parts = re.findall(r"PART(\d+)", text.upper())
        check(parts == ["1" if n < 6 else "2"], f"{where}: wrong PART label")
    if n < 9:
        check(not CASE_90.search(text), f"{where}: early counterexample")
    elif n == 9:
        check(CASE_90.search(text), f"{where}: missing counterexample")


def readme_links(root):
    count = 0
    for name in ("README.md", "START_HERE.md", "sharp_factor/README.md",
                 "MoonshineThermalLab/README.md", "MoonshineThermalLab/course_paper/README.md"):
        md = root / name
        for href in re.findall(r"\]\(([^)]+)\)", md.read_text(encoding="utf-8-sig")):
            if href.startswith(("https://", "http://", "#")):
                continue
            path = (md.parent / unquote(href.split("#", 1)[0])).resolve()
            check(path.is_relative_to(root) and path.exists(), f"{name}: broken local link {href}")
            count += 1
    print(f"Checked {count} local links in five guides.")


def verify(root):
    checked = manifest(root)
    readme_links(root)
    print(f"Verified {checked} SHA-256 entries.")
    base = root / "sharp_factor"
    room = root / CLASSROOM
    tex = (base / "paper/paper.tex").read_text(encoding="utf-8")
    check_public(tex, "paper.tex")
    check("plate.pdf" in tex and r"\end{document}" in tex, "paper.tex: missing figure or document end")
    read_pdf(base / "paper/plate.pdf", 1)
    paper = read_pdf(base / "paper/paper.pdf", 8)
    check(all(s in paper[0][0] for s in (*PRESENTER, COURSE, "最优误差放大系数")), "Paper cover")
    trace = json.loads((base / "results/agent_trace.json").read_text(encoding="utf-8"))
    history = trace["outcome"]["history"]
    requests = [r for c in trace["calls"] for r in c["parsed_result"]["tool_calls"]]
    check(len(requests) == len(history) == 5, "Expected five recorded tool evaluations")
    for request, entry in zip(requests, history):
        check(request["arguments"] == entry["arguments"] and
              entry["result"]["max_ratio_on_grid"] in "".join(p[0] for p in paper),
              "Tool request, evaluation or paper ratio mismatch")
    expected = holdout(base)

    deck = read_pdf(room / (TALK + ".pdf"), 11)
    combined = read_pdf(room / "课堂汇报与论文.pdf", 19)
    for i, (source, joined) in enumerate(zip(deck + paper, combined), 1):
        check(source == joined, f"Combined PDF page {i} differs from the individual PDF")

    items = json.loads((room / "script.json").read_text(encoding="utf-8-sig"))
    check(isinstance(items, list) and len(items) == 11, "script.json: expected 11 sections")
    for n, item in enumerate(items, 1):
        # Earlier exports included explicit numbering. Newer ones use array order.
        check(item.setdefault("n", n) == n, f"script.json: wrong number for slide {n}")
        check_public(json.dumps(item, ensure_ascii=False), f"script.json slide {n}")
        if n < 9:
            check(not CASE_90.search(compact(str(item))), f"script.json slide {n}: early counterexample")
    word = office(room / (SPEECH + ".docx"))
    script_sections(text_of(word["word/document.xml"]), "DOCX", items)
    speech = read_pdf(room / (SPEECH + ".pdf"), 4)
    script_sections("".join(p[0] for p in speech), "Script PDF", items)

    for n, (slide, notes) in enumerate(slides(room / (TALK + ".pptx")), 1):
        presentation_page(text_of(slide), n, f"PPTX slide {n}")
        presentation_page(deck[n - 1][0], n, f"Slide PDF page {n}")
        body = compact(notes).removeprefix("Notes").partition("Sources")[0]
        check(cues(items[n - 1]) == body, f"PPTX slide {n}: notes differ from script.json")
        if n < 9:
            check(not CASE_90.search(compact(notes)), f"PPTX slide {n}: early counterexample in notes")
        elif n == 9:
            check(CASE_90.search(compact("".join(b["say"] for b in items[n - 1]["beats"]))),
                  "Slide 9: counterexample missing from narration")
        elif n == 10:
            table_check(slide, deck[n - 1][0], expected)

    count = sum(len(s["beats"]) for s in items)
    print(f"Verified 11 slides, {count} cues and passages, 4 script pages and 3 holdout rows.")
    print("Verified the 8-page paper, five tool evaluations and all 19 combined PDF pages.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1],
                        help="repository root (defaults to parent of tools/)")
    args = parser.parse_args()
    logging.getLogger("pypdf").setLevel(logging.ERROR)
    try:
        verify(args.root.resolve())
    except ReleaseError as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1
    except OSError as exc:
        name = Path(exc.filename).name if exc.filename else "file"
        print(f"FAIL: cannot read {name} ({type(exc).__name__})", file=sys.stderr)
        return 1
    except Exception as exc:
        # A malformed input must never dump source contents into a public CI log.
        print(f"FAIL: unreadable or malformed release ({type(exc).__name__})", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
