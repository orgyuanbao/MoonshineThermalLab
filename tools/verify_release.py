"""Verify the classroom release, its frozen evidence and the root SHA-256 manifest.

Run with Python 3.12 and pypdf. No Office installation, model or network is used.
This checks document structure and content, not visual rendering or the proof.
"""
from __future__ import annotations

import argparse
import csv
from fractions import Fraction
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
TALK = "人工智能与数学第一次汇报_徐楷沅_2352163.pptx"
DECK_PDF = "人工智能与数学_投影版.pdf"
SPEECH = "人工智能与数学_逐页讲稿"
BOOK = "人工智能与数学_汇报与课程论文_徐楷沅_2352163.pdf"
HANDOUTS = (TALK, DECK_PDF, SPEECH + ".docx", SPEECH + ".pdf", BOOK)
SLIDE_COUNT = 11
REPO = "https://github.com/orgyuanbao/MoonshineThermalLab"
PRESENTER = ("徐楷沅", "2352163")
COURSE = "人工智能与数学"
REL_NS = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
REL_ID = REL_NS + "id"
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
            if name.endswith((".png", ".jpeg", ".jpg")):
                check(z.getinfo(name).file_size > 0, f"{path.name}: empty image {name}")
                parts[name] = None
            elif name.endswith((".xml", ".rels", ".svg")):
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


def slides(parts):
    source = "ppt/presentation.xml"
    targets = relations(parts, source, "slide")
    order = [targets[s.get(REL_ID)] for s in parts[source].findall("./{*}sldIdLst/{*}sldId")]
    check(len(order) == len(set(order)) == SLIDE_COUNT, "PPTX: expected 11 distinct slides")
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
        yield name, slide, text_of(body[0])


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
        for annotation in (page["/Annots"] if "/Annots" in page else []):
            check_public(str(annotation.get_object()), f"{where} annotation")
        text = compact(raw)
        check(text, f"{where}: missing text")
        # Compare decoded page instructions too, so a graphical edit cannot
        # be hidden merely by keeping the same extracted words after merging.
        resources = page["/Resources"]
        objects = resources["/XObject"] if "/XObject" in resources else {}
        artwork = tuple(sorted((key, hashlib.sha256(obj.get_object().get_data()).digest())
                               for key, obj in objects.items()))
        pages.append((text, tuple(page.mediabox), tuple(page.cropbox), page.rotation,
                      hashlib.sha256(content.get_data()).digest(), artwork))
    return pages


def cues(item):
    beats = item["beats"]
    check(beats and all(isinstance(b[key], str) and compact(b[key])
                        for b in beats for key in ("point", "say")),
          f"script.json: empty cue or speech on slide {item['n']}")
    return compact("".join("[" + b["point"] + "]" + b["say"] for b in beats))


def script_sections(text, label, items):
    text = compact(text)
    heads = list(re.finditer(r"第0*(\d+)页", text))
    check([int(h[1]) for h in heads] == list(range(1, len(items) + 1)), f"{label}: slide section order")
    for i, head in enumerate(heads):
        section = text[head.end():heads[i + 1].start() if i + 1 < len(heads) else None]
        check(section.startswith(compact(items[i]["title"])), f"{label}: title on slide {i+1}")
        expected = cues(items[i])
        check(expected in section and section.count("[") == expected.count("["),
              f"{label}: cue or narration mismatch on slide {i+1}")
        if label == "DOCX":
            check(section.endswith(expected), f"{label}: extra text on slide {i+1}")
        if i < 8:
            check(not CASE_90.search(section), f"{label}: early counterexample on slide {i+1}")


METRICS = ("two_endpoint", "sharp_factor", "two_peak", "boundary_range")
BATCHES = {"original": "历史批", "holdout": "原测试批", "extension": "新增批"}


def payload(path):
    return json.loads(path.read_text(encoding="utf-8"))


