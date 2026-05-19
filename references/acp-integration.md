# ACP Integration & Delegation Spec

> **Document Version**: v1.1
> **Scope**: ACP protocol reference for the OpenClaw platform (platform extension, not core Skill)
> **Dependency**: delegation-routing.md (v3 generic delegation routing)
> **Last Updated**: 2026-04-13
> **Note**: This document is an OpenClaw platform extension reference. The Skill core delegation routing has been abstracted into the DispatchAdapter interface (see delegation-routing.md v3). ACP is just one adapter implementation for OpenClaw.


## 1. Overview

This document defines the integration specification for ACP (Agent Client Protocol) on the OpenClaw platform. ACP is OpenClaw's bridging protocol for connecting to external coding harnesses, serving as an **optional adapter extension** for longhaul-harness on OpenClaw.

The delegation routing uses a **dual-channel design**:

```
┌──────────────────────────────────────────────────────┐
│              Delegation Routing Layer                  │
│                                                      │
│   Preferred channel: ACP → Claude Code                │
│   ├─ Full context isolation                           │
│   ├─ Thread-bound sessions                            │
│   ├─ Session resume                                   │
│   └─ Stronger coding capabilities                     │
│                                                      │
│   Fallback channel: Subagent                          │
│   ├─ OpenClaw native mechanism                        │
│   ├─ No external plugin dependency                    │
│   └─ Used when ACP is unavailable                     │
└──────────────────────────────────────────────────────┘
```

**Channel selection priority**: ACP available + complex coding task > ACP available + lightweight task (may use Subagent) > ACP unavailable → Subagent.


## 2. ACP Preferred Channel

### 2.1 ACP Core Features

ACP (Agent Client Protocol) is OpenClaw's bridging protocol for connecting to external coding harnesses (such as Claude Code, Codex, Gemini CLI). In long-running task scenarios, ACP provides the following key advantages:

| Feature | Description | Value for Long-Running Tasks |
|---------|-------------|------------------------------|
| **Full context isolation** | ACP sessions are completely independent runtimes from the OpenClaw main session; no history debt accumulates | The control session stays lightweight, unaffected by subtask execution history |
| **Thread-bound sessions** | ACP sessions can be bound to specific chat threads; subsequent messages are automatically routed to the same session | Provides a stable interactive channel for long tasks, supporting multi-turn follow-ups and context continuation |
| **Session resume** | Supports resuming an existing ACP session via session ID instead of creating a new one each time | Seamless recovery after interruption, avoiding repeated initialization overhead |
| **Stronger coding capabilities** | Tools like Claude Code are specifically designed for complex coding tasks | Code understanding, refactoring, and debugging capabilities far exceed general-purpose agents |

### 2.2 ACP Availability Detection

Before each delegation, ACP availability must be checked:

```
Detection flow:
1. Check if acpx plugin is installed
   - Command: /acp list or equivalent API call
   - Expected: returns list of available ACP harnesses

2. Check if target harness (e.g. Claude Code) is reachable
   - Command: /acp status claude
   - Expected: returns active/connected status

3. Network connectivity verification
   - Confirm the communication link between OpenClaw and ACP Harness is healthy

Detection result:
- Passed → use ACP channel
- Failed → log failure reason, fall back to Subagent channel
```

**Detection logic pseudocode**:

```python
def detect_acp_availability():
    """ACP availability detection"""
    try:
        # Step 1: Check plugin
        plugins = acp_list_plugins()
        if "acpx" not in plugins:
            log("ACP plugin not installed")
            return ACPStatus.UNAVAILABLE

        # Step 2: Check harness
        harness_status = acp_check_harness("claude")
        if harness_status != "active":
            log(f"ACP harness status: {harness_status}")
            return ACPStatus.UNAVAILABLE

        # Step 3: Network connectivity
        if not acp_ping():
            log("ACP network unreachable")
            return ACPStatus.DEGRADED

        return ACPStatus.AVAILABLE

    except Exception as e:
        log(f"ACP detection error: {e}")
        return ACPStatus.UNAVAILABLE
```

### 2.3 ACP Session Management

#### 2.3.1 Create New Session (Spawn)

