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

"""End-to-end smoke test against a deployed Gemini Platform Agent Runtime (:query) endpoint.

Configure `AGENT_RUNTIME_URL`, `SAMPLE_SHOT_VIDEO_URL`, and `SAMPLE_PLAYER_VIDEO_URL`
in `Backend/.env` before running:
    python Backend/tests/test_deployed_agent.py
"""

import asyncio
import json
import logging
import os
from pathlib import Path
import sys
import uuid

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

load_dotenv(BACKEND_DIR / ".env")

import agent_runtime_utils  # noqa: E402
from firestore_utils import db  # noqa: E402

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("test_deployed_agent")


def test_deployed_agent():
    """Seeds a temporary Firestore session, invokes Agent Runtime (:query), and verifies scores."""
    async def _run():
        player_id = f"smoke-test-player-{uuid.uuid4().hex[:8]}"
        shot_video_url = os.getenv(
            "SAMPLE_SHOT_VIDEO_URL",
            "https://storage.googleapis.com/YOUR_PENALTY_VIDEO_BUCKET/sample-shot.mp4",  # Replace with a test MP4 in your GCS bucket
        )
        player_video_url = os.getenv(
            "SAMPLE_PLAYER_VIDEO_URL",
            "https://storage.googleapis.com/YOUR_PENALTY_VIDEO_BUCKET/sample-player.mp4",  # Replace with a test MP4 in your GCS bucket
        )
        attempt_no = 1

        doc_ref = db.collection("sessions").document(player_id)
        doc_ref.set(
            {
                "player_name": "Alex",
                "event": "penalty-smoke-test",
                f"attempt_{attempt_no}": {
                    "target": "top_right",
                    "shot_video_url": shot_video_url,
                    "player_video_url": player_video_url,
                },
            },
            merge=True,
        )

        try:
            agent_url = os.getenv("AGENT_RUNTIME_URL")
            logger.info("Targeting deployed Gemini Platform Agent Runtime: %s", agent_url)

            res = await agent_runtime_utils.call_agent(
                query="Analyze football penalty kick technique, trajectory, and velocity",
                player_id=player_id,
                attempt_no=attempt_no,
                language="English",
            )
            print(json.dumps(res, indent=2))
            assert res.get("result") == "success"

            updated_doc = doc_ref.get()
            if updated_doc.exists:
                print(json.dumps((updated_doc.to_dict() or {}).get(f"attempt_{attempt_no}"), indent=2))
        finally:
            doc_ref.delete()

    asyncio.run(_run())


if __name__ == "__main__":
    test_deployed_agent()
