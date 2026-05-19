# Process Management Spec

> **Scope**: Task progress management and cross-session state persistence for the longhaul-harness Skill
> **Core Objective**: Solve context overflow through file-driven progress management

---

## 1. Design Principles

### 1.1 Core Problems

During long-running task execution, the main agent faces two key challenges:

1. **Context Overflow**: As tasks progress, conversation history grows continuously, eventually exceeding the LLM context window limit
2. **Progress Loss**: A single PROCESS.md file causes different tasks to overwrite each other's progress, making cross-session recovery impossible

### 1.2 Solution

Adopt an architecture of **per-task independent progress files + file-driven state machine**:

- Each user task (one "run") has its own independent progress file
- The main agent and subagents interact through files rather than through context passing
- Progress files are self-contained: reading the file provides the complete context without needing conversation history

### 1.3 Design Constraints

| Constraint | Description |
|------------|-------------|
| **Run isolation** | Progress files of different runs do not interfere with each other and are never overwritten |
| **Project isolation** | Progress files under different project directories are fully independent |
| **Self-contained** | Each progress file contains all information needed to resume execution |
| **Compact** | Progress files contain only summaries; detailed content is stored in log files |

---

## 2. File Structure

### 2.1 Directory Layout

```
{project_root}/
└── .longhaul/
    └── process/
        ├── REGISTRY.json              # Run registry (active run index)
        ├── RUN-20260413103000-a1b2.md  # Run instance 1
        ├── RUN-20260413150000-c3d4.md  # Run instance 2
        └── archive/                   # Archive directory for completed runs
            └── RUN-20260410080000-e5f6.md
```

### 2.2 REGISTRY.json

The run registry tracks all active and recent runs:

```json
{
  "version": "2.0",
  "active_run": "RUN-20260413103000-a1b2",
  "runs": {
    "RUN-20260413103000-a1b2": {
      "status": "in_progress",
      "goal": "Refactor delegation routing to platform-agnostic architecture",
      "created_at": "2026-04-13T10:30:00Z",
      "updated_at": "2026-04-13T11:00:00Z",
      "process_file": "RUN-20260413103000-a1b2.md",
      "total_steps": 8,
      "completed_steps": 3
    },
    "RUN-20260413150000-c3d4": {
      "status": "pending",
      "goal": "Upgrade memory system to LanceDB",
      "created_at": "2026-04-13T15:00:00Z",
      "updated_at": "2026-04-13T15:00:00Z",
      "process_file": "RUN-20260413150000-c3d4.md",
      "total_steps": 5,
      "completed_steps": 0
    }
  },
  "history_limit": 50,
  "auto_archive_days": 30
}
```

**Field descriptions**:

| Field | Type | Description |
|-------|------|-------------|
| `active_run` | string \| null | The currently active run ID; null when no task is active |
| `runs` | object | Run index keyed by run ID |
| `history_limit` | number | Maximum number of runs retained in the REGISTRY |
| `auto_archive_days` | number | Completed runs older than this many days are automatically archived |

---

## 3. Progress File Schema

### 3.1 File Naming

Format: `RUN-{timestamp}-{short_hash}.md`

- `timestamp`: Start time in `YYYYMMDDHHmmss` format
- `short_hash`: 4 random hex characters to prevent collisions
- Example: `RUN-20260413103000-a1b2.md`

### 3.2 File Structure

Progress files use Markdown + YAML frontmatter format:

```markdown
---
run_id: RUN-20260413103000-a1b2
project: longhaul-harness
project_root: /path/to/project
created_at: 2026-04-13T10:30:00Z
updated_at: 2026-04-13T11:00:00Z
status: in_progress
current_step: 3
total_steps: 8
auto_run: true
max_retries: 3
---

## Goal
> Complete the full upgrade of longhaul-harness according to the v2.0 architecture plan

## Next Action
> Read references/delegation-routing.md and refactor delegation routing to a platform-agnostic architecture.
> After completion, update this file's Step 3 status to done and fill in the Result.

## Steps

### Step 1: Analyze current architecture issues ✅ done
- **Task**: Analyze the 4 core problems in the current longhaul-harness
- **Result**: Identified four major issues: OpenClaw coupling, memory storage anomalies, context overflow, and insufficient self-propulsion
- **Artifacts**: None
- **Completed**: 2026-04-13T10:35:00Z

### Step 2: Create v2.0 upgrade plan ✅ done
- **Task**: Based on the problem analysis, design the v2.0 architecture upgrade plan
- **Result**: Completed upgrade design for 4 major modules and created 7 implementation tasks
- **Artifacts**: None
- **Completed**: 2026-04-13T10:40:00Z

### Step 3: Refactor delegation routing 🔄 in_progress
- **Task**: Rewrite delegation-routing.md to a platform-agnostic architecture
- **Assigned to**: subagent-abc123
- **Started at**: 2026-04-13T10:45:00Z
- **Timeout**: 2026-04-13T11:15:00Z

### Step 4: Upgrade memory system ⏳ pending
- **Task**: Rewrite memory-spec.md to use LanceDB embedded vector storage
- **Depends on**: Step 3

### Step 5: Design progress management ⏳ pending
- **Task**: Create process-spec.md
- **Depends on**: None

### Step 6: Design self-propulsion mechanism ⏳ pending
- **Task**: Create self-propulsion-spec.md
- **Depends on**: Step 5

### Step 7: Rewrite SKILL.md ⏳ pending
- **Task**: Integrate all v2.0 changes into SKILL.md
- **Depends on**: Step 3, 4, 5, 6

### Step 8: Integration verification ✅ done
- **Task**: Verify consistency and completeness of all files
- **Result**: Not started
- **Artifacts**: None

## Context Memory
- Decision 1: Delegation mechanism abstracted as a DispatchAdapter interface, implemented by the host platform
- Decision 2: Memory system uses LanceDB embedded vector database, stored in the project directory
- Finding 1: smart-extraction in memory-lancedb-pro requires an LLM API, set as an optional feature

## Error Log
> (empty)
```

