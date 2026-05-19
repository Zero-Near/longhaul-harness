---
name: longhaul-harness
slug: longhaul-harness
version: 5.0.0
description: "Platform-agnostic long-running task orchestration with Knowledge Cards + Vector Index memory. Flat markdown card files (Git-trackable) with LanceDB navigation index. Features: file-driven state machine, forced delegation with knowledge delegation patterns, CLI callback loop (Hook+Webhook), built-in lhmem CLI for card operations (write/recall/fission/reorganize), and three-layer self-propulsion engine."
---

# longhaul-harness

Orchestrate long-running, multi-step tasks across sessions using file-driven state machines, Knowledge Cards + Vector Index memory (lhmem v5), and adapter-based delegation.

## When to Activate

- User needs to execute a complex, multi-step project (10min–hours)
- Keywords: "longhaul", "harness", "multi-step", "cross-session", "task orchestration"
- Tasks that require subagent delegation with isolation and progress tracking

## Dependencies

- **Git** (required) — for version control and rollback
- **jq** (required) — for JSON manipulation
- **RTK CLI** (optional) — for token-efficient command output compression
- **Python 3.10+** — must use **project-level virtual environment** at `{project_root}/.venv/`
  - Windows: `{project_root}/.venv/Scripts/python.exe`
  - Unix: `{project_root}/.venv/bin/python`
  - **NEVER use global Python** (e.g. IP-Grad encryption software restricts global Python access)
- **lancedb, pyarrow, requests** (pre-installed in project `.venv`)
- **Embedding API key** (auto-detected from OpenClaw config or `~/.longhaul/config.json`)

## Directory Structure

```
longhaul-harness/
├── SKILL.md                        # This file — core instruction set
├── references/
│   ├── task-schema.md              # task-manifest.json JSON Schema
│   ├── memory-spec.md              # Self-contained memory system spec (lhmem)
│   ├── delegation-routing.md       # DispatchAdapter delegation routing (v3.5: Hook+Webhook closed loop)
│   ├── process-spec.md             # Per-run progress file management
│   ├── self-propulsion-spec.md     # Three-layer self-propulsion engine
│   ├── acp-integration.md          # ACP protocol reference (platform extension)
│   └── recovery-protocol.md        # Self-repair and rollback protocol
└── scripts/
    ├── validate-task.sh            # L1–L5 automated validation
    ├── rollback.sh                 # Git rollback and state recovery
    ├── longhaul-notify.py          # Claude Code Hook → OpenClaw Webhook
    ├── longhaul-hook-setup.py      # Auto-configure Claude Code Hook
    ├── lhmem.py                    # Memory CLI: write/recall/delete/fission/reorganize/rebuild-index/read
    └── memory_core.py              # Card engine: Knowledge Cards + Vector Index + Fission/Reorganization
```

---

## 1. Initialization

### 1.1 Session Startup SOP

Every new session must run this sequence:

```
Step 1: Check for active runs
  Read: .longhaul/process/REGISTRY.json
  If active_run exists → jump to Step 4 (recovery mode)
  If not → continue

Step 2: Read Git status
  Command: rtk git log --oneline -10

Step 3: Check task-manifest.json
  If exists → read project config and task list
  If not → wait for user to initiate a new task

Step 4: Retrieve project memory
  Use card_recall (three-pass retrieval):
    Pass 1: card_recall(query="technical decisions and known issues", limit=3)
    Pass 2: card_recall(query="recent progress and milestones", limit=3)
    Pass 3: card_recall(query="{current_step_description}", limit=3)

Step 5: Output context summary
  - Project name
  - Active run status (if any)
  - Progress overview (done / in_progress / pending)
  - Next action
```

### 1.2 First-Time Setup

When `.longhaul/` does not exist:

```
1. Create directory structure
   mkdir -p .longhaul/{process,dispatch,logs}

2. Initialize run registry
   Write .longhaul/process/REGISTRY.json (empty registry)

3. Confirm project info
   - Ask user for project name and tech stack
   - Create task-manifest.json

4. Guide user to add tasks
   - Trigger task decomposition flow (see §2)
```

