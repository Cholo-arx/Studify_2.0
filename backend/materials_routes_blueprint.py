"""
Studify Backend – Materials, Presigned Uploads, Jobs & Review Blueprint

Exposes REST endpoints under /api/materials for:
- Issuing Cloudflare R2 presigned PUT URLs (or local dev fallback)
- Local file upload fallback endpoint
- Triggering background OCR / auto-generation jobs
- Polling job status & progress
- Reviewing, editing, and publishing generated drafts into live Decks
"""

import json
import os
from flask import Blueprint, g, jsonify, request

from backend.authentication_utilities import auth_required
from backend.database_connection_schema import get_db
from backend.materials_pipeline import (
    ALLOWED_EXTENSIONS,
    LOCAL_UPLOAD_DIR,
    build_storage_key,
    create_presigned_upload,
    enqueue_material_job,
)

materials_bp = Blueprint("materials", __name__, url_prefix="/api/materials")


@materials_bp.get("")
@auth_required
def list_materials():
    """List all uploaded materials for the authenticated user with latest job status."""
    rows = (
        get_db()
        .execute(
            """
            SELECT m.*,
                   (SELECT j.status FROM material_jobs j WHERE j.material_id = m.id ORDER BY j.id DESC LIMIT 1) AS job_status,
                   (SELECT j.progress FROM material_jobs j WHERE j.material_id = m.id ORDER BY j.id DESC LIMIT 1) AS job_progress,
                   (SELECT j.message FROM material_jobs j WHERE j.material_id = m.id ORDER BY j.id DESC LIMIT 1) AS job_message
            FROM materials m
            WHERE m.user_id = ?
            ORDER BY m.id DESC
            """,
            (g.user["id"],),
        )
        .fetchall()
    )
    return jsonify({"materials": [dict(r) for r in rows]})


@materials_bp.post("/presign")
@auth_required
def presign_upload():
    """
    Create a material record and issue a Cloudflare R2 presigned PUT URL
    (or fall back to local upload mode if R2 is not configured).
    """
    db = get_db()
    try:
        body = request.get_json(silent=True) or {}
        filename = (body.get("filename") or "").strip()
        if not filename:
            return jsonify({"error": "filename is required."}), 400

        ext = os.path.splitext(filename)[1].lower()
        if ext not in ALLOWED_EXTENSIONS:
            return jsonify({"error": f"Unsupported file type: {ext}"}), 400

        content_type = (body.get("contentType") or "application/octet-stream").strip()
        course_name = (body.get("courseName") or "").strip()
        size_bytes = max(0, int(body.get("sizeBytes") or 0))
        storage_key = build_storage_key(g.user["id"], filename)
        presign = create_presigned_upload(storage_key, content_type=content_type)

        cur = db.execute(
            """
            INSERT INTO materials (
                user_id, course_name, filename, content_type, size_bytes,
                storage_mode, storage_key, status
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, 'awaiting_upload')
            """,
            (
                g.user["id"],
                course_name,
                filename,
                content_type,
                size_bytes,
                presign["mode"],
                storage_key,
            ),
        )
        db.commit()
        material_id = cur.lastrowid

        upload_url = (
            presign["uploadUrl"]
            if presign["mode"] == "r2"
            else f"/api/materials/{material_id}/upload-local"
        )
        return jsonify(
            {
                "materialId": material_id,
                "mode": presign["mode"],
                "uploadUrl": upload_url,
                "storageKey": storage_key,
                "expiresIn": presign["expiresIn"],
            }
        ), 201
    except Exception as exc:
        db.rollback()
        print("Presign upload error:", exc)
        return jsonify({"error": "Failed to create presigned upload URL."}), 500


