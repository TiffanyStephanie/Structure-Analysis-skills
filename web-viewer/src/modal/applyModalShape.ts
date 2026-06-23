import { Vector3 } from "three";
import type { ModalShape, NodeData } from "../data/schema";
import type { DisplayRatio, ModalPhase } from "./modalTypes";
import { calculateModalMetrics, modalVectorByNode } from "./modalScaling";

export type ModalTranslationMap = Map<number, { ux: number; uy: number; uz: number }>;

export function writeDeformedNodePositionsForFactor(
  nodes: NodeData[],
  vectors: ModalTranslationMap,
  scale: number,
  phaseFactor: number,
  positions: Map<number, Vector3>
): void {
  for (const node of nodes) {
    const vector = vectors.get(node.nodeId);
    const position = positions.get(node.nodeId);
    if (!vector) {
      throw new Error(`Mode vector set is missing node ${node.nodeId}`);
    }
    if (!position) {
      throw new Error(`Modal position buffer is missing node ${node.nodeId}`);
    }
    position.set(
      node.x + phaseFactor * scale * vector.ux,
      node.y + phaseFactor * scale * vector.uy,
      node.z + phaseFactor * scale * vector.uz
    );
  }
}

export function writeDeformedNodePositionsAtPhase(
  nodes: NodeData[],
  vectors: ModalTranslationMap,
  scale: number,
  animationPhaseRadians: number,
  positions: Map<number, Vector3>
): void {
  writeDeformedNodePositionsForFactor(
    nodes,
    vectors,
    scale,
    Math.sin(animationPhaseRadians),
    positions
  );
}

export function deformedNodePositionsForFactor(
  nodes: NodeData[],
  shape: ModalShape,
  bboxDiagonal: number,
  phaseFactor: number,
  ratio: DisplayRatio
): Map<number, Vector3> {
  const metrics = calculateModalMetrics(shape, nodes, bboxDiagonal, ratio);
  const vectors = modalVectorByNode(shape);
  const positions = new Map<number, Vector3>();

  for (const node of nodes) {
    const vector = vectors.get(node.nodeId);
    if (!vector) {
      throw new Error(`Mode ${shape.mode} is missing node ${node.nodeId}`);
    }
    positions.set(
      node.nodeId,
      new Vector3(
        node.x + phaseFactor * metrics.scale * vector.ux,
        node.y + phaseFactor * metrics.scale * vector.uy,
        node.z + phaseFactor * metrics.scale * vector.uz
      )
    );
  }

  return positions;
}

export function deformedNodePositionsAtPhase(
  nodes: NodeData[],
  shape: ModalShape,
  bboxDiagonal: number,
  animationPhaseRadians: number,
  ratio: DisplayRatio
): Map<number, Vector3> {
  return deformedNodePositionsForFactor(
    nodes,
    shape,
    bboxDiagonal,
    Math.sin(animationPhaseRadians),
    ratio
  );
}

export function deformedNodePositions(
  nodes: NodeData[],
  shape: ModalShape,
  bboxDiagonal: number,
  phase: ModalPhase,
  ratio: DisplayRatio
): Map<number, Vector3> {
  return deformedNodePositionsForFactor(nodes, shape, bboxDiagonal, phase, ratio);
}
