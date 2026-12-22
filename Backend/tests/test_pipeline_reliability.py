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

"""Unit tests for FFmpeg filter chaining, dual-camera grace windows, and pipeline readiness evaluators."""

import inspect
from pathlib import Path
import sys
import types as py_types
import unittest
from unittest.mock import MagicMock

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import video_utils  # noqa: E402


def _install_mock_cloud_deps():
    """Installs lightweight module stubs only when Google Cloud SDKs are absent in local CI."""
    if "firebase_admin" not in sys.modules:
        fa = py_types.ModuleType("firebase_admin")
        fa._apps = ["mock"]
        fa.firestore = MagicMock()
        fa.credentials = MagicMock()
        sys.modules["firebase_admin"] = fa
    if "google.cloud.storage" not in sys.modules:
        google_mod = sys.modules.setdefault("google", py_types.ModuleType("google"))
        cloud_mod = sys.modules.setdefault("google.cloud", py_types.ModuleType("google.cloud"))
        storage_mod = py_types.ModuleType("google.cloud.storage")
        storage_mod.Client = MagicMock()
        cloud_mod.storage = storage_mod
        google_mod.cloud = cloud_mod
        sys.modules["google.cloud.storage"] = storage_mod
    if "google.genai" not in sys.modules:
        google_mod = sys.modules.setdefault("google", py_types.ModuleType("google"))
        genai_mod = py_types.ModuleType("google.genai")
        genai_mod.Client = MagicMock()
        genai_mod.types = MagicMock()
        google_mod.genai = genai_mod
        sys.modules["google.genai"] = genai_mod
    if "google.auth" not in sys.modules:
        google_mod = sys.modules.setdefault("google", py_types.ModuleType("google"))
        auth_mod = py_types.ModuleType("google.auth")
        transport_mod = py_types.ModuleType("google.auth.transport")
        requests_mod = py_types.ModuleType("google.auth.transport.requests")
        requests_mod.AuthorizedSession = MagicMock()
        auth_mod.default = MagicMock(return_value=(MagicMock(), "mock-project"))
        google_mod.auth = auth_mod
        sys.modules["google.auth"] = auth_mod
        sys.modules["google.auth.transport"] = transport_mod
        sys.modules["google.auth.transport.requests"] = requests_mod
    for pkg in ("dotenv", "tenacity", "bs4", "cv2", "PIL", "qrcode", "requests", "fastapi", "fastapi.middleware.cors", "uvicorn"):
        if pkg not in sys.modules:
            try:
                __import__(pkg)
            except ImportError:
                mod = py_types.ModuleType(pkg)
                if pkg == "dotenv":
                    mod.load_dotenv = lambda *a, **k: None
                elif pkg == "tenacity":
                    mod.retry = lambda *a, **k: (lambda fn: fn)
                    mod.wait_random_exponential = MagicMock()
                    mod.stop_after_attempt = MagicMock()
                elif pkg == "bs4":
                    mod.BeautifulSoup = MagicMock()
                elif pkg == "PIL":
                    mod.Image = MagicMock()
                    mod.ImageDraw = MagicMock()
                    mod.ImageFont = MagicMock()
                elif pkg == "fastapi":
                    class _DummyApp:
                        def __init__(self, *a, **k): pass
                        def add_middleware(self, *a, **k): pass
                        def get(self, *a, **k): return lambda fn: fn
                        def post(self, *a, **k): return lambda fn: fn
                        def delete(self, *a, **k): return lambda fn: fn
                    mod.FastAPI = _DummyApp
                    mod.Form = lambda *a, **k: None
                    mod.File = lambda *a, **k: None
                    mod.UploadFile = object
                    mod.BackgroundTasks = object
                    mod.HTTPException = Exception
                elif pkg == "fastapi.middleware.cors":
                    mod.CORSMiddleware = object
                sys.modules[pkg] = mod


_install_mock_cloud_deps()

import firestore_utils  # noqa: E402
import main as backend_main  # noqa: E402


class TestVideoUtilsAtempo(unittest.TestCase):
    def test_atempo_valid_single_and_chained_stages(self):
        for factor in (0.50, 0.40, 0.25, 0.80, 1.0, 2.5):
            chain = video_utils.build_atempo_filter(factor)
            stages = [float(part.split("=")[1]) for part in chain.split(",")]
            product = 1.0
            for s in stages:
                self.assertGreaterEqual(s, 0.5)
                self.assertLessEqual(s, 2.0)
                product *= s
            self.assertAlmostEqual(product, factor, places=4)

        self.assertEqual(video_utils.build_atempo_filter(0.50), "atempo=0.5")
        self.assertEqual(video_utils.build_atempo_filter(0.40), "atempo=0.5,atempo=0.8")


class TestFinalCompletedAttempts(unittest.TestCase):
    def test_one_shot_with_preinitialized_attempt_2(self):
        session_data = {
            "status": "ready",
            "current_attempt": 2,
            "attempt_1": {"target": "top_left", "shot_video_uploaded": True, "player_video_uploaded": True},
            "attempt_2": {"target": "bottom_right"},
        }
        self.assertEqual(firestore_utils.compute_final_completed_attempts(session_data), 1)

    def test_one_shot_ended_immediately_while_upload_in_flight(self):
        session_data = {
            "status": "recorded",
            "current_attempt": 1,
            "attempt_1": {"target": "top_left"},
        }
        self.assertEqual(firestore_utils.compute_final_completed_attempts(session_data, previous_status="recorded"), 1)

    def test_two_shots_with_preinitialized_attempt_3(self):
        session_data = {
            "status": "ready",
            "current_attempt": 3,
            "attempt_1": {"target": "top_left", "shot_video_url": "https://example.com/1.mp4"},
            "attempt_2": {"target": "bottom_right", "player_video_url": "https://example.com/2.mp4"},
            "attempt_3": {"target": "top_right"},
        }
        self.assertEqual(firestore_utils.compute_final_completed_attempts(session_data), 2)

    def test_three_shots_completed(self):
        session_data = {
            "status": "recorded",
            "current_attempt": 3,
            "attempt_1": {"shot_video_uploaded": True},
            "attempt_2": {"shot_video_uploaded": True},
            "attempt_3": {"shot_video_uploaded": True},
        }
        self.assertEqual(firestore_utils.compute_final_completed_attempts(session_data), 3)


