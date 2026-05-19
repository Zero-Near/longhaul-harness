# Task Delegation Routing Specification (Delegation Routing)

> **Document Version**: v3.0
> **Scope**: Task delegation routing layer of the longhaul-harness Skill
> **Design Principles**: Platform-agnostic, host-autonomous, file-driven
> **Last Updated**: 2026-04-13

---

## 1. Design Principles

### 1.1 Core Changes (v2 -> v3)

The core change in v3 is **platform abstraction of the delegation mechanism**:

| Dimension | v2 (Old) | v3 (New) |
|------|---------|---------|
| Channel Definition | Hardcoded three channels (Native/ACP/CLI) | Abstracted into DispatchAdapter interface |
| Platform Coupling | OpenClaw ACP as core channel | Platform features downgraded to "adapter extensions" |
| Dispatch Method | Skill specifies which channel to use | Host Agent autonomously selects dispatch method |
| Context Passing | Large amounts of context passed via prompt | Context passed via files |
| Core Focus | "Which channel to dispatch through" | "Ensure subagent isolated execution" |

### 1.2 Design Principles

1. **Platform-agnostic**: Skill does not bind to any specific platform, does not hardcode platform commands
2. **Host-autonomous**: Host Agent decides dispatch method on its own, Skill only defines "what to do"
3. **File-driven**: Delegation context is passed via files, not through the LLM context window
4. **Subagent Isolation**: Each task executes in an isolated subagent, protecting the main agent context

---

## 2. DispatchAdapter Interface

### 2.1 Interface Definition

The core of delegation routing is a platform-agnostic adapter interface:

```
DispatchAdapter:
  detect()                              -> Detect available dispatch methods on the current platform
  dispatch(taskId, contextPath)          -> Dispatch task to subagent
  monitor(taskId)                        -> Check task execution status
  recover(taskId, contextPath)           -> Recover interrupted task
  cancel(taskId)                         -> Cancel task
  isAvailable()                          -> Is available (ACP/CLI etc. need configuration check)
  priority()                             -> Priority (lower number = higher priority)
```

### 2.2 Calling Conventions

All adapters must follow these conventions:

| Convention | Description |
|------|------|
| **Input**: contextPath | Path pointing to the `.longhaul/dispatch/{taskId}/` directory |
| **Output**: status.json | Subagent writes status.json upon completion |
| **Communication**: Files | Main agent and subagent communicate only via files |
| **Isolation**: Independent context | Subagent has its own independent context, not shared with main agent |
| **Mandatory Delegation**: non-trivial tasks must be delegated | Main Agent does not execute operations that would generate large amounts of process context |

### 2.3 Adapter Priority

```
Priority detection flow (executed automatically, no user intervention needed):

function detectAndSelect(userSpecifiedTarget = null):
    adapters = []

    # 1. Native subagent (highest priority)
    if hasNativeSubagent():
        adapters.append({ name: "NativeSubagent", priority: 1 })

    # 2. ACP protocol (cross-platform delegation)
    if hasACP():
        adapters.append({ name: "ACP", priority: 2 })

    # 3. CLI invocation (fallback)
    if hasCLI():
        adapters.append({ name: "CLI", priority: 3 })

    # 4. If user specified a delegation target, adjust priority
    if userSpecifiedTarget:
        target = parseTarget(userSpecifiedTarget)  # e.g. "claude-code"
        matched = adapters.find(a => a.name matches target)
        if matched:
            matched.priority = 0  # Elevate to highest priority
        else:
            # Try to reach target via ACP or CLI
            if hasACP(target):
                adapters.prepend({ name: "ACP", target, priority: 0 })
            elif hasCLI(target):
                adapters.prepend({ name: "CLI", target, priority: 0 })

    # 5. Sort by priority, return the first available
    adapters.sort(by: priority)
    return adapters.find(a => a.isAvailable())
```

---

## 3. File-Driven Delegation Protocol

### 3.1 Directory Structure

