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

"""ADK 2.0 Graph-Based Multi-Agent Workflow for AI Penalty Challenge.

Orchestrates five Gemini Helium agents in a two-tier parallel DAG:
  Tier 1 (Parallel Multimodal Vision):
    - technique_agent  (Player Side Camera @ 4 FPS)
    - speed_agent      (Net-Facing Camera  @ 15 FPS)
    - trajectory_agent (Net-Facing Camera  @ 15 FPS)
  Tier 2 (Parallel Synthesis & Rubric Scoring after JoinNode):
    - summarizer_agent -> writes coaching prose & 3D trajectory to Firestore
    - scores_agent     -> writes calibrated 0-100 component scores to Firestore
"""

import json
import os
from dotenv import load_dotenv
from pydantic import BaseModel, Field
from tenacity import retry, retry_if_exception, stop_after_attempt, wait_random_exponential

load_dotenv()

# Route Google GenAI SDK requests through Gemini Platform global endpoint
os.environ.setdefault("GOOGLE_GENAI_USE_VERTEXAI", "True")
os.environ.setdefault("GOOGLE_CLOUD_LOCATION", "global")

from google.adk.agents import LlmAgent
from google.adk.apps import App
from google.adk.events.event import Event
from google.adk.runners import InMemoryRunner
from google.adk.workflow import JoinNode, Workflow
from google.genai import types

try:
    from .agent_utils import clean_feedback_text, get_db, is_retryable_agent_error
    from .instructions import (
        accuracy_instruction,
        scores_instruction,
        speed_instruction,
        summarizer_instruction,
        technique_instruction,
        trajectory_instruction,
    )
except ImportError:
    from agent_utils import clean_feedback_text, get_db, is_retryable_agent_error
    from instructions import (
        accuracy_instruction,
        scores_instruction,
        speed_instruction,
        summarizer_instruction,
        technique_instruction,
        trajectory_instruction,
    )


# ---------------------------------------------------------------------------
# 1. Structured Output Schemas & Canonical Goal Zones
# ---------------------------------------------------------------------------

VALID_LANDING_ZONES = (
    "top_left", "top_right", "top_center",
    "mid_left", "mid_right", "mid_center",
    "bottom_left", "bottom_right", "bottom_center",
    "hit_left_post_low", "hit_left_post_mid", "hit_left_post_high",
    "hit_right_post_low", "hit_right_post_mid", "hit_right_post_high",
    "hit_crossbar",
    "miss_left_high", "miss_right_high",
    "miss_low_left", "miss_low_right",
    "mid_left_miss", "mid_right_miss",
)

# Maps mistaken post-strike labels back to inside-net zones when the ball settled inside the goal
POST_TO_NET_ZONE_MAP = {
    "hit_left_post_low": "bottom_left",
    "hit_left_post_mid": "mid_left",
    "hit_left_post_high": "top_left",
    "hit_right_post_low": "bottom_right",
    "hit_right_post_mid": "mid_right",
    "hit_right_post_high": "top_right",
    "hit_crossbar": "top_center",
}


class TechniqueAnalysis(BaseModel):
    """Structured biomechanics evaluation from the side-angle player camera."""

    feedback: str = Field(
        description="Detailed analysis of approach run-up, plant foot placement, striking mechanics, posture, and follow-through"
    )


class SpeedAnalysis(BaseModel):
    """Structured velocity evaluation from the net-facing camera."""

    feedback: str = Field(description="Analysis of the speed and power of the shot in 2 sentences")
    top_speed_mph: float = Field(default=50.0, description="Estimated top shot speed in MPH from real-time 1.0x video")


class TrajectoryAnalysis(BaseModel):
    """Structured flight path and landing-zone classification across 22 canonical goal zones."""

    ball_elevation: str = Field(
        description="Observed flight height: 'ground_turf', 'low_knee_height', 'mid_chest_height', 'high_crossbar_height', 'over_crossbar'"
    )
    goal_entry_horizontal_percent: int = Field(
        default=50,
        description="Estimated horizontal percentage of goal width where ball crossed goal line: 0% = Left Post, 50% = Dead Center, 100% = Right Post. 0-20% = Left pocket, 21-79% = Broad Center Corridor, 80-100% = Right pocket",
    )
    lateral_direction: str = Field(
        description="Horizontal path from shooter's view: 'wide_left_outside_post', 'left_third_inside_net', 'center_corridor', 'right_third_inside_net', 'wide_right_outside_post'"
    )
    final_ball_motion: str = Field(
        default="settled_inside_goal_net",
        description="Final trajectory vector: 'settled_inside_goal_net', 'rebounded_outward_away_from_goal', 'continued_wide_outside_frame'",
    )
    net_contact_type: str = Field(
        description="'entered_net_mesh', 'struck_left_post', 'struck_right_post', 'struck_crossbar', 'missed_wide_outside_frame', 'stopped_short'"
    )
    landing_zone: str = Field(
        description="Observed landing spot from the 22 canonical zones. If final_ball_motion is 'settled_inside_goal_net', it MUST be an inside-net zone and NEVER a post strike."
    )
    is_direct_target_hit: bool = Field(
        default=False,
        description="True if the shot hit the assigned target quadrant directly inside the goal net, False otherwise",
    )
    feedback: str = Field(description="Analysis of the trajectory, lateral direction, elevation, and landing spot in 2 sentences.")


