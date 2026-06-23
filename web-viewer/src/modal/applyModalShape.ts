import { Vector3 } from "three";
import type { ModalShape, NodeData } from "../data/schema";
import type { DisplayRatio, ModalPhase } from "./modalTypes";
import { calculateModalMetrics, modalVectorByNode } from "./modalScaling";

export function deformedNodePositions(
  nodes: NodeData[],
  shape: ModalShape,
  bboxDiagonal: number,
  phase: ModalPhase,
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
        node.x + phase * metrics.scale * vector.ux,
        node.y + phase * metrics.scale * vector.uy,
        node.z + phase * metrics.scale * vector.uz
      )
    );
  }

  return positions;
}
