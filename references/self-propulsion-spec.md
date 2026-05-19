# Self-Propulsion Engine Spec

> **Scope**: Cross-platform autonomous progress mechanism for the longhaul-harness Skill
> **Core Objective**: Ensure tasks continue to advance on any Agent platform

---

## 1. Design Principles

### 1.1 Core Problem

Timer/heartbeat capabilities vary significantly across Agent platforms:

| Platform | Timer Capability | Reliability |
|----------|-----------------|-------------|
| OpenClaw | Native heartbeat + isolatedSession | High |
| Claude Code | CronCreate tool (expires in 7 days) | Medium |
| Cursor/Windsurf | No native timer | Low |
| Generic CLI | System cron | Medium |

Relying on a single platform's heartbeat mechanism would cause task progression to stall on other platforms.

### 1.2 Solution: Three-Layer Self-Propulsion

```
┌──────────────────────────────────────────────────┐
│         Layer 3: User Trigger (Fallback Layer)    │
│    User manually types "continue" / "status"     │
│    to resume tasks                                │
├──────────────────────────────────────────────────┤
│         Layer 2: Platform Heartbeat (Boost Layer) │
│    Automatic timed triggers to reduce manual      │
│    intervention                                   │
│    Claude Code → CronCreate                       │
│    OpenClaw → Native Heartbeat                    │
│    Generic → System crontab                       │
├──────────────────────────────────────────────────┤
│         Layer 1: File-Driven (Core Layer)         │
│    Progress file contains Next Action; any        │
│    session can continue                            │
│    This is the base mechanism shared across       │
│    all platforms                                   │
└──────────────────────────────────────────────────┘
```

**Key design**: Layer 1 is the core, Layer 2 is an optimization, Layer 3 is the fallback. Even without Layer 2, the system can operate normally through Layer 1 + Layer 3.

---

## 2. Layer 1: File-Driven State Machine

### 2.1 Core Mechanism

The `Next Action` field in the progress file (`.longhaul/process/RUN-{id}.md`) is the core of self-propulsion:

```markdown
## Next Action
> Read references/delegation-routing.md and refactor delegation routing to a platform-agnostic architecture.
> After completion, update this file's Step 3 status to done and fill in the Result.
```

**Self-containment requirements**:
- `Next Action` must be a complete, independently executable instruction
- Any new session (regardless of context history) should be able to execute immediately after reading this field
- No dependency on conversation history or in-memory state

### 2.2 Recovery Flow

```
New session starts
    │
    ▼
Read REGISTRY.json
    │
    ├── active_run exists
    │   ├── Read corresponding progress file
    │   ├── Parse Next Action
    │   ├── Parse current_step
    │   └── Execute Next Action
    │
    └── active_run does not exist
        ├── Check for paused runs
        │   └── Found → Ask user whether to resume
        └── None → Wait for new task
```

### 2.3 Next Action Writing Guidelines

```
Format requirements:
1. Start with a verb: Read/Execute/Validate/Write/Refactor...
2. Include clear inputs and expected outputs
3. Include post-completion update actions (update progress file)
4. Limit to 300 characters

Template:
> {Verb} {target object}, {completion condition}.
> After completion, update Step {n} status to done in the progress file and fill in the Result.
> If issues are encountered, mark the step status as blocked and explain the reason.
```

---

## 3. Layer 2: Platform Heartbeat Adaptation

### 3.1 HeartbeatAdapter Interface

Define a platform-agnostic heartbeat adapter interface:

```
HeartbeatAdapter:
  detect()           → Detect available heartbeat mechanism on current platform
  start(interval)    → Start heartbeat; interval in minutes
  stop()             → Stop heartbeat
  adjust(interval)   → Dynamically adjust heartbeat interval
  isRunning()        → Check if heartbeat is active
  getInterval()      → Get current heartbeat interval
```

### 3.2 Platform Implementations

#### Claude Code Implementation

```json
// Using CronCreate tool
CronCreate({
  "cron": "*/5 * * * *",
  "prompt": "Read .longhaul/process/REGISTRY.json, find active_run, read the corresponding progress file, execute Next Action",
  "recurring": true,
  "durable": true
})

// Dynamic adjustment: delete old cron, create new cron
CronDelete({ "id": "{old cron ID}" })
CronCreate({ "cron": "*/{new interval} * * * *", ... })
```

