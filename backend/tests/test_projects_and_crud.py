"""Tests for Project CRUD, Asset CRUD, Foundation lock/unlock, Takes, and Settings."""

from __future__ import annotations

from pathlib import Path

from sqlmodel import Session

from app.db import AudioTake, get_engine


def test_health_and_settings(client):
    resp = client.get("/api/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert "engines" in body

    s_resp = client.get("/api/settings")
    assert s_resp.status_code == 200
    assert s_resp.json()["llm_provider"] == "none"

    patch_resp = client.patch(
        "/api/settings",
        json={
            "llm_provider": "openai",
            "llm_model": "gpt-4o-mini",
            "llm_api_key": "sk-test-1234567890",
            "tangoflux_device": "cpu",
        },
    )
    assert patch_resp.status_code == 200
    data = patch_resp.json()
    assert data["llm_provider"] == "openai"
    assert data["llm_api_key_set"] is True
    assert data["llm_api_key_masked"].startswith("sk-t")
    assert data["tangoflux_device"] == "cpu"


def test_project_and_asset_full_crud(client, test_env):
    # Create project
    r = client.post(
        "/api/projects",
        json={"name": "Starlight Bastion", "theme": "Celestial fantasy tactics", "create_default_manifest": True},
    )
    assert r.status_code == 200
    proj = r.json()
    pid = proj["id"]
    assert proj["slug"] == "starlight-bastion"
    assert len(proj["assets"]) >= 8
    cats = {a["category"] for a in proj["assets"]}
    assert cats == {"exploration_loop", "combat_loop", "fanfare", "transition", "sfx"}

    # List & search
    listed = client.get("/api/projects", params={"q": "starlight"}).json()
    assert len(listed) == 1
    assert listed[0]["id"] == pid

    # Update project
    upd = client.patch(f"/api/projects/{pid}", json={"name": "Starlight Bastion Redux", "target_lufs": -14.0})
    assert upd.status_code == 200
    assert upd.json()["name"] == "Starlight Bastion Redux"
    assert upd.json()["target_lufs"] == -14.0

    # Duplicate project
    dup = client.post(f"/api/projects/{pid}/duplicate")
    assert dup.status_code == 200
    dup_proj = dup.json()
    assert dup_proj["id"] != pid
    assert "(Copy)" in dup_proj["name"]
    assert len(dup_proj["assets"]) == len(proj["assets"])

    # Create custom asset
    new_asset = client.post(
        f"/api/projects/{pid}/assets",
        json={
            "name": "Portal Transition Cue",
            "category": "transition",
            "engine": "ace_flash",
            "derivation_mode": "abc_adapted",
            "duration_sec": 5.0,
            "bpm": 110,
            "keyscale": "G major",
            "is_loop": False,
        },
    ).json()
    aid = new_asset["id"]
    assert new_asset["slug"] == "portal-transition-cue"

    # Update asset
    patched = client.patch(f"/api/assets/{aid}", json={"duration_sec": 6.5, "engine": "tangoflux"}).json()
    assert patched["duration_sec"] == 6.5
    assert patched["engine"] == "tangoflux"

    # Duplicate asset
    dup_a = client.post(f"/api/assets/{aid}/duplicate").json()
    assert dup_a["id"] != aid

    # Reorder assets
    all_ids = [a["id"] for a in client.get(f"/api/projects/{pid}/assets").json()]
    reversed_ids = list(reversed(all_ids))
    reordered = client.post(f"/api/projects/{pid}/assets/reorder", json={"asset_ids": reversed_ids}).json()
    assert [a["id"] for a in reordered] == reversed_ids

    # Add dummy takes & test Foundation lock/unlock + take select/stream/delete
    foundation_asset = next(a for a in proj["assets"] if a["derivation_mode"] == "foundation")
    wav_file = Path(test_env["data_dir"]) / "dummy.wav"
    wav_file.write_bytes(b"RIFF\x24\x00\x00\x00WAVEfmt ")
    with Session(get_engine()) as session:
        t1 = AudioTake(
            asset_id=foundation_asset["id"],
            take_number=1,
            engine_used="ace_flash",
            seed=42,
            abc_score="X:1\nT:Exploration Theme\nM:4/4\nL:1/8\nQ:1/4=96\nK:D\n|: D2 F2 A2 d2 :|\n",
            wav_path=str(wav_file),
            mp3_path=str(wav_file),
            actual_duration_sec=60.0,
            lufs_measured=-16.0,
            true_peak_db=-1.1,
        )
        t2 = AudioTake(
            asset_id=foundation_asset["id"],
            take_number=2,
            engine_used="ace_flash",
            seed=99,
            wav_path=str(wav_file),
            mp3_path=str(wav_file),
            actual_duration_sec=60.0,
            lufs_measured=-15.9,
            true_peak_db=-1.0,
        )
        session.add(t1)
        session.add(t2)
        session.commit()
        t1_id, t2_id = t1.id, t2.id

    # Stream audio
    audio_resp = client.get(f"/api/takes/{t1_id}/audio")
    assert audio_resp.status_code == 200
    assert audio_resp.content.startswith(b"RIFF")

    # Lock Foundation
    locked = client.post(
        f"/api/projects/{pid}/foundation/lock",
        json={"asset_id": foundation_asset["id"], "take_id": t1_id},
    ).json()
    assert locked["foundation_locked"] is True
    assert locked["foundation_take_id"] == t1_id

    # Select take 2
    sel = client.post(f"/api/assets/{foundation_asset['id']}/takes/{t2_id}/select").json()
    assert sel["selected_take_id"] == t2_id

    # Unlock Foundation
    unlocked = client.post(f"/api/projects/{pid}/foundation/unlock").json()
    assert unlocked["foundation_locked"] is False

    # Delete take 2
    del_t = client.delete(f"/api/assets/{foundation_asset['id']}/takes/{t2_id}")
    assert del_t.status_code == 200

    # Delete asset & projects
    assert client.delete(f"/api/assets/{dup_a['id']}").status_code == 200
    assert client.delete(f"/api/projects/{dup_proj['id']}").status_code == 200
    assert client.delete(f"/api/projects/{pid}").status_code == 200
    assert client.get(f"/api/projects/{pid}").status_code == 404


def test_patch_asset_with_inspector_null_fields_regression(client):
    """Regression: AssetInspector sends null for empty abc_score/trigger/implementation_notes/bpm/keyscale."""
    proj = client.post("/api/projects", json={"name": "Inspector Save Test"}).json()
    sfx = next(a for a in proj["assets"] if a["category"] == "sfx")

    resp = client.patch(
        f"/api/assets/{sfx['id']}",
        json={
            "name": sfx["name"],
            "slug": sfx["slug"],
            "category": sfx["category"],
            "engine": sfx["engine"],
            "derivation_mode": "abc_adapted",
            "prompt": sfx["prompt"],
            "lyrics_tags": "",
            "abc_score": None,
            "duration_sec": 0.5,
            "crossfade_sec": 0.0,
            "bpm": None,
            "keyscale": None,
            "timesignature": "4",
            "is_loop": False,
            "target_lufs": -16.0,
            "trigger": None,
            "implementation_notes": None,
        },
    )
    assert resp.status_code == 200, resp.text
    updated = resp.json()
    assert updated["slug"] == sfx["slug"]
    assert updated["duration_sec"] == 0.5
    assert updated["derivation_mode"] == "abc_adapted"
    assert updated["bpm"] is None
    assert updated["keyscale"] is None
    assert updated["abc_score"] == ""
    assert updated["trigger"] == ""
    assert updated["implementation_notes"] == ""


def test_local_llm_models_and_unload_endpoints(client, monkeypatch):
    import httpx
    from app.services import llm_client

    loaded_state = {"models": [{"name": "qwen2.5:14b"}]}

    class FakeResponse:
        def __init__(self, status_code: int, payload: dict):
            self.status_code = status_code
            self._payload = payload

        def json(self):
            return self._payload

        def raise_for_status(self):
            if self.status_code >= 400:
                raise RuntimeError(f"HTTP {self.status_code}")

    class FakeAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def get(self, url: str, **kwargs):
            if url.endswith("/api/ps"):
                return FakeResponse(200, {"models": list(loaded_state["models"])})
            if url.endswith("/api/tags"):
                return FakeResponse(
                    200,
                    {
                        "models": [
                            {"name": "qwen2.5:14b", "size": 9_000_000_000},
                            {"name": "llama3.2:latest", "size": 2_000_000_000},
                        ]
                    },
                )
            if url.endswith("/v1/models"):
                return FakeResponse(200, {"data": [{"id": "lmstudio-qwen-7b"}]})
            return FakeResponse(404, {})

        async def post(self, url: str, json=None, **kwargs):
            if url.endswith("/api/generate") and json and json.get("keep_alive") == 0:
                loaded_state["models"] = [
                    m for m in loaded_state["models"] if m["name"] != json["model"]
                ]
                return FakeResponse(200, {"done": True})
            return FakeResponse(404, {})

    monkeypatch.setattr(httpx, "AsyncClient", FakeAsyncClient)

    # 1. Auto-detect Ollama models + loaded VRAM flag
    det = client.post(
        "/api/settings/llm/models",
        json={"provider": "ollama", "base_url": "http://localhost:11434/v1"},
    )
    assert det.status_code == 200
    dbody = det.json()
    assert dbody["ok"] is True
    assert dbody["loaded_models"] == ["qwen2.5:14b"]
    by_id = {m["id"]: m for m in dbody["models"]}
    assert by_id["qwen2.5:14b"]["loaded"] is True
    assert by_id["llama3.2:latest"]["loaded"] is False

    # 2. Unload Ollama VRAM
    unl = client.post(
        "/api/settings/llm/unload",
        json={"provider": "ollama", "base_url": "http://localhost:11434/v1"},
    )
    assert unl.status_code == 200
    ubody = unl.json()
    assert ubody["ok"] is True
    assert ubody["unloaded"] == ["qwen2.5:14b"]
    assert loaded_state["models"] == []

    # 3. Auto-detect LM Studio models
    lms = client.post(
        "/api/settings/llm/models",
        json={"provider": "lmstudio", "base_url": "http://localhost:1234/v1"},
    )
    assert lms.status_code == 200
    lbody = lms.json()
    assert lbody["ok"] is True
    assert [m["id"] for m in lbody["models"]] == ["lmstudio-qwen-7b"]
