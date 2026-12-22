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

"""Compiles standalone, shareable HTML coaching reports from Cloud Firestore session data.

Injects the player's collectible card, inline QR code, dual-angle MP4 replays,
synthesized coaching audio, and per-attempt Three.js WebGL 3D flight trajectories,
while cleanly pruning unplayed attempt tabs.
"""

import base64
import io
import os

from bs4 import BeautifulSoup
import qrcode

from firestore_utils import db


def _generate_qr_data_uri(url: str) -> str:
    """Generates an inline base64 PNG QR code data URI for mobile card downloads."""
    if not url:
        return ""
    try:
        qr = qrcode.QRCode(
            version=None,
            error_correction=qrcode.constants.ERROR_CORRECT_M,
            box_size=8,
            border=2,
        )
        qr.add_data(url)
        qr.make(fit=True)
        img = qr.make_image(fill_color="black", back_color="white")
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        b64 = base64.b64encode(buf.getvalue()).decode("ascii")
        return f"data:image/png;base64,{b64}"
    except Exception as exc:
        print(f"Warning: Failed to generate QR code data URI for {url}: {exc}")
        return ""


def load_template(template_name: str) -> str:
    """Loads `summary-template.html` from the Backend directory."""
    base_dir = os.path.dirname(os.path.abspath(__file__))
    normalized = template_name if template_name.endswith(".html") else f"{template_name}.html"
    candidates = [
        template_name,
        normalized,
        os.path.join(base_dir, template_name),
        os.path.join(base_dir, normalized),
        os.path.join(base_dir, "summary-template.html"),
    ]

    for path in candidates:
        if os.path.isfile(path):
            try:
                with open(path, "r", encoding="utf-8") as f:
                    return f.read()
            except Exception as exc:
                print(f"Error opening template {path}: {exc}")

    print(f"Error: Template file {template_name} not found.")
    return ""


