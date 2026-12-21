"""Self-contained local TangoFlux SFX worker for ToneAnvil.

Supports two execution modes seamlessly:
1. In-process mode when `tangoflux` + `torch` are installed in the backend Python.
2. Persistent subprocess worker mode using a dedicated Python venv
   (`TONEANVIL_TANGOFLUX_PYTHON`, `backend/.venv-tangoflux`, or `ACE-Music-V1-Flash-main/.venv`),
   keeping the FastAPI backend venv lean while running TangoFlux on the AMD ROCm GPU
   (or CPU fallback) and guaranteeing 100% VRAM release on idle unload.
"""

from __future__ import annotations

import asyncio
import gc
import inspect
import json
import math
import os
import random
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any, Callable

from app.config import ACE_REPO_DIR, BACKEND_DIR, TMP_DIR, WORKSPACE_ROOT

MODEL_ID = "declare-lab/TangoFlux"
SAMPLE_RATE = 44100


class TangoFluxError(Exception):
    """Raised when TangoFlux SFX generation or worker lifecycle fails."""


async def _notify(progress_cb: Callable[..., Any] | None, pct: float, msg: str) -> None:
    if progress_cb is None:
        return
    res = progress_cb(max(0.0, min(100.0, float(pct))), msg)
    if inspect.isawaitable(res):
        await res


def _discover_worker_python() -> Path | None:
    """Locate a Python interpreter that has `tangoflux` installed."""
    candidates: list[Path] = []
    env_py = os.environ.get("TONEANVIL_TANGOFLUX_PYTHON")
    if env_py:
        candidates.append(Path(env_py))
    candidates.extend(
        [
            BACKEND_DIR / ".venv-tangoflux" / "Scripts" / "python.exe",
            BACKEND_DIR / ".venv-tangoflux" / "bin" / "python",
            WORKSPACE_ROOT / "ToneAnvil" / "backend" / ".venv-tangoflux" / "Scripts" / "python.exe",
            WORKSPACE_ROOT / "ToneAnvil" / "backend" / ".venv-tangoflux" / "bin" / "python",
            ACE_REPO_DIR / ".venv" / "Scripts" / "python.exe",
            ACE_REPO_DIR / ".venv" / "bin" / "python",
        ]
    )
    for path in candidates:
        if path.exists():
            return path
    return None


def _in_process_available() -> bool:
    try:
        import tangoflux  # noqa: F401
        import torch  # noqa: F401

        return True
    except Exception:
        return False