---

## 2. Task Decomposition

### 2.1 Principles

1. **Independently verifiable** — each step has clear completion criteria
2. **Single responsibility** — one step, one goal
3. **Right granularity** — completable in one subagent session (10–60 min)
4. **Clear dependencies** — explicit ordering, no-dependency steps can parallelize
5. **Rollback-safe** — each step maps to an independent Git commit

### 2.2 Flow

```
1. Understand user goal → confirm core deliverables
2. Decompose into phases → 2–5 phases
3. Define steps → 1–5 steps per phase
4. Create progress file → RUN-{id}.md
5. Register in REGISTRY.json
6. Present plan to user → confirm before execution
```

### 2.3 Progress File Template

```markdown
---
run_id: RUN-{timestamp}-{hash}
project: {project_name}
project_root: {project_root}
created_at: {ISO timestamp}
updated_at: {ISO timestamp}
status: pending
current_step: 1
total_steps: {N}
auto_run: true
max_retries: 3
---

## Goal
> {User's original goal}

## Next Action
> {Description of the first step to execute}

## Steps
### Step 1: {Title} ⏳ pending
- **Task**: {Task description}
- **Dependencies**: none

### Step 2: {Title} ⏳ pending
...

## Context Memory
> (empty)

## Error Log
> (empty)
```

Full schema: [references/process-spec.md](references/process-spec.md)

---

## 3. Main Execution Loop

```
┌──────────────────────────────────────────────────────┐
│                  Main Execution Loop                  │
├──────────────────────────────────────────────────────┤
│                                                      │
│  1. Read progress file                               │
│     ├─ Parse status / current_step / Next Action     │
│     └─ No active run → idle, wait                   │
│                                                      │
│  2. Select next step                                 │
│     ├─ Current step in_progress → check subagent     │
│     └─ Current step pending → dispatch               │
│                                                      │
│  3. Delegate execution (see §4)                      │
│     ├─ Write delegation context files                │
│     ├─ Call DispatchAdapter.dispatch()               │
│     └─ Wait for completion signal                    │
│                                                      │
│  4. Validate results (see §6)                        │
│     ├─ Read status.json                              │
│     ├─ L1–L4 validation                             │
│     └─ Update progress file                          │
│                                                      │
│  5. Handle result                                    │
│     ├─ Success → update memory + advance + Next Act  │
│     └─ Failure → retry / rollback (see §6)          │
│                                                      │
│  6. Continue or finish                               │
│     ├─ More pending steps → loop                     │
│     └─ All done → mark done → output summary         │
│                                                      │
└──────────────────────────────────────────────────────┘
```

### 3.1 File-Driven Communication

Main agent and subagent interact **exclusively through files**:

```
Main Agent                          Subagent
    │                                   │
    ├── write context.md ────────────►  │
    │   write task.json                 │
    │                                   ├── read context.md
    │                                   ├── read progress file
    │                                   ├── execute task
    │   ◄──────── write status.json ──┤
    │                                   ├── update progress file
    ├── read status.json                │
    └── verify progress update          │
```

**Core constraint**: Main agent never passes task information through the context window. Everything flows through `.longhaul/dispatch/` and `.longhaul/process/`.

---

## 4. Task Delegation

### 4.1 Why Delegate: Context Window Protection

**The main agent's context is the most precious resource.** LLM context windows have capacity limits, and the large volume of "process context" generated during task execution (file lookups, file reads, intermediate calculations) typically lacks long-term value. If it accumulates in the main agent's context:

1. **Context overflow (Over Limit)** — a single file reading session can exceed the limit, preventing further progress
2. **Compression loss** — even with compression mechanisms, important instructions and state information can be compressed away
3. **Attention dilution** — an overly long context causes the model to lose focus on critical instructions

**The core value of delegation: isolating process context.**

