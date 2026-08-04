"""普通对话示例。"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dotenv import load_dotenv

from deepseek_client import DeepSeekClient

load_dotenv()  # 从 .env 读取 DEEPSEEK_API_KEY

client = DeepSeekClient()

# 最简单：一句话进，一段文本出
print(client.ask("用一句话解释什么是递归"))

print("-" * 40)

# 多轮对话：自己维护 messages 列表
messages = [
    {"role": "system", "content": "你是一个简洁的助手。"},
    {"role": "user", "content": "Python 里怎么反转一个列表？"},
]
reply = client.chat(messages)
print(reply.content)
