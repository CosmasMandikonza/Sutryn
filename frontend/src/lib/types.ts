/**
 * Shared TypeScript types mirroring the backend Pydantic schemas.
 * Keep in sync with backend/app/schemas.py.
 */

export interface Case {
  id: string;
  title: string;
  procedure_type: string | null;
  description: string | null;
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
  sampling_fps: number;
  max_frames: number;
  frames_extracted: number;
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
  modality: "video_frame" | "audio_track" | "ai_observation" | "transcript_segment";
  source_media_time_ms: number;
  end_media_time_ms: number;
  received_at: string;
  frame_index: number | null;
  artifact_url: string | null;
  width: number | null;
  height: number | null;
  provider: string;
  summary: string;
  metadata_json: string | null;
  created_at: string;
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
