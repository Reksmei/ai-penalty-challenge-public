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

"""Multilingual voice synthesis for welcome, pre-attempt, coaching, and outro audio.

Uses Gemini 3.8 Flash-Lite TTS (`gemini-3.8-flash-lite-tts`) on Gemini Platform
to synthesize charismatic, natural coaching audio across 13 supported languages.
"""

import os
import random

from dotenv import load_dotenv
from google import genai
from tenacity import retry, stop_after_attempt, wait_random_exponential

from agent_runtime_utils import clean_feedback_text
from firestore_utils import db
from gcs_utils import upload_file_to_gcs
import tts_lang_manager as tts_langs

load_dotenv()

aclient = genai.Client(
    enterprise=True,
    project=os.getenv("PROJECT_ID"),
    location="global",
).aio

WELCOME_MESSAGES_BY_LANG = {
    "Swedish": tts_langs.swedish_welcome_messages,
    "Norwegian": tts_langs.norwegian_welcome_messages,
    "Danish": tts_langs.danish_welcome_messages,
    "Polish": tts_langs.polish_welcome_messages,
    "German": tts_langs.german_welcome_messages,
    "Spanish": tts_langs.spanish_welcome_messages,
    "French": tts_langs.french_welcome_messages,
    "Arabic": tts_langs.arabic_welcome_messages,
    "Ukrainian": tts_langs.ukrainian_welcome_messages,
    "Italian": tts_langs.italian_welcome_messages,
    "Japanese": tts_langs.japanese_welcome_messages,
    "Portuguese": tts_langs.portuguese_welcome_messages,
}

PRE_ATTEMPT_CONFIG_BY_LANG = {
    "Swedish": (
        {"top_right": "övre högra", "top_left": "övre vänstra", "bottom_right": "nedre högra", "bottom_left": "nedre vänstra"},
        tts_langs.swedish_pre_attempt_messages,
    ),
    "Norwegian": (
        {"top_right": "øverste høyre", "top_left": "øverste venstre", "bottom_right": "nederste høyre", "bottom_left": "nederste venstre"},
        tts_langs.norwegian_pre_attempt_messages,
    ),
    "Danish": (
        {"top_right": "øverste højre", "top_left": "øverste venstre", "bottom_right": "nederste højre", "bottom_left": "nederste venstre"},
        tts_langs.danish_pre_attempt_messages,
    ),
    "Polish": (
        {"top_right": "górny prawy", "top_left": "górny lewy", "bottom_right": "dolny prawy", "bottom_left": "dolny lewy"},
        tts_langs.polish_pre_attempt_messages,
    ),
    "German": (
        {"top_right": "oben rechts", "top_left": "oben links", "bottom_right": "unten rechts", "bottom_left": "unten links"},
        tts_langs.german_pre_attempt_messages,
    ),
    "Spanish": (
        {"top_right": "arriba a la derecha", "top_left": "arriba a la izquierda", "bottom_right": "abajo a la derecha", "bottom_left": "abajo a la izquierda"},
        tts_langs.spanish_pre_attempt_messages,
    ),
    "French": (
        {"top_right": "en haut à droite", "top_left": "en haut à gauche", "bottom_right": "en bas à droite", "bottom_left": "en bas à gauche"},
        tts_langs.french_pre_attempt_messages,
    ),
    "Arabic": (
        {"top_right": "العلوي الأيمن", "top_left": "العلوي الأيسر", "bottom_right": "السفلي الأيمن", "bottom_left": "السفلي الأيسر"},
        tts_langs.arabic_pre_attempt_messages,
    ),
    "Ukrainian": (
        {"top_right": "правий верхній", "top_left": "лівий верхній", "bottom_right": "правий нижній", "bottom_left": "лівий нижній"},
        tts_langs.ukrainian_pre_attempt_messages,
    ),
    "Italian": (
        {"top_right": "in alto a destra", "top_left": "in alto a sinistra", "bottom_right": "in basso a destra", "bottom_left": "in basso a sinistra"},
        tts_langs.italian_pre_attempt_messages,
    ),
    "Japanese": (
        {"top_right": "右上", "top_left": "左上", "bottom_right": "右下", "bottom_left": "左下"},
        tts_langs.japanese_pre_attempt_messages,
    ),
    "Portuguese": (
        {"top_right": "canto superior direito", "top_left": "canto superior esquerdo", "bottom_right": "canto inferior direito", "bottom_left": "canto inferior esquerdo"},
        tts_langs.portuguese_pre_attempt_messages,
    ),
}

