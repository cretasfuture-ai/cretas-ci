import hashlib
import json
from pathlib import Path

import pytest

from food_kb.services import knowledge_retriever as kb


@pytest.mark.parametrize("doc_id", [42106, 42108])
def test_reviewed_versions_are_paired_with_their_document_id(doc_id):
    bodies = json.loads(Path(__file__).with_name("b042_new_bodies.json").read_text(encoding="utf-8"))
    body = bodies[str(doc_id)]
    params = ["existing"]
    sql = kb._public_regulation_predicate(params)
    pairs = set(zip(params[1], params[2]))
    digest = lambda value: hashlib.sha256(value.encode("utf-8")).hexdigest()
    current = {
        42106: "d55ac79ff266b9ce70ca0ed186cf28fa3a489224924f7aa20c44b8e6683bc737",
        42108: "de596565ff5e440f1d46ebeb075562357852d8619fdf67890d074d19b44583a8",
    }
    assert (doc_id, current[doc_id]) in pairs
    assert (doc_id, digest(body)) not in pairs
    assert (doc_id, digest(body + "字")) not in pairs
    assert (42109, digest(body)) not in pairs
    assert (42108 if doc_id == 42106 else 42106, digest(body)) not in pairs
    assert "unnest($2::bigint[], $3::text[])" in sql
    assert "approved.doc_id = id" in sql
    assert "sha256(convert_to(content, 'UTF8'))" in sql
    assert "metadata->>'factory_id' IS NULL" in sql
    assert "subcategory IS NULL" in sql and "category = 'regulation'" in sql


def test_old_regulation_exact_document_is_admitted():
    body = "【旧版第12号令（施行至 2026-11-30），第十三条、第十八条】旧版已自2026-12-01起废止。食品生产者知悉风险后，一级24小时、二级48小时、三级72小时内启动召回；自公告发布之日起，一级10个工作日、二级20个工作日、三级30个工作日内完成。情况复杂的，经主管部门同意可适当延长并公布。原文：https://www.samr.gov.cn/zw/zfxxgk/fdzdgknr/fgs/art/2023/art_26562ccb58894994a26544bb2c40930d.html"
    params = []
    kb._public_regulation_predicate(params)
    pairs = set(zip(*params))
    digest = lambda value: hashlib.sha256(value.encode('utf8')).hexdigest()
    assert (900000001, digest(body)) in pairs
    assert (900000001, digest(body + '字')) not in pairs
    assert (42108, digest(body)) not in pairs


def test_gb2760_public_standard_and_additive_docs_are_admitted():
    import sys
    kb_dir = Path(__file__).resolve().parents[3] / "scripts" / "food-kb"
    sys.path.insert(0, str(kb_dir))
    try:
        import seed_test_data
        import _docs_standard_update
        import _docs_phase8_additive
        from food_kb.services.document_ingester import DocumentIngester
    finally:
        sys.path.remove(str(kb_dir))

    ingester = DocumentIngester()
    digest = lambda value: hashlib.sha256(value.encode("utf-8")).hexdigest()

    def chunk_hashes(doc):
        clean = ingester._clean_text(doc["content"])
        return [
            digest(c.content)
            for c in ingester._chunk_document(
                doc["title"], clean, doc["category"], doc["source"],
                doc.get("version"), doc.get("metadata"),
            )
        ]

    params = []
    sql = kb._public_regulation_predicate(params)
    pairs = set(zip(*params))

    assert "category IN ('standard', 'additive') AND source LIKE 'GB 2760%'" in sql
    assert "metadata->>'factory_id' IS NULL" in sql
    assert "subcategory IS NULL" in sql

    assert (1, chunk_hashes(seed_test_data.SEED_DOCUMENTS[0])[0]) in pairs
    assert (2, chunk_hashes(seed_test_data.SEED_DOCUMENTS[1])[0]) in pairs
    std_upd = chunk_hashes(_docs_standard_update.DOCS_STANDARD_UPDATE[0])
    assert (175, std_upd[0]) in pairs
    assert (176, std_upd[1]) in pairs
    benzoate = chunk_hashes(_docs_phase8_additive.DOCS_PHASE8_ADDITIVE[1])[0]
    assert (688, benzoate) in pairs
    # Tampered body or wrong doc ID must still be rejected.
    assert (688, digest("tampered")) not in pairs
    assert (689, benzoate) not in pairs
