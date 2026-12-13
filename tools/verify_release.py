"""Verify the classroom release, its frozen evidence and the root SHA-256 manifest.

Run with Python 3.12 and pypdf. No Office installation, model or network is used.
This checks document structure and content, not visual rendering or the proof.
"""
from __future__ import annotations

import argparse
import csv
from fractions import Fraction
import io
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


METRICS = ("two_endpoint", "sharp_factor", "two_peak", "boundary_range")
BATCHES = {"original": "历史批", "holdout": "原测试批", "extension": "新增批"}
CHART_LABELS = ["倍数界", "双峰界", "边界修正界"]


def payload(path):
    return json.loads(path.read_text(encoding="utf-8"))


def fixed_predictions(base, paper):
    """Reconstruct the two slide charts, the README counts and Tables 4 and 5 from the CSVs."""
    spec = payload(base / "peak_protocol.json")
    results = base / "results"
    first = payload(results / "peak_summary.json")
    extra = payload(results / "peak_extra.json")
    previous = payload(results / "grid_summary.json")
    check(extra["protocol_sha256"] == digest(base / "peak_protocol.json")
          and previous["protocol_sha256"] == digest(base / "protocol.json"),
          "Grid studies: protocol mismatch")
    check(spec["fixed"] == list(METRICS) and spec["count"] == 256 and spec["n"] == [24, 48, 96]
          and spec["threshold"] == 0.001 and first["exact_equalities"] == 48,
          "Unexpected batch protocol or exact-case count")

    def rows(name):
        with (results / name).open(encoding="utf-8", newline="") as handle:
            return list(csv.DictReader(handle))

    fixed = rows("peak_fixed.csv") + rows("peak_extra.csv")
    adaptive = rows("adaptive.csv")
    peaks = rows("peak_adaptive.csv")
    check((len(fixed), len(adaptive), len(peaks)) == (2304, 4608, 1536), "Unexpected data size")
    tau = spec["threshold"]
    report = [p[0] for p in paper]
    guides = [compact((root / "README.md").read_text(encoding="utf-8")) for root in (base, base.parent)]
    keys = {(str(n), str(i)) for n in spec["n"] for i in range(spec["count"])}
    plot = []
    for stream, label in BATCHES.items():
        group = [row for row in fixed if row["stream"] == stream]
        check(len(group) == len(keys) and {(r["n"], r["index"]) for r in group} == keys,
              f"{stream}: missing or duplicate prediction")
        summary = extra if stream == "extension" else first[stream]
        table = label
        for size in [*spec["n"], "all"]:
            part = group if size == "all" else [r for r in group if int(r["n"]) == size]
            block = summary[str(size)]
            values = block if stream == "extension" else block["fixed"]
            exceeded = sum(float(r["error"]) > tau for r in part)
            alarms, false = [], []
            for method in METRICS:
                hits = sum(float(r[method]) > tau for r in part)
                missed = sum(float(r[method]) <= tau < float(r["error"]) for r in part)
                alarms.append(hits)
                false.append(hits - exceeded)
                counts = dict(cases=len(part), alarms=hits, exceedances=exceeded,
                              false_alarms=hits-exceeded, missed=0)
                check(not missed and all(values[method][k] == v for k, v in counts.items()),
                      f"{stream}/{size}/{method}: count mismatch")
            table += ("合计" if size == "all" else f"{size}×{size}") + "".join(map(str, [exceeded, *alarms]))
        check(table in report[6], f"Paper Table 4 differs from {stream} data")
        md_row = "|" + "|".join(map(str, [label, exceeded, *false])) + "|"
        check(all(md_row in md for md in guides), f"README differs from {stream} data")
        if stream != "original":
            check("、".join(map(str, false[1:])) in report[0], f"Paper abstract: {stream}")
            plot.append((label + "误报次数", CHART_LABELS, false[1:]))
        if stream != "extension":
            runs = []
            for method in METRICS:
                data = peaks if method == "two_peak" else adaptive
                records = [r for r in data if r["stream"] == stream and r.get("method", "two_peak") == method]
                check(len(records) == len(keys) and {(r["n"], r["index"]) for r in records} == keys,
                      f"{stream}/{method}: missing or duplicate adaptive result")
                count = sum(int(r["fallback"]) for r in records)
                expected = (summary["all"]["adaptive"] if method == "two_peak" else
                            previous["totals"][stream]["adaptive"][method])
                check(count == expected["fallbacks"], f"{stream}/{method}: update count mismatch")
                runs.append(count)
            check(label + "".join(map(str, runs)) in report[7], f"Paper Table 5: {stream}")

    row = next(r for r in fixed if (r["stream"], r["n"], r["index"]) == ("holdout", "48", "37"))
    ratios = [float(row[k]) / tau for k in (*METRICS[1:], "error")]
    check(all(f"{v:.4f}" in report[5] for v in ratios), "Paper page 6: example mismatch")
    return {8: [("误差或上界与容差之比", CHART_LABELS + ["实际误差"], ratios)], 10: plot}


