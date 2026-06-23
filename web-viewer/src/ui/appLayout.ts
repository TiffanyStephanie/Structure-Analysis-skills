import type { ProjectSummaryModel } from "./projectSummary";

export interface AppLayout {
  shell: HTMLElement;
  sceneRoot: HTMLDivElement;
  controlSlot: HTMLElement;
  detailsSlot: HTMLElement;
  navSlot: HTMLElement;
  headerSlot: HTMLElement;
  footerSlot: HTMLElement;
  panelToggle: HTMLButtonElement;
  showError: (message: string) => void;
}

export function createAppLayout(root: HTMLElement, model: ProjectSummaryModel): AppLayout {
  root.innerHTML = `
    <div class="viewer-shell">
      <div class="header-slot"></div>
      <div class="nav-slot"></div>
      <button class="panel-toggle" type="button" aria-expanded="true">Hide controls</button>
      <aside class="control-column" data-control-column></aside>
      <main class="scene-panel">
        <div id="scene-root" class="scene-root" aria-label="Three.js structural visualization canvas"></div>
        <div class="loading-overlay" data-loading-state>Loading frozen visualization data...</div>
      </main>
      <aside class="details-column" data-details-column></aside>
      <div class="footer-slot"></div>
    </div>
  `;

  const shell = root.querySelector<HTMLElement>(".viewer-shell")!;
  const controlSlot = root.querySelector<HTMLElement>("[data-control-column]")!;
  const detailsSlot = root.querySelector<HTMLElement>("[data-details-column]")!;
  const sceneRoot = root.querySelector<HTMLDivElement>("#scene-root")!;
  const panelToggle = root.querySelector<HTMLButtonElement>(".panel-toggle")!;
  const loadingState = root.querySelector<HTMLElement>("[data-loading-state]")!;

  panelToggle.addEventListener("click", () => {
    const collapsed = shell.classList.toggle("controls-collapsed");
    panelToggle.textContent = collapsed ? "Show controls" : "Hide controls";
    panelToggle.setAttribute("aria-expanded", String(!collapsed));
    window.dispatchEvent(new Event("resize"));
  });

  loadingState.textContent = `${model.dataStatus}: visualization data loaded successfully.`;

  const showError = (message: string) => {
    loadingState.classList.add("error");
    loadingState.textContent = message;
  };

  return {
    shell,
    sceneRoot,
    controlSlot,
    detailsSlot,
    navSlot: root.querySelector<HTMLElement>(".nav-slot")!,
    headerSlot: root.querySelector<HTMLElement>(".header-slot")!,
    footerSlot: root.querySelector<HTMLElement>(".footer-slot")!,
    panelToggle,
    showError
  };
}
