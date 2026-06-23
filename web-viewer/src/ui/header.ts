import type { StructureVariantState } from "../structure/structureVariants";
import type { ProjectSummaryModel } from "./projectSummary";

const STATE_LABELS: Record<StructureVariantState | "overview", string> = {
  overview: "Overview",
  m1: "M1 Structure",
  final: "Final Structure",
  deleted: "Deleted Members",
  modal: "Modal Analysis"
};

export interface AppHeader {
  element: HTMLElement;
  setState: (state: StructureVariantState | "overview") => void;
}

export function createHeader(model: ProjectSummaryModel): AppHeader {
  const element = document.createElement("header");
  element.className = "app-header";
  element.innerHTML = `
    <div>
      <p class="eyebrow">Course design structural visualization</p>
      <h1>${model.projectName}</h1>
      <p class="header-subtitle">Interactive static and modal review page for the frozen course-project results.</p>
    </div>
    <div class="header-status" aria-live="polite">
      <span data-current-state>Current: Overview</span>
      <span>${model.dataStatus}</span>
    </div>
  `;

  const setState = (state: StructureVariantState | "overview") => {
    element.querySelector<HTMLElement>("[data-current-state]")!.textContent = `Current: ${STATE_LABELS[state]}`;
  };

  return { element, setState };
}
