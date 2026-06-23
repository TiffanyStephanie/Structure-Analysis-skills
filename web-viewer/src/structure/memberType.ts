import type { ElementType, MemberData } from "../data/schema";

export function resolveM1ElementType(member: MemberData): ElementType {
  if (member.designGroup.startsWith("frame_")) {
    return "FRAME3D";
  }
  if (member.designGroup.startsWith("truss_")) {
    return "TRUSS3D";
  }
  return member.elementType;
}
