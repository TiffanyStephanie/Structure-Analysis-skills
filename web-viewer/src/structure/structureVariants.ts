import type { MemberData } from "../data/schema";
import { resolveM1ElementType } from "./memberType";

export type StructureVariantState = "m1" | "final" | "deleted" | "modal";

export const DELETED_MEMBER_IDS = [17, 19, 22, 24, 41, 43, 46, 48] as const;
export const DELETED_MEMBER_GROUPS = "RED_XZ_01 + RED_XZ_03";

export interface VariantMemberSets {
  m1Members: MemberData[];
  finalMembers: MemberData[];
  deletedMembers: MemberData[];
  retainedInFinalMembers: MemberData[];
}

export interface VariantCounts {
  members: number;
  frame: number;
  truss: number;
  deleted: number;
}

function byMemberId(left: MemberData, right: MemberData): number {
  return left.memberId - right.memberId;
}

export function getVariantMemberSets(members: MemberData[]): VariantMemberSets {
  const deletedIds = new Set<number>(DELETED_MEMBER_IDS);
  const m1Members = members.filter((member) => member.activeInM1).sort(byMemberId);
  const finalMembers = members.filter((member) => member.activeInFinal).sort(byMemberId);
  const deletedMembers = m1Members.filter((member) => deletedIds.has(member.memberId)).sort(byMemberId);
  const retainedInFinalMembers = m1Members
    .filter((member) => !deletedIds.has(member.memberId))
    .sort(byMemberId);

  return { m1Members, finalMembers, deletedMembers, retainedInFinalMembers };
}

export function membersForVariant(sets: VariantMemberSets, variant: StructureVariantState): MemberData[] {
  if (variant === "final") {
    return sets.finalMembers;
  }
  if (variant === "modal") {
    return sets.finalMembers;
  }
  return sets.m1Members;
}

export function countVariantMembers(
  sets: VariantMemberSets,
  variant: StructureVariantState
): VariantCounts {
  const members = membersForVariant(sets, variant);
  return {
    members: members.length,
    frame: members.filter((member) => resolveM1ElementType(member) === "FRAME3D").length,
    truss: members.filter((member) => resolveM1ElementType(member) === "TRUSS3D").length,
    deleted: variant === "deleted" ? sets.deletedMembers.length : 0
  };
}

export function validateVariantSets(sets: VariantMemberSets): void {
  const deletedIds = sets.deletedMembers.map((member) => member.memberId);
  const expectedDeletedIds = [...DELETED_MEMBER_IDS];

  if (sets.m1Members.length !== 94) {
    throw new Error(`Expected 94 M1 members, got ${sets.m1Members.length}`);
  }
  if (sets.finalMembers.length !== 86) {
    throw new Error(`Expected 86 final members, got ${sets.finalMembers.length}`);
  }
  if (JSON.stringify(deletedIds) !== JSON.stringify(expectedDeletedIds)) {
    throw new Error(`Deleted member set mismatch: ${deletedIds.join(", ")}`);
  }
  if (sets.finalMembers.length + sets.deletedMembers.length !== sets.m1Members.length) {
    throw new Error("Final and deleted members do not reconstruct the M1 member count");
  }
}
