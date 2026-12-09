from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class PolicyDoc:
    policy_ref: str
    title: str
    body: str
    path: str
    metadata: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "policy_ref": self.policy_ref,
            "title": self.title,
            "body": self.body,
            "path": self.path,
            "metadata": self.metadata,
        }


@dataclass(frozen=True)
class ScriptDoc:
    script_id: str
    title: str
    scene: str
    template: str
    body: str
    path: str
    metadata: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "script_id": self.script_id,
            "title": self.title,
            "scene": self.scene,
            "template": self.template,
            "path": self.path,
            "metadata": self.metadata,
        }


@dataclass(frozen=True)
class CompensationRule:
    rule_id: str
    scene: str
    status: str
    data: dict[str, Any]
    path: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "rule_id": self.rule_id,
            "scene": self.scene,
            "status": self.status,
            "path": self.path,
            **self.data,
        }


@dataclass(frozen=True)
class ProductDoc:
    product_id: int
    title: str
    body: str
    path: str
    metadata: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "product_id": self.product_id,
            "title": self.title,
            "body": self.body,
            "path": self.path,
            "metadata": self.metadata,
        }


KnowledgeContext = dict[str, Any]
