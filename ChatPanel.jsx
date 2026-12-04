import React, { useEffect, useRef, useState } from 'react'
import { ChatAPI } from '../api'

/**
 * 自由问答组件（实验一 5.2）
 * - 回车发送，发送中禁用按钮并显示“思考中…”
 * - 消息列表区分用户/助手，自动滚动到底部
 * - 失败展示 error.message，提供“重试”按钮
 * - 助手消息旁标注来源：大模型显示模型名，规则模式显示“规则引擎”
 * - 加分题 A：流式输出（默认开启，可关闭对比）
 * - 加分题 B：最近 6 条上下文，超长截断时给出提示
 * - 加分题 C：耗时、来源、失败次数观测面板
 */
export default function ChatPanel({ modelStatus, onClose }) {
  const [messages, setMessages] = useState([])
  const [input, setInput] = useState('')
  const [pending, setPending] = useState(false)
  const [error, setError] = useState(null)
  const [lastReq, setLastReq] = useState(null)
  const [obs, setObs] = useState({ elapsed: null, source: null, failCount: 0 })
  const [streaming, setStreaming] = useState(true)
  const [truncated, setTruncated] = useState(false)
  const abortRef = useRef(null)
  const listRef = useRef(null)

  useEffect(() => {
    const el = listRef.current
    if (el) el.scrollTop = el.scrollHeight
  }, [messages, pending])

  useEffect(() => () => abortRef.current?.abort(), [])

  function pushAssistant(text, meta) {
    setMessages(prev => [...prev, { role: 'assistant', content: text, ...meta }])
  }

  async function send(payloadOverride) {
    const payload = payloadOverride || lastReq
    if (!payload || pending) return
    setLastReq(payload)
    setPending(true)
    setError(null)

    if (payload.stream) {
      // 加分题 A：SSE 流式渲染，abort 可中断
      const ctrl = new AbortController()
      abortRef.current = ctrl
      let text = ''
      const idx = messages.length
      setMessages(prev => [...prev, { role: 'assistant', content: '', source: '', model: '' }])
      try {
        const res = await fetch(ChatAPI.streamUrl, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ message: payload.message, history: payload.history }),
          signal: ctrl.signal,
        })
        if (!res.ok) throw new Error(`HTTP ${res.status}`)
        const reader = res.body.getReader()
        const decoder = new TextDecoder()
        let buf = ''
        while (true) {
          const { done, value } = await reader.read()
          if (done) break
          buf += decoder.decode(value, { stream: true })
          const frames = buf.split('\n\n')
          buf = frames.pop()
          for (const frame of frames) {
            const line = frame.split('\n').find(l => l.startsWith('data: '))
            if (!line) continue
            const evt = JSON.parse(line.slice(6))
            if (evt.source) {
              setMessages(prev => prev.map((m, i) =>
                i === idx ? { ...m, source: evt.source, model: evt.model } : m))
              setObs(o => ({ ...o, source: evt.source }))
              setTruncated(evt.history_kept === 6)
            }
            if (evt.delta) {
              text += evt.delta
              const snapshot = text
              setMessages(prev => prev.map((m, i) =>
                i === idx ? { ...m, content: snapshot } : m))
            }
          }
        }
      } catch (e) {
        if (e.name !== 'AbortError') setError(e.message)
      } finally {
        abortRef.current = null
        setPending(false)
      }
      return
    }

    // 非流式路径
    try {
      const t0 = performance.now()
      const data = await ChatAPI.chat(payload.message, payload.history)
      const elapsed = (performance.now() - t0) / 1000
      pushAssistant(data.reply, { source: data.source, model: data.model })
      setObs({
        elapsed: data.elapsed ?? elapsed,
        source: data.source,
        failCount: data.fail_count ?? 0,
      })
      setTruncated(data.history_kept === 6)
    } catch (e) {
      setError(e.message)
    } finally {
      setPending(false)
    }
  }

  function submit() {
    const msg = input.trim()
    if (!msg || pending) return
    // 加分题 B：取历史最近 6 条（超出部分由后端再截断）
    const history = messages.filter(m => m.content).slice(-6).map(m => ({
      role: m.role, content: m.content,
    }))
    setMessages(prev => [...prev, { role: 'user', content: msg }])
    setInput('')
    send({ message: msg, history, stream: streaming })
  }

  function retry() {
    if (lastReq) send(lastReq)
  }

  const badge = modelStatus?.enabled
    ? `模型在线 · ${modelStatus.model}`
    : '离线规则模式 · 规则引擎'

  return (
    <div className="chat-panel" role="dialog" aria-label="自由问答">
      <div className="chat-header">
        <div>
          <strong>自由问答</strong>
          <span className={`badge ${modelStatus?.enabled ? 'ok' : 'off'}`}>{badge}</span>
        </div>
        <button className="icon-btn" onClick={onClose} aria-label="关闭">×</button>
      </div>

      <div className="chat-tools">
        <label>
          <input type="checkbox" checked={streaming}
                 onChange={e => setStreaming(e.target.checked)} />
          流式输出（加分 A）
        </label>
        <span className="obs-line">
          耗时 {obs.elapsed == null ? '—' : `${obs.elapsed}s`}
          　来源 {obs.source || '—'}
          　失败 {obs.failCount}
        </span>
      </div>

      <div className="chat-list" ref={listRef}>
        {messages.length === 0 && (
          <div className="chat-empty">输入任意问题，例如：用生活例子解释什么是收敛。</div>
        )}
        {messages.map((m, i) => (
          <div key={i} className={`msg ${m.role}`}>
            <div className="msg-label">{m.role === 'user' ? '我' : '启思'}</div>
            <div className="msg-body">
              {m.content || (pending && i === messages.length - 1 ? '思考中…' : '')}
              {m.role === 'assistant' && m.source && (
                <span className="source-tag">
                  {m.source === 'llm' ? (m.model || '大模型') : '规则引擎'}
                </span>
              )}
            </div>
          </div>
        ))}
        {pending && !streaming && <div className="msg assistant"><div className="msg-body">思考中…</div></div>}
      </div>

      {truncated && <div className="notice">对话较长，已仅保留最近 6 条上下文。</div>}
      {error && (
        <div className="error-line">
          <span>请求失败：{error}</span>
          <button onClick={retry}>重试</button>
        </div>
      )}

      <div className="chat-input-row">
        <input
          value={input}
          onChange={e => setInput(e.target.value)}
          onKeyDown={e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); submit() } }}
          placeholder="输入问题，回车发送…"
          disabled={pending}
        />
        <button className="send-btn" onClick={submit} disabled={pending || !input.trim()}>
          {pending ? '思考中…' : '发送'}
        </button>
        {pending && streaming && <button className="stop-btn" onClick={() => abortRef.current?.abort()}>停止</button>}
      </div>
    </div>
  )
}
