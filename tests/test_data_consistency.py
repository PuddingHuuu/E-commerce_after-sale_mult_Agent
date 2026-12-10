import json
import re
from pathlib import Path

from app.db.base import Base
from app.knowledge.loader import load_knowledge

ROOT = Path(__file__).resolve().parents[1]

_TABLE_RE = re.compile(
    r"CREATE TABLE IF NOT EXISTS\s+([a-zA-Z_][\w]*)\s*\((.*?)\)\s*ENGINE",
    re.DOTALL,
)
_SKIP_LINE_PREFIXES = ("PRIMARY KEY", "UNIQUE KEY", "KEY ", "CONSTRAINT", "FOREIGN KEY")


def _schema_tables() -> dict[str, set[str]]:
    text = (ROOT / "database" / "schema.sql").read_text(encoding="utf-8")
    tables: dict[str, set[str]] = {}
    for table, body in _TABLE_RE.findall(text):
        columns: set[str] = set()
        for raw_line in body.splitlines():
            line = raw_line.strip()
            if not line or line.startswith(_SKIP_LINE_PREFIXES):
                continue
            match = re.match(r"`?([a-zA-Z_][\w]*)`?\s+", line)
            if match:
                columns.add(match.group(1))
        tables[table] = columns
    return tables


def test_schema_sql_matches_orm_metadata():
    schema = _schema_tables()
    metadata = Base.metadata.tables

    missing_tables = sorted(set(metadata) - set(schema))
    assert not missing_tables, f"schema.sql 缺少表：{missing_tables}"

    for table_name, table in metadata.items():
        orm_columns = {column.name for column in table.columns}
        missing_columns = sorted(orm_columns - schema[table_name])
        assert not missing_columns, f"{table_name} 缺少列：{missing_columns}"


def test_product_docs_match_seed_json():
    payload = json.loads(
        (ROOT / "database" / "products_seed.json").read_text(encoding="utf-8")
    )
    products = payload["products"]
    docs = {doc.product_id: doc for doc in load_knowledge().product_docs}

    assert set(docs) == {product["id"] for product in products}
    for product in products:
        body = docs[product["id"]].body
        for sku in product["skus"]:
            assert sku["sku_id"] in body
            assert (sku.get("spec") or "") in body


def test_catalog_stats_match_loaded_documents():
    catalog = json.loads(
        (ROOT / "knowledge_base" / "catalog.json").read_text(encoding="utf-8")
    )
    data = load_knowledge()
    stats = catalog["stats"]

    assert stats["policy_refs"] == len({doc.policy_ref for doc in data.policies})
    assert stats["script_ids"] == len(data.scripts)
    assert stats["compensation_rules"] == len(data.compensation)
    assert stats["products"] == len(data.product_docs)