# Backwards-compatible alias used by unit tests
AccuracyAnalysis = TrajectoryAnalysis


class CoachingSummary(BaseModel):
    """Synthesized two-paragraph player coaching feedback and canonical trajectory metadata."""

    feedback: str = Field(
        description="2 structured paragraphs of plain-text coaching feedback calibrated to the shot outcome, with zero score numbers."
    )
    end_trajectory: str = Field(description="Observed landing spot from one of the 22 canonical zones.")
    top_speed_mph: float = Field(default=70.0, description="Estimated shot top speed in MPH")


class ShotScore(BaseModel):
    """Component and overall rubric scores (Accuracy /40 + Technique /30 + Speed /30 = /100)."""

    accuracy_score: int = Field(default=30, description="Accuracy score (0-40 points)")
    technique_score: int = Field(default=24, description="Technique score (0-30 points)")
    speed_score: int = Field(default=24, description="Speed & Power score (0-30 points)")
    overall_score: int = Field(description="Exact sum of accuracy_score + technique_score + speed_score from 0 to 100")
    reasoning: str = Field(description="1-2 sentences explaining the point breakdown and overall score calculation")


# ---------------------------------------------------------------------------
# 2. Multimodal Video Part Builders & Camera Isolation Callback
# ---------------------------------------------------------------------------


def build_video_part(video_uri: str, fps: float = 15.0) -> types.Part:
    """Builds a Gemini multimodal video Part with explicit VideoMetadata FPS sampling."""
    if hasattr(types, "VideoMetadata") and hasattr(types, "FileData"):
        try:
            return types.Part(
                file_data=types.FileData(file_uri=video_uri, mime_type="video/mp4"),
                video_metadata=types.VideoMetadata(fps=fps),
            )
        except Exception as exc:
            print(f"Warning: Could not attach VideoMetadata(fps={fps}), falling back to default Part: {exc}")
    return types.Part.from_uri(file_uri=video_uri, mime_type="video/mp4")


def build_shot_video_part(shot_uri: str, fps: float = 15.0) -> types.Part:
    """Builds a high-FPS multimodal video Part (15 FPS default) to capture fast penalty kicks."""
    return build_video_part(shot_uri, fps=fps)


def _make_camera_filter_callback(preferred_camera: str, fps: float):
    """Creates an ADK before_model_callback that isolates an agent to its designated camera feed.

    Why this matters:
      - Sending both orthogonal cameras to trajectory_agent can confuse left/right perspective.
      - Sampling the net-facing camera at 15 FPS captures 3-8 frames across a ~0.25s booth kick,
        whereas body mechanics only require 4 FPS on the side-angle camera.
      - Constructs fresh Content objects per agent so parallel specialists never mutate shared state.
    """

    def _filter_video_for_specialist(callback_context, llm_request):
        state = getattr(callback_context, "state", None) or {}
        player_uri = state.get("player_video_uri")
        shot_uri = state.get("shot_video_uri")

        if preferred_camera == "player":
            selected_uri = player_uri or shot_uri
            selected_label = (
                "[Player Side Camera Video - Real-Time 1.0x Biomechanics & Stance]:\n"
                if player_uri
                else "[Net Facing Camera Video - Fallback View]:\n"
            )
        else:
            selected_uri = shot_uri or player_uri
            selected_label = (
                f"[Net Facing Camera Video - Real-Time 1.0x @ {fps:g} FPS]:\n"
                if shot_uri
                else f"[Player Side Camera Video - Fallback View @ {fps:g} FPS]:\n"
            )

        if not selected_uri or not getattr(llm_request, "contents", None):
            return None

        new_contents = []
        attached = False
        for content in llm_request.contents:
            parts = getattr(content, "parts", None) or []
            filtered_parts = []
            had_video = False
            for part in parts:
                file_data = getattr(part, "file_data", None)
                if file_data and str(getattr(file_data, "mime_type", "")).startswith("video/"):
                    had_video = True
                    continue
                text_val = getattr(part, "text", None)
                if isinstance(text_val, str) and (
                    text_val.startswith("[Player Side Camera Video")
                    or text_val.startswith("[Net Facing Camera Video")
                ):
                    continue
                filtered_parts.append(part)

            if had_video and not attached:
                filtered_parts.append(types.Part.from_text(text=selected_label))
                filtered_parts.append(build_video_part(selected_uri, fps=fps))
                attached = True

            new_contents.append(types.Content(role=content.role, parts=filtered_parts))

        llm_request.contents = new_contents
        return None

    return _filter_video_for_specialist


