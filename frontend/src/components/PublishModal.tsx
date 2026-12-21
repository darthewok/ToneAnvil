import { useEffect, useState } from 'react';
import {
  CheckCircle2,
  Copy,
  Download,
  FolderOpen,
  PackageCheck,
  X,
} from 'lucide-react';
import { api } from '../api/client';
import type { ProjectDetail, PublishResult } from '../api/types';

interface PublishModalProps {
  open: boolean;
  project: ProjectDetail;
  onClose: () => void;
  onPublished?: (result: PublishResult) => void;
}

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export function PublishModal({ open, project, onClose, onPublished }: PublishModalProps) {
  const [exportDir, setExportDir] = useState(project.export_dir || '');
  const [exportAac, setExportAac] = useState(false);
  const [publishing, setPublishing] = useState(false);
  const [result, setResult] = useState<PublishResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    if (open) {
      setExportDir(project.export_dir || '');
      setError(null);
      setCopied(false);
    }
  }, [open, project.export_dir]);

  useEffect(() => {
    if (!open) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [open, onClose]);

  if (!open) return null;

  const readyCount = project.assets.filter((a) => a.selected_take_id).length;

  const handlePublish = async () => {
    setPublishing(true);
    setError(null);
    try {
      const res = await api.publishProject(project.id, {
        export_dir: exportDir.trim() || undefined,
        export_aac: exportAac,
      });
      setResult(res);
      onPublished?.(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Publish failed');
    } finally {
      setPublishing(false);
    }
  };

  const handleCopyPath = async () => {
    const target = result?.export_dir || exportDir;
    if (!target) return;
    try {
      await navigator.clipboard.writeText(target);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      // Fallback
    }
  };

  const handleOpenFolder = async () => {
    try {
      await api.openProjectFolder(project.id, result?.export_dir || exportDir || undefined);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to open folder');
    }
  };

  return (
    <div
      className="modal-backdrop"
      role="dialog"
      aria-modal="true"
      aria-label="Publish Deliverables"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div className="modal-card modal-lg">
        <div className="modal-header">
          <h3>
            <PackageCheck size={16} />
            Publish Deliverables — {project.name}
          </h3>
          <button type="button" className="modal-close" onClick={onClose} aria-label="Close modal">
            <X size={16} />
          </button>
        </div>

        <div className="modal-body">
          {readyCount === 0 && (
            <div className="banner banner-warn">
              <span>
                No assets have a selected audio take yet. Publishing will still write{' '}
                <code>audio_manifest.json</code> and <code>style_bible.json</code>, plus any ABC
                scores.
              </span>
            </div>
          )}

          {error && <div className="banner banner-block">{error}</div>}

          <div className="card">
            <div className="stack">
              <div className="field">
                <label htmlFor="publish-dir-input">
                  <span>Dedicated Local Deliverables Folder</span>
                  <span className="mono">{readyCount}/{project.assets.length} assets with selected takes</span>
                </label>
                <div className="row-gap">
                  <input
                    id="publish-dir-input"
                    type="text"
                    className="mono style-in"
                    style={{ flex: 1 }}
                    value={exportDir}
                    onChange={(e) => setExportDir(e.target.value)}
                    placeholder={`exports\\${project.slug}`}
                  />
                  <button
                    type="button"
                    className="btn btn-sm"
                    onClick={handleCopyPath}
                    disabled={!exportDir && !result?.export_dir}
                  >
                    <Copy size={13} />
                    {copied ? 'Copied!' : 'Copy Path'}
                  </button>
                  <button
                    type="button"
                    className="btn btn-sm"
                    onClick={handleOpenFolder}
                    disabled={!result && !exportDir}
                  >
                    <FolderOpen size={13} />
                    Open Folder
                  </button>
                </div>
              </div>

              <label className="row-gap small" style={{ cursor: 'pointer' }}>
                <input
                  type="checkbox"
                  checked={exportAac}
                  onChange={(e) => setExportAac(e.target.checked)}
                />
                <span>Include AAC (.m4a) copies alongside 48kHz 24-bit WAV and 44.1kHz MP3</span>
              </label>

              <div className="small muted">
                Output tree: <span className="mono">music/</span>,{' '}
                <span className="mono">cues/</span>, <span className="mono">sfx/</span>,{' '}
                <span className="mono">scores/</span> (.abc),{' '}
                <span className="mono">audio_manifest.json</span>,{' '}
                <span className="mono">style_bible.json</span>.
              </div>
            </div>
          </div>

          {result && (
            <div className="card card-tint-tot">
              <div className="row-between" style={{ marginBottom: 8 }}>
                <div className="row-gap">
                  <CheckCircle2 size={16} color="var(--ok)" />
                  <strong>
                    Published {result.files_written} files ({result.asset_count} assets
                    {result.skipped_count > 0 ? `, ${result.skipped_count} pending` : ''})
                  </strong>
                </div>
                <a
                  href={api.getExportZipUrl(project.id)}
                  className="btn btn-sm btn-primary"
                  download={`${project.slug}_audio_pack.zip`}
                >
                  <Download size={13} />
                  Download ZIP Pack
                </a>
              </div>

              <div className="small mono" style={{ marginBottom: 8, wordBreak: 'break-all' }}>
                Folder: {result.export_dir}
              </div>

              {result.tree.length > 0 && (
                <div className="file-tree">
                  {result.tree.map((item) => (
                    <div key={item.path} className="row-between">
                      <span>{item.path}</span>
                      <span className="muted">{formatBytes(item.size_bytes)}</span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>

        <div className="modal-footer">
          <a
            href={api.getExportZipUrl(project.id)}
            className="btn"
            download={`${project.slug}_audio_pack.zip`}
          >
            <Download size={14} />
            Download ZIP
          </a>
          <button type="button" className="btn" onClick={onClose}>
            Close
          </button>
          <button
            type="button"
            className="btn btn-accent"
            onClick={handlePublish}
            disabled={publishing}
          >
            <PackageCheck size={14} />
            {publishing ? 'Publishing…' : 'Publish to Local Folder'}
          </button>
        </div>
      </div>
    </div>
  );
}
