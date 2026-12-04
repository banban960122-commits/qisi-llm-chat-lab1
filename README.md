# 启思 · 大模型网页（实验一改造）

通用对话接口 + 前端自由问答页 + 故障降级设计。

## 目录

- `backend/` — FastAPI 后端：`main.py`（路由）、`llm_gateway.py`（统一网关）
- `frontend-react/` — React 前端：`src/components/ChatPanel.jsx`（自由问答弹窗）

## 本地运行

```bash
cd backend
pip install -r requirements.txt
uvicorn main:app --reload --port 8000
```

```bash
cd frontend-react
npm install
npm run dev
```

打开 http://127.0.0.1:8000/docs 查看接口。

## 配置

复制 `backend/.env.example` 为 `backend/.env` 后自行填写供应商信息。
仓库不包含任何 API Key、服务地址或模型名称等参数；`.env` 已加入 `.gitignore`。
未配置时 `/api/chat` 自动返回 `source=rule` 的兜底回复，不会抛 500。

## 接口

- `POST /api/chat` — 通用对话（入参 `message`；可选 `learner_id`、`history`、`temperature`）
- `POST /api/chat/stream` — SSE 流式输出（加分 A）
- `GET /api/llm/status` — 网关状态
- `POST /api/llm/test` — 连通性测试
- `POST /api/provider/switch` — 切换供应商（加分 D）

## 实验报告

完整报告与提交物见 `report/` 目录。