# ---------------------------------------------------------------------------
# 3. Specialist LlmAgent Definitions
# ---------------------------------------------------------------------------

technique_agent = LlmAgent(
    model="gemini-helium",
    name="technique_agent",
    description="Analyzes the technique of a player taking a penalty kick in football/soccer",
    instruction=technique_instruction,
    output_schema=TechniqueAnalysis,
    output_key="technique_analysis",
    before_model_callback=_make_camera_filter_callback("player", fps=4.0),
    generate_content_config=types.GenerateContentConfig(
        thinking_config=types.ThinkingConfig(thinking_level=types.ThinkingLevel.LOW)
    ),
)

speed_agent = LlmAgent(
    model="gemini-helium",
    name="speed_agent",
    description="Analyzes shot velocity and power from the net-facing camera",
    instruction=speed_instruction,
    output_schema=SpeedAnalysis,
    output_key="speed_analysis",
    before_model_callback=_make_camera_filter_callback("shot", fps=15.0),
    generate_content_config=types.GenerateContentConfig(
        thinking_config=types.ThinkingConfig(thinking_level=types.ThinkingLevel.MEDIUM)
    ),
)

trajectory_agent = LlmAgent(
    model="gemini-helium",
    name="trajectory_agent",
    description="Tracks physical ball flight path and landing zone from the net-facing camera",
    instruction=trajectory_instruction,
    output_schema=TrajectoryAnalysis,
    output_key="trajectory_analysis",
    before_model_callback=_make_camera_filter_callback("shot", fps=15.0),
    generate_content_config=types.GenerateContentConfig(
        thinking_config=types.ThinkingConfig(thinking_level=types.ThinkingLevel.MEDIUM)
    ),
)

# Backwards-compatible alias
accuracy_agent = trajectory_agent

summarizer_agent = LlmAgent(
    model="gemini-helium",
    name="summarizer_agent",
    description="Synthesizes personalized two-paragraph penalty kick coaching feedback",
    instruction=summarizer_instruction,
    output_schema=CoachingSummary,
    output_key="coaching_summary",
    generate_content_config=types.GenerateContentConfig(
        thinking_config=types.ThinkingConfig(thinking_level=types.ThinkingLevel.LOW)
    ),
)

scores_agent = LlmAgent(
    model="gemini-helium",
    name="scores_agent",
    description="Calculates calibrated component and overall shot scores (0-100)",
    instruction=scores_instruction,
    output_schema=ShotScore,
    output_key="shot_score",
    generate_content_config=types.GenerateContentConfig(
        thinking_config=types.ThinkingConfig(thinking_level=types.ThinkingLevel.LOW)
    ),
)


# ---------------------------------------------------------------------------
# 4. Deterministic Physics Guardrails & Workflow Middleware Nodes
# ---------------------------------------------------------------------------


def _get_field(obj, key: str, default=None):
    """Safely reads a field from either a dict or a Pydantic model instance."""
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default) if obj is not None else default


