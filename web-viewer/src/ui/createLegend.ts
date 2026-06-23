export function createLegend(): HTMLElement {
  const legend = document.createElement("div");
  legend.className = "legend";
  legend.innerHTML = `
    <div><span class="swatch frame"></span>FRAME3D</div>
    <div><span class="swatch truss"></span>TRUSS3D</div>
    <div><span class="swatch retained"></span>Retained comparison</div>
    <div><span class="swatch deleted"></span>Deleted member</div>
    <div><span class="swatch node"></span>Node</div>
    <div><span class="swatch support"></span>Support</div>
    <div><span class="swatch load"></span>Load node</div>
  `;
  return legend;
}
