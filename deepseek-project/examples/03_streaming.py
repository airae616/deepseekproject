"""流式输出示例：边生成边打印，适合聊天界面。"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dotenv import load_dotenv

from deepseek_client import DeepSeekClient

load_dotenv()

client = DeepSeekClient()

messages = [{"role": "user", "content": "写一首关于秋天的短诗"}]

for chunk in client.stream(messages):
    sys.stdout.write(chunk)
    sys.stdout.flush()
print()  # 结束换行
