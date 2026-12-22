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

"""FastAPI Backend Gateway and Event-Driven Pipeline Reconciler for AI Penalty Challenge.

Manages Firestore event/session writes, FFmpeg dual-camera video normalization,
Gemini Platform Agent Runtime invocations, multilingual coaching TTS synthesis,
two-stage collectible player card generation, and interactive 3D HTML report compilation.
"""

import asyncio
import time
from dotenv import load_dotenv
from fastapi import BackgroundTasks, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
import uvicorn

load_dotenv()

import agent_runtime_utils
import firestore_utils
import gcs_utils
import gemini_utils
import html_editor
import tts_utils
import video_utils

app = FastAPI(title="AI Penalty Challenge Backend", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Grace window allowing the second mobile camera client to finish uploading before
# falling back to single-camera AI analysis.
DUAL_CAMERA_GRACE_SECONDS = 8.0
_grace_recheck_tasks: dict[str, asyncio.Task] = {}


# ---------------------------------------------------------------------------
# 1. Pure Readiness Evaluators & Event-Driven Pipeline Reconciler
# ---------------------------------------------------------------------------


def _resolve_event_and_language(session_data: dict, event_id: str = None) -> tuple[str, str]:
    """Resolves the active event ID and configured coaching language from Firestore."""
    resolved_event_id = event_id or session_data.get("event") or session_data.get("event_id") or ""
    language = "English"
    if resolved_event_id:
        try:
            event_doc = firestore_utils.db.collection("events").document(str(resolved_event_id)).get()
            if event_doc.exists:
                ev_data = event_doc.to_dict() or {}
                if ev_data.get("language"):
                    language = ev_data.get("language")
        except Exception as exc:
            print(f"Error resolving event language for {resolved_event_id}: {exc}")
    return resolved_event_id, language


def evaluate_attempt_readiness(
    session_data: dict,
    attempt_no: int,
    grace_seconds: float = DUAL_CAMERA_GRACE_SECONDS,
    now: float = None,
) -> dict:
    """Evaluates upload, AI analysis, and TTS completion flags for a single attempt.

    Waits up to `grace_seconds` after the first camera upload so both `shot` and
    `player` angles are analyzed together whenever available.
    """
    if now is None:
        now = time.time()

    att = session_data.get(f"attempt_{attempt_no}")
    if not isinstance(att, dict):
        att = {}

    has_shot = bool(
        att.get("shot_video_uploaded")
        or att.get("shot_video_url")
        or att.get("shot_video")
        or session_data.get(f"attempt_{attempt_no}_shot_video")
    )
    has_player = bool(
        att.get("player_video_uploaded")
        or att.get("player_video_url")
        or att.get("player_video")
        or session_data.get(f"attempt_{attempt_no}_player_video")
    )
    has_any_video = has_shot or has_player
    has_both_videos = has_shot and has_player

    first_uploaded_at = att.get("first_video_uploaded_at")
    if first_uploaded_at is not None:
        try:
            elapsed = max(0.0, now - float(first_uploaded_at))
        except (ValueError, TypeError):
            elapsed = grace_seconds
    else:
        elapsed = grace_seconds

    grace_expired = elapsed >= grace_seconds
    grace_remaining = max(0.0, grace_seconds - elapsed)

    ready_for_analysis = has_both_videos or (has_any_video and grace_expired)
    needs_grace_recheck = has_any_video and (not has_both_videos) and (not grace_expired)

    has_feedback = bool(att.get("feedback_generated") or att.get("feedback"))
    has_score = bool(att.get("score_generated") or (att.get("overall_score") is not None))
    analysis_done = has_feedback and has_score
    analysis_failed = (att.get("analysis_status") == "failed") and (not analysis_done)

    has_tts = bool(att.get("tts_generated") or att.get("coaching_audio"))
    tts_failed = (att.get("tts_status") == "failed") and (not has_tts)
    tts_settled = has_tts or tts_failed

    attempt_ready = has_any_video and ready_for_analysis and analysis_done and tts_settled

    missing = []
    if not has_any_video:
        missing.append(f"Attempt {attempt_no} video")
    elif needs_grace_recheck:
        missing.append(f"Attempt {attempt_no} second camera")

    if has_any_video:
        if analysis_failed:
            missing.append(f"Attempt {attempt_no} AI analysis (failed)")
        elif not analysis_done:
            missing.append(f"Attempt {attempt_no} AI analysis")
        elif not tts_settled:
            missing.append(f"Attempt {attempt_no} coaching audio")

    return {
        "attempt_no": attempt_no,
        "has_shot": has_shot,
        "has_player": has_player,
        "has_any_video": has_any_video,
        "has_both_videos": has_both_videos,
        "grace_expired": grace_expired,
        "grace_remaining": grace_remaining,
        "ready_for_analysis": ready_for_analysis,
        "needs_grace_recheck": needs_grace_recheck,
        "has_feedback": has_feedback,
        "has_score": has_score,
        "analysis_done": analysis_done,
        "analysis_failed": analysis_failed,
        "has_tts": has_tts,
        "tts_failed": tts_failed,
        "tts_settled": tts_settled,
        "attempt_ready": attempt_ready,
        "missing": missing,
    }


def evaluate_report_readiness(
    session_data: dict,
    grace_seconds: float = DUAL_CAMERA_GRACE_SECONDS,
    now: float = None,
) -> dict:
    """Determines whether all attempts and the player card are settled for HTML report compilation."""
    if now is None:
        now = time.time()

    is_ended = session_data.get("status") == "ended"
    raw_expected = session_data.get("final_completed_attempts") or session_data.get("total_attempts")
    if raw_expected:
        try:
            expected_attempts = max(1, min(3, int(raw_expected)))
        except (ValueError, TypeError):
            expected_attempts = firestore_utils.compute_final_completed_attempts(session_data)
    else:
        expected_attempts = firestore_utils.compute_final_completed_attempts(session_data)

    attempts = [
        evaluate_attempt_readiness(session_data, i, grace_seconds=grace_seconds, now=now)
        for i in range(1, expected_attempts + 1)
    ]

    all_attempts_ready = all(a["attempt_ready"] for a in attempts)
    all_scores_ready = all(a["has_score"] for a in attempts)
    has_fatal_failure = any(a["analysis_failed"] for a in attempts)

    att1 = session_data.get("attempt_1") if isinstance(session_data.get("attempt_1"), dict) else {}
    has_att1_player_video = bool(
        att1.get("player_video_uploaded")
        or att1.get("player_video_url")
        or att1.get("player_video")
        or session_data.get("attempt_1_player_video")
    )
    card_ready = bool(session_data.get("player_card_ready") or session_data.get("player_card"))
    card_failed = session_data.get("player_card_status") == "failed"
    card_settled = card_ready or card_failed or (not has_att1_player_video)
    needs_card = has_att1_player_video and (not card_ready) and (not card_failed)

    missing_assets = []
    for a in attempts:
        missing_assets.extend(a["missing"])
    if not card_settled:
        missing_assets.append("Player Card")

    grace_waits = [a["grace_remaining"] for a in attempts if a["needs_grace_recheck"]]
    needs_grace_recheck = len(grace_waits) > 0
    min_grace_remaining = min(grace_waits) if grace_waits else 0.0

    ready_to_compile = is_ended and all_attempts_ready and card_settled and (not has_fatal_failure)

    return {
        "is_ended": is_ended,
        "expected_attempts": expected_attempts,
        "attempts": attempts,
        "all_attempts_ready": all_attempts_ready,
        "all_scores_ready": all_scores_ready,
        "has_att1_player_video": has_att1_player_video,
        "card_ready": card_ready,
        "card_failed": card_failed,
        "card_settled": card_settled,
        "needs_card": needs_card,
        "has_fatal_failure": has_fatal_failure,
        "missing_assets": missing_assets,
        "needs_grace_recheck": needs_grace_recheck,
        "min_grace_remaining": min_grace_remaining,
        "ready_to_compile": ready_to_compile,
    }


def _schedule_grace_recheck(player_id: str, event_id: str, delay_seconds: float):
    """Schedules a single background wake-up once the dual-camera grace window elapses."""
    existing = _grace_recheck_tasks.get(player_id)
    if existing and not existing.done():
        return

    async def _delayed():
        try:
            await asyncio.sleep(max(0.5, delay_seconds))
            await advance_session_pipeline(player_id, event_id)
        except Exception as exc:
            print(f"Grace re-check error for {player_id}: {exc}")
        finally:
            _grace_recheck_tasks.pop(player_id, None)

    _grace_recheck_tasks[player_id] = asyncio.create_task(_delayed())


async def _run_hero_image_task(player_id: str, event_id: str):
    """Background worker for Stage 1 hero portrait synthesis."""
    try:
        await gemini_utils.generate_player_hero_image(player_id)
    except Exception as exc:
        print(f"Hero image task failed for {player_id}: {exc}")
        try:
            firestore_utils.db.collection("sessions").document(player_id).set(
                {"player_hero_status": "failed"}, merge=True
            )
        except Exception:
            pass
    await advance_session_pipeline(player_id, event_id)


async def _run_attempt_tts_task(player_id: str, attempt_no: int, event_id: str):
    """Background worker for per-attempt coaching TTS audio synthesis."""
    try:
        res = await tts_utils.generate_feedback_audio(event_id, player_id, attempt_no)
        if not res or res.get("result") != "success":
            firestore_utils.db.collection("sessions").document(player_id).set(
                {f"attempt_{attempt_no}": {"tts_status": "failed"}}, merge=True
            )
    except Exception as exc:
        print(f"Feedback TTS failed for {player_id} attempt {attempt_no}: {exc}")
        try:
            firestore_utils.db.collection("sessions").document(player_id).set(
                {f"attempt_{attempt_no}": {"tts_status": "failed"}}, merge=True
            )
        except Exception:
            pass
    await advance_session_pipeline(player_id, event_id)


async def _run_attempt_analysis_and_tts_task(player_id: str, attempt_no: int, event_id: str, language: str):
    """Background worker running ADK multi-agent analysis followed immediately by TTS synthesis."""
    try:
        res = await agent_runtime_utils.call_agent(
            "Analyze football penalty kick technique, trajectory, and velocity",
            player_id,
            attempt_no,
            language=language,
        )
        if res and res.get("result") == "success":
            # Kick off reconciler immediately so Stage 2 Player Card can start while TTS synthesizes
            asyncio.create_task(advance_session_pipeline(player_id, event_id))
            await _run_attempt_tts_task(player_id, attempt_no, event_id)
            return
        firestore_utils.db.collection("sessions").document(player_id).set(
            {f"attempt_{attempt_no}": {"analysis_status": "failed"}}, merge=True
        )
    except Exception as exc:
        print(f"Attempt analysis task failed for {player_id} attempt {attempt_no}: {exc}")
        try:
            firestore_utils.db.collection("sessions").document(player_id).set(
                {f"attempt_{attempt_no}": {"analysis_status": "failed"}}, merge=True
            )
        except Exception:
            pass
    await advance_session_pipeline(player_id, event_id)


async def _run_player_card_task(player_id: str, event_id: str):
    """Background worker for Stage 2 collectible player card Pillow composition."""
    try:
        card_url = await gemini_utils.composite_player_card(player_id)
        if not card_url:
            firestore_utils.db.collection("sessions").document(player_id).set(
                {"player_card_status": "failed"}, merge=True
            )
    except Exception as exc:
        print(f"Player card task failed for {player_id}: {exc}")
        try:
            firestore_utils.db.collection("sessions").document(player_id).set(
                {"player_card_status": "failed"}, merge=True
            )
        except Exception:
            pass
    await advance_session_pipeline(player_id, event_id)


async def advance_session_pipeline(player_id: str, event_id: str = None, allow_recompile: bool = False):
    """Idempotent, event-driven pipeline reconciler backed by Firestore transactional locks.

    Advances every eligible stage whenever a camera upload, session status update,
    or background worker completes:
      1. Stage 1 Player Hero Image (immediately after Attempt 1 player video lands)
      2. Per-attempt ADK Agent Analysis + Coaching TTS (once both cameras upload or 8s grace expires)
      3. Stage 2 Collectible Player Card (once all expected attempt scores are ready)
      4. Interactive 3D HTML Report Compilation (once session is ended and all assets settle)
    """
    try:
        session_ref = firestore_utils.db.collection("sessions").document(player_id)
        snap = session_ref.get()
        if not snap.exists:
            print(f"Reconciler: Session {player_id} not found.")
            return

        session_data = snap.to_dict() or {}
        resolved_event_id, language = _resolve_event_and_language(session_data, event_id)
        now = time.time()

        # Stage 1: Generate athletic hero portrait while player is still taking Attempts 2 & 3
        att1 = session_data.get("attempt_1") if isinstance(session_data.get("attempt_1"), dict) else {}
        has_att1_player = bool(
            att1.get("player_video_uploaded")
            or att1.get("player_video_url")
            or session_data.get("attempt_1_player_video")
        )
        hero_just_triggered = False
        if (
            has_att1_player
            and not session_data.get("player_hero_image")
            and session_data.get("player_hero_status") != "failed"
        ):
            if firestore_utils.try_claim_hero_image(player_id):
                hero_just_triggered = True
                print(f"Reconciler: Triggering Stage 1 Hero Image for {player_id}")
                asyncio.create_task(_run_hero_image_task(player_id, resolved_event_id))

        # Per-attempt AI analysis & coaching TTS
        grace_delays = []
        for att_no in range(1, 4):
            eval_att = evaluate_attempt_readiness(session_data, att_no, now=now)
            att_doc = session_data.get(f"attempt_{att_no}") if isinstance(session_data.get(f"attempt_{att_no}"), dict) else {}

            if eval_att["needs_grace_recheck"]:
                grace_delays.append(eval_att["grace_remaining"])

            if eval_att["ready_for_analysis"] and not eval_att["analysis_done"] and not eval_att["analysis_failed"]:
                if firestore_utils.try_claim_attempt_analysis(player_id, att_no):
                    print(f"Reconciler: Claimed AI analysis for {player_id} attempt {att_no}")
                    asyncio.create_task(
                        _run_attempt_analysis_and_tts_task(player_id, att_no, resolved_event_id, language)
                    )
            elif (
                eval_att["analysis_done"]
                and not eval_att["tts_settled"]
                and att_doc.get("tts_status") != "generating"
            ):
                print(f"Reconciler: Generating missing feedback TTS for {player_id} attempt {att_no}")
                asyncio.create_task(_run_attempt_tts_task(player_id, att_no, resolved_event_id))

            if eval_att["attempt_ready"] and not att_doc.get("attempt_ready"):
                session_ref.set({f"attempt_{att_no}": {"attempt_ready": True}}, merge=True)

        # Stage 2: Collectible Player Card composition
        report_eval = evaluate_report_readiness(session_data, now=now)
        att3_eval = evaluate_attempt_readiness(session_data, 3, now=now)
        hero_in_flight = hero_just_triggered or (
            session_data.get("player_hero_status") == "generating"
            and not session_data.get("player_hero_image")
        )
        should_build_card = (
            report_eval["needs_card"]
            and not hero_in_flight
            and (
                (report_eval["is_ended"] and report_eval["all_scores_ready"])
                or att3_eval["analysis_done"]
            )
        )
        if should_build_card and firestore_utils.try_claim_player_card(player_id):
            print(f"Reconciler: Triggering Stage 2 Player Card composite for {player_id}")
            asyncio.create_task(_run_player_card_task(player_id, resolved_event_id))

        # Final Stage: Compile & publish interactive HTML report
        if report_eval["is_ended"]:
            if report_eval["ready_to_compile"]:
                if firestore_utils.try_claim_report_compile(player_id, allow_recompile=allow_recompile):
                    print(
                        f"Reconciler: All criteria met for {player_id} "
                        f"({report_eval['expected_attempts']} attempt(s)). Compiling HTML report..."
                    )
                    html_content = html_editor.generate_summary_html(player_id)
                    if html_content:
                        report_url = gcs_utils.upload_file_to_gcs(
                            data=html_content.encode("utf-8"),
                            request_type="html",
                            player_id=player_id,
                            attempt=0,
                            event_id=resolved_event_id,
                        )
                        if not report_url:
                            session_ref.set(
                                {
                                    "report_status": "failed",
                                    "report_missing_assets": ["HTML report upload failed"],
                                },
                                merge=True,
                            )
                        else:
                            print(f"Reconciler: Report published for {player_id}: {report_url}")
                    else:
                        session_ref.set(
                            {
                                "report_status": "failed",
                                "report_missing_assets": ["HTML template compilation failed"],
                            },
                            merge=True,
                        )
            elif report_eval["has_fatal_failure"]:
                session_ref.set(
                    {
                        "report_status": "failed",
                        "report_missing_assets": report_eval["missing_assets"],
                    },
                    merge=True,
                )
            else:
                current_report_status = session_data.get("report_status")
                patch = {"report_missing_assets": report_eval["missing_assets"]}
                if current_report_status not in ("compiling", "ready"):
                    patch["report_status"] = "waiting_for_assets"
                session_ref.set(patch, merge=True)

        if grace_delays:
            _schedule_grace_recheck(player_id, resolved_event_id, min(grace_delays) + 0.5)

    except Exception as exc:
        print(f"Error in advance_session_pipeline for {player_id}: {exc}")


async def process_and_generate_report(player_id: str, event_id: str):
    """Backwards-compatible alias delegating to advance_session_pipeline."""
    await advance_session_pipeline(player_id, event_id)


# ---------------------------------------------------------------------------
# 2. Health, Event & Session Management Endpoints
#    (Backend handles mutations; clients subscribe via Firestore onSnapshot)
# ---------------------------------------------------------------------------


@app.get("/ping")
def ping():
    """Health check endpoint."""
    return {"status": "ok", "service": "ai-penalty-challenge-backend"}


@app.post("/create_event")
def create_event(eventName: str, event_id: str, password: str):
    """Creates a new event document in Cloud Firestore."""
    return firestore_utils.create_event(eventName, event_id, password)


@app.post("/add_event_player")
def add_event_player(event_id: str, player_id: str):
    """Registers a new player session under an event (`player_id` query param carries player display name)."""
    return firestore_utils.add_event_player(event_id, player_id)


@app.post("/set_active_session")
def set_active_session(event_id: str, player_id: str):
    """Sets the active player session displayed on the venue show screen."""
    return firestore_utils.set_active_session(event_id, player_id)


@app.post("/set_active_attempt")
def set_active_attempt(event_id: str, player_id: str, attempt_no: int):
    """Advances the active attempt pointer (1, 2, or 3) on a player session."""
    return firestore_utils.set_active_attempt(event_id, player_id, attempt_no)


@app.post("/add_attempt")
def add_attempt(event_id: str, player_id: str, attempt_no: int):
    """Initializes a new attempt slot with a randomly assigned target corner."""
    return firestore_utils.add_attempt(event_id, player_id, attempt_no)


@app.post("/update_session_status")
def update_session_status(status: str, player_id: str, background_tasks: BackgroundTasks):
    """Updates session lifecycle status (`ready`, `recording`, `recorded`, `ended`)."""
    res = firestore_utils.update_session_status(status, player_id)
    if status == "ended":
        background_tasks.add_task(advance_session_pipeline, player_id)
    return res


@app.post("/update_feedback")
def update_feedback(player_id: str, feedback_text: str):
    """Updates overall session coaching feedback text in Firestore."""
    return firestore_utils.update_feedback(player_id, feedback_text)


@app.post("/update_score")
def update_score(overall_score: int, player_id: str, attempt_no: int):
    """Overrides the overall score for a specific player attempt."""
    return firestore_utils.update_score(overall_score, player_id, attempt_no)


@app.delete("/delete_session")
def delete_session(player_id: str):
    """Deletes a player session document from Firestore."""
    return firestore_utils.delete_session(player_id)


@app.delete("/delete_attempt")
def delete_attempt(player_id: str, attempt_no: int):
    """Removes an attempt map from a player session document."""
    return firestore_utils.delete_attempt(player_id, attempt_no)


@app.post("/update_admin_settings")
def update_admin_settings(admin_control: str, event_id: str, value: str):
    """Updates event-level admin settings (`language` or `test_mode`)."""
    return firestore_utils.update_admin_controls(admin_control, event_id, value)


# ---------------------------------------------------------------------------
# 3. Media Ingestion, TTS, Agent Runtime & Report Compilation Endpoints
# ---------------------------------------------------------------------------


@app.post("/generate_welcome_audio")
async def generate_welcome_audio(event_id: str, player_id: str):
    """Synthesizes personalized welcome audio in the event's configured language."""
    return await tts_utils.generate_welcome_audio(event_id, player_id)


@app.post("/generate_pre_attempt_audio")
async def generate_pre_attempt_audio(event_id: str, player_id: str, attempt_no: int):
    """Synthesizes pre-shot target callout audio before the player steps up."""
    return await tts_utils.generate_pre_attempt_audio(event_id, player_id, attempt_no)


@app.post("/generate_outro_audio")
async def generate_outro_audio(event_id: str, player_id: str):
    """Synthesizes session wrap-up audio directing the player to the coaching desk."""
    return await tts_utils.generate_outro_audio(event_id, player_id)


@app.post("/upload_video")
async def upload_video(
    background_tasks: BackgroundTasks,
    player_id: str = Form(...),
    attempt_no: int = Form(...),
    video_type: str = Form(...),
    file: UploadFile = File(...),
):
    """Normalizes uploaded camera footage (`shot` or `player`) via FFmpeg, stores in GCS, and advances pipeline."""
    video_bytes = await file.read()

    # Normalize browser WebM/MP4 into 1.0x real-time H.264 Main@3.1 MP4;
    # rotate net-facing mobile camera 90 degrees CCW to landscape orientation.
    processed_video = video_utils.process_video(
        video_bytes,
        speed_factor=1.0,
        rotate_ccw=(video_type == "shot"),
    )

    url = gcs_utils.upload_video_to_gcs(
        data=processed_video,
        player_id=player_id,
        attempt_no=attempt_no,
        video_type=video_type,
    )
    if not url:
        raise HTTPException(status_code=500, detail="Failed to upload video to Google Cloud Storage")

    # Allow automatic report recompilation if a slow second camera arrives after initial report compile
    allow_recompile = False
    try:
        snap = firestore_utils.db.collection("sessions").document(player_id).get()
        if snap.exists:
            s_data = snap.to_dict() or {}
            allow_recompile = bool(s_data.get("report_generated") or s_data.get("html_report"))
    except Exception:
        pass

    background_tasks.add_task(advance_session_pipeline, player_id, None, allow_recompile)
    return {"result": "success", "video_url": url}


@app.post("/call_runtime_agent")
async def call_runtime_agent(
    background_tasks: BackgroundTasks,
    query: str,
    player_id: str,
    attempt_no: int,
    event_id: str = None,
):
    """Directly invokes the deployed Agent Runtime for an attempt and synthesizes coaching TTS."""
    resolved_event_id = event_id
    language = "English"
    try:
        session_doc = firestore_utils.db.collection("sessions").document(player_id).get()
        if session_doc.exists:
            session_data = session_doc.to_dict() or {}
            resolved_event_id, language = _resolve_event_and_language(session_data, event_id)
    except Exception as exc:
        print(f"Error resolving language for call_runtime_agent: {exc}")

    res = await agent_runtime_utils.call_agent(query, player_id, attempt_no, language=language)
    try:
        await tts_utils.generate_feedback_audio(resolved_event_id, player_id, attempt_no)
    except Exception as exc:
        print(f"Error generating feedback audio for attempt {attempt_no}: {exc}")

    background_tasks.add_task(advance_session_pipeline, player_id, resolved_event_id, True)
    return res


@app.post("/generate_feedback_audio")
async def generate_feedback_audio(
    event_id: str,
    player_id: str,
    attempt_no: int,
    background_tasks: BackgroundTasks,
):
    """Synthesizes spoken coaching audio from an attempt's text feedback."""
    res = await tts_utils.generate_feedback_audio(event_id, player_id, attempt_no)
    background_tasks.add_task(advance_session_pipeline, player_id, event_id)
    return res


@app.post("/generate_player_image")
async def generate_player_image(player_id: str, background_tasks: BackgroundTasks):
    """Triggers Stage 1 hero portrait generation in the background via the pipeline reconciler."""
    background_tasks.add_task(advance_session_pipeline, player_id)
    return {"result": "success", "message": "Player hero image generation initiated in background", "status": "processing"}


@app.post("/generate_card")
async def generate_card(player_id: str, background_tasks: BackgroundTasks):
    """Triggers Stage 2 collectible player card composition in the background."""
    if firestore_utils.try_claim_player_card(player_id):
        background_tasks.add_task(_run_player_card_task, player_id, None)
    else:
        background_tasks.add_task(advance_session_pipeline, player_id)
    return {"result": "success", "message": "Player card composition initiated in background", "status": "processing"}


@app.post("/generate_html")
async def generate_html(player_id: str, event_id: str, background_tasks: BackgroundTasks):
    """Triggers interactive HTML summary report compilation once all assets are settled."""
    background_tasks.add_task(advance_session_pipeline, player_id, event_id)
    return {"result": "success", "message": "Report compilation initiated in background", "status": "processing"}


@app.post("/advance_pipeline")
async def advance_pipeline(player_id: str, background_tasks: BackgroundTasks, event_id: str = None):
    """Explicitly nudges the idempotent session pipeline reconciler (used by Test Mode or admin recovery)."""
    background_tasks.add_task(advance_session_pipeline, player_id, event_id)
    return {"result": "success", "status": "advancing"}


@app.post("/retry_report")
async def retry_report(player_id: str, background_tasks: BackgroundTasks, event_id: str = None):
    """Resets failed/stalled pipeline flags and re-runs missing stages + report compilation."""
    firestore_utils.reset_failed_pipeline_states(player_id)
    background_tasks.add_task(advance_session_pipeline, player_id, event_id, True)
    return {"result": "success", "message": "Report retry initiated in background", "status": "retrying"}


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000)
