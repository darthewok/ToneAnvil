"""Unit & integration tests for ToneAnvil FFmpeg DSP pipeline (`audio_dsp.py`)."""

from __future__ import annotations

import math
import struct
import wave
from pathlib import Path

import pytest

from app.services.audio_dsp import (
    AudioDSPError,
    check_ffmpeg,
    probe_audio,
    process_take,
)


def _write_test_wav(
    path: Path,
    *,
    duration_sec: float,
    sample_rate: int = 48000,
    freq_hz: float = 220.0,
    amplitude: float = 0.25,
) -> Path:
    """Generate a deterministic stereo 16-bit PCM sine wave WAV file."""
    num_frames = int(round(duration_sec * sample_rate))
    buf = bytearray()
    two_pi = 2.0 * math.pi
    for i in range(num_frames):
        t = i / sample_rate
        # Blend fundamental + 2nd harmonic so loudnorm has realistic spectral content
        val = amplitude * (0.75 * math.sin(two_pi * freq_hz * t) + 0.25 * math.sin(two_pi * freq_hz * 2.0 * t))
        sample = max(-32767, min(32767, int(round(val * 32767))))
        buf.extend(struct.pack("<hh", sample, sample))

    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(bytes(buf))
    return path


def test_check_ffmpeg_available() -> None:
    info = check_ffmpeg()
    assert info["available"] is True
    assert info["ffmpeg_path"] is not None
    assert info["ffprobe_path"] is not None
    assert info["version"] is not None
    assert info["error"] is None


def test_probe_audio_reports_metadata(tmp_path: Path) -> None:
    src = _write_test_wav(tmp_path / "tone.wav", duration_sec=4.0, sample_rate=48000, amplitude=0.2)
    info = probe_audio(src)
    assert info["sample_rate"] == 48000
    assert info["channels"] == 2
    assert abs(info["duration_sec"] - 4.0) < 0.02
    assert info["lufs_integrated"] is not None
    assert info["true_peak_db"] is not None


def test_process_take_loop_exact_duration_and_loudnorm(tmp_path: Path) -> None:
    # Input is 8.0s (6.0s target loop + 2.0s crossfade tail)
    src = _write_test_wav(tmp_path / "raw_loop.wav", duration_sec=8.0, amplitude=0.05)
    out_dir = tmp_path / "out_loop"

    res = process_take(
        input_path=src,
        output_dir=out_dir,
        stem="exploration_loop_t1",
        duration_sec=6.0,
        is_loop=True,
        crossfade_sec=2.0,
        bpm=120,
        target_lufs=-16.0,
        export_aac=True,
    )

    wav_path = Path(res["wav_path"])
    mp3_path = Path(res["mp3_path"])
    aac_path = Path(res["aac_path"])

    assert wav_path.exists() and wav_path.stat().st_size > 0
    assert mp3_path.exists() and mp3_path.stat().st_size > 0
    assert aac_path.exists() and aac_path.stat().st_size > 0

    # Exact duration check (within 10 ms)
    assert abs(res["actual_duration_sec"] - 6.0) < 0.01

    # Loudnorm target check (-16 LUFS +/- 1.5 LU, true peak <= -0.5 dBFS)
    assert abs(res["lufs_measured"] - (-16.0)) <= 1.5
    assert res["true_peak_db"] <= -0.5

    # Verify WAV format is 48 kHz stereo and MP3 is 44.1 kHz stereo
    wav_probe = probe_audio(wav_path)
    mp3_probe = probe_audio(mp3_path)
    assert wav_probe["sample_rate"] == 48000
    assert wav_probe["channels"] == 2
    assert mp3_probe["sample_rate"] == 44100
    assert mp3_probe["channels"] == 2


def test_process_take_oneshot_trim_and_pad(tmp_path: Path) -> None:
    # 1) Longer input trimmed to exact 2.5s
    src_long = _write_test_wav(tmp_path / "raw_long.wav", duration_sec=5.0, amplitude=0.35)
    res_trim = process_take(
        input_path=src_long,
        output_dir=tmp_path / "out_trim",
        stem="sfx_trim",
        duration_sec=2.5,
        is_loop=False,
        target_lufs=-14.0,
        fade_in_ms=8.0,
        fade_out_ms=80.0,
        export_aac=False,
    )
    assert Path(res_trim["wav_path"]).exists()
    assert Path(res_trim["mp3_path"]).exists()
    assert res_trim["aac_path"] is None
    assert abs(res_trim["actual_duration_sec"] - 2.5) < 0.01
    assert abs(res_trim["lufs_measured"] - (-14.0)) <= 1.5

    # 2) Shorter input padded cleanly to exact 3.0s
    src_short = _write_test_wav(tmp_path / "raw_short.wav", duration_sec=1.2, amplitude=0.25)
    res_pad = process_take(
        input_path=src_short,
        output_dir=tmp_path / "out_pad",
        stem="sfx_pad",
        duration_sec=3.0,
        is_loop=False,
        target_lufs=-16.0,
    )
    assert abs(res_pad["actual_duration_sec"] - 3.0) < 0.01


def test_process_take_missing_file_raises(tmp_path: Path) -> None:
    with pytest.raises(AudioDSPError):
        process_take(
            input_path=tmp_path / "does_not_exist.wav",
            output_dir=tmp_path / "out",
            stem="missing",
            duration_sec=2.0,
        )
