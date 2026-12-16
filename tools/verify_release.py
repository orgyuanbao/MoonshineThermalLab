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
    check(len(order) == len(set(order)) == 15, "PPTX: expected 15 distinct slides")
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
        for annotation in (page["/Annots"] if "/Annots" in page else []):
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
    check([int(h[1]) for h in heads] == list(range(1, len(items) + 1)), f"{label}: slide section order")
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
CHART_LABELS = ["倍数界", "双峰界", "边界修正"]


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
        check(table in report[13], f"Paper Table 5 differs from {stream} data")
        md_row = "|" + "|".join(map(str, [label, exceeded, *false])) + "|"
        check(all(md_row in md for md in guides), f"README differs from {stream} data")
        if stream != "original":
            plot.append((label, CHART_LABELS, false[1:]))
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
    check([f"{x:.2%}" for x in peaks] == ["63.16%", "22.15%"], "Slide 7: peak values")
    return {7: [("占容差的百分比", CHART_LABELS + ["实际误差"], ratios)], 8: plot}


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
        shown = [f"{x:.2%}" if no == 7 else f"{x:.3f}" if no == 13 else str(x) for x in numbers]
        check(all(x in page for x in shown + categories), f"Slide PDF {no}: chart labels or values")
    if no in (7,13):
        axis = chart.find(".//{*}catAx/{*}crossesAt")
        check(axis is not None and float(axis.get("val")) == 1.,
              f"Slide {no}: threshold must be drawn at one tolerance")


def experiment_table(slide, history, page):
    table = slide.find(".//{*}tbl")
    check(table is not None, "Slide 10: missing experiment table")
    records = [[compact(text_of(c)) for c in row.findall("./{*}tc")]
               for row in table.findall("./{*}tr")][1:]
    check(len(records) == len(history), "Slide 10: incorrect number of rows")
    for i, (row, entry) in enumerate(zip(records, history), 1):
        res = entry["result"]
        ratio = res["max_ratio_on_grid"]
        grid = "×".join(map(str, res["grid"]))
        position = {2: "角格", 3: "中心格", 4: "内格"}[res["grid"][0]]
        expected = [f"第{i}轮", grid, f'{len(res["boundary_levels"])}档',
                    f"{float(Fraction(entry['arguments']['scale'])):.3f}",
                    f"{float(Fraction(ratio)):.3f}", position]
        check(row == expected and "".join(row) in page, f"Slide 10: tool result {i} mismatch")


def extension_checks(base, paper):
    """Tie the six dispatches, both extra charts and the new paper tables to the archive."""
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
                    last_counts = false
                    check(false==[158,79,72,46,17] and actual==9 and
                          all(x in paper[0][0] for x in ("72次","17次","9次","256组")),
                          "Validation figures in abstract")
    example = next(a for a in records if (a["stream"],a["n"],a["index"])==("validation","48","65"))
    values = [float(example[k])/.001 for k in ("boundary_range","safe_plain","safe_projected","error")]
    check(all(f"{v:.4f}" in paper[15][0] for v in values), "Fourth batch example")
    return {13:[("相当于容差的倍数",["原边界","无投影","加投影","实际误差"],values)],
            14:[("第四批误报次数",["倍数界","双峰界","原边界","无投影","加投影"],last_counts)]}


