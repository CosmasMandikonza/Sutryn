import { useCallback, useEffect, useState } from "react";
import type {
  Case,
  MediaObservation,
  MemoryIndexStatus,
  MemorySearchMode,
  MemorySearchResponse,
  ProcessingJob,
  VideoAsset,
} from "../../lib/types";
import { assetsApi, casesApi, memoryApi, processingApi } from "../../lib/api";

export interface WorkspaceDataState {
  loadState: "loading" | "not_found" | "error" | "ready";
  loadError: string;
  caseData: Case | null;
  assets: VideoAsset[];
  activeAsset: VideoAsset | null;
  setActiveAsset: (asset: VideoAsset) => void;
  latestJob: ProcessingJob | null;
  observations: MediaObservation[];
  frameObservations: MediaObservation[];
  sceneObservations: MediaObservation[];
  aiObservations: MediaObservation[];
  memoryStatus: MemoryIndexStatus | null;
  searchQuery: string;
  setSearchQuery: (q: string) => void;
  searchMode: MemorySearchMode;
  setSearchMode: (m: MemorySearchMode) => void;
  searchResult: MemorySearchResponse | null;
  searching: boolean;
  searchError: string | null;
  runSearch: (overrideQuery?: string, overrideMode?: MemorySearchMode) => Promise<void>;
  processing: boolean;
  triggerProcessing: (options?: {
    forceReprocess?: boolean;
    mode?: "frames" | "temporal";
    profile_id?: string;
    window_seconds?: number;
    overlap_seconds?: number;
    window_sample_fps?: number;
  }) => Promise<void>;
  seekTarget: { timeSeconds: number; seq: number } | null;
  seekToMs: (ms: number) => void;
  selectCitation: (assetId: string, startMs: number) => void;
  selectedCitationKey: string | null;
  setSelectedCitationKey: (k: string | null) => void;
  onAssetUploaded: (asset: VideoAsset) => void;
  onAssetValidationFailed: (asset: VideoAsset) => void;
  reloadCase: () => Promise<void>;
}

