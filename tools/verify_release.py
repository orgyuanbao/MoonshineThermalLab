"""Check the exact checkout, classroom files and source archive without a model account."""
from __future__ import annotations

import argparse
from hashlib import sha256
from pathlib import Path
import json
import re
import subprocess
from xml.etree import ElementTree as ET
from zipfile import ZipFile, ZIP_DEFLATED

from pypdf import PdfReader


ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "SHA256SUMS"
DOCS = ROOT / "docs"
PAPER = ROOT / "paper"
N = 15
D = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
M = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"


def need(condition, reason):
    if not condition:
        raise ValueError(reason)


def files():
    """Use the index in Git, and the unpacked tree when operating without Git."""
    if (ROOT / ".git").exists():
        raw = subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT)
        return {name.decode("utf8") for name in raw.split(b"\0") if name}
    skip = {"__pycache__", "_runtime", ".venv", "local-runs", "private"}
    return {f.relative_to(ROOT).as_posix() for f in ROOT.rglob("*")
            if f.is_file() and not set(f.relative_to(ROOT).parts) & skip
            and f.suffix not in {".pyc", ".pyo"}}


def check_readme(text):
    """Match the links and the two results tables with their source records."""
    intro = text.split("\n## ", 1)[0]
    links = set(re.findall(r"\]\(([^)]+)\)", intro))
    public = {"paper/paper.pdf", "docs/presentation.pptx", "docs/slides.pdf",
              "docs/course.pdf", "paper/paper.tex", "docs/research.pdf"}
    need(public <= links, "Missing course links at top of README: " + str(sorted(public - links)))
    need("https://github.com/orgyuanbao/MoonshineThermalLab/raw/refs/heads/main/docs/presentation.pptx"
         in links, "Missing direct download of the classroom presentation")
    rows = [tuple(cell.strip() for cell in s.strip("|").split("|"))
            for s in text.splitlines() if s.startswith("|") and s.endswith("|")]

    def read(name):
        return json.loads((ROOT / "results" / name).read_bytes())

    for src, fields in (("repair_summary.json", ("cases", "exceed", "edits")),
                        ("challenge_summary.json", ("cases", "actual", "total_changes"))):
        counts = read(src)["all"]
        expected = tuple(f"{counts[field]:,}" for field in fields)
        need([row[1:] for row in rows if "results/" + src in row[0]] == [expected],
             "Temperature figures disagree with " + src)

    study = read("multilab/benchmark.json")
    for label, policy in (("主动选题", "active"), ("在有分歧的题中随机抽取", "random")):
        expected = tuple(str(sum(task[policy]["rejections"][turn]["direct"]
                                 for task in study["summary"].values()))
                         for turn in ("2", "4", "8"))
        need([row[1:] for row in rows if row[0] == label] == [expected],
             "Paired benchmark figures disagree with README: " + label)
    need(f'{len(study["pairs"])} 组配对实验' in text and
         f'{sum(v["count"] for v in study["holdout"].values())} 道' in text,
         "Wrong paired or holdout sample size")
    panel = read("discovery/panel.json")
    need(len(panel["history"]) == 2 and len(panel["extra_queries"]) == 3
         and panel["model"] == "gpt-6.3-astra" and "GPT-6.3 Astra" in text,
         "Model participation differs from the five-round record")


