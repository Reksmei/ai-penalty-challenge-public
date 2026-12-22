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

"""Cloud Firestore state management and transactional pipeline claim locks."""

import logging
import os
import random
import time
from uuid import uuid4

from dotenv import load_dotenv
import firebase_admin
from firebase_admin import credentials, firestore

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

load_dotenv()

if not firebase_admin._apps:
    project_id = os.getenv("PROJECT_ID")
    options = {"projectId": project_id} if project_id else None
    try:
        firebase_admin.initialize_app(options=options)
    except Exception as exc:
        logger.error("Failed to initialize Firebase Admin with default options: %s", exc)
        cred = credentials.ApplicationDefault()
        firebase_admin.initialize_app(cred, options=options)

db = firestore.client(database_id=os.getenv("FIRESTORE_ID"))

TARGET_CORNERS = ("top_left", "top_right", "bottom_left", "bottom_right")


def create_event(eventName: str, event_id: str, password: str, language: str = "English") -> dict:
    """Creates an isolated event document in Firestore so multiple activations can run concurrently."""
    event_data = {
        "eventName": eventName,
        "event_id": event_id,
        "created_at": firestore.SERVER_TIMESTAMP,
        "password": password,
        "language": language,
    }
    db.collection("events").document(event_id).set(event_data)
    return {"result": "success", "event_id": event_id}


def default_attempt_state(target: str) -> dict:
    """Returns initial pipeline readiness flags for a newly created shot attempt."""
    return {
        "target": target,
        "shot_video_uploaded": False,
        "player_video_uploaded": False,
        "analysis_status": "pending",
        "feedback_generated": False,
        "score_generated": False,
        "tts_status": "pending",
        "tts_generated": False,
        "attempt_ready": False,
    }


def attempt_has_recorded_data(session_data: dict, attempt_no: int) -> bool:
    """Returns True if an attempt has uploaded video footage, coaching feedback, or a score."""
    att = session_data.get(f"attempt_{attempt_no}")
    if not isinstance(att, dict):
        att = {}
    return bool(
        att.get("shot_video_uploaded")
        or att.get("player_video_uploaded")
        or att.get("shot_video_url")
        or att.get("player_video_url")
        or att.get("shot_video")
        or att.get("player_video")
        or att.get("video_status") == "just_uploaded"
        or att.get("feedback")
        or att.get("overall_score") is not None
        or session_data.get(f"attempt_{attempt_no}_shot_video")
        or session_data.get(f"attempt_{attempt_no}_player_video")
    )


def compute_final_completed_attempts(session_data: dict, previous_status: str = None) -> int:
    """Deterministically counts played attempts when a session ends.

    Ignores pre-initialized next-attempt slots that only have a target assigned
    and were never actually recorded.
    """
    highest_with_data = 0
    for i in range(1, 4):
        if attempt_has_recorded_data(session_data, i):
            highest_with_data = i

    try:
        curr_att = int(session_data.get("current_attempt") or 1)
    except (ValueError, TypeError):
        curr_att = 1

    prev_stat = previous_status if previous_status is not None else session_data.get("status")
    if prev_stat in ("recorded", "recording"):
        completed = max(highest_with_data, curr_att)
    else:
        completed = max(highest_with_data, 1)

    return max(1, min(3, completed))


def add_event_player(event_id: str, player_name: str) -> dict:
    """Creates a new player session document linked to `event_id` and initializes Attempt 1."""
    player_id = f"{player_name}-{uuid4()}"
    target_1 = random.choice(TARGET_CORNERS)
    db.collection("sessions").document(player_id).set(
        {
            "player_name": player_name,
            "created_at": firestore.SERVER_TIMESTAMP,
            "event": event_id,
            "current_attempt": 1,
            "player_hero_status": "pending",
            "player_card_status": "pending",
            "player_card_ready": False,
            "report_status": "idle",
            "report_generated": False,
            "report_missing_assets": [],
            "attempt_1": default_attempt_state(target_1),
        }
    )
    return {"result": "success", "player_id": player_id}


def set_active_session(event_id: str, player_id: str) -> dict:
    """Updates the event's `current_player` pointer watched by live show screens."""
    db.collection("events").document(event_id).set({"current_player": player_id}, merge=True)
    return {"result": "success"}