**Notes**:
- CronCreate jobs automatically expire after 7 days
- The cron job ID must be recorded in the progress file for adjustment purposes
- Each heartbeat tick prompt should be as concise as possible

#### OpenClaw Implementation

```yaml
heartbeat:
  enabled: true
  isolatedSession: true
  lightContext: true
  contextFiles:
    - .longhaul/process/REGISTRY.json
    - SKILL.md
  prompt: |
    Read .longhaul/process/REGISTRY.json, find active_run,
    read the corresponding progress file, execute Next Action.
```

#### Generic CLI Implementation

```bash
# Linux/macOS: crontab
(crontab -l 2>/dev/null; echo "*/5 * * * * cd {project_root} && longhaul-continue") | crontab -

# Windows: Task Scheduler
schtasks /create /tn "longhaul-continue" /tr "longhaul-continue --project {project_root}" /sc minute /mo 5
```

#### IDE Extensions (Cursor/Windsurf, etc.)

```
# No native timer capability; use file-watching approach
# Place a trigger file in .longhaul/process/ directory
# IDE extension watches for trigger file changes and executes Next Action

Approach:
1. Configure a file watcher in project settings
2. Watch for modifications to .longhaul/process/RUN-*.md
3. When a file changes, trigger the Agent to read the progress file and execute Next Action
```

### 3.3 Platform Detection Logic

```
function detectPlatform():
    # Detect Claude Code
    if tool_available("CronCreate") and tool_available("Agent"):
        return "claude_code"

    # Detect OpenClaw
    if command_available("/acp") or command_available("/subagents"):
        return "openclaw"

    # Detect IDE environment
    if env_exists("CURSOR_TRACE_ID") or env_exists("WINDSURF_SESSION"):
        return "ide"

    # Generic environment
    return "generic"

function startHeartbeat(platform):
    adapter = adapters[platform]
    adapter.start(interval)
    return adapter
```

---

## 4. Layer 3: User-Triggered Recovery

### 4.1 Supported Commands

| Command | Aliases | Function |
|---------|---------|----------|
| `continue` | `resume` | Resume execution of the active run |
| `status` | `progress` | Display current progress overview |
| `retry N` | | Retry the specified failed step by number |
| `pause` | | Pause the current run |
| `skip N` | | Skip the specified step (mark as done with no Result) |
| `new` | | Pause the current run and start a new run |

### 4.2 Command Processing Flow

```
User types "continue"
    │
    ▼
Read REGISTRY.json
    │
    ├── active_run exists
    │   ├── Read progress file
    │   ├── Check status
    │   │   ├── in_progress → Find current step, continue dispatch
    │   │   ├── paused → Resume as in_progress, continue execution
    │   │   └── done/failed → Show results, ask whether to start a new task
    │   └── Execute Next Action
    │
    └── active_run does not exist
        └── Prompt: "No active task. Please provide a new task description."
```

---

## 5. Heartbeat Tick Logic

### 5.1 Tick Execution Flow

```
function onHeartbeatTick():
    # 1. Read run registry
    registry = read(".longhaul/process/REGISTRY.json")

    # 2. Get active run
    if not registry.active_run:
        return  # No active task, idle

    # 3. Read progress file
    process = read(f".longhaul/process/{registry.active_run}.md")

    # 4. Dispatch based on status
    switch process.status:
        case "done":
            stopHeartbeat()
            notifyUser("Task complete: {process.goal}")
            return

        case "failed":
            stopHeartbeat()
            notifyUser("Task failed: see progress file for details")
            return

        case "in_progress":
            handleInProgress(process)

        case "pending":
            startRun(process)

        case "paused":
            return  # Paused, do nothing

function handleInProgress(process):
    step = process.steps[process.current_step - 1]

    if step.status == "in_progress" and step.assigned_to:
        # Subagent is executing, check status
        result = read(f".longhaul/dispatch/{step.id}/status.json")

        if result and result.status == "done":
            # Subagent completed, validate result
            validateStep(step)
            advanceToNextStep(process)
        elif isTimeout(step):
            # Timeout handling
            handleTimeout(process, step)
        else:
            # Still executing, wait
            return

    elif step.status == "pending":
        # Need to dispatch new task → force delegation, do not execute locally
        dispatchStep(process, step)

    elif step.status == "done":
        # Current step complete, advance to next
        advanceToNextStep(process)

    elif step.status == "failed" or step.status == "blocked":
        # Handle failure or blockage
        handleFailure(process, step)
```

