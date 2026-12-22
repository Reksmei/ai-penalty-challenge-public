# AI Penalty Challenge ⚽

![AI Penalty Challenge](https://storage.googleapis.com/ai-pg-demo-media/ai-penalty-challenge-v2-report-example.png)

## Overview

**AI Penalty Challenge** is an interactive, real-time sports performance and coaching platform that analyzes football (soccer) penalty kicks using parallel multimodal video reasoning. Built for live fan activations, stadium zones, and athletic training centers on **Gemini Platform** and **Google's Agent Development Kit (ADK)**, the platform captures each player's penalty kick from synchronized dual-camera angles and orchestrates a graph of specialized AI agents to evaluate striking biomechanics, shot velocity, and target placement accuracy within seconds.

Across a session of up to three attempts, the system coordinates real-time state, multimodal video analysis, and personalized media generation:

- **Synchronized Dual-Camera Capture & Automatic Context**: In the production setup, the web frontend coordinates a **Host Control Panel**, **Live Show Screen**, and **two mobile camera clients**—a side-angle **Player Camera** (capturing run-up, plant foot, and posture) and a behind-the-spot **Net-Facing Shot Camera** (capturing ball flight and goal entry). Each camera automatically uploads raw footage (`player` and `shot`) tagged with `player_id` and `attempt_no`, while UI screens subscribe directly to **Cloud Firestore** `onSnapshot()` listeners for zero-polling state transitions.
- **Per-Camera High-FPS Multimodal Video Reasoning**: Rather than sending both orthogonal camera feeds to every prompt, ADK `before_model_callback` hooks isolate each specialist **Gemini Helium** agent to its designated camera URI and frame rate—sampling the side-angle biomechanics feed at `4 FPS` and the net-facing shot feed at `15 FPS` to track high-velocity kicks across compact event booths.
- **Multi-Agent Graph & Instant Player Deliverables**:
  1. **Technique Agent** — evaluates approach angle, plant-foot stability, ankle lock, torso lean, and follow-through from the side camera.
  2. **Speed Agent** — estimates shot pace and top speed (MPH) from time-of-flight and net recoil on the 15 FPS net-facing camera.
  3. **Trajectory Agent** — classifies horizontal goal entry percentage, elevation, net vs. post contact, and exact landing spot across **22 canonical goal zones**.
  4. **Summarizer & Scores Agents (Parallel Tier)** — synthesize honest, two-paragraph coaching feedback (voiced in **13 languages** via **Gemini 3.8 Flash-Lite TTS**) alongside calibrated component and overall scores (`0–100`), culminating in a **Nano Banana 3 + Pillow** collectible player card and a standalone HTML report with an embedded **Three.js WebGL** 3D trajectory simulator.

> [!NOTE]
> **Repository Scope & Production Requirements**:
> - **Frontend Omitted**: The Next.js frontend codebase (`Frontend/`) has been omitted from this public repository to preserve privacy and respect the intellectual property of the original demo. The provided `Agent/` and `Backend/` directories contain the complete, production-ready multi-agent workflow, event-driven pipeline reconciler, and HTML/3D report compiler, along with the REST and Firestore specifications required to connect any custom client interface.
> - **GCP Project Required**: Running and replicating these services in production requires an active **Google Cloud Platform (GCP) project** with **Gemini Platform** (Agent Runtime, Gemini Helium, Nano Banana 3, and Gemini Flash-Lite TTS), Cloud Run, Cloud Firestore, and Cloud Storage enabled.

---

## How It Works: The Tech Stack

AI Penalty Challenge is orchestrated using a low-latency, serverless event-driven stack on Google Cloud and **Gemini Platform**:

- **Gemini Helium (`gemini-helium`) on Gemini Platform**: High-throughput, low-latency multimodal model powering all five specialist agents in the coaching graph (`technique_agent`, `speed_agent`, `trajectory_agent`, `summarizer_agent`, and `scores_agent`) as well as sharpest-frame selection for player cards, ingesting MP4 streams directly from `gs://` Cloud Storage URIs.
- **Agent Development Kit (ADK 2.0)**: Google's Python framework (`Workflow` + `JoinNode`) coordinating parallel fan-out/fan-in execution, Pydantic `output_schema` enforcement, `before_model_callback` camera/FPS routing, and per-attempt session isolation.
- **Nano Banana 3 (`gemini-nano-banana-3`) & Pillow Card Composition**: Two-stage collectible card pipeline on **Gemini Platform** that transforms the sharpest player action frame into a stylized 3:4 stadium portrait during Attempt 1, then composites averaged `0–100` ratings, player typography (`GoogleSans-Regular.ttf`), and event metadata onto `card-template.png` once scores finalize.
- **Gemini 3.8 Flash-Lite TTS (`gemini-3.8-flash-lite-tts`)**: Synthesizes charismatic welcome intros, target-corner callouts, per-attempt coaching commentary, and outro prompts across **13 languages** (English, Swedish, Norwegian, Danish, Polish, German, Spanish, French, Arabic, Ukrainian, Italian, Japanese, and Portuguese).
- **Gemini Platform Agent Runtime (`Agent/`)**: Managed serverless container runtime exposing synchronous (`/api/reasoning_engine` / `:query`) and NDJSON streaming (`/api/stream_reasoning_engine`) endpoints deployed via `agents-cli`.
- **Cloud Run & FastAPI Backend (`Backend/`)**: Stateless Python microservice handling FFmpeg H.264 `Main@3.1` video normalization, GCS media uploads, atomic Firestore claim locks, and an idempotent pipeline reconciler (`advance_session_pipeline`).
- **Cloud Firestore**: Real-time NoSQL state backbone synchronizing `events/{event_id}` and `sessions/{player_id}` across host tablets, camera phones, leaderboards, and show screens, while enforcing transactional locks (`@firestore.transactional`) so concurrent uploads never trigger duplicate AI runs.
- **Cloud Storage (GCS) & Embedded Three.js WebGL Reports**: Hosts normalized MP4 videos, WAV coaching audio, PNG player cards, and compiled self-contained HTML coaching reports featuring interactive Three.js 3D goal-flight simulations and QR codes.
- **Frontend Client (*Omitted for IP & Privacy*)**: Multi-screen web application (Host Console, Live Show Screen, Dual-Camera Recorder, Leaderboard, and Coaching Kiosk) that uploads camera streams to `Backend/` and reacts to real-time Firestore state updates.

---

## Architecture Diagram

![AI Penalty Challenge Architecture](https://storage.googleapis.com/ai-pg-demo-media/ai-penalty-challenge-v2-architecture.png)

### Multi-Agent Graph Workflow (ADK 2.0)

```mermaid
flowchart TD
    START(["START: Dual Video gs:// URIs"]) --> T["technique_agent (Side Cam @ 4 FPS)"]
    START --> S["speed_agent (Shot Cam @ 15 FPS)"]
    START --> A["trajectory_agent (Shot Cam @ 15 FPS)"]

    T --> JOIN{"analysis_join (ADK JoinNode)"}
    S --> JOIN
    A --> JOIN

    JOIN --> PREP_SUM["prepare_summarizer_input (Physics Guardrails)"]
    JOIN --> PREP_SCORE["prepare_scores_input (Rubric Metrics)"]

    PREP_SUM --> SUM["summarizer_agent (Gemini Helium)"]
    SUM --> DB_FB["update_firestore_feedback_node"]

    PREP_SCORE --> SCORE["scores_agent (Gemini Helium)"]
    SCORE --> DB_SCORE["update_firestore_scores_node"]

    DB_FB --> FIN{"finalize_join (ADK JoinNode)"}
    DB_SCORE --> FIN
    FIN --> DONE(["completed_message_function"])
```

### Component Scoring Rubric (`0–100` Overall Score)

1. **Accuracy (`0–40` pts)**:
   - **Direct Hit on Assigned Target**: `37–40` pts
   - **Goal Post / Crossbar Strike**: `33–36` pts
   - **Adjacent Inside-Net Zone**: `30–35` pts
   - **Scored Goal in Center Corridor / Distant Quadrant**: `25–30` pts
   - **Narrow Miss**: `20–24` pts | **Wide Miss**: `16–20` pts
2. **Technique & Biomechanics (`0–30` pts)**:
   - **Strong Athletic Form** (angled run-up, stable plant foot, locked ankle, chest over ball): `26–30` pts
   - **Solid Recreational Form** (minor adjustment needed): `21–25` pts
   - **Developing Mechanics**: `17–20` pts
3. **Speed & Power (`0–30` pts)** *(calibrated for ~5m indoor/event penalty booths)*:
   - **Powerful Strike (`45+ MPH`)**: `26–30` pts
   - **Solid Pace (`30–44 MPH`)**: `22–25` pts
   - **Controlled / Developing Pace (`<30 MPH`)**: `19–21` pts

### Why an ADK 2.0 Graph Workflow with Per-Agent Camera & FPS Isolation?

1. **Zero Cross-Camera Perspective Contamination**: Feeding both orthogonal cameras into a single monolithic prompt causes vision models to confuse side-view depth with left/right goal coordinates. Using ADK `before_model_callback` (`_make_camera_filter_callback`), `technique_agent` receives *only* the side-angle player stream at `4 FPS`, while `speed_agent` and `trajectory_agent` receive *only* the net-facing stream at `15 FPS` (`VideoMetadata(fps=15.0)`), capturing `3–8` crisp frames across a `~0.25s` penalty strike without slow-motion re-encoding.
2. **Two-Tier Parallelism for Live-Event Latency**: Running `technique_agent`, `speed_agent`, and `trajectory_agent` concurrently—and then branching `summarizer_agent` and `scores_agent` *in parallel* immediately after `analysis_join`—reduces five LLM calls to the wall-clock latency of just **two sequential LLM hops**.
3. **Deterministic Rebound Physics Guardrails**: Compact event goals have taut netting and rear stanchions that can cause scored goals to bounce slightly inside the cage. Middleware helper `_resolve_ground_truth_zone` inspects `final_ball_motion` and `goal_entry_horizontal_percent` deterministically—overriding false post-strike labels whenever the ball settled inside the net mesh and mapping `21%–79%` horizontal entries to `*_center` zones before prose or scores are generated.

### Why an Event-Driven Firestore Reconciler & Two-Stage Card Pipeline?

1. **Race-Free Dual-Camera Synchronization**: Two mobile phones uploading over venue Wi-Fi/5G never finish at the exact same millisecond. `Backend/main.py` implements an idempotent reconciler (`advance_session_pipeline`) paired with an `8.0s` `DUAL_CAMERA_GRACE_SECONDS` window and `@firestore.transactional` claim locks (`try_claim_attempt_analysis`, `try_claim_hero_image`, `try_claim_player_card`, `try_claim_report_compile`). Even if multiple requests arrive simultaneously, each stage executes exactly once.
2. **Hiding Image Generation Latency Across Attempts**: Generative image synthesis (**Nano Banana 3**) takes several seconds. By triggering **Stage 1** (`generate_player_hero_image`) in the background immediately after Attempt 1's player video lands, the stylized stadium portrait is already cached in Cloud Storage while the participant takes Attempts 2 and 3—allowing **Stage 2** (`composite_player_card` via Pillow) and final HTML report compilation to finish almost instantaneously when the session ends.

---

## Use Cases: From Live Sports Activations to Enterprise Multimodal Workflows

### In This Application: Interactive Penalty Coaching & Fan Experience
- **Objective Biomechanical & Trajectory Feedback**: Players receive immediate, honest coaching grounded in what actually happened on the pitch—distinguishing clinical top-corner strikes from low center-corridor goals, woodwork rebounds, or wide misses.
- **Multilingual Stadium Voice Commentary**: Event staff can switch the active event between **13 languages** from an admin panel, dynamically localizing both spoken TTS prompts and AI coaching prose.
- **Take-Home 3D Coaching Report & Collectible Card**: Scanning a QR code opens a standalone HTML report featuring dual-angle MP4 replays, voice commentary, an interactive Three.js 3D trajectory viewer (Chase, Goalie POV, Shooter, Side, and Orbit cameras), and a downloadable player card.

### Beyond the Penalty Spot: Enterprise Multimodal & Operational Workflows
Stepping outside sports activations, this exact architectural blueprint—**synchronized multi-angle video ingestion, per-stream high-FPS specialist agents in an ADK DAG, deterministic domain guardrails, and transactional state reconciliation**—powers high-value workflows across non-technical business and operations teams:

#### 1. Experiential Marketing, Brand Activations & Campaign Analytics
- **Turnkey Global Fan & Retail Pop-Ups**: Marketing teams can deploy localized, multi-camera interactive brand experiences across global tour stops in 13+ languages, automatically generating branded digital collectibles and engagement telemetry in Firestore without on-site engineering support.
- **Automated Creative & Video Asset QA**: Growth and creative operations teams can run parallel multimodal agents over video ad variants—simultaneously scoring visual hook pacing, product framing, spoken script alignment, and brand-safety rubric compliance before launch.

#### 2. Manufacturing, Assembly & Quality Assurance Inspection
- **Synchronized Multi-Angle Defect Detection**: On high-speed production lines, orthogonal cameras capture top-down and side-profile clips of assembled units. Parallel ADK vision agents inspect solder joints, label alignment, and packaging integrity at tailored frame rates, applying deterministic pass/fail guardrails and compiling auditable visual inspection reports.

#### 3. Physical Therapy, Clinical Rehab & Workplace Ergonomics
- **Guided Movement & Safety Coaching**: Physiotherapy clinics and industrial safety teams can analyze multi-angle movement captures (squat depth, lifting posture, joint symmetry), delivering structured rubric scores and spoken corrective cues without specialized motion-capture suits.

#### 4. Warehouse Fulfillment, Logistics & Field Operations
- **Event-Driven Dock & Parcel Verification**: Combine multi-camera dock-door uploads with transactional reconcilers that wait for paired scanner/camera feeds, verify pallet condition and hazard labels via Gemini Platform vision agents, and publish structured exception reports automatically.

---

## Project Structure

```text
ai-penalty-challenge-public/
├── Agent/                                 # ADK 2.0 Multi-Agent Graph & Agent Runtime Server
│   ├── __init__.py                        # Package entrypoint exporting agent module
│   ├── agent.py                           # Parallel LlmAgents, physics guardrails & ADK Workflow DAG
│   ├── agent_utils.py                     # Lazy Firestore client, text cleaner & retry predicates
│   ├── instructions.py                    # Domain system prompts (technique, speed, trajectory, summary, scores)
│   ├── server.py                          # FastAPI HTTP (:query) & NDJSON streaming server
│   ├── agents-cli-manifest.yaml           # Gemini Platform Agent Runtime manifest
│   ├── deploy.sh                          # Deployment script via agents-cli (auto-syncs Backend/.env)
│   ├── Dockerfile                         # Non-root Python 3.12 container image specification
│   ├── requirements.txt                   # Agent Python dependencies
│   ├── .env.example                       # Sanitized Agent environment template
│   └── .gcloudignore                      # Cloud Build / deployment ignore rules
├── Backend/                               # FastAPI Gateway, Reconciler & Media/Report Pipeline
│   ├── main.py                            # REST endpoints & idempotent event-driven pipeline reconciler
│   ├── agent_runtime_utils.py             # AuthorizedSession caller for Gemini Platform Agent Runtime
│   ├── firestore_utils.py                 # Firestore CRUD & @firestore.transactional claim locks
│   ├── gcs_utils.py                       # Cloud Storage uploaders for video, audio, cards & HTML
│   ├── gemini_utils.py                    # Two-stage Player Card pipeline (Nano Banana 3 + Pillow)
│   ├── tts_utils.py                       # Multilingual coaching TTS via Gemini 3.8 Flash-Lite TTS
│   ├── tts_lang_manager.py                # Localized voice prompt templates across 13 languages
│   ├── video_utils.py                     # FFmpeg H.264 Main@3.1 MP4 normalizer & rotation helper
│   ├── html_editor.py                     # BeautifulSoup HTML report compiler + QR & Three.js injector
│   ├── summary-template.html              # Standalone HTML report template with Three.js 3D simulator
│   ├── GoogleSans-Regular.ttf             # Typography font used for Pillow card composition
│   ├── images/                            # Card frame template & badge logo
│   │   ├── app-logo.png
│   │   └── card-template.png
│   ├── build.sh                           # Cloud Build image submission script
│   ├── deploy.sh                          # Cloud Run deployment script (--no-cpu-throttling)
│   ├── Dockerfile                         # Python 3.11 + FFmpeg container specification
│   ├── requirements.txt                   # Backend Python dependencies
│   ├── .env.example                       # Sanitized Backend environment template
│   ├── .gcloudignore                      # Cloud Build ignore rules
│   └── tests/                             # Offline unit tests, Firestore integration & smoke scripts
│       ├── generate_sample_summary.py     # Local CLI utility to render a sample 3-attempt HTML report
│       ├── sample_frame.jpg               # Synthetic test frame fixture
│       ├── test_accuracy_gating.py        # Schema & summarizer input tests
│       ├── test_agent_and_summary.py      # Firestore HTML compilation & tab-pruning tests
│       ├── test_deployed_agent.py         # Live Agent Runtime (:query) smoke test
│       ├── test_physics_and_retry.py      # Rebound physics & center-corridor guardrail tests
│       ├── test_pipeline_reliability.py   # Grace window, readiness evaluator & FFmpeg filter tests
│       └── test_two_stage_card.py         # Rounded mask, date formatting & card composition tests
├── docs/
│   └── multi_agent_workflow_guide.md      # Deep-dive architectural guide to ADK 2.0 graph workflows
├── cors-config.json                       # GCS bucket CORS policy for browser media playback
└── LICENSE                                # Apache 2.0 License
```

*(Note: The `Frontend/` directory has been omitted for privacy and IP reasons.)*

---

## API & Firestore Protocol Specification

To connect a custom frontend (Web, iOS, Android, or kiosk client), issue write actions against the **Backend** REST API and subscribe to real-time document updates in **Cloud Firestore**.

### Backend REST Endpoints (`Backend/main.py`)

Unless noted as `multipart/form-data`, parameters are passed as URL query parameters:

| Method | Endpoint | Parameters | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/ping` | — | Health check returning `{"status": "ok"}`. |
| `POST` | `/create_event` | `eventName`, `event_id`, `password` | Creates `events/{event_id}` in Firestore (defaults to `English`). |
| `POST` | `/add_event_player` | `event_id`, `player_id` *(display name)* | Creates `sessions/{name}-{uuid}` with `attempt_1` random target; returns `{"player_id": "..."}`. |
| `POST` | `/set_active_session` | `event_id`, `player_id` | Sets `events/{event_id}.current_player` for live venue screens. |
| `POST` | `/add_attempt` | `event_id`, `player_id`, `attempt_no` | Initializes `attempt_2` or `attempt_3` with a random target quadrant. |
| `POST` | `/set_active_attempt` | `event_id`, `player_id`, `attempt_no` | Updates `sessions/{player_id}.current_attempt`. |
| `POST` | `/upload_video` | **Multipart Form**: `player_id`, `attempt_no`, `video_type` (`shot` \| `player`), `file` | Transcodes clip to H.264 MP4, uploads to GCS, and triggers `advance_session_pipeline`. |
| `POST` | `/update_session_status` | `status` (`ready` \| `recording` \| `recorded` \| `ended`), `player_id` | Updates session status; passing `ended` locks `final_completed_attempts` and triggers report compilation. |
| `POST` | `/generate_welcome_audio` | `event_id`, `player_id` | Synthesizes localized welcome WAV audio (`welcome_audio_url`). |
| `POST` | `/generate_pre_attempt_audio` | `event_id`, `player_id`, `attempt_no` | Synthesizes target callout WAV audio (`attempt_{n}.audio_url`). |
| `POST` | `/generate_outro_audio` | `event_id`, `player_id` | Synthesizes session wrap-up WAV audio (`outro_audio_url`). |
| `POST` | `/generate_feedback_audio` | `event_id`, `player_id`, `attempt_no` | Synthesizes spoken coaching audio (`attempt_{n}.coaching_audio`). |
| `POST` | `/call_runtime_agent` | `query`, `player_id`, `attempt_no`, `event_id` *(opt)* | Directly invokes the Agent Runtime workflow and generates feedback TTS. |
| `POST` | `/generate_player_image` | `player_id` | Nudges Stage 1 hero portrait synthesis via the reconciler. |
| `POST` | `/generate_card` | `player_id` | Triggers Stage 2 Pillow collectible player card composition. |
| `POST` | `/generate_html` | `player_id`, `event_id` | Triggers standalone HTML coaching report compilation. |
| `POST` | `/advance_pipeline` | `player_id`, `event_id` *(opt)* | Explicitly runs the idempotent pipeline reconciler. |
| `POST` | `/retry_report` | `player_id`, `event_id` *(opt)* | Resets failed/stuck stage flags and re-runs missing assets + HTML compilation. |
| `POST` | `/update_admin_settings` | `admin_control` (`language` \| `test_mode`), `event_id`, `value` | Updates event language or test mode flag. |
| `DELETE` | `/delete_session` | `player_id` | Deletes `sessions/{player_id}`. |
| `DELETE` | `/delete_attempt` | `player_id`, `attempt_no` | Removes `attempt_{n}` from `sessions/{player_id}`. |

### Agent Runtime `:query` Contract (`Agent/server.py`)

**Request (`POST /api/reasoning_engine` or Gemini Platform `:query`)**:
```json
{
  "class_method": "query",
  "input": {
    "query": "Analyze football penalty kick technique, trajectory, and velocity",
    "player_id": "Alex-4f9c2d10-...",
    "attempt_no": 1,
    "language": "English"
  }
}
```

**Response**:
```json
{
  "output": {
    "result": "success",
    "feedback": "Great strike, Alex! Your angled approach and firm plant foot drove the ball cleanly into the top-right corner...\n\nKeep your chest slightly lower over the ball on your next kick...",
    "overall_score": 93,
    "end_trajectory": "top_right",
    "target_zone": "top_right",
    "top_speed_mph": 53.0,
    "score_summary": "Overall Shot Score: 93/100"
  }
}
```

---

## Getting Started

### Prerequisites
- **Python 3.11+** (Python 3.12 recommended for `Agent/`) and **FFmpeg** installed locally
- Active **Google Cloud Project** with billing and **Gemini Platform** enabled
- **Cloud Firestore** database initialized in Native mode
- Four **Google Cloud Storage** buckets (videos, audio, HTML reports, and player cards)
- [`agents-cli`](https://pypi.org/project/agents-cli/) installed for Agent Runtime deployment

### 1. Local Development Setup

#### Step A: Authenticate & Configure Environment Files
```bash
gcloud auth application-default login
gcloud config set project YOUR_GCP_PROJECT_ID
```

#### Step B: Run the Agent Runtime Locally (`port 8080`)
```bash
cd Agent
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env
# Edit Agent/.env with your PROJECT_ID and FIRESTORE_ID

uvicorn server:app --reload --host 0.0.0.0 --port 8080
```

#### Step C: Run the Backend Gateway Locally (`port 8000`)
```bash
cd Backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env
# Edit Backend/.env with your PROJECT_ID, FIRESTORE_ID, GCS buckets,
# and set AGENT_RUNTIME_URL="http://localhost:8080/api/reasoning_engine" for local testing

uvicorn main:app --reload --host 0.0.0.0 --port 8000
```
Interactive OpenAPI docs are available at `http://localhost:8000/docs`, and offline unit tests can be run from the repository root via:
```bash
pytest Backend/tests/test_accuracy_gating.py \
       Backend/tests/test_physics_and_retry.py \
       Backend/tests/test_pipeline_reliability.py \
       Backend/tests/test_two_stage_card.py
```

---

### 2. Production Deployment on Google Cloud

#### Step A: Enable APIs & Configure GCS Buckets
```bash
gcloud services enable \
  run.googleapis.com \
  cloudbuild.googleapis.com \
  firestore.googleapis.com \
  storage.googleapis.com \
  aiplatform.googleapis.com

# Create public-read media buckets (or front with Cloud CDN / signed URLs) and apply CORS:
for BUCKET in YOUR_VIDEO_BUCKET YOUR_AUDIO_BUCKET YOUR_HTML_BUCKET YOUR_CARD_BUCKET; do
  gcloud storage buckets create "gs://${BUCKET}" --location=europe-west1
  gcloud storage buckets update "gs://${BUCKET}" --cors-file=cors-config.json
done
```

#### Step B: Deploy the Multi-Agent Workflow to Gemini Platform Agent Runtime
```bash
cd Agent
cp .env.example .env
# Populate PROJECT_ID, AGENT_ENGINE_LOCATION, FIRESTORE_ID, and STAGING_BUCKET in Agent/.env

./deploy.sh
```
`Agent/deploy.sh` deploys the containerized ADK workflow to **Gemini Platform Agent Runtime** and automatically writes the resulting `:query` endpoint URL into `../Backend/.env`.

#### Step C: Build & Deploy the Backend Gateway to Cloud Run
> [!IMPORTANT]
> **Background Pipeline Tasks Require `--no-cpu-throttling`**: Because `/upload_video` and `/update_session_status` return fast HTTP responses while `advance_session_pipeline` continues executing AI analysis, TTS synthesis, hero portrait generation, and HTML compilation inside FastAPI `BackgroundTasks`, Cloud Run **must** be deployed with `--no-cpu-throttling` (already configured in `Backend/deploy.sh`) so background coroutines are not frozen after HTTP response completion.

```bash
cd ../Backend
# Verify Backend/.env has all bucket names and AGENT_RUNTIME_URL populated

./build.sh
./deploy.sh
```

---

## Environment & Credentials Reference

### Agent Service (`Agent/.env.example`)

| Variable | Description | Sanitized Placeholder |
| :--- | :--- | :--- |
| `PROJECT_ID` | Google Cloud Project ID | `your-gcp-project-id` |
| `AGENT_ENGINE_LOCATION` | Region for Gemini Platform Agent Runtime | `europe-west1` |
| `FIRESTORE_ID` | Cloud Firestore database identifier | `ai-penalty-challenge-db` |
| `STAGING_BUCKET` | GCS staging bucket used during Agent Runtime builds | `gs://your-gcp-project-id-staging` |
| `SERVICE_ACCOUNT` | *(Optional)* Custom IAM service account email | `your-project-number-compute@developer.gserviceaccount.com` |

### Backend Service (`Backend/.env.example`)

| Variable | Description | Sanitized Placeholder |
| :--- | :--- | :--- |
| `PROJECT_ID` | Google Cloud Project ID | `your-gcp-project-id` |
| `AGENT_ENGINE_LOCATION` | Region where Agent Runtime is deployed | `europe-west1` |
| `FIRESTORE_ID` | Cloud Firestore database identifier | `ai-penalty-challenge-db` |
| `PENALTY_VIDEO_STORAGE_BUCKET` | GCS bucket for normalized MP4 `shot` & `player` videos | `your-penalty-videos-bucket` |
| `PENALTY_AUDIO_STORAGE_BUCKET` | GCS bucket for synthesized WAV coaching & host audio | `your-penalty-audio-bucket` |
| `PENALTY_HTML_STORAGE_BUCKET` | GCS bucket for compiled interactive HTML coaching reports | `your-penalty-reports-bucket` |
| `CARD_STORAGE_BUCKET` | GCS bucket for Stage 1 hero portraits & Stage 2 player cards | `your-penalty-cards-bucket` |
| `AGENT_RUNTIME_URL` | Deployed Gemini Platform Agent Runtime `:query` URL | `https://europe-west1-aiplatform.googleapis.com/v1/projects/YOUR_PROJECT_NUMBER/locations/europe-west1/reasoningEngines/YOUR_REASONING_ENGINE_ID:query` |

---

## License

Distributed under the Apache 2.0 License. See `LICENSE` for more information.
