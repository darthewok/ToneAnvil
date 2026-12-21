import type {
  AppHealth,
  AppSettings,
  AppSettingsPatch,
  AssetCategory,
  AudioAsset,
  AudioTake,
  CreateFromGddResponse,
  EnginesHealth,
  Job,
  ListLlmModelsResult,
  LlmProvider,
  ParsedAssetDraft,
  ProjectDetail,
  ProjectSummary,
  PublishResult,
  ReparsePreviewResponse,
  StyleBible,
  TestLlmResult,
  UnloadLlmResult,
} from './types';

export class ApiError extends Error {
  status: number;
  detail: string;

  constructor(status: number, detail: string) {
    super(detail || `HTTP ${status}`);
    this.name = 'ApiError';
    this.status = status;
    this.detail = detail;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, init);
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = await res.json();
      if (typeof body?.detail === 'string') {
        detail = body.detail;
      } else if (Array.isArray(body?.detail)) {
        detail = body.detail.map((d: { msg?: string }) => d.msg || JSON.stringify(d)).join('; ');
      } else if (body?.error) {
        detail = String(body.error);
      } else if (body?.message) {
        detail = String(body.message);
      }
    } catch {
      try {
        const text = await res.text();
        if (text) detail = text.slice(0, 300);
      } catch {
        // ignore
      }
    }
    throw new ApiError(res.status, detail);
  }
  return res.json() as Promise<T>;
}

function jsonInit(method: string, body?: unknown): RequestInit {
  return {
    method,
    headers: { 'Content-Type': 'application/json' },
    body: body !== undefined ? JSON.stringify(body) : undefined,
  };
}

