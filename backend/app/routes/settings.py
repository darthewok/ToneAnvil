"""Settings (LLM BYOK/Local), Test Connection, Engine Health, and ACE Flash control."""

from __future__ import annotations

import importlib
from typing import Any, Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlmodel import Session

from app.db import AppSettings, get_or_create_settings, get_session, utc_now
from app.services.llm_client import (
    detect_local_llm_models,
    test_llm_connection,
    unload_local_llm,
)

router = APIRouter(prefix="/api/settings", tags=["settings"])


class SettingsUpdate(BaseModel):
    llm_provider: Optional[str] = None
    llm_base_url: Optional[str] = None
    llm_model: Optional[str] = None
    llm_api_key: Optional[str] = None
    tangoflux_device: Optional[str] = None
    default_target_lufs: Optional[float] = None
    default_export_dir: Optional[str] = None
    ace_base_url: Optional[str] = None


class TestLLMRequest(BaseModel):
    llm_provider: Optional[str] = None
    llm_base_url: Optional[str] = None
    llm_model: Optional[str] = None
    llm_api_key: Optional[str] = None


class LocalLLMModelsRequest(BaseModel):
    provider: Optional[str] = None
    base_url: Optional[str] = None


class LocalLLMUnloadRequest(BaseModel):
    provider: Optional[str] = None
    base_url: Optional[str] = None
    model: Optional[str] = None


def _mask_key(key: str) -> str:
    if not key:
        return ""
    if len(key) <= 8:
        return "*" * len(key)
    return f"{key[:4]}...{key[-4:]}"


def serialize_settings(s: AppSettings) -> dict[str, Any]:
    return {
        "llm_provider": s.llm_provider,
        "llm_base_url": s.llm_base_url,
        "llm_model": s.llm_model,
        "llm_api_key_set": bool(s.llm_api_key),
        "llm_api_key_masked": _mask_key(s.llm_api_key),
        "tangoflux_device": s.tangoflux_device,
        "default_target_lufs": s.default_target_lufs,
        "default_export_dir": s.default_export_dir,
        "ace_base_url": s.ace_base_url,
    }


def _safe_import(name: str):
    try:
        return importlib.import_module(name)
    except Exception:
        return None


async def collect_engine_health(settings: AppSettings) -> dict[str, Any]:
    # ACE Flash health
    ace_health: dict[str, Any] = {
        "available": False,
        "url": settings.ace_base_url,
        "status": "unavailable",
        "model": None,
        "backend": None,
        "vram_gb": None,
        "error": "ACE Flash client module not loaded yet.",
    }
    ace_mod = _safe_import("app.services.ace_client")
    if ace_mod and hasattr(ace_mod, "AceClient"):
        try:
            client = ace_mod.AceClient(base_url=settings.ace_base_url)
            ace_health = await client.health()
        except Exception as exc:
            ace_health["error"] = str(exc)

    # TangoFlux health
    tf_health: dict[str, Any] = {
        "available": False,
        "loaded": False,
        "device": settings.tangoflux_device,
        "resolved_device": "cpu",
        "model_id": "declare-lab/TangoFlux",
        "error": "TangoFlux worker module not loaded yet.",
    }
    tf_mod = _safe_import("app.services.tangoflux_worker")
    if tf_mod and hasattr(tf_mod, "get_tangoflux_worker"):
        try:
            worker = tf_mod.get_tangoflux_worker(settings.tangoflux_device)
            tf_health = worker.health()
        except Exception as exc:
            tf_health["error"] = str(exc)

    # FFmpeg health
    ffmpeg_health: dict[str, Any] = {
        "available": False,
        "ffmpeg_path": None,
        "ffprobe_path": None,
        "version": None,
        "error": "Audio DSP module not loaded yet.",
    }
    dsp_mod = _safe_import("app.services.audio_dsp")
    if dsp_mod and hasattr(dsp_mod, "check_ffmpeg"):
        try:
            ffmpeg_health = dsp_mod.check_ffmpeg()
        except Exception as exc:
            ffmpeg_health["error"] = str(exc)

    return {
        "ace_flash": ace_health,
        "tangoflux": tf_health,
        "ffmpeg": ffmpeg_health,
    }