```
❌ Without delegation (process context pollutes main agent):
Main Agent → reads 50 files → generates 200K tokens of process context → context full → cannot continue

✅ With delegation (process context stays in subagent):
Main Agent → dispatches task → Sub Agent reads 50 files → results stored in memory
Main Agent only receives: "Done, N findings stored in memory scope=project:{root}"
```

**Knowledge Delegation Pattern (Research → Memory → Production):**

```
Phase 1: Research
  Main Agent → dispatches multiple Sub Agents → each Sub Agent handles a portion of research
  Sub Agents store findings in memory (card_write)
  Main Agent only knows: "Research complete, N findings stored in memory"

Phase 2: Production
  Main Agent → dispatches production task Sub Agent
  Production Sub Agent retrieves knowledge from memory as needed (card_recall)
  Production Sub Agent's process context does not pollute main agent
```

### 4.2 Core Principle: Forced Delegation

**All non-trivial task steps must be delegated to subagents. The main agent is only responsible for scheduling, validation, and advancement.**

The main agent itself is only allowed to perform these operations:
- Read/update progress files (RUN-{id}.md, REGISTRY.json)
- Retrieve a small number of project memories (limit=3)
- Write delegation context (context.md / task.json)
- Read subagent results (status.json / result.md)
- Perform L1-L2 validation
- Advance to next step / handle failures

**The main agent must never execute**:
- ❌ Reading large numbers of files (>3)
- ❌ Searching materials / crawling web pages
- ❌ Writing large amounts of code (>50 lines)
- ❌ Running build / test commands (delegate to subagent)
- ❌ Any operation that would generate large amounts of process context

**Only exception**: When all delegation methods are unavailable, the main agent may execute simple steps itself (<3 files, <20 lines of code), but must record the degradation event in the progress file.

### 4.3 Platform Auto-Detection

```
Step 1: Detect platform native subagent capability
  ├── OpenClaw → sessions_spawn available → use Native Subagent (preferred)
  ├── Claude Code → Agent tool available → use Agent tool (preferred)
  └── Other platforms → no native subagent → proceed to Step 2

Step 2: Check user-specified delegation target
  ├── User specified a target platform (e.g. "delegate code writing to Claude Code")
  │   ├── Detect if ACP is available → available → use ACP Protocol
  │   └── ACP not available → use CLI to invoke target platform
  └── User did not specify → use CLI to invoke available external tools

Step 3: Fallback
  └── All delegation methods unavailable → main agent executes itself (simple steps only) + record degradation
```

### 4.4 User-Specified Delegation

Users can specify delegation targets for steps during task creation or execution:

```
Examples:
  "Delegate frontend code writing to Claude Code"
  "Use OpenClaw subagent for research tasks, Claude Code for code generation"
  "Assign this API design task to Claude"
```

**Cross-platform delegation decision chain** (example: OpenClaw delegating to Claude Code):

```
User: "Delegate code writing task to Claude Code"
    ↓
Step 1: Detect ACP availability
  ├── ACP agentId is configured and callable → ACP available
  │   → sessions_spawn(runtime="acp", agentId="claude-code")
  │   → Advantage: full isolation + session resume + output retrieval
  │
  └── ACP not configured or unavailable
      ↓
Step 2: Degrade to CLI invocation
  → coding-agent skill dispatch mode
  → or direct invocation of claude / codex CLI
  → Current limitation: difficult to capture output in CLI mode
  → TODO: improve CLI output capture and callback mechanism
```

**ACP Availability Detection** (detection only, do not configure for the user):

```
Detection conditions (any one satisfied means available):
1. acp.allowedAgents in openclaw.json contains the target agentId
2. acp.defaultAgent is configured
3. Host can successfully call sessions_spawn(runtime="acp") without error
```

### 4.5 Delegation Flow

