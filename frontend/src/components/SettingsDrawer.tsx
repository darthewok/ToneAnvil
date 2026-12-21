import { useCallback, useEffect, useState } from 'react';
import {
  CheckCircle2,
  Cpu,
  Play,
  RefreshCw,
  Save,
  Search,
  Sliders,
  Square,
  X,
  XCircle,
  Zap,
} from 'lucide-react';
import { api } from '../api/client';
import type {
  AppSettings,
  DetectedLlmModel,
  EnginesHealth,
  LlmProvider,
  TangoFluxDevice,
  TestLlmResult,
} from '../api/types';

interface SettingsDrawerProps {
  open: boolean;
  onClose: () => void;
  engines: EnginesHealth | null;
  onRefreshHealth: () => Promise<void>;
  onSettingsChanged?: (settings: AppSettings) => void;
}

const PROVIDER_DEFAULTS: Record<LlmProvider, { baseUrl: string; model: string; needsKey: boolean }> = {
  ollama: { baseUrl: 'http://localhost:11434/v1', model: 'llama3.1:8b', needsKey: false },
  lmstudio: { baseUrl: 'http://localhost:1234/v1', model: 'local-model', needsKey: false },
  gemini: { baseUrl: '', model: 'gemini-2.5-flash', needsKey: true },
  openai: { baseUrl: 'https://api.openai.com/v1', model: 'gpt-4o-mini', needsKey: true },
  anthropic: { baseUrl: '', model: 'claude-3-5-sonnet-latest', needsKey: true },
  none: { baseUrl: '', model: '', needsKey: false },
};

const CUSTOM_MODEL_VALUE = '__custom__';

function isLocalProvider(p: LlmProvider): boolean {
  return p === 'ollama' || p === 'lmstudio';
}

function formatModelSize(sizeBytes?: number | null): string {
  if (!sizeBytes || sizeBytes <= 0) return '';
  const gb = sizeBytes / (1024 * 1024 * 1024);
  if (gb >= 1) return ` · ${gb.toFixed(1)} GB`;
  const mb = sizeBytes / (1024 * 1024);
  return ` · ${mb.toFixed(0)} MB`;
}