def fixed_predictions(base, paper):
    """Reconstruct the paired comparison, README counts and Tables 4, 5 and 7 from the CSVs."""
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
    batches = {}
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
        check(table in report[13], f"Paper Table 5 differs from {stream} data")
        md_row = "|" + "|".join(map(str, [label, exceeded, *false])) + "|"
        check(all(md_row in md for md in guides), f"README differs from {stream} data")
        batches[stream] = (exceeded, *false)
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
            check(label + "".join(map(str, runs)) in report[16], f"Paper Table 7: {stream}")

    # The paper counts repeated decisions separately and also gives unique conditions.
    switches = [r for r in fixed if r["stream"] == "extension"
                and float(r["two_peak"]) <= tau < float(r["sharp_factor"])]
    params = {(r["left"], r["right"], r["bottom"], r["top"]) for r in switches}
    check(f"{len(switches)}次改判涉及{len(params)}组" in report[13],
          "Changed predictions and distinct parameter sets in the paper")
    row = next(r for r in fixed if (r["stream"], r["n"], r["index"]) == ("holdout", "48", "37"))
    ratios = [float(row[k]) / tau for k in (*METRICS[1:], "error")]
    check(all(f"{v:.4f}" in report[11] for v in ratios), "Paper Table 4: example mismatch")
    peaks = [float(row[k]) / tau for k in ("pos", "neg")]
    check([f"{x:.2%}" for x in peaks] == ["63.16%", "22.15%"], "Paper Table 4: peak values")
    return batches


def extension_checks(base, paper):
    """Tie the six dispatches and projection results to the paper and guides."""
    results = base/"results"
    trace = payload(results/"balanced_trace.json")
    rows = trace["history"]
    check(trace["tool"]=="check_balanced_factor" and trace["status"]=="counterexample_found"
          and "no language model" in trace["policy"] and len(rows)==6, "Unexpected balanced run")
    check([rec["arguments"]["n"] for rec in rows]==[3,3,3,2,4,5]
          and [rec["arguments"]["domain"] for rec in rows]==["all_strong","vertices"]+["continuous"]*4,
          "Unexpected order of zero-sum checks")
    for rec in rows[2:]:
        result = rec["result"]
        n = rec["arguments"]["n"]
        top = result["certified_upper"]
        check(top==result["attained_lower"]==result["maximizer"]["true_error_inf"]
              and Fraction(result["max_nonvertex_control"])<Fraction(top)
              and result["positive_denominators"]==result["checked_cases"]==(n+1)**4
              and result["operator_rows"]==(n+1)**4*n*n, "Invalid control certificate")
        check(sum(map(Fraction,result["maximizer"]["residual"]))==0, "Nonzero residual sum")
        candidates = result["maximizing_vertices"]
        check(len(set(map(tuple,candidates)))==4 and
              all((sum(h)==1 if n<5 else sum(h[:2])==sum(h[2:])==1) for h in candidates),
              "Wrong maximizing boundary combinations")
        prefix = str(n) + "".join(f"{float(Fraction(result[k])):.6f}" for k in
                                   ("all_strong_value","one_strong_value","adjacent_value"))
        check(prefix + top + ("单强边" if n<5 else "相邻双强边") in paper[10][0],
              f"Paper Table 3, n={n}")
    check(sum(r["result"]["verified_scalar_identities"] for r in rows[2:])==762416,
          "Identity count changed")
    spec = payload(base/"projection_protocol.json")
    summary = payload(results/"projection_summary.json")
    check(digest(base/"projection_protocol.json")==summary["protocol_sha256"]
          and spec["threshold"]==0.001 and spec["rank"]==8, "Invalid projection plan")
    with (results/"projection_fixed.csv").open(encoding="utf8",newline="") as f:
        records = list(csv.DictReader(f))
    check(len(records)==3072, "Incomplete projection study")
    labels = {**BATCHES,"validation":"第四批"}
    guides = [compact((root/"README.md").read_text(encoding="utf8")) for root in (base,base.parent)]
    for stream, label in labels.items():
        part = [a for a in records if a["stream"]==stream]
        check(len(part)==768 and {(int(a["n"]),int(a["index"])) for a in part}==
              {(n,j) for n in (24,48,96) for j in range(256)}, f"Projection keys: {stream}")
        for n in ("all","24","48","96"):
            group = part if n=="all" else [a for a in part if a["n"]==n]
            row = summary["batches"][stream][n]
            actual = sum(float(a["error"])>.001 for a in group)
            false = []
            for k in spec["fixed"]:
                false.append(sum(float(a[k])>.001>=float(a["error"]) for a in group))
                check(not any(float(a[k])<=.001<float(a["error"]) for a in group)
                      and row[k]["false"]==false[-1] and row[k]["missed"]==0 and row["actual"]==actual,
                      f"Projection result: {stream}/{n}/{k}")
            if n=="all" or stream=="validation":
                term = label + ("" if n=="all" else f"{n}×{n}") + "".join(map(str,[actual,*false]))
                check(term in paper[15][0], f"Paper Table 6: {stream}/{n}")
            if n=="all":
                suffix = "|"+"|".join(map(str,false))+"|"
                check(all(any(line.endswith(suffix) for line in re.findall(
                    re.escape(f"|{label}|{actual}|")+r"[^|]+\|(?:[0-9]+\|){5}",md)) for md in guides),
                    f"Guide differs from {stream} projection study")
                if stream=="validation":
                    last_counts = (actual, *false)
                    check(false==[158,79,72,46,17] and actual==9 and
                          all(x in paper[0][0] for x in ("72次","17次","9次","256组")),
                          "Validation figures in abstract")
    example = next(a for a in records if (a["stream"],a["n"],a["index"])==("validation","48","65"))
    values = [float(example[k])/.001 for k in ("boundary_range","safe_plain","safe_projected","error")]
    check(all(f"{v:.4f}" in paper[15][0] for v in values), "Fourth batch example")
    return last_counts


