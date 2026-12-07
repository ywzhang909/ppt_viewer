#!/usr/bin/env python3
"""
LLM Client — 支持配置文件调用本地 vLLM 或其他 OpenAI 兼容 API

用法:
    from llm_client import LLMClient

    client = LLMClient()                    # 默认读取 llm_config.json
    client = LLMClient("custom_config.json") # 指定配置文件
    client = LLMClient(base_url="...", api_key="...", model="...")  # 直接传参

    # 非流式调用
    result = client.chat("请分析这个研究方向的新颖性")
    print(result["content"])

    # 带系统提示
    result = client.chat(
        "分析以下PPT内容",
        system="你是一位学术评审专家"
    )

    # 流式调用
    for chunk in client.chat_stream("请详细说明"):
        print(chunk, end="", flush=True)
"""

import json
import os
import sys
from typing import Generator, Optional

import requests

from src.utils.logger import logger

# 配置位于项目根目录（src/ 的上一级）
DEFAULT_CONFIG_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "llm_config.json"
)


class LLMClient:
    """OpenAI 兼容 API 客户端，支持本地 vLLM 和远程服务"""

    def __init__(
        self,
        config_path: Optional[str] = None,
        base_url: Optional[str] = None,
        api_key: Optional[str] = None,
        model: Optional[str] = None,
        max_tokens: Optional[int] = None,
        temperature: Optional[float] = None,
        timeout: Optional[int] = None,
    ):
        """
        初始化 LLM 客户端。

        优先级: 直接传参 > 环境变量 > 配置文件 > 默认值
        """
        # 加载配置文件
        cfg = self._load_config(config_path or DEFAULT_CONFIG_PATH)

        # 环境变量覆盖
        self.base_url = (
            base_url
            or os.environ.get("LLM_BASE_URL")
            or cfg.get("base_url", "http://localhost:8005/v1")
        )
        self.api_key = api_key or os.environ.get("LONGCAT_API_KEY") or cfg.get("api_key", "")
        self.model = model or os.environ.get("LLM_MODEL") or cfg.get("model", "qwen")
        self.max_tokens = max_tokens or cfg.get("max_tokens", 8192)
        self.temperature = temperature if temperature is not None else cfg.get("temperature", 0.7)
        self.timeout = timeout or cfg.get("timeout", 120)

        logger.debug(
            "LLMClient init: base_url={}, model={}, max_tokens={}, temperature={}, timeout={}",
            self.base_url,
            self.model,
            self.max_tokens,
            self.temperature,
            self.timeout,
        )

    def _load_config(self, path: str) -> dict:
        """加载 JSON 配置文件，返回 llm 段或空 dict"""
        if not os.path.exists(path):
            return {}
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return data.get("llm", data)

    def chat(
        self,
        user_message: str,
        system: Optional[str] = None,
        messages: Optional[list] = None,
        max_tokens: Optional[int] = None,
        temperature: Optional[float] = None,
        enable_thinking: Optional[bool] = None,
    ) -> dict:
        """
        非流式聊天调用。

        返回:
            {
                "content": "回复内容",
                "reasoning": "推理过程（如果有）",
                "model": "模型名",
                "usage": {"prompt_tokens": N, "completion_tokens": N, "total_tokens": N},
                "finish_reason": "stop" | "length"
            }
        """
        if messages is None:
            messages = []
            if system:
                messages.append({"role": "system", "content": system})
            messages.append({"role": "user", "content": user_message})

        payload = {
            "model": self.model,
            "messages": messages,
            "max_tokens": max_tokens or self.max_tokens,
            "temperature": temperature if temperature is not None else self.temperature,
        }

        if enable_thinking is not None:
            payload["chat_template_kwargs"] = {"enable_thinking": enable_thinking}

        resp = requests.post(
            f"{self.base_url.rstrip('/')}/chat/completions",
            json=payload,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}",
            },
            timeout=self.timeout,
        )
        logger.debug(
            "LLM chat request: url={}, model={}, max_tokens={}, temp={}",
            self.base_url,
            self.model,
            max_tokens or self.max_tokens,
            temperature if temperature is not None else self.temperature,
        )
        resp.raise_for_status()
        data = resp.json()
        logger.debug(
            "LLM chat response: finish_reason={}, usage={}",
            data.get("choices", [{}])[0].get("finish_reason"),
            data.get("usage"),
        )

        choice = data["choices"][0]
        msg = choice["message"]

        return {
            "content": msg.get("content") or "",
            "reasoning": msg.get("reasoning") or "",
            "model": data.get("model", self.model),
            "usage": data.get("usage", {}),
            "finish_reason": choice.get("finish_reason", ""),
        }

    def chat_stream(
        self,
        user_message: str,
        system: Optional[str] = None,
        messages: Optional[list] = None,
        max_tokens: Optional[int] = None,
        temperature: Optional[float] = None,
    ) -> Generator[str, None, None]:
        """
        流式聊天调用，逐 chunk yield 文本（仅 content，不含 reasoning）。

        推理模型（如 Qwen3 / LongCat-2.0）的 reasoning 字段被丢弃，只 yield 正式 content。
        需要区分 reasoning/content 的场景请使用 chat_stream_with_role()。
        """
        for chunk, _is_reasoning in self.chat_stream_with_role(
            user_message=user_message,
            system=system,
            messages=messages,
            max_tokens=max_tokens,
            temperature=temperature,
        ):
            yield chunk

    def chat_stream_with_role(
        self,
        user_message: str,
        system: Optional[str] = None,
        messages: Optional[list] = None,
        max_tokens: Optional[int] = None,
        temperature: Optional[float] = None,
    ) -> Generator[tuple, None, None]:
        """
        流式聊天调用，yield (text: str, is_reasoning: bool) 元组。

        推理模型的 reasoning_content 与 content 分开产出，便于日志区分。
        """
        if messages is None:
            messages = []
            if system:
                messages.append({"role": "system", "content": system})
            messages.append({"role": "user", "content": user_message})

        payload = {
            "model": self.model,
            "messages": messages,
            "max_tokens": max_tokens or self.max_tokens,
            "temperature": temperature if temperature is not None else self.temperature,
            "stream": True,
        }

        resp = requests.post(
            f"{self.base_url.rstrip('/')}/chat/completions",
            json=payload,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}",
            },
            timeout=self.timeout,
            stream=True,
        )
        logger.debug("LLM chat_stream request: url={}, model={}", self.base_url, self.model)
        resp.raise_for_status()

        for line in resp.iter_lines(decode_unicode=True):
            if not line or not line.startswith("data: "):
                continue
            data_str = line[6:]
            if data_str.strip() == "[DONE]":
                logger.debug("LLM chat_stream: received [DONE]")
                break
            try:
                chunk = json.loads(data_str)
                delta = chunk["choices"][0].get("delta", {})
                if delta.get("reasoning"):
                    yield delta["reasoning"], True
                if delta.get("content"):
                    yield delta["content"], False
            except (json.JSONDecodeError, KeyError, IndexError):
                logger.debug("LLM chat_stream: skipped malformed chunk")
                continue

    def health_check(self) -> bool:
        """检查 API 端点是否可达"""
        try:
            resp = requests.get(
                f"{self.base_url.rstrip('/')}/models",
                headers={"Authorization": f"Bearer {self.api_key}"},
                timeout=5,
            )
            ok = resp.status_code == 200
            logger.debug(
                "LLM health_check: url={}, status={}, ok={}", self.base_url, resp.status_code, ok
            )
            return ok
        except Exception as e:
            logger.debug("LLM health_check failed: url={}, err={}", self.base_url, e)
            return False

    def list_models(self) -> list:
        """列出可用模型"""
        try:
            resp = requests.get(
                f"{self.base_url.rstrip('/')}/models",
                headers={"Authorization": f"Bearer {self.api_key}"},
                timeout=5,
            )
            resp.raise_for_status()
            data = resp.json()
            return [m["id"] for m in data.get("data", [])]
        except Exception:
            return []

    def __repr__(self):
        return (
            f"LLMClient(provider={self.model!r}, base_url={self.base_url!r}, model={self.model!r})"
        )


