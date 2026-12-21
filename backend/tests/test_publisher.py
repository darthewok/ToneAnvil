"""Tests for Local Deliverables Folder Publisher and ZIP pack export."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

from sqlmodel import Session

from app.db import AudioAsset, AudioTake, get_engine


def test_publish_local_folder_and_zip(client, test_env):
    proj = client.post("/api/projects", json={"name": "Emberveil Pack"}).json()
    pid = proj["id"]
    assets = proj["assets"]

    music_asset = next(a for a in assets if a["category"] == "exploration_loop")
    combat_asset = next(a for a in assets if a["category"] == "combat_loop")
    fanfare_asset = next(a for a in assets if a["category"] == "fanfare")
    cue_asset = next(a for a in assets if a["category"] == "transition")
    sfx_asset = next(a for a in assets if a["category"] == "sfx")

    media_dir = Path(test_env["data_dir"]) / "sample_media"
    media_dir.mkdir(parents=True, exist_ok=True)

    with Session(get_engine()) as session:
        for asset, abc in (
            (music_asset, "X:1\nT:Exploration Loop\nM:4/4\nK:D\nD2 F2 A2 d2|\n"),
            (combat_asset, "X:1\nT:Combat Loop\nM:4/4\nK:Dm\nD2 F2 A2 c2|\n"),
            (fanfare_asset, "X:1\nT:Level Up Fanfare\nM:4/4\nK:D\nD2 F2 A2 d4|\n"),
            (cue_asset, "X:1\nT:Area Transition\nM:4/4\nK:F\nF2 A2 c2 f2|\n"),
            (sfx_asset, ""),
        ):
            w = media_dir / f"{asset['slug']}.wav"
            m = media_dir / f"{asset['slug']}.mp3"
            w.write_bytes(b"RIFF\x24\x00\x00\x00WAVEfmt ")
            m.write_bytes(b"ID3\x03\x00\x00\x00\x00\x00\x00")
            take = AudioTake(
                asset_id=asset["id"],
                take_number=1,
                engine_used=asset["engine"],
                seed=123,
                abc_score=abc,
                wav_path=str(w),
                mp3_path=str(m),
                actual_duration_sec=asset["duration_sec"],
                lufs_measured=-16.0,
                true_peak_db=-1.0,
                is_selected=True,
            )
            session.add(take)
            session.flush()
            db_asset = session.get(AudioAsset, asset["id"])
            assert db_asset is not None
            db_asset.selected_take_id = take.id
            db_asset.status = "ready"
            session.add(db_asset)
        session.commit()

    custom_export = Path(test_env["exports_dir"]) / "emberveil-custom"
    pub = client.post(
        f"/api/projects/{pid}/publish",
        json={"export_dir": str(custom_export)},
    )
    assert pub.status_code == 200
    res = pub.json()
    assert res["asset_count"] == 5
    assert (custom_export / "music" / f"{music_asset['slug']}.wav").exists()
    assert (custom_export / "music" / f"{music_asset['slug']}.mp3").exists()
    assert (custom_export / "music" / f"{combat_asset['slug']}.wav").exists()
    assert (custom_export / "cues" / f"{fanfare_asset['slug']}.wav").exists()
    assert (custom_export / "cues" / f"{cue_asset['slug']}.wav").exists()
    assert (custom_export / "sfx" / f"{sfx_asset['slug']}.wav").exists()
    assert (custom_export / "scores" / f"{music_asset['slug']}.abc").exists()
    assert (custom_export / "scores" / f"{cue_asset['slug']}.abc").exists()
    assert (custom_export / "style_bible.json").exists()
    assert (custom_export / "audio_manifest.json").exists()

    manifest = json.loads((custom_export / "audio_manifest.json").read_text(encoding="utf-8"))
    assert manifest["generator"] == "ToneAnvil"
    assert manifest["project"]["slug"] == "emberveil-pack"
    exported_music = next(a for a in manifest["assets"] if a["slug"] == music_asset["slug"])
    assert exported_music["files"]["wav"] == f"music/{music_asset['slug']}.wav"
    assert exported_music["files"]["abc"] == f"scores/{music_asset['slug']}.abc"
    assert "implementation_notes" in exported_music

    # Verify ZIP download endpoint
    zip_resp = client.get(f"/api/projects/{pid}/export-zip")
    assert zip_resp.status_code == 200
    assert zip_resp.headers["content-type"] == "application/zip"
    zip_file = Path(test_env["root"]) / "downloaded.zip"
    zip_file.write_bytes(zip_resp.content)
    with zipfile.ZipFile(zip_file, "r") as zf:
        names = zf.namelist()
        assert any(n.endswith("audio_manifest.json") for n in names)
        assert any(n.endswith("style_bible.json") for n in names)
        assert any(n.endswith(f"music/{music_asset['slug']}.wav") for n in names)
        assert any(n.endswith(f"scores/{music_asset['slug']}.abc") for n in names)