def _resolve_ground_truth_zone(
    raw_zone: str,
    final_motion: str = "",
    net_contact: str = "",
    lateral_direction: str = "",
    elevation_hint: str = "",
    raw_horizontal_percent=None,
) -> tuple[str, bool, bool, bool, int]:
    """Applies deterministic rebound physics and center-corridor disambiguation to vision output.

    Guardrails enforced:
      1. Rebound Physics: If the ball settled inside the goal net (`settled_inside_goal_net` /
         `entered_net_mesh`), internal net mesh recoil cannot be labeled as a post strike.
      2. Center Corridor (21%-79% width): Shots crossing the central 60% of the goal frame
         are mapped to `*_center` rather than corner pockets.

    Returns:
      (resolved_zone, is_settled_in_net, is_post_hit, is_miss_shot, horizontal_percent)
    """
    zone = str(raw_zone or "").strip()
    motion_str = str(final_motion or "")
    contact_str = str(net_contact or "")
    lateral_str = str(lateral_direction or "")
    elev_str = str(elevation_hint or zone).lower()

    has_explicit_pct = raw_horizontal_percent is not None
    try:
        horiz_pct = int(raw_horizontal_percent) if has_explicit_pct else 50
    except (ValueError, TypeError):
        horiz_pct = 50
        has_explicit_pct = False

    is_settled_in_net = (
        motion_str == "settled_inside_goal_net"
        or contact_str == "entered_net_mesh"
        or "inside" in motion_str.lower()
        or "net" in contact_str.lower()
        or "mesh" in contact_str.lower()
    )

    if is_settled_in_net and zone.lower() in POST_TO_NET_ZONE_MAP:
        zone = POST_TO_NET_ZONE_MAP[zone.lower()]

    is_miss = "miss" in zone.lower()
    is_post = False if is_settled_in_net else any(m in zone.lower() for m in ("hit_", "post", "crossbar"))

    if not is_miss and not is_post:
        if (has_explicit_pct and 21 <= horiz_pct <= 79) or lateral_str == "center_corridor":
            if "high" in elev_str or "crossbar" in elev_str or "top" in elev_str:
                zone = "top_center"
            elif "mid" in elev_str or "chest" in elev_str:
                zone = "mid_center"
            else:
                zone = "bottom_center"
        elif has_explicit_pct and horiz_pct <= 20 and "center" in zone.lower():
            zone = (
                "bottom_left"
                if ("low" in elev_str or "ground" in elev_str or not elevation_hint)
                else ("top_left" if "high" in elev_str else "mid_left")
            )
        elif has_explicit_pct and horiz_pct >= 80 and "center" in zone.lower():
            zone = (
                "bottom_right"
                if ("low" in elev_str or "ground" in elev_str or not elevation_hint)
                else ("top_right" if "high" in elev_str else "mid_right")
            )

    return zone, is_settled_in_net, is_post, is_miss, horiz_pct


def prepare_summarizer_input(node_input: dict) -> str:
    """Formats upstream specialist analyses and physics-verified ground truth for summarizer_agent."""
    tech_data = node_input.get("technique_agent") if isinstance(node_input, dict) else None
    speed_data = node_input.get("speed_agent") if isinstance(node_input, dict) else None
    acc_data = (
        (node_input.get("trajectory_agent") or node_input.get("accuracy_agent"))
        if isinstance(node_input, dict)
        else None
    )

    tech = _get_field(tech_data, "feedback", "") or ""
    speed = _get_field(speed_data, "feedback", "") or ""
    speed_mph_val = _get_field(speed_data, "top_speed_mph", 70.0)
    acc = _get_field(acc_data, "feedback", "") or ""
    acc_elevation = _get_field(acc_data, "ball_elevation", "unknown")
    acc_lateral = _get_field(acc_data, "lateral_direction", "unknown")
    acc_motion = _get_field(acc_data, "final_ball_motion", "unknown")
    acc_contact = _get_field(acc_data, "net_contact_type", "unknown")
    raw_zone = _get_field(acc_data, "landing_zone", "")
    acc_hit = bool(_get_field(acc_data, "is_direct_target_hit", False))
    raw_pct = _get_field(acc_data, "goal_entry_horizontal_percent", None)

    acc_zone, is_settled_in_net, post_hit, miss_shot, acc_percent = _resolve_ground_truth_zone(
        raw_zone=raw_zone,
        final_motion=acc_motion,
        net_contact=acc_contact,
        lateral_direction=acc_lateral,
        elevation_hint=acc_elevation,
        raw_horizontal_percent=raw_pct,
    )

    # Scrub any accidental post-hit phrasing in raw vision prose when the ball settled inside the net
    acc_text = acc
    if not post_hit and is_settled_in_net:
        for phrase in (
            "hitting the left post", "hitting the right post", "hit the left post", "hit the right post",
            "struck the left post", "struck the right post", "striking the left post", "striking the right post",
            "hit the post", "struck the post", "hitting the post", "off the post",
            "bounced off the post", "rebounded off the post",
        ):
            acc_text = acc_text.replace(phrase, "entering the net")
            acc_text = acc_text.replace(phrase.capitalize(), "Entering the net")

    return (
        f"Aggregated Video Analyses:\n"
        f"--- Technique ---\n{tech}\n\n"
        f"--- Speed & Power (Estimated Top Speed: {speed_mph_val} MPH) ---\n{speed}\n\n"
        f"--- Trajectory & Landing (Visual Ground Truth) ---\n"
        f"Observed Ball Elevation: {acc_elevation}\n"
        f"Goal Horizontal Entry: {acc_percent}% (0%=Left Post, 50%=Center, 100%=Right Post)\n"
        f"Observed Lateral Direction: {acc_lateral}\n"
        f"Final Ball Motion: {acc_motion}\n"
        f"Goal/Frame Contact: {acc_contact}\n"
        f"Deduced Landing Zone: {acc_zone}\n"
        f"Direct Target Hit: {acc_hit}\n"
        f"Post/Crossbar Strike: {post_hit}\n"
        f"Shot Missed Net Frame: {miss_shot}\n"
        f"{acc_text}\n\n"
        f"STRICT COACHING ALIGNMENT MANDATE:\n"
        f"1. You MUST align your coaching feedback 100% with the Deduced Landing Zone ({acc_zone}) and Elevation ({acc_elevation}).\n"
        f"2. ZERO-TOLERANCE POST PROHIBITION: If Deduced Landing Zone is inside the net ({acc_zone}), the shot was a GOAL! You are STRICTLY FORBIDDEN from stating that the ball hit or struck the post.\n"
        f"3. CENTER CORRIDOR OBJECTIVITY: If Deduced Landing Zone is centered ({acc_zone}), explicitly state the shot traveled straight down the middle into the center of the goal. You are STRICTLY FORBIDDEN from claiming the ball landed in the bottom left or bottom right corner!\n"
        f"4. If the shot was {acc_zone} (e.g. miss_low_left, bottom_left, etc.), you are STRICTLY FORBIDDEN from claiming the ball was in the top corner or top right.\n"
        f"5. If the shot missed or deviated from the assigned target, explicitly describe the discrepancy: the player aimed for their target, but the ball traveled {acc_zone}.\n"
        f"6. Choose opening tone strictly based on whether the shot was a direct hit ({acc_hit}), a post strike ({post_hit}), a near miss, or a complete miss ({miss_shot}). Do NOT give unearned praise for missed or poor attempts."
    )