# ============================================================
# CLI 入口 — 用于快速测试
# ============================================================
def main():
    import argparse

    parser = argparse.ArgumentParser(description="LLM Client — 测试本地 vLLM 或远程 API")
    parser.add_argument("prompt", nargs="?", help="用户消息")
    parser.add_argument("--config", "-c", help="配置文件路径 (默认: llm_config.json)")
    parser.add_argument("--system", "-s", help="系统提示词")
    parser.add_argument("--model", "-m", help="覆盖模型名称")
    parser.add_argument("--base-url", help="覆盖 API 地址")
    parser.add_argument("--api-key", help="覆盖 API Key")
    parser.add_argument("--max-tokens", type=int, help="最大输出 token")
    parser.add_argument("--temperature", type=float, help="温度")
    parser.add_argument("--stream", action="store_true", help="流式输出")
    parser.add_argument("--health", action="store_true", help="检查 API 是否可达")
    parser.add_argument("--models", action="store_true", help="列出可用模型")
    args = parser.parse_args()

    client = LLMClient(
        config_path=args.config,
        base_url=args.base_url,
        api_key=args.api_key,
        model=args.model,
        max_tokens=args.max_tokens,
        temperature=args.temperature,
    )

    if args.health:
        ok = client.health_check()
        print(f"{'✅ 可达' if ok else '❌ 不可达'}: {client.base_url}")
        sys.exit(0 if ok else 1)

    if args.models:
        models = client.list_models()
        if models:
            print("可用模型:")
            for m in models:
                print(f"  - {m}")
        else:
            print("无法获取模型列表")
        sys.exit(0)

    if not args.prompt:
        # 交互模式
        print(f"LLM Client — {client.model} @ {client.base_url}")
        print("输入 'quit' 或 'exit' 退出\n")
        while True:
            try:
                user_input = input("You> ").strip()
            except (EOFError, KeyboardInterrupt):
                print("\nBye!")
                break
            if user_input.lower() in ("quit", "exit", "q"):
                break
            if not user_input:
                continue

            if args.stream:
                for chunk in client.chat_stream(user_input, system=args.system):
                    print(chunk, end="", flush=True)
                print()
            else:
                result = client.chat(user_input, system=args.system)
                if result["reasoning"]:
                    print(f"[reasoning] {result['reasoning'][:200]}...")
                print(f"Assistant> {result['content']}")
                print(f"[tokens: {result['usage'].get('total_tokens', '?')}]\n")
    else:
        if args.stream:
            for chunk in client.chat_stream(args.prompt, system=args.system):
                print(chunk, end="", flush=True)
            print()
        else:
            result = client.chat(args.prompt, system=args.system)
            if result["reasoning"]:
                print(f"[reasoning] {result['reasoning'][:300]}...")
            print(result["content"])


if __name__ == "__main__":
    main()
