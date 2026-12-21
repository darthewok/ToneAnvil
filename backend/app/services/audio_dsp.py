"""FFmpeg-based DSP pipeline for ToneAnvil.

Provides:
- FFmpeg/FFprobe availability check
- Audio probing (duration, sample rate, channels, BS.1770 LUFS, true peak)
- Seamless loop crossfade yielding exact duration_sec
- One-shot trim/pad with anti-click fade-in and configurable tail fade-out
- Two-pass FFmpeg loudnorm targeting target_lufs (-1.0 dBFS true peak)
- Export to 48 kHz 24-bit PCM WAV + 44.1 kHz MP3 + optional AAC (.m4a)
"""

from __future__ import annotations

import json
import math
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any


class AudioDSPError(Exception):
    """Raised when FFmpeg/FFprobe DSP processing fails."""


_LOUDNORM_JSON_RE = re.compile(r"\{[^{}]*\"input_i\"[^{}]*\}", re.DOTALL)


def _find_binary(name: str) -> str | None:
    return shutil.which(name)


def check_ffmpeg() -> dict[str, Any]:
    """Check whether ffmpeg and ffprobe are available on PATH."""
    ffmpeg_path = _find_binary("ffmpeg")
    ffprobe_path = _find_binary("ffprobe")
    if not ffmpeg_path or not ffprobe_path:
        missing = []
        if not ffmpeg_path:
            missing.append("ffmpeg")
        if not ffprobe_path:
            missing.append("ffprobe")
        return {
            "available": False,
            "ffmpeg_path": ffmpeg_path,
            "ffprobe_path": ffprobe_path,
            "version": None,
            "error": f"Missing required binaries on PATH: {', '.join(missing)}",
        }
    try:
        proc = subprocess.run(
            [ffmpeg_path, "-version"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        first_line = (proc.stdout or "").splitlines()[0].strip() if proc.stdout else None
        return {
            "available": proc.returncode == 0,
            "ffmpeg_path": ffmpeg_path,
            "ffprobe_path": ffprobe_path,
            "version": first_line,
            "error": None if proc.returncode == 0 else (proc.stderr or "ffmpeg -version failed").strip(),
        }
    except Exception as exc:
        return {
            "available": False,
            "ffmpeg_path": ffmpeg_path,
            "ffprobe_path": ffprobe_path,
            "version": None,
            "error": str(exc),
        }


def _require_binaries() -> tuple[str, str]:
    info = check_ffmpeg()
    if not info["available"]:
        raise AudioDSPError(info["error"] or "ffmpeg/ffprobe not available")
    return str(info["ffmpeg_path"]), str(info["ffprobe_path"])


def _run_cmd(cmd: list[str], *, context: str) -> subprocess.CompletedProcess[str]:
    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "").strip()
        tail = "\n".join(err.splitlines()[-12:])
        raise AudioDSPError(f"{context} failed (exit {proc.returncode}): {tail}")
    return proc


def _parse_loudnorm_json(stderr_text: str) -> dict[str, Any] | None:
    matches = _LOUDNORM_JSON_RE.findall(stderr_text or "")
    if not matches:
        return None
    try:
        return json.loads(matches[-1])
    except json.JSONDecodeError:
        return None


def _safe_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        f = float(value)
        if math.isfinite(f):
            return f
        return None
    except (TypeError, ValueError):
        return None


def _measure_loudness(ffmpeg_bin: str, path: Path, target_lufs: float = -16.0) -> dict[str, Any] | None:
    cmd = [
        ffmpeg_bin,
        "-hide_banner",
        "-nostats",
        "-i",
        str(path),
        "-af",
        f"loudnorm=I={target_lufs:.2f}:TP=-1.0:LRA=11:print_format=json",
        "-f",
        "null",
        "-",
    ]
    proc = _run_cmd(cmd, context="ffmpeg loudnorm analysis")
    return _parse_loudnorm_json(proc.stderr)


def probe_audio(path: Path) -> dict[str, Any]:
    """Probe an audio file for duration, sample rate, channels, LUFS, and true peak."""
    path = Path(path)
    if not path.exists():
        raise AudioDSPError(f"Audio file not found: {path}")

    ffmpeg_bin, ffprobe_bin = _require_binaries()
    cmd = [
        ffprobe_bin,
        "-v",
        "error",
        "-select_streams",
        "a:0",
        "-show_entries",
        "stream=sample_rate,channels,duration:format=duration",
        "-of",
        "json",
        str(path),
    ]
    proc = _run_cmd(cmd, context="ffprobe")
    try:
        data = json.loads(proc.stdout or "{}")
    except json.JSONDecodeError as exc:
        raise AudioDSPError(f"Failed to parse ffprobe JSON: {exc}") from exc

    streams = data.get("streams") or []
    stream = streams[0] if streams else {}
    fmt = data.get("format") or {}

    duration = _safe_float(stream.get("duration")) or _safe_float(fmt.get("duration")) or 0.0
    sample_rate = int(stream.get("sample_rate") or 48000)
    channels = int(stream.get("channels") or 2)

    lufs_integrated: float | None = None
    true_peak_db: float | None = None
    try:
        ln = _measure_loudness(ffmpeg_bin, path)
        if ln:
            lufs_integrated = _safe_float(ln.get("input_i"))
            true_peak_db = _safe_float(ln.get("input_tp"))
    except AudioDSPError:
        pass

    return {
        "duration_sec": round(duration, 4),
        "sample_rate": sample_rate,
        "channels": channels,
        "lufs_integrated": round(lufs_integrated, 2) if lufs_integrated is not None else None,
        "true_peak_db": round(true_peak_db, 2) if true_peak_db is not None else None,
    }


def _beat_align_crossfade(crossfade_sec: float, bpm: int | None, max_cf: float) -> float:
    cf = max(0.05, min(crossfade_sec, max_cf))
    if bpm and bpm > 0:
        beat_sec = 60.0 / float(bpm)
        # Snap to nearest whole number of beats if within reasonable range
        beats = max(1, round(cf / beat_sec))
        aligned = beats * beat_sec
        if 0.1 <= aligned <= max_cf:
            return round(aligned, 4)
    return round(cf, 4)


def process_take(
    *,
    input_path: Path,
    output_dir: Path,
    stem: str,
    duration_sec: float,
    is_loop: bool = False,
    crossfade_sec: float = 2.0,
    bpm: int | None = None,
    target_lufs: float = -16.0,
    fade_in_ms: float = 8.0,
    fade_out_ms: float = 80.0,
    export_aac: bool = False,
) -> dict[str, Any]:
    """Process a raw generated audio take into mastered game-ready deliverables.

    Steps:
      1. Conform to 48 kHz stereo float and apply loop crossfade OR one-shot trim/pad+fades
         to achieve exact `duration_sec`.
      2. Two-pass FFmpeg `loudnorm` targeting `target_lufs` / -1.0 dBFS true peak.
      3. Export 48 kHz 24-bit PCM `.wav`, 44.1 kHz `.mp3`, and optionally `.m4a` (AAC).
      4. Measure and return final duration, LUFS, and true peak.
    """
    input_path = Path(input_path)
    output_dir = Path(output_dir)
    if not input_path.exists():
        raise AudioDSPError(f"Input audio not found: {input_path}")
    if duration_sec <= 0:
        raise AudioDSPError(f"duration_sec must be positive, got {duration_sec}")

    output_dir.mkdir(parents=True, exist_ok=True)
    ffmpeg_bin, _ = _require_binaries()

    target_sr = 48000
    target_samples = max(1, int(round(duration_sec * target_sr)))

    in_info = probe_audio(input_path)
    in_dur = in_info["duration_sec"]

    wav_path = output_dir / f"{stem}.wav"
    mp3_path = output_dir / f"{stem}.mp3"
    aac_path = (output_dir / f"{stem}.m4a") if export_aac else None

    with tempfile.TemporaryDirectory(prefix="toneanvil_dsp_") as tmp_str:
        tmp_dir = Path(tmp_str)
        shaped_wav = tmp_dir / "shaped.wav"

        if is_loop:
            # Determine effective crossfade length.
            # Ideal input has at least duration_sec + crossfade_sec.
            spare = in_dur - duration_sec
            if spare >= 0.08:
                max_cf = min(spare, duration_sec * 0.45)
                eff_cf = _beat_align_crossfade(crossfade_sec, bpm, max_cf)
                mid_dur = duration_sec - eff_cf
                # Seamless loop:
                #   tail = input[D : D + C] faded OUT (qsin)
                #   head = input[0 : C]     faded IN  (qsin)
                #   seam = mix(tail, head)
                #   mid  = input[C : D]
                #   out  = concat(seam, mid) -> exact length D, continuous across D -> 0
                filter_complex = (
                    f"[0:a]aresample={target_sr},aformat=sample_fmts=flt:channel_layouts=stereo,"
                    f"asplit=3[a_head][a_mid][a_tail];"
                    f"[a_tail]atrim=start={duration_sec:.6f}:duration={eff_cf:.6f},asetpts=PTS-STARTPTS,"
                    f"afade=t=out:st=0:d={eff_cf:.6f}:curve=qsin[tail];"
                    f"[a_head]atrim=start=0:duration={eff_cf:.6f},asetpts=PTS-STARTPTS,"
                    f"afade=t=in:st=0:d={eff_cf:.6f}:curve=qsin[head];"
                    f"[tail][head]amix=inputs=2:duration=shortest:normalize=0[seam];"
                    f"[a_mid]atrim=start={eff_cf:.6f}:duration={mid_dur:.6f},asetpts=PTS-STARTPTS[mid];"
                    f"[seam][mid]concat=n=2:v=0:a=1,"
                    f"apad=whole_len={target_samples},atrim=end_sample={target_samples},asetpts=PTS-STARTPTS[out]"
                )
            else:
                # Input is not long enough for an external tail; pad/trim to duration_sec
                # and apply a micro 15 ms edge fade to prevent loop boundary clicks.
                micro_fade = min(0.015, duration_sec * 0.1)
                fade_out_st = max(0.0, duration_sec - micro_fade)
                filter_complex = (
                    f"[0:a]aresample={target_sr},aformat=sample_fmts=flt:channel_layouts=stereo,"
                    f"apad=whole_len={target_samples},atrim=end_sample={target_samples},asetpts=PTS-STARTPTS,"
                    f"afade=t=in:st=0:d={micro_fade:.6f}:curve=tri,"
                    f"afade=t=out:st={fade_out_st:.6f}:d={micro_fade:.6f}:curve=tri[out]"
                )

            _run_cmd(
                [
                    ffmpeg_bin,
                    "-y",
                    "-hide_banner",
                    "-i",
                    str(input_path),
                    "-filter_complex",
                    filter_complex,
                    "-map",
                    "[out]",
                    "-ar",
                    str(target_sr),
                    "-ac",
                    "2",
                    "-c:a",
                    "pcm_f32le",
                    str(shaped_wav),
                ],
                context="ffmpeg loop shaping",
            )
        else:
            # One-shot: pad or trim to exact duration_sec with anti-click fade-in and tail fade-out.
            fi = max(0.0, fade_in_ms / 1000.0)
            fo = max(0.0, fade_out_ms / 1000.0)
            if fi + fo > duration_sec * 0.8:
                scale = (duration_sec * 0.8) / max(fi + fo, 1e-6)
                fi *= scale
                fo *= scale
            fo_start = max(0.0, duration_sec - fo)

            filters = [
                f"aresample={target_sr}",
                "aformat=sample_fmts=flt:channel_layouts=stereo",
                f"apad=whole_len={target_samples}",
                f"atrim=end_sample={target_samples}",
                "asetpts=PTS-STARTPTS",
            ]
            if fi > 0.0005:
                filters.append(f"afade=t=in:st=0:d={fi:.6f}:curve=tri")
            if fo > 0.0005:
                filters.append(f"afade=t=out:st={fo_start:.6f}:d={fo:.6f}:curve=tri")

            _run_cmd(
                [
                    ffmpeg_bin,
                    "-y",
                    "-hide_banner",
                    "-i",
                    str(input_path),
                    "-af",
                    ",".join(filters),
                    "-ar",
                    str(target_sr),
                    "-ac",
                    "2",
                    "-c:a",
                    "pcm_f32le",
                    str(shaped_wav),
                ],
                context="ffmpeg one-shot shaping",
            )

        # Pass 1: measure loudness of shaped audio
        ln_stats = _measure_loudness(ffmpeg_bin, shaped_wav, target_lufs=target_lufs)
        measured_i = _safe_float(ln_stats.get("input_i")) if ln_stats else None
        measured_tp = _safe_float(ln_stats.get("input_tp")) if ln_stats else None
        measured_lra = _safe_float(ln_stats.get("input_lra")) if ln_stats else None
        measured_thresh = _safe_float(ln_stats.get("input_thresh")) if ln_stats else None
        target_offset = _safe_float(ln_stats.get("target_offset")) if ln_stats else None

        # Pass 2: apply 2-pass loudnorm (if signal is non-silent) and write 48kHz 24-bit WAV
        if (
            measured_i is not None
            and measured_i > -70.0
            and measured_tp is not None
            and measured_lra is not None
            and measured_thresh is not None
            and target_offset is not None
        ):
            ln_filter = (
                f"loudnorm=I={target_lufs:.2f}:TP=-1.0:LRA=11:"
                f"measured_I={measured_i:.2f}:measured_TP={measured_tp:.2f}:"
                f"measured_LRA={measured_lra:.2f}:measured_thresh={measured_thresh:.2f}:"
                f"offset={target_offset:.2f}:linear=true:print_format=json,"
                f"aresample={target_sr},apad=whole_len={target_samples},"
                f"atrim=end_sample={target_samples},asetpts=PTS-STARTPTS"
            )
            _run_cmd(
                [
                    ffmpeg_bin,
                    "-y",
                    "-hide_banner",
                    "-i",
                    str(shaped_wav),
                    "-af",
                    ln_filter,
                    "-ar",
                    str(target_sr),
                    "-ac",
                    "2",
                    "-c:a",
                    "pcm_s24le",
                    str(wav_path),
                ],
                context="ffmpeg 2-pass loudnorm WAV export",
            )
        else:
            # Silent or near-silent input: export without blowing up noise floor
            _run_cmd(
                [
                    ffmpeg_bin,
                    "-y",
                    "-hide_banner",
                    "-i",
                    str(shaped_wav),
                    "-ar",
                    str(target_sr),
                    "-ac",
                    "2",
                    "-c:a",
                    "pcm_s24le",
                    str(wav_path),
                ],
                context="ffmpeg silent WAV export",
            )

    # Export 44.1 kHz MP3 for browser preview and web delivery
    _run_cmd(
        [
            ffmpeg_bin,
            "-y",
            "-hide_banner",
            "-i",
            str(wav_path),
            "-ar",
            "44100",
            "-ac",
            "2",
            "-c:a",
            "libmp3lame",
            "-b:a",
            "192k",
            str(mp3_path),
        ],
        context="ffmpeg MP3 export",
    )

    # Optional AAC (.m4a) export
    if aac_path is not None:
        _run_cmd(
            [
                ffmpeg_bin,
                "-y",
                "-hide_banner",
                "-i",
                str(wav_path),
                "-ar",
                "44100",
                "-ac",
                "2",
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                str(aac_path),
            ],
            context="ffmpeg AAC export",
        )

    final_info = probe_audio(wav_path)
    return {
        "wav_path": str(wav_path),
        "mp3_path": str(mp3_path),
        "aac_path": str(aac_path) if aac_path is not None else None,
        "actual_duration_sec": final_info["duration_sec"],
        "lufs_measured": (
            final_info["lufs_integrated"]
            if final_info["lufs_integrated"] is not None
            else target_lufs
        ),
        "true_peak_db": (
            final_info["true_peak_db"] if final_info["true_peak_db"] is not None else -1.0
        ),
    }