```
Step 1: Prepare delegation context
  - Create .longhaul/dispatch/{step-id}/
  - Write context.md (prompt + key context)
  - Write task.json (structured task data)
  - For knowledge delegation: include card_write instructions

Step 2: Execute platform auto-detection (§4.3)
  - Detect native subagent capability
  - Check user-specified delegation target
  - Select adapter

Step 3: Dispatch to subagent
  - Call adapter.dispatch(taskId, contextPath)
  - Record assigned_to in progress file
  - Start monitoring

Step 4: Monitor execution
  - Heartbeat tick checks .longhaul/dispatch/{step-id}/status.json
  - Or wait for push notification (OpenClaw native)
  - Timeout handling per step config

Step 5: Handle result
  - Read status.json
  - Validate (L1–L4)
  - Update progress file
  - For knowledge delegation: verify card_write was called
```

### 4.6 Delegation Context Templates

**General Task Template:**

```markdown
## Task
{Current step's task description}

## Project Info
- Root: {project_root}
- Tech stack: {tech_stack}

## Progress File
Path: .longhaul/process/RUN-{run-id}.md
Read this file for full context.

## Current Step
Step {n} / {total}

## Requirements
1. Complete only the above task — nothing extra
2. After completion, update progress file step status → done, fill in Result
3. Ensure no regressions (build / tests)
4. Git commit: "feat(step-{n}): {description}"
5. If stuck → mark blocked, explain why

## Validation Criteria
{validation_criteria}

## Related Memories
{retrieved_memories, max 5}
```

**Knowledge Research Template (Research):**

```markdown
## Task
{Research topic description}

## Project Info
- Root: {project_root}

## Instructions
1. Research {topic}, covering the following aspects:
   - {aspect_1}
   - {aspect_2}
   - {aspect_3}
2. Store each key finding in memory:
   card_write(content="Finding content", category="tech_decision", tags=["research"])
3. After completion, count: N findings stored in total

## Progress File
Path: .longhaul/process/RUN-{run-id}.md
Update Step {n} Result: "Research complete, N findings stored in memory"

## Output
After completion, write to status.json:
  status: "done"
  result_summary: "Research complete, N findings stored in memory"
  memory_count: {N}
```

**Production Task Template (Production):**

```markdown
## Task
{Production task description}

## Project Info
- Root: {project_root}

## Instructions
1. First retrieve relevant knowledge from memory:
   card_recall(query="{related topic}", limit=5)
2. Complete the task based on retrieved knowledge
3. If knowledge is insufficient, describe what is missing in the task

## Progress File
Path: .longhaul/process/RUN-{run-id}.md
Update Step {n} Result: "Completed {deliverable description}"

## Requirements
- Ensure no build/test regressions
- Git commit: "feat(step-{n}): {description}"

## Validation Criteria
{validation_criteria}
```

Full protocol: [references/delegation-routing.md](references/delegation-routing.md)

---

## 5. Self-Propulsion Engine

### 5.1 Three-Layer Architecture

```
Layer 3: User trigger (fallback)
  → User types "continue" / "status" to resume

Layer 2: Platform heartbeat (acceleration)
  → Auto-scheduled ticks (CronCreate / native heartbeat / system cron)

Layer 1: File-driven (core)
  → Progress file Next Action field — any session can continue
```

Full spec: [references/self-propulsion-spec.md](references/self-propulsion-spec.md)

### 5.2 Heartbeat Configuration

**Detect platform and start heartbeat**:

```
Claude Code:
  CronCreate(cron="*/5 * * * *",
    prompt="Read .longhaul/process/REGISTRY.json → active_run → progress file → execute Next Action",
    recurring=true, durable=true)

OpenClaw:
  heartbeat.enabled: true
  isolatedSession: true
  contextFiles: [.longhaul/process/REGISTRY.json, SKILL.md]

Other platforms:
  Output setup guide; user configures cron manually
```

### 5.3 Dynamic Intervals

| Scenario | Interval |
|----------|----------|
| Active subagent running | 2 min |
| Active step awaiting dispatch | 5 min |
| Waiting for external condition | 15 min |
| All done (daytime) | 1 hour |
| Night / weekend (power save) | 2–4 hours |
| No active run | No heartbeat |

### 5.4 User Commands

