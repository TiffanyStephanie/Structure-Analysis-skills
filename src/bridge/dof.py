"""Selective degree-of-freedom mapping for the mixed frame-truss model."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

TRANSLATIONS = ("UX", "UY", "UZ")
ROTATIONS = ("RX", "RY", "RZ")
FRAME_DOF_NAMES = TRANSLATIONS + ROTATIONS


@dataclass(frozen=True)
class DofMap:
    node_dofs: dict[int, dict[str, int]]
    frame_nodes: frozenset[int]
    ndof: int

    @classmethod
    def from_model(cls, model: dict[str, Any]) -> DofMap:
        frame_nodes = frozenset(
            node_id
            for element in model["elements"]
            if element["element_family"] == "FRAME3D"
            for node_id in (element["n1"], element["n2"])
        )
        node_dofs: dict[int, dict[str, int]] = {}
        counter = 0
        for node in sorted(model["nodes"], key=lambda item: item["id"]):
            names = FRAME_DOF_NAMES if node["id"] in frame_nodes else TRANSLATIONS
            node_dofs[node["id"]] = {}
            for name in names:
                node_dofs[node["id"]][name] = counter
                counter += 1
        return cls(node_dofs=node_dofs, frame_nodes=frame_nodes, ndof=counter)

    def translations(self, node_id: int) -> tuple[int, int, int]:
        return tuple(self.node_dofs[node_id][name] for name in TRANSLATIONS)

    def frame_element_dofs(self, n1: int, n2: int) -> tuple[int, ...]:
        return tuple(
            self.node_dofs[node_id][name]
            for node_id in (n1, n2)
            for name in FRAME_DOF_NAMES
        )

    def truss_element_dofs(self, n1: int, n2: int) -> tuple[int, ...]:
        return self.translations(n1) + self.translations(n2)

    def constrained_dofs(self, supports: dict[str, Any]) -> tuple[int, ...]:
        constrained: set[int] = set()
        for support in supports.values():
            for node_id in support["nodes"]:
                for name in support["restrained_dofs"]:
                    if name not in self.node_dofs[node_id]:
                        raise ValueError(f"Node {node_id} has no {name} DOF to restrain")
                    constrained.add(self.node_dofs[node_id][name])
        return tuple(sorted(constrained))