```
.longhaul/dispatch/
└── {task-id}/
    ├── context.md          # Delegation context (main -> subagent)
    ├── task.json           # Structured task data
    ├── constraints.md      # Constraint conditions
    ├── result.md           # Execution result (subagent -> main)
    └── status.json         # Status signal (subagent -> main)
```

### 3.2 context.md (Delegation Context)

Written by main agent, read by subagent:

```markdown
## Task
{Task description for the current step}

## Project Info
- Project root: {project_root}
- Project name: {project_name}
- Tech stack: {tech_stack}

## Progress File
Path: {project_root}/.longhaul/process/RUN-{run-id}.md
Read this file to understand the full project context and current progress.

## Current Step
Step {current_step} / {total_steps}

## Requirements
1. Only complete the above task, do not do any extra work
2. After completion, update the corresponding step in the progress file:
   - Change status to ✅ done
   - Fill in Result (max 200 characters)
3. Validate: ensure no build/test regressions are introduced
4. Submit Git commit, format: "feat(step-{n}): {brief description}"
5. If you encounter an unsolvable problem:
   - Mark the step status as 🔒 blocked
   - Explain the reason in the Error Log

## Validation Criteria
{validation_criteria}

## Related Memories
{retrieved_memories, max 5 entries}
```

### 3.3 task.json (Structured Data)

```json
{
  "task_id": "step-3",
  "run_id": "RUN-20260413103000-a1b2",
  "description": "Refactor delegation routing into platform-agnostic architecture",
  "project_root": "/path/to/project",
  "process_file": ".longhaul/process/RUN-20260413103000-a1b2.md",
  "step_number": 3,
  "total_steps": 8,
  "timeout_minutes": 30,
  "retry_count": 0,
  "max_retries": 3,
  "validation_criteria": ["File exists", "Content complete"]
}
```

### 3.4 status.json (Status Signal)

Written by subagent, read by main agent:

```json
{
  "task_id": "step-3",
  "status": "done",
  "started_at": "2026-04-13T10:45:00Z",
  "completed_at": "2026-04-13T11:10:00Z",
  "has_error": false,
  "result_summary": "Completed delegation routing refactoring, removed OpenClaw coupling, abstracted into DispatchAdapter interface",
  "commit_hash": "abc1234",
  "files_changed": ["references/delegation-routing.md"]
}
```

### 3.5 Communication Flow

```
Main Agent                              Subagent
    |                                       |
    |-- 1. Create dispatch/{id}/ directory  |
    |-- 2. Write context.md                 |
    |-- 3. Write task.json                  |
    |                                       |
    |-- 4. Call adapter.dispatch() ------>  |
    |                                       |-- 5. Read context.md
    |                                       |-- 6. Read task.json
    |                                       |-- 7. Read progress file
    |                                       |
    |                                       |-- 8. Execute task...
    |                                       |   (independent context)
    |                                       |
    |                                       |-- 9. Update progress file
    |                                       |-- 10. Write result.md
    |   <--------- 11. Write status.json ---|
    |                                       |
    |-- 12. Read status.json                |
    |-- 13. Read result.md                  |
    |-- 14. Validate result                 |
    |-- 15. Update progress file            |
```

**Key Constraints**:
- Steps 1-4: main agent completes in **its own context**
- Steps 5-11: subagent completes in **independent context**
- Steps 12-15: main agent reads file results, **does not depend on conversation history**
- At any time, the main agent's context contains only the current step's information

---

## 4. Reference Adapter Implementations

The following adapter implementations are for reference only; host environments may implement or extend them on their own.

### 4.1 OpenClaw Native Subagent (Preferred)

```yaml
Platform: OpenClaw
Detection: sessions_spawn available
Priority: 1 (highest)
Dispatch:
  sessions_spawn({
    task: "Read {contextPath}/context.md and task.json, execute task",
    mode: "run",
    sandbox: "inherit",
    cleanup: "keep",
    streamTo: "parent"   # push notification, zero latency
  })
Monitoring: Automatic push completion notification (no polling of status.json needed)
Recovery: Not needed (push notification guarantees no loss)
Advantages: Full isolation + push notification + dynamic heartbeat
```

