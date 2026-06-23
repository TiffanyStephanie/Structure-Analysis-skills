import { Mesh, Vector3, WebGLRenderer } from "three";
import "./style.css";
import { loadViewerData, loadViewerModalShapes, loadViewerSummary } from "./data/loader";
import { setAnimationLoop, setAnimationSpeed, pauseAnimation, playAnimation, stopAnimation } from "./modal/animationState";
import { createCamera } from "./scene/createCamera";
import { createControls } from "./scene/createControls";
import { createRenderer } from "./scene/createRenderer";
import { createScene } from "./scene/createScene";
import { fitCameraToBounds } from "./scene/fitCamera";
import { applyViewPreset, VIEW_DIRECTIONS } from "./scene/viewPresets";
import { writeDeformedNodePositionsAtPhase } from "./modal/applyModalShape";
import { displayPeriodSeconds } from "./modal/animationClock";
import { ModalAnimator } from "./modal/modalAnimator";
import { calculateModalMetricsFromVectors, modalVectorByNode } from "./modal/modalScaling";
import { createDefaultModalState, updateMode, updatePhase, updateRatio } from "./modal/modalState";
import type { AnimationSpeed, DisplayRatio, ModalPhase } from "./modal/modalTypes";
import { createModalObjects, updateModalGeometry } from "./modal/updateModalGeometry";
import { createMembers } from "./structure/createMembers";
import { createNodes } from "./structure/createNodes";
import { calculateModelBounds } from "./structure/modelBounds";
import {
  countVariantMembers,
  getVariantMemberSets,
  validateVariantSets,
  type StructureVariantState
} from "./structure/structureVariants";
import { updateStructureState, type LayerVisibilityState } from "./structure/updateStructureState";
import { createAppLayout } from "./ui/appLayout";
import { createControlPanel } from "./ui/createControlPanel";
import { createFooter } from "./ui/footer";
import { createHeader } from "./ui/header";
import { createHelpPanel } from "./ui/helpPanel";
import { createMemberInfoPanel } from "./ui/memberInfo";
import { createModalAnimationControls } from "./ui/modalAnimationControls";
import { createModalControls } from "./ui/modalControls";
import { createModalInfoPanel } from "./ui/modalInfoPanel";
import { createNavigation, type NavigationState } from "./ui/navigation";
import { createOverviewPanel } from "./ui/overviewPanel";
import { createProjectSummaryModel } from "./ui/projectSummary";
import { createResultsPanel } from "./ui/resultsPanel";
import { annotateResponsiveState } from "./ui/responsive";
import { createVariantControls } from "./ui/variantControls";

const app = document.querySelector<HTMLDivElement>("#app");

function renderLoading(): void {
  if (!app) {
    throw new Error("Application root was not found");
  }

  app.innerHTML = `
    <section class="status-panel loading" aria-live="polite">
      <p class="eyebrow">Frozen results</p>
      <h1>Nianyuwan Bridge Structural Viewer</h1>
      <p>Loading frozen visualization data...</p>
    </section>
  `;
}

function resizeRenderer(renderer: WebGLRenderer, container: HTMLElement): void {
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
  renderer.setSize(container.clientWidth, container.clientHeight);
}

