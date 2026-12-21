"""
Studify Backend – Materials Upload, OCR & Auto-Generation Pipeline

Provides:
- Cloudflare R2 (S3-compatible) presigned PUT/GET URL generation (with safe
  local-storage fallback when R2 environment variables are not configured)
- Document text extraction via PyMuPDF (fitz), python-pptx, and Tesseract OCR
  for scanned PDFs or images (graceful optional imports)
- Rule-based flashcard & multiple-choice quiz generator (pluggable LLM hook)
- In-process background job queue updating SQLite `material_jobs` and
  `material_drafts` tables for the review workflow
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import os
import re
import sqlite3
from typing import Any, Callable, Dict, List, Optional, Tuple
import uuid

from backend.backend_configuration_defaults import BASE_DIR, DB_PATH

# Local fallback storage directory when Cloudflare R2 is not configured
LOCAL_UPLOAD_DIR = os.path.join(BASE_DIR, "uploads")
os.makedirs(LOCAL_UPLOAD_DIR, exist_ok=True)

ALLOWED_EXTENSIONS = {".pdf", ".pptx", ".ppt", ".txt", ".md", ".png", ".jpg", ".jpeg"}

# Background worker pool for OCR + generation jobs
_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="studify-ocr")


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


# ---------------------------------------------------------------------------
# Cloudflare R2 Presigned URLs (with Local Fallback)
# ---------------------------------------------------------------------------
def is_r2_configured() -> bool:
    """Return True when Cloudflare R2 credentials & bucket are set in env."""
    return bool(
        os.environ.get("R2_ACCOUNT_ID")
        and os.environ.get("R2_ACCESS_KEY_ID")
        and os.environ.get("R2_SECRET_ACCESS_KEY")
        and os.environ.get("R2_BUCKET")
    )


def build_storage_key(user_id: int, filename: str) -> str:
    """Create a collision-safe object key scoped to the user."""
    safe_name = re.sub(r"[^A-Za-z0-9._-]+", "_", os.path.basename(filename or "file"))
    return f"users/{user_id}/{uuid.uuid4().hex}_{safe_name}"


def create_presigned_upload(
    storage_key: str,
    content_type: str = "application/octet-stream",
    expires_in: int = 900,
) -> Dict[str, Any]:
    """
    Generate a Cloudflare R2 presigned PUT URL via boto3 when configured.
    Otherwise returns `mode: 'local'` so the frontend can upload directly to
    `/api/materials/<id>/upload-local`.
    """
    if not is_r2_configured():
        return {"mode": "local", "uploadUrl": None, "storageKey": storage_key, "expiresIn": expires_in}

    try:
        import boto3

        account_id = os.environ["R2_ACCOUNT_ID"]
        endpoint_url = f"https://{account_id}.r2.cloudflarestorage.com"
        s3 = boto3.client(
            "s3",
            endpoint_url=endpoint_url,
            aws_access_key_id=os.environ["R2_ACCESS_KEY_ID"],
            aws_secret_access_key=os.environ["R2_SECRET_ACCESS_KEY"],
            region_name="auto",
        )
        url = s3.generate_presigned_url(
            ClientMethod="put_object",
            Params={
                "Bucket": os.environ["R2_BUCKET"],
                "Key": storage_key,
                "ContentType": content_type,
            },
            ExpiresIn=expires_in,
        )
        return {
            "mode": "r2",
            "uploadUrl": url,
            "storageKey": storage_key,
            "expiresIn": expires_in,
        }
    except Exception as exc:
        print("R2 presign fallback to local:", exc)
        return {"mode": "local", "uploadUrl": None, "storageKey": storage_key, "expiresIn": expires_in}


def download_r2_to_temp(storage_key: str) -> str:
    """Download an object from R2 into LOCAL_UPLOAD_DIR for processing."""
    import boto3

    account_id = os.environ["R2_ACCOUNT_ID"]
    s3 = boto3.client(
        "s3",
        endpoint_url=f"https://{account_id}.r2.cloudflarestorage.com",
        aws_access_key_id=os.environ["R2_ACCESS_KEY_ID"],
        aws_secret_access_key=os.environ["R2_SECRET_ACCESS_KEY"],
        region_name="auto",
    )
    local_path = os.path.join(LOCAL_UPLOAD_DIR, os.path.basename(storage_key))
    s3.download_file(os.environ["R2_BUCKET"], storage_key, local_path)
    return local_path


# ---------------------------------------------------------------------------
# Text Extraction & OCR Pipeline (PyMuPDF / python-pptx / Tesseract)
# ---------------------------------------------------------------------------
def _extract_pdf_text(file_path: str) -> Tuple[str, bool]:
    """Extract text from PDF using PyMuPDF; run Tesseract OCR if scanned."""
    import fitz  # PyMuPDF

    doc = fitz.open(file_path)
    chunks: List[str] = []
    used_ocr = False

    try:
        for page in doc:
            text = (page.get_text("text") or "").strip()
            if len(text) >= 20:
                chunks.append(text)
            else:
                # Likely a scanned page: attempt OCR via Tesseract if installed
                try:
                    import io
                    from PIL import Image
                    import pytesseract

                    pix = page.get_pixmap(dpi=200)
                    img = Image.open(io.BytesIO(pix.tobytes("png")))
                    ocr_text = (pytesseract.image_to_string(img) or "").strip()
                    if ocr_text:
                        chunks.append(ocr_text)
                        used_ocr = True
                except Exception:
                    # Tesseract not installed; keep empty text gracefully
                    pass
    finally:
        doc.close()

    return "\n\n".join(chunks), used_ocr


def _extract_pptx_text(file_path: str) -> str:
    """Extract text from slide shapes and notes using python-pptx."""
    from pptx import Presentation

    prs = Presentation(file_path)
    slides_text: List[str] = []
    for slide in prs.slides:
        parts = []
        for shape in slide.shapes:
            if hasattr(shape, "text") and shape.text:
                parts.append(shape.text.strip())
        if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
            note = slide.notes_slide.notes_text_frame.text.strip()
            if note:
                parts.append(note)
        if parts:
            slides_text.append("\n".join(parts))
    return "\n\n".join(slides_text)


def _extract_image_ocr(file_path: str) -> str:
    """Extract text from an image using Tesseract OCR."""
    from PIL import Image
    import pytesseract

    with Image.open(file_path) as img:
        return (pytesseract.image_to_string(img) or "").strip()


def extract_text_from_file(file_path: str) -> Dict[str, Any]:
    """
    Dispatch text extraction based on file extension.
    Returns `{text, engine, usedOcr}`.
    """
    ext = os.path.splitext(file_path)[1].lower()
    if ext in (".txt", ".md"):
        with open(file_path, "r", encoding="utf-8", errors="replace") as fh:
            return {"text": fh.read(), "engine": "plaintext", "usedOcr": False}

    if ext == ".pdf":
        try:
            text, used_ocr = _extract_pdf_text(file_path)
            return {
                "text": text,
                "engine": "pymupdf+tesseract" if used_ocr else "pymupdf",
                "usedOcr": used_ocr,
            }
        except ImportError:
            return {"text": "", "engine": "pymupdf-missing", "usedOcr": False}

    if ext in (".pptx", ".ppt"):
        try:
            return {"text": _extract_pptx_text(file_path), "engine": "python-pptx", "usedOcr": False}
        except ImportError:
            return {"text": "", "engine": "python-pptx-missing", "usedOcr": False}

    if ext in (".png", ".jpg", ".jpeg"):
        try:
            return {"text": _extract_image_ocr(file_path), "engine": "tesseract", "usedOcr": True}
        except ImportError:
            return {"text": "", "engine": "tesseract-missing", "usedOcr": False}

    return {"text": "", "engine": "unsupported", "usedOcr": False}


# ---------------------------------------------------------------------------
# Rule-Based Generation (with optional pluggable LLM generator)
# ---------------------------------------------------------------------------
def extract_term_definitions(text: str, max_items: int = 12) -> List[Tuple[str, str]]:
    """
    Parse clean `Term: Definition` or `Term - Definition` pairs from notes,
    falling back to key sentences when no explicit delimiters exist.
    """
    pairs: List[Tuple[str, str]] = []
    seen = set()

    for raw_line in (text or "").splitlines():
        line = re.sub(r"^\s*[-*•\d.)]+\s*", "", raw_line).strip()
        if len(line) < 10:
            continue
        match = re.match(r"^([A-Za-z0-9][^:–—-]{1,60}?)\s*(?::|–|—|\s-\s)\s+(.{8,240})$", line)
        if match:
            term = match.group(1).strip()
            defn = match.group(2).strip().rstrip(".")
            key = term.lower()
            if key not in seen:
                seen.add(key)
                pairs.append((term, defn))
        if len(pairs) >= max_items:
            return pairs

    # Fallback: turn informative sentences into cloze-style study pairs
    if not pairs:
        sentences = re.split(r"(?<=[.!?])\s+", (text or "").strip())
        for sent in sentences:
            s = sent.strip()
            if 25 <= len(s) <= 220 and " is " in s:
                left, right = s.split(" is ", 1)
                term = left.strip()[:60]
                defn = right.strip().rstrip(".")
                if term and defn and term.lower() not in seen:
                    seen.add(term.lower())
                    pairs.append((term, defn))
            if len(pairs) >= max_items:
                break

    return pairs


def generate_flashcards(text: str, max_cards: int = 12) -> List[Dict[str, str]]:
    """Generate draft flashcards from extracted text."""
    pairs = extract_term_definitions(text, max_items=max_cards)
    return [
        {
            "front": term,
            "back": defn,
            "hint": f"Starts with '{defn[:1]}…'" if defn else "",
            "tags": "auto-generated",
        }
        for term, defn in pairs
    ]


def generate_quiz_questions(text: str, max_questions: int = 10) -> List[Dict[str, Any]]:
    """Generate draft multiple-choice questions from extracted text."""
    pairs = extract_term_definitions(text, max_items=max_questions)
    if not pairs:
        return []

    all_terms = [p[0] for p in pairs]
    questions: List[Dict[str, Any]] = []

    for idx, (term, defn) in enumerate(pairs):
        distractors = [t for t in all_terms if t != term][:3]
        # Pad distractors if the source notes had fewer than 4 terms
        pad_idx = 1
        while len(distractors) < 3:
            distractors.append(f"Concept {pad_idx}")
            pad_idx += 1

        options = [term] + distractors[:3]
        # Deterministic rotation so the correct answer is not always option A
        shift = idx % len(options)
        rotated = options[shift:] + options[:shift]
        correct_index = rotated.index(term)

        questions.append(
            {
                "type": "mc",
                "prompt": f"Which term best matches this description: \"{defn}\"?",
                "options": rotated,
                "correctIndex": correct_index,
                "explanation": f"{term}: {defn}",
            }
        )
    return questions


def generate_drafts(
    text: str,
    target_kind: str = "deck",
    max_items: int = 10,
    llm_hook: Optional[Callable[[str, str], List[Dict[str, Any]]]] = None,
) -> List[Dict[str, Any]]:
    """
    Generate draft flashcards or quiz questions.
    Uses `llm_hook(text, target_kind)` if provided, otherwise rule-based NLP.
    """
    if llm_hook is not None:
        return llm_hook(text, target_kind)
    if target_kind == "quiz":
        return generate_quiz_questions(text, max_questions=max_items)
    return generate_flashcards(text, max_cards=max_items)


# ---------------------------------------------------------------------------
# Background Job Execution
# ---------------------------------------------------------------------------
def _update_job(conn: sqlite3.Connection, job_id: int, status: str, progress: int, message: str = "") -> None:
    conn.execute(
        """
        UPDATE material_jobs
        SET status = ?, progress = ?, message = ?, updated_at = datetime('now')
        WHERE id = ?
        """,
        (status, progress, message, job_id),
    )
    conn.commit()


def _run_processing_job(
    job_id: int,
    material_id: int,
    user_id: int,
    target_kind: str,
    max_items: int,
) -> None:
    """Worker task executed in ThreadPoolExecutor."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        mat = conn.execute(
            "SELECT * FROM materials WHERE id = ? AND user_id = ?",
            (material_id, user_id),
        ).fetchone()
        if mat is None:
            _update_job(conn, job_id, "failed", 100, "Material not found.")
            return

        _update_job(conn, job_id, "extracting", 25, "Extracting text & running OCR…")
        storage_mode = mat["storage_mode"]
        file_path = (
            download_r2_to_temp(mat["storage_key"])
            if storage_mode == "r2" and is_r2_configured()
            else os.path.join(LOCAL_UPLOAD_DIR, os.path.basename(mat["storage_key"]))
        )

        if not os.path.exists(file_path):
            _update_job(conn, job_id, "failed", 100, "Uploaded file not found on storage.")
            return

        extracted = extract_text_from_file(file_path)
        text = extracted["text"]

        conn.execute(
            "UPDATE materials SET extracted_text = ?, ocr_engine = ?, status = 'processing' WHERE id = ?",
            (text[:50000], extracted["engine"], material_id),
        )
        conn.commit()

        _update_job(conn, job_id, "generating", 65, f"Generating {target_kind} drafts…")
        drafts = generate_drafts(text, target_kind=target_kind, max_items=max_items)

        # Save draft for user review before publishing to live decks
        conn.execute("DELETE FROM material_drafts WHERE material_id = ?", (material_id,))
        conn.execute(
            """
            INSERT INTO material_drafts (material_id, user_id, target_kind, items_json, status)
            VALUES (?, ?, ?, ?, 'pending_review')
            """,
            (material_id, user_id, target_kind, json.dumps(drafts)),
        )
        conn.execute(
            "UPDATE materials SET status = 'ready_for_review' WHERE id = ?",
            (material_id,),
        )
        _update_job(
            conn,
            job_id,
            "ready_for_review",
            100,
            f"Generated {len(drafts)} draft item(s) via {extracted['engine']}.",
        )
    except Exception as exc:
        conn.rollback()
        _update_job(conn, job_id, "failed", 100, str(exc))
    finally:
        conn.close()


def enqueue_material_job(
    job_id: int,
    material_id: int,
    user_id: int,
    target_kind: str = "deck",
    max_items: int = 10,
) -> None:
    """Submit a material OCR + auto-generation job to the background queue."""
    _executor.submit(_run_processing_job, job_id, material_id, user_id, target_kind, max_items)