```
Command: /acp spawn claude

Parameters:
  - model: claude-sonnet-4-20250514 (recommended, balances performance and cost)
  - cwd: {project_root}  (ensures Harness executes in correct working directory)
  - isolated: true  (ensures context isolation)

Returns:
  - session_id: unique session identifier
  - status: created | ready

Record:
  - Write session_id to the assigned_session field of the corresponding task in task-manifest.json
```

#### 2.3.2 Bind Thread (Thread Binding)

```
Command: /acp bind --session {session_id} --thread {thread_id}

Description:
  - Binds the ACP session to a specific OpenClaw chat thread
  - After binding, subsequent messages in that thread are automatically routed to the same ACP session
  - Suitable for complex tasks requiring multi-turn interaction

Scenarios:
  - Need to ask follow-up clarification during task execution
  - Need to verify intermediate results step by step
  - Context continuation after session resume
```

#### 2.3.3 Resume Session (Session Resume)

```
Command: /acp resume --session {session_id}

Trigger conditions:
  - Heartbeat recovery detects a task still has an active assigned_session
  - Re-check after task timeout
  - Resume incomplete tasks after OpenClaw controller restart

Description:
  - Resume an existing session via session_id instead of creating a new one
  - Avoids repeated initialization overhead
  - Preserves previous interaction context

Resume failure handling:
  - If session has expired or is unrecoverable, create a new session
  - Update the assigned_session field in task-manifest.json
```


## 3. Subagent Fallback Channel

### 3.1 Fallback Trigger Conditions

Fall back from ACP channel to Subagent channel when any of the following conditions are met:

| Condition | Detection Method | Severity |
|-----------|-----------------|----------|
| acpx plugin not installed | `/acp list` returns nothing or errors | Hard fallback |
| Target harness unreachable | `/acp status claude` returns non-active status | Hard fallback |
| Network connection interrupted | ACP ping timeout | Hard fallback |
| ACP session creation failed | spawn command returns error | Soft fallback (can retry ACP) |
| ACP session repeated errors | Same task fails via ACP 2+ times | Soft fallback |

**Fallback decision rules**:

```
Hard fallback:
  - Switch directly to Subagent channel
  - Record fallback reason in project memory (known issue category)
  - Use Subagent by default for subsequent tasks until ACP availability recovers

Soft fallback:
  - First failure: retry ACP once (create new session)
  - Second failure: fall back to Subagent
  - Retry ACP for the next task (no permanent fallback)
```

### 3.2 Subagent Spawn Specification

```
Command: /subagents spawn

Parameters:
  - name: longhaul-task-{task.id}
  - prompt: (see Section 5 delegation prompt template)
  - isolated: true  (ensures execution isolation)
  - timeout: dynamically configured based on task complexity
    - Simple task (single file modification): 10 minutes
    - Medium task (multi-file modification): 30 minutes
    - Complex task (architecture-level change): 60 minutes

Behavior constraints:
  - Subagent only executes the single delegated task
  - Automatically destroyed after completion, no context retained
  - Results are communicated via task-manifest.json status changes and Git commits
```

**Differences between Subagent and ACP**:

| Dimension | ACP (Claude Code) | Subagent |
|-----------|-------------------|----------|
| Coding capability | Strong (purpose-built for coding) | Medium (general-purpose) |
| Context isolation | Full isolation (independent runtime) | Process-level isolation |
| Session resume | Supported (session ID) | Not supported |
| Thread binding | Supported | Not supported |
| Dependencies | Requires acpx plugin installation | No additional dependencies |
| Use cases | Complex coding, multi-turn interaction | Lightweight tasks, fallback alternative |


## 4. Delegation Flow

### 4.1 Pre-Delegation Preparation

Before delegating a task, the controller agent must complete the following preparation:

#### Step 1: Update Task Status

```json
// Update to the target task in task-manifest.json
{
  "id": "task-3",
  "status": "in_progress",           // Updated from pending to in_progress
  "assigned_session": null,           // Will be populated with session_id after spawn
  "started_at": "2026-04-10T14:30:00Z"  // Record start time (new field)
}
```