def inventory():
    entries = MANIFEST.read_text(encoding="utf8").splitlines()
    indexed = files()
    expected = {name: val for val, name in (line.split("  ", 1) for line in entries)}
    need(len(entries) == len(expected) and MANIFEST.name not in expected, "Invalid manifest")
    discrepancy = indexed ^ (set(expected) | {MANIFEST.name})
    need(not discrepancy, "Inventory mismatch: " + str(sorted(discrepancy)[:12]))
    for name, digest in expected.items():
        need(not re.search(r"逐字稿|讲稿|上台练习|对照稿|speaker[ _-]?notes",name,re.I),
             "Private rehearsal file in public archive")
        path = ROOT / name
        need(path.is_file() and path.resolve().is_relative_to(ROOT) and not path.is_symlink(), name)
        need(not any(x.startswith(".env") or x in {".venv", "private", "local-runs", "_runtime",
                 ".git", "__pycache__", "auth.json", "credentials.json"} for x in Path(name).parts), name)
        need(sha256(path.read_bytes()).hexdigest() == digest, "Digest mismatch: " + name)
    spec = json.loads((ROOT / "results/publication.json").read_bytes())
    frozen = {line.split("  ", 1)[1] for line in
              (ROOT / "legacy/SHA256SUMS").read_text(encoding="utf8").splitlines()}
    kept = set(spec["retained_names"]) | {name for name in frozen
                                        if name.startswith(spec["retained_subtree"])}
    shipped = {name[7:] for name in indexed if name.startswith("legacy/")}
    need(shipped == kept | {"SHA256SUMS"}, "Unexpected or missing baseline files")
    materials = {name for name in indexed if Path(name).suffix.lower() in
                 {".pdf", ".docx", ".pptx", ".tex", ".zip"}}
    need(materials == {"docs/presentation.pptx", "docs/slides.pdf", "docs/course.pdf",
                       "paper/paper.tex", "paper/paper.pdf", "results/sealed_sources.zip",
                       "docs/research.tex", "docs/research.pdf"},
         "Unexpected public materials")
    check_readme((ROOT / "README.md").read_text(encoding="utf8"))
    linked = set()
    for source in (ROOT / "README.md", *sorted(DOCS.glob("*.md"))):
        for link in re.findall(r"\]\(([^)]+)\)", source.read_text(encoding="utf8")):
            if not link.startswith(("https://", "#")):
                dest = (source.parent / link.partition("#")[0]).resolve()
                need(dest.is_relative_to(ROOT) and dest.exists(), "Missing link: "+link)
                name = dest.relative_to(ROOT).as_posix().rstrip("/")
                linked.add(name)
                need(name in indexed or any(k.startswith(name+"/") for k in indexed),
                     "Link outside archive: "+link)
    unlinked = {n for n in indexed if n.startswith("docs/") and n.endswith(".png")} - linked
    need(not unlinked, "Unused images in docs: " + str(sorted(unlinked)))
    print(f"{len(expected)} checksums verified, {len(kept)} frozen dependencies, README links OK")
    return indexed


def compact(s):
    return re.sub(r"\s+", "", s.replace("\u200b", "").replace("\u00ad", ""))


def content(node):
    return compact("".join(node.itertext()))


def check_materials():
    study = PdfReader(DOCS / "research.pdf")
    need(len(study.pages)==8 and "实验附录" in compact(study.pages[0].extract_text()),
         "Incomplete experiment appendix")
    for i,anchors in enumerate([("智能体","GPT-6.3Astra","780"),("180","192","5.43"),
                                ("单格","最坏误差"),("0.000784881","963","165"),
                                ("245","234","215","追加"),("6432","53","排序"),
                                ("四问","七题","31438"),("三道","125472","618")]):
        words=compact(study.pages[i].extract_text())
        need(all(s in words for s in (*anchors,"徐楷沅","2352163")),f"Research note page {i+1}")
    print("8 experiment appendix pages verified")
    paper = PdfReader(PAPER / "paper.pdf")
    slides = PdfReader(DOCS / "slides.pdf")
    course = PdfReader(DOCS / "course.pdf")
    need([len(d.pages) for d in (slides, paper, course)] == [N, N, 2*N],
         "Wrong slide or manuscript count")
    title = "温度图误差核验与多类优化问题的反例搜索"
    need(title in (PAPER / "paper.tex").read_text(encoding="utf8"), "TeX title")
    need(title in compact(paper.pages[0].extract_text()), "Paper title")
    allpages = [*slides.pages, *paper.pages]
    for i, (orig, copied) in enumerate(zip(allpages, course.pages, strict=True), 1):
        need(copied.mediabox == orig.mediabox and
             copied.get_contents().get_data() == orig.get_contents().get_data(),
             f"Combined file differs on page {i}")
    need(set(paper.named_destinations) == set(course.named_destinations), "Lost paper labels")
    # The presentation export embeds accessible mathematical expressions as MathML.
    for filename, versions in slides.attachments.items():
        need(re.fullmatch(r"equation-\d+\.xml", filename) and all(
            ET.fromstring(payload).tag == "{http://www.w3.org/1998/Math/MathML}math"
            for payload in versions), "Unexpected attached file in slide PDF")
    for name, dest in paper.named_destinations.items():
        i = paper.get_destination_page_number(dest)
        if i >= 0:
            need(course.get_destination_page_number(course.named_destinations[name]) == i+N,
                 "Bad internal target " + name)
    dest_ids = {page.indirect_reference.idnum: i for i, page in enumerate(course.pages)}
    forward, back = set(), set()
    crosslinks = []
    for i, page in enumerate(course.pages):
        for item in page["/Annots"] if "/Annots" in page else []:
            link = item.get_object()
            target = link.get("/Dest")
            if link.get("/Contents") and isinstance(target, list):
                j = dest_ids[target[0].idnum]
                if (i < N) != (j < N):
                    crosslinks.append((i, j))
                if i < N <= j:
                    forward.add(i)
                if j < N <= i:
                    back.add(i)
    need(len(forward) == len(back) == N, "Some pages have lost their return or reading link")
    need(len(crosslinks) == len(set(crosslinks)) == 33, "Missing or duplicate cross-links")
    manuscript = compact(paper.pages[0].extract_text())
    need(all(x in manuscript for x in ("6144", "155", "2352", "159", "徐楷沅", "人工智能与数学")),
         "Two temperature cohorts or author missing from manuscript")
    for path in (DOCS / "course.pdf", PAPER / "paper.pdf", DOCS / "research.pdf"):
        need(not PdfReader(path).attachments, "Unexpected PDF attachment in " + path.name)
    for i, anchors in {1: ("ThermalAgent", "2352163", "0.08141337"),
                       2: ("双峰界", "5/13"),
                       6: ("4.5", "改格"),
                       9: ("0.000999", "518"),
                       10: ("2352", "159"),
                       12: ("多", "费用", "4+3+2=9"),
                       13: ("10125", "588", "2700"),
                       14: ("背包", "59", "66", "36", "41"),
                       15: ("525421544527544544", "96", "104")}.items():
        words = compact(paper.pages[i-1].extract_text())
        need(all(t in words for t in anchors), "Incomplete paper page "+str(i))
    check_presentation(slides, title)
    print("15 classroom slides, 23 backup slides, 15 paper pages and 30 combined pages verified")


