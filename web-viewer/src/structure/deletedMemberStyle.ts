import { Color, LineBasicMaterial } from "three";

export const FRAME_COLOR = new Color("#1f6f8b");
export const TRUSS_COLOR = new Color("#d06b2c");
export const RETAINED_COMPARISON_COLOR = new Color("#9aa7b3");
export const DELETED_MEMBER_COLOR = new Color("#d11f3d");

export function createFrameMaterial(): LineBasicMaterial {
  return new LineBasicMaterial({ color: FRAME_COLOR, linewidth: 1 });
}

export function createTrussMaterial(): LineBasicMaterial {
  return new LineBasicMaterial({ color: TRUSS_COLOR, linewidth: 1 });
}

export function createRetainedComparisonMaterial(): LineBasicMaterial {
  return new LineBasicMaterial({ color: RETAINED_COMPARISON_COLOR, linewidth: 1 });
}

export function createDeletedMaterial(): LineBasicMaterial {
  return new LineBasicMaterial({ color: DELETED_MEMBER_COLOR, linewidth: 3 });
}
