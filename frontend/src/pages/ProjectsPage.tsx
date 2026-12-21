import { useEffect, useRef, useState } from 'react';
import {
  Copy,
  FileText,
  FileUp,
  FolderPlus,
  Lock,
  Music,
  Plus,
  Search,
  Trash2,
  Unlock,
  X,
} from 'lucide-react';
import { api } from '../api/client';
import type {
  AppSettings,
  EnginesHealth,
  ProjectDetail,
  ProjectSummary,
} from '../api/types';

interface ProjectsPageProps {
  projects: ProjectSummary[];
  loading: boolean;
  engines: EnginesHealth | null;
  settings: AppSettings | null;
  onOpenProject: (projectId: string, parseWarnings?: string[]) => void;
  onRefreshProjects: (query?: string) => Promise<void>;
  onOpenSettings: () => void;
}

type CreateMode = 'upload' | 'paste' | 'blank';
const ACCEPTED_EXTS = ['.md', '.txt', '.pdf', '.docx'];

export function ProjectsPage({
  projects,
  loading,
  engines,
  settings,
  onOpenProject,
  onRefreshProjects,
  onOpenSettings,
}: ProjectsPageProps) {
  const [search, setSearch] = useState('');
  const [showCreate, setShowCreate] = useState(false);
  const [createMode, setCreateMode] = useState<CreateMode>('upload');
  const [dragging, setDragging] = useState(false);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  // Create form state
  const [gddFile, setGddFile] = useState<File | null>(null);
  const [gddText, setGddText] = useState('');
  const [creativeDirection, setCreativeDirection] = useState('');
  const [projectName, setProjectName] = useState('');
  const [projectTheme, setProjectTheme] = useState('');
  const [targetLufs, setTargetLufs] = useState(-16.0);
  const [createDefaultManifest, setCreateDefaultManifest] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [createError, setCreateError] = useState<string | null>(null);

  // Delete confirmation modal
  const [deleteTarget, setDeleteTarget] = useState<ProjectSummary | null>(null);
  const [deleting, setDeleting] = useState(false);
  const [listError, setListError] = useState<string | null>(null);

  useEffect(() => {
    if (!deleteTarget) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !deleting) setDeleteTarget(null);
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [deleteTarget, deleting]);

  const handleSearchChange = (val: string) => {
    setSearch(val);
    onRefreshProjects(val).catch(() => {});
  };

  const validateAndSetFile = (file: File | null) => {
    if (!file) return;
    const dotIdx = file.name.lastIndexOf('.');
    const ext = dotIdx >= 0 ? file.name.slice(dotIdx).toLowerCase() : '';
    if (!ACCEPTED_EXTS.includes(ext)) {
      setCreateError(
        `Unsupported file type "${ext || 'unknown'}". Supported formats: .md, .txt, .pdf, .docx.`
      );
      setGddFile(null);
      return;
    }
    setCreateError(null);
    setGddFile(file);
    if (!projectName.trim()) {
      const base = file.name.replace(/\.[^/.]+$/, '').replace(/[_-]+/g, ' ');
      setProjectName(base);
    }
  };

  const handleDrop = (e: React.DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setDragging(false);
    const file = e.dataTransfer.files?.[0] ?? null;
    validateAndSetFile(file);
  };

  const handleCreateSubmit = async (e: React.FormEvent) => {
    e.preventDefault();

    if (createMode === 'upload') {
      if (!gddFile) {
        if (!createError) {
          setCreateError('Please choose or drop a GDD file (.md, .txt, .pdf, or .docx).');
        }
        return;
      }
      setCreateError(null);
      setSubmitting(true);
      try {
        const res = await api.createProjectFromGdd({
          file: gddFile,
          name: projectName.trim() || undefined,
          creative_direction: creativeDirection.trim() || undefined,
        });
        await onRefreshProjects(search);
        setShowCreate(false);
        resetForm();
        onOpenProject(res.project.id, res.parse_info.warnings);
      } catch (err) {
        setCreateError(err instanceof Error ? err.message : 'Failed to parse GDD file');
      } finally {
        setSubmitting(false);
      }
      return;
    }

    if (createMode === 'paste') {
      if (!gddText.trim()) {
        setCreateError('Please paste your Game Design Document text before importing.');
        return;
      }
      setCreateError(null);
      setSubmitting(true);
      try {
        const res = await api.createProjectFromGdd({
          text: gddText.trim(),
          name: projectName.trim() || undefined,
          creative_direction: creativeDirection.trim() || undefined,
        });
        await onRefreshProjects(search);
        setShowCreate(false);
        resetForm();
        onOpenProject(res.project.id, res.parse_info.warnings);
      } catch (err) {
        setCreateError(err instanceof Error ? err.message : 'Failed to parse pasted GDD text');
      } finally {
        setSubmitting(false);
      }
      return;
    }

    // Blank project
    if (!projectName.trim()) {
      setCreateError('Project name is required.');
      return;
    }
    setCreateError(null);
    setSubmitting(true);
    try {
      const created: ProjectDetail = await api.createProject({
        name: projectName.trim(),
        theme: projectTheme.trim() || undefined,
        target_lufs: Number(targetLufs),
        create_default_manifest: createDefaultManifest,
      });
      await onRefreshProjects(search);
      setShowCreate(false);
      resetForm();
      onOpenProject(created.id);
    } catch (err) {
      setCreateError(err instanceof Error ? err.message : 'Failed to create project');
    } finally {
      setSubmitting(false);
    }
  };

  const resetForm = () => {
    setGddFile(null);
    setGddText('');
    setCreativeDirection('');
    setProjectName('');
    setProjectTheme('');
    setCreateError(null);
  };

  const handleDuplicate = async (proj: ProjectSummary) => {
    setListError(null);
    try {
      const dup = await api.duplicateProject(proj.id);
      await onRefreshProjects(search);
      onOpenProject(dup.id);
    } catch (err) {
      setListError(err instanceof Error ? err.message : 'Failed to duplicate project');
    }
  };

  const handleConfirmDelete = async () => {
    if (!deleteTarget) return;
    setDeleting(true);
    setListError(null);
    try {
      await api.deleteProject(deleteTarget.id);
      setDeleteTarget(null);
      await onRefreshProjects(search);
    } catch (err) {
      setListError(err instanceof Error ? err.message : 'Failed to delete project');
    } finally {
      setDeleting(false);
    }
  };

  const llmUnconfigured = settings && settings.llm_provider === 'none';
  const aceOffline = engines && !engines.ace_flash.available;
  const ffmpegMissing = engines && !engines.ffmpeg.available;

  return (
    <main className="page-container">
      {/* Status & First-Run Banners */}
      {ffmpegMissing && (
        <div className="banner banner-block">
          <span>
            <strong>FFmpeg not detected.</strong> FFmpeg is required for seamless crossfade
            looping and LUFS loudness normalization.
          </span>
          <button type="button" className="btn btn-sm" onClick={onOpenSettings}>
            Inspect Engine Health
          </button>
        </div>
      )}

      {aceOffline && (
        <div className="banner banner-warn">
          <span>
            <strong>ACE Music V1 Flash is currently offline.</strong> You can still import GDDs,
            edit manifests, and generate SFX with TangoFlux; start ACE Flash in Settings when
            ready to generate music.
          </span>
          <button type="button" className="btn btn-sm" onClick={onOpenSettings}>
            Open Engine Settings
          </button>
        </div>
      )}

      {llmUnconfigured && (
        <div className="banner banner-info">
          <span>
            <strong>Offline Heuristic GDD Parser Active.</strong> No LLM provider is configured —
            ToneAnvil will parse structured Game Design Documents locally, or you can connect Ollama, LM
            Studio, Gemini, OpenAI, or Anthropic in Settings.
          </span>
          <button type="button" className="btn btn-sm btn-primary" onClick={onOpenSettings}>
            Configure LLM
          </button>
        </div>
      )}

      {listError && <div className="banner banner-block">{listError}</div>}

      {/* Dashboard Header & Actions */}
      <div className="card">
        <div className="row-between">
          <div>
            <h2 style={{ border: 'none', margin: 0, padding: 0 }}>Game Audio Projects</h2>
            <div className="small muted" style={{ marginTop: 2 }}>
              Import a Game Design Document (GDD) to generate an Audio Style Bible, cohesive ABC-conditioned
              music loops, transitions, fanfares, and local TangoFlux SFX.
            </div>
          </div>
          <div className="row-gap">
            <div style={{ position: 'relative', minWidth: 220 }}>
              <Search
                size={14}
                style={{
                  position: 'absolute',
                  left: 8,
                  top: '50%',
                  transform: 'translateY(-50%)',
                  color: 'var(--muted)',
                }}
              />
              <input
                type="search"
                value={search}
                onChange={(e) => handleSearchChange(e.target.value)}
                placeholder="Search projects…"
                style={{ paddingLeft: 28 }}
                aria-label="Search projects"
              />
            </div>
            <button
              type="button"
              className="btn btn-primary"
              onClick={() => {
                setShowCreate((v) => !v);
                setCreateError(null);
              }}
            >
              <Plus size={14} />
              {showCreate ? 'Hide Creator' : 'New Project / Import GDD'}
            </button>
          </div>
        </div>
      </div>

      {/* Project Creation Wizard Card */}
      {(showCreate || (!loading && projects.length === 0 && !search)) && (
        <div className="card card-tint-in">
          <h2>
            <span>Create Game Audio Project</span>
            {projects.length > 0 && (
              <button
                type="button"
                className="btn btn-xs"
                onClick={() => setShowCreate(false)}
              >
                <X size={12} /> Close
              </button>
            )}
          </h2>

          <div className="row-gap" style={{ marginBottom: 12 }}>
            <div className="seg-toggle" role="tablist" aria-label="Project creation mode">
              <button
                type="button"
                role="tab"
                aria-selected={createMode === 'upload'}
                className={createMode === 'upload' ? 'active-primary' : ''}
                onClick={() => {
                  setCreateMode('upload');
                  setCreateError(null);
                }}
              >
                <FileUp size={12} style={{ verticalAlign: 'middle', marginRight: 4 }} />
                Upload GDD File
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={createMode === 'paste'}
                className={createMode === 'paste' ? 'active-primary' : ''}
                onClick={() => {
                  setCreateMode('paste');
                  setCreateError(null);
                }}
              >
                <FileText size={12} style={{ verticalAlign: 'middle', marginRight: 4 }} />
                Paste GDD Text
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={createMode === 'blank'}
                className={createMode === 'blank' ? 'active-primary' : ''}
                onClick={() => {
                  setCreateMode('blank');
                  setCreateError(null);
                }}
              >
                <FolderPlus size={12} style={{ verticalAlign: 'middle', marginRight: 4 }} />
                Blank Project
              </button>
            </div>
          </div>

          {createError && (
            <div className="banner banner-block" style={{ marginBottom: 12 }}>
              {createError}
            </div>
          )}

          <form onSubmit={handleCreateSubmit} className="stack">
            {createMode === 'upload' && (
              <>
                <div
                  className={`dropzone ${dragging ? 'dragging' : ''}`}
                  onDragOver={(e) => {
                    e.preventDefault();
                    setDragging(true);
                  }}
                  onDragLeave={() => setDragging(false)}
                  onDrop={handleDrop}
                  onClick={() => fileInputRef.current?.click()}
                  role="button"
                  tabIndex={0}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter' || e.key === ' ') {
                      e.preventDefault();
                      fileInputRef.current?.click();
                    }
                  }}
                >
                  <input
                    ref={fileInputRef}
                    type="file"
                    accept=".md,.txt,.pdf,.docx"
                    style={{ display: 'none' }}
                    onChange={(e) => {
                      const file = e.target.files?.[0] ?? null;
                      validateAndSetFile(file);
                      e.target.value = '';
                    }}
                  />
                  <FileUp size={26} color="var(--navy)" />
                  <div style={{ marginTop: 6, fontWeight: 600, color: 'var(--navy)' }}>
                    {gddFile
                      ? `Selected: ${gddFile.name} (${(gddFile.size / 1024).toFixed(1)} KB)`
                      : 'Drag & drop a Game Design Document (GDD) here, or click to browse'}
                  </div>
                  <div className="small muted" style={{ marginTop: 4 }}>
                    Supports Markdown (.md), Plain Text (.txt), PDF (.pdf), and Word (.docx)
                  </div>
                </div>

                <div className="field">
                  <label htmlFor="create-gdd-name">Project Name (optional override)</label>
                  <input
                    id="create-gdd-name"
                    type="text"
                    value={projectName}
                    onChange={(e) => setProjectName(e.target.value)}
                    placeholder="Auto-detected from GDD title if left blank"
                  />
                </div>

                <div className="field">
                  <label htmlFor="create-gdd-direction">
                    Creative Direction / Theme Guardrails (optional)
                  </label>
                  <textarea
                    id="create-gdd-direction"
                    rows={2}
                    value={creativeDirection}
                    onChange={(e) => setCreativeDirection(e.target.value)}
                    placeholder="Optional: steer musical theme, instruments, or exclusions (e.g. Spaghetti Western acoustic guitar, whistling, dusty percussion; no operatic strings or synth leads)"
                  />
                </div>
              </>
            )}

            {createMode === 'paste' && (
              <>
                <div className="field">
                  <label htmlFor="create-paste-name">Project Name (optional override)</label>
                  <input
                    id="create-paste-name"
                    type="text"
                    value={projectName}
                    onChange={(e) => setProjectName(e.target.value)}
                    placeholder="e.g., Emberveil Chronicles"
                  />
                </div>
                <div className="field">
                  <label htmlFor="create-paste-direction">
                    Creative Direction / Theme Guardrails (optional)
                  </label>
                  <textarea
                    id="create-paste-direction"
                    rows={2}
                    value={creativeDirection}
                    onChange={(e) => setCreativeDirection(e.target.value)}
                    placeholder="Optional: steer musical theme, instruments, or exclusions (e.g. Spaghetti Western acoustic guitar, whistling, dusty percussion; no operatic strings or synth leads)"
                  />
                </div>
                <div className="field">
                  <label htmlFor="create-paste-text">Paste Game Design Document Text *</label>
                  <textarea
                    id="create-paste-text"
                    rows={7}
                    value={gddText}
                    onChange={(e) => setGddText(e.target.value)}
                    placeholder="Paste your Game Design Document (full document or Audio Design section)…"
                  />
                </div>
              </>
            )}

            {createMode === 'blank' && (
              <div className="grid-3">
                <div className="field">
                  <label htmlFor="create-blank-name">Project Name *</label>
                  <input
                    id="create-blank-name"
                    type="text"
                    required
                    value={projectName}
                    onChange={(e) => setProjectName(e.target.value)}
                    placeholder="e.g., Starlight Bastion"
                  />
                </div>
                <div className="field">
                  <label htmlFor="create-blank-theme">Theme / Aesthetic</label>
                  <input
                    id="create-blank-theme"
                    type="text"
                    value={projectTheme}
                    onChange={(e) => setProjectTheme(e.target.value)}
                    placeholder="e.g., Nordic orchestral fantasy"
                  />
                </div>
                <div className="field">
                  <label htmlFor="create-blank-lufs">Target Loudness (LUFS)</label>
                  <input
                    id="create-blank-lufs"
                    type="number"
                    step="0.5"
                    className="mono"
                    value={targetLufs}
                    onChange={(e) => setTargetLufs(Number(e.target.value))}
                  />
                </div>
                <label className="row-gap small" style={{ gridColumn: '1 / -1', cursor: 'pointer' }}>
                  <input
                    type="checkbox"
                    checked={createDefaultManifest}
                    onChange={(e) => setCreateDefaultManifest(e.target.checked)}
                  />
                  <span>
                    Pre-populate with a standard indie game audio suite (Exploration Loop, Combat/Boss Loop,
                    Transitions, Fanfares, UI &amp; Foley SFX)
                  </span>
                </label>
              </div>
            )}

            <div className="row-between">
              <span className="small muted">
                {createMode === 'blank'
                  ? 'Creates an editable project ready for Foundation generation.'
                  : 'Extracts Audio Style Bible + full categorized Asset Manifest automatically.'}
              </span>
              <button
                type="submit"
                className="btn btn-primary"
                disabled={submitting}
              >
                <Plus size={14} />
                {submitting
                  ? createMode === 'blank'
                    ? 'Creating…'
                    : 'Parsing GDD…'
                  : createMode === 'blank'
                  ? 'Create Blank Project'
                  : 'Parse GDD & Create Project'}
              </button>
            </div>
          </form>
        </div>
      )}

      {/* Projects Table */}
      <div className="card">
        <h2>
          <span>Projects ({projects.length})</span>
        </h2>

        {loading ? (
          <div className="muted" style={{ padding: 16 }}>
            Loading projects…
          </div>
        ) : projects.length === 0 ? (
          <div className="empty-state">
            <Music size={28} color="var(--navy)" />
            <h3>{search ? 'No Matching Projects' : 'Welcome to ToneAnvil'}</h3>
            <p className="small">
              {search
                ? `No projects match "${search}". Clear the search box or create a new project.`
                : 'Upload a Game Design Document above or start a blank project to begin crafting your indie game audio pack.'}
            </p>
          </div>
        ) : (
          <div className="table-wrap">
            <table className="wb">
              <thead>
                <tr>
                  <th>Project</th>
                  <th>Theme</th>
                  <th className="center">Assets Ready</th>
                  <th className="center">Foundation</th>
                  <th className="num">Target LUFS</th>
                  <th>Updated</th>
                  <th className="center">Actions</th>
                </tr>
              </thead>
              <tbody>
                {projects.map((p) => (
                  <tr
                    key={p.id}
                    className="row-clickable"
                    onClick={() => onOpenProject(p.id)}
                  >
                    <td>
                      <strong style={{ color: 'var(--navy)' }}>{p.name}</strong>
                      <div className="small muted mono">{p.slug}</div>
                    </td>
                    <td>{p.theme || <span className="muted">—</span>}</td>
                    <td className="center mono">
                      <span
                        className={`badge ${
                          p.total_assets > 0 && p.ready_assets === p.total_assets
                            ? 'badge-ok'
                            : p.ready_assets > 0
                            ? 'badge-der'
                            : 'badge-muted'
                        }`}
                      >
                        {p.ready_assets} / {p.total_assets} ready
                      </span>
                    </td>
                    <td className="center">
                      {p.foundation_locked ? (
                        <span className="badge badge-ok">
                          <Lock size={10} /> Locked
                        </span>
                      ) : (
                        <span className="badge badge-in">
                          <Unlock size={10} /> Unlocked
                        </span>
                      )}
                    </td>
                    <td className="num mono">{p.target_lufs.toFixed(1)}</td>
                    <td className="small muted mono">
                      {new Date(p.updated_at).toLocaleString()}
                    </td>
                    <td
                      className="center"
                      style={{ whiteSpace: 'nowrap' }}
                      onClick={(e) => {
                        e.stopPropagation();
                      }}
                    >
                      <div className="row-actions">
                        <button
                          type="button"
                          className="btn btn-xs btn-primary"
                          onClick={() => onOpenProject(p.id)}
                        >
                          Open Studio
                        </button>
                        <button
                          type="button"
                          className="btn btn-xs"
                          onClick={() => handleDuplicate(p)}
                          title="Duplicate project"
                          aria-label={`Duplicate ${p.name}`}
                        >
                          <Copy size={12} />
                        </button>
                        <button
                          type="button"
                          className="btn btn-xs btn-danger"
                          onClick={() => setDeleteTarget(p)}
                          title="Delete project"
                          aria-label={`Delete ${p.name}`}
                        >
                          <Trash2 size={12} />
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Delete Project Confirmation Modal */}
      {deleteTarget && (
        <div
          className="modal-backdrop"
          role="dialog"
          aria-modal="true"
          aria-label="Confirm Delete Project"
          onClick={(e) => {
            if (e.target === e.currentTarget) setDeleteTarget(null);
          }}
        >
          <div className="modal-card">
            <div className="modal-header">
              <h3>
                <Trash2 size={16} /> Delete Project
              </h3>
              <button
                type="button"
                className="modal-close"
                onClick={() => setDeleteTarget(null)}
                aria-label="Close modal"
              >
                <X size={16} />
              </button>
            </div>
            <div className="modal-body">
              <div className="banner banner-block">
                <span>
                  Permanently delete <strong>{deleteTarget.name}</strong> (
                  <span className="mono">{deleteTarget.slug}</span>), all{' '}
                  <strong>{deleteTarget.total_assets}</strong> assets, and all generated audio takes
                  on disk? This action cannot be undone.
                </span>
              </div>
            </div>
            <div className="modal-footer">
              <button
                type="button"
                className="btn"
                onClick={() => setDeleteTarget(null)}
                disabled={deleting}
              >
                Cancel
              </button>
              <button
                type="button"
                className="btn btn-danger-solid"
                onClick={handleConfirmDelete}
                disabled={deleting}
              >
                <Trash2 size={14} />
                {deleting ? 'Deleting…' : 'Delete Project Permanently'}
              </button>
            </div>
          </div>
        </div>
      )}
    </main>
  );
}
