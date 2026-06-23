import type { LineSegments } from "three";
import type { StructureVariantState } from "./structureVariants";
import type { MemberObjects } from "./createMembers";

export interface LayerVisibilityState {
  frame: boolean;
  truss: boolean;
  deleted: boolean;
}

function setLineVisibility(line: LineSegments, visible: boolean): void {
  line.visible = visible;
}

export function updateStructureState(
  memberObjects: MemberObjects,
  variant: StructureVariantState,
  visibility: LayerVisibilityState
): void {
  setLineVisibility(memberObjects.frameLines, variant === "m1" && visibility.frame);
  setLineVisibility(memberObjects.trussLines, variant === "m1" && visibility.truss);
  setLineVisibility(memberObjects.finalFrameLines, variant === "final" && visibility.frame);
  setLineVisibility(memberObjects.finalTrussLines, variant === "final" && visibility.truss);
  setLineVisibility(memberObjects.retainedFrameLines, variant === "deleted" && visibility.frame);
  setLineVisibility(memberObjects.retainedTrussLines, variant === "deleted" && visibility.truss);
  setLineVisibility(
    memberObjects.deletedLines,
    variant === "deleted" && visibility.deleted && visibility.frame
  );
}
