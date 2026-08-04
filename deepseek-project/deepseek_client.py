"""A reusable DeepSeek API client.

DeepSeek 的 API 与 OpenAI 兼容，所以底层直接用官方 openai SDK，
只把 base_url 指向 DeepSeek。这个模块把常用功能封装成一个类：

  - chat()      普通对话（deepseek-chat）
  - reason()    推理任务（deepseek-reasoner，带思维链）
  - stream()    流式输出，边生成边返回
  - chat() + tools  函数调用

额外能力：
  - 对可恢复错误（限流/超时/连接/5xx）自动重试，指数退避
  - 每次调用后把 token 用量记录在 client.last_usage

用法见 examples/ 目录，多轮对话见 conversation.py / chat_cli.py。
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass
from typing import Any, Callable, Iterator

from openai import (
    APIConnectionError,
    APITimeoutError,
    InternalServerError,
    OpenAI,
    RateLimitError,
)

# DeepSeek 目前提供的两个主要模型
MODEL_CHAT = "deepseek-chat"          # 通用对话 / 函数调用
MODEL_REASONER = "deepseek-reasoner"  # 推理，返回 reasoning_content（思维链）

# 这些异常通常是暂时性的，重试往往能成功
RETRYABLE = (APIConnectionError, APITimeoutError, RateLimitError, InternalServerError)

Message = dict[str, Any]


@dataclass
class ReasonResult:
    """reason() 的返回：思维链 + 最终答案分开。"""
    reasoning: str  # 模型的思考过程（reasoning_content）
    content: str    # 最终答案


def _usage_to_dict(usage: Any) -> dict[str, int] | None:
    """把 SDK 的 usage 对象规整成简单 dict，便于统计和序列化。"""
    if usage is None:
        return None
    return {
        "prompt_tokens": getattr(usage, "prompt_tokens", 0) or 0,
        "completion_tokens": getattr(usage, "completion_tokens", 0) or 0,
        "total_tokens": getattr(usage, "total_tokens", 0) or 0,
    }


class DeepSeekClient:
    """DeepSeek API 的轻量封装。

    Args:
        api_key: 你的 DeepSeek key。默认从环境变量 DEEPSEEK_API_KEY 读取。
        base_url: 接口地址，一般不用改。
        timeout: 单次请求超时（秒）。
        max_retries: 可恢复错误的最大重试次数。
        retry_base_delay: 重试基础退避秒数，第 n 次退避 base * 2**(n-1)。
        on_retry: 可选回调 (attempt, delay, exc)，用于打印“正在重试”提示。
    """

    def __init__(
        self,
        api_key: str | None = None,
        base_url: str = "https://api.deepseek.com",
        timeout: float = 60.0,
        max_retries: int = 3,
        retry_base_delay: float = 1.0,
        on_retry: Callable[[int, float, Exception], None] | None = None,
    ) -> None:
        key = api_key or os.getenv("DEEPSEEK_API_KEY")
        if not key:
            raise ValueError(
                "缺少 API key：请传入 api_key 参数，或设置环境变量 DEEPSEEK_API_KEY"
            )
        # 关掉 SDK 自带重试，改用本类里可见、可配置、可回调的重试逻辑
        self._client = OpenAI(
            api_key=key, base_url=base_url, timeout=timeout, max_retries=0
        )
        self.max_retries = max_retries
        self.retry_base_delay = retry_base_delay
        self.on_retry = on_retry
        # 最近一次调用的 token 用量：{"prompt_tokens", "completion_tokens", "total_tokens"}
        self.last_usage: dict[str, int] | None = None

    # ------------------------------------------------------------------ #
    # 底层：带重试的请求
    # ------------------------------------------------------------------ #
    def _create(self, **kwargs: Any) -> Any:
        """调用 chat.completions.create，对可恢复错误做指数退避重试。

        注意：流式请求只对“建立连接”这一步重试；连接建立后若中途断开，
        不在此处重试（避免重复输出）。
        """
        attempt = 0
        while True:
            try:
                return self._client.chat.completions.create(**kwargs)
            except RETRYABLE as exc:
                if attempt >= self.max_retries:
                    raise
                delay = self.retry_base_delay * (2 ** attempt)
                if self.on_retry:
                    self.on_retry(attempt + 1, delay, exc)
                time.sleep(delay)
                attempt += 1

    # ------------------------------------------------------------------ #
    # 1. 普通对话
    # ------------------------------------------------------------------ #
    def chat(
        self,
        messages: list[Message],
        model: str = MODEL_CHAT,
        temperature: float = 1.0,
        tools: list[dict] | None = None,
        **kwargs: Any,
    ) -> Any:
        """发一轮对话，返回完整的 message 对象。

        messages: [{"role": "user", "content": "..."}] 这样的列表。
        tools:    传入则开启函数调用（见 chat_with_tools）。
        返回 response.choices[0].message —— 既可能是普通回复，
        也可能带 tool_calls。用量记录在 self.last_usage。
        """
        resp = self._create(
            model=model,
            messages=messages,
            temperature=temperature,
            tools=tools,
            **kwargs,
        )
        self.last_usage = _usage_to_dict(resp.usage)
        return resp.choices[0].message

    def ask(self, prompt: str, system: str | None = None, **kwargs: Any) -> str:
        """最简单的用法：给一句话，拿一段文本回复。"""
        messages: list[Message] = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})
        return self.chat(messages, **kwargs).content

    # ------------------------------------------------------------------ #
    # 2. 推理任务（deepseek-reasoner）
    # ------------------------------------------------------------------ #
    def reason(self, messages: list[Message], **kwargs: Any) -> ReasonResult:
        """用 deepseek-reasoner 做推理，分开返回思维链和最终答案。

        注意：reasoner 不支持 temperature / tools 等参数，这里不传。
        """
        resp = self._create(model=MODEL_REASONER, messages=messages, **kwargs)
        self.last_usage = _usage_to_dict(resp.usage)
        msg = resp.choices[0].message
        return ReasonResult(
            reasoning=getattr(msg, "reasoning_content", "") or "",
            content=msg.content or "",
        )

    # ------------------------------------------------------------------ #
    # 3. 流式输出
    # ------------------------------------------------------------------ #
    def stream(
        self,
        messages: list[Message],
        model: str = MODEL_CHAT,
        **kwargs: Any,
    ) -> Iterator[str]:
        """流式返回文本片段。用法：for chunk in client.stream(msgs): ...

        流结束后 self.last_usage 会被更新（依赖 include_usage 的最后一帧）。
        """
        self.last_usage = None
        stream = self._create(
            model=model,
            messages=messages,
            stream=True,
            stream_options={"include_usage": True},
            **kwargs,
        )
        for chunk in stream:
            # 带 usage 的最后一帧 choices 为空，需先判断
            if chunk.usage is not None:
                self.last_usage = _usage_to_dict(chunk.usage)
            if not chunk.choices:
                continue
            delta = chunk.choices[0].delta
            if delta.content:
                yield delta.content

    # ------------------------------------------------------------------ #
    # 4. 函数调用（tools）
    # ------------------------------------------------------------------ #
    def chat_with_tools(
        self,
        messages: list[Message],
        tools: list[dict],
        tool_impls: dict[str, Callable[..., Any]],
        model: str = MODEL_CHAT,
        max_rounds: int = 5,
        **kwargs: Any,
    ) -> str:
        """带自动工具执行的对话循环。

        模型请求调用工具时，自动用 tool_impls 里对应的函数执行，
        把结果回传给模型，直到模型给出最终文本答案（或达到 max_rounds）。

        Args:
            tools:      OpenAI 格式的工具定义列表。
            tool_impls: {工具名: 可调用对象}，参数以关键字传入。
        """
        msgs = list(messages)  # 不改动调用方传入的列表
        for _ in range(max_rounds):
            message = self.chat(msgs, model=model, tools=tools, **kwargs)
            msgs.append(message)

            if not message.tool_calls:
                return message.content or ""

            # 依次执行模型请求的每个工具
            for call in message.tool_calls:
                name = call.function.name
                args = json.loads(call.function.arguments or "{}")
                impl = tool_impls.get(name)
                if impl is None:
                    result = f"错误：未找到工具 {name}"
                else:
                    try:
                        result = impl(**args)
                    except Exception as exc:  # 把异常回传给模型，让它决定怎么办
                        result = f"工具 {name} 执行出错: {exc}"
                msgs.append({
                    "role": "tool",
                    "tool_call_id": call.id,
                    "content": str(result),
                })

        return "（达到最大工具调用轮数，未得到最终答案）"


if __name__ == "__main__":
    # 快速自测：需要先 export DEEPSEEK_API_KEY=...
    client = DeepSeekClient()
    print(client.ask("用一句话介绍你自己"))
