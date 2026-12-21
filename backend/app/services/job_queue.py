"""Single sequential GPU job queue with SSE event broadcasting."""

from __future__ import annotations

import asyncio
import importlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, AsyncGenerator, Optional

from sqlmodel import Session, select

from app.config import project_data_dir
from app.db import (
    AudioAsset,
    AudioTake,
    Project,
    get_engine,
    get_or_create_settings,
    new_id,
    utc_now,
)
from app.services.llm_client import adapt_abc_from_foundation


@dataclass
class JobRecord:
    id: str
    project_id: str
    asset_id: str
    asset_name: str
    job_type: str  # foundation | generate | batch_item
    engine: str  # ace_flash | tangoflux
    variations: int = 1
    seed: Optional[int] = None
    adapt_abc_first: bool = False
    status: str = "queued"  # queued | running | completed | failed | cancelled
    progress: float = 0.0
    message: str = "Queued"
    created_take_ids: list[str] = field(default_factory=list)
    error: Optional[str] = None
    created_at: str = field(default_factory=utc_now)
    updated_at: str = field(default_factory=utc_now)
    cancel_event: asyncio.Event = field(default_factory=asyncio.Event, repr=False)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "project_id": self.project_id,
            "asset_id": self.asset_id,
            "asset_name": self.asset_name,
            "job_type": self.job_type,
            "engine": self.engine,
            "variations": self.variations,
            "status": self.status,
            "progress": round(self.progress, 1),
            "message": self.message,
            "created_take_ids": list(self.created_take_ids),
            "error": self.error,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }


def _load_optional_module(module_name: str):
    try:
        return importlib.import_module(module_name)
    except Exception:
        return None