def slide_evidence(root, history, extension, validation):
    """Derive the numerical statements used on the slides from the saved experiments."""
    example = payload(root / "sharp_factor/results/example.json")
    check(example["n"] == 48 and example["index_zero_based"] == 122 and
          example["critical_cell_xy_one_based"] == [48, 48], "Slide 2: heatmap example")
    ratios = [r["result"]["max_ratio_on_grid"] for r in history]
    check(ratios == ["5483/3131", "299/155", "397/205", "5483/3131", "299/155"],
          "Slide 7: five grid ratios")
    witness = history[1]["result"]["maximizer"]
    check(witness["weak_solution"] == [-1]*4 + [1] + [-1]*4 and witness["boundaries"] == ["5"]*4,
          "Slides 5 and 8: nine-cell witness")
    coefficient = Fraction(ratios[1]) - 1
    symmetric, asymmetric = [10 + coefficient*q for q in (10, 2)]
    check(coefficient == Fraction(144, 155) and asymmetric == Fraction(1838, 155),
          "Slide 8: attained bound")
    trace = payload(root / "MoonshineThermalLab/residual_study/agent_extension/live_trace.json")
    first, second = [step["result"] for step in trace["steps"]]
    case = first["witness"]
    check(first["candidate"] == "weak_signed" and first["checked_cases"] == 90
          and case["residual"] == [-1, -1, 1, 1] and case["boundaries"] == ["1/5"]*3 + ["5"]
          and case["error"] == ["-399/538"]*2 + ["63/538"]*2
          and second["candidate"] == "block_two_endpoint"
          and second["checked_cases"] == second["total_cases"] == 1296
          and second["status"] == "no_counterexample_in_domain", "Slide 9: two-round replay")
    weak, true = Fraction(case["candidate_bound"]), Fraction(case["true_error_inf"])
    check(true / weak == Fraction(437, 269), "Slide 9: sharp zero-sum ratio")
    actual, _, simple, peaks, _ = extension
    exceeded, _, _, boundary, plain, projected = validation
    return {
        1: ("ResidualBoundAgent", *PRESENTER, "orgyuanbao/MoonshineThermalLab"),
        2: (f"{example['peak_gap']:.6f}", f"{example['exceeding_cells']}格", "0.001",
            "右上角", f"{example['error_linf']:.6f}"),
        3: ("残差", "2x=10", "0.2", "0.1", "离散导热方程的最优误差放大系数"),
        4: ("四格同号", "上下反号", "正负交错", "5.250", "0.457", "0.239", "双峰界"),
        5: ("九格", "+10", "-10", "-2", f"{1.96*10:.2f}", f"{10+0.96*2:.2f}", "容差12"),
        6: ("残差上界研究智能体", "Moonshine", "研究控制器", "报告生成", "有理数运算", "绝对行和"),
        7: ("DeepSeek4.1", "GPT-6.3", "Codex", *ratios[:2],
            *(f"{float(Fraction(r)):.3f}" for r in ratios[1:3])),
        8: ("给定正负两峰", "离散最大值原理", str(coefficient),
            f"{float(symmetric):.2f}", f"{float(asymmetric):.2f}<12"),
        9: (f"第{first['checked_cases']}组", f"{float(true):.3f}", f"{float(weak):.3f}",
            f"{second['checked_cases']:,}", "分块双端点界", str(true / weak), "5×5"),
        10: (f"{simple}次降到{peaks}次", f"{actual}次全部检出", f"{boundary}次降到{plain}次",
             f"加入投影后剩{projected}次", f"{exceeded}次超标全部检出"),
        11: ("ResidualBoundAgent", *PRESENTER),
    }


