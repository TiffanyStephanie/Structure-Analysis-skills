import { AmbientLight, DirectionalLight, GridHelper, Scene, AxesHelper, Color } from "three";
import type { ModelBounds } from "../structure/modelBounds";

export interface SceneObjects {
  scene: Scene;
  axes: AxesHelper;
  grid: GridHelper;
}

export function createScene(bounds: ModelBounds): SceneObjects {
  const scene = new Scene();
  scene.background = new Color("#f4f6f8");

  const ambientLight = new AmbientLight("#ffffff", 0.72);
  const directionalLight = new DirectionalLight("#ffffff", 1.15);
  directionalLight.position.set(
    bounds.center.x + bounds.size.x,
    bounds.center.y + bounds.size.y * 1.7 + 8,
    bounds.center.z + bounds.size.z + 8
  );

  const axes = new AxesHelper(Math.max(bounds.size.x, bounds.size.y, bounds.size.z) * 0.35);
  axes.position.copy(bounds.center);

  const gridSize = Math.max(bounds.size.x, bounds.size.z, 8) * 1.25;
  const grid = new GridHelper(gridSize, 24, "#9aa7b3", "#d5dde5");
  grid.position.set(bounds.center.x, bounds.box.min.y, bounds.center.z);

  scene.add(ambientLight, directionalLight, axes, grid);
  return { scene, axes, grid };
}
