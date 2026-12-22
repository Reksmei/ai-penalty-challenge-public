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

"""Unit tests for deterministic rebound physics guardrails, center corridor mapping, and retry predicates."""

from pathlib import Path
import sys

TESTS_DIR = Path(__file__).resolve().parent
AGENT_DIR = TESTS_DIR.parent.parent / "Agent"
if str(AGENT_DIR) not in sys.path:
    sys.path.insert(0, str(AGENT_DIR))

from agent import prepare_summarizer_input  # noqa: E402
from agent_utils import is_retryable_agent_error  # noqa: E402


def test_rebound_physics_guardrail_settled_in_net():
    """Verifies that a ball settling inside the goal net overrides a mistaken post-hit label."""
    node_input = {
        "technique_agent": {"feedback": "Clean instep contact and steady plant foot."},
        "speed_agent": {"feedback": "Measured at 56 MPH."},
        "accuracy_agent": {
            "ball_elevation": "ground_turf",
            "lateral_direction": "left_third_inside_net",
            "final_ball_motion": "settled_inside_goal_net",
            "net_contact_type": "entered_net_mesh",
            "landing_zone": "hit_left_post_low",
            "is_direct_target_hit": True,
            "feedback": "Ball nestled in the bottom left mesh.",
        },
    }

    result = prepare_summarizer_input(node_input)
    assert "Deduced Landing Zone: bottom_left" in result
    assert "Post/Crossbar Strike: False" in result
    assert "hit_left_post_low" not in result


def test_rebound_physics_guardrail_true_post_rebound():
    """Verifies that a ball physically rebounding outward off the upright remains a post strike."""
    node_input = {
        "technique_agent": {"feedback": "Solid plant foot and locked ankle."},
        "speed_agent": {"feedback": "Measured at 58 MPH."},
        "accuracy_agent": {
            "ball_elevation": "low_knee_height",
            "lateral_direction": "wide_left_outside_post",
            "final_ball_motion": "rebounded_outward_away_from_goal",
            "net_contact_type": "struck_left_post",
            "landing_zone": "hit_left_post_low",
            "is_direct_target_hit": False,
            "feedback": "Ball ricocheted outward off the front of the left post.",
        },
    }

    result = prepare_summarizer_input(node_input)
    assert "Deduced Landing Zone: hit_left_post_low" in result
    assert "Post/Crossbar Strike: True" in result


def test_center_corridor_disambiguation():
    """Verifies that shots down the central 21%-79% corridor map to bottom_center."""
    node_input = {
        "technique_agent": {"feedback": "Clean laces strike."},
        "speed_agent": {"feedback": "Clocked at 51 MPH."},
        "accuracy_agent": {
            "ball_elevation": "ground_turf",
            "lateral_direction": "center_corridor",
            "final_ball_motion": "settled_inside_goal_net",
            "net_contact_type": "entered_net_mesh",
            "landing_zone": "bottom_left",
            "is_direct_target_hit": False,
            "feedback": "Shot went straight down the middle into the central netting.",
        },
    }

    result = prepare_summarizer_input(node_input)
    assert "Deduced Landing Zone: bottom_center" in result
    assert "CENTER CORRIDOR OBJECTIVITY" in result
    assert "Post/Crossbar Strike: False" in result


def test_is_retryable_agent_error():
    """Verifies transient 429/503 rate-limit detection vs deterministic 404/ValueError."""
    assert is_retryable_agent_error(Exception("429 Resource has been exhausted.")) is True
    assert is_retryable_agent_error(Exception("google.api_core.exceptions.ResourceExhausted: 429 Quota exceeded")) is True
    assert is_retryable_agent_error(Exception("Rate limit reached")) is True
    assert is_retryable_agent_error(Exception("Too Many Requests")) is True
    assert is_retryable_agent_error(Exception("503 Service Temporarily Unavailable")) is True

    assert is_retryable_agent_error(ValueError("Player alex-123 not found")) is False
    assert is_retryable_agent_error(Exception("404 Document not found")) is False
