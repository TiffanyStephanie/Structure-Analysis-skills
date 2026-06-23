import type { LoadedViewerData, MemberData, ModalShape, ProjectSummary } from "../data/schema";
import { resolveM1ElementType } from "../structure/memberType";
import { WEB_VIEWER_VERSION } from "../version";
import type { VariantMemberSets } from "../structure/structureVariants";

export interface ProjectSummaryModel {
  projectName: string;
  dataStatus: "Frozen results";
  releaseTag: string;
  sourceElementRecords: number;
  nodeCount: number;
  m1Members: number;
  m1Frame: number;
  m1Truss: number;
  finalMembers: number;
  finalFrame: number;
  finalTruss: number;
  deletedMemberIds: number[];
  m1MassKg: number;
  finalMassKg: number;
  massReductionKg: number;
  reductionPercent: number;
  modes: Array<{ mode: number; frequencyHz: number; classification: string }>;
}

function countType(members: MemberData[], type: "FRAME3D" | "TRUSS3D"): number {
  return members.filter((member) => resolveM1ElementType(member) === type).length;
}

export function createProjectSummaryModel(
  data: LoadedViewerData,
  summary: ProjectSummary,
  modalShapes: ModalShape[],
  variantSets: VariantMemberSets
): ProjectSummaryModel {
  const m1Members = variantSets.m1Members;
  const finalMembers = variantSets.finalMembers;
  return {
    projectName: "Nianyuwan Bridge Structural Viewer",
    dataStatus: "Frozen results",
    releaseTag: WEB_VIEWER_VERSION.sourceTag,
    sourceElementRecords: data.structures.members.length,
    nodeCount: data.nodes.length,
    m1Members: m1Members.length,
    m1Frame: countType(m1Members, "FRAME3D"),
    m1Truss: countType(m1Members, "TRUSS3D"),
    finalMembers: finalMembers.length,
    finalFrame: countType(finalMembers, "FRAME3D"),
    finalTruss: countType(finalMembers, "TRUSS3D"),
    deletedMemberIds: [...summary.deletedMemberIds],
    m1MassKg: summary.m1MassKg,
    finalMassKg: summary.finalMassKg,
    massReductionKg: summary.m1MassKg - summary.finalMassKg,
    reductionPercent: summary.reductionPercent,
    modes: modalShapes.map((shape) => ({
      mode: shape.mode,
      frequencyHz: shape.frequencyHz,
      classification: shape.classification
    }))
  };
}
