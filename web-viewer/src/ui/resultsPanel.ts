import type { ProjectSummary } from "../data/schema";
import { DELETED_MEMBER_IDS } from "../structure/structureVariants";

export function createResultsPanel(summary: ProjectSummary): HTMLElement {
  const panel = document.createElement("section");
  panel.className = "results-panel";
  const massReduction = summary.m1MassKg - summary.finalMassKg;
  panel.innerHTML = `
    <h2>Results</h2>
    <dl class="results-list">
      <div><dt>M1 members</dt><dd>94</dd></div>
      <div><dt>M1 mass</dt><dd>${summary.m1MassKg.toFixed(6)} kg</dd></div>
      <div><dt>Final members</dt><dd>${summary.finalActiveMembers}</dd></div>
      <div><dt>Final mass</dt><dd>${summary.finalMassKg.toFixed(6)} kg</dd></div>
      <div><dt>Deleted members</dt><dd>${DELETED_MEMBER_IDS.length}</dd></div>
      <div><dt>Mass reduction</dt><dd>${massReduction.toFixed(6)} kg</dd></div>
      <div><dt>Reduction rate</dt><dd>${summary.reductionPercent.toFixed(6)}%</dd></div>
    </dl>
  `;
  return panel;
}
