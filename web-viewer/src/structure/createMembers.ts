import {
  BufferAttribute,
  BufferGeometry,
  Color,
  Group,
  LineSegments,
  Vector3
} from "three";
import type { MemberData, NodeData } from "../data/schema";
import {
  createDeletedMaterial,
  createFrameMaterial,
  createRetainedComparisonMaterial,
  createTrussMaterial
} from "./deletedMemberStyle";
import { resolveM1ElementType } from "./memberType";
import { DELETED_MEMBER_IDS, getVariantMemberSets } from "./structureVariants";

export interface MemberObjects {
  group: Group;
  frameLines: LineSegments;
  trussLines: LineSegments;
  finalFrameLines: LineSegments;
  finalTrussLines: LineSegments;
  retainedFrameLines: LineSegments;
  retainedTrussLines: LineSegments;
  deletedLines: LineSegments;
  frameCount: number;
  trussCount: number;
  finalFrameCount: number;
  finalTrussCount: number;
  deletedCount: number;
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

function coloredLineGeometryForMembers(
  members: MemberData[],
  nodeById: Map<number, NodeData>,
  deletedIds: Set<number>
): BufferGeometry {
  const positions: number[] = [];
  const colors: number[] = [];
  const retained = new Color("#9aa7b3");
  const deleted = new Color("#d11f3d");

  for (const member of members) {
    const nodeI = nodeById.get(member.nodeI);
    const nodeJ = nodeById.get(member.nodeJ);
    if (!nodeI || !nodeJ) {
      throw new Error(`Member ${member.memberId} references a missing endpoint node`);
    }
    const color = deletedIds.has(member.memberId) ? deleted : retained;
    positions.push(nodeI.x, nodeI.y, nodeI.z, nodeJ.x, nodeJ.y, nodeJ.z);
    colors.push(color.r, color.g, color.b, color.r, color.g, color.b);
  }

  const geometry = new BufferGeometry();
  geometry.setAttribute("position", new BufferAttribute(new Float32Array(positions), 3));
  geometry.setAttribute("color", new BufferAttribute(new Float32Array(colors), 3));
  return geometry;
}

export function createMembers(
  members: MemberData[],
  nodeById: Map<number, NodeData>
): MemberObjects {
  const group = new Group();
  group.name = "structure variant members";
  const sets = getVariantMemberSets(members);
  const deletedIds = new Set<number>(DELETED_MEMBER_IDS);

  const frameMembers = sets.m1Members.filter((member) => resolveM1ElementType(member) === "FRAME3D");
  const trussMembers = sets.m1Members.filter((member) => resolveM1ElementType(member) === "TRUSS3D");
  const finalFrameMembers = sets.finalMembers.filter(
    (member) => resolveM1ElementType(member) === "FRAME3D"
  );
  const finalTrussMembers = sets.finalMembers.filter(
    (member) => resolveM1ElementType(member) === "TRUSS3D"
  );
  const retainedFrameMembers = sets.retainedInFinalMembers.filter(
    (member) => resolveM1ElementType(member) === "FRAME3D"
  );
  const retainedTrussMembers = sets.retainedInFinalMembers.filter(
    (member) => resolveM1ElementType(member) === "TRUSS3D"
  );

  const frameLines = new LineSegments(
    lineGeometryForMembers(frameMembers, nodeById),
    createFrameMaterial()
  );
  frameLines.name = "FRAME3D members";

  const trussLines = new LineSegments(
    lineGeometryForMembers(trussMembers, nodeById),
    createTrussMaterial()
  );
  trussLines.name = "TRUSS3D members";

  const finalFrameLines = new LineSegments(
    lineGeometryForMembers(finalFrameMembers, nodeById),
    createFrameMaterial()
  );
  finalFrameLines.name = "Final FRAME3D members";
  finalFrameLines.visible = false;

  const finalTrussLines = new LineSegments(
    lineGeometryForMembers(finalTrussMembers, nodeById),
    createTrussMaterial()
  );
  finalTrussLines.name = "Final TRUSS3D members";
  finalTrussLines.visible = false;

  const retainedFrameLines = new LineSegments(
    coloredLineGeometryForMembers(retainedFrameMembers, nodeById, deletedIds),
    createRetainedComparisonMaterial()
  );
  retainedFrameLines.name = "Retained FRAME3D comparison members";
  retainedFrameLines.visible = false;

  const retainedTrussLines = new LineSegments(
    coloredLineGeometryForMembers(retainedTrussMembers, nodeById, deletedIds),
    createRetainedComparisonMaterial()
  );
  retainedTrussLines.name = "Retained TRUSS3D comparison members";
  retainedTrussLines.visible = false;

  const deletedLines = new LineSegments(
    coloredLineGeometryForMembers(sets.deletedMembers, nodeById, deletedIds),
    createDeletedMaterial()
  );
  deletedLines.name = "Deleted comparison members";
  deletedLines.visible = false;
  deletedLines.userData = {
    deletedMemberIds: sets.deletedMembers.map((member) => member.memberId)
  };

  for (const member of sets.deletedMembers) {
    group.userData[`member-${member.memberId}`] = {
      memberId: member.memberId,
      nodeI: member.nodeI,
      nodeJ: member.nodeJ
    };
  }

  group.add(
    frameLines,
    trussLines,
    finalFrameLines,
    finalTrussLines,
    retainedFrameLines,
    retainedTrussLines,
    deletedLines
  );

  for (const member of sets.m1Members) {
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
    finalFrameLines,
    finalTrussLines,
    retainedFrameLines,
    retainedTrussLines,
    deletedLines,
    frameCount: frameMembers.length,
    trussCount: trussMembers.length,
    finalFrameCount: finalFrameMembers.length,
    finalTrussCount: finalTrussMembers.length,
    deletedCount: sets.deletedMembers.length
  };
}
