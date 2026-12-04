"""启思 · 通用对话后端（实验一改造版）

改造点：
1. 新增 POST /api/chat：不绑定知识点的通用对话接口
2. 无模型/调用失败时返回兜底话术（source=rule），绝不抛 500
3. 加分题 A：/api/chat/stream（SSE 流式输出，可中断）
4. 加分题 B：保留最近 6 条上下文，超长时前端提示
5. 加分题 C：调用观测（耗时、来源、失败次数、一键重试）
6. 加分题 D：多供应商切换（无需重启即时生效）
"""
from __future__ import annotations

import json
import time
from typing import List

from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

import llm_gateway


app = FastAPI(title="启思学习助手 API", version="1.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://127.0.0.1:5173", "http://localhost:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)


class Orchestrator:
    def __init__(self):
        self.llm = llm_gateway


orchestrator = Orchestrator()

FALLBACK_REPLY = "当前使用离线规则模式，请先选择知识点开始学习。"
SYSTEM_PROMPT = "你是启思学习助手，回答简洁、准确。"


class ChatReq(BaseModel):
    learner_id: str = "u_1001"
    message: str
    history: List[dict] = []          # 加分题 B：前端传最近若干轮消息
    temperature: float | None = None  # 对照实验可指定 temperature


class LlmTestReq(BaseModel):
    provider: str | None = None
    api_key: str | None = None
    base_url: str | None = None
    model: str | None = None


class ProviderReq(BaseModel):
    provider: str


def _build_messages(req: ChatReq):
    msgs = [{"role": "system", "content": SYSTEM_PROMPT}]
    # 加分题 B：截断到最近 6 条（不含 system 与当前问题）
    kept = req.history[-6:] if req.history else []
    for h in kept:
        if h.get("role") in ("user", "assistant") and isinstance(h.get("content"), str):
            msgs.append({"role": h["role"], "content": h["content"][:1000]})
    msgs.append({"role": "user", "content": req.message})
    return msgs, len(kept)


@app.get("/api/llm/status")
def llm_status():
    return llm_gateway.state.as_dict()


@app.post("/api/llm/test")
def llm_test(req: LlmTestReq | None = None):
    if req and req.provider:
        # 加分题 D：临时切换供应商，无需重启
        old = (llm_gateway.state.provider, llm_gateway.state.api_key,
               llm_gateway.state.base_url, llm_gateway.state.model)
        llm_gateway.state.provider = req.provider
        if req.api_key is not None:
            llm_gateway.state.api_key = req.api_key
        if req.base_url is not None:
            llm_gateway.state.base_url = req.base_url
        if req.model is not None:
            llm_gateway.state.model = req.model
        try:
            return llm_gateway.test_connection()
        finally:
            (llm_gateway.state.provider, llm_gateway.state.api_key,
             llm_gateway.state.base_url, llm_gateway.state.model) = old

    # 无 provider 时用当前配置测试。若未配置 Key，仍走 test_connection 记录失败。
    return llm_gateway.test_connection()


@app.post("/api/provider/switch")
def switch_provider(req: ProviderReq):
    """加分题 D：切换供应商，无需重启即时生效。"""
    if req.provider not in llm_gateway.PRESETS:
        raise HTTPException(status_code=400, detail=f"未知供应商：{req.provider}")
    llm_gateway.state.provider = req.provider
    llm_gateway.state.base_url = ""
    llm_gateway.state.model = ""
    base, model = llm_gateway.state.endpoint()
    return {"ok": True, "provider": req.provider, "model": model,
            "enabled": llm_gateway.state.enabled}


@app.post("/api/chat")
def chat(req: ChatReq):
    """通用对话接口：有模型走 llm，无模型/失败走规则引擎兜底。"""
    msg = (req.message or "").strip()
    if not msg:
        raise HTTPException(status_code=400, detail="消息不能为空")

    started = time.time()
    messages, kept = _build_messages(req)
    kwargs = {"temperature": req.temperature if req.temperature is not None else 0.7,
              "max_tokens": 400}
    reply = orchestrator.llm.chat(messages, **kwargs)
    elapsed = round(time.time() - started, 3)

    if reply:
        return {"reply": reply, "source": "llm",
                "model": orchestrator.llm.state.endpoint()[1],
                "elapsed": elapsed, "history_kept": kept,
                "fail_count": orchestrator.llm.state.fail_count}
    # 降级：不抛 500，返回明确的 source=rule 与兜底话术
    return {"reply": FALLBACK_REPLY, "source": "rule", "model": "rule-engine",
            "elapsed": elapsed, "history_kept": kept,
            "fail_count": orchestrator.llm.state.fail_count,
            "error": orchestrator.llm.state.last_error}


@app.post("/api/chat/stream")
def chat_stream(req: ChatReq):
    """加分题 A：SSE 流式输出。客户端断开时生成器退出，实现可中断。"""
    msg = (req.message or "").strip()
    if not msg:
        raise HTTPException(status_code=400, detail="消息不能为空")

    messages, kept = _build_messages(req)
    full = orchestrator.llm.chat(
        messages,
        temperature=req.temperature if req.temperature is not None else 0.7,
        max_tokens=400,
    )
    source = "llm" if full else "rule"
    text = full or FALLBACK_REPLY
    model = orchestrator.llm.state.endpoint()[1] if full else "rule-engine"

    def gen():
        try:
            yield "data: " + json.dumps({"source": source, "model": model,
                                         "history_kept": kept}, ensure_ascii=False) + "\n\n"
            for i in range(0, len(text), 2):  # 每帧 2 字，逐字渲染效果
                chunk = text[i:i + 2]
                yield "data: " + json.dumps({"delta": chunk}, ensure_ascii=False) + "\n\n"
                time.sleep(0.02)
            yield "data: " + json.dumps({"done": True}, ensure_ascii=False) + "\n\n"
        except GeneratorExit:
            return  # 客户端中断

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.get("/api/health")
def health():
    return {"ok": True}