def add_attempt(event_id: str, player_id: str, attempt_no: int) -> dict:
    """Initializes `attempt_{attempt_no}` with a random target quadrant."""
    target = random.choice(TARGET_CORNERS)
    db.collection("sessions").document(player_id).set(
        {f"attempt_{attempt_no}": default_attempt_state(target)},
        merge=True,
    )
    return {"result": "success"}


def set_active_attempt(event_id: str, player_id: str, attempt_no: int) -> dict:
    """Sets `current_attempt` on the player session document."""
    db.collection("sessions").document(player_id).set({"current_attempt": attempt_no}, merge=True)
    return {"result": "success"}


def update_session_status(status: str, player_id: str) -> dict:
    """Updates session lifecycle status and locks in `final_completed_attempts` upon `ended`."""
    session_ref = db.collection("sessions").document(player_id)
    prev_doc = session_ref.get()
    prev_data = prev_doc.to_dict() if prev_doc.exists else {}
    prev_status = prev_data.get("status")

    update_payload = {"status": status}
    if status == "ended":
        final_attempts = compute_final_completed_attempts(prev_data, previous_status=prev_status)
        update_payload["total_attempts"] = final_attempts
        update_payload["final_completed_attempts"] = final_attempts
        update_payload["ended_at"] = time.time()
        if not prev_data.get("report_generated") and not prev_data.get("html_report"):
            update_payload["report_status"] = "waiting_for_assets"

    session_ref.set(update_payload, merge=True)
    return {"result": "success", "final_completed_attempts": update_payload.get("final_completed_attempts")}


def _is_stale(started_at, stale_seconds: int) -> bool:
    """Returns True when an in-progress claim lock has exceeded its lease timeout."""
    if not started_at:
        return True
    try:
        return (time.time() - float(started_at)) > stale_seconds
    except (ValueError, TypeError):
        return True


def try_claim_attempt_analysis(player_id: str, attempt_no: int, stale_seconds: int = 150) -> bool:
    """Atomically claims attempt analysis via Firestore transaction to prevent duplicate Agent runs."""
    doc_ref = db.collection("sessions").document(player_id)
    transaction = db.transaction()

    @firestore.transactional
    def _claim(txn):
        snap = doc_ref.get(transaction=txn)
        if not snap.exists:
            return False
        data = snap.to_dict() or {}
        att = data.get(f"attempt_{attempt_no}") or {}
        if (
            att.get("feedback")
            and att.get("overall_score") is not None
            and att.get("feedback_generated")
            and att.get("score_generated")
        ):
            return False
        status = att.get("analysis_status")
        if status == "completed":
            return False
        if status == "running" and not _is_stale(att.get("analysis_started_at"), stale_seconds):
            return False
        txn.set(
            doc_ref,
            {
                f"attempt_{attempt_no}": {
                    "analysis_status": "running",
                    "analysis_started_at": time.time(),
                }
            },
            merge=True,
        )
        return True

    return _claim(transaction)


def try_claim_hero_image(player_id: str, stale_seconds: int = 150) -> bool:
    """Atomically claims Stage 1 player hero portrait generation."""
    doc_ref = db.collection("sessions").document(player_id)
    transaction = db.transaction()

    @firestore.transactional
    def _claim(txn):
        snap = doc_ref.get(transaction=txn)
        if not snap.exists:
            return False
        data = snap.to_dict() or {}
        if data.get("player_hero_image"):
            return False
        status = data.get("player_hero_status")
        if status == "completed":
            return False
        if status == "generating" and not _is_stale(data.get("player_hero_started_at"), stale_seconds):
            return False
        txn.set(
            doc_ref,
            {
                "player_hero_status": "generating",
                "player_hero_started_at": time.time(),
            },
            merge=True,
        )
        return True

    return _claim(transaction)


