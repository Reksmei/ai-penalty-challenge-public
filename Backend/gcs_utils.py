# Copyright 2026 Reksmei Arkadiusz-Davidavic
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Google Cloud Storage upload helpers for dual-angle videos, audio, player cards, and HTML reports."""

import os
import time
from uuid import uuid4

from dotenv import load_dotenv
from google.cloud import storage

from firestore_utils import db

load_dotenv()

storage_client = storage.Client()
video_storage_bucket = storage_client.bucket(os.getenv("PENALTY_VIDEO_STORAGE_BUCKET"))
audio_storage_bucket = storage_client.bucket(os.getenv("PENALTY_AUDIO_STORAGE_BUCKET"))
html_storage_bucket = storage_client.bucket(os.getenv("PENALTY_HTML_STORAGE_BUCKET"))
card_storage_bucket = storage_client.bucket(os.getenv("CARD_STORAGE_BUCKET"))


def upload_video_to_gcs(data: bytes, player_id: str, attempt_no: int, video_type: str) -> str | None:
    """Uploads normalized MP4 footage (`shot` or `player`) to GCS and sets Firestore readiness flags."""
    if video_type == "shot":
        filename = f"{player_id}-penalty-shot-{attempt_no}-{uuid4()}.mp4"
    elif video_type == "player":
        filename = f"{player_id}-penalty-player-{attempt_no}-{uuid4()}.mp4"
    else:
        raise ValueError(f"Invalid video type: {video_type}")

    try:
        blob = video_storage_bucket.blob(filename)
        blob.upload_from_string(data, content_type="video/mp4")
        url = f"https://storage.googleapis.com/{video_storage_bucket.name}/{filename}"

        session_ref = db.collection("sessions").document(player_id)
        existing_att = {}
        try:
            snap = session_ref.get()
            if snap.exists:
                existing_att = (snap.to_dict() or {}).get(f"attempt_{attempt_no}") or {}
        except Exception:
            existing_att = {}

        if video_type == "shot":
            att_patch = {
                "shot_video_url": url,
                "shot_video_uploaded": True,
                "video_status": "just_uploaded",
            }
        else:
            att_patch = {
                "player_video_url": url,
                "player_video_uploaded": True,
                "video_status": "just_uploaded",
            }

        # Record timestamp of the first arriving camera to anchor the 8s dual-camera grace window
        if not existing_att.get("first_video_uploaded_at"):
            att_patch["first_video_uploaded_at"] = time.time()

        session_ref.set({f"attempt_{attempt_no}": att_patch}, merge=True)
        return url
    except Exception as exc:
        print(f"Error uploading video to GCS: {exc}")
        return None


def upload_file_to_gcs(
    data: bytes,
    request_type: str,
    player_id: str,
    attempt: int,
    event_id: str,
    audio_type: str = None,
) -> str | None:
    """Uploads synthesized audio or compiled HTML coaching reports to GCS and links URLs in Firestore."""
    if request_type == "audio":
        bucket = audio_storage_bucket
        content_type = "audio/wav"
        filename = f"{player_id}-penalty-audio-{uuid4()}.wav"
    elif request_type == "html":
        bucket = html_storage_bucket
        content_type = "text/html"
        filename = f"{player_id}-penalty-html-{uuid4()}.html"
    else:
        raise ValueError(f"Invalid request type: {request_type}")

    try:
        blob = bucket.blob(filename)
        if request_type == "html":
            blob.cache_control = "no-cache, max-age=0"

        metadata = blob.metadata or {}
        metadata["event_id"] = event_id
        blob.metadata = metadata

        blob.upload_from_string(data, content_type=content_type)
        url = f"https://storage.googleapis.com/{bucket.name}/{filename}"

        try:
            att_num = int(float(attempt)) if attempt is not None else 1
        except (ValueError, TypeError):
            att_num = attempt

        session_ref = db.collection("sessions").document(player_id)
        if request_type == "html":
            session_ref.set(
                {
                    "html_report": url,
                    "report_generated": True,
                    "report_status": "ready",
                    "report_missing_assets": [],
                },
                merge=True,
            )
        elif request_type == "audio" and audio_type == "welcome":
            session_ref.set({"welcome_audio_url": url}, merge=True)
        elif request_type == "audio" and audio_type == "pre_attempt_audio":
            session_ref.set({f"attempt_{att_num}": {"audio_url": url}}, merge=True)
        elif request_type == "audio" and audio_type == "outro":
            session_ref.set({"outro_audio_url": url}, merge=True)
        elif request_type == "audio" and audio_type == "coaching_audio":
            session_ref.set(
                {
                    f"attempt_{att_num}": {
                        "coaching_audio": url,
                        "tts_generated": True,
                        "tts_status": "completed",
                    }
                },
                merge=True,
            )
        return url
    except Exception as exc:
        print(f"Error uploading file to GCS: {exc}")
        return None


def upload_player_card_to_gcs(data: bytes, player_id: str) -> str | None:
    """Uploads the final composited PNG collectible player card to GCS."""
    filename = f"{player_id}-penalty-player-card-{uuid4()}.png"
    try:
        blob = card_storage_bucket.blob(filename)
        blob.upload_from_string(data, content_type="image/png")
        return f"https://storage.googleapis.com/{card_storage_bucket.name}/{filename}"
    except Exception as exc:
        print(f"Error uploading player card to GCS: {exc}")
        return None


def upload_player_hero_image_to_gcs(data: bytes, player_id: str) -> str | None:
    """Uploads the Stage 1 AI-generated athletic hero portrait to GCS."""
    filename = f"{player_id}-player-hero-image-{uuid4()}.png"
    try:
        blob = card_storage_bucket.blob(filename)
        blob.upload_from_string(data, content_type="image/png")
        return f"https://storage.googleapis.com/{card_storage_bucket.name}/{filename}"
    except Exception as exc:
        print(f"Error uploading player hero image to GCS: {exc}")
        return None


async def list_files(event_id: str) -> dict:
    """Lists compiled HTML summary reports filtered by `event_id` blob metadata."""
    try:
        bucket_name = html_storage_bucket.name
        blobs = list(html_storage_bucket.list_blobs())
        html_files = [
            b
            for b in blobs
            if b.name.endswith(".html")
            and "template" not in b.name
            and b.metadata
            and b.metadata.get("event_id") == event_id
        ]
        html_files.sort(key=lambda x: x.time_created, reverse=True)
        return {
            "files": [
                {
                    "name": blob.name,
                    "url": f"https://storage.googleapis.com/{bucket_name}/{blob.name}",
                    "created": blob.time_created.strftime("%Y-%m-%d %H:%M") if blob.time_created else "",
                }
                for blob in html_files
            ]
        }
    except Exception as exc:
        print(f"Error listing GCS files: {exc}")
        return {"files": []}
