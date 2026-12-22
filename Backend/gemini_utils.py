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

"""Two-stage collectible player card pipeline on Gemini Platform.

Stage 1 (`generate_player_hero_image`):
  Extracts candidate frames from Attempt 1's player-angle video via OpenCV, uses
  Gemini Helium to pick the sharpest facial frame, and generates a stylized 3:4
  stadium portrait via Nano Banana 3 (`gemini-nano-banana-3`) while the player
  continues their remaining attempts.

Stage 2 (`composite_player_card`):
  Once all attempt scores land, composites the hero portrait onto `card-template.png`
  using Pillow with supersampled rounded corners, averaged 0-100 ratings, and event metadata.
"""

import base64
from datetime import datetime, timezone
import io
import os
import shutil
from uuid import uuid4

import cv2
from dotenv import load_dotenv
from google import genai
from google.genai import types
from PIL import Image, ImageDraw, ImageFont
import requests
from tenacity import retry, stop_after_attempt, wait_random_exponential

from firestore_utils import db
from gcs_utils import upload_player_card_to_gcs, upload_player_hero_image_to_gcs

load_dotenv()

aclient = genai.Client(
    enterprise=True,
    project=os.getenv("PROJECT_ID"),
    location="global",
).aio


async def collect_candidate_images(player_id: str) -> dict:
    """Extracts 6 candidate action/stance frames across Attempt 1's player-angle video."""
    doc = db.collection("sessions").document(player_id).get()
    data = doc.to_dict() or {}
    attempt_1_data = data.get("attempt_1")
    player_video = attempt_1_data.get("player_video_url") if isinstance(attempt_1_data, dict) else None

    if not player_video:
        print(f"Warning: No player video found for session {player_id}")
        return {"temp_dir": None, "middle_photos": []}

    temp_dir = os.path.join(
        os.path.dirname(os.path.abspath(__file__)),
        f"temp_player_frames_{player_id}_{uuid4().hex[:8]}",
    )
    os.makedirs(temp_dir, exist_ok=True)

    temp_video_path = os.path.join(temp_dir, "input_player_video.mp4")
    try:
        if str(player_video).startswith("http"):
            resp = requests.get(player_video, timeout=30)
            with open(temp_video_path, "wb") as f:
                f.write(resp.content)
            video_src = temp_video_path
        else:
            video_src = player_video
    except Exception as exc:
        print(f"Error downloading video: {exc}")
        video_src = player_video

    cam = cv2.VideoCapture(video_src)
    video_length = int(cam.get(cv2.CAP_PROP_FRAME_COUNT))
    if video_length <= 0:
        cam.release()
        return {"temp_dir": temp_dir, "middle_photos": []}

    # Sample setup/address (20-25%), strike (48-52%), and follow-through (75-82%)
    target_fractions = (0.20, 0.25, 0.48, 0.52, 0.75, 0.82)
    target_indices = {max(0, min(video_length - 1, int(video_length * frac))) for frac in target_fractions}

    saved_frames = []
    current_frame = 0
    while True:
        ret, frame = cam.read()
        if not ret:
            break
        if current_frame in target_indices:
            frame_path = os.path.join(temp_dir, f"frame_{current_frame}.jpg")
            cv2.imwrite(frame_path, frame)
            saved_frames.append(frame_path)
        current_frame += 1

    cam.release()
    saved_frames.sort()
    return {"temp_dir": temp_dir, "middle_photos": saved_frames}


async def delete_directory(directory_name: str):
    """Removes the temporary OpenCV frame extraction directory."""
    if directory_name and os.path.isdir(directory_name):
        shutil.rmtree(directory_name, ignore_errors=True)


