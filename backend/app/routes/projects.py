"""Project CRUD, GDD upload/re-parse, local folder publish, and ZIP export routes."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlmodel import Session, select

from app.config import default_project_export_dir, project_data_dir
from app.db import (
    AudioAsset,
    AudioTake,
    Project,
    default_style_bible,
    get_or_create_settings,
    get_session,
    new_id,
    serialize_project_detail,
    serialize_project_summary,
    slugify,
    utc_now,
)
from app.services.gdd_parser import (
    GDDParseError,
    build_default_game_manifest,
    extract_text_from_upload,
)
from app.services.llm_client import parse_gdd_with_llm_or_fallback
from app.services.publisher import publish_project, resolve_export_dir

router = APIRouter(prefix="/api/projects", tags=["projects"])


class ProjectCreate(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    description: str = ""
    theme: str = ""
    style_bible: Optional[dict[str, Any]] = None
    target_lufs: float = -16.0
    export_dir: Optional[str] = None
    create_default_manifest: bool = True


class ProjectUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    theme: Optional[str] = None
    style_bible: Optional[dict[str, Any]] = None
    target_lufs: Optional[float] = None
    export_dir: Optional[str] = None


class ReparseApplyRequest(BaseModel):
    mode: str = Field(pattern="^(merge|replace)$")
    style_bible: dict[str, Any]
    parsed_assets: list[dict[str, Any]]
    gdd_filename: Optional[str] = None
    gdd_raw_text: Optional[str] = None


class PublishRequest(BaseModel):
    export_dir: Optional[str] = None
    export_aac: bool = False


class OpenFolderRequest(BaseModel):
    path: Optional[str] = None


def _unique_project_slug(session: Session, base_slug: str) -> str:
    candidate = base_slug
    idx = 2
    while session.exec(select(Project).where(Project.slug == candidate)).first() is not None:
        candidate = f"{base_slug}-{idx}"
        idx += 1
    return candidate


def _create_assets_from_dicts(
    session: Session, project_id: str, items: list[dict[str, Any]], start_index: int = 0
) -> list[AudioAsset]:
    created: list[AudioAsset] = []
    for offset, item in enumerate(items):
        name = str(item.get("name") or f"Asset {start_index + offset + 1}").strip()
        slug = slugify(str(item.get("slug") or name), fallback=f"asset-{offset + 1}")
        asset = AudioAsset(
            id=new_id(),
            project_id=project_id,
            order_index=int(item.get("order_index", start_index + offset)),
            slug=slug,
            name=name,
            category=str(item.get("category") or "transition"),
            engine=str(item.get("engine") or "ace_flash"),
            derivation_mode=str(item.get("derivation_mode") or "independent"),
            prompt=str(item.get("prompt") or ""),
            lyrics_tags=str(item.get("lyrics_tags") or ""),
            abc_score=str(item.get("abc_score") or ""),
            duration_sec=float(item.get("duration_sec") or 4.0),
            bpm=int(item["bpm"]) if item.get("bpm") not in (None, "") else None,
            keyscale=item.get("keyscale") or None,
            timesignature=str(item.get("timesignature") or "4"),
            is_loop=bool(item.get("is_loop", False)),
            crossfade_sec=float(item.get("crossfade_sec", 2.0 if item.get("is_loop") else 0.0)),
            target_lufs=float(item.get("target_lufs", -16.0)),
            trigger=str(item.get("trigger") or ""),
            implementation_notes=str(item.get("implementation_notes") or ""),
            status="pending",
        )
        session.add(asset)
        created.append(asset)
    return created


@router.get("")
def list_projects(
    q: Optional[str] = Query(default=None),
    session: Session = Depends(get_session),
) -> list[dict[str, Any]]:
    projects = list(session.exec(select(Project).order_by(Project.updated_at.desc())))
    if q and q.strip():
        needle = q.strip().lower()
        projects = [
            p
            for p in projects
            if needle in p.name.lower()
            or needle in (p.theme or "").lower()
            or needle in (p.description or "").lower()
            or needle in p.slug.lower()
        ]
    return [serialize_project_summary(session, p) for p in projects]


@router.post("")
def create_project(
    payload: ProjectCreate,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    slug = _unique_project_slug(session, slugify(payload.name, fallback="game-project"))
    export_dir = (payload.export_dir or "").strip() or str(default_project_export_dir(slug))
    project = Project(
        id=new_id(),
        slug=slug,
        name=payload.name.strip(),
        description=payload.description.strip(),
        theme=payload.theme.strip(),
        target_lufs=payload.target_lufs,
        export_dir=export_dir,
    )
    bible = payload.style_bible or default_style_bible(project.name, project.theme)
    project.set_style_bible(bible)
    session.add(project)
    session.commit()

    if payload.create_default_manifest:
        default_items = build_default_game_manifest(
            project.name, project.theme, target_lufs=project.target_lufs
        )
        _create_assets_from_dicts(session, project.id, default_items)
        session.commit()

    session.refresh(project)
    return serialize_project_detail(session, project)


@router.post("/from-gdd")
async def create_project_from_gdd(
    file: Optional[UploadFile] = File(default=None),
    text: Optional[str] = Form(default=None),
    name: Optional[str] = Form(default=None),
    use_llm: bool = Form(default=True),
    creative_direction: str = Form(default=""),
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    raw_text = ""
    filename = None
    if file is not None and file.filename:
        filename = file.filename
        content = await file.read()
        try:
            raw_text = extract_text_from_upload(filename, content)
        except GDDParseError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    elif text and text.strip():
        raw_text = text.strip()
    else:
        raise HTTPException(status_code=400, detail="Provide either a GDD file (.md/.txt/.pdf/.docx) or pasted GDD text.")

    settings = get_or_create_settings(session)
    try:
        parsed = await parse_gdd_with_llm_or_fallback(
            raw_text,
            settings,
            filename=filename,
            use_llm=use_llm,
            creative_direction=creative_direction,
        )
    except GDDParseError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    proj_name = (name or "").strip() or parsed.get("name") or "Untitled Game"
    slug = _unique_project_slug(session, slugify(proj_name, fallback="game-project"))
    bible = parsed.get("style_bible") or default_style_bible(proj_name, parsed.get("theme", ""))
    target_lufs = float(bible.get("target_lufs_mobile", settings.default_target_lufs))

    project = Project(
        id=new_id(),
        slug=slug,
        name=proj_name,
        description=f"Parsed from {filename}" if filename else "Parsed from pasted GDD",
        theme=parsed.get("theme") or bible.get("theme", ""),
        gdd_filename=filename,
        gdd_raw_text=raw_text,
        target_lufs=target_lufs,
        export_dir=str(default_project_export_dir(slug)),
    )
    project.set_style_bible(bible)
    session.add(project)
    session.commit()

    _create_assets_from_dicts(session, project.id, parsed.get("assets", []))
    session.commit()
    session.refresh(project)

    return {
        "project": serialize_project_detail(session, project),
        "parse_info": {
            "mode": parsed.get("mode", "heuristic"),
            "warnings": parsed.get("warnings", []),
        },
    }


@router.get("/{project_id}")
def get_project(
    project_id: str,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    project = session.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found.")
    return serialize_project_detail(session, project)


@router.patch("/{project_id}")
def update_project(
    project_id: str,
    payload: ProjectUpdate,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    project = session.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found.")
    if payload.name is not None and payload.name.strip():
        project.name = payload.name.strip()
    if payload.description is not None:
        project.description = payload.description
    if payload.theme is not None:
        project.theme = payload.theme
    if payload.style_bible is not None:
        project.set_style_bible(payload.style_bible)
    if payload.target_lufs is not None:
        project.target_lufs = payload.target_lufs
    if payload.export_dir is not None:
        project.export_dir = payload.export_dir.strip()
    project.updated_at = utc_now()
    session.add(project)
    session.commit()
    session.refresh(project)
    return serialize_project_detail(session, project)


@router.post("/{project_id}/duplicate")
def duplicate_project(
    project_id: str,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    source = session.get(Project, project_id)
    if source is None:
        raise HTTPException(status_code=404, detail="Project not found.")

    new_name = f"{source.name} (Copy)"
    slug = _unique_project_slug(session, slugify(new_name, fallback="game-copy"))
    clone = Project(
        id=new_id(),
        slug=slug,
        name=new_name,
        description=source.description,
        theme=source.theme,
        style_bible_json=source.style_bible_json,
        gdd_filename=source.gdd_filename,
        gdd_raw_text=source.gdd_raw_text,
        target_lufs=source.target_lufs,
        export_dir=str(default_project_export_dir(slug)),
    )
    session.add(clone)
    session.commit()

    src_assets = list(
        session.exec(
            select(AudioAsset)
            .where(AudioAsset.project_id == source.id)
            .order_by(AudioAsset.order_index)
        )
    )
    for a in src_assets:
        session.add(
            AudioAsset(
                id=new_id(),
                project_id=clone.id,
                order_index=a.order_index,
                slug=a.slug,
                name=a.name,
                category=a.category,
                engine=a.engine,
                derivation_mode=a.derivation_mode,
                prompt=a.prompt,
                lyrics_tags=a.lyrics_tags,
                abc_score=a.abc_score,
                duration_sec=a.duration_sec,
                bpm=a.bpm,
                keyscale=a.keyscale,
                timesignature=a.timesignature,
                is_loop=a.is_loop,
                crossfade_sec=a.crossfade_sec,
                target_lufs=a.target_lufs,
                trigger=a.trigger,
                implementation_notes=a.implementation_notes,
                status="pending",
            )
        )
    session.commit()
    session.refresh(clone)
    return serialize_project_detail(session, clone)


@router.delete("/{project_id}")
def delete_project(
    project_id: str,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    project = session.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found.")

    assets = list(session.exec(select(AudioAsset).where(AudioAsset.project_id == project_id)))
    asset_ids = [a.id for a in assets]
    if asset_ids:
        takes = list(session.exec(select(AudioTake).where(AudioTake.asset_id.in_(asset_ids))))
        for t in takes:
            session.delete(t)
        session.flush()
        for a in assets:
            session.delete(a)
        session.flush()
    session.delete(project)
    session.commit()

    # Remove per-project media files on disk
    pdir = project_data_dir(project_id)
    if pdir.exists():
        shutil.rmtree(pdir, ignore_errors=True)

    return {"deleted": True, "id": project_id}


@router.post("/{project_id}/reparse-gdd/preview")
async def reparse_gdd_preview(
    project_id: str,
    file: Optional[UploadFile] = File(default=None),
    text: Optional[str] = Form(default=None),
    use_llm: bool = Form(default=True),
    creative_direction: str = Form(default=""),
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    project = session.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found.")

    filename = project.gdd_filename
    if file is not None and file.filename:
        filename = file.filename
        content = await file.read()
        try:
            raw_text = extract_text_from_upload(filename, content)
        except GDDParseError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    elif text and text.strip():
        raw_text = text.strip()
    elif project.gdd_raw_text:
        raw_text = project.gdd_raw_text
    else:
        raise HTTPException(status_code=400, detail="Provide a GDD file or text to re-parse.")

    settings = get_or_create_settings(session)
    try:
        parsed = await parse_gdd_with_llm_or_fallback(
            raw_text,
            settings,
            filename=filename,
            use_llm=use_llm,
            creative_direction=creative_direction,
        )
    except GDDParseError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    existing_assets = list(
        session.exec(select(AudioAsset).where(AudioAsset.project_id == project_id))
    )
    existing_by_slug = {a.slug: a for a in existing_assets}
    parsed_assets = parsed.get("assets", [])
    parsed_slugs = {slugify(str(a.get("slug") or a.get("name") or "")) for a in parsed_assets}

    to_add = []
    to_update = []
    existing_locked = []
    for item in parsed_assets:
        s = slugify(str(item.get("slug") or item.get("name") or ""))
        if s not in existing_by_slug:
            to_add.append({"slug": s, "name": item.get("name", s), "category": item.get("category", "transition")})
        else:
            ex = existing_by_slug[s]
            if ex.id == project.foundation_asset_id or ex.selected_take_id:
                existing_locked.append({"slug": ex.slug, "name": ex.name, "has_takes": bool(ex.selected_take_id)})
            else:
                to_update.append({"slug": ex.slug, "name": ex.name})

    to_remove_if_replace = [
        {"slug": a.slug, "name": a.name, "has_takes": bool(a.selected_take_id)}
        for a in existing_assets
        if a.slug not in parsed_slugs
    ]

    return {
        "style_bible": parsed.get("style_bible"),
        "parsed_assets": parsed_assets,
        "gdd_filename": filename,
        "gdd_raw_text": raw_text,
        "diff": {
            "to_add": to_add,
            "to_update": to_update,
            "existing_locked": existing_locked,
            "to_remove_if_replace": to_remove_if_replace,
        },
        "parse_info": {
            "mode": parsed.get("mode", "heuristic"),
            "warnings": parsed.get("warnings", []),
        },
    }


@router.post("/{project_id}/reparse-gdd/apply")
def reparse_gdd_apply(
    project_id: str,
    payload: ReparseApplyRequest,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    project = session.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found.")

    project.set_style_bible(payload.style_bible)
    if payload.gdd_filename is not None:
        project.gdd_filename = payload.gdd_filename
    if payload.gdd_raw_text is not None:
        project.gdd_raw_text = payload.gdd_raw_text

    existing_assets = list(
        session.exec(select(AudioAsset).where(AudioAsset.project_id == project_id))
    )

    if payload.mode == "replace":
        # Preserve nothing unless user chose merge; clear foundation lock cleanly
        project.foundation_asset_id = None
        project.foundation_take_id = None
        asset_ids = [a.id for a in existing_assets]
        if asset_ids:
            for t in session.exec(select(AudioTake).where(AudioTake.asset_id.in_(asset_ids))):
                session.delete(t)
            session.flush()
            for a in existing_assets:
                session.delete(a)
            session.flush()
        _create_assets_from_dicts(session, project.id, payload.parsed_assets)
    else:
        # Merge: keep locked / ready assets untouched, update pending matching slugs, add new ones
        existing_by_slug = {a.slug: a for a in existing_assets}
        next_idx = max((a.order_index for a in existing_assets), default=-1) + 1
        new_items: list[dict[str, Any]] = []
        for item in payload.parsed_assets:
            s = slugify(str(item.get("slug") or item.get("name") or ""))
            if s in existing_by_slug:
                ex = existing_by_slug[s]
                if ex.id != project.foundation_asset_id and not ex.selected_take_id:
                    ex.prompt = str(item.get("prompt") or ex.prompt)
                    ex.duration_sec = float(item.get("duration_sec") or ex.duration_sec)
                    ex.trigger = str(item.get("trigger") or ex.trigger)
                    ex.implementation_notes = str(item.get("implementation_notes") or ex.implementation_notes)
                    ex.updated_at = utc_now()
                    session.add(ex)
            else:
                new_items.append(item)
        if new_items:
            _create_assets_from_dicts(session, project.id, new_items, start_index=next_idx)

    project.updated_at = utc_now()
    session.add(project)
    session.commit()
    session.refresh(project)
    return serialize_project_detail(session, project)


@router.post("/{project_id}/publish")
def publish_project_route(
    project_id: str,
    payload: PublishRequest = PublishRequest(),
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    project = session.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found.")

    if payload.export_dir and payload.export_dir.strip():
        project.export_dir = payload.export_dir.strip()
        project.updated_at = utc_now()
        session.add(project)
        session.commit()

    result = publish_project(
        session,
        project,
        export_dir_override=payload.export_dir,
        build_zip=True,
    )
    return result


@router.get("/{project_id}/export-zip")
def export_project_zip(
    project_id: str,
    export_dir: Optional[str] = Query(default=None),
    session: Session = Depends(get_session),
) -> FileResponse:
    project = session.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found.")

    result = publish_project(
        session,
        project,
        export_dir_override=export_dir,
        build_zip=True,
    )
    zip_path = result.get("zip_path")
    if not zip_path or not Path(zip_path).exists():
        raise HTTPException(status_code=500, detail="Failed to build ZIP archive.")

    return FileResponse(
        path=zip_path,
        media_type="application/zip",
        filename=f"{project.slug}_audio_pack.zip",
    )


@router.post("/{project_id}/open-folder")
def open_project_folder(
    project_id: str,
    payload: OpenFolderRequest = OpenFolderRequest(),
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    project = session.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found.")

    target = resolve_export_dir(project, payload.path)
    target.mkdir(parents=True, exist_ok=True)
    opened = False
    try:
        if sys.platform == "win32":
            os.startfile(str(target))  # type: ignore[attr-defined]
            opened = True
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(target)])
            opened = True
        else:
            subprocess.Popen(["xdg-open", str(target)])
            opened = True
    except Exception:
        opened = False
    return {"opened": opened, "path": str(target)}
