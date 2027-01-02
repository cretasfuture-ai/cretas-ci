"""Tenant-scoped PostgreSQL store for shared Factory Chart Explorer views."""
from __future__ import annotations

import json
from uuid import uuid4

from smartbi.config import get_pg_pool

MAX_SHARED_VIEWS = 20


def _row_to_view(row) -> dict:
    spec = row["spec"]
    if isinstance(spec, str):
        spec = json.loads(spec)
    view_opts = row["view_options"]
    if isinstance(view_opts, str):
        view_opts = json.loads(view_opts)
    created_at = row["updated_at"] or row["created_at"]
    return {
        "id": row["id"],
        "name": row["name"],
        "spec": spec if isinstance(spec, dict) else {},
        "viewOptions": view_opts if isinstance(view_opts, dict) else {},
        "shared": True,
        "createdAt": int(created_at.timestamp() * 1000) if created_at is not None else 0,
    }


async def _fetch_views_conn(conn, factory_id: str, dataset: str) -> list[dict]:
    rows = await conn.fetch(
        """
        SELECT id, name, spec, view_options, created_at, updated_at
          FROM smart_bi_explorer_saved_views
         WHERE factory_id = $1 AND dataset = $2
         ORDER BY updated_at DESC, name ASC
         LIMIT $3
        """,
        factory_id,
        dataset,
        MAX_SHARED_VIEWS,
    )
    return [_row_to_view(r) for r in rows]


async def list_saved_views(factory_id: str, dataset: str) -> list[dict]:
    pool = await get_pg_pool()
    if pool is None:
        raise RuntimeError("SmartBI database unavailable")
    async with pool.acquire() as conn, conn.transaction(readonly=True):
        await conn.execute("SELECT set_config('app.factory_id', $1, true)", factory_id)
        return await _fetch_views_conn(conn, factory_id, dataset)


async def upsert_saved_view(
    factory_id: str,
    dataset: str,
    name: str,
    spec: dict,
    view_options: dict | None = None,
    created_by: str = "",
) -> list[dict]:
    clean_name = (name or "").strip()[:32]
    if not clean_name:
        raise ValueError("View name is required")
    pool = await get_pg_pool()
    if pool is None:
        raise RuntimeError("SmartBI database unavailable")
    view_id = f"sv_{uuid4().hex[:10]}"
    spec_json = json.dumps(spec, ensure_ascii=False)
    opts_json = json.dumps(view_options or {}, ensure_ascii=False)
    async with pool.acquire() as conn, conn.transaction():
        await conn.execute("SELECT set_config('app.factory_id', $1, true)", factory_id)
        await conn.execute(
            """
            INSERT INTO smart_bi_explorer_saved_views (
                factory_id, dataset, id, name, spec, view_options, created_by, created_at, updated_at
            )
            VALUES ($1, $2, $3, $4, $5::jsonb, $6::jsonb, $7, now(), now())
            ON CONFLICT (factory_id, dataset, name)
            DO UPDATE SET
                spec = EXCLUDED.spec,
                view_options = EXCLUDED.view_options,
                created_by = EXCLUDED.created_by,
                updated_at = now()
            """,
            factory_id,
            dataset,
            view_id,
            clean_name,
            spec_json,
            opts_json,
            (created_by or "")[:64],
        )
        # Trim oldest views beyond MAX_SHARED_VIEWS per (factory, dataset)
        await conn.execute(
            """
            DELETE FROM smart_bi_explorer_saved_views
             WHERE factory_id = $1 AND dataset = $2
               AND id NOT IN (
                   SELECT id FROM smart_bi_explorer_saved_views
                    WHERE factory_id = $1 AND dataset = $2
                    ORDER BY updated_at DESC, name ASC
                    LIMIT $3
               )
            """,
            factory_id,
            dataset,
            MAX_SHARED_VIEWS,
        )
        return await _fetch_views_conn(conn, factory_id, dataset)


async def delete_saved_view(factory_id: str, dataset: str, view_id: str) -> list[dict]:
    pool = await get_pg_pool()
    if pool is None:
        raise RuntimeError("SmartBI database unavailable")
    async with pool.acquire() as conn, conn.transaction():
        await conn.execute("SELECT set_config('app.factory_id', $1, true)", factory_id)
        await conn.execute(
            """
            DELETE FROM smart_bi_explorer_saved_views
             WHERE factory_id = $1 AND dataset = $2 AND id = $3
            """,
            factory_id,
            dataset,
            view_id,
        )
        return await _fetch_views_conn(conn, factory_id, dataset)
