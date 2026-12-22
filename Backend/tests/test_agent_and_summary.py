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

"""Integration tests verifying Firestore session HTML report compilation and dynamic tab pruning.

Requires active Google Cloud / Firestore credentials (`PROJECT_ID` and `FIRESTORE_ID` in `Backend/.env`).
"""

import asyncio
import os
from pathlib import Path
import sys
import uuid

from bs4 import BeautifulSoup
import pytest

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import agent_runtime_utils  # noqa: E402
from firestore_utils import db  # noqa: E402
import html_editor  # noqa: E402


@pytest.fixture
def sample_player_video_url():
    return os.getenv(
        "SAMPLE_PLAYER_VIDEO_URL",
        "https://storage.googleapis.com/YOUR_PENALTY_VIDEO_BUCKET/sample-player.mp4",  # Replace with a test MP4 in your GCS bucket
    )


@pytest.fixture
def sample_shot_video_url():
    return os.getenv(
        "SAMPLE_SHOT_VIDEO_URL",
        "https://storage.googleapis.com/YOUR_PENALTY_VIDEO_BUCKET/sample-shot.mp4",  # Replace with a test MP4 in your GCS bucket
    )


def test_agent_call_and_summary_copy_editing(sample_player_video_url, sample_shot_video_url):
    """Tests 3-attempt HTML summary compilation (and optional live Agent Runtime invocation)."""
    async def _run():
        player_id = f"test-player-full-{uuid.uuid4().hex[:8]}"
        doc_ref = db.collection("sessions").document(player_id)
        doc_ref.set(
            {
                "player_name": "TestPlayerFull",
                "event": "test-event-cup",
                "status": "ended",
                "total_attempts": 3,
                "attempt_1": {
                    "target": "top_right",
                    "shot_video_url": sample_shot_video_url,
                    "player_video_url": sample_player_video_url,
                    "feedback": "Clean instep strike into the upper right corner.",
                    "overall_score": 88,
                },
                "attempt_2": {
                    "target": "top_left",
                    "shot_video_url": sample_shot_video_url,
                    "player_video_url": sample_player_video_url,
                    "feedback": "Strong driven kick into the upper left pocket.",
                    "overall_score": 92,
                },
                "attempt_3": {
                    "target": "bottom_right",
                    "shot_video_url": sample_shot_video_url,
                    "player_video_url": sample_player_video_url,
                    "feedback": "Low placed finish inside the right post.",
                    "overall_score": 85,
                },
            }
        )

        try:
            agent_url = os.getenv("AGENT_RUNTIME_URL", "")
            if agent_url and "YOUR_" not in agent_url and "YOUR_" not in sample_shot_video_url:
                res = await agent_runtime_utils.call_agent(
                    query="Analyze football penalty kick technique, trajectory, and velocity",
                    player_id=player_id,
                    attempt_no=1,
                )
                assert res.get("result") == "success", f"Agent call failed: {res}"

            compiled_html = html_editor.generate_summary_html(player_id)
            assert compiled_html, "Failed to generate summary HTML"

            soup = BeautifulSoup(compiled_html, "html.parser")
            assert "3 attempts" in soup.find("p").get_text()
            buttons = soup.find_all("button", class_="tab-btn")
            assert len(buttons) == 3
            assert "active" in buttons[0]["class"]
        finally:
            doc_ref.delete()

    asyncio.run(_run())


def test_session_ended_after_1_attempt(sample_player_video_url, sample_shot_video_url):
    """Verifies unplayed tabs 2 and 3 are pruned when a session ends after 1 attempt."""
    player_id = f"test-player-1att-{uuid.uuid4().hex[:8]}"
    doc_ref = db.collection("sessions").document(player_id)
    doc_ref.set(
        {
            "player_name": "OneAttemptPlayer",
            "event": "test-event",
            "status": "ended",
            "total_attempts": 1,
            "current_attempt": 2,
            "attempt_1": {
                "target": "top_right",
                "shot_video_url": sample_shot_video_url,
                "player_video_url": sample_player_video_url,
                "feedback": "Solid first penalty strike.",
                "overall_score": 82,
            },
            "attempt_2": {"target": "bottom_left"},
        }
    )

    try:
        compiled_html = html_editor.generate_summary_html(player_id)
        soup = BeautifulSoup(compiled_html, "html.parser")
        intro_text = soup.find("p").get_text()
        assert "1 attempt" in intro_text
        assert "for your attempt" in intro_text
        assert len(soup.find_all("button", class_="tab-btn")) == 1
        assert len(soup.find_all(class_="tab-content")) == 1
    finally:
        doc_ref.delete()


def test_session_ended_after_2_attempts(sample_player_video_url, sample_shot_video_url):
    """Verifies unplayed tab 3 is pruned when a session ends after 2 attempts."""
    player_id = f"test-player-2att-{uuid.uuid4().hex[:8]}"
    doc_ref = db.collection("sessions").document(player_id)
    doc_ref.set(
        {
            "player_name": "TwoAttemptPlayer",
            "event": "test-event",
            "status": "ended",
            "total_attempts": 2,
            "current_attempt": 3,
            "attempt_1": {
                "target": "top_right",
                "shot_video_url": sample_shot_video_url,
                "player_video_url": sample_player_video_url,
                "feedback": "First penalty feedback.",
                "overall_score": 78,
            },
            "attempt_2": {
                "target": "bottom_right",
                "shot_video_url": sample_shot_video_url,
                "player_video_url": sample_player_video_url,
                "feedback": "Second penalty feedback with improved pace.",
                "overall_score": 86,
            },
            "attempt_3": {"target": "top_left"},
        }
    )

    try:
        compiled_html = html_editor.generate_summary_html(player_id)
        soup = BeautifulSoup(compiled_html, "html.parser")
        assert "2 attempts" in soup.find("p").get_text()
        assert len(soup.find_all("button", class_="tab-btn")) == 2
        assert len(soup.find_all(class_="tab-content")) == 2
    finally:
        doc_ref.delete()