export const api = {
  // Health
  getHealth(): Promise<AppHealth> {
    return request<AppHealth>('/api/health');
  },

  // Projects
  listProjects(q = ''): Promise<ProjectSummary[]> {
    const qs = q.trim() ? `?q=${encodeURIComponent(q.trim())}` : '';
    return request<ProjectSummary[]>(`/api/projects${qs}`);
  },

  createProject(payload: {
    name: string;
    description?: string;
    theme?: string;
    style_bible?: Partial<StyleBible>;
    target_lufs?: number;
    export_dir?: string;
    create_default_manifest?: boolean;
  }): Promise<ProjectDetail> {
    return request<ProjectDetail>('/api/projects', jsonInit('POST', payload));
  },

  createProjectFromGdd(params: {
    file?: File | null;
    text?: string;
    name?: string;
    use_llm?: boolean;
    creative_direction?: string;
  }): Promise<CreateFromGddResponse> {
    const form = new FormData();
    if (params.file) form.append('file', params.file);
    if (params.text) form.append('text', params.text);
    if (params.name) form.append('name', params.name);
    if (params.use_llm !== undefined) form.append('use_llm', String(params.use_llm));
    if (params.creative_direction?.trim()) {
      form.append('creative_direction', params.creative_direction.trim());
    }
    return request<CreateFromGddResponse>('/api/projects/from-gdd', {
      method: 'POST',
      body: form,
    });
  },

  getProject(id: string): Promise<ProjectDetail> {
    return request<ProjectDetail>(`/api/projects/${encodeURIComponent(id)}`);
  },

  updateProject(
    id: string,
    payload: Partial<{
      name: string;
      description: string;
      theme: string;
      target_lufs: number;
      export_dir: string;
      style_bible: StyleBible;
    }>
  ): Promise<ProjectDetail> {
    return request<ProjectDetail>(
      `/api/projects/${encodeURIComponent(id)}`,
      jsonInit('PATCH', payload)
    );
  },

  duplicateProject(id: string): Promise<ProjectDetail> {
    return request<ProjectDetail>(
      `/api/projects/${encodeURIComponent(id)}/duplicate`,
      { method: 'POST' }
    );
  },

  deleteProject(id: string): Promise<{ deleted: boolean; id: string }> {
    return request<{ deleted: boolean; id: string }>(
      `/api/projects/${encodeURIComponent(id)}`,
      { method: 'DELETE' }
    );
  },

  reparseGddPreview(
    id: string,
    params: {
      file?: File | null;
      text?: string;
      use_llm?: boolean;
      creative_direction?: string;
    }
  ): Promise<ReparsePreviewResponse> {
    const form = new FormData();
    if (params.file) form.append('file', params.file);
    if (params.text) form.append('text', params.text);
    if (params.use_llm !== undefined) form.append('use_llm', String(params.use_llm));
    if (params.creative_direction?.trim()) {
      form.append('creative_direction', params.creative_direction.trim());
    }
    return request<ReparsePreviewResponse>(
      `/api/projects/${encodeURIComponent(id)}/reparse-gdd/preview`,
      { method: 'POST', body: form }
    );
  },

  reparseGddApply(
    id: string,
    payload: {
      mode: 'merge' | 'replace';
      style_bible: StyleBible;
      parsed_assets: ParsedAssetDraft[];
      gdd_filename?: string | null;
      gdd_raw_text?: string | null;
    }
  ): Promise<ProjectDetail> {
    return request<ProjectDetail>(
      `/api/projects/${encodeURIComponent(id)}/reparse-gdd/apply`,
      jsonInit('POST', payload)
    );
  },

  publishProject(
    id: string,
    payload?: { export_dir?: string; export_aac?: boolean }
  ): Promise<PublishResult> {
    return request<PublishResult>(
      `/api/projects/${encodeURIComponent(id)}/publish`,
      jsonInit('POST', payload ?? {})
    );
  },

  getExportZipUrl(id: string): string {
    return `/api/projects/${encodeURIComponent(id)}/export-zip`;
  },

  openProjectFolder(
    id: string,
    path?: string
  ): Promise<{ opened: boolean; path: string }> {
    return request<{ opened: boolean; path: string }>(
      `/api/projects/${encodeURIComponent(id)}/open-folder`,
      jsonInit('POST', path ? { path } : {})
    );
  },

  // Assets & Foundation & Takes
  listAssets(projectId: string): Promise<AudioAsset[]> {
    return request<AudioAsset[]>(`/api/projects/${encodeURIComponent(projectId)}/assets`);
  },

  createAsset(
    projectId: string,
    payload: Partial<AudioAsset> & { name: string }
  ): Promise<AudioAsset> {
    return request<AudioAsset>(
      `/api/projects/${encodeURIComponent(projectId)}/assets`,
      jsonInit('POST', payload)
    );
  },

  reorderAssets(projectId: string, assetIds: string[]): Promise<AudioAsset[]> {
    return request<AudioAsset[]>(
      `/api/projects/${encodeURIComponent(projectId)}/assets/reorder`,
      jsonInit('POST', { asset_ids: assetIds })
    );
  },

  getAsset(assetId: string): Promise<AudioAsset> {
    return request<AudioAsset>(`/api/assets/${encodeURIComponent(assetId)}`);
  },

  updateAsset(assetId: string, payload: Partial<AudioAsset>): Promise<AudioAsset> {
    return request<AudioAsset>(
      `/api/assets/${encodeURIComponent(assetId)}`,
      jsonInit('PATCH', payload)
    );
  },

  duplicateAsset(assetId: string): Promise<AudioAsset> {
    return request<AudioAsset>(
      `/api/assets/${encodeURIComponent(assetId)}/duplicate`,
      { method: 'POST' }
    );
  },

  deleteAsset(assetId: string): Promise<{ deleted: boolean; id: string }> {
    return request<{ deleted: boolean; id: string }>(
      `/api/assets/${encodeURIComponent(assetId)}`,
      { method: 'DELETE' }
    );
  },

  lockFoundation(
    projectId: string,
    assetId: string,
    takeId: string
  ): Promise<ProjectDetail> {
    return request<ProjectDetail>(
      `/api/projects/${encodeURIComponent(projectId)}/foundation/lock`,
      jsonInit('POST', { asset_id: assetId, take_id: takeId })
    );
  },

  unlockFoundation(projectId: string): Promise<ProjectDetail> {
    return request<ProjectDetail>(
      `/api/projects/${encodeURIComponent(projectId)}/foundation/unlock`,
      { method: 'POST' }
    );
  },

  adaptAbc(
    assetId: string,
    payload?: { instructions?: string; use_llm?: boolean }
  ): Promise<{ asset: AudioAsset; mode: 'llm' | 'heuristic'; notes: string }> {
    return request<{ asset: AudioAsset; mode: 'llm' | 'heuristic'; notes: string }>(
      `/api/assets/${encodeURIComponent(assetId)}/adapt-abc`,
      jsonInit('POST', payload ?? {})
    );
  },

  listTakes(assetId: string): Promise<AudioTake[]> {
    return request<AudioTake[]>(`/api/assets/${encodeURIComponent(assetId)}/takes`);
  },

  selectTake(assetId: string, takeId: string): Promise<AudioAsset> {
    return request<AudioAsset>(
      `/api/assets/${encodeURIComponent(assetId)}/takes/${encodeURIComponent(takeId)}/select`,
      { method: 'POST' }
    );
  },

  deleteTake(assetId: string, takeId: string): Promise<{ deleted: boolean; id: string }> {
    return request<{ deleted: boolean; id: string }>(
      `/api/assets/${encodeURIComponent(assetId)}/takes/${encodeURIComponent(takeId)}`,
      { method: 'DELETE' }
    );
  },

  getTakeAudioUrl(takeId: string, format: 'mp3' | 'wav' | 'aac' = 'mp3'): string {
    return `/api/takes/${encodeURIComponent(takeId)}/audio?format=${format}`;
  },

  // Jobs
  listJobs(projectId?: string): Promise<Job[]> {
    const qs = projectId ? `?project_id=${encodeURIComponent(projectId)}` : '';
    return request<Job[]>(`/api/jobs${qs}`);
  },

  generateFoundation(
    projectId: string,
    payload?: { asset_id?: string; variations?: number; seed?: number | null }
  ): Promise<Job> {
    return request<Job>(
      `/api/projects/${encodeURIComponent(projectId)}/jobs/foundation`,
      jsonInit('POST', payload ?? { variations: 3 })
    );
  },

  generateAsset(
    assetId: string,
    payload?: { variations?: number; seed?: number | null; adapt_abc_first?: boolean }
  ): Promise<Job> {
    return request<Job>(
      `/api/assets/${encodeURIComponent(assetId)}/jobs/generate`,
      jsonInit('POST', payload ?? { variations: 1 })
    );
  },

  generateBatch(
    projectId: string,
    payload: {
      asset_ids?: string[];
      category?: AssetCategory;
      only_pending?: boolean;
      adapt_abc_first?: boolean;
    }
  ): Promise<Job[]> {
    return request<Job[]>(
      `/api/projects/${encodeURIComponent(projectId)}/jobs/batch`,
      jsonInit('POST', payload)
    );
  },

  cancelAllJobs(
    projectId: string
  ): Promise<{ cancelled_count: number; cancelled_ids: string[]; jobs: Job[] }> {
    return request<{ cancelled_count: number; cancelled_ids: string[]; jobs: Job[] }>(
      `/api/projects/${encodeURIComponent(projectId)}/jobs/cancel-all`,
      { method: 'POST' }
    );
  },

  cancelJob(jobId: string): Promise<Job> {
    return request<Job>(`/api/jobs/${encodeURIComponent(jobId)}/cancel`, {
      method: 'POST',
    });
  },

  // Settings
  getSettings(): Promise<AppSettings> {
    return request<AppSettings>('/api/settings');
  },

  updateSettings(payload: AppSettingsPatch): Promise<AppSettings> {
    return request<AppSettings>('/api/settings', jsonInit('PATCH', payload));
  },

  testLlm(): Promise<TestLlmResult> {
    return request<TestLlmResult>('/api/settings/test-llm', { method: 'POST' });
  },

  listLlmModels(payload?: {
    provider?: LlmProvider;
    base_url?: string;
  }): Promise<ListLlmModelsResult> {
    return request<ListLlmModelsResult>(
      '/api/settings/llm/models',
      jsonInit('POST', payload ?? {})
    );
  },

  unloadLlm(payload?: {
    provider?: LlmProvider;
    base_url?: string;
    model?: string;
  }): Promise<UnloadLlmResult> {
    return request<UnloadLlmResult>(
      '/api/settings/llm/unload',
      jsonInit('POST', payload ?? {})
    );
  },

  getEngines(): Promise<EnginesHealth> {
    return request<EnginesHealth>('/api/settings/engines');
  },

  startAce(): Promise<{ ok: boolean; message: string }> {
    return request<{ ok: boolean; message: string }>('/api/settings/engines/ace/start', {
      method: 'POST',
    });
  },

  stopAce(): Promise<{ ok: boolean; message?: string }> {
    return request<{ ok: boolean; message?: string }>('/api/settings/engines/ace/stop', {
      method: 'POST',
    });
  },
};
