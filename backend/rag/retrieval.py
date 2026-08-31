import os
import time
from typing import List, Dict, Optional
from observability.metrics import RAG_RETRIEVAL_LATENCY, RAG_CHUNKS_RETRIEVED
from rag.ingestion import EMBEDDING_MODEL, get_collection


def retrieve_relevant_chunks(query: str,
                              n_results: int = 5,
                              source_filter: Optional[str] = None) -> List[Dict]:
    start_time = time.time()
    query_embedding = EMBEDDING_MODEL.encode(query).tolist()
    collection = get_collection()

    query_params = {
        "query_embeddings": [query_embedding],
        "n_results": n_results,
        "include": ["documents", "metadatas", "distances"]
    }

    if source_filter:
        query_params["where"] = {"source": source_filter}

    try:
        results = collection.query(**query_params)
    except Exception as e:
        print(f"ChromaDB query error: {e}")
        return []

    chunks = []
    if results["documents"] and results["documents"][0]:
        for i in range(len(results["documents"][0])):
            distance = results["distances"][0][i]
            relevance_score = max(0.0, 1.0 - (distance / 2))
            metadata = results["metadatas"][0][i]
            chunks.append({
                "text": results["documents"][0][i],
                "source": metadata.get("source", "Unknown"),
                "page": metadata.get("page", 0),
                "chunk_index": metadata.get("chunk_index", 0),
                "relevance_score": round(relevance_score, 3)
            })

    RAG_RETRIEVAL_LATENCY.observe(time.time() - start_time)
    RAG_CHUNKS_RETRIEVED.observe(len(chunks))
    return chunks


def get_collection_stats() -> Dict:
    try:
        collection = get_collection()
        return {
            "total_chunks": collection.count(),
            "collection_name": collection.name
        }
    except Exception:
        return {"total_chunks": 0, "collection_name": "unavailable"}


def check_chromadb_connection() -> bool:
    try:
        collection = get_collection()
        collection.count()
        return True
    except Exception:
        return False