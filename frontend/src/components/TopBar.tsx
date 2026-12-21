import { ChevronRight, Settings, Volume1, Volume2, VolumeX } from 'lucide-react';
import type { EnginesHealth, Job, ProjectDetail, ProjectSummary } from '../api/types';
import { useVolume } from '../context/VolumeContext';

interface TopBarProps {
  projects: ProjectSummary[];
  currentProject: ProjectDetail | null;
  activeJobs: Job[];
  engines: EnginesHealth | null;
  onGoHome: () => void;
  onSelectProject: (projectId: string) => void;
  onOpenSettings: () => void;
}

export function TopBar({
  projects,
  currentProject,
  activeJobs,
  engines,
  onGoHome,
  onSelectProject,
  onOpenSettings,
}: TopBarProps) {
  const { effectiveVolume, muted, setVolume, toggleMute } = useVolume();
  const volumePct = Math.round(effectiveVolume * 100);
  const aceOk = engines?.ace_flash?.available ?? false;
  const tfOk = engines?.tangoflux?.available ?? false;
  const ffOk = engines?.ffmpeg?.available ?? false;

  let healthTone: 'ok' | 'warn' | 'block' = 'warn';
  let healthLabel = 'Checking Engines…';
  if (engines) {
    if (aceOk && tfOk && ffOk) {
      healthTone = 'ok';
      healthLabel = 'Engines Ready';
    } else if (ffOk && (aceOk || tfOk)) {
      healthTone = 'warn';
      healthLabel = aceOk ? 'ACE Ready · TF Idle' : 'TF Ready · ACE Offline';
    } else if (!ffOk) {
      healthTone = 'block';
      healthLabel = 'FFmpeg Missing';
    } else {
      healthTone = 'warn';
      healthLabel = 'Engines Offline';
    }
  }

  return (
    <header className="topbar">
      <div className="topbar-left">
        <button
          type="button"
          className="topbar-brand"
          onClick={onGoHome}
          title="Return to Projects Dashboard"
        >
          <h1>ToneAnvil</h1>
          <span className="topbar-sub">Indie Game Audio Studio</span>
        </button>

        {currentProject && (
          <div className="topbar-breadcrumb">
            <ChevronRight size={14} />
            <label htmlFor="topbar-project-switcher" className="sr-only" style={{ display: 'none' }}>
              Active Project
            </label>
            <select
              id="topbar-project-switcher"
              className="topbar-project-select"
              value={currentProject.id}
              onChange={(e) => onSelectProject(e.target.value)}
              aria-label="Switch project"
            >
              {projects.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
              {!projects.some((p) => p.id === currentProject.id) && (
                <option value={currentProject.id}>{currentProject.name}</option>
              )}
            </select>
          </div>
        )}
      </div>

      <div className="kpi-strip">
        {currentProject ? (
          <>
            <div className="kpi-pill">
              <span className="k">Assets Ready</span>
              <span className="v mono">
                {currentProject.ready_assets} / {currentProject.total_assets}
              </span>
            </div>
            <div className="kpi-pill">
              <span className="k">Foundation</span>
              <span className="v">
                {currentProject.foundation_locked ? 'Locked' : 'Unlocked'}
              </span>
            </div>
            <div className="kpi-pill">
              <span className="k">Target LUFS</span>
              <span className="v mono">{currentProject.target_lufs.toFixed(1)}</span>
            </div>
            {activeJobs.length > 0 && (
              <div className="kpi-pill">
                <span className="k">Active Queue</span>
                <span className="v mono">{activeJobs.length} running</span>
              </div>
            )}
          </>
        ) : (
          <div className="kpi-pill">
            <span className="k">Projects</span>
            <span className="v mono">{projects.length}</span>
          </div>
        )}

        <div className="volume-pill" role="group" aria-label="Global audio volume">
          <button
            type="button"
            className="volume-mute-btn"
            onClick={toggleMute}
            aria-label={muted || volumePct === 0 ? 'Unmute global audio' : 'Mute global audio'}
            title={muted || volumePct === 0 ? 'Unmute audio' : 'Mute audio'}
          >
            {muted || volumePct === 0 ? (
              <VolumeX size={15} />
            ) : volumePct < 50 ? (
              <Volume1 size={15} />
            ) : (
              <Volume2 size={15} />
            )}
          </button>
          <input
            type="range"
            min={0}
            max={100}
            step={1}
            value={volumePct}
            onChange={(e) => setVolume(Number(e.target.value) / 100)}
            className="volume-slider"
            aria-label="Global volume"
            title={`Global volume: ${volumePct}%`}
          />
          <span className="volume-pct mono">{volumePct}%</span>
        </div>

        <button
          type="button"
          className="health-pill-btn"
          onClick={onOpenSettings}
          title="Open LLM & Audio Engine Settings"
        >
          <span className={`status-dot ${healthTone}`} />
          <span>{healthLabel}</span>
          <Settings size={14} />
        </button>
      </div>
    </header>
  );
}
