import { PerspectiveCamera, WebGLRenderer, Vector3 } from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";

export function createControls(
  camera: PerspectiveCamera,
  renderer: WebGLRenderer,
  target: Vector3
): OrbitControls {
  const controls = new OrbitControls(camera, renderer.domElement);
  controls.target.copy(target);
  controls.enableDamping = true;
  controls.dampingFactor = 0.08;
  controls.screenSpacePanning = false;
  controls.update();
  return controls;
}
