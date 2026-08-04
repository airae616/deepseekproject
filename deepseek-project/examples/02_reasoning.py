"""推理示例：deepseek-reasoner 会返回思维链 + 最终答案。"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dotenv import load_dotenv

from deepseek_client import DeepSeekClient

load_dotenv()

client = DeepSeekClient()

result = client.reason([
    {"role": "user", "content": "一个笼子里有鸡和兔共 35 只，脚共 94 只，问鸡和兔各几只？"},
])

print("=== 思维链 ===")
print(result.reasoning)
print("\n=== 最终答案 ===")
print(result.content)
