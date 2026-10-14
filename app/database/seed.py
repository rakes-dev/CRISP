"""Seed / reset script — simulated data only (no real or government data).

Creates a default Admin plus one user per role, and a small simulated watchlist with
generated reference images. If the recognition engine is available, embeddings are
computed for the generated faces so identification can be demonstrated end-to-end;
otherwise records are created without embeddings (the rest of CRISP still works).

Run:  python -m app.database.seed          (seed if empty)
      python -m app.database.seed --reset  (drop data and reseed)
"""
from __future__ import annotations

import sys

from app.config import settings
from app.database import db
from app.recognition.engine import engine
from app.recognition.matcher import embedding_to_json
from app.repositories import users as users_repo

DEFAULT_USERS = [
    ("System Administrator", "admin", "admin123", settings.ROLE_ADMIN),
    ("Authority Officer", "authority", "authority123", settings.ROLE_AUTHORITY),
    ("Control Operator", "operator", "operator123", settings.ROLE_OPERATOR),
]

SIMULATED_WATCHLIST = [
    ("Aarav Mehta", "Simulated record — person of interest (training data only)."),
    ("Priya Nair", "Simulated record — flagged for identification testing."),
    ("Rohan Das", "Simulated record — demonstration subject."),
    ("Sana Iqbal", "Simulated record — watchlist QA entry."),
]


def _make_reference_image(name: str, idx: int) -> str | None:
    """Generate a simple synthetic reference portrait so the UI has imagery."""
    try:
        from PIL import Image, ImageDraw
    except Exception:
        return None
    palette = [(58, 90, 120), (96, 64, 110), (120, 84, 52), (52, 110, 90)]
    color = palette[idx % len(palette)]
    img = Image.new("RGB", (240, 300), (22, 33, 46))
    d = ImageDraw.Draw(img)
    d.ellipse((70, 50, 170, 150), fill=color)          # head
    d.rectangle((60, 150, 180, 280), fill=color)       # shoulders
    initials = "".join(p[0] for p in name.split()[:2]).upper()
    d.text((110, 92), initials, fill=(230, 237, 243))
    filename = f"watchlist_seed_{idx}.jpg"
    path = settings.REFERENCE_DIR / filename
    img.save(path, "JPEG")
    return f"reference/{filename}"


def _embedding_for(rel_path: str | None):
    if not rel_path or not engine.is_available():
        return None
    try:
        import cv2

        img = cv2.imread(str(settings.MEDIA_DIR / rel_path.split("/", 1)[1]))
        if img is None:
            return None
        emb = engine.embed_primary_face(img)
        return embedding_to_json(emb) if emb is not None else None
    except Exception:
        return None


def reset() -> None:
    for table in (
        "session_handled_matches", "alerts", "snapshots", "logs",
        "missing_person_records", "observation_watchlist_records",
        "watchlist_records", "monitoring_sessions", "feed_status_log", "users",
    ):
        db.execute(f"DELETE FROM {table}")
    print("Existing data cleared.")


def seed() -> None:
    db.init_db()
    if users_repo.list_users():
        print("Users already present — skipping seed (use --reset to wipe).")
        return

    admin_id = None
    for name, username, password, role in DEFAULT_USERS:
        uid = users_repo.create(name, username, password, role)
        if role == settings.ROLE_ADMIN:
            admin_id = uid
        print(f"  user: {username} / {password}  ({role})")

    authority = users_repo.get_by_username("authority")
    registered_by = authority["user_id"] if authority else admin_id
    for idx, (name, info) in enumerate(SIMULATED_WATCHLIST):
        rel = _make_reference_image(name, idx)
        emb_json = _embedding_for(rel)
        db.execute(
            """INSERT INTO watchlist_records
                   (name, basic_information, reference_image_path, face_embedding, registered_by)
               VALUES (?, ?, ?, ?, ?)""",
            (name, info, rel, emb_json, registered_by),
        )
        print(f"  watchlist: {name}  (embedding: {'yes' if emb_json else 'no'})")

    print("\nSeed complete.")


if __name__ == "__main__":
    db.init_db()
    if "--reset" in sys.argv:
        reset()
    seed()
