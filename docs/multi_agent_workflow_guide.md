# 📓 Mastering Graph-Based Multi-Agent Workflows in Google ADK 2.0
> **A Notebook-Style Guide to Parallel Multimodal Reasoning, State Management, and Context Preservation**

---

## 🧭 Introduction & Mental Model

When building complex AI systems—such as real-time sports performance analysis—a single LLM prompt often struggles with:
1. **Context Pollution:** Asking one prompt to simultaneously analyze body biomechanics, measure shot velocity, determine goal quadrant accuracy, write motivational coaching, and calculate an unbiased mathematical score leads to hallucinations or skipped constraints.
2. **Sequential Latency:** Running analysis steps one-by-one linearly triples or quadruples execution time.
3. **Loss of Determinism:** Free-form text outputs require brittle regex parsers to extract numbers, coordinates, and database flags.

### The Solution: The Graph-Based Multi-Agent Workflow

```mermaid
graph TD
    classDef agent fill:#1a73e8,stroke:#174ea6,stroke-width:2px,color:#fff;
    classDef join fill:#f9ab00,stroke:#e37400,stroke-width:2px,color:#202124;
    classDef func fill:#34a853,stroke:#137333,stroke-width:2px,color:#fff;
    classDef event fill:#ea4335,stroke:#c5221f,stroke-width:2px,color:#fff;

    START([🎬 START: Dual Video Stream URIs]) --> T[technique_agent<br/>Gemini Helium]:::agent
    START --> S[speed_agent<br/>Gemini Helium]:::agent
    START --> A[accuracy_agent<br/>Gemini Helium]:::agent

    T --> JOIN{analysis_join<br/>JoinNode}:::join
    S --> JOIN
    A --> JOIN

    JOIN --> PREP_SUM[prepare_summarizer_input<br/>Data Transformation]:::func
    PREP_SUM --> SUM[summarizer_agent<br/>Gemini Helium]:::agent
    SUM --> DB_FB[update_firestore_feedback_node<br/>State & DB Writer]:::func

    DB_FB --> PREP_SCORE[prepare_scores_input<br/>Scoring Prompt Synthesizer]:::func
    PREP_SCORE --> SCORE[scores_agent<br/>Gemini Helium]:::agent
    SCORE --> DB_SCORE[update_firestore_scores_node<br/>Recalibration & DB Writer]:::func
    DB_SCORE --> COMPLETE([🎯 Event: Final Score & Output]):::event
```

Instead of a single monolith, the pipeline is modeled as a **Directed Acyclic Graph (DAG)** of specialized agents and pure Python functions coordinated by Google's **Agent Development Kit (ADK)**.

---

## 🔑 The Two Mechanisms of Context Preservation

How do agents know what upstream agents did without cluttering their prompt windows? ADK provides two complementary mechanisms:

```
┌────────────────────────────────────────────────────────────────────────┐
│                        GLOBAL SESSION STATE                            │
│  ctx.state = { "player_name": "Alex", "target": "top_right", ... }    │
└──────────────────────────────────┬─────────────────────────────────────┘
                                   │
                                   ▼
┌──────────────────┐        ┌──────────────┐        ┌──────────────────┐
│  Upstream Node   │───────▶│  Edge Pipe   │───────▶│ Downstream Node  │
│ (Produces Dict)  │        │ (node_input) │        │ (Consumes Input) │
└──────────────────┘        └──────────────┘        └──────────────────┘
```

1. **Direct Edge Data-Flow (`node_input`)**:
   - When Node A connects to Node B via an edge `(NodeA, NodeB)`, the return value of Node A is passed directly as `node_input` to Node B.
   - When multiple nodes connect to a `JoinNode`, their outputs are aggregated into a dictionary keyed by the agent names: `{"technique_agent": {...}, "speed_agent": {...}, "accuracy_agent": {...}}`.

2. **Session State Store (`ctx.state`)**:
   - A persistent key-value store tied to the user's `session_id`.
   - Configured via `output_key` on `LlmAgent` definitions (e.g. `output_key="technique_analysis"` automatically writes the structured Pydantic object into `ctx.state["technique_analysis"]`).
   - Accessible by middleware functions (`ctx.state.get(...)` and `ctx.state["key"] = val`).

