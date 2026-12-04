/** 统一 API 封装：所有接口调用都走这里，便于错误处理与重试。 */
// 可通过 URL 参数 ?api=http://127.0.0.1:8001 指向另一个后端（用于降级演示）
const API_BASE = new URLSearchParams(location.search).get('api') || ''
const full = (path) => `${API_BASE}${path}`

export async function api(path, method = 'GET', body = undefined, signal = undefined) {
  const options = { method, headers: { 'Content-Type': 'application/json' }, signal }
  if (body !== undefined) options.body = JSON.stringify(body)
  const res = await fetch(full(path), options)
  let data
  try {
    data = await res.json()
  } catch {
    data = null
  }
  if (!res.ok) {
    const err = new Error(data?.detail || data?.error || `${res.status} ${res.statusText}`)
    err.status = res.status
    throw err
  }
  return data
}

export const ChatAPI = {
  chat: (message, history, temperature) =>
    api('/api/chat', 'POST', { message, history, ...(temperature ? { temperature } : {}) }),
  status: () => api('/api/llm/status'),
  streamUrl: full('/api/chat/stream'),
}