@router.get("")
def get_settings(session: Session = Depends(get_session)) -> dict[str, Any]:
    return serialize_settings(get_or_create_settings(session))


@router.patch("")
def update_settings(
    payload: SettingsUpdate,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    s = get_or_create_settings(session)
    data = payload.model_dump(exclude_unset=True)
    for k, v in data.items():
        if k == "llm_api_key" and v == "":
            # Allow clearing key explicitly
            s.llm_api_key = ""
        elif v is not None:
            setattr(s, k, v)
    s.updated_at = utc_now()
    session.add(s)
    session.commit()
    session.refresh(s)

    if "tangoflux_device" in data:
        tf_mod = _safe_import("app.services.tangoflux_worker")
        if tf_mod and hasattr(tf_mod, "get_tangoflux_worker"):
            try:
                tf_mod.get_tangoflux_worker(s.tangoflux_device).set_device(s.tangoflux_device)
            except Exception:
                pass

    return serialize_settings(s)


@router.post("/test-llm")
async def test_llm_route(
    payload: TestLLMRequest = TestLLMRequest(),
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    saved = get_or_create_settings(session)
    probe = AppSettings(
        id=saved.id,
        llm_provider=payload.llm_provider or saved.llm_provider,
        llm_base_url=payload.llm_base_url if payload.llm_base_url is not None else saved.llm_base_url,
        llm_model=payload.llm_model if payload.llm_model is not None else saved.llm_model,
        llm_api_key=payload.llm_api_key if payload.llm_api_key is not None else saved.llm_api_key,
    )
    return await test_llm_connection(probe)


@router.post("/llm/models")
async def detect_llm_models_route(
    payload: LocalLLMModelsRequest = LocalLLMModelsRequest(),
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    saved = get_or_create_settings(session)
    provider = payload.provider or saved.llm_provider
    base_url = payload.base_url if payload.base_url is not None else saved.llm_base_url
    return await detect_local_llm_models(provider=provider, base_url=base_url)


@router.post("/llm/unload")
async def unload_llm_route(
    payload: LocalLLMUnloadRequest = LocalLLMUnloadRequest(),
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    saved = get_or_create_settings(session)
    provider = payload.provider or saved.llm_provider
    base_url = payload.base_url if payload.base_url is not None else saved.llm_base_url
    return await unload_local_llm(
        provider=provider,
        base_url=base_url,
        model=payload.model,
    )


@router.get("/engines")
async def get_engines_health(session: Session = Depends(get_session)) -> dict[str, Any]:
    s = get_or_create_settings(session)
    return await collect_engine_health(s)


@router.post("/engines/ace/start")
async def start_ace_engine(session: Session = Depends(get_session)) -> dict[str, Any]:
    s = get_or_create_settings(session)
    ace_mod = _safe_import("app.services.ace_client")
    if ace_mod is None or not hasattr(ace_mod, "AceClient"):
        return {"ok": False, "message": "ACE Flash client module not available.", "health": None}
    client = ace_mod.AceClient(base_url=s.ace_base_url)
    res = await client.start_service()
    health = await client.health()
    return {"ok": bool(res.get("ok")), "message": res.get("message", ""), "health": health}


@router.post("/engines/ace/stop")
async def stop_ace_engine(session: Session = Depends(get_session)) -> dict[str, Any]:
    s = get_or_create_settings(session)
    ace_mod = _safe_import("app.services.ace_client")
    if ace_mod is None or not hasattr(ace_mod, "AceClient"):
        return {"ok": False, "message": "ACE Flash client module not available."}
    client = ace_mod.AceClient(base_url=s.ace_base_url)
    ok = await client.shutdown()
    return {
        "ok": ok,
        "message": "ACE Flash service shut down cleanly." if ok else "ACE Flash service was not running or failed to shut down.",
    }
