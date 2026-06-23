import type { StructureVariantState } from "../structure/structureVariants";

export type NavigationState = "overview" | StructureVariantState;

export interface Navigation {
  element: HTMLElement;
  setActive: (state: NavigationState) => void;
}

const LABELS: Record<NavigationState, string> = {
  overview: "Overview",
  m1: "M1 Structure",
  final: "Final Structure",
  deleted: "Deleted Members",
  modal: "Modal Analysis"
};

export function createNavigation(initialState: NavigationState, onChange: (state: NavigationState) => void): Navigation {
  const element = document.createElement("nav");
  element.className = "main-navigation";
  element.setAttribute("aria-label", "Main viewer sections");
  const buttons = new Map<NavigationState, HTMLButtonElement>();

  (Object.keys(LABELS) as NavigationState[]).forEach((state) => {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = LABELS[state];
    button.addEventListener("click", () => onChange(state));
    buttons.set(state, button);
    element.append(button);
  });

  const setActive = (state: NavigationState) => {
    for (const [key, button] of buttons) {
      button.classList.toggle("active", key === state);
      button.setAttribute("aria-current", key === state ? "page" : "false");
    }
  };

  setActive(initialState);
  return { element, setActive };
}