### 3.3 Frontmatter Fields

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `run_id` | string | Yes | Unique run identifier |
| `project` | string | Yes | Project name |
| `project_root` | string | Yes | Absolute path to the project root directory |
| `created_at` | ISO 8601 | Yes | Creation timestamp |
| `updated_at` | ISO 8601 | Yes | Last update timestamp |
| `status` | enum | Yes | `pending` \| `in_progress` \| `paused` \| `done` \| `failed` |
| `current_step` | number | Yes | Currently executing step number (1-based) |
| `total_steps` | number | Yes | Total number of steps |
| `auto_run` | boolean | Yes | Whether to advance automatically |
| `max_retries` | number | Yes | Maximum retry count per step |

### 3.4 Step Status Markers

| Marker | Status | Description |
|--------|--------|-------------|
| ✅ done | Completed | Step finished, Result field has been filled in |
| 🔄 in_progress | In progress | Step is currently executing; may have an Assigned to value |
| ⏳ pending | Pending | Waiting for prerequisite dependencies to complete |
| ❌ failed | Failed | Step failed; Error Log contains details |
| 🔒 blocked | Blocked | Waiting for an external condition to be met |

---

## 4. Communication Protocol

### 4.1 Main Agent → Subagent

The main agent passes task context to subagents through files:

```
.longhaul/dispatch/{task-id}/
├── context.md          # Delegation context
├── task.json           # Structured task data
└── constraints.md      # Constraints
```

**context.md contents**:

```markdown
## Task
{Task description of the current step}

## Progress File
Read .longhaul/process/RUN-{run-id}.md for full context

## Progress File Path
{project_root}/.longhaul/process/RUN-{run-id}.md

## Current Step
Step {current_step}

## Requirements
1. Complete only the above task; do not do any additional work
2. After completion, update the status and Result of the corresponding step in the progress file
3. If you encounter an unsolvable issue, mark the step status as blocked and explain the reason
```

### 4.2 Subagent → Main Agent

Subagents return results to the main agent through files:

```
.longhaul/dispatch/{task-id}/
├── result.md           # Execution result summary
├── artifacts.json      # Artifact list
└── status.json         # Status signal
```

**status.json**:

```json
{
  "task_id": "task-3",
  "status": "done",
  "completed_at": "2026-04-13T11:10:00Z",
  "has_error": false,
  "result_summary": "Completed delegation routing refactoring, removed OpenClaw coupling"
}
```

### 4.3 Communication Flow

```
Main Agent                          Subagent
    │                                   │
    ├── Write context.md ──────────────►│
    │   Write status.json               │
    │                                   ├── Read context.md
    │                                   ├── Read progress file
    │                                   │
    │                                   ├── Execute task...
    │                                   │
    │                                   ├── Update progress file
    │   ◄────────────── Write result.md ─┤
    │   ◄────────────── Write status.json┤
    │                                   │
    ├── Read result.md                  │
    ├── Read status.json                │
    ├── Validate result                 │
    └── Update progress file            │
```

**Key constraints**:
- The main agent never passes progress information through the context window
- All progress information is transmitted through files
- The main agent reads only the necessary summary information each time, not the full history

---

## 5. Context Compression Strategy

### 5.1 Keeping Progress Files Compact

Progress files are read frequently and must remain compact:

