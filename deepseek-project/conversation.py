"""多轮对话历史管理。

Conversation 记住整段对话，让模型有上下文（多轮记忆）；
同时累计 token 用量，支持把整段对话存成文件、之后再读回来；
并可挂上「工具」（如读网页），让模型在回答时自动调用。
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Callable, Iterator

from deepseek_client import MODEL_CHAT, MODEL_REASONER, DeepSeekClient, Message


@dataclass
class Usage:
    """累计的 token 用量。"""
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0

    def add(self, u: dict[str, int] | None) -> None:
        if not u:
            return
        self.prompt_tokens += u.get("prompt_tokens", 0)
        self.completion_tokens += u.get("completion_tokens", 0)
        self.total_tokens += u.get("total_tokens", 0)


@dataclass
class Conversation:
    """一段带记忆的多轮对话，可选挂载工具。"""

    client: DeepSeekClient
    system: str | None = None
    model: str = MODEL_CHAT
    messages: list[Message] = field(default_factory=list)
    total_usage: Usage = field(default_factory=Usage)
    last_usage: dict[str, int] | None = None
    turns: int = 0
    # 工具（function calling）：设了就在 send() 里自动调用
    tools: list[dict] | None = None
    tool_impls: dict[str, Callable[..., Any]] = field(default_factory=dict)
    max_tool_rounds: int = 5
    on_tool: Callable[[str, dict], None] | None = None  # 调用工具前的通知回调

    def __post_init__(self) -> None:
        if self.system and not self.messages:
            self.messages.append({"role": "system", "content": self.system})

    # -- 发消息（非流式，支持工具）：一次性拿到完整回复 -- #
    def send(self, user_input: str) -> str:
        self.messages.append({"role": "user", "content": user_input})
        turn = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
        answer = ""

        # deepseek-reasoner 不支持 tools 参数：切到 reasoner 时自动停用工具，
        # 避免 API 报错（见 README 说明）。
        use_tools = self.tools if self.model != MODEL_REASONER else None
        for _ in range(self.max_tool_rounds):
            msg = self.client.chat(
                self.messages, model=self.model, tools=use_tools
            )
            u = self.client.last_usage
            if u:
                for k in turn:
                    turn[k] += u[k]
                self.total_usage.add(u)

            # 把助手消息以 dict 形式存回历史（可序列化、可继续对话）
            assistant: Message = {"role": "assistant", "content": msg.content or ""}
            tool_calls = getattr(msg, "tool_calls", None)
            if tool_calls:
                assistant["tool_calls"] = [{
                    "id": c.id,
                    "type": "function",
                    "function": {
                        "name": c.function.name,
                        "arguments": c.function.arguments,
                    },
                } for c in tool_calls]
            self.messages.append(assistant)

            if not tool_calls:
                answer = msg.content or ""
                break

            # 执行模型请求的每个工具，把结果回传
            for call in tool_calls:
                name = call.function.name
                args = json.loads(call.function.arguments or "{}")
                if self.on_tool:
                    self.on_tool(name, args)
                impl = self.tool_impls.get(name)
                if impl is None:
                    result = f"未找到工具 {name}"
                else:
                    try:
                        result = impl(**args)
                    except Exception as exc:
                        result = f"工具 {name} 执行出错: {exc}"
                self.messages.append({
                    "role": "tool",
                    "tool_call_id": call.id,
                    "content": str(result),
                })

        self.last_usage = turn
        self.turns += 1
        return answer

    # -- 发消息（流式，不带工具）：边收边产出 -- #
    def send_stream(self, user_input: str) -> Iterator[str]:
        self.messages.append({"role": "user", "content": user_input})
        parts: list[str] = []
        for chunk in self.client.stream(self.messages, model=self.model):
            parts.append(chunk)
            yield chunk
        self.messages.append({"role": "assistant", "content": "".join(parts)})
        self.last_usage = self.client.last_usage
        self.total_usage.add(self.client.last_usage)
        self.turns += 1

    # -- 历史管理 -- #
    def reset(self) -> None:
        """清空对话，只保留最初的 system 设定。"""
        self.messages = []
        if self.system:
            self.messages.append({"role": "system", "content": self.system})
        self.total_usage = Usage()
        self.last_usage = None
        self.turns = 0

    def save(self, path: str) -> None:
        """把整段对话存成 JSON 文件。"""
        data = {
            "model": self.model,
            "system": self.system,
            "messages": self.messages,
            "turns": self.turns,
            "total_usage": vars(self.total_usage),
        }
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

    @classmethod
    def load(cls, client: DeepSeekClient, path: str) -> "Conversation":
        """从 JSON 文件读回一段对话，继续聊。"""
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        conv = cls(
            client=client,
            system=data.get("system"),
            model=data.get("model", MODEL_CHAT),
            messages=data.get("messages", []),
            turns=data.get("turns", 0),
        )
        u = data.get("total_usage") or {}
        conv.total_usage = Usage(
            prompt_tokens=u.get("prompt_tokens", 0),
            completion_tokens=u.get("completion_tokens", 0),
            total_tokens=u.get("total_tokens", 0),
        )
        return conv

    def token_summary(self) -> str:
        u = self.total_usage
        return (
            f"共 {self.turns} 轮 | "
            f"输入 {u.prompt_tokens} + 输出 {u.completion_tokens} "
            f"= 累计 {u.total_tokens} tokens"
        )
