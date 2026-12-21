import { useEffect, useState } from 'react';
import {
  ArrowLeft,
  BookOpen,
  Download,
  FileMusic,
  FolderOpen,
  Layers,
  PackageCheck,
} from 'lucide-react';
import { api } from '../api/client';
import type { EnginesHealth, Job, ProjectDetail, PublishResult } from '../api/types';
import { AssetInspector } from '../components/AssetInspector';
import { FoundationPicker } from '../components/FoundationPicker';
import { ManifestTable } from '../components/ManifestTable';
import { PublishModal } from '../components/PublishModal';
import { StyleBiblePanel } from '../components/StyleBiblePanel';

type StudioTab = 'foundation' | 'manifest' | 'style_bible' | 'deliverables';

interface ProjectStudioPageProps {
  project: ProjectDetail;
  jobs: Job[];
  activeJobs: Job[];
  engines: EnginesHealth | null;
  parseWarnings: string[];
  onDismissWarnings: () => void;
  onBack: () => void;
  onProjectUpdated: (project: ProjectDetail) => void;
  onRefreshProject: () => Promise<void>;
  onOpenSettings: () => void;
  onManifestModeChange?: (isManifest: boolean) => void;
}

export function ProjectStudioPage({
  project,
  jobs,
  activeJobs,
  engines,
  parseWarnings,
  onDismissWarnings,
  onBack,
  onProjectUpdated,
  onRefreshProject,
  onOpenSettings,
  onManifestModeChange,
}: ProjectStudioPageProps) {
  const [activeTab, setActiveTab] = useState<StudioTab>(
    project.foundation_locked ? 'manifest' : 'foundation'
  );
  const [selectedAssetId, setSelectedAssetId] = useState<string | null>(
    project.assets[0]?.id ?? null
  );
  const [publishOpen, setPublishOpen] = useState(false);
  const [lastPublish, setLastPublish] = useState<PublishResult | null>(null);

  useEffect(() => {
    onManifestModeChange?.(activeTab === 'manifest');
    return () => onManifestModeChange?.(false);
  }, [activeTab, onManifestModeChange]);

  useEffect(() => {
    if (project.assets.length > 0 && !project.assets.some((a) => a.id === selectedAssetId)) {
      setSelectedAssetId(project.assets[0].id);
    } else if (project.assets.length === 0) {
      setSelectedAssetId(null);
    }
  }, [project.id, project.assets, selectedAssetId]);

  const selectedAsset = project.assets.find((a) => a.id === selectedAssetId) ?? null;
  const readyAssets = project.assets.filter((a) => a.selected_take_id);
  const pendingAssets = project.assets.filter((a) => !a.selected_take_id);

  return (
    <div className={`studio-shell ${activeTab === 'manifest' ? 'manifest-mode' : ''}`}>
      {/* Secondary Tab Bar */}
      <nav className="tabbar" aria-label="Studio Workspace Tabs">
        <div className="tabs" role="tablist">
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === 'foundation'}
            className={`tab-btn ${activeTab === 'foundation' ? 'active' : ''}`}
            onClick={() => setActiveTab('foundation')}
          >
            <FileMusic size={14} />
            1. Foundation
            {project.foundation_locked && <span className="badge badge-ok">Locked</span>}
          </button>

          <button
            type="button"
            role="tab"
            aria-selected={activeTab === 'manifest'}
            className={`tab-btn ${activeTab === 'manifest' ? 'active' : ''}`}
            onClick={() => setActiveTab('manifest')}
          >
            <Layers size={14} />
            2. Manifest &amp; Studio
            <span className="badge badge-muted mono">
              {readyAssets.length}/{project.assets.length}
            </span>
          </button>

          <button
            type="button"
            role="tab"
            aria-selected={activeTab === 'style_bible'}
            className={`tab-btn ${activeTab === 'style_bible' ? 'active' : ''}`}
            onClick={() => setActiveTab('style_bible')}
          >
            <BookOpen size={14} />
            3. Style Bible
          </button>

          <button
            type="button"
            role="tab"
            aria-selected={activeTab === 'deliverables'}
            className={`tab-btn ${activeTab === 'deliverables' ? 'active' : ''}`}
            onClick={() => setActiveTab('deliverables')}
          >
            <PackageCheck size={14} />
            4. Deliverables
          </button>
        </div>

        <div className="actions-bar">
          <button type="button" className="btn btn-sm" onClick={onBack}>
            <ArrowLeft size={13} /> Projects
          </button>
          <button
            type="button"
            className="btn btn-sm btn-accent"
            onClick={() => setPublishOpen(true)}
          >
            <PackageCheck size={13} /> Publish Deliverables
          </button>
        </div>
      </nav>

      {/* Parse Warnings Banner */}
      {parseWarnings.length > 0 && (
        <div style={{ maxWidth: 1520, width: '100%', margin: '12px auto 0', padding: '0 20px' }}>
          <div className="banner banner-warn">
            <span>
              <strong>GDD Parse Notes:</strong> {parseWarnings.join(' · ')}
            </span>
            <button type="button" className="btn btn-xs" onClick={onDismissWarnings}>
              Dismiss
            </button>
          </div>
        </div>
      )}

      {/* Active GPU Queue Strip */}
      {activeJobs.length > 0 && (
        <div className="queue-strip-wrap">
          <div className="queue-strip">
            <div className="row-gap" style={{ gap: 8 }}>
              <strong>Sequential GPU Queue:</strong>
              <span>
                {activeJobs[0].asset_name || activeJobs[0].job_type}{' '}
                <span className="mono muted">({activeJobs[0].engine})</span> -{' '}
                {activeJobs[0].message}
              </span>
              <div className="queue-strip-bar" aria-hidden="true">
                <div
                  className="queue-strip-bar-fill"
                  style={{ width: `${Math.min(100, Math.max(4, activeJobs[0].progress))}%` }}
                />
              </div>
              <span className="badge badge-der mono">
                {Math.round(activeJobs[0].progress)}%
              </span>
              {activeJobs.length > 1 && (
                <span className="badge badge-muted mono">
                  +{activeJobs.length - 1} queued
                </span>
              )}
            </div>
            <div className="row-actions">
              <button
                type="button"
                className="btn btn-xs btn-danger"
                onClick={() => api.cancelJob(activeJobs[0].id).catch(() => {})}
              >
                Cancel Current
              </button>
              {activeJobs.length > 1 && (
                <button
                  type="button"
                  className="btn btn-xs btn-danger-solid"
                  onClick={() => api.cancelAllJobs(project.id).catch(() => {})}
                >
                  Cancel All ({activeJobs.length})
                </button>
              )}
            </div>
          </div>
        </div>
      )}

      {/* Tab Content */}
      {activeTab === 'foundation' && (
        <div className="page-container">
          <FoundationPicker
            project={project}
            activeJobs={activeJobs}
            aceAvailable={engines?.ace_flash?.available ?? false}
            onProjectUpdated={onProjectUpdated}
            onRefreshProject={onRefreshProject}
            onOpenSettings={onOpenSettings}
          />
        </div>
      )}

      {activeTab === 'manifest' && (
        <div className="workspace-body studio-split">
          <div className="main-pane studio-list-pane">
            <ManifestTable
              project={project}
              selectedAssetId={selectedAssetId}
              activeJobs={activeJobs}
              onSelectAsset={setSelectedAssetId}
              onRefreshProject={onRefreshProject}
            />
          </div>

          <AssetInspector
            project={project}
            asset={selectedAsset}
            activeJobs={activeJobs}
            recentJobs={jobs}
            onRefreshProject={onRefreshProject}
          />
        </div>
      )}

      {activeTab === 'style_bible' && (
        <div className="page-container">
          <StyleBiblePanel project={project} onProjectUpdated={onProjectUpdated} />
        </div>
      )}

      {activeTab === 'deliverables' && (
        <div className="page-container">
          <div className="card card-tint-tot">
            <div className="row-between">
              <div>
                <h2 style={{ border: 'none', margin: 0, padding: 0 }}>
                  Local Deliverables &amp; Audio Pack
                </h2>
                <div className="small muted" style={{ marginTop: 4 }}>
                  Target folder: <span className="mono">{project.export_dir}</span>
                </div>
              </div>
              <div className="row-gap">
                <button
                  type="button"
                  className="btn btn-sm"
                  onClick={() =>
                    api.openProjectFolder(project.id, lastPublish?.export_dir).catch(() => {})
                  }
                >
                  <FolderOpen size={13} /> Open Folder
                </button>
                <a
                  href={api.getExportZipUrl(project.id)}
                  className="btn btn-sm"
                  download={`${project.slug}_audio_pack.zip`}
                >
                  <Download size={13} /> Download ZIP Pack
                </a>
                <button
                  type="button"
                  className="btn btn-accent"
                  onClick={() => setPublishOpen(true)}
                >
                  <PackageCheck size={14} /> Publish to Local Folder
                </button>
              </div>
            </div>
          </div>

          <div className="grid-3">
            <div className="card">
              <div className="small muted">Approved Assets</div>
              <div className="mono" style={{ fontSize: 22, fontWeight: 700, color: 'var(--ok)' }}>
                {readyAssets.length} / {project.assets.length}
              </div>
            </div>
            <div className="card">
              <div className="small muted">Pending Assets</div>
              <div className="mono" style={{ fontSize: 22, fontWeight: 700, color: 'var(--warn)' }}>
                {pendingAssets.length}
              </div>
            </div>
            <div className="card">
              <div className="small muted">Target Loudness</div>
              <div className="mono" style={{ fontSize: 22, fontWeight: 700, color: 'var(--navy)' }}>
                {project.target_lufs.toFixed(1)} LUFS
              </div>
            </div>
          </div>

          <div className="card">
            <h2>Deliverables Readiness Checklist</h2>
            <div className="table-wrap">
              <table className="wb">
                <thead>
                  <tr>
                    <th>Asset</th>
                    <th>Subfolder</th>
                    <th>Engine</th>
                    <th className="num">Duration</th>
                    <th className="num">Measured LUFS</th>
                    <th className="center">ABC Score</th>
                    <th className="center">Status</th>
                  </tr>
                </thead>
                <tbody>
                  {project.assets.map((asset) => {
                    const take = asset.takes.find((t) => t.id === asset.selected_take_id);
                    const folder =
                      asset.category === 'exploration_loop' || asset.category === 'combat_loop'
                        ? 'music/'
                        : asset.category === 'sfx'
                        ? 'sfx/'
                        : 'cues/';

                    return (
                      <tr
                        key={asset.id}
                        className="row-clickable"
                        onClick={() => {
                          setSelectedAssetId(asset.id);
                          setActiveTab('manifest');
                        }}
                      >
                        <td>
                          <strong>{asset.name}</strong>
                          <div className="small muted mono">{asset.slug}</div>
                        </td>
                        <td className="mono">{folder}</td>
                        <td className="mono">{asset.engine}</td>
                        <td className="num mono">
                          {take?.actual_duration_sec != null
                            ? `${take.actual_duration_sec.toFixed(2)}s`
                            : `${asset.duration_sec}s (spec)`}
                        </td>
                        <td className="num mono">
                          {take?.lufs_measured != null ? `${take.lufs_measured.toFixed(1)}` : '-'}
                        </td>
                        <td className="center">
                          {asset.abc_score || take?.abc_score ? (
                            <span className="badge badge-der">scores/{asset.slug}.abc</span>
                          ) : (
                            <span className="muted">-</span>
                          )}
                        </td>
                        <td className="center">
                          {take ? (
                            <span className="badge badge-ok">Ready</span>
                          ) : (
                            <span className="badge badge-warn">Pending</span>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}

      <PublishModal
        open={publishOpen}
        project={project}
        onClose={() => setPublishOpen(false)}
        onPublished={(res) => setLastPublish(res)}
      />
    </div>
  );
}