OUTRO_MESSAGES_BY_LANG = {
    "Swedish": tts_langs.swedish_outro_messages,
    "Danish": tts_langs.danish_outro_messages,
    "Norwegian": tts_langs.norwegian_outro_messages,
    "Polish": tts_langs.polish_outro_messages,
    "German": tts_langs.german_outro_messages,
    "Spanish": tts_langs.spanish_outro_messages,
    "French": tts_langs.french_outro_messages,
    "Arabic": tts_langs.arabic_outro_messages,
    "Ukrainian": tts_langs.ukrainian_outro_messages,
    "Italian": tts_langs.italian_outro_messages,
    "Japanese": tts_langs.japanese_outro_messages,
    "Portuguese": tts_langs.portuguese_outro_messages,
}


class TtsAudio:
    """Wrapper invoking Gemini 3.8 Flash-Lite TTS with a supportive football coach persona."""

    def __init__(self, contents: str):
        self.contents = contents

    async def generate_audio(self) -> bytes:
        style = (
            "Read as if you are a charismatic, supportive, and grounded Football/Soccer Coach. "
            "If the text is in English, use a natural British accent."
        )
        response = await aclient.models.generate_content(
            model="gemini-3.8-flash-lite-tts",
            contents=[
                {
                    "role": "user",
                    "parts": [{"text": self.contents, "speech_metadata": {"style": style}}],
                }
            ],
            config={
                "response_modalities": ["AUDIO"],
                "speech_config": {"voice_config": {"voice": "Alnilam"}},
            },
        )
        return response.candidates[0].content.parts[0].inline_data.data


@retry(wait=wait_random_exponential(min=2, max=10), stop=stop_after_attempt(3))
async def generate_welcome_audio(event_id: str, player_id: str) -> dict:
    """Synthesizes welcome audio when a player session starts."""
    session_data = db.collection("sessions").document(player_id).get().to_dict() or {}
    event_data = db.collection("events").document(event_id).get().to_dict() or {}
    player_name = session_data.get("player_name") or session_data.get("name") or "player"
    language = event_data.get("language") or "English"

    welcome_messages = WELCOME_MESSAGES_BY_LANG.get(language, tts_langs.english_welcome_messages)
    welcome_message = random.choice(welcome_messages).format(player_name=player_name)

    raw_welcome = await TtsAudio(welcome_message).generate_audio()
    uploaded_intro = upload_file_to_gcs(
        data=raw_welcome,
        request_type="audio",
        player_id=player_id,
        attempt=0,
        event_id=event_id,
        audio_type="welcome",
    )
    return {
        "uploaded_intro_audio": uploaded_intro,
        "intro_text": welcome_message,
        "result": "success",
    }


