"""Combine the public slide PDF and paper, adding two-way reading links."""
from __future__ import annotations

import argparse
from io import BytesIO
from pathlib import Path

from pypdf import PdfReader, PdfWriter
from pypdf.annotations import Link
from pypdf.generic import NameObject, TextStringObject

ROOT = Path(__file__).resolve().parents[1]
# Page numbers in the two source documents, starting at one.
SLIDE_TO_PAPER = (1, 1, 8, 1, 5, 10, 8, 8, 14, 12, 14, 14, 15, 15, 15)
PAPER_TO_SLIDE = (2, 5, 5, 5, 5, 6, 6, 8, 6, 6, 6, 10, 10, 11, 14)
DETAILS = ((5, 7), (9, 13), (13, 14))


def compile_book(paper_path):
    deck = PdfReader(ROOT / "docs/slides.pdf", strict=True)
    paper = PdfReader(paper_path, strict=True)
    split = len(deck.pages)
    if split != len(SLIDE_TO_PAPER) or len(paper.pages) != len(PAPER_TO_SLIDE):
        raise ValueError("Update the reading map for the new page counts.")
    for pages, width, height in ((deck.pages, 960, 540), (paper.pages, 595, 842)):
        if any(abs(p.mediabox.width - width) > 1 or abs(p.mediabox.height - height) > 1
               or p.rotation != 0 for p in pages):
            raise ValueError("The link rectangles require landscape slides and portrait A4 pages.")

    book = PdfWriter()
    book.append(deck, outline_item="课堂汇报 · 15 页", import_outline=False)
    book.append(paper, outline_item="课程论文 · 15 页", import_outline=True)
    book.add_metadata({"/Author": "徐楷沅 2352163",
                       "/Title": "温度图误差核验与多类优化问题的反例搜索",
                       "/Subject": "人工智能与数学 · 课堂汇报与课程论文"})
    book.page_mode = "/UseOutlines"

    def link(source, area, target, caption):
        annotation = Link(rect=area, target_page_index=target)
        annotation[NameObject("/Contents")] = TextStringObject(caption)
        book.add_annotation(page_number=source, annotation=annotation)

    for i, p in enumerate(SLIDE_TO_PAPER):
        area = (90, 265, 884, 325) if i == 0 else (777, 485, 922, 535)
        link(i, area, split + p - 1, f"阅读课程论文第 {p} 页")
    for i, s in enumerate(PAPER_TO_SLIDE):
        link(split + i, (30, 13, 565, 57), s - 1, f"返回课堂汇报第 {s} 页")
    for s, p in DETAILS:
        link(s - 1, (34, 482, 195, 534), split + p - 1, f"阅读课程论文第 {p} 页")
    stream = BytesIO()
    book.write(stream)
    stream.seek(0)
    combined = PdfReader(stream, strict=True)
    if set(combined.named_destinations) != set(paper.named_destinations):
        raise ValueError("Lost a paper cross-reference")
    for page, original in zip(combined.pages, [*deck.pages, *paper.pages], strict=True):
        if (page.get_contents().get_data() != original.get_contents().get_data()
                or page.mediabox != original.mediabox):
            raise ValueError("Page content mismatch")
    return stream.getvalue()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="Path of a new PDF file")
    parser.add_argument("--paper", type=Path, default=ROOT / "paper/paper.pdf",
                        help="A compiled 15-page paper with the same page mapping")
    args = parser.parse_args()
    if args.output.suffix.lower() != ".pdf":
        parser.error("Use a new filename ending in .pdf")
    data = compile_book(args.paper)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("xb") as handle:
        handle.write(data)
    print("Built 30 pages with 33 reading links:", args.output)