@retry(wait=wait_random_exponential(min=2, max=10), stop=stop_after_attempt(3))
async def choose_image(directory_name: str, middle_photos: list[str]) -> str:
    """Uses Gemini Helium to select the candidate frame with the clearest face and athletic posture."""
    if not middle_photos:
        return ""
    if len(middle_photos) == 1:
        return middle_photos[0]

    contents = []
    for file_path in middle_photos:
        with open(file_path, "rb") as f:
            contents.append(types.Part.from_bytes(data=f.read(), mime_type="image/jpeg"))

    prompt = (
        "You are a sports photography director selecting the best frame of a football/soccer player for a collectible player card.\n"
        "Select the candidate image where the player's face is sharpest and most clearly visible with minimal motion blur while in an active athletic posture.\n"
        "Return ONLY the single integer number of the best image from the candidates and nothing else (e.g. 1)."
    )
    contents.append(types.Part.from_text(text=prompt))

    response = await aclient.models.generate_content(
        model="gemini-helium",
        contents=contents,
        config=types.GenerateContentConfig(
            system_instruction=(
                "You are a football/soccer photography editor selecting the sharpest frame for player card generation. "
                "Return only the single integer number of the best image (1-indexed) and nothing else."
            )
        ),
    )

    try:
        raw_text = response.text.strip() if (response and response.text) else "1"
        chosen_index = int(raw_text) - 1
        if 0 <= chosen_index < len(middle_photos):
            return middle_photos[chosen_index]
    except Exception as exc:
        print(f"Warning parsing chosen image index: {exc}, defaulting to first photo")
    return middle_photos[0]


def create_rounded_mask(size: tuple[int, int], radius: int) -> Image.Image:
    """Creates a 4x supersampled anti-aliased grayscale mask for smooth rounded photo corners."""
    width, height = size
    scale = 4
    mask = Image.new("L", (width * scale, height * scale), 0)
    draw = ImageDraw.Draw(mask)
    draw.rounded_rectangle([(0, 0), (width * scale, height * scale)], radius=radius * scale, fill=255)
    return mask.resize((width, height), Image.Resampling.LANCZOS)


@retry(wait=wait_random_exponential(min=2, max=10), stop=stop_after_attempt(3))
async def generate_player_hero_image(player_id: str) -> str | None:
    """Stage 1: Synthesizes a 3:4 stadium hero portrait via Nano Banana 3 and uploads to GCS."""
    session_ref = db.collection("sessions").document(player_id)
    session_data = session_ref.get().to_dict() or {}
    player_name = session_data.get("player_name") or "Player"

    temp_data = await collect_candidate_images(player_id)
    temp_dir = temp_data.get("temp_dir")
    middle_photos = temp_data.get("middle_photos")

    if not middle_photos:
        print(f"Could not extract video frames for session {player_id}")
        session_ref.set({"player_hero_status": "failed"}, merge=True)
        if temp_dir:
            await delete_directory(temp_dir)
        return None

    try:
        best_image = await choose_image(temp_dir, middle_photos)
        with open(best_image, "rb") as f:
            image_part = types.Part.from_bytes(data=f.read(), mime_type="image/jpeg")

        prompt = types.Part.from_text(
            text=(
                "Extract the player from the image and place them into a new image featuring that player "
                "in heroic athletic football/soccer action taking a dynamic kick with a football on a lush "
                "green grass pitch in a packed championship stadium under bright floodlights. They should "
                "not be wearing a helmet or holding any stick. Accurately maintain the player's real-life "
                "face, facial structure, skin tone, hair style, and identity from the image so they are "
                "clearly recognizable."
            )
        )

        print(f"Generating player hero image for {player_name}...")
        response = await aclient.models.generate_content(
            model="gemini-nano-banana-3",
            contents=[image_part, prompt],
            config=types.GenerateContentConfig(
                image_config=types.ImageConfig(aspect_ratio="3:4")
            ),
        )

        raw_img_data = None
        if response.candidates and response.candidates[0].content and response.candidates[0].content.parts:
            for part in response.candidates[0].content.parts:
                inline = getattr(part, "inline_data", None)
                if inline and getattr(inline, "data", None):
                    raw_img_data = inline.data
                    break

        if not raw_img_data:
            raise ValueError("No image data returned in Nano Banana 3 response parts.")

        gen_img_bytes = base64.b64decode(raw_img_data) if isinstance(raw_img_data, str) else raw_img_data
        hero_url = upload_player_hero_image_to_gcs(gen_img_bytes, player_id)
        if hero_url:
            session_ref.set({"player_hero_image": hero_url, "player_hero_status": "completed"}, merge=True)
            print(f"Player hero image uploaded successfully: {hero_url}")
        return hero_url
    finally:
        if temp_dir:
            await delete_directory(temp_dir)


