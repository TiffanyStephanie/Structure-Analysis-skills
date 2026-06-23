import { PerspectiveCamera } from "three";
import type { ModelBounds } from "../structure/modelBounds";

export function createCamera(container: HTMLElement, bounds: ModelBounds): PerspectiveCamera {
  const aspect = container.clientWidth / Math.max(container.clientHeight, 1);
  const camera = new PerspectiveCamera(45, aspect, Math.max(bounds.radius / 100, 0.01), bounds.radius * 100);
  camera.up.set(0, 1, 0);
  return camera;
}