**Status update rules**:
- Only delegate tasks with `status == "pending"` and satisfied dependencies
- Verify task-manifest.json integrity before updating (no JSON parse errors)
- Commit to Git immediately after updating to ensure state changes are traceable

#### Step 2: Build Execution Context

The execution context is a condensed information package delegated to the Harness, containing all necessary information for task execution:

```
Execution context build checklist:
┌─────────────────────────────────────────────────────┐
│ 1. Git status snapshot                               │
│    - Command: rtk git log --oneline -10              │
│    - Purpose: understand recent change history        │
│                                                      │
│ 2. Project memory retrieval                          │
│    - Scope: last 30 days of memories under project_id│
│    - Categories: tech decisions (high priority),     │
│      known issues (high priority)                    │
│    - Quantity: up to 5 most relevant memories        │
│                                                      │
│ 3. Task description                                  │
│    - Source: desc field in task-manifest.json         │
│    - Supplement: relevant context from global_context │
│                                                      │
│ 4. Validation criteria                               │
│    - Source: validation field in task definition      │
│    - Default: L1-L4 validation (see recovery-protocol.md) │
└─────────────────────────────────────────────────────┘
```

### 4.2 Delegation Prompt Template

Below is the standard prompt template for delegating to an external Harness. All variables in curly braces `{}` are dynamically populated by the controller agent before delegation:

```markdown
## Task
{task.description}

## Context
- Project root: {project_root}
- Project tech stack: {global_context.tech_stack}
- Task manifest file: task-manifest.json (read to understand current progress)
- Current task ID: {task.id}

### Recent Changes
{rtk_git_log_output}

### Related Memories
{retrieved_memories_from_lancedb}

## Requirements
1. Complete only the above task — do not do any extra work
2. After completion, run validation (tests/build) to ensure no regressions
3. Submit a Git commit with message format: "feat(task-{task.id}): {brief description}"
4. Update the task status in task-manifest.json to done, and fill in result_summary
5. If you encounter an unsolvable problem, update the task status to blocked, and explain the reason in result_summary

## Validation Criteria
{validation_criteria}
```

**Template variable reference**:

| Variable | Source | Population Method |
|----------|--------|-------------------|
| `{task.description}` | task-manifest.json → tasks[].desc | Direct read |
| `{project_root}` | Runtime environment | Auto-detected |
| `{global_context.tech_stack}` | task-manifest.json → global_context.tech_stack | Direct read |
| `{task.id}` | task-manifest.json → tasks[].id | Direct read |
| `{rtk_git_log_output}` | `rtk git log --oneline -10` | Command output |
| `{retrieved_memories_from_lancedb}` | LanceDB memory retrieval | Query by project_id |
| `{validation_criteria}` | Task definition or default validation layers | Direct read or use defaults |

**Context distillation rules**:
- Git log output must be filtered through RTK (`rtk git log --oneline -10`)
- Memory retrieval results are limited to 5 entries to avoid context bloat
- If retrieved memories are irrelevant to the current task, omit that section

### 4.3 Post-Delegation Processing

After delegation completes (whether success or failure), the controller agent must perform the following post-processing steps:

#### Step 1: Check Manifest Update

```
Check items:
1. Read task-manifest.json
2. Verify whether the current task's status has been updated by the Harness
   - Success: status == "done", result_summary is non-empty
   - Failure: status == "blocked", result_summary contains reason description
   - Anomaly: status is still "in_progress" (Harness did not complete normally)

Anomaly handling:
- If status is still "in_progress", treat as delegation timeout
- Record timeout event in project memory
```

#### Step 2: Result Validation

```
Validation layers (executed in order, stop on failure):

L1 - Task completion signal:
  - Check if task status in task-manifest.json is done
  - Failed → enter retry flow

L2 - Git commit:
  - Execute rtk git log -1 --oneline
  - Verify a commit starting with "feat(task-{task.id})" exists
  - Failed → prompt Harness to make the commit

L3 - Build validation:
  - Execute project build command (npm run build / cargo build, etc.)
  - Failed → trigger self-repair flow (see recovery-protocol.md)

L4 - Test validation:
  - Execute project test command (npm test / pytest / cargo test, etc.)
  - Failed → trigger self-repair flow (see recovery-protocol.md)
```