def try_claim_player_card(player_id: str, stale_seconds: int = 150) -> bool:
    """Atomically claims Stage 2 collectible player card composition."""
    doc_ref = db.collection("sessions").document(player_id)
    transaction = db.transaction()

    @firestore.transactional
    def _claim(txn):
        snap = doc_ref.get(transaction=txn)
        if not snap.exists:
            return False
        data = snap.to_dict() or {}
        if data.get("player_card") and data.get("player_card_ready"):
            return False
        status = data.get("player_card_status")
        if status == "completed":
            return False
        if status == "generating" and not _is_stale(data.get("player_card_started_at"), stale_seconds):
            return False
        txn.set(
            doc_ref,
            {
                "player_card_status": "generating",
                "player_card_started_at": time.time(),
            },
            merge=True,
        )
        return True

    return _claim(transaction)


def try_claim_report_compile(player_id: str, stale_seconds: int = 120, allow_recompile: bool = False) -> bool:
    """Atomically claims HTML summary report compilation."""
    doc_ref = db.collection("sessions").document(player_id)
    transaction = db.transaction()

    @firestore.transactional
    def _claim(txn):
        snap = doc_ref.get(transaction=txn)
        if not snap.exists:
            return False
        data = snap.to_dict() or {}
        status = data.get("report_status")
        if not allow_recompile and status == "ready" and data.get("html_report"):
            return False
        if status == "compiling" and not _is_stale(data.get("report_compile_started_at"), stale_seconds):
            return False
        txn.set(
            doc_ref,
            {
                "report_status": "compiling",
                "report_compile_started_at": time.time(),
            },
            merge=True,
        )
        return True

    return _claim(transaction)


def reset_failed_pipeline_states(player_id: str) -> dict:
    """Clears failed or stuck status flags so `/retry_report` can re-run missing pipeline stages."""
    doc_ref = db.collection("sessions").document(player_id)
    snap = doc_ref.get()
    if not snap.exists:
        return {}
    data = snap.to_dict() or {}
    updates = {
        "report_status": "waiting_for_assets",
        "report_compile_started_at": 0,
    }
    if data.get("player_hero_status") in ("failed", "generating") and not data.get("player_hero_image"):
        updates["player_hero_status"] = "pending"
    if data.get("player_card_status") in ("failed", "generating") and not data.get("player_card"):
        updates["player_card_status"] = "pending"

    for i in range(1, 4):
        att = data.get(f"attempt_{i}")
        if isinstance(att, dict):
            att_patch = {}
            if att.get("analysis_status") in ("failed", "running") and not (
                att.get("feedback") and att.get("overall_score") is not None
            ):
                att_patch["analysis_status"] = "pending"
            if att.get("tts_status") in ("failed", "generating") and not att.get("coaching_audio"):
                att_patch["tts_status"] = "pending"
            if att_patch:
                updates[f"attempt_{i}"] = att_patch

    if not data.get("final_completed_attempts"):
        updates["final_completed_attempts"] = compute_final_completed_attempts(data)
        updates["total_attempts"] = updates["final_completed_attempts"]

    doc_ref.set(updates, merge=True)
    return updates


def delete_session(player_id: str) -> dict:
    """Deletes a player's session document from Firestore."""
    db.collection("sessions").document(player_id).delete()
    return {"result": "success"}


def delete_attempt(player_id: str, attempt_no: int) -> dict:
    """Deletes a single attempt field from a player's session document."""
    db.collection("sessions").document(player_id).update({f"attempt_{attempt_no}": firestore.DELETE_FIELD})
    return {"result": "success"}


def update_feedback(player_id: str, feedback_text: str) -> dict:
    """Stores overall session coaching feedback on the player document."""
    db.collection("sessions").document(player_id).set({"overall_feedback": feedback_text}, merge=True)
    return {"result": "success"}


def update_score(overall_score: int, player_id: str, attempt_no: int) -> dict:
    """Updates `overall_score` on a specific attempt."""
    db.collection("sessions").document(player_id).update({f"attempt_{attempt_no}.overall_score": overall_score})
    return {"result": "success"}


def update_admin_controls(admin_control: str, event_id: str, value: str) -> str:
    """Updates event-level admin configuration (`language` or `test_mode`)."""
    if admin_control == "language":
        db.collection("events").document(event_id).update({"language": value})
    elif admin_control == "test_mode":
        db.collection("events").document(event_id).update({"test_mode": value})
    return f"{admin_control} updated to {value}"
