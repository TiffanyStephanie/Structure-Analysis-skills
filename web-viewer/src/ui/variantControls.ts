import type { StructureVariantState } from "../structure/structureVariants";

export interface VariantControls {
  element: HTMLElement;
  setActiveVariant: (variant: StructureVariantState) => void;
}

const LABELS: Record<StructureVariantState, string> = {
  m1: "M1 Structure",
  final: "Final Structure",
  deleted: "Deleted Members",
  modal: "Modal Analysis"
};

export function createVariantControls(
  initialVariant: StructureVariantState,
  onChange: (variant: StructureVariantState) => void
): VariantControls {
  const section = document.createElement("section");
  const title = document.createElement("h2");
  title.textContent = "Structure states";
  const buttons = document.createElement("div");
  buttons.className = "variant-buttons";

  const buttonByVariant = new Map<StructureVariantState, HTMLButtonElement>();
  (Object.keys(LABELS) as StructureVariantState[]).forEach((variant) => {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = LABELS[variant];
    button.addEventListener("click", () => onChange(variant));
    buttonByVariant.set(variant, button);
    buttons.append(button);
  });

  const setActiveVariant = (variant: StructureVariantState) => {
    for (const [key, button] of buttonByVariant) {
      button.classList.toggle("active", key === variant);
      button.setAttribute("aria-pressed", String(key === variant));
    }
  };

  section.append(title, buttons);
  setActiveVariant(initialVariant);
  return { element: section, setActiveVariant };
}
