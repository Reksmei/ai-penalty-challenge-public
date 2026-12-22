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

# Deploys the ADK multi-agent graph workflow to Gemini Platform Agent Runtime
# via agents-cli and automatically syncs AGENT_RUNTIME_URL into ../Backend/.env.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

# Load environment variables from Agent/.env if present
if [[ -f ".env" ]]; then
  set -a
  # shellcheck disable=SC1091
  source ".env"
  set +a
fi

: "${PROJECT_ID:?Missing required PROJECT_ID in Agent/.env}"
: "${AGENT_ENGINE_LOCATION:?Missing required AGENT_ENGINE_LOCATION in Agent/.env}"
: "${FIRESTORE_ID:?Missing required FIRESTORE_ID in Agent/.env}"

SERVICE_NAME="${SERVICE_NAME:-ai-penalty-challenge-agent}"

# Locate agents-cli binary in PATH or ~/.local/bin
if command -v agents-cli >/dev/null 2>&1; then
  AGENTS_CLI="agents-cli"
elif [[ -x "$HOME/.local/bin/agents-cli" ]]; then
  AGENTS_CLI="$HOME/.local/bin/agents-cli"
else
  echo "Error: agents-cli not found in PATH or ~/.local/bin/agents-cli" >&2
  exit 1
fi

echo "Deploying '$SERVICE_NAME' to Gemini Platform Agent Runtime in ${PROJECT_ID} (${AGENT_ENGINE_LOCATION})..."

ENV_VARS="GOOGLE_GENAI_USE_VERTEXAI=True,GOOGLE_CLOUD_LOCATION=global,PROJECT_ID=${PROJECT_ID},FIRESTORE_ID=${FIRESTORE_ID}"

DEPLOY_ARGS=(
  deploy
  --project "$PROJECT_ID"
  --region "$AGENT_ENGINE_LOCATION"
  --service-name "$SERVICE_NAME"
  --update-env-vars "$ENV_VARS"
  --no-confirm-project
)

if [[ -n "${SERVICE_ACCOUNT:-}" ]]; then
  DEPLOY_ARGS+=(--service-account "$SERVICE_ACCOUNT")
fi

"$AGENTS_CLI" "${DEPLOY_ARGS[@]}" "$@"

# Extract the deployed Agent Runtime resource ID and update Backend/.env if present
if [[ -f "deployment_metadata.json" ]]; then
  RESOURCE_NAME="$(python3 -c 'import json; print(json.load(open("deployment_metadata.json")).get("remote_agent_runtime_id", ""))')"
  if [[ -n "$RESOURCE_NAME" ]]; then
    echo -n "$RESOURCE_NAME" > deployed_agent_resource.txt
    NEW_URL="https://${AGENT_ENGINE_LOCATION}-aiplatform.googleapis.com/v1/${RESOURCE_NAME}:query"
    echo ""
    echo "Saved resource name to deployed_agent_resource.txt:"
    echo "  $RESOURCE_NAME"
    if [[ -f "../Backend/.env" ]]; then
      sed -i "s|^AGENT_RUNTIME_URL=.*|AGENT_RUNTIME_URL=\"${NEW_URL}\"|" "../Backend/.env"
      echo "Updated AGENT_RUNTIME_URL in ../Backend/.env:"
      echo "  AGENT_RUNTIME_URL=\"${NEW_URL}\""
    fi
  fi
fi