### 4.2 Claude Code Agent Tool (Preferred)

```yaml
Platform: Claude Code
Detection: Agent tool available
Priority: 1 (highest)
Dispatch:
  Agent({
    prompt: "Read {contextPath}/context.md and task.json, execute task. Write status.json after completion",
    description: "{task brief}",
    run_in_background: true
  })
Warning: Critical - Must use Agent tool, do not execute in the main context yourself!
Monitoring: Poll status.json (Agent tool has no push notification)
Recovery: Re-create Agent, pass in the same contextPath
Advantages: Native subagent, context isolation
Limitations: No push notification, no session recovery
```

### 4.3 ACP Protocol (Cross-Platform Delegation)

```yaml
Platform: OpenClaw (delegate to external Agent)
Detection: acp.allowedAgents or acp.defaultAgent configured
Priority: 2 (elevated to 0 when user-specified)
Dispatch:
  sessions_spawn({
    runtime: "acp",
    agentId: "{target_agent_id}",  # e.g. "claude-code"
    task: "Read {contextPath}/context.md, execute task",
    mode: "run",
    cwd: "{project_root}"
  })
Availability detection:
  - Check if acp.allowedAgents in openclaw.json includes the target
  - Check if acp.defaultAgent is configured
  - Do not configure for the user, only detect if available
Monitoring: ACP completion callback + polling status.json (dual guarantee)
Recovery: ACP supports session resume (can recover after interruption)
Advantages: Full isolation + session recovery + output retrieval
```

### 4.4 CLI Invocation + Hook Callback Closed Loop (v3.5)

```yaml
Platform: OpenClaw (delegate to Claude Code via CLI)
Detection: command_exists("claude") or command_exists("codex")
Priority: 3 (elevated to 0 when user-specified)
Prerequisites:
  - Hook configured (longhaul-hook-setup.py --check)
  - If not configured, auto-execute longhaul-hook-setup.py --auto
Dispatch:
  1. Prepare context.md (including status.json write instructions, see §9.4)
  2. Check Hook configuration
     ├── Ready -> continue
     └── Not ready -> auto-configure (§9.5)
  3. Start Claude CLI (background):
     claude -p "Read {contextPath}/context.md, execute task" \
       --permission-mode bypassPermissions
  4. After Claude Code completes:
     ├─ Claude Code writes .longhaul/dispatch/{id}/status.json
     ├─ Claude Code Stop Hook triggers
     ├─ longhaul-notify.py detects status.json
     └─ Send openclaw system event -> Main Agent is woken up
Monitoring:
  Primary: Webhook push (zero latency, Claude Code Hook -> OpenClaw)
  Fallback: Heartbeat tick polls status.json (2-minute interval)
Recovery: Re-execute CLI command
Closed loop: ✅ Complete (status.json + Hook + Webhook + heartbeat fallback)
Detailed protocol: See §9
```

### 4.5 User-Specified Delegation Target

When the user specifies a delegation target (e.g., "delegate code writing to Claude Code"):

```
Decision chain:
  1. Parse target platform -> "claude-code"
  2. Does the current platform have ACP to that target?
     ├── Yes -> ACP Protocol (priority=0)
     └── No -> proceed to 3
  3. Is the target platform CLI available?
     ├── Yes -> CLI invocation (priority=0)
     └── No -> Inform user that target is unavailable, use default delegation method
```

### 4.6 Generic Fallback

```yaml
Platform: Any platform
Detection: Always available
Priority: 99 (last resort)
Dispatch:
  - Limited to simple steps (<3 files, <20 lines of code)
  - Main Agent executes in its own context
  - Must record degradation event in progress file Error Log
Monitoring: Not needed (self-execution)
```

---

## 5. Delegation Flow

### 5.1 Pre-Delegation Preparation

