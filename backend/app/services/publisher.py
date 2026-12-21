"""Local deliverables folder publisher and ZIP exporter for ToneAnvil."""

from __future__ import annotations

import json
import shutil
import zipfile
from pathlib import Path
from typing import Any, Optional

from sqlmodel import Session, select

from app.config import default_project_export_dir
from app.db import AudioAsset, AudioTake, Project, utc_now


def _category_folder(category: str) -> str:
    cat = (category or "").lower()
    if cat in ("exploration_loop", "combat_loop", "music_loop"):
        return "music"
    if cat in ("fanfare", "transition", "cue"):
        return "cues"
    if cat == "sfx":
        return "sfx"
    return "cues"


def resolve_export_dir(project: Project, override_dir: Optional[str] = None) -> Path:
    if override_dir and override_dir.strip():
        return Path(override_dir.strip()).expanduser().resolve()
    if project.export_dir and project.export_dir.strip():
        return Path(project.export_dir.strip()).expanduser().resolve()
    return default_project_export_dir(project.slug).resolve()


def publish_project(
    session: Session,
    project: Project,
    *,
    export_dir_override: Optional[str] = None,
    build_zip: bool = True,
) -> dict[str, Any]:
    """Write music/, cues/, sfx/, scores/, audio_manifest.json, style_bible.json, and optional ZIP."""
    target_dir = resolve_export_dir(project, export_dir_override)
    for sub in ("music", "cues", "sfx", "scores"):
        (target_dir / sub).mkdir(parents=True, exist_ok=True)

    assets = list(
        session.exec(
            select(AudioAsset)
            .where(AudioAsset.project_id == project.id)
            .order_by(AudioAsset.order_index, AudioAsset.created_at)
        )
    )
    takes_by_id: dict[str, AudioTake] = {}
    asset_ids = [a.id for a in assets]
    if asset_ids:
        for take in session.exec(select(AudioTake).where(AudioTake.asset_id.in_(asset_ids))):
            takes_by_id[take.id] = take

    files_written: list[str] = []
    manifest_assets: list[dict[str, Any]] = []
    exported_count = 0
    skipped_count = 0

    foundation_ref: Optional[dict[str, Any]] = None
    if project.foundation_asset_id and project.foundation_take_id:
        f_asset = next((a for a in assets if a.id == project.foundation_asset_id), None)
        f_take = takes_by_id.get(project.foundation_take_id)
        if f_asset:
            foundation_ref = {
                "asset_id": f_asset.id,
                "slug": f_asset.slug,
                "name": f_asset.name,
                "take_id": project.foundation_take_id,
                "bpm": f_asset.bpm,
                "keyscale": f_asset.keyscale,
                "abc_file": f"scores/{f_asset.slug}.abc" if (f_take and f_take.abc_score) or f_asset.abc_score else None,
            }

    for asset in assets:
        take = takes_by_id.get(asset.selected_take_id) if asset.selected_take_id else None
        folder = _category_folder(asset.category)
        rel_files: dict[str, Optional[str]] = {
            "wav": None,
            "mp3": None,
            "aac": None,
            "abc": None,
        }

        has_audio = False
        if take is not None:
            for key, src_path, ext in (
                ("wav", take.wav_path, ".wav"),
                ("mp3", take.mp3_path, ".mp3"),
                ("aac", take.aac_path, ".m4a"),
            ):
                if src_path:
                    src = Path(src_path)
                    if src.exists() and src.is_file():
                        dest_rel = f"{folder}/{asset.slug}{ext}"
                        dest = target_dir / dest_rel
                        shutil.copy2(src, dest)
                        rel_files[key] = dest_rel
                        files_written.append(dest_rel)
                        has_audio = True

        abc_text = (take.abc_score if take and take.abc_score else asset.abc_score) or ""
        if abc_text.strip():
            abc_rel = f"scores/{asset.slug}.abc"
            (target_dir / abc_rel).write_text(abc_text, encoding="utf-8")
            rel_files["abc"] = abc_rel
            files_written.append(abc_rel)

        if has_audio:
            exported_count += 1
        else:
            skipped_count += 1

        manifest_assets.append(
            {
                "id": asset.id,
                "slug": asset.slug,
                "name": asset.name,
                "category": asset.category,
                "engine_used": take.engine_used if take else asset.engine,
                "derivation_mode": asset.derivation_mode,
                "status": "exported" if has_audio else "pending",
                "is_loop": asset.is_loop,
                "duration_sec": asset.duration_sec,
                "actual_duration_sec": take.actual_duration_sec if take else None,
                "bpm": asset.bpm,
                "keyscale": asset.keyscale,
                "timesignature": asset.timesignature,
                "target_lufs": asset.target_lufs,
                "lufs_measured": take.lufs_measured if take else None,
                "true_peak_db": take.true_peak_db if take else None,
                "seed": take.seed if take else None,
                "files": rel_files,
                "trigger": asset.trigger,
                "implementation_notes": asset.implementation_notes,
            }
        )

    style_bible = project.style_bible
    style_bible_path = target_dir / "style_bible.json"
    style_bible_path.write_text(json.dumps(style_bible, indent=2), encoding="utf-8")
    files_written.append("style_bible.json")

    manifest = {
        "schema_version": "1.1",
        "generator": "ToneAnvil",
        "generated_at": utc_now(),
        "project": {
            "id": project.id,
            "slug": project.slug,
            "name": project.name,
            "theme": project.theme,
            "description": project.description,
        },
        "foundation": foundation_ref,
        "loudness_spec": {
            "target_lufs_default": project.target_lufs,
            "target_lufs_mobile": style_bible.get("target_lufs_mobile", -16.0),
            "target_lufs_desktop": style_bible.get("target_lufs_desktop", -14.0),
            "true_peak_max_dbfs": -1.0,
        },
        "assets": manifest_assets,
    }
    manifest_path = target_dir / "audio_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    files_written.append("audio_manifest.json")

    # Build file tree summary
    tree: list[dict[str, Any]] = []
    for rel in sorted(set(files_written)):
        full = target_dir / rel
        if full.exists():
            cat = rel.split("/")[0] if "/" in rel else "manifest"
            tree.append({"path": rel, "category": cat, "size_bytes": full.stat().st_size})

    zip_path_str: Optional[str] = None
    if build_zip:
        zip_path = target_dir.parent / f"{project.slug}_audio_pack.zip"
        zip_path.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for item in tree:
                full = target_dir / item["path"]
                zf.write(full, arcname=f"{project.slug}/{item['path']}")
        zip_path_str = str(zip_path)

    return {
        "export_dir": str(target_dir),
        "zip_path": zip_path_str,
        "files_written": sorted(set(files_written)),
        "manifest_path": str(manifest_path),
        "style_bible_path": str(style_bible_path),
        "asset_count": exported_count,
        "skipped_count": skipped_count,
        "tree": tree,
    }
