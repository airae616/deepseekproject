"""函数调用示例：让模型调用你定义的工具。

流程：模型看到问题 -> 决定调用 get_weather -> 客户端执行真实函数
-> 结果回传 -> 模型给出自然语言答案。全程由 chat_with_tools 自动完成。
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dotenv import load_dotenv

from deepseek_client import DeepSeekClient

load_dotenv()

client = DeepSeekClient()


# 1. 真实执行的函数（这里用假数据代替真实天气 API）
def get_weather(city: str) -> str:
    fake_db = {"北京": "晴，26°C", "上海": "多云，29°C"}
    return fake_db.get(city, f"没有 {city} 的天气数据")


# 2. 告诉模型这个工具的样子（OpenAI 格式）
tools = [{
    "type": "function",
    "function": {
        "name": "get_weather",
        "description": "查询指定城市的当前天气",
        "parameters": {
            "type": "object",
            "properties": {
                "city": {"type": "string", "description": "城市名，如 北京"},
            },
            "required": ["city"],
        },
    },
}]

# 3. 工具名 -> 实现的映射
tool_impls = {"get_weather": get_weather}

answer = client.chat_with_tools(
    messages=[{"role": "user", "content": "北京现在天气怎么样？适合出门吗？"}],
    tools=tools,
    tool_impls=tool_impls,
)
print(answer)
