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

"""FastAPI container server exposing the ADK workflow to Gemini Platform Agent Runtime.

Implements the Agent Runtime HTTP (:query -> /api/reasoning_engine) and NDJSON
streaming (/api/stream_reasoning_engine) contracts, plus local testing support.
"""

import json
import logging
import os
from typing import Any, AsyncIterator

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel

load_dotenv()

# Default to Gemini Platform authentication
os.environ.setdefault("GOOGLE_GENAI_USE_VERTEXAI", "True")
os.environ.setdefault("GOOGLE_CLOUD_LOCATION", "global")

from agent import app as football_app
from google.genai import types

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("football_agent_server")

app = FastAPI(title="AI Penalty Challenge Agent Runtime", version="1.0.0")


class ReasoningEngineRequest(BaseModel):
    """Standard request envelope sent by Gemini Platform Agent Runtime (:query)."""

    input: dict[str, Any] | None = None
    class_method: str | None = None


@app.get("/")
@app.get("/health")
async def health():
    """Container health check endpoint."""
    return {"status": "ok", "agent": football_app.name}


@app.post("/api/reasoning_engine", response_class=JSONResponse)
async def handle_reasoning_engine(request: Request):
    """Synchronous Agent Runtime entrypoint dispatching query and session methods."""
    try:
        body = await request.json()
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Invalid JSON payload: {exc}")

    parsed = ReasoningEngineRequest.model_validate(body if isinstance(body, dict) else {})
    method = parsed.class_method or "query"
    input_data = (
        parsed.input
        if isinstance(parsed.input, dict)
        else (body if isinstance(body, dict) and "input" not in body else {})
    )

    try:
        if method in ("query", "async_query"):
            query_text = str(input_data.get("query") or input_data.get("message") or "Analyze football shot")
            player_id = str(input_data.get("player_id") or input_data.get("user_id") or "")
            session_id = input_data.get("session_id")
            attempt_no = input_data.get("attempt_no", 1)
            language = str(input_data.get("language") or "English")

            if not player_id:
                raise HTTPException(status_code=400, detail="Missing required field 'player_id' in input")

            result = await football_app.query(
                query=query_text,
                player_id=player_id,
                session_id=session_id,
                attempt_no=attempt_no,
                language=language,
            )
            output = {"result": "success", **result} if isinstance(result, dict) else {"result": "success", "feedback": result}
            return JSONResponse(content=jsonable_encoder({"output": output}))

        if method in ("get_session", "async_get_session"):
            session = await football_app.runner.session_service.get_session(
                app_name=football_app.name,
                user_id=str(input_data.get("user_id", "default")),
                session_id=str(input_data.get("session_id", "default")),
            )
            return JSONResponse(content=jsonable_encoder({"output": session}))

        if method in ("list_sessions", "async_list_sessions"):
            sessions = await football_app.runner.session_service.list_sessions(
                app_name=football_app.name,
                user_id=str(input_data.get("user_id", "default")),
            )
            return JSONResponse(content=jsonable_encoder({"output": sessions}))

        if method in ("create_session", "async_create_session"):
            session = await football_app.runner.session_service.create_session(
                app_name=football_app.name,
                user_id=str(input_data.get("user_id", "default")),
                session_id=input_data.get("session_id"),
                state=input_data.get("state") or {},
            )
            return JSONResponse(content=jsonable_encoder({"output": session}))

        if method in ("delete_session", "async_delete_session"):
            await football_app.runner.session_service.delete_session(
                app_name=football_app.name,
                user_id=str(input_data.get("user_id", "default")),
                session_id=str(input_data.get("session_id", "default")),
            )
            return JSONResponse(content=jsonable_encoder({"output": None}))

        raise HTTPException(status_code=400, detail=f"Unsupported class_method: {method}")

    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Error executing %s on FootballApp", method)
        raise HTTPException(status_code=500, detail=str(exc))


@app.post("/api/stream_reasoning_engine", response_class=StreamingResponse)
async def handle_stream_reasoning_engine(request: Request):
    """NDJSON streaming endpoint for Agent Runtime playground and streaming clients."""
    try:
        body = await request.json()
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Invalid JSON payload: {exc}")

    parsed = ReasoningEngineRequest.model_validate(body if isinstance(body, dict) else {})
    input_data = parsed.input if isinstance(parsed.input, dict) else {}

    async def event_generator() -> AsyncIterator[str]:
        player_id = input_data.get("player_id") or input_data.get("user_id")
        message = input_data.get("query") or input_data.get("message") or "Analyze football shot"
        if isinstance(message, dict):
            message = json.dumps(message)
        attempt_no = input_data.get("attempt_no", 1)
        language = input_data.get("language", "English")
        session_id = input_data.get("session_id")

        if player_id and not str(player_id).startswith("playground"):
            try:
                result = await football_app.query(
                    query=str(message),
                    player_id=str(player_id),
                    session_id=session_id,
                    attempt_no=attempt_no,
                    language=str(language),
                )
                yield f"{json.dumps(jsonable_encoder(result))}\n"
                return
            except Exception as exc:
                logger.warning("Falling back to standard runner stream after FootballApp.query error: %s", exc)

        user_id = str(player_id or "default_user")
        actual_session_id = str(session_id or "default_session")
        session = await football_app.runner.session_service.get_session(
            app_name=football_app.name, user_id=user_id, session_id=actual_session_id
        )
        if session is None:
            await football_app.runner.session_service.create_session(
                app_name=football_app.name, user_id=user_id, session_id=actual_session_id
            )
        content = types.Content(role="user", parts=[types.Part.from_text(text=str(message))])
        async for event in football_app.runner.run_async(
            user_id=user_id, session_id=actual_session_id, new_message=content
        ):
            yield f"{json.dumps(jsonable_encoder(event))}\n"

    return StreamingResponse(content=event_generator(), media_type="application/json")