def update_firestore_feedback_node(ctx, node_input) -> str:
    """Persists sanitized coaching feedback, verified landing zone, and MPH speed to Firestore."""
    player_id = ctx.state.get("player_id")
    attempt_no = ctx.state.get("attempt_no")

    aa = ctx.state.get("trajectory_analysis") or ctx.state.get("accuracy_analysis")
    sa = ctx.state.get("speed_analysis")

    end_traj = _get_field(aa, "landing_zone", "") or "top_left"
    sa_speed = _get_field(sa, "top_speed_mph", None)
    speed_mph = sa_speed if sa_speed is not None else 70.0
    feedback_text = ""

    for source in (ctx.state.get("coaching_summary"), node_input):
        if feedback_text or not source:
            continue
        if isinstance(source, str):
            try:
                parsed = json.loads(source)
                if isinstance(parsed, dict):
                    source = parsed
                else:
                    feedback_text = source
                    continue
            except Exception:
                feedback_text = source
                continue
        fb = _get_field(source, "feedback", None)
        if fb:
            feedback_text = fb
        traj = _get_field(source, "end_trajectory", None)
        if traj and not _get_field(aa, "landing_zone", None):
            end_traj = traj
        spd = _get_field(source, "top_speed_mph", None)
        if spd and sa_speed is None:
            speed_mph = spd

    feedback_text = clean_feedback_text(str(feedback_text or ""))

    end_traj, _, _, _, _ = _resolve_ground_truth_zone(
        raw_zone=end_traj,
        final_motion=_get_field(aa, "final_ball_motion", ""),
        net_contact=_get_field(aa, "net_contact_type", ""),
        lateral_direction=_get_field(aa, "lateral_direction", ""),
        elevation_hint="",
        raw_horizontal_percent=_get_field(aa, "goal_entry_horizontal_percent", None),
    )

    if end_traj.lower() not in VALID_LANDING_ZONES:
        target_val = str(ctx.state.get("target", "")).lower().replace(" ", "_")
        end_traj = target_val if target_val in VALID_LANDING_ZONES else "bottom_center"
    else:
        end_traj = end_traj.lower()

    try:
        speed_mph = float(speed_mph)
    except (ValueError, TypeError):
        speed_mph = 70.0

    ctx.state["coaching_summary_feedback"] = feedback_text
    ctx.state["end_trajectory"] = end_traj
    ctx.state["target_zone"] = end_traj
    ctx.state["top_speed_mph"] = speed_mph

    if player_id and attempt_no:
        try:
            att = int(float(attempt_no))
        except (ValueError, TypeError):
            att = 1
        update_dict = {
            "end_trajectory": end_traj,
            "target_zone": end_traj,
            "top_speed_mph": speed_mph,
        }
        if feedback_text:
            update_dict["feedback"] = feedback_text
        get_db().collection("sessions").document(player_id).set({f"attempt_{att}": update_dict}, merge=True)

    return feedback_text


