import {
  Color,
  Group,
  Mesh,
  MeshStandardMaterial,
  SphereGeometry,
  Vector3
} from "three";
import type { NodeData } from "../data/schema";

export interface NodeObjects {
  group: Group;
  count: number;
}

const NODE_RADIUS = 0.13;

function materialForNode(node: NodeData): MeshStandardMaterial {
  if (node.isSupport) {
    return new MeshStandardMaterial({ color: new Color("#d64545"), roughness: 0.55 });
  }
  if (node.isLoadNode) {
    return new MeshStandardMaterial({ color: new Color("#d8a523"), roughness: 0.5 });
  }
  return new MeshStandardMaterial({ color: new Color("#202936"), roughness: 0.45 });
}

export function createNodes(nodes: NodeData[]): NodeObjects {
  const group = new Group();
  group.name = "M1 nodes";

  for (const node of nodes) {
    const mesh = new Mesh(new SphereGeometry(NODE_RADIUS, 18, 12), materialForNode(node));
    mesh.name = `node-${node.nodeId}`;
    mesh.position.copy(new Vector3(node.x, node.y, node.z));
    mesh.userData = { nodeId: node.nodeId };
    group.add(mesh);
  }

  return { group, count: nodes.length };
}