---

## 💻 Code Walkthrough (Notebook Cells)

Let's break down each component step-by-step with executable code patterns.

---

### Cell 1: Environment & Type-Safe Schemas

We start by defining Pydantic models for every agent's output. This guarantees that LLM responses adhere strictly to structured JSON schemas rather than unpredictable conversational text.

```python
# [Cell 1: Imports & Pydantic Schemas]
import os
import json
from pydantic import BaseModel, Field

# Enable Gemini Platform backend for Google GenAI SDK
os.environ["GOOGLE_GENAI_USE_VERTEXAI"] = "True"
os.environ["GOOGLE_CLOUD_LOCATION"] = "global"

from google.adk.agents import LlmAgent
from google.adk.workflow import Workflow, JoinNode
from google.adk.events.event import Event
from google.adk.apps import App
from google.adk.runners import InMemoryRunner
from google.genai import types

# 1. Technique Analysis Schema (Side-view biomechanics)
class TechniqueAnalysis(BaseModel):
    feedback: str = Field(description="Detailed analysis of stick handling, posture, and follow through")

# 2. Speed & Power Analysis Schema
class SpeedAnalysis(BaseModel):
    feedback: str = Field(description="Analysis of the speed and power of the shot in 2 sentences")

# 3. Accuracy Analysis Schema (Vision ground-truth landing spot)
class AccuracyAnalysis(BaseModel):
    landing_zone: str = Field(
        description="The exact observed landing spot from one of the 22 canonical zones "
                    "(e.g. 'top_left', 'bottom_right', 'hit_left_post_low', 'miss_low_right')"
    )
    is_direct_target_hit: bool = Field(
        default=False, 
        description="True if the shot hit the assigned target quadrant directly inside the net"
    )
    feedback: str = Field(
        description="Analysis of the accuracy, trajectory, and landing spot in 2 sentences."
    )

# 4. Coaching Synthesis Schema
class CoachingSummary(BaseModel):
    feedback: str = Field(description="2 structured paragraphs of coaching feedback in clean plain text.")
    end_trajectory: str = Field(default="top_right", description="Canonical landing spot")
    top_speed_mph: float = Field(default=70.0, description="Estimated shot top speed in MPH")

# 5. Granular Scoring Breakdown Schema
class ShotScore(BaseModel):
    accuracy_score: int = Field(description="Accuracy score (0-40 points)")
    technique_score: int = Field(description="Technique score (0-30 points)")
    speed_score: int = Field(description="Speed & Power score (0-30 points)")
    overall_score: int = Field(description="Sum of accuracy + technique + speed (0-100)")
    reasoning: str = Field(description="1-2 sentences explaining the point calculation")
```

---

### Cell 2: Instantiating Specialized Agents with `output_key`

Each `LlmAgent` is configured with:
- **`model`**: The Gemini foundation model (e.g., `gemini-3.8-flash` for high-throughput video reasoning).
- **`instruction`**: The specialized system prompt.
- **`output_schema`**: The Pydantic model enforcing output structure.
- **`output_key`**: The exact key where ADK will store the parsed result in `ctx.state`.

