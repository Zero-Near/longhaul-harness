# Recovery Protocol

> This document defines the validation layers, error classification, rollback strategy, repair delegation, and retry management mechanisms for the longhaul-harness Skill.

---

## 1. Validation Layers (L1 - L5)

After each subtask is completed, the system validates sequentially through the following layers. When a layer fails, subsequent validation stops and the corresponding handling flow is triggered.

### 1.1 L1 - Task Completion Signal

| Item | Description |
|------|-------------|
| **What is validated** | Whether the task status has been updated to `done` |
| **Implementation** | Read `task-manifest.json` and check whether the current task's `status` field is `"done"` |
| **Validation command** | `jq '.tasks[] | select(.id == "{task_id}") | .status' task-manifest.json` |
| **Pass condition** | Return value is `"done"` and `result_summary` field is non-empty |
| **Failure handling** | Mark task as failed and enter the retry flow (see Section 4) |

**L1 failure handling flow**:
1. Check whether `task-manifest.json` exists and is valid
2. If the file is corrupted or unparseable, restore from the latest checkpoint (`.longhaul/checkpoints/`)
3. If the file is valid but status was not updated, determine that delegation execution did not complete; enter retry

### 1.2 L2 - Git Commit Validation

| Item | Description |
|------|-------------|
| **What is validated** | Whether there is a corresponding Git commit |
| **Implementation** | Check recent Git commit history to confirm a commit related to the current task exists |
| **Validation command** | `git log -1 --oneline` |
| **Pass condition** | The latest commit message contains the task ID (e.g. `feat(task-3): ...`) |
| **Failure handling** | Prompt the Agent to make a supplementary commit; if unable, enter rollback flow |

**L2 failure handling flow**:
1. Check `git status` to confirm whether uncommitted changes exist
2. If uncommitted changes exist and the file modifications are reasonable, delegate to the Agent to make a supplementary commit
3. If no changes exist, determine that the task was not actually executed; enter rollback flow
4. If changes exist but are unrelated to the task, enter rollback flow

### 1.3 L3 - Build Validation

| Item | Description |
|------|-------------|
| **What is validated** | Whether the project builds successfully |
| **Implementation** | Execute the project's build command |
| **Validation command** | Depends on tech stack: `npm run build` / `cargo build` / `go build` / `mvn compile`, etc. |
| **Pass condition** | Build command exits with code 0, no compilation errors |
| **Failure handling** | Trigger repair flow (syntax/compilation error type) |

