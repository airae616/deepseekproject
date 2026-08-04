"""命令行开发助手：多轮对话 + 文件操作 + 终端指令执行 + 历史管理。

仿 Claude Code 的核心体验：
  - 多轮对话、历史管理、token 统计
  - 在项目目录内读写文件（files_tools）
  - 执行终端指令（command_tools，白名单直接执行、其他需确认）
  - 读网页（web_tools）
  - deepseek-reasoner 推理模式

直接运行：  python chat_cli.py
输入 /help 查看全部命令。
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from dotenv import load_dotenv

from conversation import Conversation
from deepseek_client import MODEL_CHAT, MODEL_REASONER, DeepSeekClient
from web_tools import WEB_TOOL_IMPLS, WEB_TOOLS
from files_tools import FILES_TOOL_IMPLS, FILES_TOOLS
from command_tools import COMMAND_TOOL_IMPLS, COMMAND_TOOLS

# 一点点终端配色，让界面更清楚
DIM = "\033[2m"
CYAN = "\033[36m"
GREEN = "\033[32m"
YELLOW = "\033[33m"
MAGENTA = "\033[35m"
RESET = "\033[0m"

# 專案根目錄：作為檔案工具的工作目錄
PROJECT_ROOT = Path(__file__).resolve().parent

HELP = f"""
{CYAN}可用命令{RESET}（直接打字則是聊天）：
  /help            顯示這份幫助
  /new             清空對話，重新開始
  /history         查看當前對話歷史
  /tokens          查看累計 token 用量
  /save 文件名      保存當前對話，如 /save chat.json
  /load 文件名      讀取之前保存的對話
  /tools on/off    開關工具（文件/指令/讀網頁，預設開）
  /confirm on/off  指令白名單外是否需確認（預設開）
  /model chat      切換 deepseek-chat（預設，普通對話）
  /model reasoner  切換 deepseek-reasoner（推理，更慢更強）
  /exit            退出

{CYAN}工具能力{RESET}（模型在需要時自動呼叫）：
  • list_dir / read_file / write_file  文件讀寫
  • run_command   終端指令（白名單直接執行，其他需你確認）
  • fetch_url     讀網頁
  提示：deepseek-reasoner 不支援工具，切換後自動停用。
