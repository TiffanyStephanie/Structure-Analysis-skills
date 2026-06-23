import type { MemberData } from "../data/schema";
import { DELETED_MEMBER_GROUPS } from "../structure/structureVariants";

export interface MemberInfoPanel {
  element: HTMLElement;
  showDeletedInfo: (deletedMembers: MemberData[], onInspect: (member: MemberData) => void) => void;
  showMember: (member: MemberData) => void;
  clear: () => void;
}

export function createMemberInfoPanel(): MemberInfoPanel {
  const element = document.createElement("section");
  element.className = "member-info";

  const showDeletedInfo = (deletedMembers: MemberData[], onInspect: (member: MemberData) => void) => {
    element.innerHTML = `
      <h2>Deleted comparison</h2>
      <p>Deleted groups: ${DELETED_MEMBER_GROUPS}</p>
      <p>Deleted members: ${deletedMembers.map((member) => member.memberId).join(", ")}</p>
      <div class="member-chips" aria-label="Deleted member picker"></div>
    `;
    const chipContainer = element.querySelector<HTMLDivElement>(".member-chips");
    if (!chipContainer) {
      throw new Error("Deleted member chip container was not created");
    }
    for (const member of deletedMembers) {
      const chip = document.createElement("button");
      chip.type = "button";
      chip.className = "member-chip";
      chip.textContent = String(member.memberId);
      chip.dataset.memberId = String(member.memberId);
      chip.addEventListener("mouseenter", () => onInspect(member));
      chip.addEventListener("click", () => onInspect(member));
      chipContainer.append(chip);
    }
  };

  const showMember = (member: MemberData) => {
    element.innerHTML = `
      <h2>Deleted member</h2>
      <p>memberId: ${member.memberId}</p>
      <p>${member.designGroup}</p>
    `;
  };

  const clear = () => {
    element.innerHTML = "";
  };

  element.innerHTML = "";
  return { element, showDeletedInfo, showMember, clear };
}