def scale_card_metrics(avg_acc: float, avg_tech: float, avg_speed: float) -> tuple[int, int, int]:
    """Scales raw rubric averages (Accuracy /40, Technique /30, Speed /30) onto a 0-100 card display scale."""
    acc_100 = max(0, min(100, int(round((float(avg_acc) / 40.0) * 100.0))))
    tech_100 = max(0, min(100, int(round((float(avg_tech) / 30.0) * 100.0))))
    speed_100 = max(0, min(100, int(round((float(avg_speed) / 30.0) * 100.0))))
    return acc_100, tech_100, speed_100


def _format_firestore_date(raw_value) -> str | None:
    """Formats a Firestore Timestamp, datetime, Unix epoch, or ISO string as DD.MM.YYYY."""
    if raw_value is None:
        return None
    if isinstance(raw_value, datetime):
        return raw_value.strftime("%d.%m.%Y")
    if hasattr(raw_value, "strftime"):
        try:
            return raw_value.strftime("%d.%m.%Y")
        except Exception:
            pass
    if isinstance(raw_value, dict) and "seconds" in raw_value:
        try:
            return datetime.fromtimestamp(float(raw_value["seconds"]), tz=timezone.utc).strftime("%d.%m.%Y")
        except (ValueError, TypeError, OSError):
            return None
    if isinstance(raw_value, (int, float)) and raw_value > 0:
        try:
            return datetime.fromtimestamp(float(raw_value), tz=timezone.utc).strftime("%d.%m.%Y")
        except (ValueError, TypeError, OSError):
            return None
    if isinstance(raw_value, str):
        cleaned = raw_value.strip()
        if not cleaned:
            return None
        for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y"):
            try:
                return datetime.strptime(cleaned[:10], fmt).strftime("%d.%m.%Y")
            except ValueError:
                continue
        try:
            return datetime.fromisoformat(cleaned.replace("Z", "+00:00")).strftime("%d.%m.%Y")
        except ValueError:
            return cleaned
    return None


def _resolve_card_event_metadata(session_data: dict, event_id: str = None) -> tuple[str, str]:
    """Retrieves formatted event date (DD.MM.YYYY) and display name from Firestore."""
    resolved_event_id = str(event_id or session_data.get("event") or session_data.get("event_id") or "").strip()
    ev_data = {}
    if resolved_event_id:
        try:
            ev_doc = db.collection("events").document(resolved_event_id).get()
            if ev_doc and getattr(ev_doc, "exists", False):
                ev_data = ev_doc.to_dict() or {}
        except Exception as exc:
            print(f"Warning: Could not fetch event metadata for '{resolved_event_id}': {exc}")

    event_name = str(
        ev_data.get("eventName")
        or ev_data.get("name")
        or resolved_event_id
        or "AI Penalty Challenge"
    ).strip()

    date_str = None
    for candidate in (
        ev_data.get("event_date"),
        ev_data.get("date"),
        session_data.get("created_at"),
        session_data.get("ended_at"),
        ev_data.get("created_at"),
    ):
        date_str = _format_firestore_date(candidate)
        if date_str:
            break

    if not date_str:
        date_str = datetime.now(timezone.utc).strftime("%d.%m.%Y")

    return date_str, event_name


