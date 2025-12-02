"""
Conversion helpers for PDF/DOCX documents used throughout the app.
"""

from __future__ import annotations

from pathlib import Path

import fitz  # PyMuPDF
from docx import Document

from utils.ocr import extract_text_from_image


def extract_text_from_pdf(file_path: str | Path) -> str:
    """
    Extract raw text (plus OCR snippets for embedded images) from a PDF.
    """
    doc = fitz.open(str(file_path))
    text = ""
    for page_num, page in enumerate(doc):
        text += f"\n--- Page {page_num + 1} ---\n"
        text += page.get_text()
        for img_index, img in enumerate(page.get_images(full=True)):
            xref = img[0]
            base_image = doc.extract_image(xref)
            image_bytes = base_image["image"]
            ocr_text = extract_text_from_image(image_bytes)
            text += f"\n[Image {img_index + 1} OCR]:\n{ocr_text}\n"
    return text


def extract_pdf_as_markdown(file_path: str | Path) -> str:
    """
    Convert a PDF into markdown, preserving page markers and image OCR blobs.
    """
    doc = fitz.open(str(file_path))
    markdown = ""

    for page_num, page in enumerate(doc):
        markdown += f"\n## Page {page_num + 1}\n"
        markdown += page.get_text("text") + "\n"

        for img_index, img in enumerate(page.get_images(full=True)):
            xref = img[0]
            base_image = doc.extract_image(xref)
            image_bytes = base_image["image"]
            ext = base_image["ext"]

            ocr_text = extract_text_from_image(image_bytes)
            markdown += f"\n**Image {img_index + 1} OCR:**\n```\n{ocr_text.strip()}\n```\n"
            markdown += f"![Image {img_index + 1}](page{page_num + 1}_img{img_index + 1}.{ext})\n"

    return markdown


def extract_docx_as_markdown(file_path: str | Path) -> str:
    """
    Convert a DOCX document into markdown with inline OCR for embedded images.
    """
    doc = Document(str(file_path))
    markdown = ""
    image_count = 0

    for para in doc.paragraphs:
        text = para.text.strip()
        if text:
            markdown += f"{text}\n\n"

    for rel in doc.part._rels.values():
        if "image" in rel.target_ref:
            image_count += 1
            image_data = rel.target_part.blob
            ocr_text = extract_text_from_image(image_data)
            markdown += f"\n**Image {image_count} OCR:**\n```\n{ocr_text.strip()}\n```\n"
            markdown += f"![Image {image_count}](image{image_count}.{rel.target_ref.split('.')[-1]})\n"

    return markdown
