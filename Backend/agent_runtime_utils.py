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

"""Authenticated HTTP client for invoking the Gemini Platform Agent Runtime (:query)."""

import asyncio
import os
import re
from dotenv import load_dotenv
import google.auth
from google.auth.transport.requests import AuthorizedSession
from tenacity import retry, stop_after_attempt, wait_random_exponential

from firestore_utils import db

load_dotenv()

_authorized_session: AuthorizedSession | None = None


def get_authorized_session() -> AuthorizedSession:
    """Returns a cached Google Cloud IAM-authenticated HTTP session."""
    global _authorized_session
    if _authorized_session is None:
        credentials, _ = google.auth.default(
            scopes=["https://www.googleapis.com/auth/cloud-platform"]
        )
        _authorized_session = AuthorizedSession(credentials)
    return _authorized_session


def resolve_query_url(resource_name_or_url: str) -> str:
    """Normalizes a full Agent Runtime :query URL, local server URL, or Reasoning Engine resource ID."""
    cleaned = resource_name_or_url.strip()
    if cleaned.startswith("http://") or cleaned.startswith("https://"):
        if not cleaned.endswith(":query") and "/api/" not in cleaned:
            return f"{cleaned.rstrip('/')}:query"
        return cleaned

    if "projects/" in cleaned:
        start_idx = cleaned.find("projects/")
        resource_name = cleaned[start_idx:].split(":query")[0].rstrip("/")
        parts = resource_name.split("/")
        location = (
            parts[3]
            if len(parts) >= 4 and parts[2] == "locations"
            else os.getenv("AGENT_ENGINE_LOCATION", "europe-west1")
        )
        return f"https://{location}-aiplatform.googleapis.com/v1/{resource_name}:query"

    location = os.getenv("AGENT_ENGINE_LOCATION", "europe-west1")
    project_id = os.getenv("PROJECT_ID", "YOUR_GCP_PROJECT_ID")  # Replace in .env with your actual GCP Project ID
    return f"https://{location}-aiplatform.googleapis.com/v1/projects/{project_id}/locations/{location}/reasoningEngines/{cleaned}:query"


def query_agent_runtime_sync(url_or_resource: str, payload: dict) -> dict:
    """Invokes the Gemini Platform Agent Runtime :query endpoint synchronously via AuthorizedSession."""
    query_url = resolve_query_url(url_or_resource)
    session = get_authorized_session()
    resp = session.post(
        query_url,
        json={
            "class_method": "query",
            "input": payload,
        },
        timeout=180,
    )
    if resp.status_code >= 400:
        raise RuntimeError(f"Agent Runtime HTTP {resp.status_code}: {resp.text}")
    data = resp.json()
    if isinstance(data, dict) and "output" in data:
        return data["output"]
    return data


def clean_feedback_text(text: str) -> str:
    """Strips score prefixes, stage chatter, markdown, and emojis from coaching prose."""
    if not isinstance(text, str):
        return ""
    stripped = text.strip()
    if (
        re.search(r"(?i)^You scored \d+ overall", stripped)
        or re.search(r"(?i)^Overall Shot Score:", stripped)
        or re.search(r"(?i)^Score:\s*\d+/\d+", stripped)
    ):
        return ""
    text = re.sub(r"(?i)Overall Shot Score:\s*\d+/\d+\.?\s*", "", text)
    text = re.sub(r"(?i)You scored \d+ overall because[^\.\n]*\.\s*", "", text)
    text = re.sub(r"(?i)Score:\s*\d+/\d+\.?\s*", "", text)
    text = re.sub(r"(?i)\*?\*?(?:Feedback successfully saved to Firestore|Analysis Complete!)\*?\*?\s*", "", text)
    text = re.sub(r"\*\*|\*|#{1,6}\s*", "", text)
    text = re.sub(r"[\U00010000-\U0010ffff\u2600-\u27ff\u2b00-\u2bff\u2000-\u206f]", "", text)
    text = re.sub(r"\n\s*\n\s*\n", "\n\n", text)
    return text.strip()