```python
# [Cell 2: LlmAgent Instantiations]
from instructions import (
    technique_instruction, 
    speed_instruction, 
    accuracy_instruction, 
    summarizer_instruction, 
    scores_instruction
)

# Step 1: Parallel Vision Extractors
technique_agent = LlmAgent(
    model="gemini-3.8-flash",
    name="technique_agent",
    description="Analyzes stick handling, wrist snap, and biomechanical posture",
    instruction=technique_instruction,
    output_schema=TechniqueAnalysis,
    output_key="technique_analysis"       # <-- Automatically saved to ctx.state["technique_analysis"]
)

speed_agent = LlmAgent(
    model="gemini-3.8-flash",
    name="speed_agent",
    description="Analyzes speed, ball velocity, and shot power",
    instruction=speed_instruction,
    output_schema=SpeedAnalysis,
    output_key="speed_analysis"           # <-- Automatically saved to ctx.state["speed_analysis"]
)

accuracy_agent = LlmAgent(
    model="gemini-3.8-flash",
    name="accuracy_agent",
    description="Identifies the exact landing spot among 22 canonical zones",
    instruction=accuracy_instruction,
    output_schema=AccuracyAnalysis,
    output_key="accuracy_analysis"        # <-- Automatically saved to ctx.state["accuracy_analysis"]
)

# Step 2: Synthesis & Coaching Agent
summarizer_agent = LlmAgent(
    model="gemini-3.8-flash",
    name="summarizer_agent",
    description="Synthesizes feedback from upstream extractions into coaching commentary",
    instruction=summarizer_instruction,
    output_schema=CoachingSummary,
    output_key="coaching_summary"         # <-- Automatically saved to ctx.state["coaching_summary"]
)

# Step 3: Calibrated Scoring Agent
scores_agent = LlmAgent(
    model="gemini-3.8-flash",
    name="scores_agent",
    description="Calculates calibrated rubric scores based on visual ground truth",
    instruction=scores_instruction,
    output_schema=ShotScore,
    output_key="shot_score"               # <-- Automatically saved to ctx.state["shot_score"]
)
```

---

### Cell 3: Data Transformation Nodes (The Context Bridges)

Instead of passing massive raw conversation histories to downstream agents, we write lightweight **Transformation Nodes**. 

A transformation node takes the dictionary output from the `JoinNode`, extracts the key metrics, formats a clean, focused prompt, and passes it forward.

```python
# [Cell 3: Inter-Agent Context Preparation]
def prepare_summarizer_input(node_input: dict) -> str:
    """
    Consumes the aggregated dictionary from the JoinNode:
    node_input = {
        "technique_agent": {"feedback": "..."},
        "speed_agent": {"feedback": "..."},
        "accuracy_agent": {"landing_zone": "top_right", "is_direct_target_hit": True, "feedback": "..."}
    }
    """
    tech_data = node_input.get("technique_agent", {})
    speed_data = node_input.get("speed_agent", {})
    acc_data = node_input.get("accuracy_agent", {})
    
    tech = tech_data.get("feedback", "")
    speed = speed_data.get("feedback", "")
    acc = acc_data.get("feedback", "")
    acc_zone = acc_data.get("landing_zone", "top_right")
    acc_hit = acc_data.get("is_direct_target_hit", False)
    
    miss_shot = "miss" in str(acc_zone).lower()
    post_hit = "hit_" in str(acc_zone).lower() or "post" in str(acc_zone).lower()
    
    # Return a structured markdown string to be used as the prompt for summarizer_agent
    return (
        f"Aggregated Video Analyses:\n"
        f"--- Technique ---\n{tech}\n\n"
        f"--- Speed & Power ---\n{speed}\n\n"
        f"--- Accuracy (Visual Ground Truth) ---\n"
        f"Observed Landing Zone: {acc_zone}\n"
        f"Direct Target Hit: {acc_hit}\n"
        f"Post Strike: {post_hit}\n"
        f"Shot Missed: {miss_shot}\n"
        f"{acc}\n\n"
        f"NOTE: Choose opening tone strictly based on whether the shot was a direct hit ({acc_hit}), "
        f"a post strike ({post_hit}), or a miss ({miss_shot})."
    )
```

---

### Cell 4: State Preservation & Database Middleware Nodes

Middleware nodes can take `(ctx, node_input)`. This gives the function access to:
1. `ctx.state`: Read session-level variables (e.g. `player_id`, `attempt_no`, `target`).
2. Write side-effects directly to Firestore in real-time before downstream execution completes.
3. Mutate `ctx.state` to ensure downstream nodes have clean fallbacks.

