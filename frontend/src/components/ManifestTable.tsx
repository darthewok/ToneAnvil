import { useEffect, useState } from 'react';
import {
  ArrowDown,
  ArrowUp,
  Copy,
  Lock,
  Play,
  Plus,
  Sparkles,
  Trash2,
  X,
} from 'lucide-react';
import { api } from '../api/client';
import type {
  AssetCategory,
  AudioAsset,
  AudioEngine,
  DerivationMode,
  Job,
  ProjectDetail,
} from '../api/types';

interface ManifestTableProps {
  project: ProjectDetail;
  selectedAssetId: string | null;
  activeJobs: Job[];
  onSelectAsset: (assetId: string) => void;
  onRefreshProject: () => Promise<void>;
}

const CATEGORY_ORDER: { key: AssetCategory; label: string; buttonLabel: string }[] = [
  { key: 'exploration_loop', label: 'Exploration Loops', buttonLabel: 'Generate Exploration Loops' },
  { key: 'combat_loop', label: 'Combat / Boss Loops', buttonLabel: 'Generate Combat Loops' },
  { key: 'fanfare', label: 'Level-Up / Victory Fanfares', buttonLabel: 'Generate Fanfares' },
  { key: 'transition', label: 'Transitions', buttonLabel: 'Generate Transitions' },
  { key: 'sfx', label: 'UI & Foley SFX', buttonLabel: 'Generate All SFX' },
];

