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

"""Shared Firestore client initialization, feedback sanitization, and retry helpers."""

import os
import re
from dotenv import load_dotenv
import firebase_admin
from firebase_admin import credentials, firestore

load_dotenv()


def get_db():
    """Lazily initializes and returns the Cloud Firestore client.

    Lazy initialization avoids module-level gRPC channel locks that would fail
    cloudpickle serialization when deploying an ADK workflow to Agent Runtime.
    """
    project_id = os.getenv("PROJECT_ID")
    if not firebase_admin._apps:
        options = {"projectId": project_id} if project_id else None
        try:
            firebase_admin.initialize_app(options=options)
        except Exception:
            cred = credentials.ApplicationDefault()
            firebase_admin.initialize_app(cred, options=options)
    return firestore.client(database_id=os.getenv("FIRESTORE_ID"))


def clean_feedback_text(text: str) -> str:
    """Strips markdown formatting, emojis, stage chatter, and score prefixes for clean TTS/UI output."""
    if not isinstance(text, str):
        return ""

    stripped = text.strip()
    if (
        re.search(r"(?i)^You scored \d+ overall", stripped)
        or re.search(r"(?i)^Overall Shot Score:", stripped)
        or re.search(r"(?i)^Score:\s*\d+/\d+", stripped)
    ):
        return ""

    # Strip workflow status chatter that should never be spoken by TTS
    text = re.sub(r"(?i)\*?\*?(?:Feedback successfully saved to Firestore|Analysis Complete!)\*?\*?\s*", "", text)
    # Strip markdown bold/italic/heading markers and emojis
    text = re.sub(r"\*\*|\*|#{1,6}\s*", "", text)
    text = re.sub(r"[\U00010000-\U0010ffff\u2600-\u27ff\u2b00-\u2bff\u2000-\u206f]", "", text)
    text = re.sub(r"\n\s*\n\s*\n", "\n\n", text)
    return text.strip()


def is_retryable_agent_error(exc: BaseException) -> bool:
    """Returns True when an agent execution exception is a transient quota or service error."""
    err_msg = str(exc).lower()
    retryable_markers = (
        "429",
        "resource_exhausted",
        "resourceexhausted",
        "quota",
        "rate limit",
        "too many requests",
        "temporarily unavailable",
        "503",
        "deadline exceeded",
        "service unavailable",
    )
    return any(marker in err_msg for marker in retryable_markers)
