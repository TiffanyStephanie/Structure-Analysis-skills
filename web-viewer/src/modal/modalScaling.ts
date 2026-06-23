import type { ModalShape, NodeData } from "../data/schema";
import type { ModalMetrics } from "./modalTypes";
import type { DisplayRatio } from "./modalTypes";

const PHI_TOLERANCE = 1e-14;

export function modalVectorByNode(shape: ModalShape): Map<number, { ux: number; uy: number; uz: number }> {
  const vectors = new Map<number, { ux: number; uy: number; uz: number }>();
  for (const translation of shape.nodeTranslations) {
    vectors.set(translation.nodeId, {
      ux: translation.ux,
      uy: translation.uy,
      uz: translation.uz
    });
  }
  return vectors;
}

export function calculateModalMetricsFromVectors(
  shape: ModalShape,
  nodes: NodeData[],
  bboxDiagonal: number,
  ratio: DisplayRatio,
  vectors: Map<number, { ux: number; uy: number; uz: number }>
): ModalMetrics {
  let phiMax = 0;
  let maxNodeId = nodes[0]?.nodeId ?? 0;

  for (const node of nodes) {
    const vector = vectors.get(node.nodeId);
    if (!vector) {
      throw new Error(`Mode ${shape.mode} is missing node ${node.nodeId}`);
    }
    const norm = Math.hypot(vector.ux, vector.uy, vector.uz);
    if (norm > phiMax) {
      phiMax = norm;
      maxNodeId = node.nodeId;
    }
  }

  if (phiMax <= PHI_TOLERANCE) {
    throw new Error(`Mode ${shape.mode} has near-zero modal translation`);
  }

  return {
    shape,
    phiMax,
    maxNodeId,
    scale: (ratio * bboxDiagonal) / phiMax
  };
}

export function calculateModalMetrics(
  shape: ModalShape,
  nodes: NodeData[],
  bboxDiagonal: number,
  ratio: DisplayRatio
): ModalMetrics {
  return calculateModalMetricsFromVectors(
    shape,
    nodes,
    bboxDiagonal,
    ratio,
    modalVectorByNode(shape)
  );
}
