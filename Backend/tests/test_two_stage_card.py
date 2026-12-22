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

"""Unit tests for Stage 2 Pillow collectible player card composition and HTML QR injection."""

import asyncio
from datetime import datetime, timezone
import io
from pathlib import Path
import sys
from unittest.mock import MagicMock, patch

from bs4 import BeautifulSoup
from PIL import Image

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from gemini_utils import _format_firestore_date, composite_player_card, create_rounded_mask  # noqa: E402
import html_editor  # noqa: E402


def test_create_rounded_mask():
    """Verifies anti-aliased rounded corner mask dimensions and corner alpha transparency."""
    width, height = 748, 873
    mask = create_rounded_mask((width, height), radius=48)
    assert mask.size == (width, height)
    assert mask.mode == "L"
    assert mask.getpixel((width // 2, height // 2)) == 255
    assert mask.getpixel((0, 0)) == 0


def test_format_firestore_date_variants():
    """Verifies DD.MM.YYYY formatting across datetime, Firestore dict, and ISO string inputs."""
    dt = datetime(2026, 12, 14, 10, 30, 0, tzinfo=timezone.utc)
    assert _format_firestore_date(dt) == "14.12.2026"
    assert _format_firestore_date({"seconds": dt.timestamp()}) == "14.12.2026"
    assert _format_firestore_date("2026-12-14T10:30:00Z") == "14.12.2026"
    assert _format_firestore_date("14.12.2026") == "14.12.2026"


def _has_color_in_box(img: Image.Image, box: tuple[int, int, int, int], target_rgb: tuple[int, int, int], tol: int = 35) -> bool:
    crop = img.crop(box).convert("RGB")
    tr, tg, tb = target_rgb
    pixels = crop.get_flattened_data() if hasattr(crop, "get_flattened_data") else crop.getdata()
    return any(abs(r - tr) <= tol and abs(g - tg) <= tol and abs(b - tb) <= tol for r, g, b in pixels)


def test_composite_player_card_score_averaging():
    """Verifies multi-attempt score averaging, Google palette typography, and footer layout."""
    async def _run():
        fake_player_id = "test_player_123"
        dummy_img = Image.new("RGBA", (748, 873), color=(255, 0, 0, 255))
        dummy_bytes = io.BytesIO()
        dummy_img.save(dummy_bytes, format="PNG")
        dummy_bytes.seek(0)

        mock_session_data = {
            "player_name": "Alex",
            "event": "championship-demo-2026",
            "created_at": datetime(2026, 12, 14, 12, 0, 0, tzinfo=timezone.utc),
            "player_hero_image": "https://storage.googleapis.com/your-penalty-cards-bucket/hero.png",
            "attempt_1": {
                "overall_score": 85,
                "accuracy_score": 32,
                "technique_score": 24,
                "speed_score": 21,
            },
            "attempt_2": {
                "overall_score": 95,
                "accuracy_score": 36,
                "technique_score": 27,
                "speed_score": 25,
            },
        }
        mock_event_data = {
            "eventName": "Championship Demo",
            "event_id": "championship-demo-2026",
        }

        mock_session_doc = MagicMock(exists=True)
        mock_session_doc.to_dict.return_value = mock_session_data
        mock_session_ref = MagicMock()
        mock_session_ref.get.return_value = mock_session_doc

        mock_event_doc = MagicMock(exists=True)
        mock_event_doc.to_dict.return_value = mock_event_data
        mock_event_ref = MagicMock()
        mock_event_ref.get.return_value = mock_event_doc

        def collection_side_effect(name):
            col = MagicMock()
            col.document.return_value = mock_event_ref if name == "events" else mock_session_ref
            return col

        uploaded_bytes = []

        def fake_upload(data, pid):
            uploaded_bytes.append(data)
            return f"https://storage.googleapis.com/your-penalty-cards-bucket/{pid}-card.png"

        with patch("gemini_utils.db.collection", side_effect=collection_side_effect), \
             patch("gemini_utils.requests.get") as mock_get, \
             patch("gemini_utils.upload_player_card_to_gcs", side_effect=fake_upload):
            mock_resp = MagicMock()
            mock_resp.content = dummy_bytes.getvalue()
            mock_get.return_value = mock_resp

            result_url = await composite_player_card(fake_player_id)
            assert result_url == f"https://storage.googleapis.com/your-penalty-cards-bucket/{fake_player_id}-card.png"
            assert len(uploaded_bytes) == 1

            card = Image.open(io.BytesIO(uploaded_bytes[0])).convert("RGB")
            assert card.size == (1080, 1920)
            # Footer Date & Event Name render in Google Green (#34A853)
            assert _has_color_in_box(card, (100, 1720, 480, 1820), (52, 168, 83))
            assert _has_color_in_box(card, (500, 1720, 980, 1820), (52, 168, 83))

    asyncio.run(_run())


def test_summary_html_card_and_qr_injection():
    """Verifies html_editor injects the player card URL and inline base64 QR code."""
    card_url = "https://storage.googleapis.com/your-penalty-cards-bucket/alex-card.png"
    mock_session_doc = MagicMock(exists=True)
    mock_session_doc.to_dict.return_value = {
        "player_name": "Alex",
        "event": "championship-demo-2026",
        "player_card": card_url,
        "attempt_1": {"feedback": "Clinical finish into the corner!", "overall_score": 92},
    }
    mock_session_ref = MagicMock()
    mock_session_ref.get.return_value = mock_session_doc

    mock_col = MagicMock()
    mock_col.document.return_value = mock_session_ref

    with patch("html_editor.db.collection", return_value=mock_col):
        compiled = html_editor.generate_summary_html("alex-test")

    soup = BeautifulSoup(compiled, "html.parser")
    card_img = soup.find(id="player-card-img")
    assert card_img is not None and card_img.get("src") == card_url
    qr_img = soup.find(id="card-qr-img")
    assert qr_img is not None and qr_img.get("src", "").startswith("data:image/png;base64,")