class SequentialGPUJobQueue:
    """Executes audio generation jobs one at a time so ACE Flash and TangoFlux never share VRAM."""

    def __init__(self) -> None:
        self._queue: Optional[asyncio.Queue[str]] = None
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._jobs: dict[str, JobRecord] = {}
        self._subscribers: set[asyncio.Queue[dict[str, Any]]] = set()
        self._worker_task: Optional[asyncio.Task] = None

    def start(self) -> None:
        loop = asyncio.get_running_loop()
        if self._loop is not loop or self._queue is None:
            self._loop = loop
            self._queue = asyncio.Queue()
            self._worker_task = None
        if self._worker_task is None or self._worker_task.done():
            self._worker_task = asyncio.create_task(self._worker_loop(), name="toneanvil-gpu-queue")

    async def stop(self) -> None:
        if self._worker_task is not None and not self._worker_task.done():
            self._worker_task.cancel()
            try:
                await self._worker_task
            except asyncio.CancelledError:
                pass
        self._worker_task = None
        self._queue = None
        self._loop = None

    def list_jobs(self, project_id: Optional[str] = None) -> list[dict[str, Any]]:
        jobs = list(self._jobs.values())
        if project_id:
            jobs = [j for j in jobs if j.project_id == project_id]
        jobs.sort(key=lambda j: j.created_at, reverse=True)
        return [j.to_dict() for j in jobs[:100]]

    def get_job(self, job_id: str) -> Optional[JobRecord]:
        return self._jobs.get(job_id)

    def enqueue(
        self,
        *,
        project_id: str,
        asset_id: str,
        asset_name: str,
        job_type: str,
        engine: str,
        variations: int = 1,
        seed: Optional[int] = None,
        adapt_abc_first: bool = False,
    ) -> JobRecord:
        job = JobRecord(
            id=new_id(),
            project_id=project_id,
            asset_id=asset_id,
            asset_name=asset_name,
            job_type=job_type,
            engine=engine,
            variations=max(1, min(3, variations)),
            seed=seed,
            adapt_abc_first=adapt_abc_first,
        )
        self._jobs[job.id] = job
        if self._loop is not None and self._loop.is_running() and self._queue is not None:
            self._loop.call_soon_threadsafe(self._queue.put_nowait, job.id)
        else:
            self.start()
            assert self._queue is not None
            self._queue.put_nowait(job.id)
        self._broadcast(job)
        return job

    def cancel_job(self, job_id: str) -> Optional[JobRecord]:
        job = self._jobs.get(job_id)
        if job is None:
            return None
        job.cancel_event.set()
        if job.status == "queued":
            job.status = "cancelled"
            job.message = "Cancelled before start"
            job.updated_at = utc_now()
            self._broadcast(job)
        elif job.status == "running":
            job.message = "Cancellation requested..."
            job.updated_at = utc_now()
            self._broadcast(job)
        return job

    def cancel_project_jobs(self, project_id: str) -> list[JobRecord]:
        cancelled: list[JobRecord] = []
        for job in list(self._jobs.values()):
            if job.project_id == project_id and job.status in ("queued", "running"):
                res = self.cancel_job(job.id)
                if res is not None:
                    cancelled.append(res)
        return cancelled

    async def subscribe(self, project_id: Optional[str] = None) -> AsyncGenerator[dict[str, Any], None]:
        q: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=100)
        self._subscribers.add(q)
        try:
            while True:
                try:
                    event = await asyncio.wait_for(q.get(), timeout=15.0)
                    if project_id and event.get("project_id") != project_id:
                        continue
                    yield {"event": "job_update", "data": event}
                except asyncio.TimeoutError:
                    yield {"event": "heartbeat", "data": {"ts": utc_now()}}
        finally:
            self._subscribers.discard(q)

    def _broadcast(self, job: JobRecord) -> None:
        payload = job.to_dict()
        for q in list(self._subscribers):
            def _put(queue=q, data=payload):
                try:
                    queue.put_nowait(data)
                except asyncio.QueueFull:
                    pass
            if self._loop is not None and self._loop.is_running():
                self._loop.call_soon_threadsafe(_put)
            else:
                _put()

    async def _update_job(self, job: JobRecord, *, progress: Optional[float] = None, message: Optional[str] = None) -> None:
        if progress is not None:
            job.progress = max(0.0, min(100.0, float(progress)))
        if message is not None:
            job.message = message
        job.updated_at = utc_now()
        self._broadcast(job)

    async def _worker_loop(self) -> None:
        assert self._queue is not None
        while True:
            job_id = await self._queue.get()
            job = self._jobs.get(job_id)
            if job is None or job.status == "cancelled" or job.cancel_event.is_set():
                if job and job.status != "cancelled":
                    job.status = "cancelled"
                    job.message = "Cancelled"
                    job.updated_at = utc_now()
                    self._broadcast(job)
                self._queue.task_done()
                continue

            try:
                await self._execute_job(job)
            except asyncio.CancelledError:
                job.status = "cancelled"
                job.message = "Worker stopped"
                job.updated_at = utc_now()
                self._broadcast(job)
                raise
            except Exception as exc:
                job.status = "failed"
                job.error = str(exc)
                job.message = f"Failed: {exc}"
                job.updated_at = utc_now()
                self._mark_asset_status(job.asset_id, "failed")
                self._broadcast(job)
            finally:
                self._queue.task_done()

    def _mark_asset_status(self, asset_id: str, status: str) -> None:
        with Session(get_engine()) as session:
            asset = session.get(AudioAsset, asset_id)
            if asset:
                # Don't overwrite 'ready' if an existing selected take is still valid
                if status == "failed" and asset.selected_take_id:
                    return
                asset.status = status
                asset.updated_at = utc_now()
                session.add(asset)
                session.commit()

    async def _execute_job(self, job: JobRecord) -> None:
        job.status = "running"
        await self._update_job(job, progress=2.0, message="Preparing generation...")

        with Session(get_engine()) as session:
            project = session.get(Project, job.project_id)
            asset = session.get(AudioAsset, job.asset_id)
            settings = get_or_create_settings(session)
            if project is None or asset is None:
                raise RuntimeError("Project or Asset no longer exists.")

            asset.status = "generating"
            asset.updated_at = utc_now()
            session.add(asset)
            session.commit()

            # Optional ABC adaptation before generating derived ACE Flash asset
            if (
                job.adapt_abc_first
                and asset.engine == "ace_flash"
                and asset.derivation_mode == "abc_adapted"
                and project.foundation_take_id
            ):
                foundation_take = session.get(AudioTake, project.foundation_take_id)
                foundation_abc = (foundation_take.abc_score if foundation_take else "") or ""
                if not foundation_abc and project.foundation_asset_id:
                    f_asset = session.get(AudioAsset, project.foundation_asset_id)
                    foundation_abc = (f_asset.abc_score if f_asset else "") or ""
                await self._update_job(job, progress=8.0, message="Adapting ABC score from Foundation...")
                adapted = await adapt_abc_from_foundation(
                    foundation_abc=foundation_abc,
                    style_bible=project.style_bible,
                    asset=asset,
                    settings=settings,
                    use_llm=True,
                )
                asset.abc_score = adapted["abc_score"]
                asset.prompt = adapted["caption"]
                asset.lyrics_tags = adapted["lyrics_tags"]
                asset.updated_at = utc_now()
                session.add(asset)
                session.commit()

            # Snapshot fields for generation outside DB session lock
            session.refresh(asset)
            asset_snapshot = AudioAsset(**asset.model_dump())
            ace_base_url = settings.ace_base_url
            tangoflux_device = settings.tangoflux_device

        if job.cancel_event.is_set():
            job.status = "cancelled"
            await self._update_job(job, message="Cancelled")
            return

        proj_dir = project_data_dir(job.project_id)
        raw_dir = proj_dir / "raw" / asset_snapshot.id
        processed_dir = proj_dir / "takes" / asset_snapshot.id
        raw_dir.mkdir(parents=True, exist_ok=True)
        processed_dir.mkdir(parents=True, exist_ok=True)

        # Generate slightly longer audio for seamless loops so DSP can crossfade tail over head
        gen_duration = (
            asset_snapshot.duration_sec + max(0.5, asset_snapshot.crossfade_sec)
            if asset_snapshot.is_loop
            else asset_snapshot.duration_sec
        )

        async def _progress_cb(pct: float, msg: str) -> None:
            scaled = 10.0 + (float(pct) * 0.65)
            await self._update_job(job, progress=scaled, message=msg)

        raw_results: list[dict[str, Any]] = []
        if asset_snapshot.engine == "ace_flash":
            ace_mod = _load_optional_module("app.services.ace_client")
            if ace_mod is None or not hasattr(ace_mod, "AceClient"):
                raise RuntimeError("ACE Flash client module (ace_client.py) is not installed yet.")
            # If TangoFlux was loaded in VRAM, unload it first so ACE Flash has full VRAM
            tf_mod = _load_optional_module("app.services.tangoflux_worker")
            if tf_mod and hasattr(tf_mod, "get_tangoflux_worker"):
                try:
                    tf_mod.get_tangoflux_worker(tangoflux_device).unload()
                except Exception:
                    pass

            client = ace_mod.AceClient(base_url=ace_base_url)
            want_abc = (job.job_type == "foundation") or (asset_snapshot.derivation_mode == "foundation")
            await self._update_job(job, progress=12.0, message="Sending request to ACE Music V1 Flash...")
            raw_results = await client.generate(
                caption=asset_snapshot.prompt or asset_snapshot.name,
                lyrics=asset_snapshot.lyrics_tags or "[Instrumental]",
                duration=gen_duration,
                bpm=asset_snapshot.bpm,
                keyscale=asset_snapshot.keyscale,
                timesignature=asset_snapshot.timesignature or "4",
                score=(asset_snapshot.abc_score or None) if not want_abc else None,
                batch=job.variations,
                abc=want_abc,
                seed=job.seed,
                output_dir=raw_dir,
                progress_cb=_progress_cb,
                cancel_event=job.cancel_event,
            )
        elif asset_snapshot.engine == "tangoflux":
            tf_mod = _load_optional_module("app.services.tangoflux_worker")
            if tf_mod is None or not hasattr(tf_mod, "get_tangoflux_worker"):
                raise RuntimeError("TangoFlux worker module (tangoflux_worker.py) is not installed yet.")
            worker = tf_mod.get_tangoflux_worker(tangoflux_device)
            worker.set_device(tangoflux_device)
            for idx in range(job.variations):
                if job.cancel_event.is_set():
                    break
                await self._update_job(
                    job,
                    progress=12.0 + (idx / max(1, job.variations)) * 60.0,
                    message=f"Generating SFX via TangoFlux ({idx + 1}/{job.variations})...",
                )
                out_raw = raw_dir / f"tf_{new_id()}.wav"
                res = await worker.generate(
                    prompt=asset_snapshot.prompt or asset_snapshot.name,
                    duration=max(0.2, min(30.0, gen_duration)),
                    seed=(job.seed + idx) if job.seed is not None else None,
                    output_path=out_raw,
                    progress_cb=_progress_cb,
                    cancel_event=job.cancel_event,
                )
                raw_results.append(res)
        else:
            raise RuntimeError(f"Unknown audio engine: {asset_snapshot.engine}")

        if job.cancel_event.is_set():
            job.status = "cancelled"
            self._mark_asset_status(job.asset_id, "pending")
            await self._update_job(job, message="Cancelled")
            return

        dsp_mod = _load_optional_module("app.services.audio_dsp")
        if dsp_mod is None or not hasattr(dsp_mod, "process_take"):
            raise RuntimeError("Audio DSP module (audio_dsp.py) is not installed yet.")

        created_ids: list[str] = []
        with Session(get_engine()) as session:
            asset = session.get(AudioAsset, job.asset_id)
            if asset is None:
                raise RuntimeError("Asset was deleted while generating.")
            existing_takes = list(
                session.exec(select(AudioTake).where(AudioTake.asset_id == asset.id))
            )
            next_num = max((t.take_number for t in existing_takes), default=0) + 1

            total_res = max(1, len(raw_results))
            for idx, item in enumerate(raw_results):
                await self._update_job(
                    job,
                    progress=76.0 + ((idx / total_res) * 20.0),
                    message=f"Mastering take {next_num} (loop/trim + 2-pass loudnorm)...",
                )
                take_id = new_id()
                stem = f"{asset.slug}_take{next_num}_{take_id[:6]}"
                dsp_out = await asyncio.to_thread(
                    dsp_mod.process_take,
                    input_path=Path(item["audio_path"]),
                    output_dir=processed_dir,
                    stem=stem,
                    duration_sec=asset.duration_sec,
                    is_loop=asset.is_loop,
                    crossfade_sec=asset.crossfade_sec,
                    bpm=asset.bpm,
                    target_lufs=asset.target_lufs,
                )

                abc_score = item.get("abc_score") or asset.abc_score or ""
                take = AudioTake(
                    id=take_id,
                    asset_id=asset.id,
                    take_number=next_num,
                    engine_used=asset.engine,
                    seed=item.get("seed"),
                    prompt_used=asset.prompt,
                    abc_score=abc_score,
                    raw_path=str(item["audio_path"]),
                    wav_path=dsp_out.get("wav_path"),
                    mp3_path=dsp_out.get("mp3_path"),
                    aac_path=dsp_out.get("aac_path"),
                    actual_duration_sec=dsp_out.get("actual_duration_sec"),
                    lufs_measured=dsp_out.get("lufs_measured"),
                    true_peak_db=dsp_out.get("true_peak_db"),
                    is_selected=False,
                )
                session.add(take)
                created_ids.append(take.id)
                next_num += 1

            # Auto-select newly created take:
            # - For single-take regenerate, select the new take so it becomes active.
            # - For multi-variation Foundation generation, select the first take only if none selected yet.
            if created_ids:
                should_select_id = None
                if job.variations == 1:
                    should_select_id = created_ids[-1]
                elif not asset.selected_take_id:
                    should_select_id = created_ids[0]

                if should_select_id:
                    all_takes = list(
                        session.exec(select(AudioTake).where(AudioTake.asset_id == asset.id))
                    )
                    for t in all_takes:
                        t.is_selected = t.id == should_select_id
                        session.add(t)
                    asset.selected_take_id = should_select_id

                # If Foundation generated ABC score and asset had none, store first ABC on asset
                if not asset.abc_score:
                    first_abc = next((r.get("abc_score") for r in raw_results if r.get("abc_score")), "")
                    if first_abc:
                        asset.abc_score = first_abc

                asset.status = "ready"
                asset.updated_at = utc_now()
                session.add(asset)
                session.commit()

        job.created_take_ids = created_ids
        job.status = "completed"
        await self._update_job(
            job,
            progress=100.0,
            message=f"Completed {len(created_ids)} take(s).",
        )


job_queue = SequentialGPUJobQueue()
