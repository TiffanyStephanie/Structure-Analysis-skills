import { WebGLRenderer } from "three";
import "./style.css";
import { loadViewerData } from "./data/loader";
import { createCamera } from "./scene/createCamera";
import { createControls } from "./scene/createControls";
import { createRenderer } from "./scene/createRenderer";
import { createScene } from "./scene/createScene";
import { fitCameraToBounds } from "./scene/fitCamera";
import { applyViewPreset, VIEW_DIRECTIONS } from "./scene/viewPresets";
import { createMembers } from "./structure/createMembers";
import { createNodes } from "./structure/createNodes";
import { calculateModelBounds } from "./structure/modelBounds";
import { createControlPanel } from "./ui/createControlPanel";

const app = document.querySelector<HTMLDivElement>("#app");

function renderViewer(): void {
  if (!app) {
    throw new Error("Application root was not found");
  }

  app.innerHTML = `<div class="viewer-shell"><div id="scene-root" class="scene-root"></div></div>`;
}

function resizeRenderer(renderer: WebGLRenderer, container: HTMLElement): void {
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
  renderer.setSize(container.clientWidth, container.clientHeight);
}

function renderError(error: unknown): void {
  if (!app) {
    return;
  }

  const message = error instanceof Error ? error.message : String(error);
  app.innerHTML = `
    <section class="status-panel error" aria-live="assertive">
      <p class="eyebrow">Data loading error</p>
      <h1>Nianyuwan Bridge Structural Viewer</h1>
      <p>${message}</p>
    </section>
  `;
}

async function main(): Promise<void> {
  const data = await loadViewerData();
  renderViewer();

  const shell = document.querySelector<HTMLDivElement>(".viewer-shell");
  const sceneRoot = document.querySelector<HTMLDivElement>("#scene-root");
  if (!shell || !sceneRoot) {
    throw new Error("Viewer containers were not created");
  }

  const bounds = calculateModelBounds(data.nodes);
  const renderer = createRenderer(sceneRoot);
  const camera = createCamera(sceneRoot, bounds);
  const controls = createControls(camera, renderer, bounds.center);
  const sceneObjects = createScene(bounds);
  const nodeObjects = createNodes(data.nodes);
  const memberObjects = createMembers(data.m1Members, data.nodeById);

  sceneObjects.scene.add(memberObjects.group, nodeObjects.group);

  const updateDiagnostics = () => {
    sceneRoot.dataset.nodeCount = String(nodeObjects.count);
    sceneRoot.dataset.frameCount = String(memberObjects.frameCount);
    sceneRoot.dataset.trussCount = String(memberObjects.trussCount);
    sceneRoot.dataset.boundsMin = JSON.stringify(bounds.box.min.toArray());
    sceneRoot.dataset.boundsMax = JSON.stringify(bounds.box.max.toArray());
    sceneRoot.dataset.cameraPosition = JSON.stringify(camera.position.toArray());
    sceneRoot.dataset.controlsTarget = JSON.stringify(controls.target.toArray());
  };

  const setView = (view: "isometric" | "xy" | "xz" | "yz") => {
    applyViewPreset(view, camera, controls, bounds);
    updateDiagnostics();
  };

  setView("isometric");

  const resetView = () => setView("isometric");
  const panel = createControlPanel(data, {
    onToggleNodes: (visible) => {
      nodeObjects.group.visible = visible;
    },
    onToggleFrame: (visible) => {
      memberObjects.frameLines.visible = visible;
    },
    onToggleTruss: (visible) => {
      memberObjects.trussLines.visible = visible;
    },
    onToggleGrid: (visible) => {
      sceneObjects.grid.visible = visible;
    },
    onView: setView,
    onFit: () => {
      fitCameraToBounds(camera, controls, bounds, VIEW_DIRECTIONS.isometric);
      updateDiagnostics();
    },
    onReset: resetView
  });
  shell.prepend(panel);

  window.addEventListener("resize", () => {
    resizeRenderer(renderer, sceneRoot);
    camera.aspect = sceneRoot.clientWidth / Math.max(sceneRoot.clientHeight, 1);
    camera.updateProjectionMatrix();
    controls.update();
    updateDiagnostics();
  });

  const animate = () => {
    controls.update();
    renderer.render(sceneObjects.scene, camera);
    requestAnimationFrame(animate);
  };
  animate();

  updateDiagnostics();
}

main().catch(renderError);
