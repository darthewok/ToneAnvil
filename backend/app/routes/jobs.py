"""Generation job routes and SSE progress stream."""

from __future__ import annotations

import json
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlmodel import Session, select
from sse_starlette.sse import EventSourceResponse

from app.db import AudioAsset, Project, get_session
from app.services.job_queue import job_queue

router = APIRouter(tags=["jobs"])


class FoundationJobRequest(BaseModel):
    asset_id: Optional[str] = None
    variations: int = Field(default=3, ge=1, le=3)
    seed: Optional[int] = None


class GenerateAssetRequest(BaseModel):
    variations: int = Field(default=1, ge=1, le=3)
    seed: Optional[int] = None
    adapt_abc_first: bool = False


class BatchGenerateRequest(BaseModel):
    asset_ids: Optional[list[str]] = None
    category: Optional[str] = None
    only_pending: bool = False
    adapt_abc_first: bool = False


@router.get("/api/jobs")
def list_jobs(project_id: Optional[str] = Query(default=None)) -> list[dict[str, Any]]:
    return job_queue.list_jobs(project_id=project_id)


@router.post("/api/projects/{project_id}/jobs/foundation")
def enqueue_foundation_job(
    project_id: str,
    payload: FoundationJobRequest = FoundationJobRequest(),
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    project = session.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found.")

    asset: Optional[AudioAsset] = None
    if payload.asset_id:
        asset = session.get(AudioAsset, payload.asset_id)
        if asset is None or asset.project_id != project_id:
            raise HTTPException(status_code=404, detail="Specified Foundation asset not found.")
    else:
        assets = list(
            session.exec(
                select(AudioAsset)
                .where(AudioAsset.project_id == project_id)
                .order_by(AudioAsset.order_index)
            )
        )
        asset = (
            next((a for a in assets if a.derivation_mode == "foundation"), None)
            or next((a for a in assets if a.category == "exploration_loop"), None)
            or next((a for a in assets if a.category == "combat_loop"), None)
        )
        if asset is None:
            raise HTTPException(
                status_code=400,
                detail="No Exploration / Main Theme music loop asset found in this project.",
            )

    job = job_queue.enqueue(
        project_id=project_id,
        asset_id=asset.id,
        asset_name=asset.name,
        job_type="foundation",
        engine="ace_flash",
        variations=payload.variations,
        seed=payload.seed,
        adapt_abc_first=False,
    )
    return job.to_dict()


@router.post("/api/assets/{asset_id}/jobs/generate")
def enqueue_asset_job(
    asset_id: str,
    payload: GenerateAssetRequest = GenerateAssetRequest(),
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    asset = session.get(AudioAsset, asset_id)
    if asset is None:
        raise HTTPException(status_code=404, detail="Asset not found.")

    job = job_queue.enqueue(
        project_id=asset.project_id,
        asset_id=asset.id,
        asset_name=asset.name,
        job_type="foundation" if asset.derivation_mode == "foundation" else "generate",
        engine=asset.engine,
        variations=payload.variations,
        seed=payload.seed,
        adapt_abc_first=payload.adapt_abc_first,
    )
    return job.to_dict()


@router.post("/api/projects/{project_id}/jobs/batch")
def enqueue_batch_jobs(
    project_id: str,
    payload: BatchGenerateRequest = BatchGenerateRequest(),
    session: Session = Depends(get_session),
) -> list[dict[str, Any]]:
    if session.get(Project, project_id) is None:
        raise HTTPException(status_code=404, detail="Project not found.")

    targets: list[AudioAsset] = []
    if payload.asset_ids:
        for aid in payload.asset_ids:
            asset = session.get(AudioAsset, aid)
            if asset is not None and asset.project_id == project_id:
                targets.append(asset)
    else:
        stmt = (
            select(AudioAsset)
            .where(AudioAsset.project_id == project_id)
            .order_by(AudioAsset.order_index, AudioAsset.created_at)
        )
        targets = list(session.exec(stmt))

    if payload.category:
        cat = payload.category.strip().lower()
        targets = [a for a in targets if (a.category or "").lower() == cat]

    if payload.only_pending:
        targets = [a for a in targets if not (a.status == "ready" and a.selected_take_id)]

    if not targets:
        raise HTTPException(status_code=400, detail="No matching assets found to queue.")

    created: list[dict[str, Any]] = []
    for asset in targets:
        should_adapt = bool(
            payload.adapt_abc_first
            and asset.engine == "ace_flash"
            and asset.derivation_mode == "abc_adapted"
        )
        job = job_queue.enqueue(
            project_id=project_id,
            asset_id=asset.id,
            asset_name=asset.name,
            job_type="batch_item",
            engine=asset.engine,
            variations=1,
            adapt_abc_first=should_adapt,
        )
        created.append(job.to_dict())

    return created


@router.post("/api/projects/{project_id}/jobs/cancel-all")
def cancel_all_project_jobs(
    project_id: str,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    if session.get(Project, project_id) is None:
        raise HTTPException(status_code=404, detail="Project not found.")
    cancelled = job_queue.cancel_project_jobs(project_id)
    return {
        "cancelled_count": len(cancelled),
        "cancelled_ids": [j.id for j in cancelled],
        "jobs": [j.to_dict() for j in cancelled],
    }


@router.post("/api/jobs/{job_id}/cancel")
def cancel_job(job_id: str) -> dict[str, Any]:
    job = job_queue.cancel_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found.")
    return job.to_dict()


@router.get("/api/jobs/stream")
async def stream_jobs(project_id: Optional[str] = Query(default=None)):
    async def event_generator():
        async for evt in job_queue.subscribe(project_id=project_id):
            yield {
                "event": evt["event"],
                "data": json.dumps(evt["data"]),
            }

    return EventSourceResponse(event_generator())