def check_chart(chart, workbook, spec, page, no):
    """Compare the embedded Excel sheet AND the PowerPoint display cache to CSV values."""
    with ZipFile(io.BytesIO(workbook)) as z:
        check(not z.testzip() and not any("vbaproject" in f.lower() for f in z.namelist()),
              f"Slide {no}: invalid embedded spreadsheet")
        strings = [text_of(si) for si in ET.fromstring(z.read("xl/sharedStrings.xml"))]
        sheet = ET.fromstring(z.read("xl/worksheets/sheet1.xml"))
        data = {}
        for cell in sheet.findall(".//{*}c"):
            value = text_of(cell) if cell.get("t") == "inlineStr" else cell.findtext("./{*}v")
            data[cell.get("r")] = strings[int(value)] if cell.get("t") == "s" else value

    series = chart.findall(".//{*}ser")
    check(len(spec) == len(series), f"Slide {no}: unexpected chart series")
    for i, (node, (title, categories, numbers)) in enumerate(zip(series, spec)):
        keys, values = ("A", "B") if i == 0 else ("C", "D")
        end = len(numbers) + 1
        refs = [x.text.split("!")[-1] for x in node.findall(".//{*}f")]
        check(refs == [f"${values}$1", f"${keys}$2:${keys}${end}", f"${values}$2:${values}${end}"],
              f"Slide {no}: chart references changed")
        cache = [v.text for v in node.findall(".//{*}v")]
        cells = ([data[values+"1"]] + [data[keys+str(r)] for r in range(2, end+1)]
                 + [data[values+str(r)] for r in range(2, end+1)])
        for actual in (cache, cells):
            check(len(actual) == 2*len(numbers)+1 and actual[:end] == [title, *categories]
                  and all(abs(float(a)-b) < 1e-12 for a, b in zip(actual[end:], numbers)),
                  f"Slide {no}: chart or workbook does not match experimental data")
        shown = [f"{x:.3f}" if no == 8 else str(x) for x in numbers]
        check(all(x in page for x in shown + categories), f"Slide PDF {no}: chart labels or values")


def experiment_table(slide, history, page):
    table = slide.find(".//{*}tbl")
    check(table is not None, "Slide 6: missing experiment table")
    records = [[compact(text_of(c)) for c in row.findall("./{*}tc")]
               for row in table.findall("./{*}tr")][1:]
    check(len(records) == len(history), "Slide 6: incorrect number of rows")
    for i, (row, entry) in enumerate(zip(records, history), 1):
        res = entry["result"]
        ratio = res["max_ratio_on_grid"]
        grid = "×".join(map(str, res["grid"]))
        position = {2: "角格", 3: "中心格", 4: "内格"}[res["grid"][0]]
        expected = [str(i), grid, str(len(res["boundary_levels"])), entry["arguments"]["scale"],
                    ratio, f"{float(Fraction(ratio)):.3f}", position]
        check(row == expected and "".join(row) in page, f"Slide 6: tool result {i} mismatch")


