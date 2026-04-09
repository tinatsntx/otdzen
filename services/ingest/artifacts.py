from __future__ import annotations

import hashlib
import os
import re
import uuid
from base64 import b64encode
from dataclasses import dataclass
from email import policy
from email.parser import BytesParser
from html import unescape
from io import BytesIO

from pypdf import PdfReader


DEFAULT_MAX_ARTIFACT_SIZE_BYTES = 10 * 1024 * 1024
MAX_EXTRACTED_TEXT_LENGTH = 50_000
IMAGE_EXTENSIONS = {"png", "jpg", "jpeg", "webp"}


@dataclass
class PreparedArtifact:
    artifact_id: str
    filename: str
    content_type: str
    size_bytes: int
    sha256: str
    extracted_text: str | None
    blob_bytes: bytes


def artifact_size_limit_bytes() -> int:
    raw_value = os.getenv("OTDZEN_MAX_ARTIFACT_SIZE_BYTES", "").strip()
    if not raw_value:
        return DEFAULT_MAX_ARTIFACT_SIZE_BYTES

    try:
        parsed = int(raw_value)
    except ValueError:
        return DEFAULT_MAX_ARTIFACT_SIZE_BYTES

    return max(parsed, 1)


def build_artifact_id() -> str:
    return f"artifact_{uuid.uuid4().hex}"


def prepare_artifact(
    *,
    filename: str,
    content_type: str | None,
    blob_bytes: bytes,
    enable_image_ocr: bool = False,
) -> PreparedArtifact:
    normalized_filename = filename.strip() or "upload.bin"
    normalized_content_type = (content_type or "application/octet-stream").split(";", 1)[0].strip().lower()
    normalized_content_type = normalized_content_type or "application/octet-stream"

    extracted_text = extract_text_from_artifact(
        filename=normalized_filename,
        content_type=normalized_content_type,
        blob_bytes=blob_bytes,
        enable_image_ocr=enable_image_ocr,
    )

    return PreparedArtifact(
        artifact_id=build_artifact_id(),
        filename=normalized_filename,
        content_type=normalized_content_type,
        size_bytes=len(blob_bytes),
        sha256=hashlib.sha256(blob_bytes).hexdigest(),
        extracted_text=extracted_text,
        blob_bytes=blob_bytes,
    )


def extract_text_from_artifact(
    *,
    filename: str,
    content_type: str,
    blob_bytes: bytes,
    enable_image_ocr: bool = False,
) -> str | None:
    text: str | None = None
    extension = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""

    if content_type == "application/pdf" or extension == "pdf":
        text = _extract_pdf_text(blob_bytes)
    elif content_type in {"message/rfc822", "application/eml"} or extension == "eml":
        text = _extract_email_text(blob_bytes)
    elif content_type in {"text/html", "application/xhtml+xml"} or extension in {"html", "htm"}:
        text = _html_to_text(_decode_text_bytes(blob_bytes))
    elif content_type.startswith("text/") or extension in {"txt", "csv", "md", "log"}:
        text = _decode_text_bytes(blob_bytes)
    elif enable_image_ocr and (content_type.startswith("image/") or extension in IMAGE_EXTENSIONS):
        text = _extract_image_text(blob_bytes, content_type=content_type)
    else:
        text = _decode_text_bytes(blob_bytes, allow_binary_fallback=False)

    if not text:
        return None

    normalized = _normalize_text(text)
    return normalized[:MAX_EXTRACTED_TEXT_LENGTH] if normalized else None


def _extract_pdf_text(blob_bytes: bytes) -> str | None:
    try:
        reader = PdfReader(BytesIO(blob_bytes))
    except Exception:
        return None

    pages: list[str] = []
    for page in reader.pages:
        try:
            page_text = page.extract_text() or ""
        except Exception:
            page_text = ""
        if page_text.strip():
            pages.append(page_text)

    if not pages:
        return None

    return "\n\n".join(pages)


def _extract_email_text(blob_bytes: bytes) -> str | None:
    try:
        message = BytesParser(policy=policy.default).parsebytes(blob_bytes)
    except Exception:
        return None

    parts: list[str] = []
    subject = str(message.get("subject", "")).strip()
    if subject:
        parts.append(f"Subject: {subject}")

    if message.is_multipart():
        for part in message.walk():
            if part.get_content_disposition() == "attachment":
                continue

            content_type = part.get_content_type()
            try:
                payload = part.get_content()
            except Exception:
                payload = None

            if not payload:
                continue

            if content_type == "text/plain":
                parts.append(str(payload))
            elif content_type == "text/html":
                parts.append(_html_to_text(str(payload)))
    else:
        try:
            payload = message.get_content()
        except Exception:
            payload = None

        if isinstance(payload, str):
            if message.get_content_type() == "text/html":
                parts.append(_html_to_text(payload))
            else:
                parts.append(payload)

    cleaned = "\n\n".join(part for part in parts if part and part.strip())
    return cleaned or None


def _decode_text_bytes(blob_bytes: bytes, *, allow_binary_fallback: bool = True) -> str | None:
    for encoding in ("utf-8", "utf-16", "latin-1"):
        try:
            decoded = blob_bytes.decode(encoding)
        except UnicodeDecodeError:
            continue

        if not allow_binary_fallback and _looks_binary(decoded):
            return None

        return decoded

    return None


def image_ocr_model() -> str:
    return os.getenv("OTDZEN_VISION_MODEL", "gpt-5-mini").strip() or "gpt-5-mini"


def image_ocr_available() -> bool:
    return bool(os.getenv("OPENAI_API_KEY", "").strip())


def _extract_image_text(blob_bytes: bytes, *, content_type: str) -> str | None:
    if not image_ocr_available():
        return None

    try:
        from openai import OpenAI
    except Exception:
        return None

    encoded = b64encode(blob_bytes).decode("ascii")
    client = OpenAI(api_key=os.getenv("OPENAI_API_KEY", "").strip())
    response = client.chat.completions.create(
        model=image_ocr_model(),
        messages=[
            {
                "role": "system",
                "content": (
                    "Extract only the readable pricing-relevant text from this vehicle quote or closing document image. "
                    "Preserve line breaks when possible. Do not summarize. If nothing readable is present, reply with UNREADABLE."
                ),
            },
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": "Extract the text from this document image."},
                    {
                        "type": "image_url",
                        "image_url": {
                            "url": f"data:{content_type};base64,{encoded}",
                            "detail": "high",
                        },
                    },
                ],
            },
        ],
    )
    message = response.choices[0].message.content if response.choices else None
    if not message or message.strip().upper() == "UNREADABLE":
        return None
    return message


def _html_to_text(value: str | None) -> str:
    if not value:
        return ""

    without_scripts = re.sub(r"(?is)<(script|style).*?>.*?</\1>", " ", value)
    with_breaks = re.sub(r"(?i)<br\s*/?>", "\n", without_scripts)
    with_paragraphs = re.sub(r"(?i)</(p|div|li|tr|h[1-6])>", "\n", with_breaks)
    without_tags = re.sub(r"(?s)<[^>]+>", " ", with_paragraphs)
    return unescape(without_tags)


def _normalize_text(value: str) -> str:
    normalized = value.replace("\r", "\n")
    normalized = re.sub(r"\n{3,}", "\n\n", normalized)
    normalized = re.sub(r"[ \t]+", " ", normalized)
    return normalized.strip()


def _looks_binary(value: str) -> bool:
    sample = value[:200]
    return "\x00" in sample
