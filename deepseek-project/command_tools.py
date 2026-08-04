"""終端指令執行工具：讓 DeepSeek 執行白名單內的指令。

仿 Claude Code 的權限模型：
  1. 白名單允許的指令（如 python、git status、ls、cat）可直接執行。
  2. 白名單外的指令必須經使用者在終端輸入 y/n 確認才執行。
  3. 指令有 20 秒執行上限、輸出截斷，避免失控。

安全設計：
  - 禁止執行含 shell 特殊字元的組合（只允許單一程式 + 純參數）。
  - 禁止明顯危險的指令（rm -rf、sudo、shutdown 等）。
  - 執行前可選擇是否要使用者確認（交由 chat_cli 設定 confirm_mode）。
"""

from __future__ import annotations

import os
import shlex
import subprocess
import sys

# 白名單：這些指令可直接執行（含常見安全參數）。
# 每個元素是「可執行檔名」；模型可自行帶參數，但參數不得含 shell 字元。
ALLOWED_COMMANDS = {
    "python", "python3", "ls", "cat", "pwd", "echo", "grep", "find",
    "git", "pip", "pip3", "head", "tail", "wc", "sed", "awk",
    "date", "whoami", "which", "file", "tree",
}

# 明確禁止的指令（無論如何都不執行）
FORBIDDEN = {
    "rm", "rmdir", "mv", "shutdown", "reboot", "sudo", "su",
    "mkfs", "dd", "curl", "wget", "nc", "bash", "sh", "zsh",
    "kill", "killall", "chmod", "chown", "systemctl",
}

# 指令執行上限（秒）
CMD_TIMEOUT = 20
# 輸出截斷（字元）
OUTPUT_LIMIT = 6000

# 使用者確認開關（由 chat_cli 依 /tools 設定）
CONFIRM_ENABLED = True


def _check_safe(command: str) -> str | None:
    """檢查指令是否安全。回傳錯誤訊息（或 None=安全）。"""
    cmd = command.strip()
    if not cmd:
        return "指令為空。"
    if len(cmd) > 500:
        return "指令過長（>500 字元），已拒絕。"

    # 用 shell 解析確認是「單一程式 + 純參數」，不含 | > & ; $ 等
    try:
        parts = shlex.split(cmd)
    except ValueError as e:
        return f"無法解析指令：{e}"
    if not parts:
        return "指令為空。"
    prog = os.path.basename(parts[0])

    # 參數裡出現 shell 元字元視為危險
    for arg in parts[1:]:
        if any(c in arg for c in "|&;<>$`()"):
            return f"參數含不允許的字元：{arg}"
    # 禁止使用絕對路徑執行（避免繞過白名單，例如 /usr/bin/python）
    if os.sep in parts[0] and parts[0].startswith("/"):
        return f"請使用指令名（如 {prog}），不要用絕對路徑。"

    if prog in FORBIDDEN:
        return f"指令 {prog} 已被禁止執行。"
    if prog not in ALLOWED_COMMANDS:
        return None  # 不在白名單 -> 需要使用者確認（由呼叫端決定）
    return None


def _user_confirm(command: str) -> bool:
    """在終端詢問使用者是否允許執行。"""
    if not CONFIRM_ENABLED:
        return True
    print(f"\n\033[33m⚠️  [權限確認] 是否允許執行？\033[0m\n    $ {command}")
    try:
        ans = input("    輸入 y 允許 / n 拒絕 / a 本次允許並記住: ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        return False
    return ans in ("y", "a")


def run_command(command: str, cwd: str | None = None) -> str:
    """執行終端指令並回傳輸出。白名單外需使用者確認。"""
    cmd = command.strip()
    if not cmd:
        return "指令為空。"

    # 白名單內直接執行；白名單外需確認
    err = _check_safe(cmd)
    if err:
        return f"已拒絕執行：{err}"

    parts = shlex.split(cmd)
    prog = os.path.basename(parts[0])
    if prog in ALLOWED_COMMANDS:
        pass  # 白名單內，無需確認
    else:
        if not _user_confirm(command):
            return "使用者拒絕了此指令。"

    workdir = cwd or os.getcwd()
    try:
        proc = subprocess.run(
            parts,
            capture_output=True,
            text=True,
            timeout=CMD_TIMEOUT,
            cwd=workdir,
        )
    except subprocess.TimeoutExpired:
        return f"指令執行超過 {CMD_TIMEOUT} 秒，已中止。"
    except FileNotFoundError:
        return f"找不到指令：{prog}（可能未安裝）"
    except OSError as e:
        return f"執行失敗：{e}"

    out = proc.stdout or ""
    if proc.stderr:
        out += f"\n[stderr]\n{proc.stderr}"
    if proc.returncode != 0:
        out = f"（exit code {proc.returncode}）\n{out}"
    if len(out) > OUTPUT_LIMIT:
        out = out[:OUTPUT_LIMIT] + f"\n…（輸出較長，已截斷）"
    return out.strip() or "（指令執行完成，無輸出）"


# 工具定義
COMMAND_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "run_command",
            "description": (
                "在終端執行指令（白名單如 python/ls/git/cat 直接執行；其他需使用者確認）。"
                "可用於跑測試、看 git 狀態、執行 Python 腳本等。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "command": {"type": "string", "description": "要執行的完整指令"},
                    "cwd": {"type": "string", "description": "工作目錄，預設專案根目錄"},
                },
            },
            "required": ["command"],
        },
    },
]

COMMAND_TOOL_IMPLS = {"run_command": run_command}
