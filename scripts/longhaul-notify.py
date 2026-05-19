#!/usr/bin/env python3
"""
Longhaul Notify - Claude Code Hook → OpenClaw Webhook

当 Claude Code（CLI 模式）完成 longhaul 任务时：
1. 检测当前工作目录下是否有 .longhaul/dispatch/*/status.json
2. 如果有 → 读取 → 发送 OpenClaw Wake Event
3. 如果没有 → 静默退出（非 longhaul 任务，不干扰其他场景）

作为 Claude Code Hook 自动调用：
  ~/.claude/settings.json hooks.Stop / hooks.SessionEnd

设计原则：
- 最简洁：只做一件事（检测 status.json → 发 Webhook）
- 零侵入：非 longhaul 任务时静默退出，可与 claude-code-dispatch 共存
- 无状态：不维护 task-meta / latest / pending 等额外文件
"""

import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Optional


# ============================================================================
# 配置
# ============================================================================

LOG_FILE = Path.home() / ".openclaw" / "data" / "longhaul-notify.log"
LOCK_FILE = Path.home() / ".openclaw" / "data" / ".longhaul-notify-lock"
LOCK_AGE_LIMIT = 10  # 秒（Stop + SessionEnd 会连续触发，去重）


# ============================================================================
# 工具函数
# ============================================================================

def log(message: str):
    """写入日志（静默，不输出到 stdout 避免 Hook 管道污染）"""
    LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    from datetime import datetime
    timestamp = datetime.now().isoformat()
    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(f"[{timestamp}] {message}\n")


def check_lock() -> bool:
    """去重检查：Stop 和 SessionEnd 会在短时间内连续触发"""
    if LOCK_FILE.exists():
        try:
            age = time.time() - LOCK_FILE.stat().st_mtime
            if age < LOCK_AGE_LIMIT:
                log(f"去重: {age:.1f}s 内已触发，跳过")
                return False
        except Exception:
            pass
    LOCK_FILE.parent.mkdir(parents=True, exist_ok=True)
    LOCK_FILE.touch()
    return True


def read_stdin() -> dict:
    """读取 Claude Code Hook 传入的 stdin JSON"""
    if sys.stdin.isatty():
        return {}
    try:
        data = sys.stdin.read()
        if data.strip():
            return json.loads(data)
    except (json.JSONDecodeError, UnicodeDecodeError):
        pass
    return {}


def find_working_directory(stdin_data: dict) -> Optional[str]:
    """从 stdin 或环境变量获取工作目录"""
    # Claude Code Hook 传入的字段
    cwd = stdin_data.get("cwd") or stdin_data.get("working_directory")
    if cwd:
        return cwd
    # 环境变量
    cwd = os.environ.get("CLAUDE_CODE_CWD") or os.environ.get("PWD")
    if cwd:
        return cwd
    return None


def find_latest_status(cwd: str) -> Optional[Path]:
    """
    在项目目录下查找最新的 .longhaul/dispatch/*/status.json
    
    返回: 最新的 status.json 路径，或 None
    """
    dispatch_dir = Path(cwd) / ".longhaul" / "dispatch"
    if not dispatch_dir.exists():
        return None
    
    status_files = []
    for d in dispatch_dir.iterdir():
        if d.is_dir():
            status_file = d / "status.json"
            if status_file.exists():
                status_files.append(status_file)
    
    if not status_files:
        return None
    
    # 返回最新修改的
    latest = max(status_files, key=lambda f: f.stat().st_mtime)
    return latest


def read_status(status_file: Path) -> Optional[dict]:
    """读取 status.json"""
    try:
        with open(status_file, "r", encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError) as e:
        log(f"读取 status.json 失败: {e}")
        return None


def send_wake_event(task_id: str, cwd: str, status: dict, status_file: Path) -> bool:
    """
    发送 Wake Event 到 OpenClaw
    
    使用 openclaw system event --mode now
    主 Agent 收到后自动读取 status.json 并推进步骤
    """
    # 构建消息
    message = (
        f"[Claude Code CLI] longhaul 步骤完成通知\n"
        f"任务: {task_id}\n"
        f"项目: {cwd}\n"
        f"结果: {status.get('result_summary', 'N/A')}\n"
        f"状态: {status.get('status', 'unknown')}\n"
        f"状态文件: {status_file.relative_to(cwd)}"
    )
    
    cmd = ["openclaw", "system", "event", "--mode", "now", "--text", message]
    
    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=15,
            creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
        )
        if result.returncode == 0:
            log(f"Wake Event 发送成功: {task_id}")
            return True
        else:
            log(f"Wake Event 发送失败 (exit={result.returncode}): {result.stderr}")
            return False
    except subprocess.TimeoutExpired:
        log(f"Wake Event 超时: {task_id}")
        return False
    except FileNotFoundError:
        log("openclaw 命令未找到")
        return False
    except Exception as e:
        log(f"Wake Event 异常: {e}")
        return False


# ============================================================================
# 主函数
# ============================================================================

def main():
    # 1. 去重
    if not check_lock():
        return 0
    
    # 2. 读取 stdin
    stdin_data = read_stdin()
    cwd = find_working_directory(stdin_data)
    
    if not cwd:
        log("无法确定工作目录，退出")
        return 0
    
    log(f"Hook 触发: cwd={cwd}")
    
    # 3. 检查是否是 longhaul 任务
    status_file = find_latest_status(cwd)
    if not status_file:
        log("非 longhaul 任务，静默退出")
        return 0
    
    # 4. 等待文件写入完成（Claude Code 可能还在写）
    time.sleep(1)
    
    # 5. 读取 status.json
    status = read_status(status_file)
    if not status:
        log("status.json 读取失败或为空，退出")
        return 0
    
    task_id = status.get("task_id", status_file.parent.name)
    log(f"发现 longhaul 任务: {task_id}, status={status.get('status')}")
    
    # 6. 只在任务完成时发送通知
    task_status = status.get("status", "")
    if task_status not in ("done", "failed", "blocked"):
        log(f"任务状态未完成 ({task_status})，不发送通知")
        return 0
    
    # 7. 发送 Wake Event
    success = send_wake_event(task_id, cwd, status, status_file)
    
    if success:
        log(f"完成: {task_id}")
    else:
        log(f"通知失败: {task_id}（心跳轮询将作为兜底）")
    
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        log(f"异常: {e}")
        sys.exit(1)
