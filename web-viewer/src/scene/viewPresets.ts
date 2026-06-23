import { PerspectiveCamera, Vector3 } from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { fitCameraToBounds } from "./fitCamera";
import type { ModelBounds } from "../structure/modelBounds";

export type ViewPreset = "isometric" | "xy" | "xz" | "yz";

export const VIEW_DIRECTIONS: Record<ViewPreset, Vector3> = {
  isometric: new Vector3(1.25, 0.85, 1.1),
  xy: new Vector3(0, 0, 1),
  xz: new Vector3(0, 1, 0),
  yz: new Vector3(1, 0, 0)
};

export function applyViewPreset(
  preset: ViewPreset,
  camera: PerspectiveCamera,
  controls: OrbitControls,
  bounds: ModelBounds
): void {
  camera.up.set(0, 1, 0);
  if (preset === "xz") {
    camera.up.set(0, 0, -1);
  }
  fitCameraToBounds(camera, controls, bounds, VIEW_DIRECTIONS[preset]);
}
