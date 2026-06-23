import type { ModalMetrics } from "../modal/modalTypes";

export interface ModalInfoPanel {
  element: HTMLElement;
  update: (metrics: ModalMetrics, ratio: number) => void;
  showError: (message: string) => void;
  clear: () => void;
}

export function createModalInfoPanel(): ModalInfoPanel {
  const element = document.createElement("section");
  element.className = "modal-info";

  const update = (metrics: ModalMetrics, ratio: number) => {
    const localization =
      metrics.shape.mode === 3 || metrics.shape.mode === 5
        ? "<p class=\"modal-warning\">该阶存在较明显局部化特征，显示结果应结合模态审计解释。</p>"
        : "";
    element.innerHTML = `
      <h2>Mode ${metrics.shape.mode}</h2>
      <dl class="results-list">
        <div><dt>Frequency</dt><dd>${metrics.shape.frequencyHz.toFixed(6)} Hz</dd></div>
        <div><dt>Classification</dt><dd>${metrics.shape.classification}</dd></div>
        <div><dt>Display ratio</dt><dd>${(ratio * 100).toFixed(0)}%</dd></div>
        <div><dt>Max modal translation</dt><dd>${metrics.phiMax.toExponential(6)}</dd></div>
        <div><dt>Max modal nodeId</dt><dd>${metrics.maxNodeId}</dd></div>
      </dl>
      <p>振型已经归一化，当前幅值仅为显示缩放，不代表实际动力位移。</p>
      ${localization}
    `;
  };

  const showError = (message: string) => {
    element.innerHTML = `<h2>Modal error</h2><p>${message}</p>`;
  };

  const clear = () => {
    element.innerHTML = "";
  };

  return { element, update, showError, clear };
}
