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

FROM python:3.12-slim

WORKDIR /app

# Run the container as an unprivileged user
RUN adduser --disabled-password --gecos "" myuser

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH="/app" \
    GOOGLE_GENAI_USE_VERTEXAI="True" \
    GOOGLE_CLOUD_LOCATION="global" \
    PORT=8080

COPY requirements.txt /app/requirements.txt

# Install ADK and runtime dependencies, then ensure google-genai>=3.3.0 is active
# (bypasses older <3 upper-bound metadata in upstream google-adk wheels for gemini-helium support)
RUN pip install --no-cache-dir -r /app/requirements.txt && \
    pip install --no-cache-dir --upgrade --no-deps "google-genai>=3.3.0"

COPY --chown=myuser:myuser . /app/

USER myuser

EXPOSE 8080

CMD ["uvicorn", "server:app", "--host", "0.0.0.0", "--port", "8080"]
