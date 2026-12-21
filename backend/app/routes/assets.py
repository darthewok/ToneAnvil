"""Audio Asset CRUD, Foundation lock/unlock, AI ABC adaptation, and Take management."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlmodel import Session, select

from app.db import (
    AudioAsset,
    AudioTake,
    Project,
    get_or_create_settings,
    get_session,
    new_id,
    serialize_asset,
    serialize_project_detail,
    serialize_take,
    slugify,
    utc_now,
)
from app.services.llm_client import adapt_abc_from_foundation

router = APIRouter(tags=["assets"])


class AssetCreate(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    slug: Optional[str] = None
    category: str = "transition"  # exploration_loop | combat_loop | fanfare | transition | sfx
    engine: str = "ace_flash"  # ace_flash | tangoflux
    derivation_mode: str = "independent"  # foundation | abc_adapted | independent
    prompt: Optional[str] = ""
    lyrics_tags: Optional[str] = "[Instrumental]"
    abc_score: Optional[str] = ""
    duration_sec: float = Field(default=4.0, gt=0.05, le=600.0)
    bpm: Optional[int] = None
    keyscale: Optional[str] = None
    timesignature: Optional[str] = "4"
    is_loop: bool = False
    crossfade_sec: float = 2.0
    target_lufs: float = -16.0
    trigger: Optional[str] = ""
    implementation_notes: Optional[str] = ""


class AssetUpdate(BaseModel):
    name: Optional[str] = None
    slug: Optional[str] = None
    category: Optional[str] = None
    engine: Optional[str] = None
    derivation_mode: Optional[str] = None
    prompt: Optional[str] = None
    lyrics_tags: Optional[str] = None
    abc_score: Optional[str] = None
    duration_sec: Optional[float] = Field(default=None, gt=0.05, le=600.0)
    bpm: Optional[int] = None
    keyscale: Optional[str] = None
    timesignature: Optional[str] = None
    is_loop: Optional[bool] = None
    crossfade_sec: Optional[float] = None
    target_lufs: Optional[float] = None
    trigger: Optional[str] = None
    implementation_notes: Optional[str] = None


class ReorderRequest(BaseModel):
    asset_ids: list[str]


class FoundationLockRequest(BaseModel):
    asset_id: str
    take_id: str


class AdaptABCRequest(BaseModel):
    instructions: str = ""
    use_llm: bool = True


def _load_asset_with_takes(session: Session, asset_id: str) -> tuple[AudioAsset, list[AudioTake]]:
    asset = session.get(AudioAsset, asset_id)
    if asset is None:
        raise HTTPException(status_code=404, detail="Audio asset not found.")
    takes = list(
        session.exec(
            select(AudioTake)
            .where(AudioTake.asset_id == asset.id)
            .order_by(AudioTake.take_number)
        )
    )
    return asset, takes


@router.get("/api/projects/{project_id}/assets")
def list_project_assets(
    project_id: str,
    session: Session = Depends(get_session),
) -> list[dict[str, Any]]:
    if session.get(Project, project_id) is None:
        raise HTTPException(status_code=404, detail="Project not found.")
    assets = list(
        session.exec(
            select(AudioAsset)
            .where(AudioAsset.project_id == project_id)
            .order_by(AudioAsset.order_index, AudioAsset.created_at)
        )
    )
    asset_ids = [a.id for a in assets]
    takes_map: dict[str, list[AudioTake]] = {aid: [] for aid in asset_ids}
    if asset_ids:
        for t in session.exec(select(AudioTake).where(AudioTake.asset_id.in_(asset_ids))):
            takes_map.setdefault(t.asset_id, []).append(t)
    return [serialize_asset(a, takes_map.get(a.id, [])) for a in assets]


@router.post("/api/projects/{project_id}/assets")
def create_asset(
    project_id: str,
    payload: AssetCreate,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    project = session.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found.")

    existing = list(session.exec(select(AudioAsset).where(AudioAsset.project_id == project_id)))
    next_idx = max((a.order_index for a in existing), default=-1) + 1
    slug = slugify(payload.slug or payload.name, fallback="asset")

    asset = AudioAsset(
        id=new_id(),
        project_id=project_id,
        order_index=next_idx,
        slug=slug,
        name=payload.name.strip(),
        category=payload.category,
        engine=payload.engine,
        derivation_mode=payload.derivation_mode,
        prompt=payload.prompt or "",
        lyrics_tags=payload.lyrics_tags if payload.lyrics_tags is not None else "[Instrumental]",
        abc_score=payload.abc_score or "",
        duration_sec=payload.duration_sec,
        bpm=payload.bpm,
        keyscale=payload.keyscale,
        timesignature=(payload.timesignature or "4").strip() or "4",
        is_loop=payload.is_loop,
        crossfade_sec=payload.crossfade_sec if payload.is_loop else 0.0,
        target_lufs=payload.target_lufs,
        trigger=payload.trigger or "",
        implementation_notes=payload.implementation_notes or "",
        status="pending",
    )
    session.add(asset)
    project.updated_at = utc_now()
    session.add(project)
    session.commit()
    session.refresh(asset)
    return serialize_asset(asset, [])


@router.post("/api/projects/{project_id}/assets/reorder")
def reorder_assets(
    project_id: str,
    payload: ReorderRequest,
    session: Session = Depends(get_session),
) -> list[dict[str, Any]]:
    if session.get(Project, project_id) is None:
        raise HTTPException(status_code=404, detail="Project not found.")
    assets = list(session.exec(select(AudioAsset).where(AudioAsset.project_id == project_id)))
    by_id = {a.id: a for a in assets}
    for idx, aid in enumerate(payload.asset_ids):
        if aid in by_id:
            by_id[aid].order_index = idx
            session.add(by_id[aid])
    session.commit()
    return list_project_assets(project_id, session)


@router.get("/api/assets/{asset_id}")
def get_asset(
    asset_id: str,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    asset, takes = _load_asset_with_takes(session, asset_id)
    return serialize_asset(asset, takes)


@router.patch("/api/assets/{asset_id}")
def update_asset(
    asset_id: str,
    payload: AssetUpdate,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    asset, takes = _load_asset_with_takes(session, asset_id)
    data = payload.model_dump(exclude_unset=True)
    nullable_fields = {"bpm", "keyscale"}
    empty_str_fields = {"prompt", "lyrics_tags", "abc_score", "trigger", "implementation_notes"}

    for key, value in data.items():
        if key == "slug":
            if value is not None and value.strip():
                setattr(asset, key, slugify(value, fallback=asset.slug))
        elif key == "name":
            if value is not None and value.strip():
                setattr(asset, key, value.strip())
        elif key == "timesignature":
            setattr(asset, key, (value or "4").strip() or "4")
        elif key in empty_str_fields:
            setattr(asset, key, "" if value is None else value)
        elif key in nullable_fields:
            setattr(asset, key, value)
        elif value is not None:
            setattr(asset, key, value)

    asset.updated_at = utc_now()
    session.add(asset)

    project = session.get(Project, asset.project_id)
    if project:
        project.updated_at = utc_now()
        session.add(project)

    session.commit()
    session.refresh(asset)
    return serialize_asset(asset, takes)


@router.post("/api/assets/{asset_id}/duplicate")
def duplicate_asset(
    asset_id: str,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    src, _ = _load_asset_with_takes(session, asset_id)
    siblings = list(session.exec(select(AudioAsset).where(AudioAsset.project_id == src.project_id)))
    next_idx = max((a.order_index for a in siblings), default=-1) + 1
    clone = AudioAsset(
        id=new_id(),
        project_id=src.project_id,
        order_index=next_idx,
        slug=slugify(f"{src.slug}-copy"),
        name=f"{src.name} (Copy)",
        category=src.category,
        engine=src.engine,
        derivation_mode="abc_adapted" if src.derivation_mode == "foundation" else src.derivation_mode,
        prompt=src.prompt,
        lyrics_tags=src.lyrics_tags,
        abc_score=src.abc_score,
        duration_sec=src.duration_sec,
        bpm=src.bpm,
        keyscale=src.keyscale,
        timesignature=src.timesignature,
        is_loop=src.is_loop,
        crossfade_sec=src.crossfade_sec,
        target_lufs=src.target_lufs,
        trigger=src.trigger,
        implementation_notes=src.implementation_notes,
        status="pending",
    )
    session.add(clone)
    session.commit()
    session.refresh(clone)
    return serialize_asset(clone, [])


@router.delete("/api/assets/{asset_id}")
def delete_asset(
    asset_id: str,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    asset, takes = _load_asset_with_takes(session, asset_id)
    project = session.get(Project, asset.project_id)
    if project and project.foundation_asset_id == asset.id:
        project.foundation_asset_id = None
        project.foundation_take_id = None
        session.add(project)

    for take in takes:
        _unlink_take_files(take)
        session.delete(take)
    session.flush()
    session.delete(asset)
    session.commit()
    return {"deleted": True, "id": asset_id}


@router.post("/api/projects/{project_id}/foundation/lock")
def lock_foundation(
    project_id: str,
    payload: FoundationLockRequest,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    project = session.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found.")
    asset = session.get(AudioAsset, payload.asset_id)
    if asset is None or asset.project_id != project_id:
        raise HTTPException(status_code=404, detail="Foundation asset not found in project.")
    take = session.get(AudioTake, payload.take_id)
    if take is None or take.asset_id != asset.id:
        raise HTTPException(status_code=404, detail="Foundation take not found on asset.")

    # Mark this take as selected on the foundation asset
    for t in session.exec(select(AudioTake).where(AudioTake.asset_id == asset.id)):
        t.is_selected = t.id == take.id
        session.add(t)

    asset.selected_take_id = take.id
    asset.derivation_mode = "foundation"
    if take.abc_score:
        asset.abc_score = take.abc_score
    asset.status = "ready"
    asset.updated_at = utc_now()
    session.add(asset)

    project.foundation_asset_id = asset.id
    project.foundation_take_id = take.id
    project.updated_at = utc_now()
    session.add(project)
    session.commit()
    session.refresh(project)
    return serialize_project_detail(session, project)


@router.post("/api/projects/{project_id}/foundation/unlock")
def unlock_foundation(
    project_id: str,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    project = session.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found.")
    project.foundation_asset_id = None
    project.foundation_take_id = None
    project.updated_at = utc_now()
    session.add(project)
    session.commit()
    session.refresh(project)
    return serialize_project_detail(session, project)


@router.post("/api/assets/{asset_id}/adapt-abc")
async def adapt_asset_abc(
    asset_id: str,
    payload: AdaptABCRequest = AdaptABCRequest(),
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    asset, takes = _load_asset_with_takes(session, asset_id)
    project = session.get(Project, asset.project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found.")

    foundation_abc = ""
    if project.foundation_take_id:
        f_take = session.get(AudioTake, project.foundation_take_id)
        if f_take and f_take.abc_score:
            foundation_abc = f_take.abc_score
    if not foundation_abc and project.foundation_asset_id:
        f_asset = session.get(AudioAsset, project.foundation_asset_id)
        if f_asset and f_asset.abc_score:
            foundation_abc = f_asset.abc_score

    if not foundation_abc and not project.foundation_take_id:
        raise HTTPException(
            status_code=400,
            detail="Lock a Main Theme Foundation take first before adapting ABC scores.",
        )

    settings = get_or_create_settings(session)
    adapted = await adapt_abc_from_foundation(
        foundation_abc=foundation_abc,
        style_bible=project.style_bible,
        asset=asset,
        settings=settings,
        instructions=payload.instructions,
        use_llm=payload.use_llm,
    )

    asset.abc_score = adapted["abc_score"]
    asset.prompt = adapted["caption"]
    asset.lyrics_tags = adapted["lyrics_tags"]
    asset.derivation_mode = "abc_adapted"
    asset.updated_at = utc_now()
    session.add(asset)
    session.commit()
    session.refresh(asset)

    return {
        "asset": serialize_asset(asset, takes),
        "mode": adapted.get("mode", "heuristic"),
        "notes": adapted.get("notes", ""),
    }


@router.get("/api/assets/{asset_id}/takes")
def list_takes(
    asset_id: str,
    session: Session = Depends(get_session),
) -> list[dict[str, Any]]:
    _, takes = _load_asset_with_takes(session, asset_id)
    return [serialize_take(t) for t in takes]


@router.post("/api/assets/{asset_id}/takes/{take_id}/select")
def select_take(
    asset_id: str,
    take_id: str,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    asset, takes = _load_asset_with_takes(session, asset_id)
    target = next((t for t in takes if t.id == take_id), None)
    if target is None:
        raise HTTPException(status_code=404, detail="Take not found.")

    for t in takes:
        t.is_selected = t.id == take_id
        session.add(t)

    asset.selected_take_id = take_id
    asset.status = "ready"
    if target.abc_score:
        asset.abc_score = target.abc_score
    asset.updated_at = utc_now()
    session.add(asset)
    session.commit()
    session.refresh(asset)
    return serialize_asset(asset, takes)


@router.delete("/api/assets/{asset_id}/takes/{take_id}")
def delete_take(
    asset_id: str,
    take_id: str,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    asset, takes = _load_asset_with_takes(session, asset_id)
    target = next((t for t in takes if t.id == take_id), None)
    if target is None:
        raise HTTPException(status_code=404, detail="Take not found.")

    project = session.get(Project, asset.project_id)
    if project and project.foundation_take_id == take_id:
        project.foundation_take_id = None
        project.foundation_asset_id = None
        session.add(project)

    _unlink_take_files(target)
    session.delete(target)

    remaining = [t for t in takes if t.id != take_id]
    if asset.selected_take_id == take_id:
        if remaining:
            fallback = remaining[-1]
            fallback.is_selected = True
            session.add(fallback)
            asset.selected_take_id = fallback.id
        else:
            asset.selected_take_id = None
            asset.status = "pending"
    asset.updated_at = utc_now()
    session.add(asset)
    session.commit()
    return {"deleted": True, "id": take_id}


@router.get("/api/takes/{take_id}/audio")
def stream_take_audio(
    take_id: str,
    format: str = Query(default="mp3", pattern="^(mp3|wav|aac)$"),
    session: Session = Depends(get_session),
) -> FileResponse:
    take = session.get(AudioTake, take_id)
    if take is None:
        raise HTTPException(status_code=404, detail="Take not found.")

    order = {
        "mp3": [
            (take.mp3_path, "audio/mpeg"),
            (take.wav_path, "audio/wav"),
            (take.aac_path, "audio/mp4"),
        ],
        "wav": [
            (take.wav_path, "audio/wav"),
            (take.mp3_path, "audio/mpeg"),
        ],
        "aac": [
            (take.aac_path, "audio/mp4"),
            (take.mp3_path, "audio/mpeg"),
            (take.wav_path, "audio/wav"),
        ],
    }[format]

    for candidate, mime in order:
        if candidate and Path(candidate).exists():
            return FileResponse(path=candidate, media_type=mime)

    raise HTTPException(status_code=404, detail="Audio file not found on disk for this take.")


def _unlink_take_files(take: AudioTake) -> None:
    for p in (take.raw_path, take.wav_path, take.mp3_path, take.aac_path):
        if p:
            try:
                Path(p).unlink(missing_ok=True)
            except OSError:
                pass