def presentation_page(text, n, where):
    text = compact(text)
    landmarks = ("一张温度图", "38格", "22倍", "参考误差", "GPT-6.3", "待检倍数",
                 "1.96", "原测试批第38组", "第90组", "误报减少一半以上", "1.96")
    check(landmarks[n-1] in text, f"{where}: wrong or missing content")
    if n in (1, 11):
        check(all(x in text for x in PRESENTER), f"{where}: presenter")
    if n == 1:
        check(COURSE in text and "数学智能体" in text, f"{where}: cover")
    if n < 9:
        check(not CASE_90.search(text), f"{where}: early counterexample")
    if n == 9:
        check(CASE_90.search(text) and "0.742" in text, f"{where}: missing counterexample")


def deck_content(path, charts, deck):
    """Check section headings on the actual slide layouts and follow native chart links."""
    parts = office(path)
    source = "ppt/presentation.xml"
    targets = relations(parts, source, "slide")
    order = [targets[s.get(REL_ID)] for s in parts[source].findall("./{*}sldIdLst/{*}sldId")]
    with ZipFile(path) as package:
        # Workbook data live in binary OOXML members excluded by office().
        for name in package.namelist():
            if name.endswith(".xlsx"):
                parts[name] = package.read(name)
    for no, source in enumerate(order, 1):
        layouts = list(relations(parts, source, "slideLayout").values())
        check(len(layouts) == 1, f"Slide {no}: missing layout")
        headings = [compact(e.get("descr", "")) for e in parts[layouts[0]].findall(".//{*}cNvPr")
                    if e.get("descr", "").startswith("PART")]
        if no in (1, 11):
            check(not headings, f"Slide {no}: unexpected section")
        else:
            check(headings == ["PART1选题介绍" if no < 5 else "PART2目前进展"],
                  f"Slide {no}: wrong section")
        if no == 11:
            check(any(e.get("descr") == "ENDING" for e in parts[source].findall(".//{*}cNvPr")),
                  "Slide 11: missing closing wordmark")
        chart_links = relations(parts, source, "chart")
        refs = parts[source].findall(".//{*}chart")
        check(len(refs) == len(chart_links) == int(no in charts), f"Slide {no}: chart count")
        if no in charts:
            name = chart_links[refs[0].get(REL_ID)]
            embeds = relations(parts, name, "package")
            external = parts[name].find(".//{*}externalData")
            check(len(embeds) == 1 and external is not None, f"Slide {no}: missing workbook")
            workbook = parts[embeds[external.get(REL_ID)]]
            check_chart(parts[name], workbook, charts[no], deck[no-1][0], no)


def verify_jumps(room, base):
    """Resolve destinations in the combined PDF, including all 23 added navigation links."""
    combined = PdfReader(room / "课堂汇报与论文.pdf")
    deck = PdfReader(room / (TALK + ".pdf"))
    paper = PdfReader(base / "paper/paper.pdf")
    check([len(combined.outline[i]) for i in (1, 3)] == [11, 8], "Combined PDF: bookmark count")
    pages = {p.indirect_reference.idnum: i for i, p in enumerate(combined.pages, 1)}
    links = []
    for i, original in enumerate([*deck.pages, *paper.pages], 1):
        old_count = len(original["/Annots"]) if "/Annots" in original else 0
        page = combined.pages[i-1]
        annotations = page["/Annots"] if "/Annots" in page else []
        for ref in annotations[old_count:]:
            dest = ref.get_object()["/Dest"][0]
            links.append((i, pages[dest.idnum]))
    check(links == [(1, 12), (2, 12), (3, 13), (4, 13), (5, 14), (6, 14), (7, 15), (7, 16),
                    (8, 17), (8, 15), (8, 17), (9, 16), (9, 14), (10, 18), (11, 19),
                    (12, 2), (13, 3), (14, 6), (15, 7), (16, 9), (17, 8), (18, 10), (19, 11)],
          "Combined PDF: incorrect slide-to-paper links")
    for name, dest in paper.named_destinations.items():
        index = paper.get_destination_page_number(dest)
        if index >= 0:
            check(combined.get_destination_page_number(combined.named_destinations[name]) == index + 11,
                  "Combined PDF: broken original paper destination")


