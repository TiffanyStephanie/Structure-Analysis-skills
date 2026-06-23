import type { ProjectSummary } from "../data/schema";
import { mass, percent } from "./formatters";
import type { ProjectSummaryModel } from "./projectSummary";

export function createResultsPanel(summary: ProjectSummary, model: ProjectSummaryModel): HTMLElement {
  const panel = document.createElement("section");
  panel.className = "results-panel";
  const massReduction = summary.m1MassKg - summary.finalMassKg;
  panel.innerHTML = `
    <h2>Structure statistics</h2>
    <dl class="results-list">
      <div><dt>M1 members</dt><dd>${model.m1Members}</dd></div>
      <div><dt>M1 mass</dt><dd title="${summary.m1MassKg}">${mass(summary.m1MassKg)}</dd></div>
      <div><dt>Final members</dt><dd>${summary.finalActiveMembers}</dd></div>
      <div><dt>Final mass</dt><dd title="${summary.finalMassKg}">${mass(summary.finalMassKg)}</dd></div>
      <div><dt>Deleted members</dt><dd>${summary.deletedMemberIds.length}</dd></div>
      <div><dt>Mass reduction</dt><dd title="${massReduction}">${mass(massReduction)}</dd></div>
      <div><dt>Reduction rate</dt><dd title="${summary.reductionPercent}">${percent(summary.reductionPercent)}</dd></div>
    </dl>
  `;
  return panel;
}