@materials_bp.post("/<int:material_id>/upload-local")
@auth_required
def upload_local(material_id: int):
    """Local-storage fallback endpoint accepting multipart/form-data file upload."""
    db = get_db()
    try:
        mat = db.execute(
            "SELECT * FROM materials WHERE id = ? AND user_id = ?",
            (material_id, g.user["id"]),
        ).fetchone()
        if mat is None:
            return jsonify({"error": "Material not found."}), 404

        file = request.files.get("file")
        if file is None:
            return jsonify({"error": "No file field provided."}), 400

        dest = os.path.join(LOCAL_UPLOAD_DIR, os.path.basename(mat["storage_key"]))
        file.save(dest)
        size_bytes = os.path.getsize(dest)

        db.execute(
            "UPDATE materials SET size_bytes = ?, status = 'uploaded' WHERE id = ?",
            (size_bytes, material_id),
        )
        db.commit()
        return jsonify({"ok": True, "materialId": material_id, "sizeBytes": size_bytes})
    except Exception as exc:
        db.rollback()
        print("Local upload error:", exc)
        return jsonify({"error": "Failed to save uploaded file."}), 500


@materials_bp.post("/<int:material_id>/process")
@auth_required
def start_processing(material_id: int):
    """Enqueue a background OCR & quiz/flashcard generation job."""
    db = get_db()
    try:
        mat = db.execute(
            "SELECT * FROM materials WHERE id = ? AND user_id = ?",
            (material_id, g.user["id"]),
        ).fetchone()
        if mat is None:
            return jsonify({"error": "Material not found."}), 404

        body = request.get_json(silent=True) or {}
        target_kind = body.get("kind") if body.get("kind") in ("quiz", "deck") else "deck"
        max_items = max(1, min(30, int(body.get("maxItems") or 10)))

        cur = db.execute(
            """
            INSERT INTO material_jobs (material_id, user_id, target_kind, status, progress, message)
            VALUES (?, ?, ?, 'queued', 5, 'Job queued…')
            """,
            (material_id, g.user["id"], target_kind),
        )
        job_id = cur.lastrowid
        db.execute("UPDATE materials SET status = 'queued' WHERE id = ?", (material_id,))
        db.commit()

        enqueue_material_job(job_id, material_id, g.user["id"], target_kind, max_items)
        return jsonify(
            {
                "jobId": job_id,
                "materialId": material_id,
                "status": "queued",
                "targetKind": target_kind,
            }
        ), 202
    except Exception as exc:
        db.rollback()
        print("Start processing error:", exc)
        return jsonify({"error": "Failed to enqueue processing job."}), 500


@materials_bp.get("/<int:material_id>/status")
@auth_required
def get_processing_status(material_id: int):
    """Poll the latest job status and progress for a material."""
    db = get_db()
    mat = db.execute(
        "SELECT id, filename, status, ocr_engine FROM materials WHERE id = ? AND user_id = ?",
        (material_id, g.user["id"]),
    ).fetchone()
    if mat is None:
        return jsonify({"error": "Material not found."}), 404

    job = db.execute(
        """
        SELECT id, target_kind, status, progress, message, updated_at
        FROM material_jobs
        WHERE material_id = ? AND user_id = ?
        ORDER BY id DESC LIMIT 1
        """,
        (material_id, g.user["id"]),
    ).fetchone()
    return jsonify({"material": dict(mat), "job": dict(job) if job else None})


@materials_bp.get("/<int:material_id>/review")
@auth_required
def get_draft_review(material_id: int):
    """Return generated draft items awaiting user review & editing."""
    row = (
        get_db()
        .execute(
            """
            SELECT * FROM material_drafts
            WHERE material_id = ? AND user_id = ?
            ORDER BY id DESC LIMIT 1
            """,
            (material_id, g.user["id"]),
        )
        .fetchone()
    )
    if row is None:
        return jsonify({"error": "No generated draft found for this material."}), 404
    return jsonify(
        {
            "draftId": row["id"],
            "materialId": material_id,
            "targetKind": row["target_kind"],
            "status": row["status"],
            "items": json.loads(row["items_json"] or "[]"),
        }
    )