# Subprocess server script run inside the dedicated TangoFlux venv.
# Communicates via newline-delimited JSON on stdin/stdout.
_WORKER_SCRIPT = r"""
import gc
import json
import math
import random
import sys
import traceback
from pathlib import Path

import numpy as np
import soundfile as sf
import torch
from tangoflux import TangoFluxInference

MODEL_ID = "declare-lab/TangoFlux"
SAMPLE_RATE = 44100
model = None
loaded_device = None


def resolve_device(req: str) -> str:
    req = (req or "auto").lower()
    if req == "cpu":
        return "cpu"
    if torch.cuda.is_available():
        count = torch.cuda.device_count()
        if count <= 1:
            return "cuda:0"
        # Pick the GPU with the largest VRAM (skips small integrated GPU at index 0)
        best_idx = max(range(count), key=lambda i: torch.cuda.get_device_properties(i).total_memory)
        return f"cuda:{best_idx}"
    return "cpu"


def ensure_model(device: str):
    global model, loaded_device
    dev = resolve_device(device)
    if model is not None and loaded_device == dev:
        return model, dev
    if model is not None:
        del model
        model = None
        gc.collect()
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
    model = TangoFluxInference(name=MODEL_ID, device=dev)
    loaded_device = dev
    return model, dev


def emit(obj: dict) -> None:
    sys.stdout.write(json.dumps(obj) + "\n")
    sys.stdout.flush()


emit({"event": "ready", "cuda": bool(torch.cuda.is_available())})

for raw_line in sys.stdin:
    line = raw_line.strip()
    if not line:
        continue
    try:
        cmd = json.loads(line)
        op = cmd.get("op")
        if op == "ping":
            emit({"ok": True, "cuda": bool(torch.cuda.is_available()), "loaded": model is not None, "device": loaded_device})
            continue
        if op == "unload":
            if model is not None:
                del model
                model = None
                loaded_device = None
                gc.collect()
                if torch.cuda.is_available():
                    torch.cuda.empty_cache()
            emit({"ok": True})
            continue
        if op == "quit":
            emit({"ok": True})
            break
        if op == "generate":
            prompt = str(cmd["prompt"])
            duration = float(cmd.get("duration", 2.0))
            steps = max(5, int(cmd.get("steps", 25)))
            seed = cmd.get("seed")
            device = str(cmd.get("device", "auto"))
            output_path = Path(cmd["output_path"])
            output_path.parent.mkdir(parents=True, exist_ok=True)

            if seed is None or int(seed) < 0:
                seed = random.randint(1, 2_147_483_647)
            else:
                seed = int(seed)

            emit({"event": "progress", "pct": 15.0, "msg": f"Loading TangoFlux ({resolve_device(device)})..."})
            mdl, dev = ensure_model(device)

            torch.manual_seed(seed)
            if dev == "cuda" and torch.cuda.is_available():
                torch.cuda.manual_seed_all(seed)

            gen_dur = max(1, min(30, int(math.ceil(duration))))
            emit({"event": "progress", "pct": 40.0, "msg": f"Synthesizing {gen_dur}s SFX ({steps} steps)..."})
            with torch.inference_mode():
                audio = mdl.generate(prompt, steps=steps, duration=gen_dur)

            if isinstance(audio, torch.Tensor):
                arr = audio.detach().float().cpu().numpy()
            else:
                arr = np.asarray(audio, dtype=np.float32)

            # Normalize shape to (samples, channels)
            if arr.ndim == 1:
                arr = np.stack([arr, arr], axis=-1)
            elif arr.ndim == 2:
                if arr.shape[0] in (1, 2) and arr.shape[1] > arr.shape[0]:
                    arr = arr.T
                if arr.shape[1] == 1:
                    arr = np.repeat(arr, 2, axis=1)
            elif arr.ndim == 3:
                arr = arr[0]
                if arr.shape[0] in (1, 2) and arr.shape[1] > arr.shape[0]:
                    arr = arr.T

            # Trim gently to requested duration if shorter than integer gen_dur
            target_samples = int(round(max(0.1, duration) * SAMPLE_RATE))
            if arr.shape[0] > target_samples:
                arr = arr[:target_samples]

            arr = np.clip(arr, -1.0, 1.0)
            sf.write(str(output_path), arr, SAMPLE_RATE, subtype="PCM_24")
            actual_dur = round(arr.shape[0] / float(SAMPLE_RATE), 4)
            emit({
                "ok": True,
                "audio_path": str(output_path),
                "seed": seed,
                "duration_sec": actual_dur,
                "sample_rate": SAMPLE_RATE,
                "resolved_device": dev,
            })
            continue
        emit({"ok": False, "error": f"Unknown op: {op}"})
    except Exception as exc:
        emit({"ok": False, "error": f"{exc}", "trace": traceback.format_exc()})
"""