**L3 failure handling flow**:
1. Collect build error output (full log saved via RTK's tee mechanism)
2. Classify the error as "syntax/compilation error"
3. Execute rollback to the last stable state
4. Re-delegate the repair task (with error information attached)

### 1.4 L4 - Test Validation

| Item | Description |
|------|-------------|
| **What is validated** | Whether the test suite passes |
| **Implementation** | Execute the project's test command |
| **Validation command** | Depends on tech stack: `npm test` / `pytest` / `cargo test` / `go test`, etc. |
| **Pass condition** | Test command exits with code 0, all test cases pass |
| **Failure handling** | Trigger repair flow (test failure type) |

**L4 failure handling flow**:
1. Collect the names of failed test cases and error messages
2. Classify the error as "test failure"
3. Do not roll back; directly delegate a repair task (fix only the failed tests, no other changes)

### 1.5 L5 - Functional Acceptance

| Item | Description |
|------|-------------|
| **What is validated** | Whether the new functionality meets expectations |
| **Implementation** | Check against user-defined acceptance criteria |
| **Validation method** | User provides an acceptance criteria list at task definition time; the Agent checks each item |
| **Pass condition** | All acceptance criteria items pass |
| **Failure handling** | Record deviations in the "known issues" memory and notify the user for intervention |

**L5 failure handling flow**:
1. Record acceptance deviations in the project memory's "known issues" category
2. Append the record to `global_context.known_issues` in `task-manifest.json`
3. Notify the user with deviation details
4. Wait for user decision (accept deviation / request fix / cancel task)

### 1.6 Validation Layers Summary

```
L1 Task completion signal ──fail──→ Retry flow
      │pass
      ▼
L2 Git commit validation ──fail──→ Supplementary commit or rollback
      │pass
      ▼
L3 Build validation ──fail──→ Rollback + re-delegate (compilation error)
      │pass
      ▼
L4 Test validation ──fail──→ Delegate repair (fix failed tests only)
      │pass
      ▼
L5 Functional acceptance ──fail──→ Record known issue + notify user
      │pass
      ▼
  Task confirmed complete
```

---

## 2. Error Classification and Handling

### 2.1 Error Type Definitions

| Error Type | Trigger Condition | Severity | Handling Strategy |
|-----------|-------------------|----------|-------------------|
| **Syntax/Compilation error** | L3 build validation fails | Critical | Rollback + re-delegate |
| **Test failure** | L4 test validation fails | Medium | Delegate repair (no rollback) |
| **Logic error / behavior mismatch** | L5 functional acceptance fails | Medium | Record known issue + notify user |

### 2.2 Syntax/Compilation Error Handling

**Applicable scenario**: L3 build validation fails; the compiler reports syntax errors, type errors, linker errors, etc.

**Handling flow**:
1. Collect the complete compilation error output and save it to the `.longhaul/session-logs/` directory
2. Execute a rollback (see Section 3) to restore to the last stable state
3. Attach the error information to the context of the re-delegated task
4. Re-delegate the task using the repair prompt template (see Section 4)

**Key constraints**:
- Must roll back to the last stable commit; never continue modifying in an error state
- Re-delegation must include complete error information to prevent the Agent from repeating mistakes
- Repair scope is limited to files causing the compilation error

### 2.3 Test Failure Handling

**Applicable scenario**: L4 test validation fails; one or more test cases did not pass.

**Handling flow**:
1. Collect failed test case information:
   - Test file path
   - Test function/case name
   - Failure reason and error stack trace
   - Expected vs actual values
2. **Do not roll back**; preserve the current code state
3. Delegate a dedicated repair task to fix only the code causing test failures
4. After repair, re-run L3 + L4 validation

**Key constraints**:
- The repair task may only modify files directly related to the failed tests
- Refactoring code or adding new features during repair is prohibited
- After repair, all existing tests must still pass

### 2.4 Logic Error / Behavior Mismatch Handling

**Applicable scenario**: L5 functional acceptance fails; code compiles and tests pass, but functional behavior does not meet expectations.

**Handling flow**:
1. Record deviation details in project memory:
   ```json
   {
     "type": "known_issue",
     "task_id": "task-3",
     "description": "Functional acceptance deviation description",
     "expected": "Expected behavior",
     "actual": "Actual behavior",
     "severity": "medium",
     "status": "open",
     "reported_at": "2026-04-10T12:00:00Z"
   }
   ```
2. Update `task-manifest.json`:
   - Append the above record to the `global_context.known_issues` array
3. Notify the user:
   - Explain the deviation
   - Provide repair suggestions (if available)
   - Request user decision
4. Wait for user response before proceeding

**Key constraints**:
- Logic errors are not automatically repaired by the system; user intervention is required for decision-making
- Deviation records must be detailed enough for the user to understand and evaluate
- Do not roll back; preserve current state for user review

---

## 3. Rollback Strategy

### 3.1 Rollback Trigger Conditions

| Trigger Scenario | Rollback Method |
|-----------------|-----------------|
| L3 build validation fails (syntax/compilation error) | `git reset --hard HEAD~1` |
| L2 validation fails with no valid changes | `git reset --hard HEAD~1` |
| Delegation execution timeout with no valid output | `git reset --hard HEAD~1` |
| L4 test failure | **No rollback** |
| L5 acceptance failure | **No rollback** |

### 3.2 Rollback Execution Steps

```
Step 1: Save current state snapshot
        → Copy task-manifest.json to .longhaul/checkpoints/
        → Record the current HEAD commit hash

Step 2: Execute Git rollback
        → git reset --hard HEAD~1

Step 3: Update task-manifest.json
        → Set current task status to "pending"
        → Increment retry_count by 1
        → Clear assigned_session and result_summary

Step 4: Evaluate retry conditions
        → If retry_count < max_retries → Prepare for re-delegation
        → If retry_count >= max_retries → Mark as "failed" and notify user

Step 5: Record rollback event
        → Write rollback log to .longhaul/session-logs/
        → Update project memory (record failure reason)
```

### 3.3 Updating task-manifest.json During Rollback

When rolling back, update the following fields for the current task in `task-manifest.json`:

```json
{
  "status": "pending",
  "assigned_session": null,
  "result_summary": null,
  "retry_count": "<original value + 1>",
  "last_error": "<error summary>",
  "last_rollback_at": "<ISO timestamp>"
}
```

### 3.4 Rollback Safety Constraints

1. **Snapshot before rollback**: Ensure recovery to the pre-rollback state is possible in extreme cases
2. **No more than 2 consecutive rollbacks**: If the problem persists after 2 consecutive rollbacks, pause and notify the user
3. **Clean workspace after rollback**: Execute `git clean -fd` to remove untracked files (optional, use with caution)
4. **Protect task-manifest.json**: Immediately restore task-manifest.json to its pre-rollback state (with retry_count update) after rollback, to prevent it from being overwritten by git reset

---

## 4. Repair Task Delegation

### 4.1 Repair Prompt Template

When validation fails and a repair task needs to be delegated, use the following prompt template:

```markdown
## Repair Task

### Original Task
{Description of the original task}

### Error Information
{Complete error output, including file paths, line numbers, error types, error messages}

### Failed Validation Layer
{L3 Build validation / L4 Test validation}

### Context
- Project root: {project_root}
- Related files: {List file paths directly related to the error}
- Recent Git commits: {Output of git log -3 --oneline}

### Repair Requirements
1. **Fix only the above error** — do not make any other changes
2. Do not refactor code, add new features, or modify files unrelated to the error
3. After fixing, ensure the project can build normally and pass all tests
4. Submit a Git commit with message format: "fix(task-{task_id}): {brief fix description}"

### Repair Scope Constraints
- Allowed files: {List only files related to the error}
- Prohibited files: All other files
- Prohibited actions: Refactoring, adding dependencies, modifying config files (unless the error is in the config itself)

### Validation Commands
- Build: {Build command, e.g. npm run build}
- Test: {Test command, e.g. npm test}
```

### 4.2 Repair Scope Constraints

Repair tasks must follow strict scope limitations:

| Rule | Description |
|------|-------------|
| **Minimal change principle** | Modify only the fewest files needed to fix the error; use one line instead of two if possible |
| **No refactoring** | Refactoring, optimizing, or improving code during repair is not allowed |
| **No new features** | Adding new features or dependencies during repair is not allowed |
| **No unrelated file changes** | Only modify files appearing in the error stack trace or directly related files |
| **Preserve test integrity** | All existing tests must still pass after repair (deleting or skipping tests to "fix" is not allowed) |

### 4.3 Repair Task Delegation Flow

```
1. Collect error information
   ↓
2. Analyze the error cause and determine the list of files to modify
   ↓
3. Fill in the repair prompt template
   ↓
4. Delegate the repair task via the host adapter (see delegation-routing.md)
   ↓
5. After repair, re-run L3 + L4 validation
   ↓
6. If validation passes → Task complete, continue with subsequent validation
   If validation fails → retry_count +1, evaluate whether to continue retrying
```

---

## 5. Retry Management

### 5.1 Retry Counter

Each task maintains an independent retry counter:

```json
{
  "id": "task-3",
  "retry_count": 1,
  "max_retries": 3
}
```

**When to increment**:
- L1 validation fails (task status not updated) → `retry_count += 1`
- L3 build validation fails, rollback and re-delegate → `retry_count += 1`
- L4 test validation fails, repair still does not pass → `retry_count += 1`
- Delegation execution timeout → `retry_count += 1`

**When NOT to increment**:
- L2 validation fails but supplementary commit succeeds (no retry needed)
- L5 validation fails (no automatic retry; wait for user decision)
- Rollback operation itself (rollback only restores state, does not count as a retry)

### 5.2 Maximum Retry Configuration

| Setting | Default | Description |
|---------|---------|-------------|
| `max_retries` | 3 | Maximum retry count per individual task |
| `global_max_retries` | 10 | Global maximum retry count across the entire project (cumulative for all tasks) |
| `consecutive_fail_limit` | 2 | Pause and notify user when consecutive failures reach this threshold |

**Configuration method**: Configure at the top level of `task-manifest.json`:

```json
{
  "project": "my-project",
  "retry_config": {
    "max_retries": 3,
    "global_max_retries": 10,
    "consecutive_fail_limit": 2
  },
  "tasks": [...]
}
```

Individual tasks can override the global configuration:

```json
{
  "id": "task-5",
  "max_retries": 5,
  ...
}
```

### 5.3 Handling Retry Exhaustion

When a task's `retry_count >= max_retries`, execute the following flow:

```
Step 1: Mark task as "failed"
        → Update task-manifest.json: status = "failed"

Step 2: Record failure details
        → Record in global_context.known_issues:
          {
            "type": "task_failure",
            "task_id": "task-3",
            "total_retries": 3,
            "last_error": "Error message from the last failure",
            "failed_at": "ISO timestamp"
          }

Step 3: Notify user
        → Output failure report:
          - Task description
          - Retry count and error summary for each retry
          - Commit hash from the last rollback
          - Suggested next actions

Step 4: Pause execution
        → Stop advancing this task automatically
        → Wait for user decision:
          a. User manually fixes and resets status to pending
          b. User adjusts task description and retries
          c. User marks task as blocked, skipping it
          d. User terminates the entire project
```

### 5.4 User Notification Mechanism

**When to notify**:
1. Individual task retry count exhausted (`retry_count >= max_retries`)
2. Global cumulative retry count reached limit (`global_retry_count >= global_max_retries`)
3. Consecutive failure count reached threshold (`consecutive_fails >= consecutive_fail_limit`)

**Notification format**:

```markdown
## [Longhaul Harness] Task Failure Notification

### Failed Task
- **Task ID**: {task_id}
- **Task description**: {task.description}
- **Retry count**: {retry_count} / {max_retries}
- **Last error**: {last_error summary}

### Error History
| Retry # | Validation Layer | Error Type | Error Summary |
|---------|-----------------|------------|---------------|
| 1 | L3 | Compilation error | undefined variable 'x' in main.rs:42 |
| 2 | L3 | Compilation error | type mismatch in parser.rs:15 |
| 3 | L4 | Test failure | test_add_function expected 5, got 4 |

### Current State
- **Last stable commit**: {git log -1 --oneline output}
- **Task manifest path**: task-manifest.json
- **Rollback snapshot**: .longhaul/checkpoints/checkpoint-{task_id}-*.json

### Suggested Actions
1. Review error history to determine if the task description was unclear
2. Manually fix and run: `jq '.tasks[] | select(.id == "{task_id}") | .status = "pending" | .retry_count = 0' task-manifest.json`
3. Or adjust the task description and retry
4. Or skip this task by marking it as "blocked"
```

### 5.5 Retry Interval Strategy

| Retry # | Interval | Description |
|---------|----------|-------------|
| 1st | Immediate | Quick retry; most cases are transient issues |
| 2nd | Wait for next heartbeat cycle | Allow a gap and rebuild context |
| 3rd | Wait for next heartbeat cycle + notify user | Final attempt while alerting the user |

### 5.6 Retry Flow Diagram

```
                  Task validation failed
                      │
                      ▼
              ┌───────────────┐
              │ retry_count++ │
              │               │
              │ Update manifest│
              └───────┬───────┘
                      │
                      ▼
              ┌───────────────┐
              │ retry_count   │
              │ < max_retries?│
              └──┬─────────┬─┘
                 │Yes      │No
                 ▼         ▼
        ┌────────────┐  ┌──────────────┐
        │ Rollback   │  │ Mark failed  │
        │ (if needed)│  │ Notify user  │
        │ Wait gap   │  │ Pause exec   │
        │ Re-delegate│  └──────────────┘
        └────────────┘
```

---

## 6. Integration Notes

### 6.1 Integration with Validation Scripts

The L1-L4 validations defined in this protocol are automated by the `scripts/validate-task.sh` script. The script should:
- Execute validation layer by layer, stopping immediately on failure and returning the failed layer and error information
- Output structured validation results for the main control flow to parse
- L5 functional acceptance is checked manually or via user-provided automation scripts

### 6.2 Integration with Rollback Scripts

The rollback strategy defined in this protocol is executed by the `scripts/rollback.sh` script. The script should:
- Save a snapshot first, then execute git reset
- Restore task-manifest.json state updates after rollback (to prevent being overwritten by reset)
- Output rollback results (success/failure, commit hashes before and after rollback)

### 6.3 Integration with the Memory System

- After each rollback or repair, write the error cause and repair result to the project memory's "known issues" category
- When re-delegating, retrieve related known issues as context for the Agent
- Permanently failed tasks retain their error history as long-term memory to avoid repeating the same mistakes

### 6.4 Integration with Task Delegation Routing

- Repair tasks use the same delegation routing as normal tasks (ACP priority → Subagent fallback)
- Repair task prompts use the repair prompt template defined in this protocol
- Repair task timeouts can be shortened appropriately (repairs are typically faster than new development)