#### Step 3: Failure Retry & Fallback

```
Failure handling decision tree:

Delegation failure
├── ACP channel failure
│   ├── First failure
│   │   ├── Network error → wait 30 seconds then retry ACP
│   │   ├── Session timeout → create new ACP session and retry
│   │   └── Other error → fall back to Subagent
│   ├── Second failure
│   │   └── Fall back to Subagent, record in project memory
│   └── Subagent also fails
│       ├── retry_count < max_retries
│       │   └── Rollback (git reset), retry_count++, set status to pending
│       └── retry_count >= max_retries
│           └── Mark as failed, notify user
│
├── Validation failure
│   ├── L1/L2 failure → retry delegation directly (attach failure reason)
│   ├── L3/L4 failure → trigger self-repair flow (see recovery-protocol.md)
│   └── L5 failure → record deviation in project memory, notify user
│
└── Delegation timeout
    ├── Task still in progress → extend wait, check again in next heartbeat cycle
    └── Task unresponsive → treat as failure, enter retry flow

Retry limits:
  - max_retries: 3 (default)
  - After exceeding limit, mark as failed and notify user
  - Rollback strategy: git reset --hard HEAD~1 (see recovery-protocol.md)
```

#### Step 4: Memory Update

```
After delegation success:
1. Write progress summary to project memory
   - Content: task completion status, key outputs
   - Category: progress_summary
   - project_id: current project ID

2. If new technical decisions or known issues were discovered during execution
   - Write to the corresponding memory category
   - Deduplication: overwrite updates for same topic

After delegation failure:
1. Write known issue to project memory
   - Content: failure reason, error summary
   - Category: known_issue
   - Priority: high
```


## 5. Heartbeat Configuration Strategy

Heartbeat-driven execution is the core mechanism for longhaul-harness to achieve sustainable operation. Heartbeat intervals should be dynamically adjusted based on current task status, balancing liveness and resource efficiency.

### 5.1 Heartbeat Interval Strategy

| Scenario | Heartbeat Interval | Description |
|----------|-------------------|-------------|
| Active task in progress | **5-10 minutes** | High-frequency checks to ensure tasks keep progressing and detect anomalies promptly |
| Waiting for external result (e.g. PR merge, manual approval) | **30 minutes** | Reduced frequency to avoid ineffective polling |
| All tasks completed | **1 hour** | Minimum frequency, status patrol only, waiting for new tasks |
| Night/weekend (power save mode) | **2-4 hours** | Only handle low-priority patrols and memory maintenance |

**Interval selection logic**:

```
function calculateHeartbeatInterval():
    tasks = read_task_manifest()

    # Active task check
    in_progress_count = count(tasks, status == "in_progress")
    pending_count = count(tasks, status == "pending")

    if in_progress_count > 0:
        # Task in progress, high-frequency check
        if is_active_hours():  # 08:00 - 22:00
            return 5 * 60   # 5 minutes
        else:
            return 10 * 60  # 10 minutes (longer during off-peak hours)

    if pending_count > 0:
        # Pending tasks but no active ones, need scheduling
        return 10 * 60      # 10 minutes

    if has_blocked_tasks():
        # Blocked tasks exist, waiting for external
        return 30 * 60      # 30 minutes

    if all_done():
        # All completed
        if is_night_hours():  # 22:00 - 08:00
            return 4 * 3600  # 4 hours
        else:
            return 1 * 3600  # 1 hour

    return 10 * 60  # Default 10 minutes
```

### 5.2 isolatedSession + lightContext Configuration

In the OpenClaw heartbeat configuration, use the following settings to ensure each heartbeat runs in a lean, isolated context:

```yaml
# OpenClaw heartbeat configuration example
heartbeat:
  enabled: true
  isolatedSession: true    # Each heartbeat runs in an isolated session
  lightContext: true       # Only inject core startup files

  # Files injected in lightContext mode
  contextFiles:
    - task-manifest.json   # Task status hub (required)
    - SKILL.md             # Skill core instruction set (required)

  # Files NOT injected (read on demand)
  # - references/          # Reference docs (read only when needed)
  # - session-logs/        # Historical session logs
  # - memory-cache/        # Memory cache
```

