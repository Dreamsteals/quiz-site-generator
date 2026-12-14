#!/usr/bin/env python3
"""Extract text, tables, images and page renders from DOCX/PDF sources.

Usage:
  python extract_sources.py file.docx --out extracted
  python extract_sources.py ./sources --out extracted
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
PKG_REL = "{http://schemas.openxmlformats.org/package/2006/relationships}"


def safe_name(name: str) -> str:
    return re.sub(r"[^0-9A-Za-z\u4e00-\u9fff._-]+", "_", name).strip("_") or "file"


def extract_docx(src: Path, out_dir: Path) -> dict:
    images_dir = out_dir / "images"
    images_dir.mkdir(parents=True, exist_ok=True)
    rels: dict[str, str] = {}
    with zipfile.ZipFile(src) as z:
        rel_xml = z.read("word/_rels/document.xml.rels")
        root = ET.fromstring(rel_xml)
        for rel in root.findall(f"{PKG_REL}Relationship"):
            rid = rel.attrib.get("Id")
            target = rel.attrib.get("Target", "")
            if rid and target:
                rels[rid] = target

        for name in z.namelist():
            if name.startswith("word/media/") and not name.endswith("/"):
                data = z.read(name)
                out = images_dir / Path(name).name
                out.write_bytes(data)

        doc_xml = z.read("word/document.xml")
    doc = ET.fromstring(doc_xml)
    body = doc.find(f"{W}body")

    def image_markers(el) -> list[str]:
        markers = []
        for blip in el.iter(f"{A}blip"):
            rid = blip.attrib.get(f"{R}embed") or blip.attrib.get(f"{R}link")
            target = rels.get(rid)
            if target:
                media_name = Path(target).name
                markers.append(f"[IMAGE: images/{media_name}]")
        return markers

    def paragraph_text(p) -> str:
        parts = []
        for node in p.iter():
            if node.tag == f"{W}t":
                parts.append(node.text or "")
            elif node.tag == f"{W}tab":
                parts.append("\t")
            elif node.tag in (f"{W}br", f"{W}cr"):
                parts.append("\n")
        text = "".join(parts).strip()
        imgs = image_markers(p)
        if imgs:
            text = (text + "\n" if text else "") + "\n".join(imgs)
        return text

    lines: list[str] = []
    table_count = 0
    if body is not None:
        for child in body:
            if child.tag == f"{W}p":
                text = paragraph_text(child)
                if text:
                    lines.append(text)
            elif child.tag == f"{W}tbl":
                table_count += 1
                lines.append(f"\n[TABLE {table_count}]")
                for row in child.findall(f"{W}tr"):
                    cells = []
                    for cell in row.findall(f"{W}tc"):
                        cell_parts = []
                        for p in cell.findall(f"{W}p"):
                            t = paragraph_text(p)
                            if t:
                                cell_parts.append(t)
                        cells.append(" / ".join(cell_parts))
                    lines.append(" | ".join(cells))
                lines.append(f"[/TABLE {table_count}]\n")

    text_path = out_dir / "text.txt"
    text_path.write_text("\n".join(lines), encoding="utf-8")
    image_count = len(list(images_dir.iterdir()))
    return {
        "type": "docx",
        "text": str(text_path),
        "images": image_count,
        "tables": table_count,
        "pages": 0,
    }


def extract_pdf(src: Path, out_dir: Path) -> dict:
    try:
        import fitz  # PyMuPDF
    except ImportError as exc:
        raise SystemExit("缺少 PyMuPDF，请先运行：python -m pip install pymupdf") from exc

    pages_dir = out_dir / "pages"
    images_dir = out_dir / "images"
    pages_dir.mkdir(parents=True, exist_ok=True)
    images_dir.mkdir(parents=True, exist_ok=True)

    doc = fitz.open(src)
    lines = []
    image_count = 0
    for page_index, page in enumerate(doc, start=1):
        lines.append(f"\n===== PAGE {page_index} =====")
        lines.append(page.get_text("text"))
        pix = page.get_pixmap(matrix=fitz.Matrix(2, 2), alpha=False)
        pix.save(pages_dir / f"page_{page_index:03d}.png")
        for img_index, img in enumerate(page.get_images(full=True), start=1):
            xref = img[0]
            try:
                extracted = doc.extract_image(xref)
                ext = extracted.get("ext", "png")
                (images_dir / f"p{page_index:03d}_img{img_index:02d}.{ext}").write_bytes(
                    extracted["image"]
                )
                image_count += 1
            except Exception:
                continue

    text_path = out_dir / "text.txt"
    text_path.write_text("\n".join(lines), encoding="utf-8")
    return {
        "type": "pdf",
        "text": str(text_path),
        "images": image_count,
        "tables": 0,
        "pages": doc.page_count,
    }


def process_file(src: Path, out_root: Path) -> dict:
    stem = safe_name(src.stem)
    out_dir = out_root / stem
    out_dir.mkdir(parents=True, exist_ok=True)
    if src.suffix.lower() == ".docx":
        info = extract_docx(src, out_dir)
    elif src.suffix.lower() == ".pdf":
        info = extract_pdf(src, out_dir)
    else:
        raise ValueError(f"暂不支持文件类型：{src.suffix}")
    info["source"] = str(src)
    info["output"] = str(out_dir)
    (out_dir / "manifest.json").write_text(
        json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return info


def main() -> None:
    parser = argparse.ArgumentParser(description="Extract DOCX/PDF quiz sources.")
    parser.add_argument("input", help="文件或目录")
    parser.add_argument("--out", default="extracted", help="输出目录，默认 extracted")
    args = parser.parse_args()

    src = Path(args.input).expanduser().resolve()
    out_root = Path(args.out).expanduser().resolve()
    out_root.mkdir(parents=True, exist_ok=True)

    if src.is_file():
        files = [src]
    else:
        files = [p for p in src.rglob("*") if p.is_file() and p.suffix.lower() in {".docx", ".pdf"}]

    if not files:
        raise SystemExit("没有找到 .docx 或 .pdf 文件")

    for f in files:
        info = process_file(f, out_root)
        print(json.dumps(info, ensure_ascii=False))


if __name__ == "__main__":
    main()