export function ManifestTable({
  project,
  selectedAssetId,
  activeJobs,
  onSelectAsset,
  onRefreshProject,
}: ManifestTableProps) {
  const [checkedIds, setCheckedIds] = useState<Set<string>>(new Set());
  const [adaptBeforeBatch, setAdaptBeforeBatch] = useState(true);
  const [batchBusy, setBatchBusy] = useState(false);
  const [showAddModal, setShowAddModal] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState<AudioAsset | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!showAddModal && !deleteTarget) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        if (deleteTarget) setDeleteTarget(null);
        else if (showAddModal) setShowAddModal(false);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [showAddModal, deleteTarget]);

  // Add Asset form state
  const [newName, setNewName] = useState('');
  const [newSlug, setNewSlug] = useState('');
  const [newCategory, setNewCategory] = useState<AssetCategory>('sfx');
  const [newEngine, setNewEngine] = useState<AudioEngine>('tangoflux');
  const [newDerivation, setNewDerivation] = useState<DerivationMode>('independent');
  const [newDuration, setNewDuration] = useState(2.0);
  const [newIsLoop, setNewIsLoop] = useState(false);
  const [newPrompt, setNewPrompt] = useState('');
  const [creating, setCreating] = useState(false);

  const sortedAssets = [...project.assets].sort((a, b) => a.order_index - b.order_index);
  const sfxAssets = sortedAssets.filter((a) => a.category === 'sfx');

  const toggleCheck = (id: string) => {
    setCheckedIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const toggleAll = () => {
    if (checkedIds.size === sortedAssets.length) {
      setCheckedIds(new Set());
    } else {
      setCheckedIds(new Set(sortedAssets.map((a) => a.id)));
    }
  };

  const handleEngineToggle = async (asset: AudioAsset, engine: AudioEngine) => {
    if (asset.engine === engine) return;
    setError(null);
    try {
      await api.updateAsset(asset.id, { engine });
      await onRefreshProject();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to switch engine');
    }
  };

  const handleDuplicate = async (asset: AudioAsset) => {
    setError(null);
    try {
      const dup = await api.duplicateAsset(asset.id);
      await onRefreshProject();
      onSelectAsset(dup.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to duplicate asset');
    }
  };

  const handleConfirmDelete = async () => {
    if (!deleteTarget) return;
    setError(null);
    try {
      await api.deleteAsset(deleteTarget.id);
      setDeleteTarget(null);
      setCheckedIds((prev) => {
        const next = new Set(prev);
        next.delete(deleteTarget.id);
        return next;
      });
      await onRefreshProject();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to delete asset');
    }
  };

  const handleMove = async (asset: AudioAsset, direction: -1 | 1) => {
    const idx = sortedAssets.findIndex((a) => a.id === asset.id);
    const swapIdx = idx + direction;
    if (idx < 0 || swapIdx < 0 || swapIdx >= sortedAssets.length) return;
    const nextIds = sortedAssets.map((a) => a.id);
    [nextIds[idx], nextIds[swapIdx]] = [nextIds[swapIdx], nextIds[idx]];
    setError(null);
    try {
      await api.reorderAssets(project.id, nextIds);
      await onRefreshProject();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to reorder assets');
    }
  };

  const runBatch = async (payload: {
    asset_ids?: string[];
    category?: AssetCategory;
    adapt_abc_first?: boolean;
  }) => {
    setBatchBusy(true);
    setError(null);
    try {
      await api.generateBatch(project.id, payload);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Batch generation failed');
    } finally {
      setBatchBusy(false);
    }
  };

  const handleGenerateAllAssets = async () => {
    if (sortedAssets.length === 0) return;
    await runBatch({
      asset_ids: sortedAssets.map((a) => a.id),
      adapt_abc_first: project.foundation_locked,
    });
  };

  const handleGenerateAllSfx = async () => {
    if (sfxAssets.length === 0) return;
    await runBatch({
      category: 'sfx',
      adapt_abc_first: false,
    });
  };

  const handleGenerateCategory = async (category: AssetCategory, groupAssets: AudioAsset[]) => {
    if (groupAssets.length === 0) return;
    await runBatch({
      category,
      adapt_abc_first: category !== 'sfx' && project.foundation_locked,
    });
  };

  const handleGenerateSelected = async () => {
    const ids = Array.from(checkedIds);
    if (ids.length === 0) return;
    await runBatch({
      asset_ids: ids,
      adapt_abc_first: adaptBeforeBatch && project.foundation_locked,
    });
    setCheckedIds(new Set());
  };

  const handleQuickGenerate = async (asset: AudioAsset) => {
    setError(null);
    try {
      await api.generateAsset(asset.id, {
        variations: 1,
        adapt_abc_first:
          asset.engine === 'ace_flash' &&
          asset.derivation_mode === 'abc_adapted' &&
          !asset.abc_score &&
          project.foundation_locked,
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to queue asset generation');
    }
  };

  const handleCreateAsset = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newName.trim()) return;
    setCreating(true);
    setError(null);
    try {
      const created = await api.createAsset(project.id, {
        name: newName.trim(),
        slug: newSlug.trim() || undefined,
        category: newCategory,
        engine: newEngine,
        derivation_mode: newDerivation,
        duration_sec: Number(newDuration) || 2.0,
        is_loop: newIsLoop,
        prompt: newPrompt.trim(),
        target_lufs: project.target_lufs,
      });
      setShowAddModal(false);
      setNewName('');
      setNewSlug('');
      setNewPrompt('');
      await onRefreshProject();
      onSelectAsset(created.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to create asset');
    } finally {
      setCreating(false);
    }
  };

  const getStatusBadge = (asset: AudioAsset) => {
    const activeJob = activeJobs.find((j) => j.asset_id === asset.id);
    if (activeJob) {
      return (
        <span className="badge badge-warn mono">
          {activeJob.status === 'running'
            ? `${Math.round(activeJob.progress)}%`
            : 'Queued'}
        </span>
      );
    }
    if (asset.status === 'ready' || asset.selected_take_id) {
      return <span className="badge badge-ok">Ready</span>;
    }
    if (asset.status === 'failed') {
      return <span className="badge badge-block">Failed</span>;
    }
    return <span className="badge badge-muted">Pending</span>;
  };

  const getRowTintClass = (asset: AudioAsset) => {
    if (asset.derivation_mode === 'foundation') return 'cell-in';
    if (asset.engine === 'tangoflux') return 'cell-out';
    if (asset.derivation_mode === 'abc_adapted') return 'cell-der';
    return '';
  };

  return (
    <div className="card manifest-card">
      {/* Fixed Non-Scrolling Manifest Card Header */}
      <div className="manifest-card-header">
        <div className="row-gap">
          <h2 className="manifest-card-title">
            Audio Asset Manifest ({sortedAssets.length})
          </h2>
        </div>

        <div className="row-gap">
          {sortedAssets.length > 0 && (
            <button
              type="button"
              className="btn btn-sm btn-primary"
              onClick={handleGenerateAllAssets}
              disabled={batchBusy}
              title="Queue all project assets sequentially in the GPU queue using each asset's saved defaults"
            >
              <Sparkles size={13} />
              {batchBusy ? 'Queueing…' : `Generate All Assets (${sortedAssets.length})`}
            </button>
          )}

          {sfxAssets.length > 0 && (
            <button
              type="button"
              className="btn btn-sm btn-sfx"
              onClick={handleGenerateAllSfx}
              disabled={batchBusy}
              title="Queue all Foley & UI SFX assets sequentially via TangoFlux"
            >
              <Sparkles size={13} />
              Generate All SFX ({sfxAssets.length})
            </button>
          )}

          {checkedIds.size > 0 && (
            <>
              {project.foundation_locked && (
                <label className="row-gap small" style={{ fontWeight: 500, color: 'var(--ink)' }}>
                  <input
                    type="checkbox"
                    checked={adaptBeforeBatch}
                    onChange={(e) => setAdaptBeforeBatch(e.target.checked)}
                  />
                  Auto-adapt ABC
                </label>
              )}
              <button
                type="button"
                className="btn btn-sm btn-accent"
                onClick={handleGenerateSelected}
                disabled={batchBusy}
              >
                <Sparkles size={13} />
                Generate Selected ({checkedIds.size})
              </button>
            </>
          )}

          <button
            type="button"
            className="btn btn-sm"
            onClick={() => setShowAddModal(true)}
          >
            <Plus size={13} />
            Add Asset
          </button>
        </div>
      </div>

      {error && (
        <div style={{ padding: '8px 14px 0', flexShrink: 0 }}>
          <div className="banner banner-block">
            <span>{error}</span>
          </div>
        </div>
      )}

      {/* Single Dedicated Inner Scroll Region */}
      <div className="manifest-scroll">
        {sortedAssets.length === 0 ? (
          <div style={{ padding: 16 }}>
            <div className="empty-state">
              <h3>Manifest is Empty</h3>
              <p className="small">Add your first exploration loop, boss theme, fanfare, or SFX asset.</p>
              <button
                type="button"
                className="btn btn-primary"
                onClick={() => setShowAddModal(true)}
              >
                <Plus size={14} /> Add Asset
              </button>
            </div>
          </div>
        ) : (
          <table className="wb">
            <thead>
              <tr>
                <th className="center" style={{ width: 30 }}>
                  <input
                    type="checkbox"
                    checked={
                      sortedAssets.length > 0 && checkedIds.size === sortedAssets.length
                    }
                    onChange={toggleAll}
                    aria-label="Select all assets"
                  />
                </th>
                <th>Asset / Slug</th>
                <th>Engine</th>
                <th className="num">Duration</th>
                <th className="center">Mode</th>
                <th className="center">Takes</th>
                <th className="center">Status</th>
                <th className="center">Actions</th>
              </tr>
            </thead>
            <tbody>
              {CATEGORY_ORDER.map(({ key, label, buttonLabel }) => {
                const groupAssets = sortedAssets.filter((a) => a.category === key);
                if (groupAssets.length === 0) return null;

                return (
                  <GroupRows
                    key={key}
                    category={key}
                    label={`${label} (${groupAssets.length})`}
                    buttonLabel={`${buttonLabel} (${groupAssets.length})`}
                    assets={groupAssets}
                    allAssetsCount={sortedAssets.length}
                    sortedAssets={sortedAssets}
                    selectedAssetId={selectedAssetId}
                    foundationAssetId={project.foundation_asset_id}
                    foundationLocked={project.foundation_locked}
                    checkedIds={checkedIds}
                    batchBusy={batchBusy}
                    getStatusBadge={getStatusBadge}
                    getRowTintClass={getRowTintClass}
                    onToggleCheck={toggleCheck}
                    onSelectAsset={onSelectAsset}
                    onEngineToggle={handleEngineToggle}
                    onQuickGenerate={handleQuickGenerate}
                    onGenerateGroup={() => handleGenerateCategory(key, groupAssets)}
                    onMove={handleMove}
                    onDuplicate={handleDuplicate}
                    onDelete={setDeleteTarget}
                  />
                );
              })}
            </tbody>
          </table>
        )}
      </div>

      {/* Add Custom Asset Modal */}
      {showAddModal && (
        <div
          className="modal-backdrop"
          role="dialog"
          aria-modal="true"
          aria-label="Add Custom Audio Asset"
          onClick={(e) => {
            if (e.target === e.currentTarget) setShowAddModal(false);
          }}
        >
          <div className="modal-card">
            <div className="modal-header">
              <h3>
                <Plus size={16} /> Add Audio Asset
              </h3>
              <button
                type="button"
                className="modal-close"
                onClick={() => setShowAddModal(false)}
                aria-label="Close modal"
              >
                <X size={16} />
              </button>
            </div>
            <form onSubmit={handleCreateAsset}>
              <div className="modal-body">
                <div className="grid-2">
                  <div className="field">
                    <label htmlFor="add-asset-name">Asset Name *</label>
                    <input
                      id="add-asset-name"
                      type="text"
                      required
                      value={newName}
                      onChange={(e) => setNewName(e.target.value)}
                      placeholder="e.g., Sword Parry Clang"
                    />
                  </div>
                  <div className="field">
                    <label htmlFor="add-asset-slug">Slug (auto-generated if blank)</label>
                    <input
                      id="add-asset-slug"
                      type="text"
                      className="mono"
                      value={newSlug}
                      onChange={(e) => setNewSlug(e.target.value)}
                      placeholder="sfx_sword_parry_clang"
                    />
                  </div>
                </div>

                <div className="grid-3">
                  <div className="field">
                    <label htmlFor="add-asset-cat">Category</label>
                    <select
                      id="add-asset-cat"
                      value={newCategory}
                      onChange={(e) => {
                        const cat = e.target.value as AssetCategory;
                        setNewCategory(cat);
                        if (cat === 'sfx') {
                          setNewEngine('tangoflux');
                          setNewDerivation('independent');
                          setNewIsLoop(false);
                          setNewDuration(1.5);
                        } else {
                          const isLoopCat = cat === 'exploration_loop' || cat === 'combat_loop';
                          setNewEngine('ace_flash');
                          setNewDerivation('abc_adapted');
                          setNewIsLoop(isLoopCat);
                          setNewDuration(cat === 'exploration_loop' ? 60.0 : cat === 'combat_loop' ? 45.0 : 4.0);
                        }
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
                    <label htmlFor="add-asset-engine">Engine</label>
                    <select
                      id="add-asset-engine"
                      value={newEngine}
                      onChange={(e) => setNewEngine(e.target.value as AudioEngine)}
                    >
                      <option value="ace_flash">ACE Flash (Music)</option>
                      <option value="tangoflux">TangoFlux (SFX)</option>
                    </select>
                  </div>

                  <div className="field">
                    <label htmlFor="add-asset-dur">Duration (sec)</label>
                    <input
                      id="add-asset-dur"
                      type="number"
                      step="0.1"
                      min="0.2"
                      max="600"
                      className="mono"
                      value={newDuration}
                      onChange={(e) => setNewDuration(Number(e.target.value))}
                    />
                  </div>
                </div>

                <div className="grid-2">
                  <div className="field">
                    <label htmlFor="add-asset-deriv">Derivation Mode</label>
                    <select
                      id="add-asset-deriv"
                      value={newDerivation}
                      onChange={(e) => setNewDerivation(e.target.value as DerivationMode)}
                    >
                      <option value="independent">Independent</option>
                      <option value="abc_adapted">ABC Adapted (from Foundation)</option>
                      <option value="foundation">Main Theme Foundation</option>
                    </select>
                  </div>

                  <div className="field" style={{ justifyContent: 'flex-end' }}>
                    <label style={{ flexDirection: 'row', justifyContent: 'flex-start', cursor: 'pointer' }}>
                      <input
                        type="checkbox"
                        checked={newIsLoop}
                        onChange={(e) => setNewIsLoop(e.target.checked)}
                      />
                      <span>Seamless Loop (FFmpeg crossfade)</span>
                    </label>
                  </div>
                </div>

                <div className="field">
                  <label htmlFor="add-asset-prompt">Generation Prompt</label>
                  <textarea
                    id="add-asset-prompt"
                    rows={3}
                    value={newPrompt}
                    onChange={(e) => setNewPrompt(e.target.value)}
                    placeholder="Describe instrumentation, mood, Foley materials, transients…"
                  />
                </div>
              </div>
              <div className="modal-footer">
                <button
                  type="button"
                  className="btn"
                  onClick={() => setShowAddModal(false)}
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  className="btn btn-primary"
                  disabled={creating || !newName.trim()}
                >
                  <Plus size={14} />
                  {creating ? 'Adding…' : 'Add Asset'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Delete Asset Confirmation Modal */}
      {deleteTarget && (
        <div
          className="modal-backdrop"
          role="dialog"
          aria-modal="true"
          aria-label="Delete Audio Asset"
          onClick={(e) => {
            if (e.target === e.currentTarget) setDeleteTarget(null);
          }}
        >
          <div className="modal-card">
            <div className="modal-header">
              <h3>
                <Trash2 size={16} /> Delete Asset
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
              <p style={{ margin: 0 }}>
                Delete <strong>{deleteTarget.name}</strong> (
                <span className="mono">{deleteTarget.slug}</span>) and all{' '}
                <strong>{deleteTarget.takes.length}</strong> recorded audio take(s)? This cannot
                be undone.
              </p>
            </div>
            <div className="modal-footer">
              <button type="button" className="btn" onClick={() => setDeleteTarget(null)}>
                Cancel
              </button>
              <button
                type="button"
                className="btn btn-danger-solid"
                onClick={handleConfirmDelete}
              >
                <Trash2 size={14} /> Delete Asset
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

interface GroupRowsProps {
  category: AssetCategory;
  label: string;
  buttonLabel: string;
  assets: AudioAsset[];
  allAssetsCount: number;
  sortedAssets: AudioAsset[];
  selectedAssetId: string | null;
  foundationAssetId: string | null;
  foundationLocked: boolean;
  checkedIds: Set<string>;
  batchBusy: boolean;
  getStatusBadge: (asset: AudioAsset) => React.ReactNode;
  getRowTintClass: (asset: AudioAsset) => string;
  onToggleCheck: (id: string) => void;
  onSelectAsset: (id: string) => void;
  onEngineToggle: (asset: AudioAsset, engine: AudioEngine) => void;
  onQuickGenerate: (asset: AudioAsset) => void;
  onGenerateGroup: () => void;
  onMove: (asset: AudioAsset, direction: -1 | 1) => void;
  onDuplicate: (asset: AudioAsset) => void;
  onDelete: (asset: AudioAsset) => void;
}

function GroupRows({
  category,
  label,
  buttonLabel,
  assets,
  allAssetsCount,
  sortedAssets,
  selectedAssetId,
  foundationAssetId,
  foundationLocked,
  checkedIds,
  batchBusy,
  getStatusBadge,
  getRowTintClass,
  onToggleCheck,
  onSelectAsset,
  onEngineToggle,
  onQuickGenerate,
  onGenerateGroup,
  onMove,
  onDuplicate,
  onDelete,
}: GroupRowsProps) {
  return (
    <>
      <tr className="group-header">
        <td colSpan={8}>
          <div className="row-between">
            <span>{label}</span>
            <button
              type="button"
              className={`btn btn-xs ${category === 'sfx' ? 'btn-sfx' : ''}`}
              onClick={onGenerateGroup}
              disabled={batchBusy}
            >
              <Sparkles size={11} />
              {buttonLabel}
            </button>
          </div>
        </td>
      </tr>
      {assets.map((asset) => {
        const isSelected = asset.id === selectedAssetId;
        const globalIndex = sortedAssets.findIndex((a) => a.id === asset.id);
        const isLockedFoundation =
          foundationLocked && foundationAssetId === asset.id;

        return (
          <tr
            key={asset.id}
            className={`row-clickable ${isSelected ? 'row-selected' : ''}`}
            onClick={() => onSelectAsset(asset.id)}
          >
            <td
              className="center"
              onClick={(e) => {
                e.stopPropagation();
              }}
            >
              <input
                type="checkbox"
                checked={checkedIds.has(asset.id)}
                onChange={() => onToggleCheck(asset.id)}
                aria-label={`Select ${asset.name}`}
              />
            </td>

            <td className={getRowTintClass(asset)}>
              <div className="row-gap" style={{ gap: 6 }}>
                <strong>{asset.name}</strong>
                {isLockedFoundation && (
                  <span className="badge badge-ok">
                    <Lock size={10} /> Foundation
                  </span>
                )}
                {asset.derivation_mode === 'abc_adapted' && (
                  <span className="badge badge-der">ABC</span>
                )}
              </div>
              <div className="small muted mono">{asset.slug}</div>
            </td>

            <td
              onClick={(e) => {
                e.stopPropagation();
              }}
            >
              <div className="seg-toggle" role="group" aria-label={`Engine for ${asset.name}`}>
                <button
                  type="button"
                  className={asset.engine === 'ace_flash' ? 'active-ace' : ''}
                  onClick={() => onEngineToggle(asset, 'ace_flash')}
                >
                  ACE Flash
                </button>
                <button
                  type="button"
                  className={asset.engine === 'tangoflux' ? 'active-tf' : ''}
                  onClick={() => onEngineToggle(asset, 'tangoflux')}
                >
                  TangoFlux
                </button>
              </div>
            </td>

            <td className="num mono">
              {asset.duration_sec}s
              {asset.bpm ? <div className="small muted">{asset.bpm} BPM</div> : null}
            </td>

            <td className="center">
              <span className="badge badge-muted">
                {asset.is_loop ? 'Loop' : 'One-Shot'}
              </span>
            </td>

            <td className="center mono">{asset.takes.length}</td>

            <td className="center">{getStatusBadge(asset)}</td>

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
                  onClick={() => onQuickGenerate(asset)}
                  title="Generate new take"
                  aria-label={`Generate ${asset.name}`}
                >
                  <Play size={11} />
                </button>
                <button
                  type="button"
                  className="btn btn-xs"
                  onClick={() => onMove(asset, -1)}
                  disabled={globalIndex <= 0}
                  title="Move up"
                  aria-label={`Move ${asset.name} up`}
                >
                  <ArrowUp size={11} />
                </button>
                <button
                  type="button"
                  className="btn btn-xs"
                  onClick={() => onMove(asset, 1)}
                  disabled={globalIndex >= allAssetsCount - 1}
                  title="Move down"
                  aria-label={`Move ${asset.name} down`}
                >
                  <ArrowDown size={11} />
                </button>
                <button
                  type="button"
                  className="btn btn-xs"
                  onClick={() => onDuplicate(asset)}
                  title="Duplicate asset"
                  aria-label={`Duplicate ${asset.name}`}
                >
                  <Copy size={11} />
                </button>
                <button
                  type="button"
                  className="btn btn-xs btn-danger"
                  onClick={() => onDelete(asset)}
                  title="Delete asset"
                  aria-label={`Delete ${asset.name}`}
                >
                  <Trash2 size={11} />
                </button>
              </div>
            </td>
          </tr>
        );
      })}
    </>
  );
}
