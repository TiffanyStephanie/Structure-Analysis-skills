import type {
  LoadedProjectData,
  ModalShape,
  NodeData,
  ProjectManifest,
  ProjectSummary,
  StructuresData
} from "./schema";
import { validateProjectData } from "./validator";

async function loadJson<T>(path: string): Promise<T> {
  const response = await fetch(path, { cache: "no-store" });
  if (!response.ok) {
    throw new Error(`Failed to load ${path}: ${response.status} ${response.statusText}`);
  }
  return (await response.json()) as T;
}

export async function loadProjectData(): Promise<LoadedProjectData> {
  const [manifest, nodes, structures, modalShapes, summary] = await Promise.all([
    loadJson<ProjectManifest>("./data/project_manifest.json"),
    loadJson<NodeData[]>("./data/nodes.json"),
    loadJson<StructuresData>("./data/structures.json"),
    loadJson<ModalShape[]>("./data/modal_shapes.json"),
    loadJson<ProjectSummary>("./data/results_summary.json")
  ]);

  return validateProjectData(manifest, nodes, structures, modalShapes, summary);
}