@retry(wait=wait_random_exponential(min=2, max=10), stop=stop_after_attempt(3))
async def call_agent(query: str, player_id: str, attempt_no: int, language: str = "English") -> dict:
    """Calls the deployed Penalty Challenge Agent on Gemini Platform Agent Runtime and syncs Firestore."""
    url_or_resource = os.getenv("AGENT_RUNTIME_URL")
    if not url_or_resource:
        return {"result": "error", "message": "AGENT_RUNTIME_URL is not set"}

    target_language = language or "English"
    if target_language == "English":
        try:
            session_doc = db.collection("sessions").document(player_id).get()
            if session_doc.exists:
                session_data = session_doc.to_dict() or {}
                event_id = session_data.get("event") or session_data.get("event_id")
                if event_id:
                    event_doc = db.collection("events").document(str(event_id)).get()
                    if event_doc.exists:
                        ev_lang = (event_doc.to_dict() or {}).get("language")
                        if ev_lang:
                            target_language = ev_lang
        except Exception as exc:
            print(f"Error checking session language in call_agent: {exc}")

    loop = asyncio.get_event_loop()
    try:
        att_num = int(float(attempt_no)) if attempt_no is not None else 1
        payload = {
            "query": query,
            "player_id": player_id,
            "attempt_no": att_num,
            "language": target_language,
        }
        response = await loop.run_in_executor(
            None,
            lambda: query_agent_runtime_sync(url_or_resource, payload),
        )

        # Unwrap nested response envelopes if returned by Agent Runtime
        data_dict = response
        if isinstance(response, dict):
            if "0" in response and isinstance(response["0"], dict):
                data_dict = response["0"]
            elif "response" in response and isinstance(response["response"], dict):
                resp_inner = response["response"]
                data_dict = resp_inner["0"] if ("0" in resp_inner and isinstance(resp_inner["0"], dict)) else resp_inner

        attempt_update = {}
        if isinstance(data_dict, dict):
            for k in (
                "feedback", "overall_score", "score",
                "technique_score", "speed_score", "accuracy_score",
                "end_trajectory", "target_zone", "top_speed_mph",
            ):
                if k in data_dict and data_dict[k] is not None:
                    val = data_dict[k]
                    if k == "feedback" and isinstance(val, str):
                        val = clean_feedback_text(val)
                        if not val:
                            continue
                    if k in ("overall_score", "score"):
                        try:
                            attempt_update["overall_score"] = int(val)
                        except (ValueError, TypeError):
                            pass
                    else:
                        attempt_update[k] = val
            if "end_trajectory" in attempt_update:
                attempt_update["target_zone"] = attempt_update["end_trajectory"]

        # Fallback extraction if overall_score was returned at the outer envelope level
        if "overall_score" not in attempt_update and isinstance(response, dict):
            score_found = None
            for sk in ("overall_score", "score", "shot_score"):
                if sk in response and response[sk] is not None:
                    try:
                        score_found = int(response[sk])
                        break
                    except (ValueError, TypeError):
                        pass
            if score_found is None and "score_summary" in response:
                match = re.search(r"(\d{1,3})\s*/\s*100", str(response["score_summary"]))
                if match:
                    score_found = int(match.group(1))
            if score_found is not None:
                attempt_update["overall_score"] = score_found

        if attempt_update:
            session_ref = db.collection("sessions").document(player_id)
            if attempt_update.get("feedback"):
                attempt_update["feedback_generated"] = True
            if attempt_update.get("overall_score") is not None:
                attempt_update["score_generated"] = True
            if attempt_update.get("feedback_generated") and attempt_update.get("score_generated"):
                attempt_update["analysis_status"] = "completed"
            session_ref.set({f"attempt_{att_num}": attempt_update}, merge=True)

            # Recompute top-level average overall_score across completed attempts for leaderboard ranking
            try:
                fresh_snap = session_ref.get()
                if fresh_snap.exists:
                    fresh_data = fresh_snap.to_dict() or {}
                    att_fresh = fresh_data.get(f"attempt_{att_num}") or {}
                    sync_patch = {}
                    if att_fresh.get("feedback") and not att_fresh.get("feedback_generated"):
                        sync_patch["feedback_generated"] = True
                    if att_fresh.get("overall_score") is not None and not att_fresh.get("score_generated"):
                        sync_patch["score_generated"] = True
                    if (
                        att_fresh.get("feedback")
                        and att_fresh.get("overall_score") is not None
                        and att_fresh.get("analysis_status") != "completed"
                    ):
                        sync_patch["analysis_status"] = "completed"
                    if sync_patch:
                        session_ref.set({f"attempt_{att_num}": sync_patch}, merge=True)

                    scores_list = [
                        float(fresh_data[f"attempt_{i}"]["overall_score"])
                        for i in range(1, 4)
                        if isinstance(fresh_data.get(f"attempt_{i}"), dict)
                        and fresh_data[f"attempt_{i}"].get("overall_score") is not None
                    ]
                    if scores_list:
                        avg_overall = int(round(sum(scores_list) / len(scores_list)))
                        session_ref.set({"overall_score": avg_overall}, merge=True)
            except Exception as avg_err:
                print(f"Error updating top-level overall_score: {avg_err}")

        return {"result": "success", "response": response}
    except Exception as exc:
        print(f"Agent execution error: {exc}")
        try:
            att_num_err = int(float(attempt_no)) if attempt_no is not None else 1
            db.collection("sessions").document(player_id).set(
                {f"attempt_{att_num_err}": {"analysis_status": "failed"}},
                merge=True,
            )
        except Exception:
            pass
        return {
            "result": "error",
            "message": f"Penalty Challenge Agent analysis node execution error: {exc}",
        }
