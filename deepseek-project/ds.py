import os
from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()  # 读取 .env 里的 DEEPSEEK_API_KEY

api_key = os.getenv("DEEPSEEK_API_KEY")
if not api_key:
    raise SystemExit("缺少 DEEPSEEK_API_KEY：请在 .env 中设置，或 export DEEPSEEK_API_KEY=...")

client = OpenAI(
    api_key=api_key,
    base_url="https://api.deepseek.com"
)

print("=== DeepSeek 終端機程式助理 ===")
print("提示：輸入問題後按下 Enter，輸入 'exit' 即可離開。\n")

messages = [{"role": "system", "content": "你是一個頂尖的 Python 程式設計與終端機開發助手，請用最精準、實用的方式協助使用者。"}]

while True:
    try:
        user_input = input("\n請輸入您的需求: ")
        if user_input.lower() in ["exit", "quit"]:
            print("再見！")
            break
        if not user_input.strip():
            continue

        messages.append({"role": "user", "content": user_input})
        
        response = client.chat.completions.create(
            model="deepseek-chat",
            messages=messages
        )
        
        reply = response.choices[0].message.content
        print(f"\n[DeepSeek 回覆]:\n{reply}")
        messages.append({"role": "assistant", "content": reply})
        
    except KeyboardInterrupt:
        print("\n再見！")
        break
    except Exception as e:
        print(f"\n發生錯誤: {e}")
