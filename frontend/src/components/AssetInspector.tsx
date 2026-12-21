import { useEffect, useState } from 'react';
import {
  CheckCircle2,
  Columns2,
  FileMusic,
  Headphones,
  RefreshCw,
  Save,
  SlidersHorizontal,
  Sparkles,
  Square,
  Trash2,
  Wand2,
} from 'lucide-react';
import { api } from '../api/client';
import type {
  AssetCategory,
  AudioAsset,
  AudioEngine,
  AudioTake,
  DerivationMode,
  Job,
  ProjectDetail,
} from '../api/types';
import { AudioPlayer } from './AudioPlayer';

type InspectorTab = 'parameters' | 'takes' | 'abc';

interface AssetInspectorProps {
  project: ProjectDetail;
  asset: AudioAsset | null;
  activeJobs: Job[];
  recentJobs: Job[];
  onRefreshProject: () => Promise<void>;
}

export function AssetInspector({
  project,
  asset,
  activeJobs,
  recentJobs,
  onRefreshProject,
}: AssetInspectorProps) {
  const [subTab, setSubTab] = useState<InspectorTab>('parameters');

  const [name, setName] = useState('');
  const [slug, setSlug] = useState('');
  const [category, setCategory] = useState<AssetCategory>('sfx');
  const [engine, setEngine] = useState<AudioEngine>('tangoflux');
  const [derivationMode, setDerivationMode] = useState<DerivationMode>('independent');
  const [prompt, setPrompt] = useState('');
  const [lyricsTags, setLyricsTags] = useState('');
  const [abcScore, setAbcScore] = useState('');
  const [durationSec, setDurationSec] = useState(2.0);
  const [crossfadeSec, setCrossfadeSec] = useState(2.0);
  const [bpm, setBpm] = useState<string>('');
  const [keyscale, setKeyscale] = useState('');
  const [timesignature, setTimesignature] = useState('4');
  const [isLoop, setIsLoop] = useState(false);
  const [targetLufs, setTargetLufs] = useState(-16.0);
  const [trigger, setTrigger] = useState('');
  const [implementationNotes, setImplementationNotes] = useState('');

  const [dirty, setDirty] = useState(false);
  const [saving, setSaving] = useState(false);
  const [adapting, setAdapting] = useState(false);
  const [generating, setGenerating] = useState(false);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  // A/B waveform comparison (up to 2 take IDs)
  const [compareIds, setCompareIds] = useState<string[]>([]);

  useEffect(() => {
    if (!asset) return;
    setName(asset.name);
    setSlug(asset.slug);
    setCategory(asset.category);
    setEngine(asset.engine);
    setDerivationMode(asset.derivation_mode);
    setPrompt(asset.prompt || '');
    setLyricsTags(asset.lyrics_tags || '');
    setAbcScore(asset.abc_score || '');
    setDurationSec(asset.duration_sec);
    setCrossfadeSec(asset.crossfade_sec);
    setBpm(asset.bpm != null ? String(asset.bpm) : '');
    setKeyscale(asset.keyscale || '');
    setTimesignature(asset.timesignature || '4');
    setIsLoop(asset.is_loop);
    setTargetLufs(asset.target_lufs);
    setTrigger(asset.trigger || '');
    setImplementationNotes(asset.implementation_notes || '');
    setDirty(false);
    setStatusMsg(null);
    setErrorMsg(null);
    setCompareIds([]);
    if (asset.engine !== 'ace_flash') {
      setSubTab((prev) => (prev === 'abc' ? 'parameters' : prev));
    }
  }, [asset?.id, asset?.updated_at]);

  if (!asset) {
    return (
      <aside className="inspector-pane studio-inspector-pane">
        <div className="inspector-scroll">
          <div className="empty-state" style={{ padding: '28px 14px' }}>
            <FileMusic size={26} color="var(--navy)" />
            <h3>Asset Inspector</h3>
            <p className="small">
              Select any row in the Audio Asset Manifest to edit parameters, adapt its ABC musical
              score, generate takes, and compare waveforms.
            </p>
          </div>
        </div>
      </aside>
    );
  }

  const assetActiveJob = activeJobs.find((j) => j.asset_id === asset.id);
  const lastFailedJob = recentJobs.find(
    (j) => j.asset_id === asset.id && j.status === 'failed'
  );

  const sortedTakes = [...asset.takes].sort((a, b) => b.take_number - a.take_number);
  const selectedTake =
    asset.takes.find((t) => t.id === asset.selected_take_id || t.is_selected) ?? null;
  const comparedTakes = compareIds
    .map((id) => asset.takes.find((t) => t.id === id))
    .filter((t): t is AudioTake => Boolean(t));

  const handleSave = async (): Promise<boolean> => {
    setSaving(true);
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      await api.updateAsset(asset.id, {
        name: name.trim(),
        slug: slug.trim(),
        category,
        engine,
        derivation_mode: derivationMode,
        prompt,
        lyrics_tags: lyricsTags,
        abc_score: abcScore.trim() || null,
        duration_sec: Number(durationSec) || 1.0,
        crossfade_sec: Number(crossfadeSec) || 0,
        bpm: bpm.trim() ? Number(bpm) : null,
        keyscale: keyscale.trim() || null,
        timesignature: timesignature.trim() || '4',
        is_loop: isLoop,
        target_lufs: Number(targetLufs),
        trigger: trigger.trim() || null,
        implementation_notes: implementationNotes.trim() || null,
      });
      setDirty(false);
      setStatusMsg('Asset parameters saved.');
      await onRefreshProject();
      return true;
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Failed to save asset');
      return false;
    } finally {
      setSaving(false);
    }
  };

  const handleAdaptAbc = async () => {
    if (dirty) {
      const ok = await handleSave();
      if (!ok) return;
    }
    setAdapting(true);
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      const res = await api.adaptAbc(asset.id, {});
      setAbcScore(res.asset.abc_score || '');
      setPrompt(res.asset.prompt || '');
      setLyricsTags(res.asset.lyrics_tags || '');
      setDirty(false);
      setStatusMsg(`ABC adapted (${res.mode}): ${res.notes}`);
      await onRefreshProject();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'ABC adaptation failed');
    } finally {
      setAdapting(false);
    }
  };

  const handleGenerate = async () => {
    if (dirty) {
      const ok = await handleSave();
      if (!ok) return;
    }
    setGenerating(true);
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      await api.generateAsset(asset.id, { variations: 1 });
      setStatusMsg('Generation queued.');
      setSubTab('takes');
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Failed to queue generation');
    } finally {
      setGenerating(false);
    }
  };

  const handleCancelJob = async () => {
    if (!assetActiveJob) return;
    try {
      await api.cancelJob(assetActiveJob.id);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Failed to cancel job');
    }
  };

  const handleSelectTake = async (take: AudioTake) => {
    setErrorMsg(null);
    try {
      await api.selectTake(asset.id, take.id);
      setStatusMsg(`Selected Take #${take.take_number} as active deliverable.`);
      await onRefreshProject();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Failed to select take');
    }
  };

  const handleDeleteTake = async (take: AudioTake) => {
    setErrorMsg(null);
    try {
      await api.deleteTake(asset.id, take.id);
      setCompareIds((prev) => prev.filter((id) => id !== take.id));
      await onRefreshProject();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Failed to delete take');
    }
  };

  const toggleCompare = (takeId: string) => {
    setCompareIds((prev) => {
      if (prev.includes(takeId)) return prev.filter((id) => id !== takeId);
      if (prev.length >= 2) return [prev[1], takeId];
      return [...prev, takeId];
    });
  };

  return (
    <aside className="inspector-pane studio-inspector-pane" aria-label="Asset Inspector">
      {/* Pinned Header */}
      <div className="inspector-header">
        <div className="row-between">
          <div style={{ minWidth: 0 }}>
            <div className="row-gap" style={{ gap: 6 }}>
              <h3
                style={{
                  margin: 0,
                  color: 'var(--navy)',
                  fontSize: 14,
                  overflow: 'hidden',
                  textOverflow: 'ellipsis',
                  whiteSpace: 'nowrap',
                }}
              >
                {asset.name}
              </h3>
              {dirty && <span className="badge badge-warn">Unsaved</span>}
            </div>
            <div className="small muted mono">{asset.slug}</div>
          </div>

          <div className="row-actions">
            <button
              type="button"
              className="btn btn-sm"
              onClick={handleSave}
              disabled={saving || !dirty}
            >
              <Save size={13} />
              {saving ? 'Saving…' : 'Save'}
            </button>
            <button
              type="button"
              className="btn btn-sm btn-primary"
              onClick={handleGenerate}
              disabled={generating || Boolean(assetActiveJob)}
            >
              {asset.takes.length > 0 ? <RefreshCw size={13} /> : <Sparkles size={13} />}
              {assetActiveJob
                ? 'Generating…'
                : asset.takes.length > 0
                ? 'Regenerate'
                : 'Generate'}
            </button>
          </div>
        </div>
      </div>

      {/* Pinned Active Take Strip (audition immediately from any sub-tab) */}
      {selectedTake && (
        <div className="inspector-active-take">
          <AudioPlayer
            src={api.getTakeAudioUrl(selectedTake.id, 'mp3')}
            isLoop={asset.is_loop}
            height={34}
            compact
            lufsMeasured={selectedTake.lufs_measured}
            actualDurationSec={selectedTake.actual_duration_sec}
            label={`Active: Take #${selectedTake.take_number}`}
          />
        </div>
      )}

      {/* Inspector Sub-Tabs */}
      <div className="inspector-subtabs" role="tablist" aria-label="Inspector Sections">
        <button
          type="button"
          role="tab"
          aria-selected={subTab === 'parameters'}
          className={`inspector-subtab-btn ${subTab === 'parameters' ? 'active' : ''}`}
          onClick={() => setSubTab('parameters')}
        >
          <SlidersHorizontal size={12} />
          Parameters
        </button>

        <button
          type="button"
          role="tab"
          aria-selected={subTab === 'takes'}
          className={`inspector-subtab-btn ${subTab === 'takes' ? 'active' : ''}`}
          onClick={() => setSubTab('takes')}
        >
          <Headphones size={12} />
          Takes &amp; Audio ({sortedTakes.length})
          {assetActiveJob && <span className="status-dot warn" />}
        </button>

        {engine === 'ace_flash' && (
          <button
            type="button"
            role="tab"
            aria-selected={subTab === 'abc'}
            className={`inspector-subtab-btn ${subTab === 'abc' ? 'active' : ''}`}
            onClick={() => setSubTab('abc')}
          >
            <FileMusic size={12} />
            ABC Score
            {abcScore.trim() && (
              <span
                className="badge badge-der"
                style={{ padding: '0 5px', fontSize: 10 }}
                title="ABC score present"
              >
                •
              </span>
            )}
          </button>
        )}
      </div>

      {/* Dedicated Single Sub-Tab Scroll Body */}
      <div className="inspector-scroll">
        {errorMsg && (
          <div className="banner banner-block" style={{ marginBottom: 10 }}>
            <span>{errorMsg}</span>
          </div>
        )}
        {statusMsg && (
          <div className="banner banner-ok" style={{ marginBottom: 10 }}>
            <span>{statusMsg}</span>
          </div>
        )}

        {/* TAB 1: PARAMETERS */}
        {subTab === 'parameters' && (
          <div className="stack">
            <div className="grid-2">
              <div className="field">
                <label htmlFor="insp-name">Name</label>
                <input
                  id="insp-name"
                  type="text"
                  value={name}
                  onChange={(e) => {
                    setName(e.target.value);
                    setDirty(true);
                  }}
                />
              </div>
              <div className="field">
                <label htmlFor="insp-slug">Slug</label>
                <input
                  id="insp-slug"
                  type="text"
                  className="mono"
                  value={slug}
                  onChange={(e) => {
                    setSlug(e.target.value);
                    setDirty(true);
                  }}
                />
              </div>
            </div>

            <div className="grid-3">
              <div className="field">
                <label htmlFor="insp-cat">Category</label>
                <select
                  id="insp-cat"
                  value={category}
                  onChange={(e) => {
                    setCategory(e.target.value as AssetCategory);
                    setDirty(true);
                  }}
                >
                  <option value="exploration_loop">Exploration Loop</option>
                  <option value="combat_loop">Combat / Boss Loop</option>
                  <option value="fanfare">Level-Up / Victory Fanfare</option>
                  <option value="transition">Transition</option>
                  <option value="sfx">UI &amp; Foley SFX</option>
                </select>
              </div>
              <div className="field">
                <label htmlFor="insp-engine">Engine</label>
                <select
                  id="insp-engine"
                  value={engine}
                  onChange={(e) => {
                    setEngine(e.target.value as AudioEngine);
                    setDirty(true);
                  }}
                >
                  <option value="ace_flash">ACE Flash</option>
                  <option value="tangoflux">TangoFlux</option>
                </select>
              </div>
              <div className="field">
                <label htmlFor="insp-deriv">Derivation</label>
                <select
                  id="insp-deriv"
                  value={derivationMode}
                  onChange={(e) => {
                    setDerivationMode(e.target.value as DerivationMode);
                    setDirty(true);
                  }}
                >
                  <option value="foundation">Foundation</option>
                  <option value="abc_adapted">ABC Adapted</option>
                  <option value="independent">Independent</option>
                </select>
              </div>
            </div>

            <div className="row-between">
              <div className="seg-toggle" role="group" aria-label="Loop or One-Shot">
                <button
                  type="button"
                  className={isLoop ? 'active-primary' : ''}
                  onClick={() => {
                    setIsLoop(true);
                    setDirty(true);
                  }}
                >
                  Seamless Loop
                </button>
                <button
                  type="button"
                  className={!isLoop ? 'active-primary' : ''}
                  onClick={() => {
                    setIsLoop(false);
                    setDirty(true);
                  }}
                >
                  One-Shot
                </button>
              </div>
              <span className="small muted">
                {isLoop ? 'FFmpeg tail-to-head crossfade' : '8ms fade-in + 80ms tail fade'}
              </span>
            </div>

            <div className="grid-4">
              <div className="field">
                <label htmlFor="insp-dur">Dur (s)</label>
                <input
                  id="insp-dur"
                  type="number"
                  step="0.1"
                  min="0.2"
                  max="600"
                  className="mono style-in"
                  value={durationSec}
                  onChange={(e) => {
                    setDurationSec(Number(e.target.value));
                    setDirty(true);
                  }}
                />
              </div>
              <div className="field">
                <label htmlFor="insp-xfade">Xfade (s)</label>
                <input
                  id="insp-xfade"
                  type="number"
                  step="0.25"
                  min="0"
                  max="10"
                  className="mono"
                  disabled={!isLoop}
                  value={crossfadeSec}
                  onChange={(e) => {
                    setCrossfadeSec(Number(e.target.value));
                    setDirty(true);
                  }}
                />
              </div>
              <div className="field">
                <label htmlFor="insp-bpm">BPM</label>
                <input
                  id="insp-bpm"
                  type="number"
                  min="40"
                  max="240"
                  className="mono"
                  value={bpm}
                  placeholder="—"
                  onChange={(e) => {
                    setBpm(e.target.value);
                    setDirty(true);
                  }}
                />
              </div>
              <div className="field">
                <label htmlFor="insp-lufs">LUFS</label>
                <input
                  id="insp-lufs"
                  type="number"
                  step="0.5"
                  min="-24"
                  max="-6"
                  className="mono"
                  value={targetLufs}
                  onChange={(e) => {
                    setTargetLufs(Number(e.target.value));
                    setDirty(true);
                  }}
                />
              </div>
            </div>

            {engine === 'ace_flash' && (
              <div className="grid-2">
                <div className="field">
                  <label htmlFor="insp-key">Key / Scale</label>
                  <input
                    id="insp-key"
                    type="text"
                    value={keyscale}
                    placeholder="e.g., D major"
                    onChange={(e) => {
                      setKeyscale(e.target.value);
                      setDirty(true);
                    }}
                  />
                </div>
                <div className="field">
                  <label htmlFor="insp-ts">Time Signature</label>
                  <input
                    id="insp-ts"
                    type="text"
                    className="mono"
                    value={timesignature}
                    placeholder="4"
                    onChange={(e) => {
                      setTimesignature(e.target.value);
                      setDirty(true);
                    }}
                  />
                </div>
              </div>
            )}

            <div className="field">
              <label htmlFor="insp-prompt">Prompt / Caption</label>
              <textarea
                id="insp-prompt"
                rows={4}
                className="style-in"
                value={prompt}
                onChange={(e) => {
                  setPrompt(e.target.value);
                  setDirty(true);
                }}
                placeholder="Musical direction, instrumentation, or foley texture…"
              />
            </div>

            {engine === 'ace_flash' && (
              <div className="field">
                <label htmlFor="insp-lyrics">Instrumental Section Tags / Lyrics</label>
                <input
                  id="insp-lyrics"
                  type="text"
                  className="mono"
                  value={lyricsTags}
                  onChange={(e) => {
                    setLyricsTags(e.target.value);
                    setDirty(true);
                  }}
                  placeholder="[Intro] [Main Loop] [Build] [Outro]"
                />
              </div>
            )}

            <div className="grid-2">
              <div className="field">
                <label htmlFor="insp-trigger">Game Trigger</label>
                <input
                  id="insp-trigger"
                  type="text"
                  value={trigger}
                  onChange={(e) => {
                    setTrigger(e.target.value);
                    setDirty(true);
                  }}
                  placeholder="e.g., On boss phase 2 transition"
                />
              </div>
              <div className="field">
                <label htmlFor="insp-impl">Implementation Notes</label>
                <input
                  id="insp-impl"
                  type="text"
                  value={implementationNotes}
                  onChange={(e) => {
                    setImplementationNotes(e.target.value);
                    setDirty(true);
                  }}
                  placeholder="e.g., Duck music -6 dB on trigger; spatial 3D attenuation"
                />
              </div>
            </div>
          </div>
        )}

        {/* TAB 2: TAKES & AUDIO */}
        {subTab === 'takes' && (
          <div className="stack">
            {/* Active Job Progress */}
            {assetActiveJob && (
              <div className="card card-tint-in" style={{ padding: '10px 12px' }}>
                <div className="row-between small">
                  <strong>
                    {assetActiveJob.status.toUpperCase()} ({assetActiveJob.engine})
                  </strong>
                  <div className="row-gap">
                    <span className="mono">{Math.round(assetActiveJob.progress)}%</span>
                    <button
                      type="button"
                      className="btn btn-xs btn-danger"
                      onClick={handleCancelJob}
                    >
                      <Square size={10} /> Cancel
                    </button>
                  </div>
                </div>
                <div className="small muted">{assetActiveJob.message}</div>
                <div className="progress-bar-wrap">
                  <div
                    className="progress-bar-fill"
                    style={{ width: `${Math.min(100, Math.max(5, assetActiveJob.progress))}%` }}
                  />
                </div>
              </div>
            )}

            {/* Failed Job Retry Banner */}
            {!assetActiveJob && asset.status === 'failed' && lastFailedJob?.error && (
              <div className="banner banner-block">
                <span>
                  <strong>Last generation failed:</strong> {lastFailedJob.error}
                </span>
                <button type="button" className="btn btn-xs btn-primary" onClick={handleGenerate}>
                  Retry
                </button>
              </div>
            )}

            <div className="row-between">
              <strong style={{ color: 'var(--navy)' }}>
                Recorded Takes ({sortedTakes.length})
              </strong>
              {sortedTakes.length >= 2 && (
                <span className="small muted">
                  <Columns2 size={12} style={{ verticalAlign: 'middle', marginRight: 4 }} />
                  Check 2 takes to A/B compare
                </span>
              )}
            </div>

            {/* A/B Comparison Box */}
            {comparedTakes.length === 2 && (
              <div className="card card-tint-der" style={{ padding: 10 }}>
                <div className="row-between small" style={{ marginBottom: 6 }}>
                  <strong>A/B Waveform Comparison</strong>
                  <button
                    type="button"
                    className="btn btn-xs"
                    onClick={() => setCompareIds([])}
                  >
                    Clear A/B
                  </button>
                </div>
                <div className="stack" style={{ gap: 8 }}>
                  {comparedTakes.map((t, idx) => (
                    <AudioPlayer
                      key={t.id}
                      src={api.getTakeAudioUrl(t.id, 'mp3')}
                      isLoop={asset.is_loop}
                      height={38}
                      compact
                      lufsMeasured={t.lufs_measured}
                      actualDurationSec={t.actual_duration_sec}
                      label={`${idx === 0 ? 'A' : 'B'} — Take #${t.take_number} (Seed ${t.seed ?? '—'})`}
                    />
                  ))}
                </div>
              </div>
            )}

            {sortedTakes.length === 0 ? (
              <div className="empty-state" style={{ padding: '24px 14px' }}>
                <Headphones size={24} color="var(--navy)" />
                <h3>No Audio Takes Yet</h3>
                <p className="small">
                  Click <strong>Generate</strong> in the header above to create Take #1.
                </p>
              </div>
            ) : (
              sortedTakes.map((take) => {
                const isSelected = asset.selected_take_id === take.id || take.is_selected;
                const isCompared = compareIds.includes(take.id);

                return (
                  <div
                    key={take.id}
                    className={`card ${isSelected ? 'card-tint-tot' : ''}`}
                    style={{ padding: 10 }}
                  >
                    <div className="row-between" style={{ marginBottom: 6 }}>
                      <div className="row-gap" style={{ gap: 6 }}>
                        {sortedTakes.length >= 2 && (
                          <input
                            type="checkbox"
                            checked={isCompared}
                            onChange={() => toggleCompare(take.id)}
                            title="Include in A/B comparison"
                            aria-label={`Compare Take ${take.take_number}`}
                          />
                        )}
                        <strong>Take #{take.take_number}</strong>
                        <span className="badge badge-muted mono">{take.engine_used}</span>
                        {isSelected && (
                          <span className="badge badge-ok">
                            <CheckCircle2 size={10} /> Active
                          </span>
                        )}
                      </div>

                      <div className="row-actions">
                        {!isSelected && (
                          <button
                            type="button"
                            className="btn btn-xs btn-accent"
                            onClick={() => handleSelectTake(take)}
                          >
                            Select Take
                          </button>
                        )}
                        <button
                          type="button"
                          className="btn btn-xs btn-danger"
                          onClick={() => handleDeleteTake(take)}
                          title="Delete take"
                          aria-label={`Delete Take ${take.take_number}`}
                        >
                          <Trash2 size={11} />
                        </button>
                      </div>
                    </div>

                    <AudioPlayer
                      src={api.getTakeAudioUrl(take.id, 'mp3')}
                      isLoop={asset.is_loop}
                      height={42}
                      compact
                      lufsMeasured={take.lufs_measured}
                      actualDurationSec={take.actual_duration_sec}
                    />

                    <div className="row-between small muted mono" style={{ marginTop: 4 }}>
                      <span>Seed: {take.seed ?? '—'}</span>
                      <span>
                        {take.actual_duration_sec != null
                          ? `${take.actual_duration_sec.toFixed(2)}s`
                          : '—'}
                        {take.lufs_measured != null ? ` · ${take.lufs_measured.toFixed(1)} LUFS` : ''}
                        {take.true_peak_db != null ? ` · TP ${take.true_peak_db.toFixed(1)}dB` : ''}
                      </span>
                    </div>
                  </div>
                );
              })
            )}
          </div>
        )}

        {/* TAB 3: ABC SCORE */}
        {subTab === 'abc' && engine === 'ace_flash' && (
          <div className="stack">
            <div className="row-between">
              <span className="small muted">
                Condition ACE Flash with an adapted ABC score derived from your locked Foundation.
              </span>
              <button
                type="button"
                className="btn btn-sm btn-primary"
                onClick={handleAdaptAbc}
                disabled={adapting || !project.foundation_locked}
                title={
                  project.foundation_locked
                    ? 'Adapt ABC notation from the locked Main Theme Foundation'
                    : 'Lock a Main Theme Foundation first'
                }
              >
                <Wand2 size={12} />
                {adapting ? 'Adapting…' : 'Adapt ABC from Foundation'}
              </button>
            </div>

            {!project.foundation_locked && (
              <div className="banner banner-warn">
                <span>
                  Lock a Main Theme Foundation in Step 1 to enable automatic ABC adaptation.
                </span>
              </div>
            )}

            <div className="field">
              <label htmlFor="insp-abc">ABC Musical Score</label>
              <textarea
                id="insp-abc"
                rows={12}
                className="abc-editor"
                value={abcScore}
                onChange={(e) => {
                  setAbcScore(e.target.value);
                  setDirty(true);
                }}
                placeholder="X:1&#10;T:Adapted Cue&#10;M:4/4&#10;K:D&#10;..."
              />
            </div>
          </div>
        )}
      </div>
    </aside>
  );
}
