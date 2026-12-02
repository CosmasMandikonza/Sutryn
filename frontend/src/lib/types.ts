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
  analysis_status: "not_indexed" | "queued" | "processing" | "indexed" | "failed" | "not_configured";
  error_message: string | null;
  /** Computed by backend: /media/{case_id}/{stored_filename} */
  stream_url: string;
  created_at: string;
  updated_at: string;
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
