"""
OCR utilities that combine fast Tesseract extraction with optional LLM captions.
"""

from __future__ import annotations

import base64
import io
import logging
import os
import platform
from functools import lru_cache
from typing import Any
import shutil
import subprocess

import pytesseract
from PIL import Image
from openai import OpenAI

LOGGER = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def configure_tesseract_path() -> None:
    """
    Ensure pytesseract points to a valid executable exactly once per process.
    """
    system = platform.system()
    if system == "Windows":
        possible = [
            r"C:\Program Files\Tesseract-OCR\tesseract.exe",
            r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
        ]
        for path in possible:
            if os.path.isfile(path):
                pytesseract.pytesseract.tesseract_cmd = path
                break
        else:
            raise FileNotFoundError("Tesseract not found in default Windows paths.")
    else:
        path = shutil.which("tesseract")
        if not path:
            raise FileNotFoundError("Tesseract executable not found. Install it or set TESSERACT_CMD.")
        pytesseract.pytesseract.tesseract_cmd = path

    try:
        result = subprocess.run(
            [pytesseract.pytesseract.tesseract_cmd, "--version"],
            capture_output=True,
            text=True,
            check=True,
        )
        first_line = result.stdout.splitlines()[0] if result.stdout else ""
        LOGGER.info("✔️ Tesseract detected: %s", first_line or pytesseract.pytesseract.tesseract_cmd)
    except (subprocess.CalledProcessError, FileNotFoundError) as exc:
        raise RuntimeError(
            f"Error verifying Tesseract at '{pytesseract.pytesseract.tesseract_cmd}': {exc}"
        ) from exc


def _describe_with_llm(image) -> str:
    """
    Ask the OpenAI vision-capable model for a short description of the image.
    """
    buffered = io.BytesIO()
    image.save(buffered, format="JPEG")
    b64 = base64.b64encode(buffered.getvalue()).decode()
    data_uri = f"data:image/jpeg;base64,{b64}"

    client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))
    response = client.chat.completions.create(
        model="gpt-4.1-mini",
        messages=[
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": "What's in this image?"},
                    {"type": "image_url", "image_url": {"url": data_uri}},
                ],
            }
        ],
        max_tokens=300,
    )

    return response.choices[0].message.content.strip()


def extract_text_from_image(image_path_or_bytes: Any, describe: bool = True) -> str:
    """
    Perform OCR on the provided image bytes/path and optionally add an LLM caption.
    """
    try:
        configure_tesseract_path()
    except (RuntimeError, FileNotFoundError) as exc:
        LOGGER.warning("Skipping OCR (Tesseract unavailable): %s", exc)
        return ""

    if isinstance(image_path_or_bytes, bytes):
        image = Image.open(io.BytesIO(image_path_or_bytes))
    else:
        image = Image.open(image_path_or_bytes)

    ocr_text = pytesseract.image_to_string(image).strip()
    if not describe:
        return ocr_text

    image_description = _describe_with_llm(image)
    return f"{ocr_text}\n\n**Image Description:**\n{image_description}"