"""Tests for ABC adaptation and the sequential GPU job queue."""

from __future__ import annotations

import asyncio
import types
from pathlib import Path

from sqlmodel import Session

from app.db import AudioTake, get_engine
from app.services import job_queue as jq_mod


def test_abc_adaptation_requires_foundation_then_adapts(client, test_env):
    proj = client.post("/api/projects", json={"name": "Emberveil Test"}).json()
    pid = proj["id"]
    foundation = next(a for a in proj["assets"] if a["derivation_mode"] == "foundation")
    derived = next(a for a in proj["assets"] if a["derivation_mode"] == "abc_adapted")

    # Without locked foundation, adapt-abc returns 400
    err = client.post(f"/api/assets/{derived['id']}/adapt-abc", json={"use_llm": False})
    assert err.status_code == 400

    # Create foundation take with ABC score and lock it
    wav = Path(test_env["data_dir"]) / "f.wav"
    wav.write_bytes(b"RIFF....WAVE")
    with Session(get_engine()) as session:
        t = AudioTake(
            asset_id=foundation["id"],
            take_number=1,
            engine_used="ace_flash",
            abc_score=(
                "X:1\nT:Exploration Theme\nM:4/4\nL:1/8\nQ:1/4=96\nK:D\n"
                "|: D2 F2 A2 d2 | c2 A2 F2 E2 | D2 F2 A2 B2 | A6 z2 :|\n"
            ),
            wav_path=str(wav),
            mp3_path=str(wav),
        )
        session.add(t)
        session.commit()
        tid = t.id

    client.post(
        f"/api/projects/{pid}/foundation/lock",
        json={"asset_id": foundation["id"], "take_id": tid},
    )

    # Update derived asset to F major 104 BPM
    client.patch(f"/api/assets/{derived['id']}", json={"bpm": 104, "keyscale": "F major"})

    adapted = client.post(
        f"/api/assets/{derived['id']}/adapt-abc",
        json={"use_llm": False, "instructions": "Lighter harp and solo violin"},
    )
    assert adapted.status_code == 200
    body = adapted.json()
    assert body["mode"] == "heuristic"
    assert "Q:1/4=104" in body["asset"]["abc_score"]
    assert "K:F" in body["asset"]["abc_score"]
    assert "Lighter harp" in body["asset"]["prompt"]


def test_sequential_gpu_job_queue_executes_with_mocks(client, test_env, monkeypatch):
    proj = client.post("/api/projects", json={"name": "Queue Test"}).json()
    pid = proj["id"]
    foundation = next(a for a in proj["assets"] if a["derivation_mode"] == "foundation")
    sfx = next(a for a in proj["assets"] if a["category"] == "sfx")

    # Build fake ace_client, tangoflux_worker, audio_dsp modules
    class FakeAceClient:
        def __init__(self, base_url="http://127.0.0.1:23765"):
            self.base_url = base_url

        async def generate(self, **kwargs):
            out_dir = Path(kwargs["output_dir"])
            out_dir.mkdir(parents=True, exist_ok=True)
            results = []
            for i in range(kwargs.get("batch", 1)):
                p = out_dir / f"ace_{i}.wav"
                p.write_bytes(b"RIFF\x24\x00\x00\x00WAVE")
                results.append(
                    {
                        "audio_path": str(p),
                        "abc_score": "X:1\nT:Gen\nM:4/4\nL:1/8\nQ:1/4=96\nK:D\nD2 F2 A2 d2|\n"
                        if kwargs.get("abc")
                        else None,
                        "seed": 100 + i,
                        "duration_sec": kwargs["duration"],
                        "metadata": {},
                    }
                )
            return results

    class FakeTangoFluxWorker:
        def set_device(self, device):
            pass

        def unload(self):
            pass

        async def generate(self, **kwargs):
            p = Path(kwargs["output_path"])
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b"RIFF\x24\x00\x00\x00WAVE")
            return {"audio_path": str(p), "seed": 7, "duration_sec": kwargs["duration"], "sample_rate": 44100}

    fake_ace_mod = types.SimpleNamespace(AceClient=FakeAceClient)
    fake_tf_mod = types.SimpleNamespace(get_tangoflux_worker=lambda device="auto": FakeTangoFluxWorker())

    def fake_process_take(**kwargs):
        out_dir = Path(kwargs["output_dir"])
        out_dir.mkdir(parents=True, exist_ok=True)
        stem = kwargs["stem"]
        wav = out_dir / f"{stem}.wav"
        mp3 = out_dir / f"{stem}.mp3"
        wav.write_bytes(b"RIFF\x24\x00\x00\x00WAVE")
        mp3.write_bytes(b"ID3\x03\x00\x00\x00\x00\x00\x00")
        return {
            "wav_path": str(wav),
            "mp3_path": str(mp3),
            "aac_path": None,
            "actual_duration_sec": float(kwargs["duration_sec"]),
            "lufs_measured": float(kwargs["target_lufs"]),
            "true_peak_db": -1.1,
        }

    fake_dsp_mod = types.SimpleNamespace(process_take=fake_process_take)

    def fake_loader(name: str):
        return {
            "app.services.ace_client": fake_ace_mod,
            "app.services.tangoflux_worker": fake_tf_mod,
            "app.services.audio_dsp": fake_dsp_mod,
        }.get(name)

    monkeypatch.setattr(jq_mod, "_load_optional_module", fake_loader)

    # Enqueue 2 foundation variations + 1 SFX job
    j1 = client.post(
        f"/api/projects/{pid}/jobs/foundation",
        json={"asset_id": foundation["id"], "variations": 2},
    ).json()
    j2 = client.post(f"/api/assets/{sfx['id']}/jobs/generate", json={"variations": 1}).json()

    # Wait briefly for background queue inside TestClient event loop
    import time

    for _ in range(50):
        jobs = {j["id"]: j for j in client.get("/api/jobs", params={"project_id": pid}).json()}
        if jobs[j1["id"]]["status"] == "completed" and jobs[j2["id"]]["status"] == "completed":
            break
        time.sleep(0.05)

    jobs = {j["id"]: j for j in client.get("/api/jobs", params={"project_id": pid}).json()}
    assert jobs[j1["id"]]["status"] == "completed", f"j1 failed: {jobs[j1['id']]}"
    assert len(jobs[j1["id"]]["created_take_ids"]) == 2
    assert jobs[j2["id"]]["status"] == "completed", f"j2 failed: {jobs[j2['id']]}"
    assert len(jobs[j2["id"]]["created_take_ids"]) == 1

    # Verify foundation asset now has 2 takes and ABC score
    f_after = client.get(f"/api/assets/{foundation['id']}").json()
    assert f_after["status"] == "ready"
    assert len(f_after["takes"]) == 2
    assert "K:D" in f_after["abc_score"]