```python
# [Cell 4: Middleware & Persistence Nodes]
from agent_utils import get_db, clean_feedback_text

def update_firestore_feedback_node(ctx, node_input) -> str:
    """
    Extracts the coaching feedback and trajectory, writes to Firestore,
    and stores normalized values in ctx.state.
    """
    player_id = ctx.state.get("player_id")
    attempt_no = ctx.state.get("attempt_no")
    
    # 1. Retrieve the Pydantic model populated by summarizer_agent
    cs = ctx.state.get("coaching_summary")
    feedback_text = getattr(cs, "feedback", "") if hasattr(cs, "feedback") else str(node_input)
    end_traj = getattr(cs, "end_trajectory", "top_right") if hasattr(cs, "end_trajectory") else "top_right"
    speed_mph = getattr(cs, "top_speed_mph", 70.0) if hasattr(cs, "top_speed_mph") else 70.0
    
    # 2. Sanitize text for clean display
    cleaned_feedback = clean_feedback_text(feedback_text)
    
    # 3. Update session state for downstream nodes
    ctx.state["coaching_summary_feedback"] = cleaned_feedback
    ctx.state["end_trajectory"] = end_traj
    ctx.state["top_speed_mph"] = speed_mph
    
    # 4. Asynchronously persist to Firestore document
    if player_id and attempt_no:
        doc_ref = get_db().collection("sessions").document(player_id)
        doc_ref.set({
            f"attempt_{attempt_no}": {
                "feedback": cleaned_feedback,
                "end_trajectory": end_traj,
                "top_speed_mph": speed_mph
            }
        }, merge=True)
        
    return cleaned_feedback
```

---

### Cell 5: Upstream-Grounded Scoring Evaluator

To prevent score hallucination (e.g. giving 95/100 to a player who missed the goal), the `prepare_scores_input` node pulls the assigned target and visual ground-truth metrics from `ctx.state` and constructs a strict mathematical scoring prompt:

```python
# [Cell 5: Grounded Scoring Node]
def prepare_scores_input(ctx, node_input) -> str:
    """Injects visual ground truth and assigned targets into scores_agent."""
    target = ctx.state.get("target")
    end_traj = ctx.state.get("end_trajectory")
    speed_mph = ctx.state.get("top_speed_mph")
    coaching_feedback = ctx.state.get("coaching_summary_feedback")
    
    return (
        f"ASSESSMENT METRICS FOR SCORING:\n"
        f"- Assigned Target: {target}\n"
        f"- Visually Observed Landing Spot: {end_traj}\n"
        f"- Measured Shot Speed: {speed_mph} MPH\n\n"
        f"Coaching Synthesis: {coaching_feedback}\n\n"
        f"Calculate the accurate component scores (Accuracy 0-40, Technique 0-30, Speed 0-30) "
        f"and the sum overall_score (0-100)."
    )
```

---

### Cell 6: Graph Construction with Edges & JoinNode

We connect our agents, joins, and transformation nodes into an ADK `Workflow`:

```python
# [Cell 6: Graph Wiring]
# 1. Instantiate the JoinNode
analysis_join = JoinNode(name="analysis_join")

# 2. Define the Graph Edges
edges = [
    # Fan-Out: "START" triggers 3 agents concurrently
    ("START", (technique_agent, speed_agent, accuracy_agent)),
    
    # Fan-In: All 3 agents join into analysis_join
    ((technique_agent, speed_agent, accuracy_agent), analysis_join),
    
    # Sequential Pipeline: Transformation -> Synthesis -> DB Persistence
    (analysis_join, prepare_summarizer_input),
    (prepare_summarizer_input, summarizer_agent),
    (summarizer_agent, update_firestore_feedback_node),
    
    # Sequential Pipeline: Scoring Preparation -> Scoring Agent -> Score Persistence
    (update_firestore_feedback_node, prepare_scores_input),
    (prepare_scores_input, scores_agent),
    (scores_agent, update_firestore_scores_node),
    
    # Final Output Event
    (update_firestore_scores_node, completed_message_function)
]

# 3. Compile the Workflow
root_agent = Workflow(
    name="root_agent",
    edges=edges
)
```

---

### Cell 7: Executing with Multimodal Inputs in `HockeyApp`

Finally, we wrap the workflow in an ADK `App` with an `InMemoryRunner` and pass Google Cloud Storage video URIs directly to Gemini:

```python
# [Cell 7: App Runner & Execution]
class HockeyApp(App):
    _runner: InMemoryRunner = None

    @property
    def runner(self) -> InMemoryRunner:
        if self._runner is None:
            self._runner = InMemoryRunner(app=self)
        return self._runner

    async def query(self, query: str, player_id: str, attempt_no: int = 1):
        # 1. Initialize State in Session Store
        state_dict = {
            "player_id": player_id,
            "attempt_no": attempt_no,
            "target": "top_right",
            "player_name": "Sarah"
        }
        session = await self.runner.session_service.create_session(
            app_name=self.name, 
            user_id=player_id, 
            session_id=f"session-{player_id}", 
            state=state_dict
        )

        # 2. Attach GCS Video URIs
        parts = [
            types.Part.from_text(text=f"Player: Sarah | Target: top_right\n{query}"),
            types.Part.from_text(text="[Player Side View Video]:"),
            types.Part.from_uri(file_uri="gs://ai-hockey-videos/player_1.mp4", mime_type="video/mp4"),
            types.Part.from_text(text="[Net Facing Goal Video]:"),
            types.Part.from_uri(file_uri="gs://ai-hockey-videos/shot_1.mp4", mime_type="video/mp4")
        ]
        message = types.Content(role='user', parts=parts)

        # 3. Execute Graph Asynchronously
        async for event in self.runner.run_async(
            user_id=player_id, 
            session_id=f"session-{player_id}", 
            new_message=message
        ):
            print(f"Graph Event: {event}")

        # 4. Read final state from session store
        final_session = await self.runner.session_service.get_session(
            app_name=self.name, 
            user_id=player_id, 
            session_id=f"session-{player_id}"
        )
        return final_session.state
```

---

## 📊 Complete State Lifecycle Trace

Here is how `ctx.state` transforms at each step of the pipeline during a live execution:

| Step | Executing Node | `ctx.state` Additions & Mutated Keys |
| :--- | :--- | :--- |
| **0** | `create_session` | `{"player_id": "P-101", "attempt_no": "1", "target": "top_right", "player_name": "Sarah"}` |
| **1** | `technique_agent` | `+ technique_analysis: TechniqueAnalysis(feedback="High backswing, crisp wrist roll...")` |
| **2** | `speed_agent` | `+ speed_analysis: SpeedAnalysis(feedback="Clocked at 78.4 MPH with explosive follow-through.")` |
| **3** | `accuracy_agent` | `+ accuracy_analysis: AccuracyAnalysis(landing_zone="top_right", is_direct_target_hit=True)` |
| **4** | `analysis_join` | *Synchronizes all 3 parallel branches into a single dictionary payload.* |
| **5** | `prepare_summarizer_input` | *Transforms aggregated extractions into a clean prompt string.* |
| **6** | `summarizer_agent` | `+ coaching_summary: CoachingSummary(feedback="...", end_trajectory="top_right", top_speed_mph=78.4)` |
| **7** | `update_firestore_feedback_node` | `+ coaching_summary_feedback: "...", end_trajectory: "top_right"` *(Writes to Firestore)* |
| **8** | `scores_agent` | `+ shot_score: ShotScore(accuracy_score=38, technique_score=26, speed_score=28, overall_score=92)` |
| **9** | `update_firestore_scores_node` | `+ overall_score: 92` *(Recalibrates bounds and writes final score to Firestore)* |

---

## 💡 Key Architectural Takeaways

1. **Decouple Extraction from Synthesis**:
   - Have specialized agents extract specific signals (speed, accuracy, stance) before asking a synthesis agent to generate natural language commentary.
2. **Use Pydantic for Zero-Shot Type Safety**:
   - `output_schema` guarantees fields, data types, and enum validation without string-parsing hacks.
3. **Keep Graph Nodes Pure and Focused**:
   - Agents reason on language; transformation nodes format text; middleware nodes handle side effects (database writes, logging).
4. **Pass Global Identifiers in `ctx.state`**:
   - Store metadata (`player_id`, `attempt_no`, `target`) in `ctx.state` at session creation so that any node in the graph can access them without having to pass them through every agent prompt.