def generate_summary_html(player_id: str, template_path: str = "summary-template") -> str:
    """Compiles a self-contained HTML summary report for `player_id` from Firestore state."""
    doc = db.collection("sessions").document(player_id).get()
    if not doc.exists:
        print(f"Error: Session for player {player_id} not found.")
        return ""

    data = doc.to_dict() or {}
    template_html = load_template(template_path)
    if not template_html:
        return ""

    soup = BeautifulSoup(template_html, "html.parser")

    # Determine which attempts (1..3) contain recorded data
    valid_attempts = []
    for i in range(1, 4):
        attempt_data = data.get(f"attempt_{i}")
        if isinstance(attempt_data, dict) and (
            attempt_data.get("feedback")
            or attempt_data.get("overall_score") is not None
            or attempt_data.get("player_video_url")
            or attempt_data.get("shot_video_url")
        ):
            valid_attempts.append(i)

    if not valid_attempts:
        valid_attempts = [1]

    num_attempts = len(valid_attempts)

    # Update intro paragraph attempt count (1 attempt vs 2/3 attempts)
    intro_p = soup.find(id="intro")
    if intro_p and num_attempts > 0:
        intro_html = "".join(str(c) for c in intro_p.contents)
        if "3 attempts" in intro_html:
            suffix = "s" if num_attempts > 1 else ""
            new_intro_html = intro_html.replace("3 attempts", f"{num_attempts} attempt{suffix}")
            if num_attempts == 1:
                new_intro_html = new_intro_html.replace(
                    "across each of your attempts", "for your attempt"
                ).replace("each of your attempts", "for your attempt")
            intro_p.clear()
            intro_p.append(BeautifulSoup(new_intro_html, "html.parser"))

    # Inject collectible player card, download links, and QR code
    player_card_url = data.get("player_card")
    if player_card_url:
        for img_id in ("player-card-img", "lightbox-card-img"):
            el = soup.find(id=img_id)
            if el:
                el["src"] = player_card_url
        for link_id in ("player-card-dl-btn", "lightbox-dl-btn", "card-qr-open-btn"):
            el = soup.find(id=link_id)
            if el:
                el["href"] = player_card_url
        card_qr_img = soup.find(id="card-qr-img")
        if card_qr_img:
            qr_data_uri = _generate_qr_data_uri(player_card_url)
            if qr_data_uri:
                card_qr_img["src"] = qr_data_uri

    # Populate valid attempt tabs and prune unplayed attempt tabs
    for i in range(1, 4):
        ordinal = "1st" if i == 1 else "2nd" if i == 2 else "3rd"

        if i in valid_attempts:
            attempt_data = data.get(f"attempt_{i}")
            if not isinstance(attempt_data, dict):
                attempt_data = {}
            feedback_text = attempt_data.get("feedback") or "No feedback generated yet."
            overall_score = attempt_data.get("overall_score")

            score_badge = soup.find(id=f"score-val-attempt-{i}")
            if score_badge:
                score_badge.string = f"{overall_score} / 100" if overall_score is not None else "N/A"

            feedback_div = soup.find(id=f"{ordinal} attempt")
            if feedback_div:
                feedback_html = f'<p style="margin:0;"><strong>{ordinal} Attempt Feedback</strong><br><br>{feedback_text}</p>'
                feedback_div.clear()
                feedback_div.append(BeautifulSoup(feedback_html, "html.parser"))

            player_video_url = attempt_data.get("player_video_url")
            shot_video_url = attempt_data.get("shot_video_url")
            video_div = soup.find(id=f"player-videos-attempt-{i}")
            if video_div:
                shot_video = video_div.find("video", alt="shot-angle-video")
                if shot_video and shot_video_url:
                    shot_video["src"] = f"{shot_video_url}#t=0.001" if "#" not in shot_video_url else shot_video_url
                shot_dl = video_div.find(id=f"dl-shot-video-attempt-{i}")
                if shot_dl and shot_video_url:
                    shot_dl["href"] = shot_video_url

                player_video = video_div.find("video", alt="player-angle-video")
                if player_video and player_video_url:
                    player_video["src"] = f"{player_video_url}#t=0.001" if "#" not in player_video_url else player_video_url
                player_dl = video_div.find(id=f"dl-player-video-attempt-{i}")
                if player_dl and player_video_url:
                    player_dl["href"] = player_video_url

            audio_url = attempt_data.get("coaching_audio")
            audio_container = soup.find(id=f"audio-container-attempt-{i}")
            if audio_container:
                if audio_url:
                    audio_tag = audio_container.find("audio")
                    if audio_tag:
                        audio_tag["src"] = audio_url
                else:
                    audio_container.decompose()

            end_trajectory = attempt_data.get("end_trajectory")
            top_speed_mph = attempt_data.get("top_speed_mph")
            target = attempt_data.get("target")

            wrapper = soup.find(id=f"fh-canvas-wrapper-{i}")
            if wrapper:
                if end_trajectory and str(end_trajectory) != "None":
                    wrapper["data-end-trajectory"] = str(end_trajectory)
                    wrapper["data-target-zone"] = str(end_trajectory)
                if top_speed_mph is not None and str(top_speed_mph) != "None":
                    wrapper["data-speed-mph"] = str(top_speed_mph)
                if target and str(target) != "None":
                    wrapper["data-target"] = str(target)

            end_traj_safe = str(end_trajectory) if (end_trajectory and str(end_trajectory) != "None") else "top_right"
            try:
                speed_safe = float(top_speed_mph) if (top_speed_mph is not None and str(top_speed_mph) != "None") else 70.0
            except (ValueError, TypeError):
                speed_safe = 70.0
            target_safe = str(target) if (target and str(target) != "None") else "top_left"

            # Invokes the embedded Three.js WebGL trajectory simulator defined in summary-template.html
            sim_script = soup.new_tag("script")
            sim_script.string = (
                f"if (document.readyState === 'complete' || document.readyState === 'interactive') "
                f"{{ initFieldHockeySim({i}, '{end_traj_safe}', {speed_safe}, '{target_safe}'); }} "
                f"else {{ document.addEventListener('DOMContentLoaded', function() "
                f"{{ initFieldHockeySim({i}, '{end_traj_safe}', {speed_safe}, '{target_safe}'); }}); }}"
            )
            if soup.body:
                soup.body.append(sim_script)
        else:
            btn = soup.find("button", onclick=f"switchTab(this, 'tab-content-{i-1}')")
            if btn:
                btn.decompose()
            content = soup.find(id=f"tab-content-{i-1}")
            if content:
                content.decompose()

    # Ensure the first remaining tab button and panel are marked active
    remaining_buttons = soup.find_all(class_="tab-btn")
    remaining_contents = soup.find_all(class_="tab-content")
    for el in (*remaining_buttons, *remaining_contents):
        classes = el.get("class")
        if classes and "active" in classes:
            classes.remove("active")
            el["class"] = classes

    if remaining_buttons and remaining_contents:
        remaining_buttons[0]["class"] = (remaining_buttons[0].get("class") or []) + ["active"]
        remaining_contents[0]["class"] = (remaining_contents[0].get("class") or []) + ["active"]

    return str(soup)