function setNodePositions(nodeObjects: ReturnType<typeof createNodes>, positions: Map<number, Vector3>): void {
  for (const child of nodeObjects.group.children) {
    const nodeId = child.userData.nodeId as number | undefined;
    const position = nodeId === undefined ? undefined : positions.get(nodeId);
    if (position && child instanceof Mesh) {
      child.position.copy(position);
    }
  }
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
  renderLoading();
  if (new URLSearchParams(window.location.search).has("w4aError")) {
    throw new Error("W4A test error state: frozen data could not be loaded.");
  }
  const [data, summary, modalShapes] = await Promise.all([
    loadViewerData(),
    loadViewerSummary(),
    loadViewerModalShapes()
  ]);

  const bounds = calculateModelBounds(data.nodes);
  const variantSets = getVariantMemberSets(data.structures.members);
  validateVariantSets(variantSets);
  const projectModel = createProjectSummaryModel(data, summary, modalShapes, variantSets);
  if (!app) {
    throw new Error("Application root was not found");
  }
  const layout = createAppLayout(app, projectModel);
  annotateResponsiveState(layout.shell);
  const shell = layout.shell;
  const sceneRoot = layout.sceneRoot;
  const renderer = createRenderer(sceneRoot);
  const camera = createCamera(sceneRoot, bounds);
  const controls = createControls(camera, renderer, bounds.center);
  const sceneObjects = createScene(bounds);
  const nodeObjects = createNodes(data.nodes);
  const memberObjects = createMembers(data.structures.members, data.nodeById);
  const modalObjects = createModalObjects(variantSets.finalMembers, data.nodeById);

  sceneObjects.scene.add(memberObjects.group, modalObjects.group, nodeObjects.group);
  const initialObjectCount = sceneObjects.scene.children.length;
  const rafLoopCount = 1;
  let currentVariant: StructureVariantState = "m1";
  let modalState = createDefaultModalState(modalShapes);
  const modalAnimator = new ModalAnimator();
  const layerVisibility: LayerVisibilityState = {
    frame: true,
    truss: true,
    deleted: true
  };
  const originalNodePositions = new Map<number, Vector3>(
    data.nodes.map((node) => [node.nodeId, new Vector3(node.x, node.y, node.z)])
  );
  const modalNodePositions = new Map<number, Vector3>(
    data.nodes.map((node) => [node.nodeId, new Vector3(node.x, node.y, node.z)])
  );
  const modalVectorsByMode = new Map(modalShapes.map((shape) => [shape.mode, modalVectorByNode(shape)]));
  const bboxDiagonal = bounds.size.length();

  const updateDiagnostics = () => {
    const counts = countVariantMembers(variantSets, currentVariant);
    const visibleMembers =
      currentVariant === "deleted" && !layerVisibility.deleted
        ? counts.members - counts.deleted
        : counts.members;
    sceneRoot.dataset.nodeCount = String(nodeObjects.count);
    sceneRoot.dataset.variant = currentVariant;
    sceneRoot.dataset.memberCount = String(visibleMembers);
    sceneRoot.dataset.frameCount = String(counts.frame);
    sceneRoot.dataset.trussCount = String(counts.truss);
    sceneRoot.dataset.deletedCount = String(counts.deleted);
    sceneRoot.dataset.sceneObjectCount = String(sceneObjects.scene.children.length);
    sceneRoot.dataset.initialSceneObjectCount = String(initialObjectCount);
    sceneRoot.dataset.boundsMin = JSON.stringify(bounds.box.min.toArray());
    sceneRoot.dataset.boundsMax = JSON.stringify(bounds.box.max.toArray());
    sceneRoot.dataset.cameraPosition = JSON.stringify(camera.position.toArray());
    sceneRoot.dataset.controlsTarget = JSON.stringify(controls.target.toArray());
    sceneRoot.dataset.modalMode = String(modalState.mode);
    sceneRoot.dataset.modalPhase = String(modalState.phase);
    sceneRoot.dataset.modalAnimationPhase = String(modalState.animationPhaseRadians);
    sceneRoot.dataset.modalPlaying = String(modalState.isPlaying);
    sceneRoot.dataset.modalLoop = String(modalState.loop);
    sceneRoot.dataset.modalSpeed = String(modalState.speed);
    sceneRoot.dataset.modalDisplayPeriodSeconds = String(displayPeriodSeconds(modalState.speed));
    sceneRoot.dataset.modalRatio = String(modalState.ratio);
    sceneRoot.dataset.rafLoopCount = String(rafLoopCount);
  };

  const setView = (view: "isometric" | "xy" | "xz" | "yz") => {
    applyViewPreset(view, camera, controls, bounds);
    updateDiagnostics();
  };

  setView("isometric");

  const resetView = () => setView("isometric");
  let currentNavigation: NavigationState = "overview";
  const appHeader = createHeader(projectModel);
  const overviewPanel = createOverviewPanel(projectModel);
  const appFooter = createFooter(projectModel);
  const memberInfo = createMemberInfoPanel();
  const modalInfo = createModalInfoPanel();
  const variantControls = createVariantControls(currentVariant, (variant) => {
    setNavigation(variant);
  });
  const navigation = createNavigation(currentNavigation, (state) => {
    setNavigation(state);
  });
  const panel = createControlPanel(data, {
    onToggleNodes: (visible) => {
      nodeObjects.group.visible = visible;
    },
    onToggleFrame: (visible) => {
      layerVisibility.frame = visible;
      updateStructureState(memberObjects, currentVariant, layerVisibility);
      if (currentVariant === "modal") {
        applyModalState();
      }
      updateDiagnostics();
    },
    onToggleTruss: (visible) => {
      layerVisibility.truss = visible;
      updateStructureState(memberObjects, currentVariant, layerVisibility);
      if (currentVariant === "modal") {
        applyModalState();
      }
      updateDiagnostics();
    },
    onToggleDeleted: (visible) => {
      layerVisibility.deleted = visible;
      updateStructureState(memberObjects, currentVariant, layerVisibility);
      updateDiagnostics();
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

  const modalControls = createModalControls({
    onMode: (mode) => {
      modalState = updateMode(modalState, mode);
      modalAnimator.resetClock();
      applyModalState();
      syncModalAnimationControls();
    },
    onPhase: (phase: ModalPhase) => {
      modalState = updatePhase(modalState, phase);
      modalAnimator.resetClock();
      applyModalState();
      syncModalAnimationControls();
    },
    onRatio: (ratio: DisplayRatio) => {
      modalState = updateRatio(modalState, ratio);
      applyModalState();
    },
    onToggleDeformed: (visible) => {
      modalState = { ...modalState, showDeformed: visible };
      applyModalState();
    },
    onToggleOverlay: (visible) => {
      modalState = { ...modalState, showUndeformedOverlay: visible };
      applyModalState();
    }
  });
  const modalAnimationControls = createModalAnimationControls({
    onPlay: () => {
      if (currentVariant !== "modal") {
        setVariant("modal");
      }
      modalState = playAnimation(modalState);
      modalAnimator.resetClock();
      syncModalAnimationControls();
      updateDiagnostics();
    },
    onPause: () => {
      modalState = pauseAnimation(modalState);
      modalAnimator.resetClock();
      syncModalAnimationControls();
      updateDiagnostics();
    },
    onStop: () => {
      modalState = stopAnimation(modalState);
      modalAnimator.resetClock();
      applyModalState();
      syncModalAnimationControls();
    },
    onLoop: (enabled) => {
      modalState = setAnimationLoop(modalState, enabled);
      syncModalAnimationControls();
      updateDiagnostics();
    },
    onSpeed: (speed: AnimationSpeed) => {
      modalState = setAnimationSpeed(modalState, speed);
      syncModalAnimationControls();
      updateDiagnostics();
    }
  });

  function syncModalAnimationControls(): void {
    modalAnimationControls.setPlaying(modalState.isPlaying);
    modalAnimationControls.setLoop(modalState.loop);
    modalAnimationControls.setSpeed(modalState.speed);
  }

  function activeModalShape() {
    const shape = modalShapes.find((item) => item.mode === modalState.mode);
    if (!shape) {
      throw new Error(`Mode ${modalState.mode} is not available`);
    }
    return shape;
  }

  function restoreOriginalNodePositions(): void {
    setNodePositions(nodeObjects, originalNodePositions);
  }

  function applyModalState(): void {
    try {
      const shape = activeModalShape();
      const vectors = modalVectorsByMode.get(shape.mode);
      if (!vectors) {
        throw new Error(`Mode ${shape.mode} vectors are not available`);
      }
      const metrics = calculateModalMetricsFromVectors(
        shape,
        data.nodes,
        bboxDiagonal,
        modalState.ratio,
        vectors
      );
      writeDeformedNodePositionsAtPhase(
        data.nodes,
        vectors,
        metrics.scale,
        modalState.animationPhaseRadians,
        modalNodePositions
      );
      setNodePositions(nodeObjects, modalNodePositions);
      updateModalGeometry(
        modalObjects,
        variantSets.finalMembers,
        modalNodePositions,
        layerVisibility.frame,
        layerVisibility.truss,
        modalState.showDeformed,
        modalState.showUndeformedOverlay
      );
      modalInfo.update(metrics, modalState.ratio);
    } catch (error) {
      modalInfo.showError(error instanceof Error ? error.message : String(error));
      modalObjects.group.visible = false;
    }
    updateDiagnostics();
  }

  function setVariant(variant: StructureVariantState): void {
    const wasModal = currentVariant === "modal";
    currentVariant = variant;
    if (wasModal && currentVariant !== "modal") {
      modalState = stopAnimation(modalState);
      modalAnimator.resetClock();
      syncModalAnimationControls();
    }
    updateStructureState(memberObjects, currentVariant, layerVisibility);
    modalObjects.group.visible = currentVariant === "modal";
    const counts = countVariantMembers(variantSets, currentVariant);
    panel.setVariantLabel(currentVariant, counts);
    variantControls.setActiveVariant(currentVariant);
    if (currentVariant === "deleted") {
      restoreOriginalNodePositions();
      memberInfo.showDeletedInfo(variantSets.deletedMembers, memberInfo.showMember);
      modalInfo.clear();
    } else if (currentVariant === "modal") {
      memberInfo.clear();
      modalState = pauseAnimation(modalState);
      modalAnimator.resetClock();
      syncModalAnimationControls();
      applyModalState();
    } else {
      restoreOriginalNodePositions();
      memberInfo.clear();
      modalInfo.clear();
    }
    updateDiagnostics();
  }

  function setNavigation(state: NavigationState): void {
    currentNavigation = state;
    navigation.setActive(state);
    appHeader.setState(state);
    overviewPanel.setState(state);
    if (state === "overview") {
      setVariant("m1");
      return;
    }
    setVariant(state);
  }

  panel.element.append(
    variantControls.element,
    createResultsPanel(summary, projectModel),
    modalControls,
    modalAnimationControls.element,
    modalInfo.element
  );
  layout.headerSlot.append(appHeader.element);
  layout.navSlot.append(navigation.element);
  layout.controlSlot.append(panel.element);
  layout.detailsSlot.append(overviewPanel.element, createHelpPanel(), memberInfo.element);
  layout.footerSlot.append(appFooter);
  setNavigation("overview");

  window.addEventListener("resize", () => {
    resizeRenderer(renderer, sceneRoot);
    camera.aspect = sceneRoot.clientWidth / Math.max(sceneRoot.clientHeight, 1);
    camera.updateProjectionMatrix();
    controls.update();
    updateDiagnostics();
  });

  const animate = (timestampMs: number) => {
    const animationUpdate = modalAnimator.update(timestampMs, modalState, currentVariant === "modal");
    if (animationUpdate.changed) {
      modalState = animationUpdate.state;
      applyModalState();
      syncModalAnimationControls();
    }
    controls.update();
    renderer.render(sceneObjects.scene, camera);
    requestAnimationFrame(animate);
  };
  requestAnimationFrame(animate);

  updateDiagnostics();
}

main().catch(renderError);