def prepare_scores_input(ctx, node_input) -> str:
    """Synthesizes objective scoring metrics for scores_agent in parallel with summarizer_agent."""
    target = ctx.state.get("target")

    tech_data = (node_input.get("technique_agent") if isinstance(node_input, dict) else None) or ctx.state.get("technique_analysis")
    speed_data = (node_input.get("speed_agent") if isinstance(node_input, dict) else None) or ctx.state.get("speed_analysis")
    acc_data = (
        (node_input.get("trajectory_agent") or node_input.get("accuracy_agent"))
        if isinstance(node_input, dict)
        else None
    ) or ctx.state.get("trajectory_analysis") or ctx.state.get("accuracy_analysis")

    tech = _get_field(tech_data, "feedback", "") or ""
    speed = _get_field(speed_data, "feedback", "") or ""
    acc = _get_field(acc_data, "feedback", "") or ""

    raw_speed = _get_field(speed_data, "top_speed_mph", None)
    try:
        speed_mph = float(raw_speed) if raw_speed is not None else float(ctx.state.get("top_speed_mph") or 70.0)
    except (ValueError, TypeError):
        speed_mph = 70.0

    raw_zone = str(_get_field(acc_data, "landing_zone", "") or ctx.state.get("end_trajectory") or "bottom_center")
    end_traj, _, _, _, _ = _resolve_ground_truth_zone(
        raw_zone=raw_zone,
        final_motion=_get_field(acc_data, "final_ball_motion", ""),
        net_contact=_get_field(acc_data, "net_contact_type", ""),
        lateral_direction=_get_field(acc_data, "lateral_direction", ""),
        elevation_hint=_get_field(acc_data, "ball_elevation", ""),
        raw_horizontal_percent=_get_field(acc_data, "goal_entry_horizontal_percent", None),
    )

    ctx.state["end_trajectory"] = end_traj.lower()
    ctx.state["top_speed_mph"] = speed_mph

    return (
        f"ASSESSMENT METRICS FOR SCORING:\n"
        f"- Assigned Target: {target}\n"
        f"- Visually Observed Landing Spot: {end_traj.lower()}\n"
        f"- Measured Shot Speed: {speed_mph} MPH\n\n"
        f"UPSTREAM DETAILED ANALYSES:\n"
        f"Technique Analysis: {tech}\n"
        f"Speed & Power Analysis: {speed}\n"
        f"Trajectory & Landing Analysis: {acc}\n\n"
        f"Calculate the accurate component scores (Accuracy 0-40, Technique 0-30, Speed 0-30) and the sum overall_score (0-100)."
    )


def update_firestore_scores_node(ctx, node_input) -> dict:
    """Clamps rubric component scores, enforces exact sum (0-100), and writes to Firestore."""
    player_id = ctx.state.get("player_id")
    attempt_no = ctx.state.get("attempt_no")
    target = str(ctx.state.get("target")).lower().replace(" ", "_")
    end_traj = str(ctx.state.get("end_trajectory")).lower().replace(" ", "_")
    speed_mph = float(ctx.state.get("top_speed_mph") or 70.0)

    acc_score = None
    tech_score = None
    spd_score = None
    reasoning = ""

    for source in (ctx.state.get("shot_score"), node_input):
        if acc_score is not None or not source:
            continue
        if isinstance(source, str):
            try:
                source = json.loads(source)
            except Exception:
                continue
        if _get_field(source, "overall_score", None) is not None or _get_field(source, "accuracy_score", None) is not None:
            acc_score = _get_field(source, "accuracy_score", None)
            tech_score = _get_field(source, "technique_score", None)
            spd_score = _get_field(source, "speed_score", None)
            reasoning = _get_field(source, "reasoning", "") or ""

    # Deterministic fallback rubric if the model omitted numeric fields
    if acc_score is None:
        if end_traj == target:
            acc_score = 39
        elif any(p in end_traj for p in ("post", "crossbar")):
            acc_score = 34
        elif "miss" in end_traj:
            acc_score = 19
        else:
            acc_score = 28

    if tech_score is None:
        tech_score = 24

    if spd_score is None:
        spd_score = 27 if speed_mph >= 45 else (23 if speed_mph >= 30 else 20)

    acc_score = max(0, min(40, int(round(float(acc_score)))))
    tech_score = max(0, min(30, int(round(float(tech_score)))))
    spd_score = max(0, min(30, int(round(float(spd_score)))))
    score_val = max(0, min(100, acc_score + tech_score + spd_score))

    ctx.state["overall_score"] = score_val
    ctx.state["accuracy_score"] = acc_score
    ctx.state["technique_score"] = tech_score
    ctx.state["speed_score"] = spd_score

    if player_id and attempt_no:
        try:
            att = int(float(attempt_no))
        except (ValueError, TypeError):
            att = 1
        get_db().collection("sessions").document(player_id).set(
            {
                f"attempt_{att}": {
                    "overall_score": score_val,
                    "score": score_val,
                    "accuracy_score": acc_score,
                    "technique_score": tech_score,
                    "speed_score": spd_score,
                }
            },
            merge=True,
        )

    return {
        "overall_score": score_val,
        "accuracy_score": acc_score,
        "technique_score": tech_score,
        "speed_score": spd_score,
        "reasoning": reasoning,
    }


