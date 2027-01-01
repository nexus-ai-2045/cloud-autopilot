---
name: cloud-ops-autopilot
description: "Colab / Kaggle / 無料枠クラウド推論 API (Groq / NVIDIA NIM / Cloudflare Workers AI) を安全・fail-closed で運用するための実践ノウハウと運用手順。セッション放置課金の防止、認証形式の差異、量子化動画生成 (MiniMax-H3 等) の実行手順を扱う。"
---

# Cloud Ops Autopilot Skill

無料枠クラウドと手持ち Colab Pro を、**放置課金ゼロ・名義取り違えゼロ・秘密情報漏洩ゼロ**で運用するための運用スキル。

## 1. 実行前の必須チェック (`doctor`)

外部クラウドへジョブを投げる前に、まずローカルで read-only 診断を走らせる:

```bash
python3 autopilot.py doctor
```

確認項目:
- `config_local`: `config.local.json` の整合性 (未作成なら `cp config.example.json config.local.json`)
- `clis`: `colab` / `kaggle` / `gcloud` / `wrangler` の有無
- `kaggle_auth_file`: `~/.kaggle/access_token` (`KGAT_` 形式) または `~/.kaggle/kaggle.json` の有無
- `free_api_env`: `GROQ_API_KEY` / `NVIDIA_API_KEY` / `CLOUDFLARE_API_TOKEN` の `SET` / `MISSING` (値は絶対に出力しない)
- `colab_active_sessions`: **稼働中の Colab GPU セッションが残っていないか**

## 2. Colab 運用の鉄則 (放置課金ゼロ)

### なぜ必要か (実測教訓)
`colab exec` の WebSocket が切断されると確認コマンドが固まり、裏で Colab GPU セッションが長時間稼働し続けてコンピュートユニットを浪費する事故が起きうる。

### 必須ルール
1. **必ず `runners/colab/watchdog.py` の `managed_colab_session()` 経由で起動する**
   - `try ... finally` で正常終了・例外・タイムアウトのいずれでも必ず `colab stop --session <name>` を実行する。
2. **GPU 確保はフォールバック順に組む**
   - `L4` / `A100` が HTTP 503 (`Service Unavailable`) のときは `T4 --high-mem` (50GB RAM / 236GB Disk) へ自動フォールバックする。
3. **長時間ポーリングは 1 本の `colab exec` で待ち続けない**
   - サーバ起動は detached (`start_new_session=True`) で行い、準備確認は短い独立した `colab exec --timeout 30` で回す。
4. **作業終了後は必ず `colab usage` で `Usage rate: 0.00/hr` / `Active assignments: 0` を確認する**。

## 3. Kaggle 運用の実測ノウハウ

- **新旧 2 種類の認証形式**:
  - 新 API Token (`KGAT_...`): `~/.kaggle/access_token` に `chmod 600` で保存 (`kaggle` CLI 2.2.x 対応)
  - 旧 Legacy Key (`{"username","key"}`): `~/.kaggle/kaggle.json` に `chmod 600` で保存
- **GPU (T4×2, 合計 30GB VRAM, 週30時間) とネット接続**:
  - アカウント設定の **Phone verification (SMS 認証)** が必須。
  - 1人1アカウント規約を厳守し、`config.local.json` の `kaggle-main` に実際の username を登録する。

## 4. 無料枠推論 API (`groq` / `nvidia` / `cloudflare`)

`runners/free_api/run.py` を使い、標準ライブラリのみで OpenAI 互換 / Cloudflare Workers AI を叩く:
- API キーは **環境変数のみ** から読む (`GROQ_API_KEY`, `NVIDIA_API_KEY`, `CLOUDFLARE_API_TOKEN`)。
- `429` / `5xx` のみ `core/api_client.py` でバックオフ再試行し、`data/rate_limit.jsonl` に記録する。
- **GCloud 等の課金リスクが高い基盤は `VALID_RUNNERS` に含めない** (必要時は read-only 確認と人間承認を分離する)。

## 5. 重いオープンウェイト動画生成 (例: MiniMax-H3 量子化)

- `animede/Diffusers_minimax-h3` + `scripts/prepare_lowvram.py --device cuda` を使うと、66GB の重みをシャード単位で INT8 量子化しながら原本削除するため、ディスク約 60GB・T4 High-RAM (50GB RAM) で動作する。
- セッション終了時に `/content` は消えるため、モデルを繰り返し使う場合は Google Drive マウント等での永続キャッシュと組み合わせる。
