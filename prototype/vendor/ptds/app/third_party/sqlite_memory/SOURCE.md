来源：https://github.com/CapitanaIcoachai/sqlite-memory
提交：d6f3c001b37d82e2372fce8b9178dc20f8536074（2026-10-14 取，仓库只有这一次提交）
许可证：MIT（LICENSE 原样保留，Copyright (c) 2026 Daniele Poerio）
依赖：只用 Python 标准库（json、math、os、sqlite3、time、urllib.request）。不带任何模型。
PTDS 怎么用：原文件一字不改。starling_memory.py 用它的余弦计算（_cosine），并把它写死调 Ollama 的 _embed() 换成本机 llama-server 的 /v1/embeddings（只许 127.0.0.1）。
它的 Memory 表没有主体隔离、来源、版本和删除凭证，所以记忆表按 PTDS 要求另建，见 app/starling_memory.py。