def check_presentation(slides, title):
    from posixpath import dirname, join, normpath, basename
    from io import BytesIO

    def related(source, dest):
        return normpath(join(dirname(source), dest)).lstrip("/")

    def sheet_points(book):
        with ZipFile(BytesIO(book)) as x:
            need(x.testzip() is None, "Damaged chart workbook")
            tab = ET.fromstring(x.read("xl/worksheets/sheet1.xml"))
            return {cell.get("r"): float(cell.findtext("{*}v")) for cell in tab.findall(".//{*}c")
                    if cell.get("t", "n") == "n" and cell.find("{*}v") is not None}

    labels = {1: title, 2: "0.000147", 3: "第331组", 4: "热量收支", 5: "188格", 6: "0.000999948",
              7: "Moonshine", 8: "GPT-6.3Astra", 9: "带权排班", 10: "4+3+2=9", 11: "36对41",
              12: "从52升到58", 13: "3.25", 14: "104条次", 15: "ThermalAgent"}
    tabs = {9,10,12,16,17,18,24,32,33,34,35,38}
    charts = {11,13,14,23,25,27,28,29,30,34,37}
    expected = {11: [[59,86,55,36], [66,86,55,41]], 13: [[12,13],[6,4]],
                14: [[525,544,544],[421,527,544]]}
    rel_id = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
    with ZipFile(DOCS / "presentation.pptx") as ppt:
        names = set(ppt.namelist())
        need(ppt.testzip() is None and len(names) == len(ppt.namelist()), "Damaged presentation")
        need(not any(s.startswith(("ppt/notesSlides/", "ppt/comments/", "ppt/notesMasters/"))
                     or "vbaProject" in s or "commentAuthors" in s for s in names),
             "Unexpected notes, macros or comments")
        need(len([s for s in names if re.fullmatch(r"ppt/slides/slide\d+\.xml", s)]) == 38,
             "Wrong presentation length")
        pres = ET.fromstring(ppt.read("ppt/presentation.xml"))
        pres_refs = {x.get("Id"): related("ppt/presentation.xml", x.get("Target"))
                     for x in ET.fromstring(ppt.read("ppt/_rels/presentation.xml.rels"))}
        ids = [x.get(rel_id) for x in pres.find("{*}sldIdLst")]
        show = pres.findall("./{*}custShowLst/{*}custShow")
        setting = ET.fromstring(ppt.read("ppt/presProps.xml")).find("./{*}showPr/{*}custShow")
        need(len(ids) == 38 and len(show) == 1 and setting is not None
             and show[0].get("id") == setting.get("id")
             and [x.get(rel_id) for x in show[0].find("{*}sldLst")] == ids[:N], "Wrong default show")
        edges, equations, graph_count = {}, 0, 0
        for i, sid in enumerate(ids, 1):
            loc = f"ppt/slides/slide{i}.xml"
            need(pres_refs[sid] == loc, "Wrong physical order")
            s = ET.fromstring(ppt.read(loc))
            need((s.get("show", "1") in ("1","true")) == (i <= N), "Hidden slide changed")
            tx = content(s)
            need(not any(t in tx for t in ("逐字稿", "讲稿备注", "上台练习")), "Private material")
            if i <= N:
                need(labels[i] in tx and labels[i] in compact(slides.pages[i-1].extract_text()),
                     "Content differs on classroom page "+str(i))
            if i == 1:
                need(all(v in tx for v in ("ThermalAgent", "徐楷沅", "2352163")), "Missing cover identity")
            if i in (17,19,34):
                need({17:"check_case",19:"80项测试",34:"5/13"}[i] in tx, "Stale appendix")
            need(len(s.findall(f".//{D}tbl")) == int(i in tabs), f"Editable table {i}")
            equations += len(s.findall(f".//{M}oMath"))
            refs = {r.get("Id"): r for r in ET.fromstring(ppt.read(f"ppt/slides/_rels/slide{i}.xml.rels"))}
            edges[i] = set()
            for h in s.findall(f".//{D}hlinkClick"):
                if not h.get(rel_id):
                    continue
                ref = refs[h.get(rel_id)]
                url = ref.get("Target")
                if ref.get("TargetMode") == "External":
                    need(url.startswith("https://"), "Non-public presentation link")
                    marker = "github.com/orgyuanbao/MoonshineThermalLab/blob/main/"
                    if marker in url:
                        f = url.split(marker)[1].partition("#")[0]
                        need((ROOT / f).is_file() and (ROOT / f).resolve().is_relative_to(ROOT),
                             "Dangling source link "+f)
                elif ref.get("Type").endswith("/slide"):
                    target = related(loc,url)
                    need(target in names, "Broken slide link")
                    edges[i].add(int(re.search(r"slide(\d+)\.xml$",target)[1]))
            graphs = s.findall(".//{*}chart")
            need(len(graphs) == int(i in charts)+int(i == 30), f"Missing chart {i}")
            for graph in graphs:
                graph_count += 1
                part = related(loc, refs[graph.get(rel_id)].get("Target"))
                graph_xml = ET.fromstring(ppt.read(part))
                data_ref = graph_xml.find("{*}externalData")
                need(data_ref is not None, "No embedded data")
                rels = ET.fromstring(ppt.read(join(dirname(part),"_rels",basename(part)+".rels")))
                data_path = related(part, next(r.get("Target") for r in rels
                                               if r.get("Id") == data_ref.get(rel_id)))
                need(data_path in names and data_path.endswith(".xlsx"), "Detached chart workbook")
                if i in expected:
                    source = sheet_points(ppt.read(data_path))
                    vals = [[float(v.text) for v in ser.findall(".//{*}val//{*}v")]
                            for ser in graph_xml.findall(".//{*}ser")]
                    need(vals == expected[i], "Chart series mismatch")
                    for series, numbers in zip(graph_xml.findall(".//{*}ser"),vals,strict=True):
                        f = series.findtext(".//{*}val//{*}f")
                        col = re.search(r"!\$([A-Z]+)\$2",f)[1]
                        need([source[col+str(j)] for j in range(2,2+len(numbers))] == numbers,
                             "Workbook disagrees with chart")
        reached = set(range(1, N+1))
        for _ in ids:
            reached |= set().union(*(edges[i] for i in reached))
        need(reached == set(range(1,39)), "Unreachable hidden slides")
        need(equations == 11 and graph_count == 12, "Missing math or charts")
        print("PowerPoint show, 11 equations, 12 tables and 12 charts verified. No notes.")


def package(path, inventory_names):
    """Create a self-contained source ZIP from the verified tree including dotfiles."""
    need(not path.exists() and not path.resolve().is_relative_to(ROOT), "Use a new path outside the checkout")
    path.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(path, "x", compression=ZIP_DEFLATED, compresslevel=6) as z:
        for name in sorted(inventory_names):
            z.write(ROOT / name, "ThermalAgent/" + name)
    with ZipFile(path) as z:
        need(z.testzip() is None and len(z.namelist()) == len(inventory_names), "Damaged ZIP")
        for name in inventory_names:
            need(z.read("ThermalAgent/"+name) == (ROOT / name).read_bytes(), "Archive mismatch: "+name)
    print("Verified archive:", path.name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--zip", type=Path, help="Also build the source package at this new path")
    args = parser.parse_args()
    names = inventory()
    check_materials()
    if args.zip:
        package(args.zip, names)