**Configuration reference**:

| Setting | Value | Purpose |
|---------|-------|---------|
| `isolatedSession` | `true` | Creates a new session for each heartbeat, does not inherit previous heartbeat's context history, prevents history debt accumulation |
| `lightContext` | `true` | Only injects `task-manifest.json` and `SKILL.md`; other information is read on demand |
| `contextFiles` | Custom list | Specifies the set of files to inject in lightContext mode |

**Key value of isolatedSession**:
- Each heartbeat builds context from scratch, ensuring context is always lean
- Prevents LLM context window from being consumed by historical interactions
- Combined with RTK filtering, keeps token consumption per heartbeat cycle within reasonable bounds

### 5.3 Dynamic Heartbeat Adjustment Logic

Heartbeat intervals are not fixed values but dynamically adjusted based on runtime state and external signals:

```
Dynamic adjustment trigger conditions:

1. Task status change
   - New task started (pending → in_progress) → reduce interval to 5 minutes
   - Task completed (in_progress → done) → check if pending tasks remain
   - Task failed (in_progress → failed) → immediately trigger next heartbeat cycle

2. External signals
   - User manual trigger → immediately execute one heartbeat cycle
   - Git remote change detected → reduce interval to 10 minutes
   - ACP session timeout → immediately check and retry

3. Time period switch
   - Entering active hours (08:00) → reduce interval
   - Entering power-save hours (22:00) → increase interval
   - Weekday vs weekend → use power-save intervals on weekends

4. Consecutive failure detection
   - 3 consecutive heartbeats with no progress → increase interval to 30 minutes, reduce wasted effort
   - After recovering from consecutive failures → restore normal interval
```

**Dynamic adjustment implementation**:

```
Adjustment logic at the end of each heartbeat:

1. Calculate target interval for the current scenario (see 5.1 table)
2. Compare with current actual interval
3. Use gradual adjustment (step size no more than 50%) to avoid sudden interval changes
   - Example: current 5 minutes, target 30 minutes
   - Next: 5 * 1.5 = 7.5 minutes
   - Following: 7.5 * 1.5 ≈ 11 minutes
   - Gradually converges to 30 minutes
4. Write the new interval to heartbeat configuration
```

**Emergency heartbeat triggers**:

The following events bypass gradual adjustment and immediately trigger the next heartbeat cycle:
- Task failure (retry_count incremented, requires immediate rescheduling)
- ACP/Subagent session abnormal termination
- User manual intervention (triggered via OpenClaw message)


## 6. Complete Delegation Flow Summary

Below is the end-to-end flow from "select task" to "delegation complete":

```
┌──────────────────────────────────────────────────────────────┐
│                    Complete Delegation Flow                    │
├──────────────────────────────────────────────────────────────┤
│                                                              │
│  1. Read task-manifest.json                                  │
│     └─ Select task with status == "pending" and dependencies │
│        satisfied                                             │
│                                                              │
│  2. Update task status to in_progress                        │
│     └─ Fill in started_at timestamp                          │
│                                                              │
│  3. Build execution context                                  │
│     ├─ rtk git log --oneline -10                             │
│     ├─ Retrieve project memories by project_id (max 5)       │
│     └─ Read task description and validation criteria          │
│                                                              │
│  4. ACP availability detection                               │
│     ├─ Available → /acp spawn claude                         │
│     │        ├─ Success → record session_id                  │
│     │        └─ Failure → fall back to Subagent              │
│     └─ Unavailable → /subagents spawn                        │
│                                                              │
│  5. Send delegation prompt (template in Section 4.2)         │
│                                                              │
│  6. Monitor execution status                                 │
│     ├─ Wait for completion/timeout                           │
│     └─ Check progress within heartbeat interval              │
│                                                              │
│  7. Post-delegation processing                               │
│     ├─ Check task-manifest.json status update                │
│     ├─ Execute L1-L4 validation                              │
│     ├─ Success → update project memory, advance to next task │
│     └─ Failure → retry/fallback/rollback (see Section 4.3)   │
│                                                              │
│  8. Calculate and update next heartbeat interval              │
│                                                              │
└──────────────────────────────────────────────────────────────┘
```