def image_references(parts, name):
    images = relations(parts, name, "image")
    refs = [x.get(REL_NS + "embed") for x in parts[name].iter()
            if x.tag.endswith(("}blip", "}svgBlip"))]
    check(all(r in images for r in refs), f"{name}: broken image reference")
    return [images[r] for r in refs]


def check_slide(parts, source, slide, n, projected, terms):
    label = f"Slide {n}"
    layouts = list(relations(parts, source, "slideLayout").values())
    check(len(layouts) == 1, f"{label}: missing layout")
    masters = list(relations(parts, layouts[0], "slideMaster").values())
    check(len(masters) == 1, f"{label}: missing master")

    def descriptions(part):
        return {node.get("descr", "") for node in part.findall(".//{*}cNvPr")}

    check("同济大学 Tongji University" in descriptions(parts[masters[0]]), f"{label}: university mark")
    for part in (source, layouts[0], masters[0]):
        image_references(parts, part)
    if n in (1, SLIDE_COUNT):
        heading = COURSE + "第一次汇报" if n == 1 else "ENDING"
        check(heading in descriptions(slide) and slide.find(".//{*}svgBlip") is not None,
              f"{label}: missing vector heading")
    else:
        section = "PART1 选题介绍" if n <= 5 else "PART2 目前进展"
        check(section in descriptions(parts[layouts[0]]) and
              slide.find(".//{*}ph[@type='title']") is not None, f"{label}: section or title")
    pictures = (1, 3, 3, 0, 2, 2, 2, 2, 4, 3, 1)
    check(len(slide.findall(".//{*}pic")) == pictures[n-1], f"{label}: illustration count")
    if n in (1, 3):
        rels = parts[posixpath.join(posixpath.dirname(source), "_rels", posixpath.basename(source)+".rels")]
        url = REPO + ("/blob/main/sharp_factor/paper/paper.pdf" if n == 3 else "")
        check(any(r.get("Target") == url for r in rels), f"{label}: project link")

    text = compact(text_of(slide))
    for term in terms:
        check(term in text and term in projected, f"{label}: missing {term} in PPTX or PDF")
    if n < 9:
        check(not CASE_90.search(text + projected), f"{label}: premature counterexample")
    # Export adds pronunciation text to equations and repeats the cover hyperlink.
    equations = slide.findall(".//{*}oMath")
    check(len(equations) == int(n in (2, 8)), f"{label}: editable equation count")
    if equations:
        formula = compact(text_of(equations[0]))
        before, _, after = text.partition(formula)
        # PowerPoint exports the combining hat over T as U+0DE0 in this PDF font.
        check(formula and before and after and projected.startswith(before) and projected.endswith(after)
              and formula in projected.replace("\u0de0", ""), f"{label}: equation or surrounding text")
    elif n == 1:
        check(text == "".join(terms) and projected.startswith(text), "Unexpected text on cover")
    else:
        check(projected == text, f"{label}: PPTX and projected PDF text differ")


def slide_bookmarks(reader, outline, items, label):
    check(len(outline) == SLIDE_COUNT, f"{label}: bookmark count")
    for n, (bookmark, item) in enumerate(zip(outline, items), 1):
        check(reader.get_destination_page_number(bookmark) == n-1 and
              compact(bookmark.title) == compact(f"{n:02d} {item['title']}"),
              f"{label}: bookmark {n}")


