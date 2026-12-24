"""無料枠クラウド推論 API (Groq / NVIDIA NIM / Cloudflare Workers AI) 共通 runner。

標準ライブラリ (urllib.request) のみで動作し、外部パッケージを増やさない。
- 認証キーは環境変数のみから読む (repo / manifest / config.local.json に秘密鍵を書かない)
- 429 / 5xx は core/api_client.py の call_with_backoff を通し、data/rate_limit.jsonl に記録
- 出力は <entrypoint 親>/output/response.json に保存 (score_required 対応も可能)
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from core.api_client import TransientError, call_with_backoff
from core.config import Identity
from core.ledger import Ledger
from core.manifest import JobManifest


@dataclass(frozen=True)
class ProviderSpec:
    name: str
    env_key: str
    default_model: str
    endpoint_template: str  # {account} / {model} を展開可
    style: str = "openai"  # "openai" | "cloudflare"


PROVIDERS: dict[str, ProviderSpec] = {
    "groq": ProviderSpec(
        name="groq",
        env_key="GROQ_API_KEY",
        default_model="llama-3.3-70b-versatile",
        endpoint_template="https://api.groq.com/openai/v1/chat/completions",
        style="openai",
    ),
    "nvidia": ProviderSpec(
        name="nvidia",
        env_key="NVIDIA_API_KEY",
        default_model="meta/llama-3.3-70b-instruct",
        endpoint_template="https://integrate.api.nvidia.com/v1/chat/completions",
        style="openai",
    ),
    "cloudflare": ProviderSpec(
        name="cloudflare",
        env_key="CLOUDFLARE_API_TOKEN",
        default_model="@cf/meta/llama-3.3-70b-instruct-fp8-fast",
        endpoint_template="https://api.cloudflare.com/client/v4/accounts/{account}/ai/run/{model}",
        style="cloudflare",
    ),
    "cerebras": ProviderSpec(
        name="cerebras",
        env_key="CEREBRAS_API_KEY",
        default_model="llama-3.3-70b",
        endpoint_template="https://api.cerebras.ai/v1/chat/completions",
        style="openai",
    ),
    "openrouter-free": ProviderSpec(
        name="openrouter-free",
        env_key="OPENROUTER_API_KEY",
        default_model="openrouter/free",
        endpoint_template="https://openrouter.ai/api/v1/chat/completions",
        style="openai",
    ),
    "github-models": ProviderSpec(
        name="github-models",
        env_key="GITHUB_TOKEN",
        default_model="openai/gpt-4o-mini",
        endpoint_template="https://models.github.ai/inference/chat/completions",
        style="openai",
    ),
}


def _http_post_json(url: str, headers: dict[str, str], body: dict, timeout: float = 60.0) -> dict:
    data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        msg = ""
        try:
            msg = e.read().decode("utf-8", errors="replace")[:300]
        except Exception:
            pass
        if e.code in (429, 500, 502, 503, 504):
            raise TransientError(e.code, msg) from e
        raise RuntimeError(f"HTTP {e.code}: {msg}") from e


def run_job(
    job: JobManifest,
    base_dir: Path,
    ident: Identity,
    *,
    http_post: Callable[[str, dict[str, str], dict], dict] | None = None,
    ledger: Ledger | None = None,
) -> int:
    spec = PROVIDERS.get(job.runner)
    if spec is None:
        raise ValueError(f"未対応の free_api runner: {job.runner}")

    api_key = os.environ.get(spec.env_key, "").strip()
    if not api_key:
        print(
            f"[{spec.name}] 環境変数 {spec.env_key} が未設定のため停止 (fail-closed)。",
            flush=True,
        )
        return 1

    ep_path = (Path(base_dir) / job.entrypoint).resolve()
    if ep_path.is_dir():
        ep_path = ep_path / "request.json"
    if not ep_path.exists():
        print(f"[{spec.name}] entrypoint が見つからない: {ep_path}", flush=True)
        return 1

    req_cfg = json.loads(ep_path.read_text(encoding="utf-8"))
    model = req_cfg.get("model") or spec.default_model
    if spec.name == "openrouter-free" and not (model == "openrouter/free" or model.endswith(":free")):
        print(
            f"[{spec.name}] 有料モデル '{model}' は拒否 (fail-closed: ':free' または 'openrouter/free' のみ許可)。",
            flush=True,
        )
        return 1
    messages = req_cfg.get("messages")
    if not messages:
        prompt = req_cfg.get("prompt")
        if not prompt:
            print(f"[{spec.name}] request.json に messages または prompt が無い", flush=True)
            return 1
        messages = [{"role": "user", "content": prompt}]

    url = spec.endpoint_template.format(account=ident.account, model=model)
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    if spec.style == "cloudflare":
        payload = {"messages": messages}
        if "max_tokens" in req_cfg:
            payload["max_tokens"] = req_cfg["max_tokens"]
    else:
        payload = {"model": model, "messages": messages}
        for opt in ("temperature", "max_tokens"):
            if opt in req_cfg:
                payload[opt] = req_cfg[opt]

    post_fn = http_post or _http_post_json
    led = ledger or Ledger()
    resp = call_with_backoff(
        lambda: post_fn(url, headers, payload),
        api_name=f"{spec.name}:{model}",
        ledger=led,
    )

    out_dir = (ep_path.parent / "output")
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "response.json").write_text(
        json.dumps(resp, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    led.record_run(
        job.name, spec.name, job.identity, "checkpoint",
        f"model={model} saved={out_dir / 'response.json'}", account=ident.account,
    )
    return 0