```
Step 1: Update progress file
  - Current step status → 🔄 in_progress
  - Record started_at timestamp

Step 2: Build delegation context
  - Read progress file, extract current step info
  - rtk git log --oneline -10
  - Retrieve project memories (max 5)
  - Assemble context.md and task.json

Step 3: Write to delegation directory
  - Create .longhaul/dispatch/{task-id}/
  - Write context.md, task.json, constraints.md
```

### 5.2 Delegation Execution

```
Step 4: Call adapter
  - adapter.dispatch(taskId, contextPath)
  - Record assigned_to (subagent identifier)
  - Update progress file

Step 5: Start monitoring
  - Heartbeat tick periodically checks status.json
  - Or wait for adapter's completion callback
```

### 5.3 Post-Delegation Processing

```
Step 6: Read results
  - Read status.json → get execution status
  - Read result.md → get detailed results (optional)
  - Read progress file → check if subagent has updated

Step 7: Validate results
  - L1: status == "done" in status.json
  - L2: Step marked ✅ done in progress file
  - L3: Git commit exists (optional)
  - L4: Build passes (optional)
  - L5: Tests pass (optional)

Step 8: Handle results
  Success:
    - Update memory (progress_summary)
    - Advance to next step
    - Update Next Action

  Failure:
    - Read error information
    - Handle by error type (see recovery-protocol.md)
    - Retry or mark as failed

Step 9: Cleanup
  - Delete or archive .longhaul/dispatch/{task-id}/
  - Adjust heartbeat interval
```

---

## 6. Degradation Strategy

### 6.1 Degradation Triggers

```
Degradation trigger conditions:

Hard degradation (immediate adapter switch):
  - Current adapter unavailable (tool does not exist)
  - Adapter creation failed 2 consecutive times
  - Platform environment changed

Soft degradation (switch after retry):
  - Subagent execution timeout → retry once → switch adapter
  - Validation failed and retries exhausted → switch adapter and retry
  - Subagent crashed with no response → switch adapter and retry
```

### 6.2 Degradation Records

```
Degradation events are recorded to project memory:
  category: known_issue
  title: "Adapter degradation: {adapter_name}"
  content: "Reason: {reason}, Time: {timestamp}"
```

---

## 7. Integration with Progress Management

Delegation routing is tightly integrated with progress management (process-spec.md):

```
Delegation Routing ←→ Progress File

Write direction:
  Before delegation → write step assigned_to, started_at
  After delegation → write step Result, status flag
  On failure → write Error Log

Read direction:
  Before delegation → read Goal, Steps, Context Memory
  During monitoring → read current_step, Next Action
  During recovery → read full progress file

File flow:
  Progress File ──(before delegation)──→ context.md ──(subagent execution)──→ status.json ──(after delegation)──→ Progress File
```

---

## 8. Knowledge Delegation Pattern (Research → Memory → Production)

### 8.1 Problem Background

When a research task involves a large amount of material, a single read can generate 200K+ tokens of process context, directly overflowing the main Agent's context window. Solution: split the research task into multiple sub-agents, each responsible for a portion, with results stored in the memory store.

### 8.2 Two-Phase Process

```
┌──────────────────────────────────────────────────────────┐
│ Phase 1: Research                                         │
│                                                            │
│  Main Agent                                                │
│    ├─ Dispatch Sub Agent A → Research API docs             │
│    │   └─ memory_store("API endpoint: /v1/users...",       │
│    │       scope="project:{root}")                         │
│    ├─ Dispatch Sub Agent B → Research database schema      │
│    │   └─ memory_store("Table structure: users(id, name...)",│
│    │       scope="project:{root}")                         │
│    └─ Dispatch Sub Agent C → Research business logic       │
│        └─ memory_store("Business rules: permission check flow...",│
│            scope="project:{root}")                         │
│                                                            │
│  Main Agent context overhead: 3 × status.json ≈ 1K tokens ✅│
│  Memory store: 3 structured findings                       │
├──────────────────────────────────────────────────────────┤
│ Phase 2: Production                                       │
│                                                            │
│  Main Agent                                                │
│    └─ Dispatch Sub Agent D → Write code                    │
│        ├─ memory_recall("API endpoint", scope="project:{root}")
│        ├─ memory_recall("Table structure", scope="project:{root}")
│        ├─ memory_recall("Business rules", scope="project:{root}")
│        └─ Write code based on retrieved results            │
│                                                            │
│  Main Agent context overhead: 1 × status.json ≈ 0.3K tokens ✅│
└──────────────────────────────────────────────────────────┘
```

