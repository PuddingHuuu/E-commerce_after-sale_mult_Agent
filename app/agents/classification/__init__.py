"""分类 Agent：问题理解 + 事实检索 + 规则工具编排。

包初始化时不导入子图，避免循环导入。
"""

__all__ = ["build_classification_graph"]


def __getattr__(name: str):
    if name == "build_classification_graph":
        from app.agents.classification.graph import build_classification_graph

        return build_classification_graph
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