| Command | Function |
|---------|----------|
| `continue` | Resume active run |
| `status` | Show progress overview |
| `retry step N` | Retry a failed step |
| `pause` | Pause current run |
| `new task` | Pause current, start new run |

---

## 6. Validation & Recovery

Full spec: [references/recovery-protocol.md](references/recovery-protocol.md)

### 6.1 Validation Layers

| Layer | What | Pass Condition | On Failure |
|-------|------|---------------|------------|
| **L1** | status.json status | == "done" | Retry |
| **L2** | Progress file step status | Marked ✅ done | Prompt subagent to update |
| **L3** | Git commit | Matching commit exists | Rollback + redispatch |
| **L4** | Build | Exit code 0 | Rollback + redispatch |
| **L5** | Tests | Exit code 0 | Dispatch fix task |

### 6.2 Error Handling

| Error Type | Strategy |
|-----------|----------|
| Compile error | Rollback → redispatch (attach error info) |
| Test failure | No rollback → dispatch targeted fix task |
| Logic error | Log as known_issue → notify user |
| Subagent timeout | Retry (optionally switch adapter) |
| Subagent crash | Redispatch |

### 6.3 Rollback

```bash
bash scripts/rollback.sh --task-id {step-id} --project-root {project_root}
```

**Safety constraints**:
- Save snapshot before rollback
- No more than 2 consecutive rollbacks
- Protect progress files from git reset

### 6.4 Retry Management

- Per-step max retries: 3
- Global max retries: 10
- Retries exhausted → mark failed → notify user → await decision

---

## 7. Built-in Memory System (lhmem)

**v5.0: Knowledge Cards + Vector Index architecture.** Card files are flat markdown (Git-trackable). LanceDB serves as a navigation index only. The vector index is fully rebuildable from card files.

Full spec: [references/memory-spec.md](references/memory-spec.md)

### 7.1 Architecture

```
┌──────────────────────────────────────────────────────┐
│          lhmem v5.0 — Knowledge Card System           │
│                                                       │
│  ┌────────────────────────────────────────────────┐  │
│  │  Knowledge Cards (Source of Truth)              │  │
│  │  .longhaul/memory/knowledge/*.md                │  │
│  │  - Flat directory, no subdirectories            │  │
│  │  - Each file = one coherent knowledge topic     │  │
│  └──────────────────────┬─────────────────────────┘  │
│                         │                              │
│  ┌──────────────────────▼─────────────────────────┐  │
│  │  Vector Index (Navigation)                      │  │
│  │  .longhaul/memory/lancedb/card_index/           │  │
│  │  - summary + vector + file_name                 │  │
│  │  - Rebuildable via: lhmem.py rebuild-index      │  │
│  └────────────────────────────────────────────────┘  │
│                                                       │
│  Three Primitives:                                    │
│    Write: append to card or create new + update index │
│    Fission: 1 card -> N cards (LLM judges)            │
│    Reorganization: N cards -> M cards (LLM judges)    │
└──────────────────────────────────────────────────────┘

Platform compatibility:
  OpenClaw (Native/ACP) -> card_write / card_recall (native tools)
  Claude Code (CLI)     -> lhmem.py write / lhmem.py recall
  Any platform          -> lhmem.py (Python 3.10+)
```

### 7.2 Three Primitives

| Operation | Trigger | Action |
|-----------|---------|--------|
| **Write** | New knowledge produced | Append to existing card or create new card + update index |
| **Fission** | Card is semantically mixed (LLM judges) | Split 1 card into N focused cards, update index |
| **Reorganization** | Search returns many scattered cards on same topic | Regroup N cards into M optimally organized cards, update index |

**Convergence**: Through repeated fission-reorganization cycles, the system converges to optimal grouping that works from multiple query perspectives.

### 7.3 CLI Reference

> **IMPORTANT**: All `python` commands below MUST use the project-level venv:
> - Windows: `{project_root}/.venv/Scripts/python.exe scripts/lhmem.py ...`
> - Unix: `{project_root}/.venv/bin/python scripts/lhmem.py ...`
> - NEVER use bare `python` (global).

