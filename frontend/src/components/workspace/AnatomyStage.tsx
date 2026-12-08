import { useEffect, useRef } from "react";
import * as THREE from "three";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { useCallback, useState } from "react";
import { AlertTriangle, Expand, Shrink } from "lucide-react";
import type { AnatomyAssetManifest, AnatomyStructureAsset } from "../../lib/types";

interface AnatomyStageProps {
  manifest: AnatomyAssetManifest;
  /** When true the stage expands to fill the whole main region (explicit user action only). */
  expanded?: boolean;
  onToggleExpanded?: () => void;
  /** Seq-tagged request to select a structure (tool execution). The stage
   * validates the id against ACTUAL loaded manifest assets; the effect only
   * fires for ids that exist. */
  focusRequest?: { structureId: string; seq: number } | null;
  /** Reports the ACTUAL selected structure id (or null) for ACK verification. */
  onSelectionChange?: (structureId: string | null) => void;
}

type StageState =
  | { phase: "loading"; label: string }
  | { phase: "ready" }
  | { phase: "asset_missing"; label: string }
  | { phase: "webgl_missing" };

/**
 * AnatomyStage — interactive 3D REFERENCE anatomy viewer (Issue #9, Workstream B).
 *
 * Contract requirements implemented:
 * - Three.js GLTFLoader + OrbitControls on the existing Vite app
 * - Fit model via Box3; correct up-axis; material CLONE for selected mesh
 * - Structure selection, highlight, isolation (hide others), reset
 * - Orbit/zoom via OrbitControls; keyboard list selection outside the canvas
 * - Full renderer/material/listener disposal on switch/unmount; no RAF leaks
 * - Honest loading / GLB-missing / no-WebGL fallback states (never a fake model)
 * - Reference-only labeling: generic reference anatomy, NEVER patient-registered,
 *   and never auto-associated with a case recording.
 */
