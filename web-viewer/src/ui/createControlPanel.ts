import type { LoadedViewerData } from "../data/schema";
import { resolveM1ElementType } from "../structure/memberType";
import type { StructureVariantState, VariantCounts } from "../structure/structureVariants";
import { createLegend } from "./createLegend";

export interface ControlPanelCallbacks {
  onToggleNodes: (visible: boolean) => void;
  onToggleFrame: (visible: boolean) => void;
  onToggleTruss: (visible: boolean) => void;
  onToggleDeleted: (visible: boolean) => void;
  onToggleGrid: (visible: boolean) => void;
  onView: (view: "isometric" | "xy" | "xz" | "yz") => void;
  onFit: () => void;
  onReset: () => void;
}

export interface ControlPanel {
  element: HTMLElement;
  setVariantLabel: (variant: StructureVariantState, counts: VariantCounts) => void;
}

function checkbox(label: string, checked: boolean, onChange: (checked: boolean) => void): HTMLElement {
  const wrapper = document.createElement("label");
  wrapper.className = "toggle";
  const input = document.createElement("input");
  input.type = "checkbox";
  input.checked = checked;
  input.addEventListener("change", () => onChange(input.checked));
  wrapper.append(input, document.createTextNode(label));
  return wrapper;
}

function button(label: string, onClick: () => void): HTMLButtonElement {
  const element = document.createElement("button");
  element.type = "button";
  element.textContent = label;
  element.addEventListener("click", onClick);
  return element;
}

export function createControlPanel(data: LoadedViewerData, callbacks: ControlPanelCallbacks): ControlPanel {
  const frameCount = data.m1Members.filter((member) => resolveM1ElementType(member) === "FRAME3D").length;
  const trussCount = data.m1Members.filter((member) => resolveM1ElementType(member) === "TRUSS3D").length;

  const panel = document.createElement("aside");
  panel.className = "control-panel";
  panel.innerHTML = `
    <header>
      <p class="eyebrow">Current model: M1</p>
      <h1>Nianyuwan Bridge Structural Viewer</h1>
      <p class="variant-status" data-variant-status>State: M1 Structure</p>
    </header>
    <dl class="metrics">
      <div><dt>Nodes</dt><dd>${data.nodes.length}</dd></div>
      <div><dt>Members</dt><dd data-member-count>${data.m1Members.length}</dd></div>
      <div><dt>FRAME3D</dt><dd data-frame-count>${frameCount}</dd></div>
      <div><dt>TRUSS3D</dt><dd data-truss-count>${trussCount}</dd></div>
    </dl>
    <section>
      <h2>Coordinates</h2>
      <p>X: longitudinal bridge axis<br />Y: vertical axis<br />Z: transverse bridge axis</p>
    </section>
  `;

  const legendSection = document.createElement("section");
  const legendTitle = document.createElement("h2");
  legendTitle.textContent = "Legend";
  legendSection.append(legendTitle, createLegend());

  const toggleSection = document.createElement("section");
  const toggleTitle = document.createElement("h2");
  toggleTitle.textContent = "Visibility";
  toggleSection.append(
    toggleTitle,
    checkbox("Nodes", true, callbacks.onToggleNodes),
    checkbox("FRAME3D", true, callbacks.onToggleFrame),
    checkbox("TRUSS3D", true, callbacks.onToggleTruss),
    checkbox("Deleted members", true, callbacks.onToggleDeleted),
    checkbox("Grid", true, callbacks.onToggleGrid)
  );

  const viewSection = document.createElement("section");
  const viewTitle = document.createElement("h2");
  viewTitle.textContent = "Views";
  const viewButtons = document.createElement("div");
  viewButtons.className = "view-buttons";
  viewButtons.append(
    button("Isometric", () => callbacks.onView("isometric")),
    button("XY", () => callbacks.onView("xy")),
    button("XZ", () => callbacks.onView("xz")),
    button("YZ", () => callbacks.onView("yz")),
    button("Fit model", callbacks.onFit),
    button("Reset view", callbacks.onReset)
  );
  viewSection.append(viewTitle, viewButtons);

  panel.append(legendSection, toggleSection, viewSection);
  const setVariantLabel = (variant: StructureVariantState, counts: VariantCounts) => {
    const labels: Record<StructureVariantState, string> = {
      m1: "M1 Structure",
      final: "Final Structure",
      deleted: "Deleted Members",
      modal: "Modal Analysis"
    };
    panel.querySelector<HTMLElement>("[data-variant-status]")!.textContent =
      `State: ${labels[variant]}`;
    panel.querySelector<HTMLElement>("[data-member-count]")!.textContent = String(counts.members);
    panel.querySelector<HTMLElement>("[data-frame-count]")!.textContent = String(counts.frame);
    panel.querySelector<HTMLElement>("[data-truss-count]")!.textContent = String(counts.truss);
  };

  return { element: panel, setVariantLabel };
}