class TangoFluxWorker:
    """Lazy-loading local TangoFlux SFX generator with idle VRAM unload."""

    def __init__(self, device: str = "auto", idle_timeout_sec: int = 120) -> None:
        self._device = self._normalize_device(device)
        self._idle_timeout_sec = max(10, int(idle_timeout_sec))
        self._lock = threading.Lock()
        self._idle_timer: threading.Timer | None = None

        # In-process state
        self._model: Any = None
        self._loaded_device: str | None = None

        # Subprocess state
        self._proc: subprocess.Popen[str] | None = None
        self._probe_cache: dict[str, Any] | None = None

    @staticmethod
    def _normalize_device(device: str) -> str:
        d = (device or "auto").strip().lower()
        if d in ("auto", "cuda", "cpu"):
            return d
        if d == "rocm":
            return "cuda"
        return "auto"

    def set_device(self, device: str) -> None:
        new_dev = self._normalize_device(device)
        if new_dev == self._device:
            return
        with self._lock:
            if new_dev != self._device:
                self._device = new_dev
                self._probe_cache = None
                self._unload_locked()

    def _reset_idle_timer(self) -> None:
        if self._idle_timer is not None:
            self._idle_timer.cancel()
        timer = threading.Timer(self._idle_timeout_sec, self.unload)
        timer.daemon = True
        timer.start()
        self._idle_timer = timer

    def _probe_subprocess_env(self, py_path: Path) -> dict[str, Any]:
        if self._probe_cache is not None and self._probe_cache.get("python") == str(py_path):
            return self._probe_cache
        code = (
            "import json, torch, tangoflux; "
            "print(json.dumps({'ok': True, 'cuda': bool(torch.cuda.is_available())}))"
        )
        env = os.environ.copy()
        env.setdefault("HIP_VISIBLE_DEVICES", "1")
        try:
            proc = subprocess.run(
                [str(py_path), "-c", code],
                capture_output=True,
                text=True,
                timeout=20,
                check=False,
                env=env,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                last = proc.stdout.strip().splitlines()[-1]
                data = json.loads(last)
                res = {"ok": bool(data.get("ok")), "cuda": bool(data.get("cuda")), "python": str(py_path), "error": None}
            else:
                err = (proc.stderr or proc.stdout or "tangoflux import failed").strip().splitlines()
                res = {"ok": False, "cuda": False, "python": str(py_path), "error": err[-1] if err else "import failed"}
        except Exception as exc:
            res = {"ok": False, "cuda": False, "python": str(py_path), "error": str(exc)}
        self._probe_cache = res
        return res

    def _resolve_device_str(self, has_cuda: bool) -> str:
        if self._device == "cpu":
            return "cpu"
        if self._device == "cuda":
            return "cuda" if has_cuda else "cpu"
        return "cuda" if has_cuda else "cpu"

    def health(self) -> dict[str, Any]:
        """Return graceful health status without forcing model download/load."""
        if _in_process_available():
            import torch

            has_cuda = bool(torch.cuda.is_available())
            return {
                "available": True,
                "loaded": self._model is not None,
                "device": self._device,
                "resolved_device": self._loaded_device or self._resolve_device_str(has_cuda),
                "model_id": MODEL_ID,
                "error": None,
            }

        py_path = _discover_worker_python()
        if py_path is None:
            return {
                "available": False,
                "loaded": False,
                "device": self._device,
                "resolved_device": "cpu",
                "model_id": MODEL_ID,
                "error": "TangoFlux environment not found (set TONEANVIL_TANGOFLUX_PYTHON or install tangoflux).",
            }

        probe = self._probe_subprocess_env(py_path)
        loaded = self._proc is not None and self._proc.poll() is None
        return {
            "available": bool(probe["ok"]),
            "loaded": loaded,
            "device": self._device,
            "resolved_device": self._loaded_device or self._resolve_device_str(bool(probe["cuda"])),
            "model_id": MODEL_ID,
            "error": probe["error"],
        }

    def _unload_locked(self) -> None:
        if self._idle_timer is not None:
            self._idle_timer.cancel()
            self._idle_timer = None

        if self._model is not None:
            del self._model
            self._model = None
            self._loaded_device = None
            gc.collect()
            try:
                import torch

                if torch.cuda.is_available():
                    torch.cuda.empty_cache()
            except Exception:
                pass

        if self._proc is not None:
            try:
                if self._proc.poll() is None and self._proc.stdin:
                    self._proc.stdin.write(json.dumps({"op": "quit"}) + "\n")
                    self._proc.stdin.flush()
                    self._proc.wait(timeout=5)
            except Exception:
                try:
                    self._proc.kill()
                except Exception:
                    pass
            finally:
                self._proc = None
                self._loaded_device = None

    def unload(self) -> None:
        """Unload TangoFlux weights and release GPU VRAM."""
        with self._lock:
            self._unload_locked()

    def _read_worker_log_tail(self, lines: int = 12) -> str:
        log_path = TMP_DIR / "tangoflux_worker.log"
        if not log_path.exists():
            return ""
        try:
            content = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
            return "\n".join(content[-lines:]).strip()
        except Exception:
            return ""

    def _ensure_subprocess_locked(self, py_path: Path) -> subprocess.Popen[str]:
        if self._proc is not None and self._proc.poll() is None:
            return self._proc
        TMP_DIR.mkdir(parents=True, exist_ok=True)
        log_path = TMP_DIR / "tangoflux_worker.log"
        stderr_file = open(log_path, "a", encoding="utf-8", errors="replace")
        env = os.environ.copy()
        env.setdefault("HIP_VISIBLE_DEVICES", "1")
        env.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")
        env.setdefault("TOKENIZERS_PARALLELISM", "false")
        try:
            self._proc = subprocess.Popen(
                [str(py_path), "-u", "-c", _WORKER_SCRIPT],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=stderr_file,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                env=env,
            )
        finally:
            stderr_file.close()

        assert self._proc.stdout is not None
        ready_line = self._proc.stdout.readline()
        if not ready_line:
            err = self._read_worker_log_tail()
            self._proc = None
            raise TangoFluxError(f"TangoFlux worker failed to start: {err}")
        try:
            ready_msg = json.loads(ready_line)
            if ready_msg.get("event") != "ready":
                raise TangoFluxError(f"Unexpected TangoFlux worker startup reply: {ready_line}")
        except json.JSONDecodeError as exc:
            err = self._read_worker_log_tail()
            self._proc = None
            raise TangoFluxError(f"Invalid TangoFlux worker reply: {ready_line} | {err}") from exc
        return self._proc

    def _generate_in_process(
        self,
        *,
        prompt: str,
        duration: float,
        steps: int,
        seed: int | None,
        output_path: Path,
    ) -> dict[str, Any]:
        import numpy as np
        import soundfile as sf
        import torch
        from tangoflux import TangoFluxInference

        with self._lock:
            dev = self._resolve_device_str(bool(torch.cuda.is_available()))
            if self._model is None or self._loaded_device != dev:
                self._unload_locked()
                self._model = TangoFluxInference(name=MODEL_ID, device=dev)
                self._loaded_device = dev

            use_seed = random.randint(1, 2_147_483_647) if (seed is None or seed < 0) else int(seed)
            torch.manual_seed(use_seed)
            if dev == "cuda" and torch.cuda.is_available():
                torch.cuda.manual_seed_all(use_seed)

            gen_dur = max(1, min(30, int(math.ceil(duration))))
            eff_steps = max(5, int(steps))
            with torch.inference_mode():
                audio = self._model.generate(prompt, steps=eff_steps, duration=gen_dur)

            arr = audio.detach().float().cpu().numpy() if isinstance(audio, torch.Tensor) else np.asarray(audio, dtype=np.float32)
            if arr.ndim == 1:
                arr = np.stack([arr, arr], axis=-1)
            elif arr.ndim == 2:
                if arr.shape[0] in (1, 2) and arr.shape[1] > arr.shape[0]:
                    arr = arr.T
                if arr.shape[1] == 1:
                    arr = np.repeat(arr, 2, axis=1)
            elif arr.ndim == 3:
                arr = arr[0]
                if arr.shape[0] in (1, 2) and arr.shape[1] > arr.shape[0]:
                    arr = arr.T

            target_samples = int(round(max(0.1, duration) * SAMPLE_RATE))
            if arr.shape[0] > target_samples:
                arr = arr[:target_samples]

            output_path.parent.mkdir(parents=True, exist_ok=True)
            sf.write(str(output_path), np.clip(arr, -1.0, 1.0), SAMPLE_RATE, subtype="PCM_24")
            self._reset_idle_timer()

            return {
                "audio_path": str(output_path),
                "seed": use_seed,
                "duration_sec": round(arr.shape[0] / float(SAMPLE_RATE), 4),
                "sample_rate": SAMPLE_RATE,
            }

    def _generate_via_subprocess(
        self,
        *,
        py_path: Path,
        prompt: str,
        duration: float,
        steps: int,
        seed: int | None,
        output_path: Path,
        on_progress: Callable[[float, str], None] | None,
    ) -> dict[str, Any]:
        with self._lock:
            proc = self._ensure_subprocess_locked(py_path)
            assert proc.stdin is not None and proc.stdout is not None
            req = {
                "op": "generate",
                "prompt": prompt,
                "duration": float(duration),
                "steps": max(5, int(steps)),
                "seed": seed,
                "device": self._device,
                "output_path": str(output_path),
            }
            proc.stdin.write(json.dumps(req) + "\n")
            proc.stdin.flush()

            while True:
                line = proc.stdout.readline()
                if not line:
                    err = self._read_worker_log_tail()
                    self._proc = None
                    raise TangoFluxError(f"TangoFlux worker exited unexpectedly: {err}")
                msg = json.loads(line)
                if msg.get("event") == "progress":
                    if on_progress:
                        on_progress(float(msg.get("pct", 50.0)), str(msg.get("msg", "Generating SFX...")))
                    continue
                if not msg.get("ok"):
                    raise TangoFluxError(msg.get("error") or "TangoFlux generation failed")
                self._loaded_device = msg.get("resolved_device") or self._loaded_device
                self._reset_idle_timer()
                return {
                    "audio_path": str(msg["audio_path"]),
                    "seed": msg.get("seed"),
                    "duration_sec": float(msg["duration_sec"]),
                    "sample_rate": int(msg.get("sample_rate", SAMPLE_RATE)),
                }

    async def generate(
        self,
        *,
        prompt: str,
        duration: float = 2.0,
        steps: int = 5,
        seed: int | None = None,
        output_path: Path,
        progress_cb: Callable[..., Any] | None = None,
        cancel_event: asyncio.Event | None = None,
    ) -> dict[str, Any]:
        """Generate a local SFX WAV file via TangoFlux."""
        output_path = Path(output_path)
        if not prompt or not prompt.strip():
            raise TangoFluxError("prompt is required for TangoFlux generation")
        if cancel_event is not None and cancel_event.is_set():
            raise TangoFluxError("Generation cancelled by user")

        await _notify(progress_cb, 5.0, "Preparing TangoFlux SFX engine...")

        if _in_process_available():
            result = await asyncio.to_thread(
                self._generate_in_process,
                prompt=prompt.strip(),
                duration=float(duration),
                steps=int(steps),
                seed=seed,
                output_path=output_path,
            )
        else:
            py_path = _discover_worker_python()
            if py_path is None:
                raise TangoFluxError(
                    "TangoFlux is not installed. Configure TONEANVIL_TANGOFLUX_PYTHON or install tangoflux."
                )
            loop = asyncio.get_running_loop()

            def _thread_progress(pct: float, msg: str) -> None:
                if progress_cb is not None:
                    asyncio.run_coroutine_threadsafe(_notify(progress_cb, pct, msg), loop)

            result = await asyncio.to_thread(
                self._generate_via_subprocess,
                py_path=py_path,
                prompt=prompt.strip(),
                duration=float(duration),
                steps=int(steps),
                seed=seed,
                output_path=output_path,
                on_progress=_thread_progress,
            )

        if cancel_event is not None and cancel_event.is_set():
            raise TangoFluxError("Generation cancelled by user")

        await _notify(progress_cb, 100.0, "TangoFlux SFX ready")
        return result


_SINGLETON_LOCK = threading.Lock()
_SINGLETON_WORKER: TangoFluxWorker | None = None


def get_tangoflux_worker(device: str = "auto") -> TangoFluxWorker:
    """Return the shared TangoFluxWorker singleton, updating its device if requested."""
    global _SINGLETON_WORKER
    with _SINGLETON_LOCK:
        if _SINGLETON_WORKER is None:
            _SINGLETON_WORKER = TangoFluxWorker(device=device)
        else:
            _SINGLETON_WORKER.set_device(device)
        return _SINGLETON_WORKER