| Content Type | Storage Location | In Progress File |
|-------------|-----------------|-----------------|
| Step title and status | Progress file | ✅ Required |
| Step result summary | Progress file | ✅ Required (200 chars max) |
| Full execution log | `.longhaul/logs/{run-id}/step-{n}.log` | ❌ Not stored |
| Full output content | `.longhaul/logs/{run-id}/step-{n}-output.txt` | ❌ Not stored |
| Key decisions | Progress file Context Memory | ✅ Required (500 chars/entry max) |
| Error details | `.longhaul/logs/{run-id}/error-{n}.log` | ❌ Summary only |

### 5.2 Summary Rules

The Result summary after a step is completed follows these rules:

1. **200 character limit**: Truncate if exceeded and note "See step-{n}.log for details"
2. **Include key artifacts**: List artifact names and paths
3. **Include key decisions**: If the step produced decisions affecting subsequent steps, they must be recorded

### 5.3 Context Bloat Prevention

```
On each heartbeat tick:
1. Read the progress file
2. Check file size
3. If file > 10KB:
   a. Compress completed step descriptions (keep only title and result summary)
   b. Move detailed content to .longhaul/logs/ archive
   c. Update the progress file
```

---

## 6. Recovery Mechanism

### 6.1 New Session Recovery

When any new session starts, recover using this flow:

```
1. Read .longhaul/process/REGISTRY.json
2. Find active_run
3. Read the corresponding progress file
4. Parse the Next Action field
5. Execute the action described in Next Action
```

**Key point**: A new session requires no context history — it can resume by simply reading the progress file.

### 6.2 Subagent Crash Recovery

```
1. Heartbeat tick detects a step timeout (updated_at exceeds timeout)
2. Read the step's status:
   a. If progress file was updated → subagent may have completed; validate the result
   b. If progress file was not updated → subagent may have crashed; redispatch
3. When redispatching:
   a. Create a new delegation context
   b. Include error information from the previous failure (if any)
   c. retry_count +1
```

### 6.3 Concurrent Run Management

```
Rules:
1. Only one active_run at a time (to avoid resource contention)
2. Users can pause the current run to start a new run
3. A paused run retains its progress file and can be resumed at any time
4. When resuming: update REGISTRY.json's active_run to point to the target run
```

---

## 7. Archival Strategy

### 7.1 Automatic Archival

```
Trigger conditions:
  - run status == "done" or "failed"
  - AND created_at is more than auto_archive_days ago (default 30 days)

Actions:
  1. Move the progress file to .longhaul/process/archive/
  2. Remove the entry from REGISTRY.json's runs
  3. If active_run points to this run, clear active_run
```

### 7.2 Manual Archival

```
Command: Users can manually archive a specific run
  - "Archive run RUN-xxx"
  - Retain a REGISTRY snapshot before archiving
```

### 7.3 Log Cleanup

```
Rules:
  - Logs under .longhaul/logs/{run-id}/ are archived along with the run
  - Archived logs older than 90 days are automatically deleted
  - Always retain the most recent 5 runs' logs (regardless of age)
```

---

## 8. Integration with Other Components

| Component | Interaction Method | Description |
|-----------|-------------------|-------------|
| **SKILL.md main loop** | Read/write progress files | The main loop drives task progression through progress files |
| **Delegation routing** | Read context.md, write result.md | Passes delegation context through the dispatch directory |
| **Self-propulsion engine** | Read progress file's Next Action | Heartbeat tick reads progress file to determine next action |
| **Memory system** | Read/write Context Memory | Context Memory in progress files can be written to long-term memory |
| **Validation scripts** | Read progress file for validation criteria | Validation scripts obtain the current step's validation conditions from the progress file |

---

## 9. Complete Lifecycle

```
User initiates task
    │
    ▼
Create RUN-{id}.md (status=pending)
    │
    ├── Register in REGISTRY.json
    ├── Set active_run
    └── Break down into steps (Steps 1..N)
    │
    ▼
status → in_progress
    │
    ▼
┌──────────────────────────────────────┐
│ Loop: select next pending step       │
│   │                                  │
│   ├── Dispatch to subagent           │
│   │   ├── Write dispatch/{id}/context│
│   │   └── Start subagent             │
│   │                                  │
│   ├── Wait for completion (heartbeat)│
│   │   ├── Read status.json           │
│   │   └── Read result.md             │
│   │                                  │
│   ├── Validate result                │
│   │   ├── Pass → Update progress file│
│   │   └── Fail → Retry or mark failed│
│   │                                  │
│   ├── Update Next Action             │
│   │                                  │
│   └── More pending steps?            │
│       ├── Yes → Continue loop        │
│       └── No → Complete              │
└──────────────────────────────────────┘
    │
    ▼
status → done
    │
    ├── Update REGISTRY.json
    ├── Write to memory (progress_summary)
    └── Output summary
```