def test_batch_generate_all_assets_and_sfx_only_and_cancel_all(client, test_env, monkeypatch):
    import time

    proj = client.post("/api/projects", json={"name": "Batch Test"}).json()
    pid = proj["id"]
    sfx_count = sum(1 for a in proj["assets"] if a["category"] == "sfx")
    total_count = len(proj["assets"])

    class FakeAceClient:
        def __init__(self, base_url="http://127.0.0.1:23765"):
            self.base_url = base_url

        async def generate(self, **kwargs):
            out_dir = Path(kwargs["output_dir"])
            out_dir.mkdir(parents=True, exist_ok=True)
            p = out_dir / "ace_batch.wav"
            p.write_bytes(b"RIFF\x24\x00\x00\x00WAVE")
            return [{"audio_path": str(p), "abc_score": None, "seed": 11, "duration_sec": kwargs["duration"], "metadata": {}}]

    class FakeTangoFluxWorker:
        def set_device(self, device):
            pass

        def unload(self):
            pass

        async def generate(self, **kwargs):
            p = Path(kwargs["output_path"])
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b"RIFF\x24\x00\x00\x00WAVE")
            return {"audio_path": str(p), "seed": 22, "duration_sec": kwargs["duration"], "sample_rate": 44100}

    def fake_process_take(**kwargs):
        out_dir = Path(kwargs["output_dir"])
        out_dir.mkdir(parents=True, exist_ok=True)
        stem = kwargs["stem"]
        wav = out_dir / f"{stem}.wav"
        mp3 = out_dir / f"{stem}.mp3"
        wav.write_bytes(b"RIFF\x24\x00\x00\x00WAVE")
        mp3.write_bytes(b"ID3\x03\x00\x00\x00\x00\x00\x00")
        return {
            "wav_path": str(wav),
            "mp3_path": str(mp3),
            "aac_path": None,
            "actual_duration_sec": float(kwargs["duration_sec"]),
            "lufs_measured": float(kwargs["target_lufs"]),
            "true_peak_db": -1.0,
        }

    monkeypatch.setattr(
        jq_mod,
        "_load_optional_module",
        lambda name: {
            "app.services.ace_client": types.SimpleNamespace(AceClient=FakeAceClient),
            "app.services.tangoflux_worker": types.SimpleNamespace(get_tangoflux_worker=lambda device="auto": FakeTangoFluxWorker()),
            "app.services.audio_dsp": types.SimpleNamespace(process_take=fake_process_take),
        }.get(name),
    )

    # 1. Queue SFX-only batch (using category filter, adapt_abc_first=True safely ignored for SFX)
    sfx_jobs = client.post(
        f"/api/projects/{pid}/jobs/batch",
        json={"category": "sfx", "adapt_abc_first": True},
    )
    assert sfx_jobs.status_code == 200, sfx_jobs.text
    sfx_list = sfx_jobs.json()
    assert len(sfx_list) == sfx_count
    assert all(j["engine"] == "tangoflux" for j in sfx_list)

    # Wait for SFX batch to finish
    sfx_ids = {j["id"] for j in sfx_list}
    for _ in range(100):
        cur = {j["id"]: j for j in client.get("/api/jobs", params={"project_id": pid}).json()}
        if all(cur[jid]["status"] == "completed" for jid in sfx_ids):
            break
        time.sleep(0.05)
    cur = {j["id"]: j for j in client.get("/api/jobs", params={"project_id": pid}).json()}
    assert all(cur[jid]["status"] == "completed" for jid in sfx_ids)

    # 2. Queue ALL remaining pending assets (only_pending=True skips already-ready SFX)
    rem_jobs = client.post(
        f"/api/projects/{pid}/jobs/batch",
        json={"only_pending": True, "adapt_abc_first": True},
    )
    assert rem_jobs.status_code == 200, rem_jobs.text
    rem_list = rem_jobs.json()
    assert len(rem_list) == total_count - sfx_count

    # 3. Cancel-all endpoint cleanly cancels active/queued jobs
    c_resp = client.post(f"/api/projects/{pid}/jobs/cancel-all")
    assert c_resp.status_code == 200
    assert "cancelled_count" in c_resp.json()
