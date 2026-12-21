import { useEffect, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  FileMusic,
  Lock,
  Save,
  SlidersHorizontal,
  Sparkles,
  Square,
  Trash2,
  Unlock,
  X,
} from 'lucide-react';
import { api } from '../api/client';
import type { AudioAsset, AudioTake, Job, ProjectDetail } from '../api/types';
import { AudioPlayer } from './AudioPlayer';

interface FoundationPickerProps {
  project: ProjectDetail;
  activeJobs: Job[];
  aceAvailable: boolean;
  onProjectUpdated: (project: ProjectDetail) => void;
  onRefreshProject: () => Promise<void>;
  onOpenSettings: () => void;
}

export function FoundationPicker({
  project,
  activeJobs,
  aceAvailable,
  onProjectUpdated,
  onRefreshProject,
  onOpenSettings,
}: FoundationPickerProps) {
  const [variations, setVariations] = useState(3);
  const [generating, setGenerating] = useState(false);
  const [lockingId, setLockingId] = useState<string | null>(null);
  const [showUnlockModal, setShowUnlockModal] = useState(false);
  const [expandedAbc, setExpandedAbc] = useState<Record<string, boolean>>({});
  const [error, setError] = useState<string | null>(null);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);

  const foundationAsset: AudioAsset | undefined =
    project.assets.find((a) => a.id === project.foundation_asset_id) ||
    project.assets.find((a) => a.derivation_mode === 'foundation') ||
    project.assets.find((a) => a.category === 'exploration_loop') ||
    project.assets.find((a) => a.category === 'combat_loop');

  // Editable Foundation Audio Settings state
  const [name, setName] = useState('');
  const [isLoop, setIsLoop] = useState(true);
  const [durationSec, setDurationSec] = useState(90);
  const [crossfadeSec, setCrossfadeSec] = useState(2.0);
  const [bpm, setBpm] = useState('');
  const [targetLufs, setTargetLufs] = useState(-16.0);
  const [keyscale, setKeyscale] = useState('');
  const [timesignature, setTimesignature] = useState('4');
  const [prompt, setPrompt] = useState('');
  const [lyricsTags, setLyricsTags] = useState('');
  const [dirty, setDirty] = useState(false);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (!foundationAsset) return;
    setName(foundationAsset.name);
    setIsLoop(foundationAsset.is_loop);
    setDurationSec(foundationAsset.duration_sec);
    setCrossfadeSec(foundationAsset.crossfade_sec);
    setBpm(foundationAsset.bpm != null ? String(foundationAsset.bpm) : '');
    setTargetLufs(foundationAsset.target_lufs);
    setKeyscale(foundationAsset.keyscale || '');
    setTimesignature(foundationAsset.timesignature || '4');
    setPrompt(foundationAsset.prompt || '');
    setLyricsTags(foundationAsset.lyrics_tags || '');
    setDirty(false);
  }, [foundationAsset?.id, foundationAsset?.updated_at]);

  useEffect(() => {
    if (!showUnlockModal) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setShowUnlockModal(false);
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [showUnlockModal]);

  const foundationJob = activeJobs.find(
    (j) =>
      j.job_type === 'foundation' ||
      (foundationAsset && j.asset_id === foundationAsset.id)
  );

  const takes: AudioTake[] = foundationAsset?.takes ?? [];

  const handleSaveSettings = async (): Promise<boolean> => {
    if (!foundationAsset) return false;
    setSaving(true);
    setError(null);
    setStatusMsg(null);
    try {
      await api.updateAsset(foundationAsset.id, {
        name: name.trim() || foundationAsset.name,
        is_loop: isLoop,
        duration_sec: Number(durationSec) || 90,
        crossfade_sec: Number(crossfadeSec) || 0,
        bpm: bpm.trim() ? Number(bpm) : null,
        target_lufs: Number(targetLufs),
        keyscale: keyscale.trim() || null,
        timesignature: timesignature.trim() || '4',
        prompt,
        lyrics_tags: lyricsTags,
      });
      setDirty(false);
      setStatusMsg('Foundation audio settings saved.');
      await onRefreshProject();
      return true;
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to save Foundation settings');
      return false;
    } finally {
      setSaving(false);
    }
  };

  const handleGenerateVariations = async () => {
    if (dirty) {
      const ok = await handleSaveSettings();
      if (!ok) return;
    }
    setGenerating(true);
    setError(null);
    setStatusMsg(null);
    try {
      await api.generateFoundation(project.id, {
        asset_id: foundationAsset?.id,
        variations,
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to queue foundation generation');
    } finally {
      setGenerating(false);
    }
  };

  const handleCancelJob = async () => {
    if (!foundationJob) return;
    try {
      await api.cancelJob(foundationJob.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to cancel job');
    }
  };

  const handleLock = async (take: AudioTake) => {
    if (!foundationAsset) return;
    setLockingId(take.id);
    setError(null);
    try {
      const updated = await api.lockFoundation(project.id, foundationAsset.id, take.id);
      onProjectUpdated(updated);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to lock foundation');
    } finally {
      setLockingId(null);
    }
  };

  const handleConfirmUnlock = async () => {
    setError(null);
    try {
      const updated = await api.unlockFoundation(project.id);
      onProjectUpdated(updated);
      setShowUnlockModal(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to unlock foundation');
    }
  };

  const handleDeleteTake = async (take: AudioTake) => {
    if (!foundationAsset) return;
    setError(null);
    try {
      await api.deleteTake(foundationAsset.id, take.id);
      const refreshed = await api.getProject(project.id);
      onProjectUpdated(refreshed);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to delete take');
    }
  };

  if (!foundationAsset) {
    return (
      <div className="empty-state">
        <FileMusic size={28} color="var(--navy)" />
        <h3>No Exploration / Main Theme Asset Found</h3>
        <p className="small">
          Add an Exploration Loop asset in the Manifest &amp; Studio tab (with Derivation Mode =
          Foundation) to generate your Main Theme variations.
        </p>
      </div>
    );
  }

  return (
    <div className="stack">
      {!aceAvailable && (
        <div className="banner banner-warn">
          <span>
            <strong>ACE Music V1 Flash is offline.</strong> Start ACE Flash in Settings before
            generating Exploration / Main Theme variations.
          </span>
          <button type="button" className="btn btn-sm" onClick={onOpenSettings}>
            Open Engine Settings
          </button>
        </div>
      )}

      {error && (
        <div className="banner banner-block">
          <span>{error}</span>
        </div>
      )}
      {statusMsg && (
        <div className="banner banner-ok">
          <span>{statusMsg}</span>
        </div>
      )}

      {/* Foundation Control Header */}
      <div className={`card ${project.foundation_locked ? 'card-tint-tot' : 'card-tint-in'}`}>
        <div className="row-between">
          <div>
            <div className="row-gap">
              <h2 style={{ border: 'none', margin: 0, padding: 0 }}>
                Main Theme Foundation - {name || foundationAsset.name}
              </h2>
              {project.foundation_locked ? (
                <span className="badge badge-ok">
                  <Lock size={11} /> Foundation Locked
                </span>
              ) : (
                <span className="badge badge-in">
                  <Unlock size={11} /> Awaiting Lock
                </span>
              )}
              {dirty && <span className="badge badge-warn">Unsaved edits</span>}
            </div>
            <div className="small muted" style={{ marginTop: 4 }}>
              Target: <span className="mono">{durationSec}s</span>
              {isLoop ? ` seamless loop (${crossfadeSec}s crossfade)` : ' one-shot'}
              {bpm ? ` · ${bpm} BPM` : ''}
              {keyscale ? ` · ${keyscale}` : ''}
              {` · ${targetLufs} LUFS`}
            </div>
          </div>

          <div className="row-gap">
            {project.foundation_locked ? (
              <button
                type="button"
                className="btn btn-warn"
                onClick={() => setShowUnlockModal(true)}
              >
                <Unlock size={14} />
                Unlock Foundation
              </button>
            ) : (
              <>
                <label className="row-gap small">
                  <span>Variations:</span>
                  <select
                    value={variations}
                    onChange={(e) => setVariations(Number(e.target.value))}
                    style={{ width: 64 }}
                    aria-label="Number of Main Theme variations"
                  >
                    <option value={2}>2</option>
                    <option value={3}>3</option>
                  </select>
                </label>
                <button
                  type="button"
                  className="btn btn-primary"
                  onClick={handleGenerateVariations}
                  disabled={generating || saving || Boolean(foundationJob)}
                >
                  <Sparkles size={14} />
                  {foundationJob
                    ? 'Generating Variations…'
                    : saving
                    ? 'Saving Settings…'
                    : `Generate ${variations} Variations (ABC)`}
                </button>
              </>
            )}
          </div>
        </div>

        {foundationJob && (
          <div style={{ marginTop: 10 }}>
            <div className="row-between small">
              <span>
                <strong>{foundationJob.status.toUpperCase()}:</strong> {foundationJob.message}
              </span>
              <div className="row-gap">
                <span className="mono">{Math.round(foundationJob.progress)}%</span>
                <button
                  type="button"
                  className="btn btn-xs btn-danger"
                  onClick={handleCancelJob}
                >
                  <Square size={10} /> Cancel
                </button>
              </div>
            </div>
            <div className="progress-bar-wrap">
              <div
                className="progress-bar-fill"
                style={{ width: `${Math.min(100, Math.max(4, foundationJob.progress))}%` }}
              />
            </div>
          </div>
        )}
      </div>

      {/* Step 1 Foundation Audio Settings Card */}
      <div className="card">
        <h2>
          <span className="row-gap" style={{ gap: 6 }}>
            <SlidersHorizontal size={14} />
            Foundation Audio Settings
          </span>
          <div className="row-gap">
            <span className="small muted">
              Auto-saved before generating variations
            </span>
            <button
              type="button"
              className="btn btn-sm btn-primary"
              onClick={handleSaveSettings}
              disabled={saving || !dirty}
            >
              <Save size={13} />
              {saving ? 'Saving…' : 'Save Settings'}
            </button>
          </div>
        </h2>

        <div className="stack">
          <div className="grid-2">
            <div className="field">
              <label htmlFor="fnd-name">Track Name</label>
              <input
                id="fnd-name"
                type="text"
                value={name}
                onChange={(e) => {
                  setName(e.target.value);
                  setDirty(true);
                }}
              />
            </div>

            <div className="field">
              <label>Playback Mode</label>
              <div className="row-between">
                <div className="seg-toggle" role="group" aria-label="Foundation Loop or One-Shot">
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
            </div>
          </div>

          <div className="grid-4">
            <div className="field">
              <label htmlFor="fnd-dur">
                <span>Dur (s)</span>
                <span className="small muted">60–120s loop</span>
              </label>
              <input
                id="fnd-dur"
                type="number"
                step="1"
                min="5"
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
              <label htmlFor="fnd-xfade">Xfade (s)</label>
              <input
                id="fnd-xfade"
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
              <label htmlFor="fnd-bpm">BPM</label>
              <input
                id="fnd-bpm"
                type="number"
                min="40"
                max="240"
                className="mono"
                value={bpm}
                placeholder="96"
                onChange={(e) => {
                  setBpm(e.target.value);
                  setDirty(true);
                }}
              />
            </div>
            <div className="field">
              <label htmlFor="fnd-lufs">LUFS</label>
              <input
                id="fnd-lufs"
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

          <div className="grid-2">
            <div className="field">
              <label htmlFor="fnd-key">Key / Scale</label>
              <input
                id="fnd-key"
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
              <label htmlFor="fnd-ts">Time Signature</label>
              <input
                id="fnd-ts"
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

          <div className="field">
            <label htmlFor="fnd-prompt">Prompt / Caption</label>
            <textarea
              id="fnd-prompt"
              rows={3}
              className="style-in"
              value={prompt}
              onChange={(e) => {
                setPrompt(e.target.value);
                setDirty(true);
              }}
              placeholder="Musical direction, genre, instruments, mood, groove…"
            />
          </div>

          <div className="field">
            <label htmlFor="fnd-lyrics">Instrumental Section Tags / Lyrics</label>
            <input
              id="fnd-lyrics"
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
        </div>
      </div>

      {/* Variation Cards */}
      {takes.length === 0 ? (
        <div className="empty-state">
          <Sparkles size={26} color="var(--navy)" />
          <h3>No Main Theme Variations Generated Yet</h3>
          <p className="small" style={{ maxWidth: 520, margin: '6px auto 12px' }}>
            Generate 2–3 Exploration / Main Theme variations with ACE Flash (<code>abc: true</code>).
            Audition each loop seam and inspect its ABC musical score, then lock the best take as
            your musical Foundation for all derived Combat/Boss, Transition, and Victory Fanfare cues.
          </p>
          <button
            type="button"
            className="btn btn-primary"
            onClick={handleGenerateVariations}
            disabled={generating || saving || Boolean(foundationJob)}
          >
            <Sparkles size={14} />
            Generate {variations} Main Theme Variations
          </button>
        </div>
      ) : (
        <div className="grid-3">
          {takes.map((take) => {
            const isLockedTake =
              project.foundation_locked && project.foundation_take_id === take.id;
            const showAbc = Boolean(expandedAbc[take.id]);

            return (
              <div
                key={take.id}
                className={`card ${isLockedTake ? 'card-tint-tot' : ''}`}
                style={{ display: 'flex', flexDirection: 'column', gap: 10 }}
              >
                <div className="row-between">
                  <div className="row-gap">
                    <strong>Variation #{take.take_number}</strong>
                    {isLockedTake && (
                      <span className="badge badge-ok">
                        <CheckCircle2 size={11} /> Locked Foundation
                      </span>
                    )}
                  </div>
                  {!isLockedTake && (
                    <button
                      type="button"
                      className="btn btn-xs btn-danger"
                      onClick={() => handleDeleteTake(take)}
                      title="Delete variation"
                      aria-label={`Delete variation ${take.take_number}`}
                    >
                      <Trash2 size={11} />
                    </button>
                  )}
                </div>

                <AudioPlayer
                  src={api.getTakeAudioUrl(take.id, 'mp3')}
                  isLoop={isLoop}
                  height={52}
                  lufsMeasured={take.lufs_measured}
                  actualDurationSec={take.actual_duration_sec}
                />

                <div className="row-between small muted mono">
                  <span>Seed: {take.seed ?? '-'}</span>
                  <span>
                    {take.actual_duration_sec != null
                      ? `${take.actual_duration_sec.toFixed(2)}s`
                      : '-'}
                    {take.true_peak_db != null ? ` · TP ${take.true_peak_db.toFixed(1)}dB` : ''}
                  </span>
                </div>

                {/* ABC Score Accordion */}
                <div>
                  <button
                    type="button"
                    className="btn btn-xs"
                    style={{ width: '100%', justifyContent: 'space-between' }}
                    onClick={() =>
                      setExpandedAbc((prev) => ({ ...prev, [take.id]: !prev[take.id] }))
                    }
                  >
                    <span>
                      <FileMusic size={12} style={{ verticalAlign: 'middle', marginRight: 4 }} />
                      {take.abc_score ? 'Inspect ABC Musical Score' : 'No ABC Score Returned'}
                    </span>
                    <span>{showAbc ? 'Hide' : 'Show'}</span>
                  </button>
                  {showAbc && take.abc_score && (
                    <pre className="abc-editor" style={{ marginTop: 6, maxHeight: 180 }}>
                      {take.abc_score}
                    </pre>
                  )}
                </div>

                <div style={{ marginTop: 'auto' }}>
                  {isLockedTake ? (
                    <button
                      type="button"
                      className="btn btn-accent"
                      style={{ width: '100%' }}
                      disabled
                    >
                      <Lock size={13} /> Active Foundation
                    </button>
                  ) : (
                    <button
                      type="button"
                      className="btn btn-primary"
                      style={{ width: '100%' }}
                      onClick={() => handleLock(take)}
                      disabled={lockingId === take.id || project.foundation_locked}
                    >
                      <Lock size={13} />
                      {lockingId === take.id ? 'Locking…' : 'Lock as Foundation'}
                    </button>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      )}

      {/* Unlock Foundation Warning Modal */}
      {showUnlockModal && (
        <div
          className="modal-backdrop"
          role="dialog"
          aria-modal="true"
          aria-label="Unlock Foundation Warning"
          onClick={(e) => {
            if (e.target === e.currentTarget) setShowUnlockModal(false);
          }}
        >
          <div className="modal-card">
            <div className="modal-header">
              <h3>
                <AlertTriangle size={16} />
                Unlock Main Theme Foundation?
              </h3>
              <button
                type="button"
                className="modal-close"
                onClick={() => setShowUnlockModal(false)}
                aria-label="Close modal"
              >
                <X size={16} />
              </button>
            </div>
            <div className="modal-body">
              <div className="banner banner-warn">
                <span>
                  Unlocking the Foundation allows you to generate new Main Theme variations or lock a
                  different take. Existing derived music cues and their audio takes will{' '}
                  <strong>not</strong> be deleted, but if you switch to a different Foundation key or
                  melody, you should re-run <strong>Adapt ABC from Foundation</strong> on derived cues
                  to preserve musical cohesion.
                </span>
              </div>
            </div>
            <div className="modal-footer">
              <button type="button" className="btn" onClick={() => setShowUnlockModal(false)}>
                Cancel
              </button>
              <button
                type="button"
                className="btn btn-danger-solid"
                onClick={handleConfirmUnlock}
              >
                <Unlock size={14} />
                Yes, Unlock Foundation
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