"""


def on_retry(attempt: int, delay: float, exc: Exception) -> None:
    print(f"{YELLOW}[網絡波動，第 {attempt} 次重試，{delay:.0f} 秒後…]{RESET}")


def on_tool(name: str, args: dict) -> None:
    """工具呼叫前的一行提示，讓使用者看到模型在做什麼。"""
    hints = {
        "fetch_url": ("🌐 讀取網頁", args.get("url", "")),
        "read_file": ("📄 讀取文件", args.get("path", "")),
        "write_file": ("✏️  寫入文件", args.get("path", "")),
        "list_dir": ("📁 列出目錄", args.get("path", ".")),
        "file_info": ("ℹ️  文件資訊", args.get("path", "")),
        "run_command": ("⚡ 執行指令", args.get("command", "")),
    }
    label, detail = hints.get(name, (name, ""))
    print(f"{MAGENTA}[{label}]{RESET} {detail}")


# 檔案工具的工作目錄指向專案根目錄
def _apply_tools_config() -> None:
    import files_tools
    files_tools.PROJECT_ROOT = PROJECT_ROOT


_apply_tools_config()


def enable_tools(conv: Conversation, on: bool) -> None:
    """開關所有工具（文件 + 指令 + 讀網頁）。"""
    conv.tools = None
    conv.tool_impls = {}
    if on:
        conv.tools = FILES_TOOLS + COMMAND_TOOLS + WEB_TOOLS
        conv.tool_impls = {
            **FILES_TOOL_IMPLS,
            **COMMAND_TOOL_IMPLS,
            **WEB_TOOL_IMPLS,
        }
    conv.on_tool = on_tool if on else None


def main() -> None:
    load_dotenv()  # 读取 .env 里的 DEEPSEEK_API_KEY
    try:
        client = DeepSeekClient(on_retry=on_retry)
    except ValueError as e:
        print(f"{YELLOW}{e}{RESET}")
        sys.exit(1)

    conv = Conversation(
        client=client,
        system=(
            "你是一個運行在開發者終端裡的中文 AI 開發助手，類似 Claude Code。"
            "你可以：讀寫專案文件（read_file/write_file/list_dir）、執行終端指令（run_command）、"
            "讀取網頁（fetch_url）。回答簡潔實用。工作目錄是：{PROJECT_ROOT}。"
        ).format(PROJECT_ROOT=PROJECT_ROOT),
    )
    tools_on = True
    enable_tools(conv, tools_on)

    print(f"{GREEN}DeepSeek 開發助手已啟動{RESET}（輸入 /help 看命令，/exit 退出）")
    print(f"{DIM}工作目錄：{PROJECT_ROOT}{RESET}")
    import command_tools
    print(f"{DIM}工具：開（文件/指令/網頁）  |  指令確認：{'開' if command_tools.CONFIRM_ENABLED else '關'}{RESET}")

    while True:
        try:
            user_input = input(f"\n{CYAN}你 ▸ {RESET}").strip()
        except (EOFError, KeyboardInterrupt):
            print("\n再見！")
            break

        if not user_input:
            continue

        # ---- 處理 / 命令 ----
        if user_input.startswith("/"):
            parts = user_input.split(maxsplit=1)
            cmd = parts[0].lower()
            arg = parts[1] if len(parts) > 1 else ""

            if cmd in ("/exit", "/quit"):
                print("再見！")
                break
            elif cmd == "/help":
                print(HELP)
            elif cmd == "/new":
                conv.reset()
                print(f"{DIM}已清空，開始新對話。{RESET}")
            elif cmd == "/history":
                for m in conv.messages:
                    if m["role"] in ("system", "tool"):
                        continue
                    if not m.get("content"):
                        continue
                    who = "你" if m["role"] == "user" else "AI"
                    print(f"{DIM}{who}: {m['content']}{RESET}")
            elif cmd == "/tokens":
                print(f"{DIM}{conv.token_summary()}{RESET}")
            elif cmd == "/save":
                if not arg:
                    print(f"{YELLOW}用法：/save 文件名{RESET}")
                else:
                    conv.save(arg)
                    print(f"{DIM}已保存到 {arg}{RESET}")
            elif cmd == "/load":
                if not arg:
                    print(f"{YELLOW}用法：/load 文件名{RESET}")
                else:
                    try:
                        conv = Conversation.load(client, arg)
                        enable_tools(conv, tools_on)
                        print(f"{DIM}已讀取 {arg}，可以繼續聊了。{RESET}")
                    except FileNotFoundError:
                        print(f"{YELLOW}找不到文件：{arg}{RESET}")
            elif cmd == "/tools":
                tools_on = arg.lower() != "off"
                enable_tools(conv, tools_on)
                print(f"{DIM}工具已{'開啟' if tools_on else '關閉'}。{RESET}")
            elif cmd == "/confirm":
                import command_tools
                command_tools.CONFIRM_ENABLED = arg.lower() != "off"
                print(f"{DIM}指令確認已{'開啟' if command_tools.CONFIRM_ENABLED else '關閉'}。{RESET}")
            elif cmd == "/model":
                if arg == "reasoner":
                    conv.model = MODEL_REASONER
                    print(f"{DIM}已切換到 deepseek-reasoner（推理模型，工具自動停用）。{RESET}")
                else:
                    conv.model = MODEL_CHAT
                    print(f"{DIM}已切換到 deepseek-chat（普通對話）。{RESET}")
            else:
                print(f"{YELLOW}未知命令：{cmd}，輸入 /help 查看。{RESET}")
            continue

        # ---- 普通聊天 ----
        try:
            if tools_on:
                # 開了工具就用非流式（可能需要中途去讀文件/執行指令）
                print(f"{DIM}（處理中，請稍候…）{RESET}")
                answer = conv.send(user_input)
                print(f"{GREEN}AI ▸ {RESET}{answer}")
            else:
                # 關了工具用流式，邊打字邊出
                print(f"{GREEN}AI ▸ {RESET}", end="", flush=True)
                for chunk in conv.send_stream(user_input):
                    sys.stdout.write(chunk)
                    sys.stdout.flush()
                print()
            if conv.last_usage:
                print(f"{DIM}[本輪 {conv.last_usage['total_tokens']} tokens]{RESET}")
        except Exception as e:  # 已重試仍失敗，友好提示，不讓程序崩潰
            print(f"\n{YELLOW}出錯了：{e}{RESET}")


if __name__ == "__main__":
    main()
