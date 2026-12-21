export type AssetCategory =
  | 'exploration_loop'
  | 'combat_loop'
  | 'fanfare'
  | 'transition'
  | 'sfx';
export type AudioEngine = 'ace_flash' | 'tangoflux';
export type DerivationMode = 'foundation' | 'abc_adapted' | 'independent';
export type AssetStatus = 'pending' | 'generating' | 'ready' | 'failed';
export type JobStatus = 'queued' | 'running' | 'completed' | 'failed' | 'cancelled';
export type LlmProvider = 'ollama' | 'lmstudio' | 'openai' | 'gemini' | 'anthropic' | 'none';
export type TangoFluxDevice = 'auto' | 'cuda' | 'cpu';

export interface InstrumentationLayers {
  melodic: string;
  harmonic: string;
  power: string;
  texture: string;
}

export interface MoodZone {
  game_state: string;
  mood: string;
  key_centre: string;
  tempo: string;
}

export interface MixPriority {
  priority: string;
  element: string;
  target: string;
}

export interface StyleBible {
  game_title: string;
  theme: string;
  art_audio_direction: string;
  instrumentation: InstrumentationLayers;
  dos: string[];
  donts: string[];
  mood_zones: MoodZone[];
  mix_priorities: MixPriority[];
  target_lufs_mobile: number;
  target_lufs_desktop: number;
  implementation_notes: string[];
}

export interface AudioTake {
  id: string;
  asset_id: string;
  take_number: number;
  engine_used: AudioEngine | string;
  seed: number | null;
  prompt_used: string;
  abc_score: string | null;
  wav_path: string | null;
  mp3_path: string | null;
  aac_path: string | null;
  actual_duration_sec: number | null;
  lufs_measured: number | null;
  true_peak_db: number | null;
  is_selected: boolean;
  created_at: string;
}

export interface AudioAsset {
  id: string;
  project_id: string;
  order_index: number;
  slug: string;
  name: string;
  category: AssetCategory;
  engine: AudioEngine;
  derivation_mode: DerivationMode;
  prompt: string;
  lyrics_tags: string;
  abc_score: string | null;
  duration_sec: number;
  bpm: number | null;
  keyscale: string | null;
  timesignature: string | null;
  is_loop: boolean;
  crossfade_sec: number;
  target_lufs: number;
  trigger: string | null;
  implementation_notes: string | null;
  selected_take_id: string | null;
  status: AssetStatus;
  takes: AudioTake[];
  created_at: string;
  updated_at: string;
}

export interface ProjectSummary {
  id: string;
  slug: string;
  name: string;
  description: string;
  theme: string;
  target_lufs: number;
  export_dir: string;
  foundation_asset_id: string | null;
  foundation_take_id: string | null;
  foundation_locked: boolean;
  total_assets: number;
  ready_assets: number;
  created_at: string;
  updated_at: string;
}

export interface ProjectDetail extends ProjectSummary {
  style_bible: StyleBible;
  gdd_filename: string | null;
  gdd_raw_text: string | null;
  assets: AudioAsset[];
}

export interface ParseInfo {
  mode: 'llm' | 'heuristic';
  warnings: string[];
}

export interface CreateFromGddResponse {
  project: ProjectDetail;
  parse_info: ParseInfo;
}

export interface ParsedAssetDraft {
  slug: string;
  name: string;
  category: AssetCategory;
  engine: AudioEngine;
  derivation_mode: DerivationMode;
  prompt: string;
  lyrics_tags?: string;
  abc_score?: string | null;
  duration_sec: number;
  bpm?: number | null;
  keyscale?: string | null;
  timesignature?: string | null;
  is_loop: boolean;
  crossfade_sec?: number;
  target_lufs?: number;
  trigger?: string | null;
  implementation_notes?: string | null;
}

export type ReparseDiffItem = string | { slug?: string; name?: string };

export interface ReparsePreviewResponse {
  style_bible: StyleBible;
  parsed_assets: ParsedAssetDraft[];
  diff: {
    to_add: ReparseDiffItem[];
    to_update: ReparseDiffItem[];
    existing_locked: ReparseDiffItem[];
    to_remove_if_replace: ReparseDiffItem[];
  };
  parse_info: ParseInfo;
}

export interface PublishFileTreeItem {
  path: string;
  category: string;
  size_bytes: number;
}

export interface PublishResult {
  export_dir: string;
  zip_path: string;
  files_written: number;
  manifest_path: string;
  style_bible_path: string;
  asset_count: number;
  skipped_count: number;
  tree: PublishFileTreeItem[];
}

export interface Job {
  id: string;
  project_id: string;
  asset_id: string | null;
  asset_name: string | null;
  job_type: string;
  engine: AudioEngine | string;
  status: JobStatus;
  progress: number;
  message: string;
  created_take_ids: string[];
  error: string | null;
  created_at: string;
  updated_at: string;
}

export interface AceEngineHealth {
  available: boolean;
  url?: string;
  status?: string;
  model?: string | null;
  backend?: string | null;
  vram_gb?: number | null;
  error?: string | null;
}

export interface TangoFluxEngineHealth {
  available: boolean;
  loaded?: boolean;
  device?: string;
  resolved_device?: string;
  model_id?: string;
  error?: string | null;
}

export interface FfmpegEngineHealth {
  available: boolean;
  ffmpeg_path?: string | null;
  ffprobe_path?: string | null;
  version?: string | null;
  error?: string | null;
}

export interface EnginesHealth {
  ace_flash: AceEngineHealth;
  tangoflux: TangoFluxEngineHealth;
  ffmpeg: FfmpegEngineHealth;
}

export interface AppHealth {
  status: string;
  version: string;
  engines: EnginesHealth;
}

export interface AppSettings {
  llm_provider: LlmProvider;
  llm_base_url: string;
  llm_model: string;
  llm_api_key_set: boolean;
  llm_api_key_masked: string;
  tangoflux_device: TangoFluxDevice;
  default_target_lufs: number;
  default_export_dir: string;
  ace_base_url: string;
}

export interface AppSettingsPatch {
  llm_provider?: LlmProvider;
  llm_base_url?: string;
  llm_model?: string;
  llm_api_key?: string;
  tangoflux_device?: TangoFluxDevice;
  default_target_lufs?: number;
  default_export_dir?: string;
  ace_base_url?: string;
}

export interface TestLlmResult {
  ok: boolean;
  provider: string;
  model: string;
  latency_ms: number;
  reply: string | null;
  error: string | null;
}

export interface DetectedLlmModel {
  id: string;
  name: string;
  size_bytes?: number | null;
  loaded?: boolean;
}

export interface ListLlmModelsResult {
  ok: boolean;
  provider: string;
  models: DetectedLlmModel[];
  loaded_models: string[];
  error: string | null;
}

export interface UnloadLlmResult {
  ok: boolean;
  unloaded: string[];
  message: string;
  error: string | null;
}
