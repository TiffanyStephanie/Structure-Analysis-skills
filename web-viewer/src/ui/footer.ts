import type { ProjectSummaryModel } from "./projectSummary";
import { WEB_VIEWER_VERSION } from "../version";

export function createFooter(model: ProjectSummaryModel): HTMLElement {
  const footer = document.createElement("footer");
  footer.className = "app-footer";
  const hashes = Object.entries(WEB_VIEWER_VERSION.jsonShortHashes)
    .map(([name, hash]) => `${name}: ${hash}`)
    .join("; ");
  footer.innerHTML = `
    <span>Coordinates: X longitudinal, Y vertical, Z transverse.</span>
    <span>Visualization disclaimer: geometry and modal amplitudes are display-only and do not alter frozen analysis data.</span>
    <span>Web viewer version: ${WEB_VIEWER_VERSION.version}; Source tag: ${WEB_VIEWER_VERSION.sourceTag}; W4A source commit: ${WEB_VIEWER_VERSION.sourceCommit.slice(0, 12)}.</span>
    <span>Data status: ${WEB_VIEWER_VERSION.dataStatus}; Build date: ${WEB_VIEWER_VERSION.buildDate}; JSON hashes: ${hashes}.</span>
    <span>Build basis: ${model.releaseTag}; data status: ${model.dataStatus}.</span>
  `;
  return footer;
}