@retry(wait=wait_random_exponential(min=2, max=10), stop=stop_after_attempt(3))
async def generate_pre_attempt_audio(event_id: str, player_id: str, attempt_no: int) -> dict:
    """Synthesizes target-corner callout audio before an attempt."""
    session_data = db.collection("sessions").document(player_id).get().to_dict() or {}
    event_data = db.collection("events").document(event_id).get().to_dict() or {}
    player_name = session_data.get("player_name") or "player"
    attempt_dict = session_data.get(f"attempt_{attempt_no}")
    if not isinstance(attempt_dict, dict):
        attempt_dict = {}

    raw_target = attempt_dict.get("target")
    language = event_data.get("language") or "English"
    target_map, pre_attempt_messages = PRE_ATTEMPT_CONFIG_BY_LANG.get(
        language, ({}, tts_langs.english_pre_attempt_messages)
    )
    target = target_map[raw_target] if (raw_target and raw_target in target_map) else str(raw_target).replace("_", " ")
    pre_attempt_text = random.choice(pre_attempt_messages).format(
        player_name=player_name, attempt_no=attempt_no, target=target
    )

    raw_pre_attempt = await TtsAudio(pre_attempt_text).generate_audio()
    uploaded_pre_attempt_audio = upload_file_to_gcs(
        data=raw_pre_attempt,
        request_type="audio",
        player_id=player_id,
        attempt=attempt_no,
        event_id=event_id,
        audio_type="pre_attempt_audio",
    )
    return {
        "uploaded_pre_attempt_audio": uploaded_pre_attempt_audio,
        "pre_attempt_text": pre_attempt_text,
        "result": "success",
    }


@retry(wait=wait_random_exponential(min=2, max=10), stop=stop_after_attempt(3))
async def generate_outro_audio(event_id: str, player_id: str) -> dict:
    """Synthesizes session outro audio once the player finishes their attempts."""
    session_doc = db.collection("sessions").document(player_id).get()
    if not session_doc.exists:
        return {"result": "error", "message": f"Player session {player_id} not found in Firestore."}

    session_data = session_doc.to_dict() or {}
    event_data = db.collection("events").document(event_id).get().to_dict() or {}
    player_name = session_data.get("player_name") or session_data.get("name") or "player"
    language = event_data.get("language") or "English"

    outro_messages = OUTRO_MESSAGES_BY_LANG.get(language, tts_langs.english_outro_messages)
    outro_text = random.choice(outro_messages).format(player_name=player_name)

    raw_outro = await TtsAudio(outro_text).generate_audio()
    uploaded_outro = upload_file_to_gcs(
        data=raw_outro,
        request_type="audio",
        player_id=player_id,
        attempt="N/A",
        event_id=event_id,
        audio_type="outro",
    )
    return {
        "uploaded_outro_audio": uploaded_outro,
        "outro_text": outro_text,
        "result": "success",
    }


@retry(wait=wait_random_exponential(min=2, max=10), stop=stop_after_attempt(3))
async def generate_feedback_audio(event_id: str, player_id: str, attempt_no: int) -> dict:
    """Synthesizes spoken coaching feedback for a completed attempt (idempotent if cached)."""
    player_ref = db.collection("sessions").document(player_id)
    player_doc = player_ref.get()
    if not player_doc.exists:
        return {"result": "error", "message": f"Player session {player_id} not found in Firestore."}

    session_data = player_doc.to_dict() or {}
    if not event_id:
        event_id = session_data.get("event") or session_data.get("event_id")

    try:
        att_num = int(float(attempt_no)) if attempt_no is not None else 1
    except (ValueError, TypeError):
        att_num = attempt_no

    attempt_data = session_data.get(f"attempt_{att_num}")
    if not isinstance(attempt_data, dict):
        attempt_data = {}

    existing_audio = attempt_data.get("coaching_audio")
    if existing_audio and attempt_data.get("tts_generated"):
        return {
            "uploaded_feedback_audio": existing_audio,
            "result": "success",
            "cached": True,
        }

    feedback = attempt_data.get("feedback")
    if not feedback and isinstance(attempt_data.get("0"), dict):
        feedback = attempt_data["0"].get("feedback")
    feedback = clean_feedback_text(feedback)

    if not feedback:
        return {"result": "error", "message": f"No coaching feedback text found for attempt {att_num}."}

    player_ref.set({f"attempt_{att_num}": {"tts_status": "generating"}}, merge=True)
    raw_coaching = await TtsAudio(feedback).generate_audio()
    uploaded_feedback = upload_file_to_gcs(
        data=raw_coaching,
        request_type="audio",
        player_id=player_id,
        attempt=att_num,
        event_id=event_id,
        audio_type="coaching_audio",
    )
    return {
        "uploaded_feedback_audio": uploaded_feedback,
        "result": "success",
    }