```bash
# Initialize (first use or verify config)
{project_root}/.venv/bin/python scripts/lhmem.py setup

# Write a new card
{project_root}/.venv/bin/python scripts/lhmem.py write --text "Finding content" --category tech_decision --tag auth --importance 0.85

# Append to existing card
{project_root}/.venv/bin/python scripts/lhmem.py write --text "Additional finding" --file auth.md --append

# Recall (semantic search)
{project_root}/.venv/bin/python scripts/lhmem.py recall --query "Search content" --limit 5

# Read a specific card
{project_root}/.venv/bin/python scripts/lhmem.py read --file auth.md

# List cards
{project_root}/.venv/bin/python scripts/lhmem.py list --category tech_decision

# Update card metadata
{project_root}/.venv/bin/python scripts/lhmem.py update --file auth.md --importance 0.9

# Delete cards
{project_root}/.venv/bin/python scripts/lhmem.py delete --file auth.md --confirm

# Fission (split one card into multiple)
{project_root}/.venv/bin/python scripts/lhmem.py fission --source auth.md --targets '[{"file_name":"auth-session.md","content":"...","category":"tech_decision","tags":["auth","session"],"importance":0.8}]'

# Reorganize (regroup multiple cards)
{project_root}/.venv/bin/python scripts/lhmem.py reorganize --sources "a.md,b.md,c.md" --targets '[{"file_name":"auth.md","content":"...","category":"tech_decision","tags":["auth"],"importance":0.85}]'

# Rebuild vector index from card files
{project_root}/.venv/bin/python scripts/lhmem.py rebuild-index

# Statistics (includes orphan detection)
{project_root}/.venv/bin/python scripts/lhmem.py stats

# Migrate from v4 (pure LanceDB memories)
{project_root}/.venv/bin/python scripts/lhmem.py migrate-v4 --dry-run
{project_root}/.venv/bin/python scripts/lhmem.py migrate-v4

# Compact old/low-importance cards
{project_root}/.venv/bin/python scripts/lhmem.py compact --max-age-days 90 --dry-run
```

### 7.4 Configuration

Embedding API configuration (auto-detected by priority):

| Source | Configuration Method |
|--------|---------------------|
| Environment variable | `LONGHAUL_MEMORY_API_KEY=sk-xxx` |
| Global config | `~/.longhaul/config.json` → `embedding.api_key` |
| OpenClaw | `~/.openclaw/openclaw.json` → memory-lancedb-pro config (auto-read) |

### 7.5 Memory Categories

| Category | Purpose | Lifecycle |
|----------|---------|-----------|
| `tech_decision` | Architecture decisions | Permanent |
| `known_issue` | Bugs, pitfalls | Long-term |
| `code_pattern` | Code conventions | Long-term |
| `progress_summary` | Milestones | Medium-term |
| `working_memory` | Temporary artifacts | Short-term |
| `fact` | General knowledge | Long-term |
| `preference` | User preferences | Permanent |
| `decision` | Decisions | Long-term |

### 7.6 Write Triggers

| Event | Category | Method |
|-------|----------|--------|
| Step completed (ACP/Native) | `progress_summary` | `card_write(append=True)` |
| Step completed (CLI) | `progress_summary` | `lhmem.py write --file progress.md --append` |
| Technical decision | `tech_decision` | Same as above |
| Bug encountered | `known_issue` | Same as above |

### 7.7 Migration from v4

Migrate existing LanceDB memories to knowledge cards:

```bash
# Preview first
{project_root}/.venv/bin/python scripts/lhmem.py migrate-v4 --dry-run

# Execute migration
{project_root}/.venv/bin/python scripts/lhmem.py migrate-v4
```

After migration:
- Review created cards for coherence
- Run fission on cards with mixed topics
- Run reorganize on overlapping cards
- Old `memories` table preserved for safety (delete manually)

---

## 8. RTK Integration

