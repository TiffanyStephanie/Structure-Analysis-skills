import { PerspectiveCamera, Vector3 } from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import type { ModelBounds } from "../structure/modelBounds";

export function fitCameraToBounds(
  camera: PerspectiveCamera,
  controls: OrbitControls,
  bounds: ModelBounds,
  direction: Vector3
): void {
  const normalizedDirection = direction.clone().normalize();
  const fov = (camera.fov * Math.PI) / 180;
  const fitHeightDistance = bounds.radius / Math.sin(fov / 2);
  const fitWidthDistance = fitHeightDistance / Math.max(camera.aspect, 0.001);
  const distance = Math.max(fitHeightDistance, fitWidthDistance) * 1.25;

  camera.near = Math.max(distance / 1000, 0.01);
  camera.far = distance + bounds.radius * 8;
  camera.position.copy(bounds.center).add(normalizedDirection.multiplyScalar(distance));
  camera.lookAt(bounds.center);
  camera.updateProjectionMatrix();

  controls.target.copy(bounds.center);
  controls.update();
}
