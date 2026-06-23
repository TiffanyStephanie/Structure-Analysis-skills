import type { ProjectSummaryModel } from "./projectSummary";

export function createFooter(model: ProjectSummaryModel): HTMLElement {
  const footer = document.createElement("footer");
  footer.className = "app-footer";
  footer.innerHTML = `
    <span>Coordinates: X longitudinal, Y vertical, Z transverse.</span>
    <span>Visualization disclaimer: geometry and modal amplitudes are display-only and do not alter frozen analysis data.</span>
    <span>Build basis: ${model.releaseTag}; data status: ${model.dataStatus}.</span>
  `;
  return footer;
}