def check_book(room, items, deck, paper):
    path = room / BOOK
    check(read_pdf(path, len(deck) + len(paper)) == deck + paper,
          "Combined PDF differs from the slides or the paper")
    reader = PdfReader(path)
    first, talks, second, sections = reader.outline
    check(first.title == "课堂汇报" and second.title == "课程论文" and
          reader.get_destination_page_number(first) == 0 and
          reader.get_destination_page_number(second) == len(deck), "Combined PDF: top-level bookmarks")
    slide_bookmarks(reader, talks, items, "Combined PDF")
    check([reader.get_destination_page_number(s) for s in sections] ==
          list(range(len(deck), len(deck)+len(paper))), "Combined PDF: paper bookmarks")
    # Number both sources and targets as a reader sees them in the combined file.
    expected = {2: [12], 3: [12, 13, 13, 15], 4: [13], 5: [18], 6: [14, 15], 7: [16, 16],
                8: [17, 16, 18, 18], 9: [20, 14, 21, 21, 22, 22], 10: [27], 11: [12]}
    returns = (2, 4, 9, 6, 7, 8, 5, 8, 9, 9, 9, 10, 10, 10, 10, 10, 11)
    expected.update({i: [target] for i, target in enumerate(returns, len(deck)+1)})
    pages = {p.indirect_reference.idnum: i for i, p in enumerate(reader.pages, 1)}
    for i, page in enumerate(reader.pages, 1):
        targets = []
        for ref in page["/Annots"] if "/Annots" in page else []:
            link = ref.get_object()
            if "/Dest" not in link:
                continue
            target = pages[link["/Dest"][0].idnum]
            x0, y0, x1, y1 = link["/Rect"]
            check(link["/Subtype"] == "/Link" and link.get("/Contents") and
                  0 <= x0 < x1 <= page.cropbox.right and 0 <= y0 < y1 <= page.cropbox.top,
                  f"Combined PDF: invalid link on page {i}")
            targets.append(target)
        check(targets == expected.get(i, []), f"Combined PDF: wrong jump on page {i}")
    print(f"Verified {len(reader.pages)} combined pages and {sum(map(len, expected.values()))} cross-links.")


def verify_classroom(room, paper, terms):
    deck = read_pdf(room / DECK_PDF, SLIDE_COUNT)
    items = payload(room / "script.json")
    check(isinstance(items, list) and len(items) == SLIDE_COUNT, "Expected 11 script sections")
    parts = office(room / TALK)
    elapsed = 0
    speech_path = room / (SPEECH + ".pdf")
    speech = read_pdf(speech_path, SLIDE_COUNT)
    reader = PdfReader(speech_path)
    slide_bookmarks(reader, reader.outline, items, "Script PDF")
    slides_pdf = PdfReader(room / DECK_PDF)
    slide_bookmarks(slides_pdf, slides_pdf.outline, items, "Slide PDF")

    word = office(room / (SPEECH + ".docx"))
    previews = image_references(word, "word/document.xml")
    check(len(previews) == len(set(previews)) == SLIDE_COUNT, "DOCX: expected 11 distinct slide previews")
    doc = compact(text_of(word["word/document.xml"]))
    script_sections(doc, "DOCX", items)
    script_sections("".join(p[0] for p in speech), "Script PDF", items)
    for n, (source, slide, notes) in enumerate(slides(parts), 1):
        item = items[n-1]
        check_slide(parts, source, slide, n, deck[n-1][0], terms[n])
        check(item["n"] == n and item["sources"] and item["sec"] > 0, f"Script data on slide {n}")
        check_public(json.dumps(item, ensure_ascii=False), f"script.json slide {n}")
        body, _, sources = compact(notes).removeprefix("Notes").partition("Sources")
        check(sources == compact("".join(item["sources"])), f"PPTX slide {n}: sources differ")
        check(cues(item) == body, f"PPTX slide {n}: notes differ from script.json")
        if n < 9:
            check(not CASE_90.search(compact(str(item)) + compact(notes)), f"Slide {n}: early example")
        elif n == 9:
            check(CASE_90.search(compact("".join(b["say"] for b in item["beats"]))),
                  "Slide 9: counterexample missing from narration")
        elapsed += item["sec"]
        heading = compact(f"第{n}页{item['title']}约{item['sec']}秒累计{elapsed//60}分{elapsed%60:02d}秒")
        check(heading in doc and heading + body in speech[n-1][0],
              f"Script page {n}: timing, heading or narration")
        objects = reader.pages[n-1]["/Resources"]["/XObject"]
        images = [ref.get_object() for ref in objects.values()]
        check(len(images) == 1 and images[0]["/Subtype"] == "/Image" and
              (images[0]["/Width"], images[0]["/Height"]) == (1440, 810),
              f"Script page {n}: slide preview")
    total = sum(len(s["beats"]) for s in items)
    check(total == 23 and elapsed == 492, "Script timing or cue count")
    print(f"Verified {SLIDE_COUNT} slides and notes, {total} cues, DOCX and {len(speech)} script pages.")
    check_book(room, items, deck, paper)