@materials_bp.post("/<int:material_id>/publish")
@auth_required
def publish_draft_to_deck(material_id: int):
    """Approve (optionally edited) draft items and publish them into a live Deck."""
    db = get_db()
    try:
        draft = db.execute(
            """
            SELECT * FROM material_drafts
            WHERE material_id = ? AND user_id = ?
            ORDER BY id DESC LIMIT 1
            """,
            (material_id, g.user["id"]),
        ).fetchone()
        if draft is None:
            return jsonify({"error": "No draft available to publish."}), 404

        body = request.get_json(silent=True) or {}
        kind = body.get("kind") or draft["target_kind"]
        if kind not in ("quiz", "deck"):
            return jsonify({"error": "Invalid deck kind."}), 400

        items = body.get("items")
        if not isinstance(items, list):
            items = json.loads(draft["items_json"] or "[]")

        title = (body.get("title") or f"Auto-Generated {kind.title()}").strip()
        cur = db.execute(
            """
            INSERT INTO decks (user_id, kind, title, description, visibility, difficulty)
            VALUES (?, ?, ?, 'Published from reviewed upload', 'private', 1)
            """,
            (g.user["id"], kind, title),
        )
        deck_id = cur.lastrowid

        if kind == "quiz":
            for pos, q in enumerate(items):
                db.execute(
                    """
                    INSERT INTO questions (
                        deck_id, q_type, prompt, options_json, correct_index, answer_text, explanation, position
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        deck_id,
                        q.get("type") or "mc",
                        (q.get("prompt") or "").strip(),
                        json.dumps(q.get("options") or []),
                        int(q.get("correctIndex", -1)),
                        (q.get("answerText") or "").strip(),
                        (q.get("explanation") or "").strip(),
                        pos,
                    ),
                )
        else:
            for c in items:
                db.execute(
                    "INSERT INTO flashcards (deck_id, front, back, hint, tags) VALUES (?, ?, ?, ?, ?)",
                    (
                        deck_id,
                        (c.get("front") or "").strip(),
                        (c.get("back") or "").strip(),
                        (c.get("hint") or "").strip(),
                        (c.get("tags") or "auto-generated").strip(),
                    ),
                )

        db.execute("UPDATE material_drafts SET status = 'published' WHERE id = ?", (draft["id"],))
        db.execute("UPDATE materials SET status = 'published' WHERE id = ?", (material_id,))
        db.commit()
        return jsonify({"ok": True, "deckId": deck_id, "kind": kind, "title": title, "itemCount": len(items)}), 201
    except Exception as exc:
        db.rollback()
        print("Publish draft error:", exc)
        return jsonify({"error": "Failed to publish draft deck."}), 500


@materials_bp.patch("/<int:material_id>")
@auth_required
def update_material(material_id: int):
    """Toggle sharing visibility or update course name on a material."""
    db = get_db()
    try:
        body = request.get_json(silent=True) or {}
        is_shared = None if "isShared" not in body else (1 if body["isShared"] else 0)
        db.execute(
            """
            UPDATE materials SET
                is_shared = COALESCE(?, is_shared),
                course_name = COALESCE(?, course_name)
            WHERE id = ? AND user_id = ?
            """,
            (is_shared, body.get("courseName"), material_id, g.user["id"]),
        )
        db.commit()
        return jsonify({"ok": True})
    except Exception as exc:
        db.rollback()
        print("Update material error:", exc)
        return jsonify({"error": "Failed to update material."}), 500


@materials_bp.delete("/<int:material_id>")
@auth_required
def delete_material(material_id: int):
    """Delete a material record and its local fallback file if present."""
    db = get_db()
    try:
        row = db.execute(
            "SELECT storage_mode, storage_key FROM materials WHERE id = ? AND user_id = ?",
            (material_id, g.user["id"]),
        ).fetchone()
        if row is not None and row["storage_mode"] == "local":
            local_path = os.path.join(LOCAL_UPLOAD_DIR, os.path.basename(row["storage_key"]))
            if os.path.exists(local_path):
                try:
                    os.remove(local_path)
                except OSError:
                    pass
        db.execute("DELETE FROM materials WHERE id = ? AND user_id = ?", (material_id, g.user["id"]))
        db.commit()
        return jsonify({"ok": True})
    except Exception as exc:
        db.rollback()
        print("Delete material error:", exc)
        return jsonify({"error": "Failed to delete material."}), 500