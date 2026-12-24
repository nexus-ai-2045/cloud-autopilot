"""無料枠 API runner (groq / nvidia / cloudflare) と Colab watchdog / doctor のテスト。"""

import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.api_client import TransientError
from core.config import Identity
from core.ledger import Ledger
from core.manifest import JobManifest
from runners.colab import watchdog
from runners.free_api import run as free_api


def test_free_api_fails_closed_when_env_missing(tmp_path, monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    job = JobManifest.from_dict(
        {"name": "g1", "runner": "groq", "identity": "groq-free", "entrypoint": "req"}
    )
    (tmp_path / "req").mkdir()
    (tmp_path / "req" / "request.json").write_text(json.dumps({"prompt": "hi"}), encoding="utf-8")
    ident = Identity("groq-free", "groq", "label")
    assert free_api.run_job(job, tmp_path, ident, ledger=Ledger(tmp_path / "data")) == 1


@pytest.mark.parametrize(
    "runner,env_key,account,expected_url_part",
    [
        ("groq", "GROQ_API_KEY", "groq-label", "api.groq.com/openai/v1/chat/completions"),
        ("nvidia", "NVIDIA_API_KEY", "nv-label", "integrate.api.nvidia.com/v1/chat/completions"),
        ("cloudflare", "CLOUDFLARE_API_TOKEN", "acc123", "accounts/acc123/ai/run/"),
        ("cerebras", "CEREBRAS_API_KEY", "cb-label", "api.cerebras.ai/v1/chat/completions"),
        ("openrouter-free", "OPENROUTER_API_KEY", "or-label", "openrouter.ai/api/v1/chat/completions"),
        ("github-models", "GITHUB_TOKEN", "gh-label", "models.github.ai/inference/chat/completions"),
    ],
)
def test_free_api_calls_provider_and_writes_output(tmp_path, monkeypatch, runner, env_key, account, expected_url_part):
    monkeypatch.setenv(env_key, "dummy-test-key")
    job = JobManifest.from_dict(
        {"name": f"job-{runner}", "runner": runner, "identity": f"{runner}-free", "entrypoint": "req"}
    )
    (tmp_path / "req").mkdir()
    (tmp_path / "req" / "request.json").write_text(json.dumps({"prompt": "hello"}), encoding="utf-8")
    ident = Identity(f"{runner}-free", runner, account)

    seen = {}

    def fake_post(url, headers, payload):
        seen["url"] = url
        seen["auth"] = headers["Authorization"]
        seen["payload"] = payload
        return {"ok": True, "runner": runner}

    ledger = Ledger(tmp_path / "data")
    rc = free_api.run_job(job, tmp_path, ident, http_post=fake_post, ledger=ledger)
    assert rc == 0
    assert expected_url_part in seen["url"]
    assert seen["auth"] == "Bearer dummy-test-key"
    saved = json.loads((tmp_path / "req" / "output" / "response.json").read_text(encoding="utf-8"))
    assert saved["ok"] is True


def test_free_api_retries_429_and_logs_rate_limit(tmp_path, monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "dummy-test-key")
    job = JobManifest.from_dict(
        {"name": "g-retry", "runner": "groq", "identity": "groq-free", "entrypoint": "req"}
    )
    (tmp_path / "req").mkdir()
    (tmp_path / "req" / "request.json").write_text(json.dumps({"prompt": "hi"}), encoding="utf-8")
    ident = Identity("groq-free", "groq", "label")

    calls = {"n": 0}

    def flaky_post(url, headers, payload):
        calls["n"] += 1
        if calls["n"] == 1:
            raise TransientError(429, "rate limited")
        return {"ok": True}

    monkeypatch.setattr("core.api_client.BACKOFF_INITIAL", 0.0)
    ledger = Ledger(tmp_path / "data")
    assert free_api.run_job(job, tmp_path, ident, http_post=flaky_post, ledger=ledger) == 0
    assert calls["n"] == 2
    assert len(ledger.read("rate_limit.jsonl")) == 1


def test_openrouter_free_rejects_paid_model(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "dummy-test-key")
    job = JobManifest.from_dict(
        {"name": "or-paid", "runner": "openrouter-free", "identity": "or-free", "entrypoint": "req"}
    )
    (tmp_path / "req").mkdir()
    (tmp_path / "req" / "request.json").write_text(
        json.dumps({"model": "openai/gpt-4o", "prompt": "hi"}), encoding="utf-8"
    )
    ident = Identity("or-free", "openrouter-free", "or-label")
    assert free_api.run_job(job, tmp_path, ident, ledger=Ledger(tmp_path / "data")) == 1


def test_managed_colab_session_always_stops_on_exception():
    """例外が起きても finally で必ず colab stop が呼ばれること (12時間放置事故の回帰テスト)。"""
    calls = []

    def fake_run(cmd, **kwargs):
        calls.append(cmd)
        # 1st: pre-clean stop, 2nd: L4 fails (503), 3rd: T4 high-mem succeeds, 4th: finally stop
        if cmd[:3] == ["/bin/colab", "new", "--session"] and "L4" in cmd:
            return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="503 Service Unavailable")
        return subprocess.CompletedProcess(cmd, 0, stdout="READY", stderr="")

    with pytest.raises(RuntimeError, match="boom"):
        with watchdog.managed_colab_session("h3", colab_bin="/bin/colab", run_fn=fake_run) as gpu:
            assert gpu == "T4-high-mem"
            raise RuntimeError("boom")

    assert calls[-1] == ["/bin/colab", "stop", "--session", "h3"]
