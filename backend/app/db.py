"""SQLite / SQLModel database models and session management for ToneAnvil."""

from __future__ import annotations

import json
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Generator, Optional

from sqlalchemy import event
from sqlmodel import Field, Session, SQLModel, create_engine, select

from app.config import ACE_BASE_URL, DB_PATH, DEFAULT_TARGET_LUFS, EXPORTS_DIR, ensure_directories


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def new_id() -> str:
    return uuid.uuid4().hex[:12]


def slugify(value: str, fallback: str = "item") -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9]+", "-", (value or "").strip().lower()).strip("-")
    return cleaned[:64] or fallback


def default_style_bible(game_title: str = "", theme: str = "") -> dict[str, Any]:
    return {
        "game_title": game_title,
        "theme": theme,
        "art_audio_direction": "",
        "instrumentation": {
            "melodic": "",
            "harmonic": "",
            "power": "",
            "texture": "",
        },
        "dos": [],
        "donts": [],
        "mood_zones": [],
        "mix_priorities": [],
        "target_lufs_mobile": -16.0,
        "target_lufs_desktop": -14.0,
        "implementation_notes": [],
    }


class Project(SQLModel, table=True):
    id: str = Field(default_factory=new_id, primary_key=True)
    slug: str = Field(index=True)
    name: str
    description: str = ""
    theme: str = ""
    style_bible_json: str = Field(default_factory=lambda: json.dumps(default_style_bible()))
    gdd_filename: Optional[str] = None
    gdd_raw_text: Optional[str] = None
    target_lufs: float = DEFAULT_TARGET_LUFS
    export_dir: str = ""
    foundation_asset_id: Optional[str] = None
    foundation_take_id: Optional[str] = None
    created_at: str = Field(default_factory=utc_now)
    updated_at: str = Field(default_factory=utc_now)

    @property
    def style_bible(self) -> dict[str, Any]:
        try:
            data = json.loads(self.style_bible_json or "{}")
            base = default_style_bible(self.name, self.theme)
            base.update(data)
            if not isinstance(base.get("instrumentation"), dict):
                base["instrumentation"] = default_style_bible()["instrumentation"]
            return base
        except Exception:
            return default_style_bible(self.name, self.theme)

    def set_style_bible(self, bible: dict[str, Any]) -> None:
        merged = default_style_bible(self.name, self.theme)
        merged.update(bible or {})
        self.style_bible_json = json.dumps(merged)


class AudioAsset(SQLModel, table=True):
    id: str = Field(default_factory=new_id, primary_key=True)
    project_id: str = Field(index=True, foreign_key="project.id")
    order_index: int = 0
    slug: str = Field(index=True)
    name: str
    category: str = "exploration_loop"  # exploration_loop | combat_loop | fanfare | transition | sfx
    engine: str = "ace_flash"  # ace_flash | tangoflux
    derivation_mode: str = "independent"  # foundation | abc_adapted | independent
    prompt: str = ""
    lyrics_tags: str = "[Instrumental]"
    abc_score: str = ""
    duration_sec: float = 30.0
    bpm: Optional[int] = None
    keyscale: Optional[str] = None
    timesignature: str = "4"
    is_loop: bool = False
    crossfade_sec: float = 2.0
    target_lufs: float = DEFAULT_TARGET_LUFS
    trigger: str = ""
    implementation_notes: str = ""
    selected_take_id: Optional[str] = None
    status: str = "pending"  # pending | generating | ready | failed
    created_at: str = Field(default_factory=utc_now)
    updated_at: str = Field(default_factory=utc_now)


class AudioTake(SQLModel, table=True):
    id: str = Field(default_factory=new_id, primary_key=True)
    asset_id: str = Field(index=True, foreign_key="audioasset.id")
    take_number: int = 1
    engine_used: str = "ace_flash"
    seed: Optional[int] = None
    prompt_used: str = ""
    abc_score: str = ""
    raw_path: Optional[str] = None
    wav_path: Optional[str] = None
    mp3_path: Optional[str] = None
    aac_path: Optional[str] = None
    actual_duration_sec: Optional[float] = None
    lufs_measured: Optional[float] = None
    true_peak_db: Optional[float] = None
    is_selected: bool = False
    created_at: str = Field(default_factory=utc_now)


class AppSettings(SQLModel, table=True):
    id: int = Field(default=1, primary_key=True)
    llm_provider: str = "none"  # ollama | lmstudio | openai | gemini | anthropic | none
    llm_base_url: str = "http://localhost:11434/v1"
    llm_model: str = "qwen2.5:14b"
    llm_api_key: str = ""
    tangoflux_device: str = "auto"  # auto | cuda | cpu
    default_target_lufs: float = DEFAULT_TARGET_LUFS
    default_export_dir: str = str(EXPORTS_DIR)
    ace_base_url: str = ACE_BASE_URL
    updated_at: str = Field(default_factory=utc_now)


_engine = None


