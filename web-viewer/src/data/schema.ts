export type ElementType = "FRAME3D" | "TRUSS3D";

export interface NodeData {
  nodeId: number;
  x: number;
  y: number;
  z: number;
  isSupport: boolean;
  isLoadNode: boolean;
}

export interface MemberData {
  memberId: number;
  nodeI: number;
  nodeJ: number;
  elementType: ElementType;
  designGroup: string;
  sectionName: string;
  activeInM1: boolean;
  activeInFinal: boolean;
  deletedInFinal: boolean;
}

export interface StructureVariant {
  activeMemberCount: number;
  activeMemberIds: number[];
  deletedMemberIds?: number[];
}

export interface ModalNodeTranslation {
  nodeId: number;
  ux: number;
  uy: number;
  uz: number;
}

export interface ModalShape {
  mode: number;
  frequencyHz: number;
  classification: string;
  classificationDetail: {
    primary: string;
    secondary: string;
    confidence: string;
    resultHash: string;
    classificationHash: string;
  };
  normalization: "normalized modal shape, not actual displacement";
  nodeTranslations: ModalNodeTranslation[];
}

export interface ProjectSummary {
  m1MassKg: number;
  finalMassKg: number;
  reductionPercent: number;
  finalActiveMembers: number;
  deletedMemberIds: number[];
  modes: Array<{
    mode: number;
    frequencyHz: number;
    classification: string;
  }>;
}

export interface ProjectManifest {
  schemaVersion: number;
  project: string;
  stage: string;
  branch: string;
  head: string;
  tagCommits: Record<string, string>;
  sourceFiles: Record<string, string>;
  checkedFrozenFileHashes: Record<string, string>;
  outputHashes: Record<string, string>;
}

export interface StructuresData {
  coordinateSystem: {
    x: string;
    y: string;
    z: string;
  };
  variants: {
    m1: StructureVariant;
    final: StructureVariant;
  };
  members: MemberData[];
}

export interface LoadedProjectData {
  manifest: ProjectManifest;
  nodes: NodeData[];
  structures: StructuresData;
  modalShapes: ModalShape[];
  summary: ProjectSummary;
  nodeById: Map<number, NodeData>;
  memberById: Map<number, MemberData>;
}

export interface LoadedViewerData {
  manifest: ProjectManifest;
  nodes: NodeData[];
  structures: StructuresData;
  nodeById: Map<number, NodeData>;
  memberById: Map<number, MemberData>;
  m1Members: MemberData[];
}