async def composite_player_card(player_id: str, event_id: str = None) -> str | None:
    """Stage 2: Composites the hero portrait, averaged ratings, and event footer onto the card template."""
    session_ref = db.collection("sessions").document(player_id)
    session_data = session_ref.get().to_dict() or {}
    player_name = session_data.get("player_name") or "Player"

    hero_image_url = session_data.get("player_hero_image")
    if not hero_image_url:
        hero_image_url = await generate_player_hero_image(player_id)
    if not hero_image_url:
        session_ref.set({"player_card_status": "failed"}, merge=True)
        return None

    if str(hero_image_url).startswith("http"):
        img_resp = requests.get(hero_image_url, timeout=30)
        player_image = Image.open(io.BytesIO(img_resp.content)).convert("RGBA")
    elif os.path.isfile(str(hero_image_url)):
        player_image = Image.open(str(hero_image_url)).convert("RGBA")
    else:
        print(f"Error: Invalid hero image source {hero_image_url}")
        return None

    accuracy_scores, technique_scores, speed_scores, total_scores = [], [], [], []
    for attempt_idx in range(1, 4):
        attempt_info = session_data.get(f"attempt_{attempt_idx}")
        if isinstance(attempt_info, dict):
            for bucket_list, key in (
                (accuracy_scores, "accuracy_score"),
                (technique_scores, "technique_score"),
                (speed_scores, "speed_score"),
                (total_scores, "overall_score"),
            ):
                val = attempt_info.get(key)
                if val is not None:
                    try:
                        bucket_list.append(float(val))
                    except (ValueError, TypeError):
                        pass

    avg_acc = sum(accuracy_scores) / len(accuracy_scores) if accuracy_scores else 28.0
    avg_tech = sum(technique_scores) / len(technique_scores) if technique_scores else 23.0
    avg_speed = sum(speed_scores) / len(speed_scores) if speed_scores else 22.0
    avg_total = (
        int(round(sum(total_scores) / len(total_scores)))
        if total_scores
        else int(round(avg_acc + avg_tech + avg_speed))
    )

    date_str, event_name = _resolve_card_event_metadata(session_data, event_id=event_id)

    base_dir = os.path.dirname(os.path.abspath(__file__))
    template_candidates = [
        os.path.join(base_dir, "images", "card-template.png"),
        os.path.join(base_dir, "card-template.png"),
    ]
    card_template_path = next((p for p in template_candidates if os.path.isfile(p)), template_candidates[0])
    if not os.path.isfile(card_template_path):
        os.makedirs(os.path.dirname(card_template_path), exist_ok=True)
        fallback_url = "https://storage.googleapis.com/ai-pg-demo-media/ai-penalty-card-template.png"
        with open(card_template_path, "wb") as f:
            f.write(requests.get(fallback_url, timeout=30).content)

    card_image = Image.open(card_template_path).convert("RGBA")
    interior_fill = card_image.getpixel((100, 300))
    draw_base = ImageDraw.Draw(card_image)
    draw_base.rectangle([(60, 265), (1020, 1860)], fill=interior_fill)

    photo_width, photo_height, corner_radius = 748, 873, 48
    player_image = player_image.resize((photo_width, photo_height), Image.Resampling.LANCZOS)
    rounded_mask = create_rounded_mask((photo_width, photo_height), radius=corner_radius)
    card_image.paste(player_image, (166, 508), rounded_mask)

    font_candidates = [
        os.path.join(base_dir, "GoogleSans-Regular.ttf"),
        os.path.join(base_dir, "tests", "GoogleSans-Regular.ttf"),
        "GoogleSans-Regular.ttf",
    ]
    font_path = next((c for c in font_candidates if os.path.isfile(c)), None)
    draw = ImageDraw.Draw(card_image)

    # 1. Centered Player Name (auto-shrinking font size for long names)
    target_name_size = 112
    if font_path:
        font_name = ImageFont.truetype(font_path, target_name_size)
        bbox = draw.textbbox((0, 0), player_name, font=font_name)
        text_w = bbox[2] - bbox[0]
        while text_w > 864 and target_name_size > 40:
            target_name_size -= 5
            font_name = ImageFont.truetype(font_path, target_name_size)
            bbox = draw.textbbox((0, 0), player_name, font=font_name)
            text_w = bbox[2] - bbox[0]
    else:
        font_name = ImageFont.load_default()
        bbox = draw.textbbox((0, 0), player_name, font=font_name)
        text_w = bbox[2] - bbox[0]

    draw.text(((1080 - text_w) // 2 - bbox[0], 350), player_name, fill="white", font=font_name)

    # 2. Centered Total Score
    score_text = f"Total {avg_total}/100"
    font_score = ImageFont.truetype(font_path, 80) if font_path else ImageFont.load_default()
    s_bbox = draw.textbbox((0, 0), score_text, font=font_score)
    score_w = s_bbox[2] - s_bbox[0]
    draw.text(((1080 - score_w) // 2 - s_bbox[0], 1445), score_text, fill="white", font=font_score)

    # 3. Tri-color 0-100 Component Ratings (Google Red | Google Blue | Google Yellow)
    acc_100, tech_100, speed_100 = scale_card_metrics(avg_acc, avg_tech, avg_speed)
    seg1, seg2, seg3 = f"Acc {acc_100} | ", f"Tech {tech_100} | ", f"Speed {speed_100}"
    metrics_size = 70
    if font_path:
        font_metrics = ImageFont.truetype(font_path, metrics_size)
        while (
            draw.textlength(seg1, font=font_metrics)
            + draw.textlength(seg2, font=font_metrics)
            + draw.textlength(seg3, font=font_metrics)
            > 920
            and metrics_size > 40
        ):
            metrics_size -= 2
            font_metrics = ImageFont.truetype(font_path, metrics_size)
    else:
        font_metrics = ImageFont.load_default()

    w1 = int(round(draw.textlength(seg1, font=font_metrics)))
    w2 = int(round(draw.textlength(seg2, font=font_metrics)))
    w3 = int(round(draw.textlength(seg3, font=font_metrics)))
    start_x = (1080 - (w1 + w2 + w3)) // 2
    y_metrics = 1570

    draw.text((start_x, y_metrics), seg1, fill=(234, 67, 53), font=font_metrics)
    draw.text((start_x + w1, y_metrics), seg2, fill=(66, 133, 244), font=font_metrics)
    draw.text((start_x + w1 + w2, y_metrics), seg3, fill=(251, 188, 4), font=font_metrics)

    # 4. Event Date & Event Name Footer (Google Green)
    footer_left_x, footer_right_x = 110, 970
    max_footer_w = footer_right_x - footer_left_x
    min_footer_gap = 48
    footer_size = 64

    if font_path:
        font_footer = ImageFont.truetype(font_path, footer_size)
        date_w = int(round(draw.textlength(date_str, font=font_footer)))
        event_w = int(round(draw.textlength(event_name, font=font_footer)))
        while date_w + event_w + min_footer_gap > max_footer_w and footer_size > 36:
            footer_size -= 2
            font_footer = ImageFont.truetype(font_path, footer_size)
            date_w = int(round(draw.textlength(date_str, font=font_footer)))
            event_w = int(round(draw.textlength(event_name, font=font_footer)))
    else:
        font_footer = ImageFont.load_default()
        date_w = int(round(draw.textlength(date_str, font=font_footer)))
        event_w = int(round(draw.textlength(event_name, font=font_footer)))

    display_event = event_name
    max_event_w = max(80, max_footer_w - date_w - min_footer_gap)
    if event_w > max_event_w and len(display_event) > 3:
        while len(display_event) > 3 and draw.textlength(display_event + "…", font=font_footer) > max_event_w:
            display_event = display_event[:-1].rstrip()
        display_event += "…"
        event_w = int(round(draw.textlength(display_event, font=font_footer)))

    footer_color = (52, 168, 83)
    draw.text((footer_left_x, 1730), date_str, fill=footer_color, font=font_footer)
    draw.text((footer_right_x - event_w, 1730), display_event, fill=footer_color, font=font_footer)

    out_buffer = io.BytesIO()
    card_image.convert("RGB").save(out_buffer, format="PNG", quality=95)
    card_url = upload_player_card_to_gcs(out_buffer.getvalue(), player_id)

    if card_url:
        session_ref.set(
            {
                "player_card": card_url,
                "overall_score": avg_total,
                "player_card_status": "completed",
                "player_card_ready": True,
            },
            merge=True,
        )
        print(f"Player card composited and uploaded successfully: {card_url}")
    else:
        session_ref.set({"player_card_status": "failed"}, merge=True)

    return card_url


async def generate_player_card(player_id: str) -> str | None:
    """Convenience wrapper running Stage 1 (if missing) followed by Stage 2 card composition."""
    try:
        session_data = db.collection("sessions").document(player_id).get().to_dict() or {}
        if not session_data.get("player_hero_image"):
            await generate_player_hero_image(player_id)
        return await composite_player_card(player_id)
    except Exception as exc:
        print(f"Error in generate_player_card: {exc}")
        return None
