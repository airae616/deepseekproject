# DeepSeek 开发助手（仿 Claude Code）

用 DeepSeek API 在终端里搭建一个类似 Claude Code 的 AI 开发助手：
多轮对话、读写项目文件、执行终端指令（带权限确认）、读取网页。

底层用官方 `openai` SDK（DeepSeek 接口与 OpenAI 兼容）。

## 快速开始

```bash
cd ~/deepseek-project

# 建议用虚拟环境（需要 Python 3.10+，推荐 3.13/3.14）
python3 -m venv .venv
source .venv/bin/activate

pip install -r requirements.txt

# 配置 key
cp .env.example .env
# 编辑 .env 填入你的 DEEPSEEK_API_KEY（从 https://platform.deepseek.com/api_keys 获取）
```

> ⚠️ 如果你用的是 Python 3.9，`openai` 的新版 `pydantic_core` 在较新 macOS 上会报
> `code signature not valid` 错误。请改用 Python 3.10+ 重建 venv。

## 使用

```bash
python chat_cli.py        # 启动开发助手（推荐入口）
python ds.py              # 极简版对话
python examples/01_chat.py  # 各能力示例
```

在聊天中直接打字提问；模型会自动调用工具完成你的请求。
输入 `/help` 查看全部命令。

### 模型能做什么

| 能力 | 工具 | 说明 |
|------|------|------|
| 读文件 | `read_file` | 查看代码/配置/文档 |
| 写文件 | `write_file` | 在项目目录内新增/更新文件 |
| 列目录 | `list_dir` | 了解项目结构 |
| 文件信息 | `file_info` | 大小、修改时间等 |
| 执行指令 | `run_command` | 白名单内直接执行，其他需你确认 |
| 读网页 | `fetch_url` | 抓取网页正文 |

### 安全模型

仿 Claude Code 的权限机制：
- **白名单指令**（`python`、`ls`、`git`、`cat`、`grep` 等）直接执行。
- **白名单外** 执行前会在终端提示你输入 `y/n/a` 确认。
- **危险指令**（`rm -rf`、`sudo`、`shutdown`、shell 注入等）直接拒绝。
- 文件工具限制在项目目录内，`write_file` 拒绝覆盖 `.env` 等保护文件。
- 可用 `/confirm off` 关闭确认（不推荐），`/tools off` 完全关闭工具。

## 项目结构

```
deepseek_project/
├── chat_cli.py         # 主入口：交互式开发助手 CLI
├── deepseek_client.py  # DeepSeek API 封装（重试/流式/推理/工具）
├── conversation.py     # 多轮对话历史管理 + token 统计
├── files_tools.py      # 文件读写工具（read/write/list/info）
├── command_tools.py    # 终端指令执行工具（白名单+确认）
├── web_tools.py        # 读网页工具
├── ds.py               # 极简对话脚本
└── examples/           # 各能力的独立示例
```

## 核心 API

```python
from dotenv import load_dotenv
from deepseek_client import DeepSeekClient

load_dotenv()
client = DeepSeekClient()

print(client.ask("你好"))
# 推理（带思维链）
r = client.reason([{"role": "user", "content": "1+...+100 等于多少？"}])
print(r.reasoning, r.content)
# 流式
for chunk in client.stream([{"role": "user", "content": "讲个笑话"}]):
    print(chunk, end="", flush=True)
```

## 说明

- `deepseek-chat`：通用对话、函数调用、工具。
- `deepseek-reasoner`：推理模型，返回 `reasoning_content`（思维链），
  **不支持** `temperature`、`tools` 等参数——切换到 reasoner 后工具会自动停用。
- 所有工具调用都有限制在项目根目录内，避免越权访问系统文件。
