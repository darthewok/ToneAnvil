import { useEffect, useState } from 'react';
import {
  FileUp,
  Plus,
  RefreshCw,
  Save,
  Trash2,
} from 'lucide-react';
import { api } from '../api/client';
import type {
  MixPriority,
  MoodZone,
  ProjectDetail,
  ReparseDiffItem,
  ReparsePreviewResponse,
  StyleBible,
} from '../api/types';

interface StyleBiblePanelProps {
  project: ProjectDetail;
  onProjectUpdated: (project: ProjectDetail) => void;
}

const ACCEPTED_EXTS = ['.md', '.txt', '.pdf', '.docx'];

function formatDiffItems(items: ReparseDiffItem[]): string {
  if (!items || items.length === 0) return 'None';
  return items
    .map((item) => {
      if (typeof item === 'string') return item;
      if (item && typeof item === 'object') {
        return item.name || item.slug || JSON.stringify(item);
      }
      return String(item);
    })
    .join(', ');
}

function emptyStyleBible(): StyleBible {
  return {
    game_title: '',
    theme: '',
    art_audio_direction: '',
    instrumentation: { melodic: '', harmonic: '', power: '', texture: '' },
    dos: [],
    donts: [],
    mood_zones: [],
    mix_priorities: [],
    target_lufs_mobile: -16,
    target_lufs_desktop: -14,
    implementation_notes: [],
  };
}