class TestReadinessEvaluators(unittest.TestCase):
    def test_dual_camera_grace_window_waits_for_second_camera(self):
        t0 = 1000.0
        session = {
            "status": "recorded",
            "attempt_1": {
                "player_video_uploaded": True,
                "shot_video_uploaded": False,
                "first_video_uploaded_at": t0,
            },
        }
        ev_early = backend_main.evaluate_attempt_readiness(session, 1, grace_seconds=8.0, now=t0 + 2.0)
        self.assertFalse(ev_early["ready_for_analysis"])
        self.assertTrue(ev_early["needs_grace_recheck"])
        self.assertAlmostEqual(ev_early["grace_remaining"], 6.0)

        ev_late = backend_main.evaluate_attempt_readiness(session, 1, grace_seconds=8.0, now=t0 + 9.0)
        self.assertTrue(ev_late["ready_for_analysis"])
        self.assertFalse(ev_late["needs_grace_recheck"])

        session["attempt_1"]["shot_video_uploaded"] = True
        ev_both = backend_main.evaluate_attempt_readiness(session, 1, grace_seconds=8.0, now=t0 + 1.0)
        self.assertTrue(ev_both["ready_for_analysis"])
        self.assertFalse(ev_both["needs_grace_recheck"])

    def test_report_ready_when_all_criteria_met(self):
        session = {
            "status": "ended",
            "final_completed_attempts": 1,
            "player_card_ready": True,
            "player_card": "https://example.com/card.png",
            "attempt_1": {
                "shot_video_uploaded": True,
                "player_video_uploaded": True,
                "feedback_generated": True,
                "score_generated": True,
                "tts_generated": True,
                "feedback": "Clean instep strike.",
                "overall_score": 88,
                "coaching_audio": "https://example.com/audio.wav",
            },
        }
        res = backend_main.evaluate_report_readiness(session)
        self.assertTrue(res["ready_to_compile"])
        self.assertEqual(res["missing_assets"], [])

    def test_graceful_degradation_on_tts_and_card_failure(self):
        session = {
            "status": "ended",
            "final_completed_attempts": 1,
            "player_card_status": "failed",
            "attempt_1": {
                "shot_video_uploaded": True,
                "player_video_uploaded": True,
                "feedback_generated": True,
                "score_generated": True,
                "tts_status": "failed",
                "feedback": "Good strike.",
                "overall_score": 80,
            },
        }
        res = backend_main.evaluate_report_readiness(session)
        self.assertTrue(res["ready_to_compile"])
        self.assertFalse(res["has_fatal_failure"])

    def test_fatal_analysis_failure_blocks_compile_and_reports_missing(self):
        session = {
            "status": "ended",
            "final_completed_attempts": 1,
            "player_card_ready": True,
            "attempt_1": {
                "shot_video_uploaded": True,
                "player_video_uploaded": True,
                "analysis_status": "failed",
            },
        }
        res = backend_main.evaluate_report_readiness(session)
        self.assertFalse(res["ready_to_compile"])
        self.assertTrue(res["has_fatal_failure"])
        self.assertIn("Attempt 1 AI analysis (failed)", res["missing_assets"])

    def test_single_shot_camera_without_player_video_does_not_block_on_card(self):
        session = {
            "status": "ended",
            "final_completed_attempts": 1,
            "player_card_status": "pending",
            "player_card_ready": False,
            "attempt_1": {
                "shot_video_uploaded": True,
                "player_video_uploaded": False,
                "first_video_uploaded_at": 100.0,
                "feedback_generated": True,
                "score_generated": True,
                "tts_generated": True,
                "feedback": "Clean low shot.",
                "overall_score": 84,
                "coaching_audio": "https://example.com/audio.wav",
            },
        }
        res = backend_main.evaluate_report_readiness(session, grace_seconds=8.0, now=110.0)
        self.assertTrue(res["card_settled"])
        self.assertFalse(res["needs_card"])
        self.assertTrue(res["ready_to_compile"])

    def test_call_runtime_agent_has_background_tasks_param(self):
        sig = inspect.signature(backend_main.call_runtime_agent)
        self.assertIn("background_tasks", sig.parameters)

    def test_agent_build_shot_video_part_uses_video_metadata(self):
        agent_path = BACKEND_DIR.parent / "Agent" / "agent.py"
        src = agent_path.read_text(encoding="utf-8")
        self.assertIn("def build_shot_video_part", src)
        self.assertIn("VideoMetadata(fps=fps)", src)
        self.assertIn("build_shot_video_part(shot_uri, fps=15.0)", src)

    def test_card_metric_scaling_to_100(self):
        import gemini_utils
        self.assertEqual(gemini_utils.scale_card_metrics(40, 30, 30), (100, 100, 100))
        self.assertEqual(gemini_utils.scale_card_metrics(28, 24, 21), (70, 80, 70))
        self.assertEqual(gemini_utils.scale_card_metrics(50, 35, -5), (100, 100, 0))


if __name__ == "__main__":
    unittest.main()
