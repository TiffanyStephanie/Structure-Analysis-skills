import {
  BufferAttribute,
  BufferGeometry,
  Color,
  Group,
  LineBasicMaterial,
  LineSegments,
  Vector3
} from "three";
import type { MemberData, NodeData } from "../data/schema";
import { resolveM1ElementType } from "./memberType";

export interface MemberObjects {
  group: Group;
  frameLines: LineSegments;
  trussLines: LineSegments;
  frameCount: number;
  trussCount: number;
}

function lineGeometryForMembers(members: MemberData[], nodeById: Map<number, NodeData>): BufferGeometry {
  const positions: number[] = [];

  for (const member of members) {
    const nodeI = nodeById.get(member.nodeI);
    const nodeJ = nodeById.get(member.nodeJ);
    if (!nodeI || !nodeJ) {
      throw new Error(`Member ${member.memberId} references a missing endpoint node`);
    }

    positions.push(nodeI.x, nodeI.y, nodeI.z, nodeJ.x, nodeJ.y, nodeJ.z);
  }

  const geometry = new BufferGeometry();
  geometry.setAttribute("position", new BufferAttribute(new Float32Array(positions), 3));
  return geometry;
}

export function createMembers(
  members: MemberData[],
  nodeById: Map<number, NodeData>
): MemberObjects {
  const group = new Group();
  group.name = "M1 active members";

  const frameMembers = members.filter((member) => resolveM1ElementType(member) === "FRAME3D");
  const trussMembers = members.filter((member) => resolveM1ElementType(member) === "TRUSS3D");

  const frameLines = new LineSegments(
    lineGeometryForMembers(frameMembers, nodeById),
    new LineBasicMaterial({ color: new Color("#1f6f8b"), linewidth: 1 })
  );
  frameLines.name = "FRAME3D members";

  const trussLines = new LineSegments(
    lineGeometryForMembers(trussMembers, nodeById),
    new LineBasicMaterial({ color: new Color("#d06b2c"), linewidth: 1 })
  );
  trussLines.name = "TRUSS3D members";

  group.add(frameLines, trussLines);

  for (const member of members) {
    const nodeI = nodeById.get(member.nodeI);
    const nodeJ = nodeById.get(member.nodeJ);
    if (!nodeI || !nodeJ) {
      throw new Error(`Member ${member.memberId} endpoint lookup failed`);
    }
    const start = new Vector3(nodeI.x, nodeI.y, nodeI.z);
    const end = new Vector3(nodeJ.x, nodeJ.y, nodeJ.z);
    if (!start.equals(new Vector3(nodeI.x, nodeI.y, nodeI.z))) {
      throw new Error(`Member ${member.memberId} start endpoint changed`);
    }
    if (!end.equals(new Vector3(nodeJ.x, nodeJ.y, nodeJ.z))) {
      throw new Error(`Member ${member.memberId} end endpoint changed`);
    }
  }

  return {
    group,
    frameLines,
    trussLines,
    frameCount: frameMembers.length,
    trussCount: trussMembers.length
  };
}
