# 無料枠クラウド・MCP・CLI エコシステム台帳

`cloud-autopilot` で活用できる公式/主要クラウド操作ツール (CLI / MCP / Skills) と無料枠推論 API のカタログ。
**課金防止 (fail-closed) と名義ガード**を前提に整理している。

## 1. クラウド実行環境 (GPU / Edge / Compute)

| サービス | 公式 CLI / MCP / Skills | 無料枠の核 | 認証 & fail-closed 注意点 |
|---|---|---|---|
| **Google Colab** | CLI: [`googlecolab/google-colab-cli`](https://github.com/googlecolab/google-colab-cli)<br>MCP: [`googlecolab/colab-mcp`](https://github.com/googlecolab/colab-mcp) | 無料枠は動的制限・最長12h (ProはCCU消費) | `colab auth` (OAuth2)。**必ず `runners/colab/watchdog.py` で終了時 `colab stop` を強制**し放置課金を防ぐ |
| **Kaggle** | CLI: [`Kaggle/kaggle-cli`](https://github.com/Kaggle/kaggle-cli)<br>Remote MCP: `https://www.kaggle.com/mcp` | GPU 週30h (T4×2 / P100) / TPU 週20h | `~/.kaggle/access_token` (`KGAT_` 形式) または `kaggle.json`。GPU+ネット利用には SMS 認証必須。1人1アカウント厳守 |
| **Google Cloud** | MCP: [`googleapis/gcloud-mcp`](https://github.com/googleapis/gcloud-mcp)<br>Skills: [`google/skills`](https://github.com/google/skills) | Cloud Run 月200万req / `e2-micro` 1台 (US 3 region) | **請求アカウント紐付き時は超過で即課金**。本 repo の `VALID_RUNNERS` からは意図的に除外し、課金操作は人間承認ゲートで分離 |
| **Cloudflare** | CLI: `wrangler`<br>MCP: [`cloudflare/mcp-server-cloudflare`](https://github.com/cloudflare/mcp-server-cloudflare) / `https://mcp.cloudflare.com/mcp` | Workers 10万req/日 (CPU 10ms) / **Workers AI 10,000 Neurons/日** | `CLOUDFLARE_API_TOKEN` + Account ID (`config.local.json`)。重量SIM本体ではなく軽量推論・API集約向け |
| **Hugging Face** | Remote MCP: `https://huggingface.co/mcp`<br>Server: [`huggingface/hf-mcp-server`](https://github.com/huggingface/hf-mcp-server) | Spaces CPU Basic (2vCPU/16GB RAM) 無料 | `HF_TOKEN`。Inference Providers は無料枠縮小のため無償バッチ常用は非推奨 |

## 2. 無料枠推論 API (`runners/free_api/run.py` 対応済み)

すべて OpenAI 互換または REST で `core/api_client.py` (429/5xx バックオフ + `data/rate_limit.jsonl`) を通る。

| runner 名 | 公式ポータル / MCP | 無料枠の目安 (カード不要) | 環境変数 | 固有ガード |
|---|---|---|---|---|
| **`groq`** | [Groq Rate Limits](https://console.groq.com/docs/rate-limits)<br>MCP: [`groq/groq-mcp-server`](https://github.com/groq/groq-mcp-server) | LLM 10–30 RPM / 8k TPM / 200k TPD<br>Whisper 2,000 RPD・8時間/日 | `GROQ_API_KEY` | 8k TPM は枯渇しやすいので `max_tokens` 明示・逐次実行 |
| **`nvidia`** | [build.nvidia.com](https://build.nvidia.com)<br>MCP: [`nvidia/nim-mcp`](https://github.com/nvidia/nim-mcp) | プロトタイピング **40 RPM** (超過は 429 停止・自動課金なし) | `NVIDIA_API_KEY` | クライアント側で 429 バックオフを必ず経由 |
| **`cerebras`** | [cloud.cerebras.ai](https://cloud.cerebras.ai)<br>MCP: [`kevint-cerebras/cerebras-code-mcp`](https://github.com/kevint-cerebras/cerebras-code-mcp) | **30 RPM / 60k TPM / 1,000,000 TPD** | `CEREBRAS_API_KEY` | 並列実行で先行予約消費されるため逐次 + `max_tokens` 指定推奨 |
| **`openrouter-free`** | [OpenRouter Limits](https://openrouter.ai/docs/api-reference/limits) | **20 RPM / 50 RPD** ($10購入済は 1,000 RPD) | `OPENROUTER_API_KEY` | **`:free` または `openrouter/free` 以外は実行前拒否 (fail-closed)** |
| **`github-models`** | [GitHub Models](https://github.com/marketplace/models) | Low tier 15 RPM / 150 RPD, High tier 50 RPD | `GITHUB_TOKEN` | `models:read` 最小権限の Fine-grained PAT を使用 |
| **`cloudflare`** | [Workers AI OpenAI Endpoints](https://developers.cloudflare.com/workers-ai/configuration/open-ai-endpoints/) | **10,000 Neurons/日** | `CLOUDFLARE_API_TOKEN` | `config.local.json` の `account` に Account ID を設定 |
