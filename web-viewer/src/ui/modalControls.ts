import type { DisplayRatio, ModalPhase } from "../modal/modalTypes";

export interface ModalControlCallbacks {
  onMode: (mode: number) => void;
  onPhase: (phase: ModalPhase) => void;
  onRatio: (ratio: DisplayRatio) => void;
  onToggleDeformed: (visible: boolean) => void;
  onToggleOverlay: (visible: boolean) => void;
}

function button(label: string, onClick: () => void): HTMLButtonElement {
  const element = document.createElement("button");
  element.type = "button";
  element.textContent = label;
  element.addEventListener("click", onClick);
  return element;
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

export function createModalControls(callbacks: ModalControlCallbacks): HTMLElement {
  const section = document.createElement("section");
  section.className = "modal-controls";
  section.innerHTML = "<h2>Modal controls</h2>";

  const modes = document.createElement("div");
  modes.className = "view-buttons";
  [1, 2, 3, 4, 5].forEach((mode) => modes.append(button(`Mode ${mode}`, () => callbacks.onMode(mode))));

  const phases = document.createElement("div");
  phases.className = "view-buttons";
  phases.append(
    button("Negative", () => callbacks.onPhase(-1)),
    button("Undeformed", () => callbacks.onPhase(0)),
    button("Positive", () => callbacks.onPhase(1))
  );

  const ratios = document.createElement("div");
  ratios.className = "view-buttons";
  [
    ["1%", 0.01],
    ["2%", 0.02],
    ["3%", 0.03],
    ["5%", 0.05]
  ].forEach(([label, ratio]) =>
    ratios.append(button(String(label), () => callbacks.onRatio(ratio as DisplayRatio)))
  );

  section.append(
    modes,
    phases,
    ratios,
    checkbox("Deformed structure", true, callbacks.onToggleDeformed),
    checkbox("Undeformed overlay", true, callbacks.onToggleOverlay)
  );
  return section;
}