### 5.2 Step Advancement

```
function advanceToNextStep(process):
    next_step = findNextPendingStep(process)

    if next_step:
        # Check if dependencies are satisfied
        if allDependenciesDone(process, next_step):
            process.current_step = next_step.number
            updateNextAction(process, next_step)
            dispatchStep(process, next_step)  # Force delegation
        else:
            # Dependencies not satisfied, wait
            return
    else:
        # All steps complete
        process.status = "done"
        updateProcessFile(process)
        updateRegistry(process.run_id, "done")

function dispatchStep(process, step):
    # §4.3 Auto-detect platform → select adapter → delegate
    adapter = detectAndSelect(step.user_specified_target)

    if adapter:
        # Prepare delegation context
        prepareDispatchContext(process, step)
        # Call adapter to delegate
        adapter.dispatch(step.id, f".longhaul/dispatch/{step.id}/")
        step.status = "in_progress"
        step.assigned_to = adapter.name
        updateProcessFile(process)
    else:
        # All delegation methods unavailable → fallback (simple steps only)
        if isSimpleStep(step):
            executeLocally(step)
        else:
            step.status = "blocked"
            step.error = "No available delegation method; step complexity exceeds main Agent execution capability"
            notifyUser("Step {step.number} cannot be delegated and is too complex; manual intervention required")
```

### 5.3 Timeout Handling

```
function handleTimeout(process, step):
    if step.retry_count < process.max_retries:
        # Retry
        step.retry_count += 1
        step.assigned_to = null
        dispatchStep(process, step)
    else:
        # Retries exhausted, mark as failed
        step.status = "failed"
        process.status = "failed"
        updateProcessFile(process)
        notifyUser("Step {step.number} timed out and retries exhausted")
```

---

## 6. Dynamic Heartbeat Interval

### 6.1 Interval Strategy

| Scenario | Target Interval | Description |
|----------|----------------|-------------|
| Active subagent executing | **2 minutes** | Rapid completion detection |
| Active step awaiting dispatch | **5 minutes** | Normal pacing |
| Pending steps exist but none in progress | **5 minutes** | Need to schedule a new step |
| Waiting for external condition (PR merge, manual approval) | **15 minutes** | Reduce idle polling |
| All steps complete (active hours 08:00-22:00) | **1 hour** | Status patrol only |
| Night/weekend (power-saving mode) | **2-4 hours** | Low-priority patrol |
| No active run | **No heartbeat** | Idle state, no heartbeat overhead |

### 6.2 Dynamic Adjustment Algorithm

```
function calculateNextInterval(current_interval, process):
    # Determine target interval
    if not process or process.status != "in_progress":
        target = 60  # 1 hour patrol
    elif hasActiveSubagent(process):
        target = 2   # 2 minutes
    elif hasPendingSteps(process):
        target = 5   # 5 minutes
    elif isWaitingExternal(process):
        target = 15  # 15 minutes
    elif isNightTime():
        target = 120 # 2 hours
    else:
        target = 60  # 1 hour

    # Gradual adjustment (step size no more than 50%)
    if target > current_interval:
        next_interval = min(target, current_interval * 1.5)
    else:
        next_interval = max(target, current_interval * 0.67)

    return round(next_interval)
```

### 6.3 Immediate Triggers

The following events bypass gradual adjustment and trigger a heartbeat immediately:

| Trigger Event | Action |
|--------------|--------|
| Step fails and retry_count++ | Immediate trigger |
| Subagent terminates abnormally | Immediate trigger |
| User enters a command manually | Immediate trigger |
| New status.json detected in dispatch/ directory | Immediate trigger |

---

## 7. Heartbeat Lifecycle Management

### 7.1 Start Triggers

```
Trigger conditions:
1. New run created with status = in_progress → Start heartbeat
2. User types "continue" to resume a paused run → Start heartbeat
3. Session starts and active_run detected → Start heartbeat
```

### 7.2 Stop Triggers

```
Trigger conditions:
1. Run status changes to done → Stop heartbeat
2. Run status changes to failed → Stop heartbeat
3. Run status changes to paused → Stop heartbeat
4. User manually types "pause" → Stop heartbeat
```

### 7.3 CronCreate 7-Day Limitation

CronCreate jobs in Claude Code automatically expire after 7 days. Mitigation strategy:

```
1. At the end of each heartbeat tick, check the cron job's remaining time
2. If less than 1 day remains, recreate the cron job (renewal)
3. Record the cron job ID and creation time in the progress file
4. If the cron expires without renewal, rely on Layer 3 (user trigger) to recover
```

---

## 8. Complete Flow Diagram

```
┌──────────────────────────────────────────────────────────────────┐
│                     Self-Propulsion Engine                        │
├──────────────────────────────────────────────────────────────────┤
│                                                                  │
│  ┌─────────────────────────────────────────────────────────┐    │
│  │ New session / heartbeat tick / user trigger               │    │
│  └──────────────────────────┬──────────────────────────────┘    │
│                             │                                    │
│                             ▼                                    │
│  ┌─────────────────────────────────────────────────────────┐    │
│  │ Read REGISTRY.json                                        │    │
│  │ └─ active_run exists?                                     │    │
│  │     ├── No → Idle, wait for new task                      │    │
│  │     └── Yes ↓                                             │    │
│  └──────────────────────────┬──────────────────────────────┘    │
│                             │                                    │
│                             ▼                                    │
│  ┌─────────────────────────────────────────────────────────┐    │
│  │ Read progress file                                        │    │
│  │ ├─ Parse status                                           │    │
│  │ ├─ Parse current_step                                     │    │
│  │ └─ Parse Next Action                                      │    │
│  └──────────────────────────┬──────────────────────────────┘    │
│                             │                                    │
│              ┌──────────────┼──────────────┐                     │
│              │              │              │                      │
│              ▼              ▼              ▼                      │
│         status=        status=       status=                     │
│         in_progress    done          failed                      │
│              │              │              │                      │
│              ▼              ▼              ▼                      │
│  ┌──────────────┐  ┌────────────┐  ┌────────────┐               │
│  │ Check current │  │ Stop       │  │ Stop       │               │
│  │ step          │  │ heartbeat  │  │ heartbeat  │               │
│  │ Has subagent? │  │ Notify     │  │ Notify     │               │
│  │ ├─Yes→Check   │  │ user       │  │ user       │               │
│  │ │  result     │  │ Output     │  │ Output     │               │
│  │ └─No→Dispatch │  │ summary    │  │ error      │               │
│  └──────┬───────┘  └────────────┘  └────────────┘               │
│         │                                                        │
│         ▼                                                        │
│  ┌──────────────────────────────────────────────────────────┐   │
│  │ Dispatch step to subagent                                 │   │
│  │ ├─ Write dispatch/{id}/context.md                          │   │
│  │ ├─ Start subagent                                          │   │
│  │ └─ Update progress file (step → in_progress)               │   │
│  └──────────────────────────┬───────────────────────────────┘   │
│                             │                                    │
│                             ▼                                    │
│  ┌──────────────────────────────────────────────────────────┐   │
│  │ Wait for completion (heartbeat monitoring)                 │   │
│  │ ├─ Next tick checks dispatch/{id}/status.json              │   │
│  │ ├─ Complete → Validate → Advance to next step              │   │
│  │ └─ Timeout → Retry or mark failed                          │   │
│  └──────────────────────────┬───────────────────────────────┘   │
│                             │                                    │
│                             ▼                                    │
│  ┌──────────────────────────────────────────────────────────┐   │
│  │ Advance to next step                                      │   │
│  │ ├─ Pending steps remain → Dispatch next step               │   │
│  │ ├─ All complete → Mark done → Stop heartbeat               │   │
│  │ └─ Adjust heartbeat interval                               │   │
│  └──────────────────────────────────────────────────────────┘   │
│                                                                  │
└──────────────────────────────────────────────────────────────────┘
```

---

## 9. Integration with Other Components

| Component | Interaction Method | Description |
|-----------|-------------------|-------------|
| **Progress management (process-spec)** | Read/write progress files | Heartbeat tick reads progress files to drive the state machine |
| **Delegation routing** | Trigger dispatch, monitor results | Heartbeat tick triggers task dispatch and result checking |
| **Memory system** | Execute decay during heartbeat patrol | First heartbeat of the day executes memory decay calculation |
| **SKILL.md main loop** | Heartbeat is the main loop driver | Heartbeat tick = one iteration of the main loop |
| **Validation scripts** | Trigger validation after step completion | Heartbeat tick calls validation when detecting step completion |