### 8.3 Research Sub-agent context.md Template

```markdown
## Task
Research {topic}, covering the following aspects:
- {aspect_1}
- {aspect_2}
- {aspect_3}

## Instructions
1. Read relevant files/documents
2. Extract key information
3. Store each key finding in the memory store:
   memory_store(text="Finding content", scope="project:{project_root}", category="tech_decision")
4. After completion, count total N findings stored

## Output
After completion, write to status.json:
{
  "status": "done",
  "result_summary": "Research complete, N findings stored in memory store scope=project:{root}",
  "memory_count": {N}
}
```

### 8.4 Production Sub-agent context.md Template

```markdown
## Task
{Production task description}

## Instructions
1. First retrieve relevant knowledge from the memory store:
   memory_recall(query="{related topic}", scope="project:{project_root}", limit=5)
2. Complete the task based on retrieved knowledge
3. If knowledge is insufficient, describe the missing parts in the task

## Requirements
- Git commit: "feat(step-{n}): {description}"
- Ensure no build/test regressions are introduced
```

### 8.5 Knowledge Delegation Validation

Validation criteria for research steps need to be extended:

| Validation Layer | Content | Pass Condition |
|--------|------|---------|
| L1 | status.json | status == "done" |
| L2 | memory_count | > 0 (at least 1 finding stored) |
| L3 | Memory store searchable | memory_recall can find corresponding content |

---

## 9. CLI Callback Closed Loop (v3.5)

### 9.1 Problem

| Delegation Method | Completion Notification | Result Retrieval |
|----------|---------|----------|
| Native Subagent | ✅ push notification | ✅ Direct read |
| ACP Protocol | ✅ OpenClaw Sub Agent | ✅ Direct read |
| CLI invocation | ❌ Don't know when completed | ❌ Output uncontrollable |

CLI mode is the only delegation method without a closed loop. ACP is preferred when available; but when ACP is unavailable, CLI + Hook + Webhook form a closed loop.

### 9.2 Solution: Hook + Webhook Closed Loop

```
┌──────────────────────────────────────────────────────────────┐
│                 CLI Callback Closed Loop Architecture        │
│                                                              │
│  ┌─────────────┐    1. Dispatch task   ┌─────────────────────┐  │
│  │ OpenClaw    │ ──────────────────→ │ Claude Code (CLI)   │  │
│  │ Main Agent  │                    │                     │  │
│  │             │                    │ Executing task...    │  │
│  │             │                    │                     │  │
│  │             │  2. Write result file│                     │  │
│  │             │ ←────────────────── │ .longhaul/dispatch/  │  │
│  │             │    (status.json)   │   {id}/status.json  │  │
│  │             │                    │                     │  │
│  │             │  3. Hook triggers  │                     │  │
│  │             │ ←────────────────── │ Claude Code Stop    │  │
│  │             │    (SessionEnd)    │ Hook                │  │
│  │             │                    └─────────┬───────────┘  │
│  │             │                              │              │
│  │             │  4. Webhook wake-up           │              │
│  │             │ ←──────────────────────────────┘              │
│  │             │  (openclaw system event)                     │
│  │             │                                              │
│  │  5. Validate results                                       │
│  │  ├─ Read status.json                                      │
│  │  ├─ Check actual output (Git commit / file changes)       │
│  │  ├─ Store to project memory                               │
│  │  └─ Advance to next step                                  │
│  └─────────────┘                                             │
└──────────────────────────────────────────────────────────────┘
```

### 9.3 Three-Layer Guarantee

