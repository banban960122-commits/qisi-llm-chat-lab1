import React, { useEffect, useState } from 'react'
import ChatPanel from './components/ChatPanel'
import { ChatAPI } from './api'

export default function App() {
  const [chatOpen, setChatOpen] = useState(false)
  const [modelStatus, setModelStatus] = useState(null)

  useEffect(() => {
    ChatAPI.status().then(setModelStatus).catch(() => setModelStatus({ enabled: false }))
  }, [])

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand">启思 · 个人学习智能体</div>
        <button className="primary-btn" onClick={() => setChatOpen(true)}>自由问答</button>
      </header>
      <main className="main">
        <section className="hero">
          <h1>把知识变成你自己的学习路径</h1>
          <p>选择知识点开始学习，或使用右上角「自由问答」直接提问任何问题。</p>
        </section>
        <section className="cards">
          <article className="card">
            <h3>导师对话</h3>
            <p>进入任一知识点，导师会结合知识图谱与检索结果回答。</p>
          </article>
          <article className="card">
            <h3>自由问答</h3>
            <p>不绑定知识点，直接向大模型提问；模型不可用时自动降级到规则引擎。</p>
          </article>
        </section>
      </main>
      {chatOpen && <ChatPanel modelStatus={modelStatus} onClose={() => setChatOpen(false)} />}
    </div>
  )
}
