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

"""Unit tests for Pydantic trajectory schemas and summarizer prompt formatting."""

from pathlib import Path
import sys

TESTS_DIR = Path(__file__).resolve().parent
BACKEND_DIR = TESTS_DIR.parent
AGENT_DIR = BACKEND_DIR.parent / "Agent"

for p in (str(AGENT_DIR), str(BACKEND_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from agent import (  # noqa: E402
    AccuracyAnalysis,
    CoachingSummary,
    prepare_summarizer_input,
)


def test_accuracy_analysis_schema():
    """Verifies TrajectoryAnalysis / AccuracyAnalysis structured schema validation."""
    aa = AccuracyAnalysis(
        ball_elevation="ground_turf",
        lateral_direction="wide_left_outside_post",
        final_ball_motion="continued_wide_outside_frame",
        net_contact_type="missed_wide_outside_frame",
        landing_zone="miss_low_left",
        is_direct_target_hit=False,
        feedback="The kick stayed low along the turf and drifted wide to the bottom left past the goal post.",
    )
    assert aa.ball_elevation == "ground_turf"
    assert aa.lateral_direction == "wide_left_outside_post"
    assert aa.final_ball_motion == "continued_wide_outside_frame"
    assert aa.landing_zone == "miss_low_left"
    assert aa.is_direct_target_hit is False


def test_prepare_summarizer_input():
    """Verifies aggregated specialist context and strict coaching alignment rules."""
    node_input = {
        "technique_agent": {
            "feedback": "Balanced approach run-up and firm plant foot alongside the ball."
        },
        "speed_agent": {
            "feedback": "Solid shot power clocked at 54.5 MPH.",
            "top_speed_mph": 54.5,
        },
        "accuracy_agent": {
            "ball_elevation": "ground_turf",
            "lateral_direction": "wide_left_outside_post",
            "net_contact_type": "missed_wide_outside_frame",
            "landing_zone": "miss_low_left",
            "is_direct_target_hit": False,
            "feedback": "The ball traveled along the turf and missed wide left past the post.",
        },
    }

    prompt = prepare_summarizer_input(node_input)
    assert "Observed Ball Elevation: ground_turf" in prompt
    assert "Observed Lateral Direction: wide_left_outside_post" in prompt
    assert "Deduced Landing Zone: miss_low_left" in prompt
    assert "Direct Target Hit: False" in prompt
    assert "STRICT COACHING ALIGNMENT MANDATE" in prompt


def test_coaching_summary_schema():
    """Verifies CoachingSummary schema fields."""
    cs = CoachingSummary(
        feedback="Alex, that strike stayed low and missed wide left.\n\nSquare your hips toward the target corner on follow-through.",
        end_trajectory="miss_low_left",
        top_speed_mph=54.5,
    )
    assert cs.end_trajectory == "miss_low_left"
    assert cs.top_speed_mph == 54.5