def completed_message_function(ctx, node_input) -> Event:
    """Terminal workflow node emitting the final score summary event."""
    score = ctx.state.get("overall_score")
    return Event(message=f"Overall Shot Score: {score}/100")


# ---------------------------------------------------------------------------
# 5. ADK 2.0 Directed Acyclic Graph & Application Container
# ---------------------------------------------------------------------------

# Running summarizer_agent and scores_agent in parallel after analysis_join eliminates
# an extra sequential LLM round-trip on the critical path.
analysis_join = JoinNode(name="analysis_join")
finalize_join = JoinNode(name="finalize_join")

edges = [
    ("START", (technique_agent, speed_agent, trajectory_agent)),
    ((technique_agent, speed_agent, trajectory_agent), analysis_join),
    (analysis_join, (prepare_summarizer_input, prepare_scores_input)),
    (prepare_summarizer_input, summarizer_agent),
    (summarizer_agent, update_firestore_feedback_node),
    (prepare_scores_input, scores_agent),
    (scores_agent, update_firestore_scores_node),
    ((update_firestore_feedback_node, update_firestore_scores_node), finalize_join),
    (finalize_join, completed_message_function),
]

root_agent = Workflow(name="root_agent", edges=edges)


class FootballApp(App):
    """ADK App container managing per-attempt session state and retryable graph execution."""

    _runner: InMemoryRunner = None

    @property
    def runner(self) -> InMemoryRunner:
        if self._runner is None:
            self._runner = InMemoryRunner(app=self)
        return self._runner

    @retry(
        retry=retry_if_exception(is_retryable_agent_error),
        wait=wait_random_exponential(min=3, max=25),
        stop=stop_after_attempt(4),
        reraise=True,
    )
    async def query(
        self,
        query: str,
        player_id: str,
        session_id: str = None,
        attempt_no: int = 1,
        language: str = "English",
    ) -> dict:
        """Executes the penalty kick analysis workflow for a single player attempt."""
        try:
            att_num = int(float(attempt_no))
        except (ValueError, TypeError):
            att_num = 1

        # Scope session ID per attempt so prior attempt video parts never bleed into later kicks
        actual_session_id = (
            f"{player_id}-attempt-{att_num}"
            if (session_id is None or session_id == "default-session")
            else session_id
        )

        doc = get_db().collection("sessions").document(player_id).get()
        if not doc.exists:
            raise ValueError(f"Player {player_id} not found in Firestore.")

        data = doc.to_dict() or {}
        attempt_data = data.get(f"attempt_{att_num}")
        if not isinstance(attempt_data, dict):
            attempt_data = {}

        player_name = data.get("player_name")
        player_video = attempt_data.get("player_video_url")
        shot_video = attempt_data.get("shot_video_url")
        target = attempt_data.get("target")

        # Convert public HTTPS Cloud Storage URLs into gs:// URIs for direct Gemini Platform ingestion
        player_uri = (
            player_video.replace("https://storage.googleapis.com/", "gs://")
            if isinstance(player_video, str) and player_video.startswith("https://storage.googleapis.com/")
            else (player_video if isinstance(player_video, str) and player_video.startswith("http") else None)
        )
        shot_uri = (
            shot_video.replace("https://storage.googleapis.com/", "gs://")
            if isinstance(shot_video, str) and shot_video.startswith("https://storage.googleapis.com/")
            else (shot_video if isinstance(shot_video, str) and shot_video.startswith("http") else None)
        )

        state_dict = {
            "player_id": str(player_id),
            "player_name": str(player_name),
            "target": str(target),
            "language": str(language or "English"),
            "attempt_no": str(att_num),
            "player_video_uri": player_uri,
            "shot_video_uri": shot_uri,
        }

        session = await self.runner.session_service.get_session(
            app_name=self.name, user_id=player_id, session_id=actual_session_id
        )
        if session is None:
            session = await self.runner.session_service.create_session(
                app_name=self.name, user_id=player_id, session_id=actual_session_id, state=state_dict
            )
        else:
            for stale_key in (
                "coaching_summary_feedback", "overall_score", "end_trajectory", "target_zone",
                "top_speed_mph", "coaching_summary", "shot_score", "technique_analysis",
                "speed_analysis", "trajectory_analysis", "accuracy_analysis",
            ):
                session.state.pop(stale_key, None)
            session.state.update(state_dict)
            if hasattr(self.runner.session_service, "update_session"):
                await self.runner.session_service.update_session(session)

        parts = [
            types.Part.from_text(
                text=(
                    f"Player Name: {player_name}\n"
                    f"Challenge Attempt: {att_num}\n"
                    f"Specialist Instructions:\n"
                    f"- For trajectory_agent: Objectively trace the physical ball flight path, elevation, horizontal percentage between posts (0%=Left Post, 50%=Center, 100%=Right Post), and landing location from the Net Facing Camera video. Evaluate from the Shooter's POV facing the goal (Screen-Left = Shooter's Left, Screen-Right = Shooter's Right). The broad 21%-79% span is the center corridor. A ball entering the goal and hitting the inside netting, ground frame, or interior base is a scored GOAL, never a post strike. Do NOT assume the shot hit any specific target.\n"
                    f"- For technique_agent: Analyze player approach run-up, plant foot placement, lower body mechanics, and striking foot technique from the Player Side Camera video.\n"
                    f"- For speed_agent: Measure shot velocity and pace.\n"
                    f"{query}"
                )
            )
        ]
        if player_uri:
            parts.append(types.Part.from_text(text="[Player Side Camera Video - Biomechanics and Stance (For technique_agent)]:\n"))
            parts.append(build_video_part(player_uri, fps=4.0))
        if shot_uri:
            parts.append(types.Part.from_text(text="[Net Facing Camera Video - Flight Path and Goal Landing (For trajectory_agent)]:\n"))
            parts.append(build_shot_video_part(shot_uri, fps=15.0))

        content = types.Content(role="user", parts=parts)

        final_response_text = "Agent did not produce a final response"
        async for event in self.runner.run_async(
            user_id=player_id, session_id=actual_session_id, new_message=content
        ):
            if event.content and event.content.parts:
                final_response_text = event.content.parts[0].text

        updated_session = await self.runner.session_service.get_session(
            app_name=self.name, user_id=player_id, session_id=actual_session_id
        )
        coaching_feedback = None
        end_trajectory = None
        overall_score = None
        top_speed_mph = None

        if updated_session is not None:
            coaching_feedback = updated_session.state.get("coaching_summary_feedback")
            end_trajectory = updated_session.state.get("end_trajectory")
            overall_score = updated_session.state.get("overall_score")
            top_speed_mph = updated_session.state.get("top_speed_mph")

        # Fallback read from Firestore if memory state was cleared across worker boundaries
        if not coaching_feedback:
            fresh_doc = get_db().collection("sessions").document(player_id).get()
            if fresh_doc.exists:
                att_dict = (fresh_doc.to_dict() or {}).get(f"attempt_{att_num}")
                if isinstance(att_dict, dict):
                    coaching_feedback = att_dict.get("feedback")
                    end_trajectory = end_trajectory or att_dict.get("end_trajectory")
                    if overall_score is None:
                        overall_score = att_dict.get("overall_score")
                    if top_speed_mph is None:
                        top_speed_mph = att_dict.get("top_speed_mph")

        if not coaching_feedback:
            coaching_feedback = clean_feedback_text(final_response_text)

        return {
            "feedback": coaching_feedback,
            "overall_score": overall_score,
            "end_trajectory": end_trajectory,
            "target_zone": end_trajectory,
            "top_speed_mph": top_speed_mph,
            "score_summary": f"Overall Shot Score: {overall_score}/100",
        }


app = FootballApp(name="app", root_agent=root_agent)
