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

"""Local CLI utility that seeds a sample 3-attempt penalty session and compiles a standalone HTML report."""

import os
from pathlib import Path
import sys

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from firestore_utils import db  # noqa: E402
import html_editor  # noqa: E402


def create_sample_summary() -> Path:
    """Writes a sample 3-attempt player session to Firestore and renders `sample_completed_summary.html`."""
    player_id = "sample-penalty-player-alex"
    sample_shot_video = os.getenv(
        "SAMPLE_SHOT_VIDEO_URL",
        "https://storage.googleapis.com/YOUR_PENALTY_VIDEO_BUCKET/sample-shot.mp4",  # Replace with a test MP4 in your GCS bucket
    )
    sample_player_video = os.getenv(
        "SAMPLE_PLAYER_VIDEO_URL",
        "https://storage.googleapis.com/YOUR_PENALTY_VIDEO_BUCKET/sample-player.mp4",  # Replace with a test MP4 in your GCS bucket
    )

    doc_ref = db.collection("sessions").document(player_id)
    doc_ref.set(
        {
            "player_name": "Alex Morgan",
            "event": "champions-fan-zone-2026",
            "status": "ended",
            "total_attempts": 3,
            "attempt_1": {
                "target": "top_right",
                "end_trajectory": "bottom_center",
                "top_speed_mph": 46.0,
                "shot_video_url": sample_shot_video,
                "player_video_url": sample_player_video,
                "feedback": (
                    "Good power on that opening kick, Alex, though the ball stayed low down the center corridor "
                    "instead of lifting into the top right corner.\n\n"
                    "Plant your non-kicking foot slightly further behind the ball and lean back a touch at contact "
                    "to generate controlled elevation into the upper corner."
                ),
                "overall_score": 78,
            },
            "attempt_2": {
                "target": "top_left",
                "end_trajectory": "top_left",
                "top_speed_mph": 53.0,
                "shot_video_url": sample_shot_video,
                "player_video_url": sample_player_video,
                "feedback": (
                    "Pinpoint execution on Attempt #2, Alex! Your angled approach and locked ankle drove the ball "
                    "cleanly into the top-left corner at 53 MPH.\n\n"
                    "Keep your eyes fixed on the center of the ball through strike impact to repeat that crisp flight."
                ),
                "overall_score": 93,
            },
            "attempt_3": {
                "target": "bottom_right",
                "end_trajectory": "bottom_right",
                "top_speed_mph": 56.0,
                "shot_video_url": sample_shot_video,
                "player_video_url": sample_player_video,
                "feedback": (
                    "Clinical finish to close out the session, Alex! You planted firmly alongside the ball, kept your "
                    "chest over the strike, and rifled a low driven shot right inside the bottom-right post.\n\n"
                    "Outstanding hip rotation and follow-through consistency."
                ),
                "overall_score": 95,
            },
        }
    )

    compiled_html = html_editor.generate_summary_html(player_id)
    sample_file_path = BACKEND_DIR / "sample_completed_summary.html"
    sample_file_path.write_text(compiled_html, encoding="utf-8")
    print(f"Sample completed summary created at: {sample_file_path}")
    return sample_file_path


if __name__ == "__main__":
    create_sample_summary()