def presentation_page(text, n, where):
    text = compact(text)
    landmarks = {
        1:(COURSE,"温度预测最多会错多少",*PRESENTER),
        2:("0.000147","38格","0.001","右上角"),
        3:("残差","0.2","0.1","方板导热方程"),
        4:("残差上界研究智能体","自研控制器","Moonshine","DeepSeek4.1","GPT-6.3","自研规则","6轮"),
        5:("两张九格图","19.60","容差为12"),
        6:("双峰界","离散最大值原理","19.29","11.86","四边散热都最强时"),
        7:("第38组","63.16%","22.15%","84.38%","57.63%"),
        8:("55.9%","127次","56次","21次"),
        9:("第90组","0.742","0.457","1,296","分块双端点界"),
        10:("GPT-6.3","待检倍数","1.929","1.937","系数绝对值之和"),
        11:("第90组","1.625","加权中位数","总和为零"),
        12:("Bernstein","相邻两条强边","1.765930","1.770368"),
        13:("第66组","八维预测","能量投影","0.831"),
        14:("72次降到17次","9次","26次","29次","768次"),
        15:("什么时候能接受一张温度图","误差上界≤容差","谢谢大家"),
    }
    for term in landmarks[n]:
        check(term in text, f"{where}: missing {term}")
    if n < 9:
        check(not CASE_90.search(text), f"{where}: early counterexample")
    if n == 1:
        check(text == COURSE+"温度预测最多会错多少?"+"".join(PRESENTER), "Unexpected text on cover")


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
        layout = parts[layouts[0]]
        masters = list(relations(parts,layouts[0],"slideMaster").values())
        check(len(masters)==1, f"Slide {no}: missing master")
        if no in (1,15):
            check(any("概念" in x.get("descr","") for x in layout.findall(".//{*}cNvPr")),
                  f"Slide {no}: missing illustrative plate")
        else:
            check(bool(layout.findall(".//{*}ph[@type='title']")), f"Slide {no}: no title placeholder")
            check(len(layout.findall(".//{*}fld[@type='slidenum']"))==1, f"Slide {no}: number field")
            if no not in (6,11):
                check(any("同济大学" in x.get("descr","") for x in parts[masters[0]].findall(".//{*}cNvPr")),
                      f"Slide {no}: missing university mark")
        shapes = parts[source]
        check(len(shapes.findall(".//{*}oMath"))=={3:2,5:1,6:3,11:2,13:1}.get(no,0),
              f"Slide {no}: editable math count")
        check(len(shapes.findall(".//{*}tbl"))=={4:1,5:2,9:3,10:1,12:2}.get(no,0),
              f"Slide {no}: editable table count")
        if no==2:
            check(len(shapes.findall(".//{*}pic"))==3, "Slide 2: three heatmaps expected")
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


def teaching_example(slide, history, n, base):
    """Match the displayed matrices to exact vectors, reversing the stored y direction."""
    grids = [[compact(text_of(c)) for c in table.findall(".//{*}tc")]
             for table in slide.findall(".//{*}tbl")]
    if n==5:
        witness = history[1]["result"]["maximizer"]
        v = witness["weak_solution"]
        check(v==[-1]*4+[1]+[-1]*4 and witness["boundaries"]==["5"]*4, "Nine-cell witness")
        check([[int(c) for c in g] for g in grids]==
              [[10*x for x in v],[10 if x>0 else -2 for x in v]], "Slide 5: reference fields")
        check("1.96×10=19.60" in compact(text_of(slide)), "Slide 5: common coefficient")
    elif n==6:
        numbers = [10 + Fraction(144,155)*q for q in (10,2)]
        check(numbers[1]==Fraction(1838,155) and
              all(f"{float(q):.2f}" in compact(text_of(slide)) for q in numbers), "Slide 6: attainment")
    elif n==9:
        expected = [[1,1,-1,-1],[21/46,21/46,-21/46,-21/46],[63/538,63/538,-399/538,-399/538]]
        check([[float(x) for x in g] for g in grids]==[[round(x,3) for x in h] for h in expected],
              "Slide 9: misplaced cell or incorrect sign")
    elif n==12:
        trace = payload(base/"results/balanced_trace.json")
        v = list(map(int,trace["history"][-1]["result"]["maximizer"]["weak_solution"]))
        upper = [x for j in reversed(range(5)) for x in v[5*j:5*j+5]]
        check([[int(x) for x in g] for g in grids]==[[-1]*5+[0,0,1,0,0]+[0]*10+[1]*5,upper],
              "Slide 12: incorrect zero-sum witnesses")


