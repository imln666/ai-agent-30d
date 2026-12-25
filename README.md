## 30 天清单

### W1 地基：两个工具都能单独跑
- [✅] D1 电商库 + 3 份假制度文档
- [✅] D2 RAG 最小闭环（PDF/TXT→切片→Chroma→检索→答）
- [ ] D3 SQL 工具（复用上一轮设计）
- [ ] D4 两个工具各自出结果
- [ ] D5-6 写 40 条评测集（15 文档 / 15 数据 / 10 混合）
- [ ] D7 跑基线，记分数

### W2 路由与准确率
- [ ] D8 LangGraph 路由（3 分支）
- [ ] D9 混合问题：先 RAG 再 SQL，结果融合
- [ ] D10 RAG 优化：切片策略 + top-k + 重排
- [ ] D11 SQL 优化：schema 裁剪 + few-shot + 执行纠错
- [ ] D12 歧义检测与澄清
- [ ] D13-14 补到 60 条，跑完整评测，出迭代表

### W3 产品化
- [ ] D15-16 前端：对话 + 答案 + 引用来源（点开看原文/看 SQL）
- [ ] D17 流式输出 + 中间步骤可视化
- [ ] D18 多轮：指代消解
- [ ] D19 安全：SQL 只读/白名单/LIMIT/超时
- [ ] D20-21 会话历史 + 审计日志

### W4 工程化 + 包装
- [ ] D22 降级：RAG 挂了走缓存 / SQL 挂了明确提示 / 模型超时兜底
- [ ] D23 trace：每次调用记录路由/命中/耗时/token
- [ ] D24 成本核算 + 缓存命中去重
- [ ] D25 压测 30 并发，出 QPS/P99
- [ ] D26 MCP 封装 + Docker
- [ ] D27 评测报告 + 架构图
- [ ] D28 演示视频
- [ ] D29-30 缓冲

## 技术栈

| 层 | 选定 | 禁止 |
|---|---|---|
| 语言 | Python 3.12 | — |
| 包管理 | uv | pip / poetry |
| 后端 | FastAPI | Flask / Django |
| 向量库 | Chroma（本地文件模式） | Milvus / pgvector / Weaviate |
| 数据库 | SQLite | MySQL / PostgreSQL |
| 编排 | LangGraph（仅 StateGraph + 条件边） | 其它 Agent 框架 |
| 前端 | Vue3 + Vite + Element Plus + ECharts | React |
| 模型 | DEEPSEEK| 中途换模型 |

