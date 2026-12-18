# -*- coding: utf-8 -*-
"""知识检索：当前为精确查询 + 关键词匹配，后续可替换为向量检索。"""
from __future__ import annotations

from functools import lru_cache
from typing import Any

from app.knowledge.loader import KnowledgeData, load_knowledge
from app.knowledge.models import CompensationRule, PolicyDoc, ScriptDoc

RESOLUTION_STAGE_LABELS = {
    "rejected": "已驳回",
    "refunded": "已退款",
    "exchanged": "已换货",
    "repaired": "已维修",
    "cancelled": "已取消",
    "closed": "已关闭",
}


def _text_score(query: str, text: str) -> int:
    query = query.strip()
    if not query:
        return 0
    score = 10 if query in text else 0
    # 没有分词器时，用 2 字片段做一个廉价的匹配兜底
    compact = query.replace(" ", "")
    chunks = {compact[index:index + 2] for index in range(max(len(compact) - 1, 1))}
    score += sum(1 for chunk in chunks if chunk and chunk in text)
    return score


def _meta_contains(metadata: dict[str, Any], key: str, value: str | None) -> bool:
    if not value:
        return True
    raw = str(metadata.get(key, ""))
    if "全部" in raw or "any" in raw.lower():
        return True
    return value in raw


class KnowledgeRetriever:
    def __init__(self, data: KnowledgeData | None = None) -> None:
        self.data = data or load_knowledge()

    def get_policy(self, policy_ref: str | None) -> dict[str, Any] | None:
        if not policy_ref:
            return None
        doc = self.data.policy_index.get(policy_ref)
        if doc is None:
            # policy_ref 可能是“多个条款用 / 分隔”，取第一个命中的
            for part in policy_ref.split("/"):
                doc = self.data.policy_index.get(part.strip())
                if doc:
                    break
        return doc.as_dict() if doc else None

    def search_policies(
        self,
        query: str,
        *,
        problem_type: str | None = None,
        ticket_type: str | None = None,
        top_k: int = 5,
    ) -> list[dict[str, Any]]:
        ranked: list[tuple[int, PolicyDoc]] = []
        for doc in self.data.policies:
            if problem_type and not _meta_contains(doc.metadata, "problem_types", problem_type):
                continue
            if ticket_type and not _meta_contains(doc.metadata, "ticket_types", ticket_type):
                continue
            text = f"{doc.policy_ref} {doc.title} {doc.body}"
            score = _text_score(query, text)
            if score > 0:
                ranked.append((score, doc))
        ranked.sort(key=lambda item: item[0], reverse=True)
        return [doc.as_dict() for _, doc in ranked[:top_k]]

    @staticmethod
    def _scene_parts(script: ScriptDoc) -> list[str]:
        return [part.strip() for part in script.scene.split("/")]

    def get_script_by_id(self, script_id: str | None) -> dict[str, Any] | None:
        target = str(script_id or "").strip()
        if not target:
            return None
        for script in self.data.scripts:
            if script.script_id == target:
                return script.as_dict()
        return None

    def get_comfort_scripts(self) -> dict[str, dict[str, Any]]:
        """情绪安抚片段集：骨架、情绪开头、投诉对象安抚、收尾。"""
        return {
            script.script_id: script.as_dict()
            for script in self.data.scripts
            if str(script.metadata.get("comfort_role") or "").strip()
        }

    def get_script(
        self,
        problem_type: str | None,
        ticket_type: str | None,
        *,
        resolution: str | None = None,
        emotion: str | None = None,
        policy_ref: str | None = None,
        gate_verdict: str | None = None,
    ) -> dict[str, Any] | None:
        best: tuple[int, ScriptDoc] | None = None
        for script in self.data.scripts:
            parts = self._scene_parts(script)
            scene_problem = parts[0] if len(parts) > 0 else ""
            scene_ticket = parts[1] if len(parts) > 1 else ""
            scene_stage = parts[2] if len(parts) > 2 else ""

            score = 0
            script_gate = str(script.metadata.get("gate_verdict") or "").strip()
            if gate_verdict:
                if script_gate and script_gate not in {gate_verdict, "any", "通用"}:
                    continue
                if script_gate == gate_verdict:
                    score += 30

            if policy_ref and str(script.metadata.get("policy_ref", "")).strip() == policy_ref:
                score += 6
            if scene_problem == problem_type:
                score += 6
            elif scene_problem in {"通用", "any", ""}:
                score += 1
            else:
                score -= 4

            if scene_ticket == ticket_type:
                score += 6
            elif scene_ticket in {"any", "通用", ""}:
                score += 1
            else:
                score -= 4

            emotions = {
                item.strip().lower()
                for item in str(script.metadata.get("emotion", "")).split("/")
                if item.strip()
            }
            if emotion and emotion.lower() in emotions:
                score += 3
            elif "any" in emotions:
                score += 1

            script_resolution = str(script.metadata.get("resolution") or "").strip()
            if resolution:
                if script_resolution:
                    score += 6 if script_resolution == resolution else -4
                stage_label = RESOLUTION_STAGE_LABELS.get(resolution, "")
                if resolution in scene_stage or (stage_label and stage_label in scene_stage):
                    score += 3
            elif "建议阶段" in scene_stage:
                score += 1

            if script.script_id.startswith("SCR-COM-") and score < 6:
                score -= 1

            if best is None or score > best[0]:
                best = (score, script)

        if best is None or best[0] <= 0:
            return None
        return best[1].as_dict()

    def _compensation_matches(self, rule: CompensationRule, ticket_type: str | None, policy_ref: str | None) -> bool:
        if policy_ref:
            rule_refs = {
                part.strip()
                for part in str(rule.data.get("policy_ref", "")).split("/")
                if part.strip()
            }
            if policy_ref in rule_refs:
                return True
        scene_map = {
            "logistics": {"logistics_stale", "logistics_lost"},
            "repair": {"quality_repair"},
            "exchange": {"quality_damage"},
            "return_refund": {"quality_damage", "quality_out_of_warranty"},
            "refund_only": {"shipment_delay"},
        }
        return rule.scene in scene_map.get(ticket_type or "", set())

    def get_compensation(
        self,
        *,
        ticket_type: str | None = None,
        policy_ref: str | None = None,
    ) -> dict[str, Any] | None:
        candidates = [
            rule for rule in self.data.compensation
            if rule.status == "active" and self._compensation_matches(rule, ticket_type, policy_ref)
        ]
        if not candidates:
            return None
        return candidates[0].as_dict()

    def get_product_docs(self, product_ids: list[int]) -> list[dict[str, Any]]:
        index = self.data.product_index
        docs: list[dict[str, Any]] = []
        for product_id in product_ids:
            docs.extend(doc.as_dict() for doc in index.get(int(product_id), []))
        return docs

    def retrieve(
        self,
        *,
        classification: dict[str, Any],
        order_facts: dict[str, Any] | None = None,
        products: list[dict[str, Any]] | None = None,
        emotion: str | None = None,
    ) -> dict[str, Any]:
        ticket_type = classification.get("ticket_type")
        policy_ref = classification.get("policy_ref")
        policy = self.get_policy(policy_ref)
        script = self.get_script(
            classification.get("problem_type"),
            ticket_type,
            resolution=classification.get("resolution"),
            emotion=emotion,
            policy_ref=policy_ref,
        )
        compensation = self.get_compensation(ticket_type=ticket_type, policy_ref=policy_ref)
        product_ids = [
            int(product["product_id"])
            for product in (products or [])
            if product.get("product_id") is not None
        ]
        product_docs = self.get_product_docs(product_ids)

        warnings: list[str] = []
        if not policy and policy_ref:
            warnings.append(f"未找到政策条款：{policy_ref}")
        if not script:
            warnings.append(f"未找到场景话术：{classification.get('problem_type')} / {ticket_type}")

        citations = {
            "policy_ref": policy_ref,
            "policy_path": policy["path"] if policy else None,
            "script_id": script["script_id"] if script else None,
            "compensation_rule_id": compensation["rule_id"] if compensation else None,
            "product_ids": product_ids,
        }
        return {
            "policy": policy,
            "scripts": [script] if script else [],
            "compensation": compensation,
            "product_docs": product_docs,
            "citations": citations,
            "warnings": warnings,
        }


@lru_cache(maxsize=1)
def get_retriever() -> KnowledgeRetriever:
    return KnowledgeRetriever()


__all__ = ["KnowledgeRetriever", "get_retriever"]