def release_files(root):
    names = [line.split("  ", 1)[1] for line in (root / "SHA256SUMS.txt").read_text("utf-8").splitlines()]
    expected = {CLASSROOM / (TALK + suffix) for suffix in (".pptx", ".pdf")}
    expected.update(CLASSROOM / (SPEECH + suffix) for suffix in (".docx", ".pdf"))
    expected.update({CLASSROOM / "上台对照稿_投影片与逐字稿.pdf",
                     Path("sharp_factor/paper/paper.pdf"), Path("sharp_factor/paper/plate.pdf")})
    actual = {Path(n) for n in names if Path(n).suffix.lower() in {".pptx", ".docx", ".pdf"}}
    check(expected == actual, "Missing or extra release documents")
    envs = [n for n in names if Path(n).name.lower().startswith(".env")]
    check(envs == ["MoonshineThermalLab/.env.example"], "Unexpected environment files")
    assignments = [line.strip() for line in (root / envs[0]).read_text("utf-8").splitlines()
                   if line.strip() and not line.lstrip().startswith("#")]
    check(assignments == ["LLM_BASE_URL=", "LLM_API_KEY=", "LLM_MODEL="],
          "The published environment template must be blank")


def readme_links(root):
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
    charts = fixed_predictions(base, paper)
    charts.update(extension_checks(base, paper))

    deck = read_pdf(room / (TALK + ".pdf"), 15)
    deck_content(room / (TALK + ".pptx"), charts, deck)
    items = json.loads((room / "script.json").read_text(encoding="utf-8-sig"))
    check(isinstance(items, list) and len(items) == 15, "script.json: expected 15 sections")
    for n, item in enumerate(items, 1):
        check(item["n"] == n and compact(item["title"]) in deck[n-1][0],
              f"script.json: wrong number or heading for slide {n}")
        check_public(json.dumps(item, ensure_ascii=False), f"script.json slide {n}")
        check(not re.search(r"论文第[0-9、\s]+页", "".join(item["sources"])),
              f"Slide {n}: cite the numbered theorem, formula or figure after repagination")
        if n < 9:
            check(not CASE_90.search(compact(str(item))), f"script.json slide {n}: early counterexample")
    word = office(room / (SPEECH + ".docx"))
    script_sections(text_of(word["word/document.xml"]), "DOCX", items)
    speech = read_pdf(room / (SPEECH + ".pdf"), 7)
    script_sections("".join(p[0] for p in speech), "Script PDF", items)

    pair_path = room / "上台对照稿_投影片与逐字稿.pdf"
    paired = read_pdf(pair_path, 15)
    reader = PdfReader(pair_path)
    check(len(reader.outline) == 15, "Presenter copy: expected 15 bookmarks")
    for n, (slide, notes) in enumerate(slides(room / (TALK + ".pptx")), 1):
        presentation_page(text_of(slide), n, f"PPTX slide {n}")
        presentation_page(deck[n - 1][0], n, f"Slide PDF page {n}")
        check(cues(items[n - 1]) in paired[n - 1][0]
              and deck[n - 1][0] in paired[n - 1][0]
              and compact(items[n - 1]["title"]) in paired[n - 1][0]
              and reader.get_destination_page_number(reader.outline[n - 1]) == n - 1,
              f"Presenter copy: slide, script or bookmark mismatch on page {n}")
        body, _, sources = compact(notes).removeprefix("Notes").partition("Sources")
        check(sources == compact("".join(items[n - 1]["sources"])), f"PPTX slide {n}: sources differ")
        check(cues(items[n - 1]) == body, f"PPTX slide {n}: notes differ from script.json")
        if n < 9:
            check(not CASE_90.search(compact(notes)), f"PPTX slide {n}: early counterexample in notes")
        elif n == 9:
            check(CASE_90.search(compact("".join(b["say"] for b in items[n - 1]["beats"]))),
                  "Slide 9: counterexample missing from narration")
        if n in (5, 6, 9, 12):
            teaching_example(slide, history, n, base)
        if n == 10:
            experiment_table(slide, history, deck[n - 1][0])

    count = sum(len(s["beats"]) for s in items)
    check(count == 34 and sum(s["sec"] for s in items) == 600, "Script timing or cue count")
    print(f"Verified 15 slides, {count} cues, 7 script pages and 15 speaker-copy pages.")
    print("Verified four editable charts, embedded workbooks, four fixed batches and two update batches.")
    print("Verified the 17-page paper, five model-led and six deterministic calls, and the three example grids.")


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
