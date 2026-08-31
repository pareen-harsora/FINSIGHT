import os
import json
import hashlib
from typing import Optional
import asyncpg
from dotenv import load_dotenv

load_dotenv()

_pool: Optional[asyncpg.Pool] = None


async def get_pool() -> asyncpg.Pool:
    global _pool
    if _pool is None:
        _pool = await asyncpg.create_pool(
            host=os.getenv("POSTGRES_HOST", "postgres"),
            port=int(os.getenv("POSTGRES_PORT", "5432")),
            user=os.getenv("POSTGRES_USER", "finsight"),
            password=os.getenv("POSTGRES_PASSWORD", "finsight123"),
            database=os.getenv("POSTGRES_DB", "finsight_db"),
            min_size=2,
            max_size=10
        )
    return _pool


async def close_pool():
    global _pool
    if _pool:
        await _pool.close()
        _pool = None


async def save_document_metadata(filename, file_hash, file_path, file_size):
    pool = await get_pool()
    async with pool.acquire() as conn:
        # First delete any failed/stuck record with same hash
        await conn.execute(
            "DELETE FROM documents WHERE file_hash = $1 AND status != 'indexed'",
            str(file_hash)
        )
        # Check if already indexed
        existing = await conn.fetchrow(
            "SELECT id FROM documents WHERE file_hash = $1",
            str(file_hash)
        )
        if existing:
            return existing["id"]
        # Insert new record
        row = await conn.fetchrow(
            """
            INSERT INTO documents 
                (filename, file_hash, file_path, file_size_bytes, status)
            VALUES 
                ($1, $2, $3, $4, 'uploaded')
            RETURNING id
            """,
            str(filename),
            str(file_hash),
            str(file_path),
            int(file_size)
        )
        return row["id"]


async def update_document_status(document_id, status,
                                  chunk_count=0, error_message=None):
    pool = await get_pool()
    async with pool.acquire() as conn:
        await conn.execute(
            """
            UPDATE documents
            SET status = $1,
                chunk_count = $2,
                error_message = $3,
                indexed_at = CASE WHEN $1 = 'indexed' THEN NOW() ELSE NULL END
            WHERE id = $4
            """,
            str(status),
            int(chunk_count),
            error_message,
            int(document_id)
        )


async def get_document_by_hash(file_hash):
    pool = await get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT * FROM documents WHERE file_hash = $1",
            str(file_hash)
        )
        return dict(row) if row else None


async def get_all_documents():
    pool = await get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT id, filename, status, chunk_count,
                   file_size_bytes, uploaded_at, indexed_at
            FROM documents ORDER BY uploaded_at DESC
            """
        )
        return [dict(row) for row in rows]


async def add_to_watchlist(item_name, item_type="fund"):
    pool = await get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            INSERT INTO watchlist (item_name, item_type)
            VALUES ($1, $2)
            ON CONFLICT DO NOTHING
            RETURNING *
            """,
            str(item_name),
            str(item_type)
        )
        return dict(row) if row else {"message": "Already in watchlist"}


async def get_watchlist():
    pool = await get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT * FROM watchlist ORDER BY added_at DESC"
        )
        return [dict(row) for row in rows]


async def remove_from_watchlist(item_name):
    pool = await get_pool()
    async with pool.acquire() as conn:
        result = await conn.execute(
            "DELETE FROM watchlist WHERE item_name = $1",
            str(item_name)
        )
        return result == "DELETE 1"


async def save_query(query, response, tools_used, sources_cited,
                     confidence_score, latency_ms,
                     retry_count=0, status="success"):
    pool = await get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            INSERT INTO query_history
                (query, response, tools_used, sources_cited,
                 confidence_score, latency_ms, retry_count, status)
            VALUES ($1, $2, $3, $4, $5, $6, $7, $8)
            RETURNING id
            """,
            str(query),
            str(response),
            json.dumps(tools_used),
            json.dumps(sources_cited),
            float(confidence_score),
            int(latency_ms),
            int(retry_count),
            str(status)
        )
        return row["id"]


async def get_query_history(limit=20):
    pool = await get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT id, query, confidence_score, latency_ms,
                   tools_used, status, created_at
            FROM query_history
            ORDER BY created_at DESC
            LIMIT $1
            """,
            int(limit)
        )
        result = []
        for row in rows:
            d = dict(row)
            d["tools_used"] = json.loads(d["tools_used"])
            result.append(d)
        return result


async def save_agent_state(session_id, state):
    pool = await get_pool()
    async with pool.acquire() as conn:
        await conn.execute(
            """
            INSERT INTO agent_states (session_id, state, updated_at)
            VALUES ($1, $2, NOW())
            ON CONFLICT (session_id)
            DO UPDATE SET state = $2, updated_at = NOW()
            """,
            str(session_id),
            json.dumps(state)
        )


async def get_agent_state(session_id):
    pool = await get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT state FROM agent_states WHERE session_id = $1",
            str(session_id)
        )
        return json.loads(row["state"]) if row else None


def compute_file_hash(file_content: bytes) -> str:
    return hashlib.sha256(file_content).hexdigest()


async def check_connection():
    try:
        pool = await get_pool()
        async with pool.acquire() as conn:
            await conn.fetchval("SELECT 1")
        return True
    except Exception:
        return False