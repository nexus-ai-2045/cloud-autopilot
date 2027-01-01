"""Colab セッションの自動停止 (watchdog) と GPU フォールバック管理。

過去の事故 (2026-12-24):
- `colab exec` の WebSocket が途中で切れて確認コマンドが固まり、
  Colab GPU セッションが約 12 時間放置されて ~28 compute units を消費した。
- 対策: セッション作成〜実行を必ず `ColabSessionGuard` (context manager) で囲み、
  正常終了・例外・タイムアウトのいずれでも `finally` で `colab stop` を実行する。
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from contextlib import contextmanager
from typing import Callable, Iterator, Sequence

DEFAULT_GPU_CHAIN: tuple[tuple[str, bool], ...] = (
    ("L4", False),
    ("T4", True),
    ("T4", False),
)


class ColabSessionError(RuntimeError):
    """Colab セッションの確保または実行に失敗した。"""


def stop_session(
    session: str,
    *,
    colab_bin: str | None = None,
    run_fn: Callable[..., subprocess.CompletedProcess] = subprocess.run,
) -> bool:
    """指定セッションを停止する。停止コマンドが成功すれば True。"""
    exe = colab_bin or shutil.which("colab")
    if not exe:
        return False
    try:
        proc = run_fn(
            [exe, "stop", "--session", session],
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        return proc.returncode == 0
    except Exception:
        return False


def allocate_session(
    session: str,
    *,
    gpu_chain: Sequence[tuple[str, bool]] = DEFAULT_GPU_CHAIN,
    colab_bin: str | None = None,
    run_fn: Callable[..., subprocess.CompletedProcess] = subprocess.run,
) -> str:
    """GPU 候補を順に試し、確保できたラベル (例: 'L4', 'T4-high-mem') を返す。"""
    exe = colab_bin or shutil.which("colab")
    if not exe:
        raise ColabSessionError("colab CLI が見つからない (`uv tool install google-colab-cli`)")

    # 既存の同名セッションが残っていれば先に掃除
    stop_session(session, colab_bin=exe, run_fn=run_fn)

    errors: list[str] = []
    for gpu, high_mem in gpu_chain:
        cmd = [exe, "new", "--session", session, "--gpu", gpu]
        if high_mem:
            cmd.append("--high-mem")
        label = f"{gpu}-high-mem" if high_mem else gpu
        try:
            proc = run_fn(cmd, capture_output=True, text=True, timeout=120, check=False)
        except subprocess.TimeoutExpired:
            errors.append(f"{label}: timeout")
            continue
        if proc.returncode == 0:
            return label
        detail = ((proc.stderr or "") + (proc.stdout or "")).strip().splitlines()
        errors.append(f"{label}: {detail[-1] if detail else f'rc={proc.returncode}'}")

    raise ColabSessionError(f"全 GPU 候補の確保に失敗: {'; '.join(errors)}")


@contextmanager
def managed_colab_session(
    session: str,
    *,
    gpu_chain: Sequence[tuple[str, bool]] = DEFAULT_GPU_CHAIN,
    colab_bin: str | None = None,
    run_fn: Callable[..., subprocess.CompletedProcess] = subprocess.run,
) -> Iterator[str]:
    """Colab GPU セッションを確保し、ブロック終了時に必ず `colab stop` する。"""
    label = allocate_session(session, gpu_chain=gpu_chain, colab_bin=colab_bin, run_fn=run_fn)
    try:
        yield label
    finally:
        stopped = stop_session(session, colab_bin=colab_bin, run_fn=run_fn)
        if not stopped:
            print(
                f"[watchdog] WARNING: colab stop --session {session} が失敗しました。手動で `colab sessions` を確認してください。",
                file=sys.stderr,
            )