export function useWorkspaceData(caseId: string | undefined): WorkspaceDataState {
  const [loadState, setLoadState] = useState<"loading" | "not_found" | "error" | "ready">("loading");
  const [loadError, setLoadError] = useState("");
  const [caseData, setCaseData] = useState<Case | null>(null);
  const [assets, setAssets] = useState<VideoAsset[]>([]);
  const [activeAsset, setActiveAssetState] = useState<VideoAsset | null>(null);

  const [latestJob, setLatestJob] = useState<ProcessingJob | null>(null);
  const [observations, setObservations] = useState<MediaObservation[]>([]);
  const [memoryStatus, setMemoryStatus] = useState<MemoryIndexStatus | null>(null);

  const [searchQuery, setSearchQuery] = useState("");
  const [searchMode, setSearchMode] = useState<MemorySearchMode>("multimodal");
  const [searchResult, setSearchResult] = useState<MemorySearchResponse | null>(null);
  const [searching, setSearching] = useState(false);
  const [searchError, setSearchError] = useState<string | null>(null);
  const [selectedCitationKey, setSelectedCitationKey] = useState<string | null>(null);

  const [processing, setProcessing] = useState(false);
  const [seekTarget, setSeekTarget] = useState<{ timeSeconds: number; seq: number } | null>(null);

  const loadCase = useCallback(async () => {
    if (!caseId) return;
    setLoadState("loading");
    try {
      const [c, a, mem] = await Promise.all([
        casesApi.get(caseId),
        assetsApi.list(caseId),
        memoryApi.status(caseId).catch(() => null),
      ]);
      setCaseData(c);
      setAssets(a);
      setMemoryStatus(mem);
      setActiveAssetState((prev) => (prev ? a.find((x) => x.id === prev.id) ?? a[0] ?? null : a[0] ?? null));
      setLoadState("ready");
    } catch (err: unknown) {
      const e = err as { code?: string; message?: string };
      if (e.code === "NOT_FOUND") {
        setLoadState("not_found");
      } else {
        setLoadError(e.message ?? "Failed to load case");
        setLoadState("error");
      }
    }
  }, [caseId]);

  useEffect(() => {
    loadCase();
  }, [loadCase]);

  const loadAssetDetails = useCallback(
    async (assetId: string) => {
      if (!caseId) return;
      try {
        const [jobs, obs, mem] = await Promise.all([
          processingApi.listJobs(caseId, assetId),
          processingApi.listObservations(caseId, assetId),
          memoryApi.status(caseId).catch(() => null),
        ]);
        setLatestJob(jobs[0] ?? null);
        setObservations(obs);
        if (mem) setMemoryStatus(mem);
      } catch {
        /* keep current observations on transient failure */
      }
    },
    [caseId],
  );

  useEffect(() => {
    if (!activeAsset) {
      setLatestJob(null);
      setObservations([]);
      return;
    }
    loadAssetDetails(activeAsset.id);
  }, [activeAsset?.id, loadAssetDetails]); // eslint-disable-line react-hooks/exhaustive-deps

  // Poll running/queued job
  useEffect(() => {
    if (!caseId || !activeAsset || !latestJob) return;
    if (latestJob.status !== "queued" && latestJob.status !== "running") return;
    let cancelled = false;
    const jobId = latestJob.id;
    const timer = window.setInterval(async () => {
      try {
        const updated = await processingApi.getJob(caseId, jobId);
        if (cancelled) return;
        if (updated.status !== "queued" && updated.status !== "running") {
          const [obs, refreshedAssets, mem] = await Promise.all([
            processingApi.listObservations(caseId, activeAsset.id),
            assetsApi.list(caseId),
            memoryApi.status(caseId).catch(() => null),
          ]);
          if (cancelled) return;
          setObservations(obs);
          setAssets(refreshedAssets);
          setActiveAssetState((prev) => (prev ? refreshedAssets.find((x) => x.id === prev.id) ?? prev : null));
          if (mem) setMemoryStatus(mem);
          setLatestJob(updated);
          setProcessing(false);
        } else {
          setLatestJob(updated);
        }
      } catch {
        /* continue polling */
      }
    }, 500);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [caseId, activeAsset, latestJob]);

  const seekToMs = useCallback((ms: number) => {
    setSeekTarget((prev) => ({
      timeSeconds: Math.max(0, ms / 1000),
      seq: (prev?.seq ?? 0) + 1,
    }));
  }, []);

  const selectCitation = useCallback(
    (assetId: string, startMs: number) => {
      const target = assets.find((a) => a.id === assetId);
      if (target && target.id !== activeAsset?.id) {
        setActiveAssetState(target);
      }
      seekToMs(startMs);
    },
    [assets, activeAsset?.id, seekToMs],
  );

  const runSearch = useCallback(
    async (overrideQuery?: string, overrideMode?: MemorySearchMode) => {
      if (!caseId) return;
      const q = (overrideQuery ?? searchQuery).trim();
      if (!q) return;
      const m = overrideMode ?? searchMode;
      setSearching(true);
      setSearchError(null);
      try {
        const res = await memoryApi.search(caseId, { query: q, mode: m, limit: 10 });
        setSearchResult(res);
      } catch (err: unknown) {
        const ex = err as { message?: string };
        setSearchError(ex.message ?? "Evidence search failed");
      } finally {
        setSearching(false);
      }
    },
    [caseId, searchQuery, searchMode],
  );

  const triggerProcessing = useCallback(
    async (
      options?: {
        forceReprocess?: boolean;
        mode?: "frames" | "temporal";
        profile_id?: string;
        window_seconds?: number;
        overlap_seconds?: number;
        window_sample_fps?: number;
      },
    ) => {
      const opts = options ?? {};
      const mode = opts.mode ?? "frames";
      if (!caseId || !activeAsset) return;
      setProcessing(true);
      try {
        const started = await processingApi.start(caseId, activeAsset.id, {
          mode,
          sampling_fps: 0.5,
          max_frames: 60,
          force_reprocess: opts.forceReprocess ?? false,
          // Temporal params (contract corr. 1: explicit profile selection)
          profile_id: opts.profile_id,
          window_seconds: opts.window_seconds ?? 8,
          overlap_seconds: opts.overlap_seconds ?? 2,
          window_sample_fps: opts.window_sample_fps ?? 2,
        });
        const refreshed = await processingApi.getJob(caseId, started.id);
        if (refreshed.status !== "queued" && refreshed.status !== "running") {
          const [obs, refreshedAssets, mem] = await Promise.all([
            processingApi.listObservations(caseId, activeAsset.id),
            assetsApi.list(caseId),
            memoryApi.status(caseId).catch(() => null),
          ]);
          setObservations(obs);
          setAssets(refreshedAssets);
          setActiveAssetState((prev) => (prev ? refreshedAssets.find((x) => x.id === prev.id) ?? prev : null));
          if (mem) setMemoryStatus(mem);
          setLatestJob(refreshed);
          setProcessing(false);
        } else {
          setLatestJob(refreshed);
        }
      } catch {
        setProcessing(false);
      }
    },
    [caseId, activeAsset],
  );

  const onAssetUploaded = useCallback((asset: VideoAsset) => {
    setAssets((prev) => [asset, ...prev]);
    setActiveAssetState(asset);
  }, []);

  const onAssetValidationFailed = useCallback((asset: VideoAsset) => {
    setAssets((prev) => [asset, ...prev]);
  }, []);

  const frameObservations = observations.filter((o) => o.modality === "video_frame");
  const sceneObservations = observations.filter((o) => o.modality === "scene_event");
  const aiObservations = observations.filter((o) => o.modality === "ai_observation");

  return {
    loadState,
    loadError,
    caseData,
    assets,
    activeAsset,
    setActiveAsset: setActiveAssetState,
    latestJob,
    observations,
    frameObservations,
    sceneObservations,
    aiObservations,
    memoryStatus,
    searchQuery,
    setSearchQuery,
    searchMode,
    setSearchMode,
    searchResult,
    searching,
    searchError,
    runSearch,
    processing,
    triggerProcessing,
    seekTarget,
    seekToMs,
    selectCitation,
    selectedCitationKey,
    setSelectedCitationKey,
    onAssetUploaded,
    onAssetValidationFailed,
    reloadCase: loadCase,
  };
}
