export function annotateResponsiveState(root: HTMLElement): void {
  const update = () => {
    root.dataset.viewportWidth = String(window.innerWidth);
    root.dataset.compact = String(window.innerWidth < 900);
  };
  update();
  window.addEventListener("resize", update);
}
