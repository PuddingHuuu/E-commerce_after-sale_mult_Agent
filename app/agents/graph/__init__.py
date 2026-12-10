"""LangGraph 售后编排。

包初始化时不导入 builder，避免与 classification 包形成循环导入。
"""

__all__ = ["build_after_sale_graph"]


def __getattr__(name: str):
    if name == "build_after_sale_graph":
        from app.agents.graph.builder import build_after_sale_graph

        return build_after_sale_graph
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
