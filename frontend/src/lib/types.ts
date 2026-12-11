/**
 * Shared TypeScript types mirroring the backend Pydantic schemas.
 * Keep in sync with backend/app/schemas.py.
 */

export interface Case {
  id: string;
  title: string;
  procedure_type: string | null;
  description: string | null;
  asset_count: number;
  total_duration_seconds: number | null;
  poster_url: string | null;
  media_status: "validated" | "failed" | "empty";
  analysis_status: "indexed" | "preprocessed_no_ai" | "processing" | "not_indexed";
  indexed_event_count: number;
  /** standard | example | development_fixture (null reads as standard) */
  case_class?: string | null;
  created_at: string;
  updated_at: string;
}

export interface VideoAsset {
  id: string;
  case_id: string;
  original_filename: string;
  mime_type: string;
  size_bytes: number;
  duration_seconds: number | null;
  status: "queued" | "processing" | "ready" | "failed";
  /** Explicit media-file validation state (distinct from AI indexing). */
  media_status: "queued" | "validating" | "validated" | "failed";
  /** Explicit AI / VideoDB indexing state (populated in Issues #6/#7). */
  analysis_status:
    | "not_indexed"
    | "queued"
    | "processing"
    | "preprocessed_no_ai"
    | "indexed"
    | "failed"
    | "unsupported"
    | "not_configured";
  error_message: string | null;
  /** Explicit recording provenance & licensing metadata (persisted in DB, never inferred from filename). */
  source_attribution: string | null;
  source_license: string | null;
  source_url: string | null;
  source_notes: string | null;
  license_review_status: "verified" | "pending_review" | "synthetic_internal" | "unknown" | null;
  /** Computed by backend: /media/{case_id}/{stored_filename} */
  stream_url: string;
  created_at: string;
  updated_at: string;
}

export interface ProcessingJob {
  id: string;
  case_id: string;
  asset_id: string;
  status: "queued" | "running" | "completed" | "partial" | "failed" | "unsupported";
  current_step: string;
  progress_percent: number;
  mode: "frames" | "temporal";
  sampling_fps: number;
  max_frames: number;
  frames_extracted: number;
  profile_id: string | null;
  profile_version: string | null;
  windows_total: number;
  windows_completed: number;
  windows_empty: number;
  windows_failed: number;
  coverage_status: string;
  coverage_note: string | null;
  source_sha256: string | null;
  prompt_version: string | null;
  processing_version: string | null;
  has_audio: boolean | null;
  audio_extracted: boolean;
  audio_url: string | null;
  audio_duration_seconds: number | null;
  transcript_status: "no_audio" | "audio_extracted_no_stt_provider" | "transcribed" | "failed" | "not_available";
  ai_provider: string | null;
  ai_inference_status: "not_configured" | "unavailable" | "completed" | "failed" | "skipped";
  ai_inference_message: string | null;
  error_message: string | null;
  attempt_count: number;
  created_at: string;
  started_at: string | null;
  completed_at: string | null;
  updated_at: string;
}

export interface MediaObservation {
  id: string;
  case_id: string;
  asset_id: string;
  job_id: string;
  modality: "video_frame" | "scene_event" | "audio_track" | "ai_observation" | "transcript_segment";
  source_media_time_ms: number;
  end_media_time_ms: number;
  received_at: string;
  frame_index: number | null;
  artifact_url: string | null;
  width: number | null;
  height: number | null;
  provider: string;
  /** live_model | deterministic | human | qa_fixture (backend app.evidence) */
  evidence_kind?: string | null;
  summary: string;
  metadata_json: string | null;
  created_at: string;
}

export type MemorySearchMode = "multimodal" | "visual" | "spoken";

export interface MemoryCitation {
  case_id: string;
  source_asset_id: string;
  start_ms: number;
  end_ms: number;
  excerpt_text: string;
  modality: "spoken" | "visual" | "multimodal";
  extraction_source: string;
  provider: string;
  model_metadata: string;
  model_generated: boolean;
  /** live_model | deterministic | human | qa_fixture (backend app.evidence) */
  evidence_kind?: string | null;
  uncertainty_note: string | null;
  artifact_url: string | null;
  recording_filename: string | null;
  relevance_score: number | null;
  relevance_is_not_truth: boolean;
}

export interface MemorySearchResponse {
  case_id: string;
  query: string;
  mode: MemorySearchMode;
  status:
    | "ok"
    | "no_evidence_found"
    | "not_indexed"
    | "indexing_in_progress"
    | "not_configured"
    | "provider_unavailable";
  provider: string;
  hits: MemoryCitation[];
  message: string;
}

export interface MemoryIndexStatus {
  case_id: string;
  state:
    | "not_configured"
    | "not_indexed"
    | "indexing_in_progress"
    | "indexed"
    | "partial"
    | "provider_unavailable"
    | "failed";
  provider: string;
  enabled_modalities: string[];
  indexed_asset_ids: string[];
  indexed_document_count: number;
  ai_observations_count: number;
  qa_fixture_count?: number;
  unverified_count?: number;
  deterministic_events_count: number;
  videodb_configured: boolean;
  gemini_configured: boolean;
  message: string;
}

// ---------------------------------------------------------------------------
// Anatomy Reference (Issue #9, Workstream B)
// ---------------------------------------------------------------------------

export interface AnatomyStructureAsset {
  /** Official BodyParts3D FMAID — also used as the mesh name in the GLB. */
  structure_id: string;
  display_label: string;
  glb_url: string;
  educational_description?: string;
  source_fma_id: string;
  source_files: string[];
  /** SHA-256 of the converted GLB (null until the converted asset is committed). */
  sha256: string | null;
  mesh_count: number;
}

export interface AnatomyAssetManifest {
  manifest_version: string;
  profile_id: string;
  profile_label: string;
  source: {
    name: string;
    provider: string;
    license: string;
    license_url: string;
    source_url: string;
    attribution_required: boolean;
    official_attribution: string;
    license_review_note: string;
    conversion: string;
  };
  /** Which procedure profiles this reference set may be shown with (null = never auto-shown). */
  profiles: Record<string, { note: string } | null>;
  assets: AnatomyStructureAsset[];
}

export interface AnatomyAssetManifestValidation {
  valid: boolean;
  errors: string[];
}

export interface UploadResponse {
  asset: VideoAsset;
  stream_url: string;
}

export interface ApiError {
  code: string;
  message: string;
  field?: string;
}

export interface UploadProgress {
  loaded: number;
  total: number;
  percent: number;
}
