/**
 * Typed API client.
 *
 * All requests go through the Vite dev proxy (/api → localhost:8000/api).
 * In production, set VITE_API_BASE if the backend is on a different origin.
 */

import type {
  Case,
  MediaObservation,
  MemoryIndexStatus,
  MemorySearchMode,
  MemorySearchResponse,
  ProcessingJob,
  UploadResponse,
  VideoAsset,
} from "./types";

const BASE = import.meta.env.VITE_API_BASE ?? "";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE}${path}`, {
    headers: { "Content-Type": "application/json", ...init?.headers },
    ...init,
  });

  if (!res.ok) {
    let detail: { code: string; message: string } = {
      code: "HTTP_ERROR",
      message: `HTTP ${res.status}`,
    };
    try {
      const body = await res.json();
      detail = body.detail ?? detail;
    } catch {
      /* non-JSON error body */
    }
    const err = new Error(detail.message);
    (err as ApiClientError).code = detail.code;
    (err as ApiClientError).status = res.status;
    throw err;
  }

  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

export interface ApiClientError extends Error {
  code: string;
  status: number;
}

// ---------------------------------------------------------------------------
// Cases
// ---------------------------------------------------------------------------

export const casesApi = {
  list: (classification?: "standard" | "example" | "development_fixture"): Promise<Case[]> =>
    request(`/api/cases${classification ? `?classification=${classification}` : ""}`),

  get: (id: string): Promise<Case> => request(`/api/cases/${id}`),

  create: (data: { title: string; procedure_type?: string; description?: string }): Promise<Case> =>
    request("/api/cases", {
      method: "POST",
      body: JSON.stringify(data),
    }),

  update: (id: string, data: Partial<{ title: string; procedure_type: string; description: string }>): Promise<Case> =>
    request(`/api/cases/${id}`, {
      method: "PATCH",
      body: JSON.stringify(data),
    }),

  delete: (id: string): Promise<void> =>
    request(`/api/cases/${id}`, { method: "DELETE", headers: {} }),
};

// ---------------------------------------------------------------------------
// Assets
// ---------------------------------------------------------------------------

export const assetsApi = {
  list: (caseId: string): Promise<VideoAsset[]> => request(`/api/cases/${caseId}/assets`),

  get: (caseId: string, assetId: string): Promise<VideoAsset> =>
    request(`/api/cases/${caseId}/assets/${assetId}`),

  upload: (
    caseId: string,
    file: File,
    onProgress?: (pct: number) => void,
  ): Promise<UploadResponse> => {
    return new Promise((resolve, reject) => {
      const xhr = new XMLHttpRequest();
      const form = new FormData();
      form.append("file", file);

      xhr.open("POST", `${BASE}/api/cases/${caseId}/assets`);

      xhr.upload.onprogress = (e) => {
        if (e.lengthComputable && onProgress) {
          onProgress(Math.round((e.loaded / e.total) * 100));
        }
      };

      xhr.onload = () => {
        if (xhr.status >= 200 && xhr.status < 300) {
          try {
            resolve(JSON.parse(xhr.responseText));
          } catch {
            reject(new Error("Invalid server response"));
          }
        } else {
          let detail: { code: string; message: string } = {
            code: "HTTP_ERROR",
            message: `HTTP ${xhr.status}`,
          };
          try {
            const body = JSON.parse(xhr.responseText);
            detail = body.detail ?? detail;
          } catch {
            /* non-JSON */
          }
          const err = new Error(detail.message) as ApiClientError;
          err.code = detail.code;
          err.status = xhr.status;
          reject(err);
        }
      };

      xhr.onerror = () => reject(new Error("Network error during upload"));
      xhr.onabort = () => reject(new Error("Upload cancelled"));

      xhr.send(form);
    });
  },

  updateProvenance: (
    caseId: string,
    assetId: string,
    payload: {
      source_attribution?: string | null;
      source_license?: string | null;
      source_url?: string | null;
      source_notes?: string | null;
      license_review_status?: "verified" | "pending_review" | "synthetic_internal" | "unknown" | null;
    },
  ): Promise<VideoAsset> =>
    request(`/api/cases/${caseId}/assets/${assetId}/provenance`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),

  delete: (caseId: string, assetId: string): Promise<void> =>
    request(`/api/cases/${caseId}/assets/${assetId}`, { method: "DELETE", headers: {} }),
};

// ---------------------------------------------------------------------------
// Multimodal Processing & Observations (Issue #6)
// ---------------------------------------------------------------------------

export const processingApi = {
  start: (
    caseId: string,
    assetId: string,
    options?: {
      mode?: "frames" | "temporal";
      sampling_fps?: number;
      max_frames?: number;
      force_reprocess?: boolean;
      profile_id?: string;
      window_seconds?: number;
      overlap_seconds?: number;
      window_sample_fps?: number;
    },
  ): Promise<ProcessingJob> =>
    request(`/api/cases/${caseId}/assets/${assetId}/process`, {
      method: "POST",
      body: JSON.stringify(options ?? {}),
    }),

  listJobs: (caseId: string, assetId: string): Promise<ProcessingJob[]> =>
    request(`/api/cases/${caseId}/assets/${assetId}/jobs`),

  getJob: (caseId: string, jobId: string): Promise<ProcessingJob> =>
    request(`/api/cases/${caseId}/jobs/${jobId}`),

  listObservations: (
    caseId: string,
    assetId: string,
    modality?: MediaObservation["modality"],
  ): Promise<MediaObservation[]> => {
    const q = modality ? `?modality=${encodeURIComponent(modality)}` : "";
    return request(`/api/cases/${caseId}/assets/${assetId}/observations${q}`);
  },
};

// ---------------------------------------------------------------------------
// Case-Scoped Memory Engine (Issue #7)
// ---------------------------------------------------------------------------

export const memoryApi = {
  status: (caseId: string, provider?: "local" | "videodb"): Promise<MemoryIndexStatus> => {
    const q = provider ? `?provider=${encodeURIComponent(provider)}` : "";
    return request(`/api/cases/${caseId}/memory/status${q}`);
  },

  index: (caseId: string, options?: { asset_id?: string; provider?: "local" | "videodb" }): Promise<MemoryIndexStatus> =>
    request(`/api/cases/${caseId}/memory/index`, {
      method: "POST",
      body: JSON.stringify(options ?? {}),
    }),

  search: (
    caseId: string,
    payload: { query: string; mode?: MemorySearchMode; limit?: number; provider?: "local" | "videodb" },
  ): Promise<MemorySearchResponse> =>
    request(`/api/cases/${caseId}/memory/search`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
};
