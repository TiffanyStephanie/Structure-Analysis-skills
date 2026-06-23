import type { NavigationState } from "./navigation";
import { frequency, fullPrecision, integer, mass, percent } from "./formatters";
import type { ProjectSummaryModel } from "./projectSummary";

export interface OverviewPanel {
  element: HTMLElement;
  setState: (state: NavigationState) => void;
}

function row(label: string, value: string, title?: string): string {
  return `<div><dt>${label}</dt><dd${title ? ` title="${title}"` : ""}>${value}</dd></div>`;
}

export function createOverviewPanel(model: ProjectSummaryModel): OverviewPanel {
  const element = document.createElement("section");
  element.className = "overview-panel";

  const render = (state: NavigationState) => {
    const stateText: Record<NavigationState, string> = {
      overview: "Overview",
      m1: "M1 Structure",
      final: "Final Structure",
      deleted: "Deleted Members",
      modal: "Modal Analysis"
    };
    element.innerHTML = `
      <h2>Project Summary</h2>
      <p class="current-state-pill">Current page: ${stateText[state]}</p>
      <dl class="results-list">
        ${row("Nodes", integer(model.nodeCount))}
        ${row("Source element records", integer(model.sourceElementRecords))}
        ${row("M1 active members", integer(model.m1Members))}
        ${row("M1 FRAME3D / TRUSS3D", `${model.m1Frame} / ${model.m1Truss}`)}
        ${row("Final members", integer(model.finalMembers))}
        ${row("Final FRAME3D / TRUSS3D", `${model.finalFrame} / ${model.finalTruss}`)}
      </dl>
      <h2>Optimization Results</h2>
      <dl class="results-list">
        ${row("M_Task1", mass(model.m1MassKg), fullPrecision(model.m1MassKg))}
        ${row("M_topology", mass(model.finalMassKg), fullPrecision(model.finalMassKg))}
        ${row("Mass reduction", mass(model.massReductionKg), fullPrecision(model.massReductionKg))}
        ${row("Reduction rate", percent(model.reductionPercent), fullPrecision(model.reductionPercent))}
        ${row("Deleted members", model.deletedMemberIds.join(", "))}
      </dl>
      <h2>Modal Results</h2>
      <dl class="results-list">
        ${model.modes
          .map((mode) =>
            row(`Mode ${mode.mode}`, frequency(mode.frequencyHz), fullPrecision(mode.frequencyHz))
          )
          .join("")}
      </dl>
      <p class="detail-note">Long values are rounded for display; hover numeric values for full precision where applicable.</p>
    `;
  };

  render("overview");
  return { element, setState: render };
}