def readme_links(root):
    count = 0
    for name in ("README.md", "START_HERE.md", "sharp_factor/README.md",
                 "MoonshineThermalLab/README.md", "MoonshineThermalLab/course_paper/README.md",
                 "MoonshineThermalLab/classroom/README.md"):
        md = root / name
        for href in re.findall(r"\]\(([^)]+)\)", md.read_text(encoding="utf-8-sig")):
            if href.startswith(("https://", "http://", "#")):
                continue
            path = (md.parent / unquote(href.split("#", 1)[0])).resolve()
            check(path.is_relative_to(root) and path.exists(), f"{name}: broken local link {href}")
            count += 1
    print(f"Checked {count} local links in six guides.")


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
    check(len(trace["calls"]) == 6 and len(requests) == len(history) == 5, "Expected five recorded tool evaluations")
    for request, entry in zip(requests, history):
        check(request["arguments"] == entry["arguments"] and
              entry["result"]["max_ratio_on_grid"] in "".join(p[0] for p in paper),
              "Tool request, evaluation or paper ratio mismatch")
    charts = fixed_predictions(base, paper)

    deck = read_pdf(room / (TALK + ".pdf"), 11)
    combined = read_pdf(room / "课堂汇报与论文.pdf", 19)
    for i, (source, joined) in enumerate(zip(deck + paper, combined), 1):
        check(source == joined, f"Combined PDF page {i} differs from the individual PDF")

    verify_jumps(room, base)
    deck_content(room / (TALK + ".pptx"), charts, deck)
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
    speech = read_pdf(room / (SPEECH + ".pdf"), 5)
    script_sections("".join(p[0] for p in speech), "Script PDF", items)

    pair_path = room / "上台对照稿_投影片与逐字稿.pdf"
    paired = read_pdf(pair_path, 11)
    reader = PdfReader(pair_path)
    check(len(reader.outline) == 11, "Presenter copy: expected 11 bookmarks")
    for n, (slide, notes) in enumerate(slides(room / (TALK + ".pptx")), 1):
        presentation_page(text_of(slide), n, f"PPTX slide {n}")
        presentation_page(deck[n - 1][0], n, f"Slide PDF page {n}")
        check(cues(items[n - 1]) in paired[n - 1][0]
              and deck[n - 1][0] in paired[n - 1][0]
              and compact(items[n - 1]["title"]) in paired[n - 1][0]
              and reader.get_destination_page_number(reader.outline[n - 1]) == n - 1,
              f"Presenter copy: slide, script or bookmark mismatch on page {n}")
        body = compact(notes).removeprefix("Notes").partition("Sources")[0]
        check(cues(items[n - 1]) == body, f"PPTX slide {n}: notes differ from script.json")
        if n < 9:
            check(not CASE_90.search(compact(notes)), f"PPTX slide {n}: early counterexample in notes")
        elif n == 9:
            check(CASE_90.search(compact("".join(b["say"] for b in items[n - 1]["beats"]))),
                  "Slide 9: counterexample missing from narration")
        if n == 6:
            experiment_table(slide, history, deck[n - 1][0])

    count = sum(len(s["beats"]) for s in items)
    check(count == 27 and sum(s["sec"] for s in items) == 574, "Script timing or cue count")
    print(f"Verified 11 slides, {count} cues, 5 script pages and 11 speaker-copy pages.")
    print("Verified two native charts and their Excel data, three batches, two update batches and 23 links.")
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
