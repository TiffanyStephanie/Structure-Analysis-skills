import type {
  LoadedProjectData,
  LoadedViewerData,
  MemberData,
  ModalShape,
  NodeData,
  ProjectManifest,
  ProjectSummary,
  StructuresData
} from "./schema";
import { resolveM1ElementType } from "../structure/memberType";

const EXPECTED_DELETED_MEMBERS = [17, 19, 22, 24, 41, 43, 46, 48];

function assert(condition: boolean, message: string): asserts condition {
  if (!condition) {
    throw new Error(message);
  }
}

function assertNumber(value: unknown, name: string): asserts value is number {
  assert(typeof value === "number" && Number.isFinite(value), `${name} must be a finite number`);
}

function assertString(value: unknown, name: string): asserts value is string {
  assert(typeof value === "string" && value.length > 0, `${name} must be a non-empty string`);
}

function validateNode(node: NodeData): void {
  assertNumber(node.nodeId, "nodeId");
  assertNumber(node.x, "x");
  assertNumber(node.y, "y");
  assertNumber(node.z, "z");
  assert(typeof node.isSupport === "boolean", "isSupport must be boolean");
  assert(typeof node.isLoadNode === "boolean", "isLoadNode must be boolean");
}

function validateMember(member: MemberData, nodeIds: Set<number>): void {
  assertNumber(member.memberId, "memberId");
  assertNumber(member.nodeI, "nodeI");
  assertNumber(member.nodeJ, "nodeJ");
  assert(member.elementType === "FRAME3D" || member.elementType === "TRUSS3D", "invalid elementType");
  assertString(member.designGroup, "designGroup");
  assertString(member.sectionName, "sectionName");
  assert(typeof member.activeInM1 === "boolean", "activeInM1 must be boolean");
  assert(typeof member.activeInFinal === "boolean", "activeInFinal must be boolean");
  assert(typeof member.deletedInFinal === "boolean", "deletedInFinal must be boolean");
  assert(nodeIds.has(member.nodeI), `member ${member.memberId} references missing nodeI`);
  assert(nodeIds.has(member.nodeJ), `member ${member.memberId} references missing nodeJ`);
}

function validateModalShape(shape: ModalShape, nodeIds: Set<number>): void {
  assertNumber(shape.mode, "mode");
  assertNumber(shape.frequencyHz, "frequencyHz");
  assertString(shape.classification, "classification");
  assert(
    shape.normalization === "normalized modal shape, not actual displacement",
    "modal shape normalization note is missing"
  );
  assert(shape.nodeTranslations.length === 29, `mode ${shape.mode} must cover 29 nodes`);

  const coveredNodeIds = new Set<number>();
  for (const translation of shape.nodeTranslations) {
    assertNumber(translation.nodeId, "modal nodeId");
    assertNumber(translation.ux, "ux");
    assertNumber(translation.uy, "uy");
    assertNumber(translation.uz, "uz");
    assert(nodeIds.has(translation.nodeId), `mode ${shape.mode} references missing node`);
    assert(!coveredNodeIds.has(translation.nodeId), `mode ${shape.mode} repeats a node`);
    coveredNodeIds.add(translation.nodeId);
  }
}

export function validateProjectData(
  manifest: ProjectManifest,
  nodes: NodeData[],
  structures: StructuresData,
  modalShapes: ModalShape[],
  summary: ProjectSummary
): LoadedProjectData {
  assert(manifest.schemaVersion === 1, "unsupported manifest schema");
  assert(nodes.length === 29, "nodes.json must contain 29 nodes");

  const nodeById = new Map<number, NodeData>();
  for (const node of nodes) {
    validateNode(node);
    assert(!nodeById.has(node.nodeId), `duplicate nodeId ${node.nodeId}`);
    nodeById.set(node.nodeId, node);
  }

  const memberById = new Map<number, MemberData>();
  const nodeIds = new Set(nodeById.keys());
  for (const member of structures.members) {
    validateMember(member, nodeIds);
    assert(!memberById.has(member.memberId), `duplicate memberId ${member.memberId}`);
    memberById.set(member.memberId, member);
  }

  const m1ActiveCount = structures.members.filter((member) => member.activeInM1).length;
  const finalActiveCount = structures.members.filter((member) => member.activeInFinal).length;
  const deletedMembers = structures.members
    .filter((member) => member.deletedInFinal)
    .map((member) => member.memberId)
    .sort((left, right) => left - right);

  assert(m1ActiveCount === 94, "M1 active member count must be 94");
  assert(finalActiveCount === 86, "final active member count must be 86");
  assert(
    JSON.stringify(deletedMembers) === JSON.stringify(EXPECTED_DELETED_MEMBERS),
    "deleted member set does not match the frozen final topology"
  );

  assert(modalShapes.length === 5, "modal_shapes.json must contain five modes");
  for (const shape of modalShapes) {
    validateModalShape(shape, nodeIds);
  }

  assert(summary.m1MassKg === 3697.3522012636263, "unexpected M1 mass");
  assert(summary.finalMassKg === 3313.8659282334884, "unexpected final mass");
  assert(summary.reductionPercent === 10.371916223258163, "unexpected reduction percent");
  assert(summary.finalActiveMembers === 86, "unexpected final active member count");

  return {
    manifest,
    nodes,
    structures,
    modalShapes,
    summary,
    nodeById,
    memberById
  };
}

export function validateViewerData(
  manifest: ProjectManifest,
  nodes: NodeData[],
  structures: StructuresData
): LoadedViewerData {
  assert(manifest.schemaVersion === 1, "unsupported manifest schema");
  assert(nodes.length === 29, "nodes.json must contain 29 nodes");

  const nodeById = new Map<number, NodeData>();
  for (const node of nodes) {
    validateNode(node);
    assert(!nodeById.has(node.nodeId), `duplicate nodeId ${node.nodeId}`);
    nodeById.set(node.nodeId, node);
  }

  const memberById = new Map<number, MemberData>();
  const nodeIds = new Set(nodeById.keys());
  for (const member of structures.members) {
    validateMember(member, nodeIds);
    assert(!memberById.has(member.memberId), `duplicate memberId ${member.memberId}`);
    memberById.set(member.memberId, member);
  }

  const m1Members = structures.members.filter((member) => member.activeInM1);
  const frameCount = m1Members.filter((member) => resolveM1ElementType(member) === "FRAME3D").length;
  const trussCount = m1Members.filter((member) => resolveM1ElementType(member) === "TRUSS3D").length;

  assert(m1Members.length === 94, "M1 active member count must be 94");
  assert(frameCount === 74, "M1 FRAME3D count must be 74");
  assert(trussCount === 20, "M1 TRUSS3D count must be 20");

  return {
    manifest,
    nodes,
    structures,
    nodeById,
    memberById,
    m1Members
  };
}
