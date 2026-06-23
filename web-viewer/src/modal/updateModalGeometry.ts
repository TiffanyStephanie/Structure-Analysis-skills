import { BufferAttribute, BufferGeometry, Color, Group, LineBasicMaterial, LineSegments } from "three";
import type { MemberData, NodeData } from "../data/schema";
import { resolveM1ElementType } from "../structure/memberType";

export interface ModalObjects {
  group: Group;
  deformedFrameLines: LineSegments;
  deformedTrussLines: LineSegments;
  undeformedOverlay: LineSegments;
  finalFrameCount: number;
  finalTrussCount: number;
}

function geometryForMembers(
  members: MemberData[],
  positionsByNode: Map<number, { x: number; y: number; z: number }>
): BufferGeometry {
  const positions: number[] = [];
  for (const member of members) {
    const nodeI = positionsByNode.get(member.nodeI);
    const nodeJ = positionsByNode.get(member.nodeJ);
    if (!nodeI || !nodeJ) {
      throw new Error(`Member ${member.memberId} references a missing modal endpoint`);
    }
    positions.push(nodeI.x, nodeI.y, nodeI.z, nodeJ.x, nodeJ.y, nodeJ.z);
  }
  const geometry = new BufferGeometry();
  geometry.setAttribute("position", new BufferAttribute(new Float32Array(positions), 3));
  return geometry;
}

function updateGeometry(
  line: LineSegments,
  members: MemberData[],
  positionsByNode: Map<number, { x: number; y: number; z: number }>
): void {
  const attribute = line.geometry.getAttribute("position") as BufferAttribute;
  const values = attribute.array;
  let offset = 0;
  for (const member of members) {
    const nodeI = positionsByNode.get(member.nodeI);
    const nodeJ = positionsByNode.get(member.nodeJ);
    if (!nodeI || !nodeJ) {
      throw new Error(`Member ${member.memberId} references a missing modal endpoint`);
    }
    values[offset] = nodeI.x;
    values[offset + 1] = nodeI.y;
    values[offset + 2] = nodeI.z;
    values[offset + 3] = nodeJ.x;
    values[offset + 4] = nodeJ.y;
    values[offset + 5] = nodeJ.z;
    offset += 6;
  }
  attribute.needsUpdate = true;
  line.geometry.computeBoundingSphere();
}

export function createModalObjects(
  finalMembers: MemberData[],
  originalPositions: Map<number, NodeData>
): ModalObjects {
  const group = new Group();
  group.name = "Modal Analysis";
  group.visible = false;
  const frameMembers = finalMembers.filter((member) => resolveM1ElementType(member) === "FRAME3D");
  const trussMembers = finalMembers.filter((member) => resolveM1ElementType(member) === "TRUSS3D");

  const deformedFrameLines = new LineSegments(
    geometryForMembers(frameMembers, originalPositions),
    new LineBasicMaterial({ color: new Color("#1f6f8b"), linewidth: 1 })
  );
  const deformedTrussLines = new LineSegments(
    geometryForMembers(trussMembers, originalPositions),
    new LineBasicMaterial({ color: new Color("#d06b2c"), linewidth: 1 })
  );
  const undeformedOverlay = new LineSegments(
    geometryForMembers(finalMembers, originalPositions),
    new LineBasicMaterial({ color: new Color("#7f8c99"), transparent: true, opacity: 0.28 })
  );

  group.add(undeformedOverlay, deformedFrameLines, deformedTrussLines);
  return {
    group,
    deformedFrameLines,
    deformedTrussLines,
    undeformedOverlay,
    finalFrameCount: frameMembers.length,
    finalTrussCount: trussMembers.length
  };
}

export function updateModalGeometry(
  modalObjects: ModalObjects,
  finalMembers: MemberData[],
  positionsByNode: Map<number, { x: number; y: number; z: number }>,
  showFrame: boolean,
  showTruss: boolean,
  showDeformed: boolean,
  showUndeformedOverlay: boolean
): void {
  const frameMembers = finalMembers.filter((member) => resolveM1ElementType(member) === "FRAME3D");
  const trussMembers = finalMembers.filter((member) => resolveM1ElementType(member) === "TRUSS3D");

  updateGeometry(modalObjects.deformedFrameLines, frameMembers, positionsByNode);
  updateGeometry(modalObjects.deformedTrussLines, trussMembers, positionsByNode);
  modalObjects.deformedFrameLines.visible = showDeformed && showFrame;
  modalObjects.deformedTrussLines.visible = showDeformed && showTruss;
  modalObjects.undeformedOverlay.visible = showUndeformedOverlay;
}
