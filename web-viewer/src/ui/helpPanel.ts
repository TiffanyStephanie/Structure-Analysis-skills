export function createHelpPanel(): HTMLElement {
  const panel = document.createElement("section");
  panel.className = "help-panel";
  panel.innerHTML = `
    <h2>Notes</h2>
    <h3>Coordinate System</h3>
    <p>X: 纵桥向；Y: 竖向；Z: 横桥向。</p>
    <h3>Topology Comparison</h3>
    <p>红色或高亮构件表示任务二中删除的候选构件；最终结构保留86根构件。</p>
    <h3>Modal Animation</h3>
    <p>振型向量经过归一化；显示幅值仅用于视觉放大；动画速度不代表真实时间尺度；真实固有频率以面板数值为准。</p>
    <h3>Localized Modes</h3>
    <p>第3和第5阶存在较明显局部化特征；应结合模型离散、连接假定和模态审计理解；网页不对计算结果进行平滑或修正。</p>
    <h3>Course Basis</h3>
    <p>Q235，fy = 235 MPa；设计荷载为60 kN/节点；安全系数已体现在荷载组合中；强度判断不重复除以1.5。</p>
    <p>当前质量为理想化杆件理论钢材质量，不包含桥面、节点板、焊缝和附属设施。</p>
  `;
  return panel;
}