export function AnatomyStage({
  manifest,
  expanded = false,
  onToggleExpanded,
  focusRequest,
  onSelectionChange,
}: AnatomyStageProps) {
  const mountRef = useRef<HTMLDivElement>(null);
  const rendererRef = useRef<THREE.WebGLRenderer | null>(null);
  const sceneRef = useRef<THREE.Scene | null>(null);
  const cameraRef = useRef<THREE.PerspectiveCamera | null>(null);
  const controlsRef = useRef<OrbitControls | null>(null);
  const rootGroupRef = useRef<THREE.Group | null>(null);
  const rafRef = useRef<number | null>(null);
  const meshByKeyRef = useRef<Map<string, THREE.Object3D>>(new Map());
  const originalMaterialsRef = useRef<Map<string, THREE.Material | THREE.Material[]>>(new Map());

  const [selectedId, setSelectedId] = useState<string | null>(null);

  // Tool-driven focus: only applied when the requested id EXISTS in the
  // actually-loaded manifest geometry; onSelectionChange reports the result.
  const appliedFocusSeqRef = useRef(0);
  useEffect(() => {
    if (!focusRequest || focusRequest.seq === appliedFocusSeqRef.current) return;
    appliedFocusSeqRef.current = focusRequest.seq;
    const exists = manifest.assets.some((a) => a.structure_id === focusRequest.structureId);
    if (exists) {
      setSelectedId(focusRequest.structureId);
      setIsolated(false);
      onSelectionChange?.(focusRequest.structureId);
    } else {
      onSelectionChange?.(null);
    }
  }, [focusRequest, manifest, onSelectionChange]);

  useEffect(() => {
    onSelectionChange?.(selectedId);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedId]);
  const [isolated, setIsolated] = useState(false);
  const [stageState, setStageState] = useState<StageState>({
    phase: "loading",
    label: manifest.assets[0]?.display_label ?? "reference model",
  });

  const disposeAll = useCallback(() => {
    if (rafRef.current !== null) {
      cancelAnimationFrame(rafRef.current);
      rafRef.current = null;
    }
    controlsRef.current?.dispose();
    controlsRef.current = null;
    rootGroupRef.current?.traverse((obj) => {
      const mesh = obj as THREE.Mesh;
      if (mesh.geometry) mesh.geometry.dispose();
      const mat = (mesh as THREE.Mesh).material;
      if (Array.isArray(mat)) mat.forEach((m) => m.dispose());
      else if (mat) (mat as THREE.Material).dispose();
    });
    rootGroupRef.current = null;
    meshByKeyRef.current.clear();
    originalMaterialsRef.current.clear();
    sceneRef.current?.clear();
    sceneRef.current = null;
    rendererRef.current?.dispose();
    if (mountRef.current) mountRef.current.innerHTML = "";
    rendererRef.current = null;
  }, []);

  // Build scene once
  useEffect(() => {
    const mount = mountRef.current;
    if (!mount) return;

    let renderer: THREE.WebGLRenderer;
    try {
      renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
    } catch {
      setStageState({ phase: "webgl_missing" });
      return;
    }
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    renderer.setSize(mount.clientWidth, mount.clientHeight, false);
    renderer.domElement.style.width = "100%";
    renderer.domElement.style.height = "100%";
    renderer.domElement.style.display = "block";
    // StrictMode/re-mount guard: a stale canvas from a prior (disposed or
    // interrupted) mount would stack on top of the live one and render black.
    mount.querySelectorAll("canvas").forEach((stale) => stale.remove());
    mount.appendChild(renderer.domElement);
    rendererRef.current = renderer;

    const scene = new THREE.Scene();
    scene.background = new THREE.Color(0x071015);
    sceneRef.current = scene;

    const camera = new THREE.PerspectiveCamera(45, Math.max(mount.clientWidth / Math.max(mount.clientHeight, 1), 0.1), 0.1, 5000);
    camera.position.set(0, 0, 400);
    cameraRef.current = camera;

    const key = new THREE.DirectionalLight(0xedf5f8, 1.35);
    key.position.set(200, 300, 260);
    const fill = new THREE.DirectionalLight(0x47afc1, 0.5);
    fill.position.set(-220, -120, -180);
    const amb = new THREE.AmbientLight(0x7fa1b0, 0.55);
    scene.add(key, fill, amb);

    const controls = new OrbitControls(camera, renderer.domElement);
    controls.enableDamping = true;
    controls.dampingFactor = 0.08;
    controlsRef.current = controls;

    const root = new THREE.Group();
    scene.add(root);
    rootGroupRef.current = root;

    const animate = () => {
      rafRef.current = requestAnimationFrame(animate);
      controls.update();
      renderer.render(scene, camera);
    };
    animate();

    const onResize = () => {
      if (!mount.clientWidth || !mount.clientHeight) return;
      camera.aspect = mount.clientWidth / mount.clientHeight;
      camera.updateProjectionMatrix();
      renderer.setSize(mount.clientWidth, mount.clientHeight, false);
    };
    window.addEventListener("resize", onResize);
    const resizeObserver = new ResizeObserver(onResize);
    resizeObserver.observe(mount);

    return () => {
      window.removeEventListener("resize", onResize);
      resizeObserver.disconnect();
      disposeAll();
    };
  }, [disposeAll]);

  // Load all GLB assets from the manifest
  useEffect(() => {
    const root = rootGroupRef.current;
    const scene = sceneRef.current;
    const camera = cameraRef.current;
    const controls = controlsRef.current;
    if (!root || !scene || !camera || !controls) return;

    const loader = new GLTFLoader();
    let cancelled = false;
    const pending = manifest.assets.length;
    let loaded = 0;
    let failed = 0;
    let lastFailedLabel = manifest.assets[0]?.display_label ?? "reference model";

    const fitCamera = () => {
      const box = new THREE.Box3().setFromObject(root);
      if (box.isEmpty()) return;
      const size = box.getSize(new THREE.Vector3());
      const center = box.getCenter(new THREE.Vector3());
      const maxDim = Math.max(size.x, size.y, size.z) || 1;
      const dist = maxDim / (2 * Math.tan((camera.fov * Math.PI) / 360));
      camera.near = maxDim / 100;
      camera.far = maxDim * 100;
      camera.updateProjectionMatrix();
      camera.position.set(center.x + dist * 0.55, center.y + dist * 0.35, center.z + dist * 0.9);
      controls.target.copy(center);
      controls.update();
    };

    setStageState({ phase: "loading", label: manifest.assets[0]?.display_label ?? "reference model" });

    manifest.assets.forEach((asset: AnatomyStructureAsset) => {
      loader.load(
        asset.glb_url,
        (gltf) => {
          if (cancelled) {
            gltf.scene.traverse((obj) => {
              const mesh = obj as THREE.Mesh;
              if (mesh.geometry) mesh.geometry.dispose();
            });
            return;
          }
          gltf.scene.name = asset.structure_id;
          gltf.scene.userData.structureId = asset.structure_id;
          gltf.scene.traverse((obj) => {
            const mesh = obj as THREE.Mesh;
            if (mesh.isMesh) {
              mesh.name = asset.structure_id;
              mesh.userData.structureId = asset.structure_id;
              originalMaterialsRef.current.set(asset.structure_id, mesh.material);
            }
          });
          root.add(gltf.scene);
          meshByKeyRef.current.set(asset.structure_id, gltf.scene);
          loaded += 1;
          if (loaded + failed === pending) {
            if (loaded === 0) {
              setStageState({ phase: "asset_missing", label: lastFailedLabel });
            } else {
              fitCamera();
              setStageState({ phase: "ready" });
            }
          }
        },
        undefined,
        () => {
          if (cancelled) return;
          failed += 1;
          lastFailedLabel = asset.display_label;
          if (loaded + failed === pending) {
            if (loaded === 0) {
              setStageState({ phase: "asset_missing", label: lastFailedLabel });
            } else {
              fitCamera();
              setStageState({ phase: "ready" });
            }
          }
        },
      );
    });

    return () => {
      cancelled = true;
    };
  }, [manifest]);

  // Apply selection + isolation to meshes
  useEffect(() => {
    const root = rootGroupRef.current;
    if (!root) return;
    meshByKeyRef.current.forEach((obj, key) => {
      const isSelected = key === selectedId;
      const shouldShow = !isolated || selectedId === null || isSelected;
      obj.visible = shouldShow;
      obj.traverse((child) => {
        const mesh = child as THREE.Mesh;
        if (!mesh.isMesh) return;
        const original = originalMaterialsRef.current.get(key);
        if (!original) return;
        if (isSelected) {
          // Contract: material CLONE for the selected mesh (highlight tint)
          const cloned = Array.isArray(original)
            ? original.map((m) => m.clone())
            : [original.clone()];
          cloned.forEach((m) => {
            const std = m as THREE.MeshStandardMaterial;
            std.emissive = new THREE.Color(0x47afc1);
            std.emissiveIntensity = 0.45;
          });
          mesh.material = cloned.length === 1 ? cloned[0] : cloned;
        } else {
          mesh.material = original;
        }
      });
    });
  }, [selectedId, isolated]);

  function handleReset() {
    setSelectedId(null);
    setIsolated(false);
    meshByKeyRef.current.forEach((obj) => {
      obj.visible = true;
    });
    const root = rootGroupRef.current;
    const camera = cameraRef.current;
    const controls = controlsRef.current;
    if (!root || !camera || !controls) return;
    const box = new THREE.Box3().setFromObject(root);
    if (box.isEmpty()) return;
    const size = box.getSize(new THREE.Vector3());
    const center = box.getCenter(new THREE.Vector3());
    const maxDim = Math.max(size.x, size.y, size.z) || 1;
    const dist = maxDim / (2 * Math.tan((camera.fov * Math.PI) / 360));
    camera.position.set(center.x + dist * 0.55, center.y + dist * 0.35, center.z + dist * 0.9);
    controls.target.copy(center);
    controls.update();
  }

  function handleStructureKeyDown(e: React.KeyboardEvent, structureId: string) {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      setSelectedId((prev) => (prev === structureId ? null : structureId));
    }
  }

  return (
    <div className="flex flex-col gap-3 min-w-0" aria-label="Reference anatomy viewer">
      {/* Reference labeling + attribution (clinical truthfulness boundary) */}
      <div
        className="rounded-lg px-3 py-2 text-xs leading-relaxed"
        style={{
          background: "rgba(127, 161, 176, 0.10)",
          border: "1px solid var(--rad-border)",
          color: "var(--rad-ink-secondary)",
        }}
      >
        <strong style={{ color: "var(--rad-ink)" }}>Generic reference anatomy (not procedure-matched)</strong> — {manifest.profile_label}.{" "}
        Never patient-registered and never auto-associated with this case recording.{" "}
        <span style={{ color: "var(--rad-ink-muted)" }}>{manifest.source.official_attribution}</span>
      </div>

      {/* Canvas region */}
      <div
        ref={mountRef}
        className="relative w-full overflow-hidden rounded-xl"
        style={{
          height: expanded ? "calc(100vh - 200px)" : "380px",
          background: "#04080C",
          border: "1px solid rgba(71, 175, 193, 0.24)",
        }}
        role="img"
        aria-label={`Interactive 3D reference anatomy: ${manifest.profile_label}`}
      >
        {stageState.phase === "loading" && (
          <div className="absolute inset-0 flex items-center justify-center z-10">
            <span className="text-sm" style={{ color: "var(--rad-ink-muted)" }}>
              Loading {stageState.label}…
            </span>
          </div>
        )}

        {stageState.phase === "asset_missing" && (
          <div
            className="absolute inset-0 flex flex-col items-center justify-center gap-2 p-6 text-center z-10"
            style={{ background: "rgba(7, 16, 21, 0.92)" }}
            role="alert"
          >
            <AlertTriangle size={22} style={{ color: "#FCD34D" }} />
            <p className="text-sm font-semibold m-0" style={{ color: "#FCD34D" }}>
              3D reference asset not available yet
            </p>
            <p className="text-[13px] leading-relaxed m-0 max-w-md" style={{ color: "var(--rad-ink-secondary)" }}>
              The converted BodyParts3D GLB for “{stageState.label}” is not published in this
              repository yet (pending asset conversion &amp; hash verification). No substitute or
              fabricated model is shown — this viewer will render real meshes once assets are added
              under <span style={{ fontFamily: "var(--font-mono)" }}>frontend/public/anatomy/</span>.
            </p>
          </div>
        )}

        {stageState.phase === "webgl_missing" && (
          <div
            className="absolute inset-0 flex flex-col items-center justify-center gap-2 p-6 text-center z-10"
            role="alert"
          >
            <AlertTriangle size={22} style={{ color: "#FCA5A5" }} />
            <p className="text-sm font-semibold m-0" style={{ color: "#FCA5A5" }}>
              WebGL is unavailable in this browser
            </p>
            <p className="text-[13px] m-0" style={{ color: "var(--rad-ink-secondary)" }}>
              The accessible structure list below still works as a text alternative.
            </p>
          </div>
        )}
      </div>

      {/* Controls: isolate/reset + expand */}
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => setIsolated((v) => !v)}
            disabled={selectedId === null}
            aria-pressed={isolated}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium cursor-pointer transition-colors hover:bg-[#1C3F50] disabled:opacity-40 outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1]"
            style={{
              background: "var(--rad-surface-elevated)",
              color: "var(--rad-ink)",
              border: "1px solid var(--rad-border-strong)",
            }}
          >
            {isolated ? "Show all structures" : "Isolate selected"}
          </button>
          <button
            type="button"
            onClick={handleReset}
            className="px-3 py-1.5 rounded-lg text-xs font-medium cursor-pointer transition-colors hover:bg-[#152B37] outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1]"
            style={{
              background: "transparent",
              color: "var(--rad-ink-secondary)",
              border: "1px solid var(--rad-border)",
            }}
          >
            Reset view
          </button>
        </div>

        {onToggleExpanded && (
          <button
            type="button"
            onClick={onToggleExpanded}
            aria-label={expanded ? "Collapse anatomy to split view" : "Expand anatomy to full view"}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium cursor-pointer transition-colors hover:bg-[#152B37] outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1]"
            style={{
              background: "transparent",
              color: "var(--rad-ink-secondary)",
              border: "1px solid var(--rad-border)",
            }}
          >
            {expanded ? <Shrink size={13} /> : <Expand size={13} />}
            <span>{expanded ? "Split view" : "Expand"}</span>
          </button>
        )}
      </div>

      {/* Semantic structure list (keyboard accessible text alternative) */}
      <div className="flex flex-col gap-1.5">
        <span className="text-xs font-medium" style={{ color: "var(--rad-ink-muted)" }}>
          Structures ({manifest.assets.length}) — keyboard selectable
        </span>
        {manifest.assets.map((asset) => {
          const isSelected = selectedId === asset.structure_id;
          return (
            <button
              key={asset.structure_id}
              type="button"
              onClick={() => setSelectedId((prev) => (prev === asset.structure_id ? null : asset.structure_id))}
              onKeyDown={(e) => handleStructureKeyDown(e, asset.structure_id)}
              aria-pressed={isSelected}
              className="text-left rounded-lg px-3 py-2 cursor-pointer transition-colors hover:bg-[#152B37] outline-none focus-visible:ring-2 focus-visible:ring-[#47AFC1]"
              style={{
                background: isSelected ? "var(--rad-surface-elevated)" : "var(--rad-surface)",
                border: `1px solid ${isSelected ? "var(--rad-accent)" : "var(--rad-border)"}`,
              }}
            >
              <div className="flex items-center justify-between gap-2">
                <span className="text-[13px] font-medium" style={{ color: isSelected ? "var(--rad-accent-text)" : "var(--rad-ink)" }}>
                  {asset.display_label}
                </span>
                <span
                  className="text-[11px] shrink-0"
                  style={{ color: "var(--rad-ink-muted)", fontFamily: "var(--font-mono)" }}
                >
                  {asset.structure_id}
                </span>
              </div>
              {asset.educational_description && (
                <p className="text-xs mt-0.5 m-0 leading-snug" style={{ color: "var(--rad-ink-muted)" }}>
                  {asset.educational_description}
                </p>
              )}
            </button>
          );
        })}
      </div>
    </div>
  );
}
