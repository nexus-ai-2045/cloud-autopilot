# free_api runner (Groq / NVIDIA NIM / Cloudflare Workers AI)

無料枠で使える推論クラウド API を、共通の fail-closed 契約 (名義解決・429 バックオフ・台帳記録) で扱う adapter。

## 対応プロバイダ

| runner 名 | 認証環境変数 | `config.local.json` の `account` | 既定モデル |
|---|---|---|---|
| `groq` | `GROQ_API_KEY` | 識別ラベル (例: `groq-free`) | `llama-3.3-70b-versatile` |
| `nvidia` | `NVIDIA_API_KEY` | 識別ラベル (例: `nvidia-nim-free`) | `meta/llama-3.3-70b-instruct` |
| `cloudflare` | `CLOUDFLARE_API_TOKEN` | Cloudflare Account ID | `@cf/meta/llama-3.3-70b-instruct-fp8-fast` |

## 境界と安全設計

- **API キーは絶対に repo や `config.local.json` に書かない**。環境変数のみから読み、未設定なら即座に exit 1 で停止する (fail-closed)。
- **429 / 5xx のみリトライ**: `core/api_client.py` の `call_with_backoff` を経由し、`data/rate_limit.jsonl` に記録する。
- **出力**: `<entrypoint の親>/output/response.json` にレスポンスを保存する。
