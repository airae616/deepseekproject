"""给聊天工具用的「读网页」能力（function calling 工具）。

fetch_url(url)：抓取一个网址的网页正文，去掉脚本/样式等杂讯，
返回纯文字（截断到一定长度，避免占用过多 token）。

WEB_TOOLS / WEB_TOOL_IMPLS：喂给 Conversation 的工具定义与实现映射。
"""

from __future__ import annotations

import requests
from bs4 import BeautifulSoup

# 有些网站会挡掉没有浏览器标识的请求，伪装成一般浏览器更稳
_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0 Safari/537.36"
    )
}

_MAX_CHARS = 6000  # 只取前 6000 字，够回答问题又不至于太贵


def fetch_url(url: str) -> str:
    """抓取网页并返回清理后的纯文字。出错时返回一句说明，不抛异常。"""
    if not url.startswith(("http://", "https://")):
        return "网址必须以 http:// 或 https:// 开头。"
    try:
        resp = requests.get(url, headers=_HEADERS, timeout=20)
        resp.raise_for_status()
    except Exception as exc:
        return f"读取网页失败：{exc}"

    soup = BeautifulSoup(resp.text, "html.parser")
    for tag in soup(["script", "style", "noscript", "header", "footer", "nav"]):
        tag.decompose()

    text = soup.get_text(separator="\n")
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    text = "\n".join(lines)

    if len(text) > _MAX_CHARS:
        text = text[:_MAX_CHARS] + "\n…（内容较长，已截断）"
    return text or "这个网页没有可读的文字内容。"


# 告诉模型这个工具长什么样（OpenAI 格式）
WEB_TOOLS = [{
    "type": "function",
    "function": {
        "name": "fetch_url",
        "description": (
            "读取指定网址(URL)的网页文字内容。"
            "当用户提供网址、或需要查网页上的资料来回答时使用。"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "url": {
                    "type": "string",
                    "description": "要读取的完整网址，需以 http 或 https 开头",
                },
            },
            "required": ["url"],
        },
    },
}]

WEB_TOOL_IMPLS = {"fetch_url": fetch_url}
