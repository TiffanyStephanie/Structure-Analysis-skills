import type { ModalShape } from "../data/schema";
import type { DisplayRatio, ModalDisplayState, ModalPhase } from "./modalTypes";

export function createDefaultModalState(shapes: ModalShape[]): ModalDisplayState {
  if (shapes.length < 5) {
    throw new Error("Modal Analysis requires the first five modal shapes");
  }
  return {
    mode: shapes[0].mode,
    phase: 1,
    ratio: 0.02,
    showDeformed: true,
    showUndeformedOverlay: true
  };
}

export function updateMode(state: ModalDisplayState, mode: number): ModalDisplayState {
  return { ...state, mode };
}

export function updatePhase(state: ModalDisplayState, phase: ModalPhase): ModalDisplayState {
  return { ...state, phase };
}

export function updateRatio(state: ModalDisplayState, ratio: DisplayRatio): ModalDisplayState {
  return { ...state, ratio };
}
