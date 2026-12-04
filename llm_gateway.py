"""启思 · LLM 网关

所有大模型调用统一走 chat()。业务代码只依赖字符串返回值：
- 返回 str：调用成功，source=llm
- 返回 None：调用失败（未配置 Key / 网络异常 / 429 / 超时），由调用方降级

供应商差异由 .env 中的 LLM_PROVIDER 与 PRESETS 预设表决定，业务代码不感知。
"""
from __future__ import annotations

import os
import time
import httpx
from pathlib import Path

try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).with_name(".env"))
except Exception:
    pass


# 供应商预设表：provider -> (base_url, model)
PRESETS = {
    "openai": ("https://api.openai.com/v1", "gpt-4o-mini"),
    "deepseek": ("https://api.deepseek.com/v1", "deepseek-chat"),
    "qwen": ("https://dashscope.aliyuncs.com/compatible-mode/v1", "qwen-plus"),
    "zhipu": ("https://open.bigmodel.cn/api/paas/v4", "glm-4-flash"),
    "custom": (os.getenv("LLM_BASE_URL", "http://127.0.0.1:8080/v1"),
               os.getenv("LLM_MODEL", "bonsai-2-2b")),
}

DEFAULT_TIMEOUT = float(os.getenv("LLM_TIMEOUT", "20"))


class GatewayState:
    """记录网关运行状态与最近一次错误，供 /api/llm/status 与观测面板使用。"""

    def __init__(self):
        self.provider = os.getenv("LLM_PROVIDER", "custom").strip() or "custom"
        self.api_key = os.getenv("LLM_API_KEY", "").strip()
        self.base_url = os.getenv("LLM_BASE_URL", "").strip()
        self.model = os.getenv("LLM_MODEL", "").strip()
        self.last_error = None
        self.call_count = 0
        self.fail_count = 0
        self.total_latency = 0.0

    @property
    def enabled(self) -> bool:
        return bool(self.api_key)

    def endpoint(self):
        base, default_model = PRESETS.get(self.provider, PRESETS["custom"])
        base = self.base_url or base
        model = self.model or default_model
        return base.rstrip("/") + "/chat/completions", model

    def as_dict(self):
        _, model = self.endpoint()
        return {
            "provider": self.provider,
            "model": model,
            "enabled": self.enabled,
            "api_key_set": bool(self.api_key),
            "last_error": self.last_error,
            "call_count": self.call_count,
            "fail_count": self.fail_count,
        }


state = GatewayState()


def chat(messages, temperature=0.7, max_tokens=600, timeout=None) -> str | None:
    """调用大模型，成功返回字符串，失败返回 None。

    任何异常（未配置、网络问题、429、超时、响应格式异常）都被捕获，
    不会向调用方抛出，更不会让接口返回 500。
    """
    timeout = timeout or DEFAULT_TIMEOUT

    if not state.api_key:
        state.last_error = "未配置 LLM_API_KEY"
        state.fail_count += 1
        return None

    url, model = state.endpoint()
    headers = {
        "Authorization": f"Bearer {state.api_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
        "stream": False,
    }

    started = time.time()
    state.call_count += 1
    try:
        with httpx.Client(timeout=timeout) as client:
            resp = client.post(url, headers=headers, json=payload)
            resp.raise_for_status()
            data = resp.json()
        reply = data["choices"][0]["message"]["content"]
        if not isinstance(reply, str) or not reply.strip():
            raise ValueError("empty reply from model")
        state.total_latency += time.time() - started
        state.last_error = None
        return reply.strip()
    except httpx.HTTPStatusError as exc:
        code = exc.response.status_code
        state.last_error = f"HTTP {code}: {exc.response.text[:200]}"
    except httpx.RequestError as exc:
        state.last_error = f"网络异常: {type(exc).__name__}: {exc}"
    except Exception as exc:  # noqa: BLE001 - 网关必须吞掉所有异常
        state.last_error = f"{type(exc).__name__}: {exc}"
    state.fail_count += 1
    state.total_latency += time.time() - started
    return None


def test_connection() -> dict:
    """POST /api/llm/test 使用的最小连通性探测。"""
    started = time.time()
    reply = chat(
        [
            {"role": "system", "content": "你是一个连通性测试助手。"},
            {"role": "user", "content": "请只回复两个字：正常"},
        ],
        temperature=0,
        max_tokens=32,
        timeout=10,
    )
    elapsed = round(time.time() - started, 3)
    if reply is None:
        return {"ok": False, "error": state.last_error, "elapsed": elapsed}
    return {"ok": True, "reply": reply, "elapsed": elapsed,
            "provider": state.provider, "model": state.endpoint()[1]}
