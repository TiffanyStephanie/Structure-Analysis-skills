import { Box3, Vector3 } from "three";
import type { NodeData } from "../data/schema";

export interface ModelBounds {
  box: Box3;
  center: Vector3;
  size: Vector3;
  radius: number;
}

export function calculateModelBounds(nodes: NodeData[]): ModelBounds {
  const box = new Box3();

  for (const node of nodes) {
    box.expandByPoint(new Vector3(node.x, node.y, node.z));
  }

  if (box.isEmpty()) {
    throw new Error("Cannot compute model bounds from an empty node set");
  }

  const center = new Vector3();
  const size = new Vector3();
  box.getCenter(center);
  box.getSize(size);

  const radius = Math.max(size.length() * 0.5, 1);
  if (![center.x, center.y, center.z, size.x, size.y, size.z, radius].every(Number.isFinite)) {
    throw new Error("Model bounds contain non-finite values");
  }

  return { box, center, size, radius };
}