export function SettingsDrawer({
  open,
  onClose,
  engines,
  onRefreshHealth,
  onSettingsChanged,
}: SettingsDrawerProps) {
  const [settings, setSettings] = useState<AppSettings | null>(null);
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [testing, setTesting] = useState(false);
  const [aceBusy, setAceBusy] = useState(false);
  const [refreshing, setRefreshing] = useState(false);

  const [provider, setProvider] = useState<LlmProvider>('none');
  const [baseUrl, setBaseUrl] = useState('');
  const [model, setModel] = useState('');
  const [apiKeyInput, setApiKeyInput] = useState('');
  const [tfDevice, setTfDevice] = useState<TangoFluxDevice>('auto');
  const [defaultLufs, setDefaultLufs] = useState(-16.0);
  const [defaultExportDir, setDefaultExportDir] = useState('');
  const [aceBaseUrl, setAceBaseUrl] = useState('http://127.0.0.1:23765');

  // Local LLM auto-detect & VRAM unload state
  const [detectedModels, setDetectedModels] = useState<DetectedLlmModel[]>([]);
  const [loadedModels, setLoadedModels] = useState<string[]>([]);
  const [detectingModels, setDetectingModels] = useState(false);
  const [detectError, setDetectError] = useState<string | null>(null);
  const [useCustomModel, setUseCustomModel] = useState(false);
  const [unloadingLlm, setUnloadingLlm] = useState(false);
  const [unloadMsg, setUnloadMsg] = useState<string | null>(null);

  const [saveMsg, setSaveMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [testResult, setTestResult] = useState<TestLlmResult | null>(null);

  const runModelDetect = useCallback(
    async (targetProvider: LlmProvider, targetBaseUrl: string, currentModel: string) => {
      if (!isLocalProvider(targetProvider)) return;
      setDetectingModels(true);
      setDetectError(null);
      try {
        const res = await api.listLlmModels({
          provider: targetProvider,
          base_url: targetBaseUrl.trim() || PROVIDER_DEFAULTS[targetProvider].baseUrl,
        });
        if (!res.ok) {
          setDetectedModels([]);
          setLoadedModels([]);
          setDetectError(res.error || 'Unable to detect local models.');
          return;
        }
        setDetectedModels(res.models);
        setLoadedModels(res.loaded_models || []);
        if (res.models.length > 0) {
          const exactMatch = res.models.find((m) => m.id === currentModel);
          if (exactMatch) {
            setUseCustomModel(false);
          } else if (
            !currentModel ||
            currentModel === PROVIDER_DEFAULTS[targetProvider].model
          ) {
            const preferred = res.models.find((m) => m.loaded) || res.models[0];
            setModel(preferred.id);
            setUseCustomModel(false);
          } else {
            setUseCustomModel(true);
          }
        }
      } catch (err) {
        setDetectedModels([]);
        setLoadedModels([]);
        setDetectError(err instanceof Error ? err.message : 'Failed to query local models');
      } finally {
        setDetectingModels(false);
      }
    },
    []
  );

  useEffect(() => {
    if (!open) return;
    setLoading(true);
    setErrorMsg(null);
    setSaveMsg(null);
    setTestResult(null);
    setDetectError(null);
    setUnloadMsg(null);
    api
      .getSettings()
      .then((s) => {
        setSettings(s);
        setProvider(s.llm_provider);
        setBaseUrl(s.llm_base_url || '');
        setModel(s.llm_model || '');
        setApiKeyInput('');
        setTfDevice(s.tangoflux_device);
        setDefaultLufs(s.default_target_lufs);
        setDefaultExportDir(s.default_export_dir || '');
        setAceBaseUrl(s.ace_base_url || 'http://127.0.0.1:23765');
        if (isLocalProvider(s.llm_provider)) {
          runModelDetect(s.llm_provider, s.llm_base_url || '', s.llm_model || '').catch(() => {});
        } else {
          setDetectedModels([]);
          setLoadedModels([]);
          setUseCustomModel(false);
        }
      })
      .catch((err) => setErrorMsg(err instanceof Error ? err.message : 'Failed to load settings'))
      .finally(() => setLoading(false));
  }, [open, runModelDetect]);

  useEffect(() => {
    if (!open) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [open, onClose]);

  if (!open) return null;

  const handleProviderChange = (next: LlmProvider) => {
    setProvider(next);
    const d = PROVIDER_DEFAULTS[next];
    setBaseUrl(d.baseUrl);
    setModel(d.model);
    setTestResult(null);
    setDetectError(null);
    setUnloadMsg(null);
    setDetectedModels([]);
    setLoadedModels([]);
    setUseCustomModel(false);
    if (isLocalProvider(next)) {
      runModelDetect(next, d.baseUrl, d.model).catch(() => {});
    }
  };

  const handleSave = async () => {
    setSaving(true);
    setErrorMsg(null);
    setSaveMsg(null);
    try {
      const payload: Record<string, unknown> = {
        llm_provider: provider,
        llm_base_url: baseUrl.trim(),
        llm_model: model.trim(),
        tangoflux_device: tfDevice,
        default_target_lufs: Number(defaultLufs),
        default_export_dir: defaultExportDir.trim(),
        ace_base_url: aceBaseUrl.trim(),
      };
      if (apiKeyInput.trim()) {
        payload.llm_api_key = apiKeyInput.trim();
      }
      const updated = await api.updateSettings(payload);
      setSettings(updated);
      setApiKeyInput('');
      setSaveMsg('Settings saved.');
      onSettingsChanged?.(updated);
      await onRefreshHealth();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Failed to save settings');
    } finally {
      setSaving(false);
    }
  };

  const handleTestLlm = async () => {
    setTesting(true);
    setTestResult(null);
    setErrorMsg(null);
    setUnloadMsg(null);
    try {
      await handleSave();
      const res = await api.testLlm();
      setTestResult(res);
      if (res.ok && isLocalProvider(provider)) {
        runModelDetect(provider, baseUrl, model).catch(() => {});
      }
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'LLM test failed');
    } finally {
      setTesting(false);
    }
  };

  const handleUnloadLlm = async () => {
    if (!isLocalProvider(provider)) return;
    setUnloadingLlm(true);
    setErrorMsg(null);
    setUnloadMsg(null);
    try {
      const res = await api.unloadLlm({
        provider,
        base_url: baseUrl.trim() || PROVIDER_DEFAULTS[provider].baseUrl,
        model: loadedModels.length > 0 ? undefined : model.trim() || undefined,
      });
      if (res.ok) {
        setUnloadMsg(res.message || 'VRAM freed.');
        await runModelDetect(provider, baseUrl, model);
      } else {
        setErrorMsg(res.error || res.message || 'Failed to unload local model');
      }
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Failed to unload local LLM');
    } finally {
      setUnloadingLlm(false);
    }
  };

  const handleRefresh = async () => {
    setRefreshing(true);
    try {
      await onRefreshHealth();
    } finally {
      setRefreshing(false);
    }
  };

  const handleAceControl = async (action: 'start' | 'stop') => {
    setAceBusy(true);
    setErrorMsg(null);
    try {
      if (action === 'start') {
        const r = await api.startAce();
        setSaveMsg(r.message || 'ACE Flash start requested.');
      } else {
        const r = await api.stopAce();
        setSaveMsg(r.message || 'ACE Flash stop requested.');
      }
      await onRefreshHealth();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : `Failed to ${action} ACE Flash`);
    } finally {
      setAceBusy(false);
    }
  };

  const needsKey = PROVIDER_DEFAULTS[provider].needsKey;
  const localProvider = isLocalProvider(provider);
  const canUnloadLocal =
    localProvider && (loadedModels.length > 0 || Boolean(testResult?.ok) || Boolean(model.trim()));

  return (
    <div
      className="drawer-backdrop"
      role="dialog"
      aria-modal="true"
      aria-label="Settings and Engine Health"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div className="drawer-panel">
        <div className="modal-header">
          <h3>
            <Sliders size={16} />
            Settings &amp; Engine Health
          </h3>
          <button type="button" className="modal-close" onClick={onClose} aria-label="Close settings">
            <X size={16} />
          </button>
        </div>

        <div className="drawer-body">
          {loading && <div className="muted">Loading settings…</div>}

          {errorMsg && (
            <div className="banner banner-block">
              <span>{errorMsg}</span>
            </div>
          )}
          {saveMsg && (
            <div className="banner banner-ok">
              <span>{saveMsg}</span>
            </div>
          )}

          {/* Local Audio Engines Card */}
          <div className="card">
            <h2>
              <span>Local Audio Engines</span>
              <button
                type="button"
                className="btn btn-xs"
                onClick={handleRefresh}
                disabled={refreshing}
              >
                <RefreshCw size={12} />
                {refreshing ? 'Checking…' : 'Refresh'}
              </button>
            </h2>

            <div className="stack">
              {/* ACE Music V1 Flash */}
              <div
                className="card"
                style={{
                  padding: '10px 12px',
                  background: !engines
                    ? 'var(--paper)'
                    : engines.ace_flash.available
                    ? 'var(--ok-bg)'
                    : 'var(--warn-bg)',
                  borderColor: !engines
                    ? 'var(--border)'
                    : engines.ace_flash.available
                    ? 'var(--ok-border)'
                    : 'var(--warn-border)',
                }}
              >
                <div className="row-between">
                  <div>
                    <strong>ACE Music V1 Flash</strong>
                    <div className="small muted mono">
                      {engines?.ace_flash?.url || aceBaseUrl}
                    </div>
                  </div>
                  <span
                    className={`badge ${
                      !engines
                        ? 'badge-muted'
                        : engines.ace_flash.available
                        ? 'badge-ok'
                        : 'badge-warn'
                    }`}
                  >
                    {!engines
                      ? 'Checking…'
                      : engines.ace_flash.available
                      ? 'Online'
                      : 'Offline'}
                  </span>
                </div>
                <div className="small muted" style={{ marginTop: 4 }}>
                  {!engines ? (
                    'Checking ACE Music V1 Flash status…'
                  ) : engines.ace_flash.available ? (
                    <>
                      Backend: <span className="mono">{engines.ace_flash.backend || 'active'}</span>
                      {engines.ace_flash.model ? ` · Model: ${engines.ace_flash.model}` : ''}
                      {engines.ace_flash.vram_gb ? ` · ${engines.ace_flash.vram_gb} GB VRAM` : ''}
                    </>
                  ) : (
                    engines.ace_flash.error || 'Service not responding on port 23765.'
                  )}
                </div>
                <div className="row-gap" style={{ marginTop: 8 }}>
                  <button
                    type="button"
                    className="btn btn-xs btn-primary"
                    onClick={() => handleAceControl('start')}
                    disabled={aceBusy || !engines || engines.ace_flash.available}
                  >
                    <Play size={11} /> Start ACE Flash
                  </button>
                  <button
                    type="button"
                    className="btn btn-xs btn-danger"
                    onClick={() => handleAceControl('stop')}
                    disabled={aceBusy || !engines?.ace_flash?.available}
                  >
                    <Square size={11} /> Stop &amp; Free VRAM
                  </button>
                </div>
              </div>

              {/* TangoFlux */}
              <div
                className="card"
                style={{
                  padding: '10px 12px',
                  background: !engines
                    ? 'var(--paper)'
                    : engines.tangoflux.available
                    ? 'var(--out-bg)'
                    : 'var(--warn-bg)',
                  borderColor: !engines
                    ? 'var(--border)'
                    : engines.tangoflux.available
                    ? 'var(--out-border)'
                    : 'var(--warn-border)',
                }}
              >
                <div className="row-between">
                  <div>
                    <strong>TangoFlux (Local SFX)</strong>
                    <div className="small muted mono">
                      {engines?.tangoflux?.model_id || 'declare-lab/TangoFlux'}
                    </div>
                  </div>
                  <span
                    className={`badge ${
                      !engines
                        ? 'badge-muted'
                        : engines.tangoflux.available
                        ? 'badge-ok'
                        : 'badge-warn'
                    }`}
                  >
                    {!engines
                      ? 'Checking…'
                      : engines.tangoflux.available
                      ? engines.tangoflux.loaded
                        ? 'Loaded'
                        : 'Ready (Lazy)'
                      : 'Unavailable'}
                  </span>
                </div>
                <div className="small muted" style={{ marginTop: 4 }}>
                  {!engines
                    ? 'Checking TangoFlux worker status…'
                    : engines.tangoflux.available
                    ? `Device: ${engines.tangoflux.resolved_device || tfDevice}`
                    : engines.tangoflux.error || 'TangoFlux worker not installed.'}
                </div>

                <div className="field" style={{ marginTop: 8 }}>
                  <label htmlFor="tf-device-select">
                    <span>
                      <Cpu size={11} style={{ verticalAlign: 'middle', marginRight: 4 }} />
                      TangoFlux Execution Device
                    </span>
                  </label>
                  <select
                    id="tf-device-select"
                    value={tfDevice}
                    onChange={(e) => setTfDevice(e.target.value as TangoFluxDevice)}
                  >
                    <option value="auto">Auto (GPU if available, else CPU)</option>
                    <option value="cuda">GPU (CUDA / ROCm)</option>
                    <option value="cpu">CPU Fallback (Saves VRAM)</option>
                  </select>
                </div>
              </div>

              {/* FFmpeg */}
              <div
                className="card"
                style={{
                  padding: '10px 12px',
                  background: !engines
                    ? 'var(--paper)'
                    : engines.ffmpeg.available
                    ? 'var(--surface)'
                    : 'var(--block-bg)',
                  borderColor: !engines
                    ? 'var(--border)'
                    : engines.ffmpeg.available
                    ? 'var(--border)'
                    : 'var(--block-border)',
                }}
              >
                <div className="row-between">
                  <strong>FFmpeg DSP (Looping &amp; Loudnorm)</strong>
                  <span
                    className={`badge ${
                      !engines
                        ? 'badge-muted'
                        : engines.ffmpeg.available
                        ? 'badge-ok'
                        : 'badge-block'
                    }`}
                  >
                    {!engines
                      ? 'Checking…'
                      : engines.ffmpeg.available
                      ? 'Available'
                      : 'Missing'}
                  </span>
                </div>
                <div className="small muted mono" style={{ marginTop: 4 }}>
                  {!engines
                    ? 'Checking FFmpeg binary…'
                    : engines.ffmpeg.available
                    ? engines.ffmpeg.version || engines.ffmpeg.ffmpeg_path || 'Found on PATH'
                    : engines.ffmpeg.error || 'FFmpeg is required for crossfade looping and LUFS mastering.'}
                </div>
              </div>
            </div>
          </div>

          {/* Unified LLM Provider Config */}
          <div className="card">
            <h2>
              <span>AI / LLM Provider (GDD &amp; ABC Adaptation)</span>
              {localProvider && loadedModels.length > 0 && (
                <span className="badge badge-warn mono">
                  {loadedModels.length} in VRAM
                </span>
              )}
            </h2>
            <p className="small muted" style={{ marginTop: 0 }}>
              Optional BYOK or Local LLM for rich GDD extraction and musical ABC score adaptation.
              ToneAnvil also includes an offline heuristic parser when set to None.
            </p>

            <div className="stack">
              <div className="field">
                <label htmlFor="llm-provider">Provider</label>
                <select
                  id="llm-provider"
                  value={provider}
                  onChange={(e) => handleProviderChange(e.target.value as LlmProvider)}
                >
                  <option value="none">None (Offline Heuristic Fallback)</option>
                  <option value="ollama">Ollama (Local OpenAI-compatible)</option>
                  <option value="lmstudio">LM Studio (Local OpenAI-compatible)</option>
                  <option value="gemini">Google Gemini (BYOK)</option>
                  <option value="openai">OpenAI (BYOK)</option>
                  <option value="anthropic">Anthropic Claude (BYOK)</option>
                </select>
              </div>

              {provider !== 'none' && (
                <>
                  {(provider === 'ollama' || provider === 'lmstudio' || provider === 'openai') && (
                    <div className="field">
                      <label htmlFor="llm-baseurl">Base URL</label>
                      <input
                        id="llm-baseurl"
                        type="text"
                        value={baseUrl}
                        onChange={(e) => setBaseUrl(e.target.value)}
                        placeholder="http://localhost:11434/v1"
                      />
                    </div>
                  )}

                  {localProvider ? (
                    <div className="field">
                      <label htmlFor="llm-model-select">
                        <span>Model Name</span>
                        <button
                          type="button"
                          className="btn btn-xs"
                          onClick={() => runModelDetect(provider, baseUrl, model)}
                          disabled={detectingModels}
                        >
                          <Search size={11} />
                          {detectingModels ? 'Detecting…' : 'Auto-Detect Models'}
                        </button>
                      </label>

                      {detectedModels.length > 0 ? (
                        <select
                          id="llm-model-select"
                          value={
                            useCustomModel || !detectedModels.some((m) => m.id === model)
                              ? CUSTOM_MODEL_VALUE
                              : model
                          }
                          onChange={(e) => {
                            if (e.target.value === CUSTOM_MODEL_VALUE) {
                              setUseCustomModel(true);
                            } else {
                              setUseCustomModel(false);
                              setModel(e.target.value);
                            }
                          }}
                        >
                          {detectedModels.map((m) => (
                            <option key={m.id} value={m.id}>
                              {m.name || m.id}
                              {formatModelSize(m.size_bytes)}
                              {m.loaded ? ' (Loaded in VRAM)' : ''}
                            </option>
                          ))}
                          <option value={CUSTOM_MODEL_VALUE}>Custom model name…</option>
                        </select>
                      ) : null}

                      {(detectedModels.length === 0 ||
                        useCustomModel ||
                        !detectedModels.some((m) => m.id === model)) && (
                        <input
                          id="llm-model"
                          type="text"
                          value={model}
                          onChange={(e) => setModel(e.target.value)}
                          placeholder={PROVIDER_DEFAULTS[provider].model}
                          aria-label="Custom model name"
                          style={{ marginTop: detectedModels.length > 0 ? 4 : 0 }}
                        />
                      )}

                      {detectError && (
                        <div className="small muted" style={{ color: 'var(--warn)', marginTop: 2 }}>
                          {detectError} — you can still type a model name manually.
                        </div>
                      )}
                    </div>
                  ) : (
                    <div className="field">
                      <label htmlFor="llm-model">Model Name</label>
                      <input
                        id="llm-model"
                        type="text"
                        value={model}
                        onChange={(e) => setModel(e.target.value)}
                        placeholder={PROVIDER_DEFAULTS[provider].model}
                      />
                    </div>
                  )}

                  {needsKey && (
                    <div className="field">
                      <label htmlFor="llm-key">
                        <span>API Key</span>
                        {settings?.llm_api_key_set && (
                          <span className="badge badge-ok mono">
                            Saved: {settings.llm_api_key_masked}
                          </span>
                        )}
                      </label>
                      <input
                        id="llm-key"
                        type="password"
                        value={apiKeyInput}
                        onChange={(e) => setApiKeyInput(e.target.value)}
                        placeholder={
                          settings?.llm_api_key_set
                            ? 'Leave blank to keep existing key'
                            : 'Paste provider API key…'
                        }
                      />
                    </div>
                  )}

                  <div className="row-gap">
                    <button
                      type="button"
                      className="btn btn-sm"
                      onClick={handleTestLlm}
                      disabled={testing || saving}
                    >
                      <Zap size={13} />
                      {testing ? 'Testing Connection…' : 'Save & Test Connection'}
                    </button>

                    {localProvider && (
                      <button
                        type="button"
                        className="btn btn-sm btn-danger"
                        onClick={handleUnloadLlm}
                        disabled={unloadingLlm || !canUnloadLocal}
                        title="Unload local LLM from GPU memory to free VRAM for ACE Flash / TangoFlux"
                      >
                        <Square size={11} />
                        {unloadingLlm ? 'Unloading…' : 'Stop & Free VRAM'}
                      </button>
                    )}
                  </div>

                  {unloadMsg && (
                    <div className="banner banner-ok" style={{ fontSize: 12 }}>
                      <span>{unloadMsg}</span>
                    </div>
                  )}

                  {testResult && (
                    <div
                      className={`banner ${testResult.ok ? 'banner-ok' : 'banner-block'}`}
                      style={{ fontSize: 12 }}
                    >
                      <div className="row-gap">
                        {testResult.ok ? <CheckCircle2 size={15} /> : <XCircle size={15} />}
                        <div>
                          <strong>
                            {testResult.ok
                              ? `Connected (${testResult.latency_ms} ms)`
                              : 'Connection Failed'}
                          </strong>
                          <div>{testResult.ok ? testResult.reply : testResult.error}</div>
                        </div>
                      </div>
                    </div>
                  )}
                </>
              )}
            </div>
          </div>

          {/* Defaults */}
          <div className="card">
            <h2>Mastering &amp; Export Defaults</h2>
            <div className="stack">
              <div className="grid-2">
                <div className="field">
                  <label htmlFor="default-lufs">Default Target LUFS</label>
                  <input
                    id="default-lufs"
                    type="number"
                    step="0.5"
                    min="-24"
                    max="-6"
                    className="mono"
                    value={defaultLufs}
                    onChange={(e) => setDefaultLufs(Number(e.target.value))}
                  />
                </div>
                <div className="field">
                  <label htmlFor="ace-url">ACE Flash URL</label>
                  <input
                    id="ace-url"
                    type="text"
                    className="mono"
                    value={aceBaseUrl}
                    onChange={(e) => setAceBaseUrl(e.target.value)}
                  />
                </div>
              </div>
              <div className="field">
                <label htmlFor="default-export">Default Local Deliverables Root</label>
                <input
                  id="default-export"
                  type="text"
                  className="mono"
                  value={defaultExportDir}
                  onChange={(e) => setDefaultExportDir(e.target.value)}
                  placeholder="ToneAnvil\exports"
                />
              </div>
            </div>
          </div>
        </div>

        <div className="modal-footer">
          <button type="button" className="btn" onClick={onClose}>
            Close
          </button>
          <button
            type="button"
            className="btn btn-primary"
            onClick={handleSave}
            disabled={saving}
          >
            <Save size={14} />
            {saving ? 'Saving…' : 'Save Settings'}
          </button>
        </div>
      </div>
    </div>
  );
}
