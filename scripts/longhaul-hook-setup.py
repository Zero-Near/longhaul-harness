#!/usr/bin/env python3
"""
Longhaul Hook Setup - 自动配置 Claude Code Hook

为 longhaul-harness 的 CLI 回调闭环自动配置：
1. 部署 longhaul-notify.py 到 ~/.claude/hooks/
2. 在 ~/.claude/settings.json 中追加 Hook 条目（不覆盖已有配置）
3. 验证配置

用法:
    python longhaul-hook-setup.py          # 交互式
    python longhaul-hook-setup.py --auto   # 自动（使用默认值）
    python longhaul-hook-setup.py --check  # 仅检查，不修改
"""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Optional


# ============================================================================
# 路径
# ============================================================================

SCRIPT_DIR = Path(__file__).parent.resolve()
NOTIFY_SCRIPT = SCRIPT_DIR / "longhaul-notify.py"
HOOK_DIR = Path.home() / ".claude" / "hooks"
SETTINGS_FILE = Path.home() / ".claude" / "settings.json"


# ============================================================================
# 工具函数
# ============================================================================

def find_python() -> str:
    """查找 Python 可执行路径"""
    # 当前 Python
    python_path = sys.executable
    if python_path:
        return python_path
    
    # 常见路径
    candidates = [
        r"C:\Python313\python.exe",
        r"C:\Python312\python.exe",
        r"C:\Python311\python.exe",
        "/usr/bin/python3",
        "/usr/local/bin/python3",
    ]
    for c in candidates:
        if os.path.isfile(c):
            return c
    
    # PATH
    return shutil.which("python") or shutil.which("python3") or "python"


def find_hook_target_path() -> str:
    """计算 Hook 脚本的目标路径"""
    target = HOOK_DIR / "longhaul-notify.py"
    return str(target).replace("/", "\\") if sys.platform == "win32" else str(target)


def read_settings() -> dict:
    """读取 Claude Code settings.json"""
    if SETTINGS_FILE.exists():
        with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}


def write_settings(settings: dict):
    """写入 Claude Code settings.json"""
    SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
        json.dump(settings, f, indent=2, ensure_ascii=False)


def has_hook_entry(settings: dict, hook_event: str, command: str) -> bool:
    """检查是否已有指定 Hook 条目"""
    hooks = settings.get("hooks", {}).get(hook_event, [])
    for entry in hooks:
        for hook in entry.get("hooks", []):
            if command in hook.get("command", ""):
                return True
    return False


def add_hook_entry(settings: dict, hook_event: str, command: str):
    """追加 Hook 条目（不覆盖已有）"""
    if "hooks" not in settings:
        settings["hooks"] = {}
    if hook_event not in settings["hooks"]:
        settings["hooks"][hook_event] = []
    
    hook_entry = {
        "hooks": [
            {
                "type": "command",
                "command": command,
                "timeout": 15
            }
        ]
    }
    
    settings["hooks"][hook_event].append(hook_entry)


def verify_openclaw() -> bool:
    """验证 openclaw CLI 可用"""
    try:
        result = subprocess.run(
            ["openclaw", "--version"],
            capture_output=True,
            text=True,
            timeout=5,
            creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
        )
        return result.returncode == 0
    except Exception:
        return False


def verify_hook_script() -> bool:
    """验证 Hook 脚本已部署"""
    target = HOOK_DIR / "longhaul-notify.py"
    return target.exists()


# ============================================================================
# 主流程
# ============================================================================

def check_only():
    """仅检查当前配置状态"""
    print("=== Longhaul Hook 配置检查 ===\n")
    
    # 1. Python
    python = find_python()
    print(f"Python: {python}")
    
    # 2. Hook 脚本
    target = HOOK_DIR / "longhaul-notify.py"
    deployed = target.exists()
    print(f"Hook 脚本: {'✅ 已部署' if deployed else '❌ 未部署'}")
    print(f"  期望路径: {target}")
    
    # 3. settings.json
    settings = read_settings()
    hook_command = f"{find_python()} {find_hook_target_path()}"
    
    for event in ["Stop", "SessionEnd"]:
        has = has_hook_entry(settings, event, "longhaul-notify")
        print(f"Hooks.{event}: {'✅ 已配置' if has else '❌ 未配置'}")
    
    # 4. OpenClaw CLI
    openclaw_ok = verify_openclaw()
    print(f"OpenClaw CLI: {'✅ 可用' if openclaw_ok else '❌ 不可用'}")
    
    # 5. 总结
    all_ok = deployed and has_hook_entry(settings, "Stop", "longhaul-notify") and openclaw_ok
    print(f"\n整体状态: {'✅ 就绪' if all_ok else '⚠️ 需要配置'}")
    
    return 0 if all_ok else 1


def setup(auto=False):
    """执行自动配置"""
    print("=== Longhaul Hook 自动配置 ===\n")
    
    # Step 1: 部署 Hook 脚本
    print("Step 1: 部署 Hook 脚本...")
    target = HOOK_DIR / "longhaul-notify.py"
    
    if not NOTIFY_SCRIPT.exists():
        print(f"❌ 源脚本不存在: {NOTIFY_SCRIPT}")
        return 1
    
    HOOK_DIR.mkdir(parents=True, exist_ok=True)
    shutil.copy2(NOTIFY_SCRIPT, target)
    print(f"✅ 已部署: {target}")
    
    # Step 2: 配置 settings.json
    print("\nStep 2: 配置 Claude Code Hooks...")
    settings = read_settings()
    python = find_python()
    hook_target = find_hook_target_path()
    hook_command = f"{python} {hook_target}"
    
    modified = False
    for event in ["Stop", "SessionEnd"]:
        if has_hook_entry(settings, event, "longhaul-notify"):
            print(f"  Hooks.{event}: 已存在，跳过")
        else:
            add_hook_entry(settings, event, hook_command)
            print(f"  Hooks.{event}: 已追加")
            modified = True
    
    if modified:
        write_settings(settings)
        print(f"✅ 已更新: {SETTINGS_FILE}")
    else:
        print("  无需修改 settings.json")
    
    # Step 3: 验证
    print("\nStep 3: 验证配置...")
    
    openclaw_ok = verify_openclaw()
    print(f"  OpenClaw CLI: {'✅' if openclaw_ok else '❌'}")
    
    script_ok = verify_hook_script()
    print(f"  Hook 脚本: {'✅' if script_ok else '❌'}")
    
    hook_ok = has_hook_entry(settings, "Stop", "longhaul-notify")
    print(f"  Hook 配置: {'✅' if hook_ok else '❌'}")
    
    # 总结
    all_ok = openclaw_ok and script_ok and hook_ok
    print(f"\n{'✅ 配置完成！CLI 回调闭环已就绪。' if all_ok else '⚠️ 配置完成但有警告，请检查上述项目。'}")
    
    if not openclaw_ok:
        print("  提示: 确保 openclaw CLI 在 PATH 中")
    
    return 0 if all_ok else 1


def main():
    args = sys.argv[1:]
    
    if "--check" in args:
        return check_only()
    elif "--auto" in args:
        return setup(auto=True)
    else:
        print("Longhaul Hook Setup\n")
        print("用法:")
        print("  python longhaul-hook-setup.py --auto   # 自动配置")
        print("  python longhaul-hook-setup.py --check  # 仅检查")
        return 0


if __name__ == "__main__":
    sys.exit(main())