RTK CLI compresses command output to reduce token consumption.

### Must use rtk

```bash
rtk git log --oneline -10
rtk git diff
rtk git status
rtk cargo build / rtk tsc / rtk next build
rtk cargo test / rtk vitest run / rtk playwright test
```

### Can skip rtk

```bash
git status --short
git branch -a
jq '.field' file.json
ls -1
```

---

## 9. Script Reference

### Project Python Environment

**All Python scripts MUST run via the project-level `.venv`**, never global Python:
```
# Windows
{project_root}/.venv/Scripts/python.exe scripts/lhmem.py ...

# Unix
{project_root}/.venv/bin/python scripts/lhmem.py ...
```

Reason: Some environments (e.g. IP-Grad encryption software) restrict global Python access. The project `.venv` is always accessible and contains all required dependencies.

### lhmem.py (v5.0)

**Knowledge Card system CLI** — flat markdown cards + LanceDB vector index.

```bash
{project_root}/.venv/bin/python scripts/lhmem.py setup                 # Verify config + initialize
{project_root}/.venv/bin/python scripts/lhmem.py write --text "..."    # Write card
{project_root}/.venv/bin/python scripts/lhmem.py recall --query "..."   # Semantic search
{project_root}/.venv/bin/python scripts/lhmem.py read --file "..."      # Read specific card
{project_root}/.venv/bin/python scripts/lhmem.py list                   # List all cards
{project_root}/.venv/bin/python scripts/lhmem.py update --file "..."    # Update card
{project_root}/.venv/bin/python scripts/lhmem.py delete --file "..."    # Delete card
{project_root}/.venv/bin/python scripts/lhmem.py fission --source "..." # Split card
{project_root}/.venv/bin/python scripts/lhmem.py reorganize             # Regroup cards
{project_root}/.venv/bin/python scripts/lhmem.py rebuild-index          # Rebuild vector index
{project_root}/.venv/bin/python scripts/lhmem.py stats                  # Statistics
{project_root}/.venv/bin/python scripts/lhmem.py migrate-v4 --dry-run   # Migrate from v4
{project_root}/.venv/bin/python scripts/lhmem.py compact --dry-run      # Compact old cards
```

Dependencies: `pip install lancedb pyarrow requests` (install into project `.venv`)

### validate-task.sh

```bash
bash scripts/validate-task.sh --task-id {id} --level {L1|L2|L3|L4|all} --project-root {root}
```

### rollback.sh

```bash
bash scripts/rollback.sh --task-id {id} --project-root {root}
```

### longhaul-notify.py (v3.5)

Claude Code Hook → OpenClaw Webhook. See delegation-routing.md §9 for details.

### longhaul-hook-setup.py (v3.5)

Auto-configure Claude Code Hook. See delegation-routing.md §9.5 for details.

---

## 10. End-to-End Flow

```
User initiates task
    │
    ▼
┌─────────────────────────────────────────┐
│ Initialize (§1)                         │
│ ├─ Read REGISTRY.json                   │
│ ├─ Read progress file (if active run)   │
│ ├─ Retrieve project memory              │
│ └─ Output context summary               │
└──────────────────┬──────────────────────┘
                   │
                   ▼
┌─────────────────────────────────────────┐
│ Decompose tasks (§2)                    │
│ ├─ Understand goal → define steps       │
│ ├─ Create RUN-{id}.md progress file     │
│ ├─ Register in REGISTRY.json            │
│ └─ Confirm plan with user              │
└──────────────────┬──────────────────────┘
                   │
                   ▼
┌─────────────────────────────────────────┐
│ Main execution loop (§3)                │
│                                         │
│  Read progress → Select step →          │
│  Delegate (§4) → Monitor →              │
│  Validate (§6) → Advance / Retry →      │
│  Loop until all steps done              │
│                                         │
│  Self-propulsion (§5) drives this loop  │
│  via heartbeat ticks                    │
└──────────────────┬──────────────────────┘
                   │
                   ▼
          Project complete, output summary
```