export function StyleBiblePanel({ project, onProjectUpdated }: StyleBiblePanelProps) {
  const [bible, setBible] = useState<StyleBible>(() => ({
    ...emptyStyleBible(),
    ...project.style_bible,
    instrumentation: {
      ...emptyStyleBible().instrumentation,
      ...(project.style_bible?.instrumentation ?? {}),
    },
  }));
  const [dirty, setDirty] = useState(false);
  const [saving, setSaving] = useState(false);
  const [saveMsg, setSaveMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  // Re-parse GDD state
  const [reparseFile, setReparseFile] = useState<File | null>(null);
  const [reparseText, setReparseText] = useState('');
  const [reparseDirection, setReparseDirection] = useState('');
  const [previewing, setPreviewing] = useState(false);
  const [applying, setApplying] = useState(false);
  const [preview, setPreview] = useState<ReparsePreviewResponse | null>(null);

  useEffect(() => {
    setBible({
      ...emptyStyleBible(),
      ...project.style_bible,
      instrumentation: {
        ...emptyStyleBible().instrumentation,
        ...(project.style_bible?.instrumentation ?? {}),
      },
    });
    setDirty(false);
  }, [project.id, project.updated_at]);

  const updateField = <K extends keyof StyleBible>(key: K, value: StyleBible[K]) => {
    setBible((prev) => ({ ...prev, [key]: value }));
    setDirty(true);
  };

  const handleSave = async () => {
    setSaving(true);
    setErrorMsg(null);
    setSaveMsg(null);
    try {
      const updated = await api.updateProject(project.id, {
        style_bible: bible,
        target_lufs: bible.target_lufs_mobile,
      });
      onProjectUpdated(updated);
      setDirty(false);
      setSaveMsg('Audio Style Bible saved.');
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Failed to save Style Bible');
    } finally {
      setSaving(false);
    }
  };

  const handleFileChange = (file: File | null) => {
    if (!file) return;
    const ext = file.name.slice(file.name.lastIndexOf('.')).toLowerCase();
    if (!ACCEPTED_EXTS.includes(ext)) {
      setErrorMsg(`Unsupported file type "${ext}". Please upload .md, .txt, .pdf, or .docx.`);
      return;
    }
    setErrorMsg(null);
    setReparseFile(file);
  };

  const handlePreviewReparse = async () => {
    if (!reparseFile && !reparseText.trim()) {
      setErrorMsg('Select a GDD file or paste GDD text to preview re-parse.');
      return;
    }
    setPreviewing(true);
    setErrorMsg(null);
    setPreview(null);
    try {
      const res = await api.reparseGddPreview(project.id, {
        file: reparseFile,
        text: reparseText.trim() || undefined,
        creative_direction: reparseDirection.trim() || undefined,
      });
      setPreview(res);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'GDD re-parse preview failed');
    } finally {
      setPreviewing(false);
    }
  };

  const handleApplyReparse = async (mode: 'merge' | 'replace') => {
    if (!preview) return;
    setApplying(true);
    setErrorMsg(null);
    try {
      const updated = await api.reparseGddApply(project.id, {
        mode,
        style_bible: preview.style_bible,
        parsed_assets: preview.parsed_assets,
        gdd_filename: reparseFile?.name || project.gdd_filename,
        gdd_raw_text: reparseText.trim() || undefined,
      });
      onProjectUpdated(updated);
      setPreview(null);
      setReparseFile(null);
      setReparseText('');
      setReparseDirection('');
      setSaveMsg(`GDD re-parse applied (${mode} mode).`);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Failed to apply GDD re-parse');
    } finally {
      setApplying(false);
    }
  };

  const addMoodZone = () => {
    updateField('mood_zones', [
      ...bible.mood_zones,
      { game_state: '', mood: '', key_centre: '', tempo: '' },
    ]);
  };

  const updateMoodZone = (idx: number, patch: Partial<MoodZone>) => {
    const next = [...bible.mood_zones];
    next[idx] = { ...next[idx], ...patch };
    updateField('mood_zones', next);
  };

  const removeMoodZone = (idx: number) => {
    updateField(
      'mood_zones',
      bible.mood_zones.filter((_, i) => i !== idx)
    );
  };

  const addMixPriority = () => {
    updateField('mix_priorities', [
      ...bible.mix_priorities,
      { priority: String(bible.mix_priorities.length + 1), element: '', target: '' },
    ]);
  };

  const updateMixPriority = (idx: number, patch: Partial<MixPriority>) => {
    const next = [...bible.mix_priorities];
    next[idx] = { ...next[idx], ...patch };
    updateField('mix_priorities', next);
  };

  const removeMixPriority = (idx: number) => {
    updateField(
      'mix_priorities',
      bible.mix_priorities.filter((_, i) => i !== idx)
    );
  };

  return (
    <div className="stack">
      {errorMsg && <div className="banner banner-block">{errorMsg}</div>}
      {saveMsg && <div className="banner banner-ok">{saveMsg}</div>}

      {/* Core Style Bible Card */}
      <div className="card">
        <h2>
          <span>Audio Style Bible</span>
          <button
            type="button"
            className="btn btn-sm btn-primary"
            onClick={handleSave}
            disabled={saving || !dirty}
          >
            <Save size={13} />
            {saving ? 'Saving…' : 'Save Style Bible'}
          </button>
        </h2>

        <div className="stack">
          <div className="grid-2">
            <div className="field">
              <label htmlFor="sb-title">Game Title</label>
              <input
                id="sb-title"
                type="text"
                value={bible.game_title}
                onChange={(e) => updateField('game_title', e.target.value)}
              />
            </div>
            <div className="field">
              <label htmlFor="sb-theme">Theme / World</label>
              <input
                id="sb-theme"
                type="text"
                value={bible.theme}
                onChange={(e) => updateField('theme', e.target.value)}
              />
            </div>
          </div>

          <div className="field">
            <label htmlFor="sb-direction">Art &amp; Audio Direction</label>
            <textarea
              id="sb-direction"
              rows={3}
              className="style-in"
              value={bible.art_audio_direction}
              onChange={(e) => updateField('art_audio_direction', e.target.value)}
            />
          </div>

          {/* Instrumentation Layers */}
          <div>
            <h3>Instrumentation Layers</h3>
            <div className="grid-2">
              <div className="field">
                <label htmlFor="sb-melodic">Melodic Layer</label>
                <input
                  id="sb-melodic"
                  type="text"
                  value={bible.instrumentation.melodic}
                  onChange={(e) =>
                    updateField('instrumentation', {
                      ...bible.instrumentation,
                      melodic: e.target.value,
                    })
                  }
                />
              </div>
              <div className="field">
                <label htmlFor="sb-harmonic">Harmonic Layer</label>
                <input
                  id="sb-harmonic"
                  type="text"
                  value={bible.instrumentation.harmonic}
                  onChange={(e) =>
                    updateField('instrumentation', {
                      ...bible.instrumentation,
                      harmonic: e.target.value,
                    })
                  }
                />
              </div>
              <div className="field">
                <label htmlFor="sb-power">Power / Accent Layer</label>
                <input
                  id="sb-power"
                  type="text"
                  value={bible.instrumentation.power}
                  onChange={(e) =>
                    updateField('instrumentation', {
                      ...bible.instrumentation,
                      power: e.target.value,
                    })
                  }
                />
              </div>
              <div className="field">
                <label htmlFor="sb-texture">Texture / Ambience Layer</label>
                <input
                  id="sb-texture"
                  type="text"
                  value={bible.instrumentation.texture}
                  onChange={(e) =>
                    updateField('instrumentation', {
                      ...bible.instrumentation,
                      texture: e.target.value,
                    })
                  }
                />
              </div>
            </div>
          </div>

          {/* Do's and Don'ts */}
          <div className="grid-2">
            <div className="field">
              <label htmlFor="sb-dos">Do&apos;s (one per line)</label>
              <textarea
                id="sb-dos"
                rows={4}
                value={bible.dos.join('\n')}
                onChange={(e) =>
                  updateField(
                    'dos',
                    e.target.value.split('\n').map((s) => s.trim()).filter(Boolean)
                  )
                }
              />
            </div>
            <div className="field">
              <label htmlFor="sb-donts">Don&apos;ts / Exclusions (one per line)</label>
              <textarea
                id="sb-donts"
                rows={4}
                value={bible.donts.join('\n')}
                onChange={(e) =>
                  updateField(
                    'donts',
                    e.target.value.split('\n').map((s) => s.trim()).filter(Boolean)
                  )
                }
              />
            </div>
          </div>

          {/* Mood Zones Table */}
          <div>
            <div className="row-between" style={{ marginBottom: 6 }}>
              <h3 style={{ margin: 0 }}>Mood Zones</h3>
              <button type="button" className="btn btn-xs" onClick={addMoodZone}>
                <Plus size={11} /> Add Zone
              </button>
            </div>
            <div className="table-wrap">
              <table className="wb">
                <thead>
                  <tr>
                    <th>Game State</th>
                    <th>Mood</th>
                    <th>Key Centre</th>
                    <th>Tempo</th>
                    <th className="center" style={{ width: 40 }}></th>
                  </tr>
                </thead>
                <tbody>
                  {bible.mood_zones.length === 0 ? (
                    <tr>
                      <td colSpan={5} className="muted center">
                        No mood zones defined.
                      </td>
                    </tr>
                  ) : (
                    bible.mood_zones.map((mz, idx) => (
                      <tr key={idx}>
                        <td>
                          <input
                            type="text"
                            value={mz.game_state}
                            onChange={(e) => updateMoodZone(idx, { game_state: e.target.value })}
                          />
                        </td>
                        <td>
                          <input
                            type="text"
                            value={mz.mood}
                            onChange={(e) => updateMoodZone(idx, { mood: e.target.value })}
                          />
                        </td>
                        <td>
                          <input
                            type="text"
                            className="mono"
                            value={mz.key_centre}
                            onChange={(e) => updateMoodZone(idx, { key_centre: e.target.value })}
                          />
                        </td>
                        <td>
                          <input
                            type="text"
                            className="mono"
                            value={mz.tempo}
                            onChange={(e) => updateMoodZone(idx, { tempo: e.target.value })}
                          />
                        </td>
                        <td className="center">
                          <button
                            type="button"
                            className="btn btn-xs btn-danger"
                            onClick={() => removeMoodZone(idx)}
                            aria-label="Remove mood zone"
                          >
                            <Trash2 size={11} />
                          </button>
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </div>

          {/* Mix Priorities Table */}
          <div>
            <div className="row-between" style={{ marginBottom: 6 }}>
              <h3 style={{ margin: 0 }}>Mix Priorities</h3>
              <button type="button" className="btn btn-xs" onClick={addMixPriority}>
                <Plus size={11} /> Add Priority
              </button>
            </div>
            <div className="table-wrap">
              <table className="wb">
                <thead>
                  <tr>
                    <th style={{ width: 70 }}>Priority</th>
                    <th>Element</th>
                    <th>Target / Ducking Spec</th>
                    <th className="center" style={{ width: 40 }}></th>
                  </tr>
                </thead>
                <tbody>
                  {bible.mix_priorities.length === 0 ? (
                    <tr>
                      <td colSpan={4} className="muted center">
                        No mix priorities defined.
                      </td>
                    </tr>
                  ) : (
                    bible.mix_priorities.map((mp, idx) => (
                      <tr key={idx}>
                        <td>
                          <input
                            type="text"
                            className="mono"
                            value={mp.priority}
                            onChange={(e) => updateMixPriority(idx, { priority: e.target.value })}
                          />
                        </td>
                        <td>
                          <input
                            type="text"
                            value={mp.element}
                            onChange={(e) => updateMixPriority(idx, { element: e.target.value })}
                          />
                        </td>
                        <td>
                          <input
                            type="text"
                            value={mp.target}
                            onChange={(e) => updateMixPriority(idx, { target: e.target.value })}
                          />
                        </td>
                        <td className="center">
                          <button
                            type="button"
                            className="btn btn-xs btn-danger"
                            onClick={() => removeMixPriority(idx)}
                            aria-label="Remove mix priority"
                          >
                            <Trash2 size={11} />
                          </button>
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </div>

          {/* Loudness & Implementation Notes */}
          <div className="grid-2">
            <div className="field">
              <label htmlFor="sb-lufs-mob">Target Loudness — Mobile / Handheld (LUFS)</label>
              <input
                id="sb-lufs-mob"
                type="number"
                step="0.5"
                className="mono"
                value={bible.target_lufs_mobile}
                onChange={(e) => updateField('target_lufs_mobile', Number(e.target.value))}
              />
            </div>
            <div className="field">
              <label htmlFor="sb-lufs-desk">Target Loudness — Desktop / Console (LUFS)</label>
              <input
                id="sb-lufs-desk"
                type="number"
                className="mono"
                step="0.5"
                value={bible.target_lufs_desktop}
                onChange={(e) => updateField('target_lufs_desktop', Number(e.target.value))}
              />
            </div>
          </div>

          <div className="field">
            <label htmlFor="sb-impl-notes">Implementation Notes (one per line)</label>
            <textarea
              id="sb-impl-notes"
              rows={3}
              value={bible.implementation_notes.join('\n')}
              onChange={(e) =>
                updateField(
                  'implementation_notes',
                  e.target.value.split('\n').map((s) => s.trim()).filter(Boolean)
                )
              }
              placeholder="e.g., Duck exploration loop -6 dB during dialogue; keep footsteps mono-compatible"
            />
          </div>
        </div>
      </div>

      {/* Re-upload / Re-parse GDD Card */}
      <div className="card">
        <h2>
          <span>
            <RefreshCw size={14} style={{ verticalAlign: 'middle', marginRight: 6 }} />
            Re-upload / Re-parse GDD
          </span>
          {project.gdd_filename && (
            <span className="badge badge-muted mono">Source: {project.gdd_filename}</span>
          )}
        </h2>
        <p className="small muted" style={{ marginTop: 0 }}>
          Upload an updated GDD (<code>.md</code>, <code>.txt</code>, <code>.pdf</code>,{' '}
          <code>.docx</code>) or paste updated text. Preview the diff first so you can choose{' '}
          <strong>Merge</strong> (preserves existing locked assets &amp; takes) or{' '}
          <strong>Replace</strong>.
        </p>

        <div className="grid-2">
          <div className="field">
            <label htmlFor="reparse-file-input">Upload Updated GDD File</label>
            <input
              id="reparse-file-input"
              type="file"
              accept=".md,.txt,.pdf,.docx"
              onChange={(e) => handleFileChange(e.target.files?.[0] ?? null)}
            />
            {reparseFile && (
              <span className="small mono" style={{ color: 'var(--navy)' }}>
                Selected: {reparseFile.name}
              </span>
            )}
          </div>
          <div className="field">
            <label htmlFor="reparse-text-input">Or Paste Updated GDD Text</label>
            <textarea
              id="reparse-text-input"
              rows={3}
              value={reparseText}
              onChange={(e) => setReparseText(e.target.value)}
              placeholder="Paste updated Audio Design section or full GDD…"
            />
          </div>
        </div>

        <div className="field" style={{ marginTop: 10 }}>
          <label htmlFor="reparse-direction-input">
            Creative Direction / Theme Guardrails (optional)
          </label>
          <textarea
            id="reparse-direction-input"
            rows={2}
            value={reparseDirection}
            onChange={(e) => setReparseDirection(e.target.value)}
            placeholder="Optional: steer musical theme, instruments, or exclusions (e.g. Spaghetti Western acoustic guitar, whistling, dusty percussion; no operatic strings or synth leads)"
          />
        </div>

        <div className="row-gap" style={{ marginTop: 10 }}>
          <button
            type="button"
            className="btn btn-primary"
            onClick={handlePreviewReparse}
            disabled={previewing || (!reparseFile && !reparseText.trim())}
          >
            <FileUp size={14} />
            {previewing ? 'Parsing GDD…' : 'Preview Re-parse Diff'}
          </button>
        </div>

        {preview && (
          <div className="card card-tint-der" style={{ marginTop: 12 }}>
            <div className="row-between" style={{ marginBottom: 8 }}>
              <strong>
                Re-parse Preview ({preview.parse_info.mode.toUpperCase()} parser ·{' '}
                {preview.parsed_assets.length} parsed assets)
              </strong>
              <div className="row-gap">
                <button
                  type="button"
                  className="btn btn-sm btn-accent"
                  onClick={() => handleApplyReparse('merge')}
                  disabled={applying}
                >
                  Apply Merge (Safe)
                </button>
                <button
                  type="button"
                  className="btn btn-sm btn-danger"
                  onClick={() => handleApplyReparse('replace')}
                  disabled={applying}
                >
                  Apply Replace
                </button>
                <button
                  type="button"
                  className="btn btn-sm"
                  onClick={() => setPreview(null)}
                  disabled={applying}
                >
                  Cancel
                </button>
              </div>
            </div>

            {preview.parse_info.warnings.length > 0 && (
              <div className="banner banner-warn" style={{ marginBottom: 8 }}>
                {preview.parse_info.warnings.join(' · ')}
              </div>
            )}

            <div className="grid-4 small">
              <div className="card" style={{ padding: 8 }}>
                <strong style={{ color: 'var(--ok)' }}>
                  To Add ({preview.diff.to_add.length})
                </strong>
                <div className="mono muted" style={{ marginTop: 4 }}>
                  {formatDiffItems(preview.diff.to_add)}
                </div>
              </div>
              <div className="card" style={{ padding: 8 }}>
                <strong style={{ color: 'var(--navy)' }}>
                  To Update ({preview.diff.to_update.length})
                </strong>
                <div className="mono muted" style={{ marginTop: 4 }}>
                  {formatDiffItems(preview.diff.to_update)}
                </div>
              </div>
              <div className="card" style={{ padding: 8 }}>
                <strong style={{ color: 'var(--warn)' }}>
                  Preserved Ready ({preview.diff.existing_locked.length})
                </strong>
                <div className="mono muted" style={{ marginTop: 4 }}>
                  {formatDiffItems(preview.diff.existing_locked)}
                </div>
              </div>
              <div className="card" style={{ padding: 8 }}>
                <strong style={{ color: 'var(--block)' }}>
                  Removed if Replace ({preview.diff.to_remove_if_replace.length})
                </strong>
                <div className="mono muted" style={{ marginTop: 4 }}>
                  {formatDiffItems(preview.diff.to_remove_if_replace)}
                </div>
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
