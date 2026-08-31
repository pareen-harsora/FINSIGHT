import os
import uuid
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from prometheus_client import make_asgi_app

from db.database import (get_pool, close_pool, check_connection,
                          get_all_documents, get_query_history, save_query)
from rag.ingestion import ingest_document
from rag.retrieval import check_chromadb_connection, get_collection_stats
from agent.graph import run_agent
from guardrails.validator import validate_input, validate_output
from observability.metrics import QUERY_COUNTER, QueryTimer, CONFIDENCE_HISTOGRAM


class QueryRequest(BaseModel):
    query: str
    session_id: Optional[str] = None


class QueryResponse(BaseModel):
    response: str
    sources: list
    confidence: float
    tools_used: list
    latency_ms: int
    session_id: str
    retry_count: int


@asynccontextmanager
async def lifespan(app: FastAPI):
    print("FinSight starting up...")
    await get_pool()
    print("FinSight ready!")
    yield
    await close_pool()


app = FastAPI(title="FinSight API", version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://frontend:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"]
)

metrics_app = make_asgi_app()
app.mount("/metrics", metrics_app)


@app.get("/health")
async def health_check():
    db_ok = await check_connection()
    chroma_ok = check_chromadb_connection()
    return {
        "status": "healthy" if (db_ok and chroma_ok) else "degraded",
        "components": {
            "database": "connected" if db_ok else "disconnected",
            "vector_store": "connected" if chroma_ok else "disconnected"
        }
    }


@app.post("/query", response_model=QueryResponse)
async def process_query(request: QueryRequest):
    session_id = request.session_id or str(uuid.uuid4())

    validation = validate_input(request.query)
    if not validation.is_valid:
        raise HTTPException(status_code=400, detail=validation.reason)

    async with QueryTimer() as timer:
        try:
            result = await run_agent(query=validation.cleaned_text,
                                     session_id=session_id)
            QUERY_COUNTER.labels(status="success").inc()
            CONFIDENCE_HISTOGRAM.observe(result["confidence"])
        except Exception as e:
            QUERY_COUNTER.labels(status="error").inc()
            await save_query(query=validation.cleaned_text, response=f"Error: {str(e)}",
                             tools_used=[], sources_cited=[], confidence_score=0.0,
                             latency_ms=timer.elapsed_ms, status="error")
            raise HTTPException(status_code=500, detail=f"Agent error: {str(e)}")

    output = validate_output(result["response"], result["sources"], result["confidence"])

    await save_query(query=validation.cleaned_text, response=output.cleaned_text,
                     tools_used=result.get("tools_used", []),
                     sources_cited=result.get("sources", []),
                     confidence_score=result.get("confidence", 0.0),
                     latency_ms=timer.elapsed_ms,
                     retry_count=result.get("retry_count", 0))

    return QueryResponse(
        response=output.cleaned_text,
        sources=result.get("sources", []),
        confidence=result.get("confidence", 0.0),
        tools_used=result.get("tools_used", []),
        latency_ms=timer.elapsed_ms,
        session_id=session_id,
        retry_count=result.get("retry_count", 0)
    )


@app.post("/documents/upload")
async def upload_document(file: UploadFile = File(...)):
    if not file.filename.lower().endswith(('.pdf', '.txt')):
        raise HTTPException(status_code=400, detail="Only PDF and TXT files supported.")

    file_content = await file.read()
    if len(file_content) > 50 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="File too large. Maximum 50MB.")

    upload_dir = "/app/uploads"
    os.makedirs(upload_dir, exist_ok=True)
    file_path = os.path.join(upload_dir, file.filename)

    with open(file_path, "wb") as f:
        f.write(file_content)

    try:
        result = await ingest_document(file_path=file_path,
                                        filename=file.filename,
                                        file_content=file_content)
        return result
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Ingestion failed: {str(e)}")


@app.get("/documents")
async def list_documents():
    docs = await get_all_documents()
    return {"documents": docs, "count": len(docs)}


@app.get("/history")
async def get_history(limit: int = 20):
    history = await get_query_history(limit=limit)
    return {"history": history, "count": len(history)}


@app.get("/stats")
async def get_stats():
    chroma_stats = get_collection_stats()
    documents = await get_all_documents()
    history = await get_query_history(limit=100)

    avg_confidence = sum(h.get("confidence_score", 0) for h in history) / len(history) if history else 0
    avg_latency = sum(h.get("latency_ms", 0) for h in history) / len(history) if history else 0

    return {
        "total_documents": len([d for d in documents if d["status"] == "indexed"]),
        "total_chunks": chroma_stats["total_chunks"],
        "total_queries": len(history),
        "avg_confidence": round(avg_confidence, 3),
        "avg_latency_ms": round(avg_latency, 0),
        "documents": documents
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)