def get_engine(db_path: Optional[Path] = None):
    global _engine
    if db_path is not None:
        url = f"sqlite:///{db_path.as_posix()}"
        eng = create_engine(url, connect_args={"check_same_thread": False})
        _attach_sqlite_pragmas(eng)
        return eng
    if _engine is None:
        ensure_directories()
        url = f"sqlite:///{DB_PATH.as_posix()}"
        _engine = create_engine(url, connect_args={"check_same_thread": False})
        _attach_sqlite_pragmas(_engine)
    return _engine


def _attach_sqlite_pragmas(eng) -> None:
    @event.listens_for(eng, "connect")
    def _set_sqlite_pragma(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.close()


def init_db(engine=None) -> None:
    ensure_directories()
    eng = engine or get_engine()
    SQLModel.metadata.create_all(eng)
    with Session(eng) as session:
        settings = session.get(AppSettings, 1)
        if settings is None:
            session.add(AppSettings(id=1, default_export_dir=str(EXPORTS_DIR), ace_base_url=ACE_BASE_URL))
            session.commit()


def reset_engine_for_tests(db_path: Path) -> None:
    global _engine
    if _engine is not None:
        _engine.dispose()
    _engine = get_engine(db_path)
    init_db(_engine)


def get_session() -> Generator[Session, None, None]:
    with Session(get_engine()) as session:
        yield session


def get_or_create_settings(session: Session) -> AppSettings:
    settings = session.get(AppSettings, 1)
    if settings is None:
        settings = AppSettings(id=1, default_export_dir=str(EXPORTS_DIR), ace_base_url=ACE_BASE_URL)
        session.add(settings)
        session.commit()
        session.refresh(settings)
    return settings


def serialize_take(take: AudioTake) -> dict[str, Any]:
    return {
        "id": take.id,
        "asset_id": take.asset_id,
        "take_number": take.take_number,
        "engine_used": take.engine_used,
        "seed": take.seed,
        "prompt_used": take.prompt_used,
        "abc_score": take.abc_score or "",
        "wav_path": take.wav_path,
        "mp3_path": take.mp3_path,
        "aac_path": take.aac_path,
        "actual_duration_sec": take.actual_duration_sec,
        "lufs_measured": take.lufs_measured,
        "true_peak_db": take.true_peak_db,
        "is_selected": take.is_selected,
        "created_at": take.created_at,
    }


def serialize_asset(asset: AudioAsset, takes: Optional[list[AudioTake]] = None) -> dict[str, Any]:
    takes_list = sorted(takes or [], key=lambda t: t.take_number)
    return {
        "id": asset.id,
        "project_id": asset.project_id,
        "order_index": asset.order_index,
        "slug": asset.slug,
        "name": asset.name,
        "category": asset.category,
        "engine": asset.engine,
        "derivation_mode": asset.derivation_mode,
        "prompt": asset.prompt,
        "lyrics_tags": asset.lyrics_tags,
        "abc_score": asset.abc_score or "",
        "duration_sec": asset.duration_sec,
        "bpm": asset.bpm,
        "keyscale": asset.keyscale,
        "timesignature": asset.timesignature,
        "is_loop": asset.is_loop,
        "crossfade_sec": asset.crossfade_sec,
        "target_lufs": asset.target_lufs,
        "trigger": asset.trigger,
        "implementation_notes": asset.implementation_notes,
        "selected_take_id": asset.selected_take_id,
        "status": asset.status,
        "takes": [serialize_take(t) for t in takes_list],
        "created_at": asset.created_at,
        "updated_at": asset.updated_at,
    }


def serialize_project_summary(session: Session, project: Project) -> dict[str, Any]:
    assets = list(
        session.exec(
            select(AudioAsset).where(AudioAsset.project_id == project.id)
        )
    )
    ready_count = sum(1 for a in assets if a.status == "ready" and a.selected_take_id)
    return {
        "id": project.id,
        "slug": project.slug,
        "name": project.name,
        "description": project.description,
        "theme": project.theme,
        "target_lufs": project.target_lufs,
        "export_dir": project.export_dir,
        "foundation_asset_id": project.foundation_asset_id,
        "foundation_take_id": project.foundation_take_id,
        "foundation_locked": bool(project.foundation_asset_id and project.foundation_take_id),
        "total_assets": len(assets),
        "ready_assets": ready_count,
        "created_at": project.created_at,
        "updated_at": project.updated_at,
    }


def serialize_project_detail(session: Session, project: Project) -> dict[str, Any]:
    summary = serialize_project_summary(session, project)
    assets = list(
        session.exec(
            select(AudioAsset)
            .where(AudioAsset.project_id == project.id)
            .order_by(AudioAsset.order_index, AudioAsset.created_at)
        )
    )
    asset_ids = [a.id for a in assets]
    takes_by_asset: dict[str, list[AudioTake]] = {aid: [] for aid in asset_ids}
    if asset_ids:
        all_takes = list(
            session.exec(
                select(AudioTake).where(AudioTake.asset_id.in_(asset_ids))
            )
        )
        for take in all_takes:
            takes_by_asset.setdefault(take.asset_id, []).append(take)

    summary.update(
        {
            "style_bible": project.style_bible,
            "gdd_filename": project.gdd_filename,
            "gdd_raw_text": project.gdd_raw_text,
            "assets": [serialize_asset(a, takes_by_asset.get(a.id, [])) for a in assets],
        }
    )
    return summary