| Layer | Mechanism | Role |
|------|------|------|
| **Layer 1: Status File** | Claude Code writes status.json | Ensures result persistence, can be polled even if Hook fails |
| **Layer 2: Hook + Webhook** | SessionEnd → openclaw system event | Actively notifies Main Agent, no polling needed |
| **Layer 3: Heartbeat Polling** | Heartbeat tick checks status.json | Fallback when Hook fails |

### 9.4 Claude Code Side: Result File Protocol

**The following operations are mandatory in context.md for Claude Code to execute:**

```markdown
## Required Operations After Completion

1. Update the progress file Step {n} status to ✅ done, fill in Result (max 200 characters)
2. Write status.json (overwrite .longhaul/dispatch/{task-id}/status.json):
   {
     "task_id": "{task-id}",
     "status": "done",
     "started_at": "{start_time}",
     "completed_at": "{completion_time}",
     "has_error": false,
     "result_summary": "{Brief result description}",
     "commit_hash": "{git commit hash}",
     "files_changed": ["{List of changed files}"],
     "memory_stored": {N},
     "memory_scope": "project:{project_root}"
   }
3. If this is a research task, store findings in memory store (memory_store)
4. Git commit: "feat(step-{n}): {description}"
```

**status.json is the core of the entire closed loop**. Claude Code must write this file regardless of whether CLI output is captured.

### 9.5 Claude Code Side: Hook Configuration

**Automatic configuration flow** (executed when longhaul-harness first uses CLI mode):

```
Step 1: Check if ~/.claude/settings.json already has Stop Hook configured
  ├── Configured → Check if it includes the longhaul callback script path
  │   ├── Included → No action needed
  │   └── Not included → Append Hook entry (do not overwrite existing Hooks)
  └── Not configured → Create Hook configuration

Step 2: Deploy callback script
  Path: ~/.claude/hooks/longhaul-notify.py
  Source: longhaul-harness/scripts/longhaul-notify.py

Step 3: Verify configuration
  - Check Python executable path
  - Check openclaw CLI availability
  - Test sending Wake Event
```

**Generated ~/.claude/settings.json Hook configuration:**

```json
{
  "hooks": {
    "Stop": [
      {
        "hooks": [
          {
            "type": "command",
            "command": "C:\\Python313\\python.exe C:\\Users\\{USER}\\.claude\\hooks\\longhaul-notify.py",
            "timeout": 15
          }
        ]
      }
    ],
    "SessionEnd": [
      {
        "hooks": [
          {
            "type": "command",
            "command": "C:\\Python313\\python.exe C:\\Users\\{USER}\\.claude\\hooks\\longhaul-notify.py",
            "timeout": 15
          }
        ]
      }
    ]
  }
}
```

**Note**: **Append** Hook entries during configuration, **do not overwrite** the user's existing Hook configuration.

### 9.6 OpenClaw Side: Wake Event Handling

When the Claude Code Hook triggers the Webhook, the OpenClaw Main Agent receives a system event:

```
[Claude Code CLI] longhaul step completion notification
Task: step-3 (RUN-20260413-xxxx)
Project: /path/to/project
Result file: .longhaul/dispatch/step-3/status.json
```

**Main Agent processing flow:**

```
function handleCLICallback(event):
    # 1. Parse event
    task_id = event.task_id       # e.g. "step-3"
    run_id = event.run_id         # Get from event or REGISTRY
    status_file = event.status_file  # .longhaul/dispatch/{task_id}/status.json

    # 2. Read status.json
    status = read(status_file)

    # 3. Validate result
    validateResult(task_id, status)

    # 4. Check actual output
    subagent = spawn({
        task: "Verify Claude Code actual output: check Git commit, file changes, build status",
        mode: "run",
        sandbox: "inherit"
    })
    After subagent completes → return validation report

    # 5. Store to project memory
    if status.memory_stored > 0:
        # Research task: verify memory store content
        recall_results = memory_recall(
            query=status.result_summary,
            scope=status.memory_scope,
            limit=3
        )
        # Record validation result
        memory_store(
            text="Step {task_id} completed, {status.result_summary}, validation passed",
            scope=status.memory_scope,
            category="progress_summary"
        )
    else:
        # Non-research task: record progress
        memory_store(
            text="Step {task_id} completed, {status.result_summary}",
            scope="project:{project_root}",
            category="progress_summary"
        )

    # 6. Advance to next step
    advanceToNextStep(process)
```