def release_files(root):
    names = [line.split("  ", 1)[1] for line in (root / "SHA256SUMS.txt").read_text("utf-8").splitlines()]
    expected = {CLASSROOM / filename for filename in HANDOUTS}
    expected.update({Path("sharp_factor/paper/paper.pdf"), Path("sharp_factor/paper/plate.pdf")})
    actual = {Path(n) for n in names if Path(n).suffix.lower() in {".pptx", ".docx", ".pdf"}}
    check(expected == actual, "Missing or extra release documents")
    envs = [n for n in names if Path(n).name.lower().startswith(".env")]
    check(envs == ["MoonshineThermalLab/.env.example"], "Unexpected environment files")
    assignments = [line.strip() for line in (root / envs[0]).read_text("utf-8").splitlines()
                   if line.strip() and not line.lstrip().startswith("#")]
    check(assignments == ["LLM_BASE_URL=", "LLM_API_KEY=", "LLM_MODEL="],
          "The published environment template must be blank")


def readme_links(root):
    homepage = (root / "README.md").read_text(encoding="utf-8")
    index = (root / CLASSROOM / "README.md").read_text(encoding="utf-8")
    for filename in HANDOUTS:
        check(f"]({filename})" in index and f"]({CLASSROOM.as_posix()}/{filename})" in homepage,
              f"Missing download link for {filename}")
    count = 0
    for name in ("README.md", "START_HERE.md", "sharp_factor/README.md",
                 "MoonshineThermalLab/README.md",
                 "MoonshineThermalLab/classroom/README.md"):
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
    release_files(root)
    readme_links(root)
    print(f"Verified {checked} SHA-256 entries.")
    base = root / "sharp_factor"
    room = root / CLASSROOM
    tex = (base / "paper/paper.tex").read_text(encoding="utf-8")
    check_public(tex, "paper.tex")
    check("plate.pdf" in tex and r"\end{document}" in tex, "paper.tex: missing figure or document end")
    read_pdf(base / "paper/plate.pdf", 1)
    paper = read_pdf(base / "paper/paper.pdf", 17)
    sections = re.findall(r"\\section\{([^{}]+)\}", tex)
    check(len(sections) == 4 and all(title in paper[k-1][0] for k, title in
                                      zip((1, 3, 6, 12), sections)), "Paper section headings")
    # pypdf concatenates the numerator and denominator in stacked fractions on page 8.
    landmarks = {3: ("图2", "DeepSeek4.1", "第90组", "399/538"),
                 4: ("GPT-6.3", "check_operator_factor", "5483/3131"),
                 5: ("表2", "2557", "第六次回复"),
                 6: ("定理1", "给定参考场两峰时的最小上界"),
                 7: ("图3", "19.60", "11.92", "1838/155", "11.86"),
                 8: ("固定边界下有精确公式", "35831", "1838155"),
                 9: ("定理2", "四格网的最优双峰界", "1.96"),
                 10: ("中位数", "四格网", "1621"),
                 11: ("表3", "Bernstein", "437/269", "762416", "45028"),
                 12: ("表4", "第38组", "第28组"),
                 13: ("图4", "第38组", "第28组", "203", "28", "25"),
                 14: ("表5", "71次改判涉及36组", "55.9%"),
                 15: ("正交", "能量投影", "23/17", "26.7MiB"),
                 16: ("表6", "第66组", "第147组", "55次误报", "26组散热条件"),
                 17: ("表7", "reproduce.py", "参考文献与项目来源")}
    for page_no, terms in landmarks.items():
        for term in terms:
            check(term in paper[page_no-1][0], f"Paper page {page_no}: missing {term}")
    check(all(s in paper[0][0] for s in (*PRESENTER, COURSE, "最优误差放大系数")), "Paper cover")
    trace = json.loads((base / "results/agent_trace.json").read_text(encoding="utf-8"))
    history = trace["outcome"]["history"]
    requests = [r for c in trace["calls"] for r in c["parsed_result"]["tool_calls"]]
    check(len(trace["calls"]) == 6 and len(requests) == len(history) == 5, "Expected five recorded tool evaluations")
    for request, entry in zip(requests, history):
        check(request["arguments"] == entry["arguments"] and
              entry["result"]["max_ratio_on_grid"] in "".join(p[0] for p in paper),
              "Tool request, evaluation or paper ratio mismatch")
    batches = fixed_predictions(base, paper)
    validation = extension_checks(base, paper)
    terms = slide_evidence(root, history, batches["extension"], validation)
    verify_classroom(room, paper, terms)
    print("Verified four fixed batches, two adaptive batches and the 17-page paper.")
    print("Verified two early decisions, five model-led calls and six deterministic searches.")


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
