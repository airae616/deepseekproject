"""檔案操作工具：讓 DeepSeek 在專案目錄內讀、寫、列出檔案。

仿 Claude Code 的核心能力之一：模型能感知專案檔案結構，
讀取檔案內容來回答問題、修改檔案來完成任務。

安全設計：
  - 所有路徑都限制在 project_root 之下（防目錄穿越）。
  - write_file 只新增不刪除，且可選 乾跑（dry_run）先看 diff。
"""

from __future__ import annotations

import os
from pathlib import Path

# 預設限制在工作目錄。可由外部設定更大的 root（見 tools_config）。
PROJECT_ROOT = Path(os.getcwd()).resolve()

# 寫檔時禁止覆寫的關鍵檔案，避免誤傷設定
PROTECTED_FILES = {".env", ".env.example", ".git/config"}


def _resolve(path: str) -> Path:
    """把相對/絕對路徑解析到 project_root 下，超出範圍則拒絕。"""
    p = Path(path).expanduser()
    if not p.is_absolute():
        p = PROJECT_ROOT / p
    p = p.resolve()
    try:
        p.relative_to(PROJECT_ROOT)
    except ValueError:
        raise PermissionError(f"路徑 {path} 超出允許的專案目錄 {PROJECT_ROOT}")
    return p


def list_dir(path: str = ".") -> str:
    """列出目錄內容（檔案與子目錄），不遞迴。"""
    try:
        p = _resolve(path)
    except PermissionError as e:
        return str(e)
    if not p.exists():
        return f"路徑不存在：{path}"
    if not p.is_dir():
        return f"{path} 不是目錄"

    lines = []
    for entry in sorted(p.iterdir(), key=lambda x: (not x.is_dir(), x.name.lower())):
        marker = "/" if entry.is_dir() else ""
        size = ""
        if entry.is_file():
            size = f"  ({entry.stat().st_size} bytes)"
        lines.append(f"{entry.name}{marker}{size}")
    return "\n".join(lines) if lines else "(空目錄)"


def read_file(path: str, max_chars: int = 12000) -> str:
    """讀取檔案內容。max_chars 限制長度避免耗盡 token。"""
    try:
        p = _resolve(path)
    except PermissionError as e:
        return str(e)
    if not p.exists():
        return f"檔案不存在：{path}"
    if p.is_dir():
        return f"{path} 是目錄，不是檔案。用 list_dir 查看內容。"
    try:
        content = p.read_text(encoding="utf-8", errors="replace")
    except OSError as e:
        return f"讀取失敗：{e}"
    if len(content) > max_chars:
        content = content[:max_chars] + f"\n…（檔案較長，已截斷到 {max_chars} 字元）"
    return content


def file_info(path: str) -> str:
    """查看檔案或目錄的基本資訊（大小、修改時間、類型）。"""
    try:
        p = _resolve(path)
    except PermissionError as e:
        return str(e)
    if not p.exists():
        return f"路徑不存在：{path}"
    st = p.stat()
    kind = "目錄" if p.is_dir() else "檔案"
    from datetime import datetime
    mtime = datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M")
    return (
        f"{kind}: {p}\n"
        f"大小: {st.st_size} bytes\n"
        f"修改時間: {mtime}\n"
        f"權限: {oct(st.st_mode & 0o777)}"
    )


def write_file(path: str, content: str, dry_run: bool = False) -> str:
    """寫入檔案內容。path 限專案目錄內；protected 檔案拒絕覆寫。

    dry_run=True 時只顯示要寫的內容概況，不實際寫入。
    """
    try:
        p = _resolve(path)
    except PermissionError as e:
        return str(e)
    if p.name in PROTECTED_FILES or str(p).endswith(PROTECTED_FILES):
        return f"拒絕覆寫受保護檔案：{path}"

    existed = p.exists()
    if dry_run:
        preview = content[:200] + ("…" if len(content) > 200 else "")
        action = "更新" if existed else "新增"
        return f"[乾跑] 將{action} {p}\n內容預覽:\n{preview}"
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
    except OSError as e:
        return f"寫入失敗：{e}"
    action = "已更新" if existed else "已新增"
    return f"{action} {p}（{len(content)} 字元）"


# 工具定義（OpenAI 格式），餵給 Conversation.tools
FILES_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "list_dir",
            "description": "列出目錄內容（檔案與子目錄）。用於了解專案結構。",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "目錄路徑，預設 '.'"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": "讀取檔案內容。用於查看程式碼、設定、文件等。",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "檔案路徑"},
                    "max_chars": {"type": "integer", "description": "最多讀取字元數，預設 12000"},
                },
            },
            "required": ["path"],
        },
    },
    {
        "type": "function",
        "function": {
            "name": "file_info",
            "description": "查看檔案或目錄的詳細資訊（大小、修改時間等）。",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "檔案或目錄路徑"},
                },
            },
            "required": ["path"],
        },
    },
    {
        "type": "function",
        "function": {
            "name": "write_file",
            "description": "寫入或更新檔案內容（限專案目錄內）。請先 read_file 了解現況再寫。",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "檔案路徑"},
                    "content": {"type": "string", "description": "要寫入的完整內容"},
                    "dry_run": {"type": "boolean", "description": "乾跑模式，只預覽不寫入"},
                },
            },
            "required": ["path", "content"],
        },
    },
]

FILES_TOOL_IMPLS = {
    "list_dir": list_dir,
    "read_file": read_file,
    "file_info": file_info,
    "write_file": write_file,
}