### 9.7 Callback Script: longhaul-notify.py

**Path**: `longhaul-harness/scripts/longhaul-notify.py`

Script responsibilities:
1. Check if `.longhaul/dispatch/*/status.json` exists in the current working directory
2. If yes → read status.json → send OpenClaw Wake Event
3. If no → exit silently (not a longhaul task, do not interfere with other Claude Code Hooks)

```python
# Pseudocode
def main():
    cwd = get_working_directory()  # From stdin or environment variable

    # Find longhaul task
    dispatch_dir = Path(cwd) / ".longhaul" / "dispatch"
    if not dispatch_dir.exists():
        return 0  # Not a longhaul task, exit silently

    # Find the latest status.json
    status_files = list(dispatch_dir.glob("*/status.json"))
    if not status_files:
        return 0

    latest = max(status_files, key=lambda f: f.stat().st_mtime)
    status = json.loads(latest.read_text())

    # Send Wake Event
    message = (
        f"[Claude Code CLI] longhaul step completion notification\n"
        f"Task: {status['task_id']}\n"
        f"Project: {cwd}\n"
        f"Result: {status['result_summary']}\n"
        f"Status file: {latest.relative_to(cwd)}"
    )

    subprocess.run([
        "openclaw", "system", "event",
        "--mode", "now",
        "--text", message
    ], timeout=15)

    return 0
```

### 9.8 Relationship with claude-code-dispatch

| Dimension | claude-code-dispatch | longhaul-harness CLI Callback |
|------|---------------------|---------------------------|
| Positioning | Standalone Claude Code dispatch tool | Part of longhaul task orchestration |
| Result storage | `~/.openclaw/data/claude-code-results/` | In-project `.longhaul/dispatch/` |
| Hook script | `notify-openclaw.py` (general purpose) | `longhaul-notify.py` (longhaul-specific) |
| Notification target | OpenClaw Main Agent | OpenClaw Main Agent → Validate → Advance step |
| Complexity | Higher (output capture, PTY, multiple sources) | Lower (only read status.json + send Webhook) |

**longhaul-notify.py is more concise**:
- No need to capture CLI output (Claude Code writes status.json itself)
- No need to handle multiple output sources (only status.json)
- No need for task-meta.json / latest.json / pending-wake.json
- One script, one responsibility: detect status.json → send Webhook

**Coexistence approach**: Both Hook scripts can coexist in the same Hook event in `~/.claude/settings.json`. `longhaul-notify.py` exits silently when it detects a non-longhaul task, not affecting other scenarios.

### 9.9 CLI Adapter Update

Updated §4.4 CLI adapter configuration:

```yaml
Platform: OpenClaw (delegate to Claude Code via CLI)
Detection: command_exists("claude") or command_exists("codex")
Priority: 3 (elevated to 0 when user-specified)
Dispatch:
  1. Prepare context.md (including status.json write instructions)
  2. Check if Hook configuration is ready
     ├── Ready → continue
     └── Not ready → auto-configure (§9.5)
  3. Start Claude CLI:
     claude -p "Read {contextPath}/context.md, execute task" --permission-mode bypassPermissions
  4. After CLI completes:
     ├── Hook triggered → Webhook → Main Agent is woken up (§9.6)
     └── Hook not triggered → heartbeat polls status.json (fallback)
Monitoring:
  Primary: Webhook push (zero latency)
  Fallback: Heartbeat tick polls status.json (2-minute interval)
Recovery: Re-execute CLI command
Advantage: Complete closed loop, Main Agent can detect completion without polling
```
