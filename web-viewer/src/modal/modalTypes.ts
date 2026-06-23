import type { ModalShape } from "../data/schema";

export type ModalPhase = -1 | 0 | 1;
export type DisplayRatio = 0.01 | 0.02 | 0.03 | 0.05;

export interface ModalDisplayState {
  mode: number;
  phase: ModalPhase;
  ratio: DisplayRatio;
  showDeformed: boolean;
  showUndeformedOverlay: boolean;
}

export interface ModalMetrics {
  shape: ModalShape;
  phiMax: number;
  maxNodeId: number;
  scale: number;
}
