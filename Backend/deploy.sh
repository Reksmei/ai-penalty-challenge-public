#!/usr/bin/env bash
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

# Deploys the FastAPI Backend service to Google Cloud Run using Backend/.env settings.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

if [[ -f ".env" ]]; then
  set -a
  # shellcheck disable=SC1091
  source ".env"
  set +a
fi

: "${PROJECT_ID:?Missing required PROJECT_ID in Backend/.env}"
: "${FIRESTORE_ID:?Missing required FIRESTORE_ID in Backend/.env}"
: "${PENALTY_VIDEO_STORAGE_BUCKET:?Missing required PENALTY_VIDEO_STORAGE_BUCKET in Backend/.env}"
: "${PENALTY_AUDIO_STORAGE_BUCKET:?Missing required PENALTY_AUDIO_STORAGE_BUCKET in Backend/.env}"
: "${PENALTY_HTML_STORAGE_BUCKET:?Missing required PENALTY_HTML_STORAGE_BUCKET in Backend/.env}"
: "${CARD_STORAGE_BUCKET:?Missing required CARD_STORAGE_BUCKET in Backend/.env}"
: "${AGENT_RUNTIME_URL:?Missing required AGENT_RUNTIME_URL in Backend/.env}"

REGION="${REGION:-europe-west1}"
SERVICE_NAME="${SERVICE_NAME:-ai-penalty-challenge-backend}"

# --no-cpu-throttling keeps CPU allocated after HTTP responses return so FastAPI
# BackgroundTasks (agent analysis, TTS synthesis, hero portrait, and HTML report compile)
# complete reliably without stalling.
gcloud run deploy "${SERVICE_NAME}" \
  --image="gcr.io/${PROJECT_ID}/${SERVICE_NAME}" \
  --platform managed \
  --region "${REGION}" \
  --allow-unauthenticated \
  --no-cpu-throttling \
  --cpu=2 \
  --memory=2Gi \
  --min-instances=1 \
  --timeout=300 \
  --set-env-vars "FIRESTORE_ID=${FIRESTORE_ID},PENALTY_VIDEO_STORAGE_BUCKET=${PENALTY_VIDEO_STORAGE_BUCKET},PENALTY_AUDIO_STORAGE_BUCKET=${PENALTY_AUDIO_STORAGE_BUCKET},PENALTY_HTML_STORAGE_BUCKET=${PENALTY_HTML_STORAGE_BUCKET},CARD_STORAGE_BUCKET=${CARD_STORAGE_BUCKET},PROJECT_ID=${PROJECT_ID},AGENT_RUNTIME_URL=${AGENT_RUNTIME_URL}" \
  --project="${PROJECT_ID}"
