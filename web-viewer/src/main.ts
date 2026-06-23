import { Vector3 } from "three";
import "./style.css";
import { loadProjectData } from "./data/loader";
import type { LoadedProjectData } from "./data/schema";

const app = document.querySelector<HTMLDivElement>("#app");

function renderLoaded(data: LoadedProjectData): void {
  const finalVariant = data.structures.variants.final;
  const m1Variant = data.structures.variants.m1;
  const bridgeExtent = data.nodes.reduce(
    (extent, node) => {
      extent.min.min(new Vector3(node.x, node.y, node.z));
      extent.max.max(new Vector3(node.x, node.y, node.z));
      return extent;
    },
    {
      min: new Vector3(Number.POSITIVE_INFINITY, Number.POSITIVE_INFINITY, Number.POSITIVE_INFINITY),
      max: new Vector3(Number.NEGATIVE_INFINITY, Number.NEGATIVE_INFINITY, Number.NEGATIVE_INFINITY)
    }
  );

  if (!app) {
    return;
  }

  app.innerHTML = `
    <section class="status-panel" aria-live="polite">
      <p class="eyebrow">W0 Data Contract</p>
      <h1>Structural visualization data loaded successfully.</h1>
      <dl class="metrics">
        <div>
          <dt>Nodes</dt>
          <dd>${data.nodeById.size}</dd>
        </div>
        <div>
          <dt>M1 Members</dt>
          <dd>${m1Variant.activeMemberCount}</dd>
        </div>
        <div>
          <dt>Final Members</dt>
          <dd>${finalVariant.activeMemberCount}</dd>
        </div>
        <div>
          <dt>Deleted Members</dt>
          <dd>${finalVariant.deletedMemberIds?.length ?? 0}</dd>
        </div>
        <div>
          <dt>Modes</dt>
          <dd>${data.modalShapes.length}</dd>
        </div>
      </dl>
      <p class="extent" aria-label="Coordinate extent">
        X ${bridgeExtent.min.x.toFixed(1)}-${bridgeExtent.max.x.toFixed(1)} m,
        Y ${bridgeExtent.min.y.toFixed(1)}-${bridgeExtent.max.y.toFixed(1)} m,
        Z ${bridgeExtent.min.z.toFixed(1)}-${bridgeExtent.max.z.toFixed(1)} m
      </p>
    </section>
  `;
}

function renderError(error: unknown): void {
  if (!app) {
    return;
  }

  const message = error instanceof Error ? error.message : String(error);
  app.innerHTML = `
    <section class="status-panel error" aria-live="assertive">
      <p class="eyebrow">W0 Data Contract</p>
      <h1>Structural visualization data failed validation.</h1>
      <p>${message}</p>
    </section>
  `;
}

loadProjectData().then(renderLoaded).catch(renderError);
