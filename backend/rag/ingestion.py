import os
import time
import fitz
import chromadb
from chromadb.config import Settings
from sentence_transformers import SentenceTransformer
from typing import List, Dict

from db.database import (
    save_document_metadata, update_document_status,
    get_document_by_hash, compute_file_hash
)
from observability.metrics import (
    INGESTION_LATENCY, DOCUMENTS_INDEXED,
    DOCUMENTS_PROCESSING
)

print("Loading embedding model...")
EMBEDDING_MODEL = SentenceTransformer('all-MiniLM-L6-v2')
print("Embedding model loaded.")

COLLECTION_NAME = "financial_documents"


def get_chroma_client():
    max_retries = 20
    for attempt in range(max_retries):
        try:
            client = chromadb.HttpClient(
                host=os.getenv("CHROMADB_HOST", "chromadb"),
                port=int(os.getenv("CHROMADB_PORT", "8000")),
                settings=Settings(anonymized_telemetry=False)
            )
            client.heartbeat()
            print(f"ChromaDB connected on attempt {attempt + 1}")
            return client
        except Exception as e:
            print(f"ChromaDB not ready (attempt {attempt + 1}/{max_retries}): {e}")
            time.sleep(5)
    raise RuntimeError("Could not connect to ChromaDB")


def get_collection():
    client = get_chroma_client()
    return client.get_or_create_collection(
        name=COLLECTION_NAME,
        metadata={"hnsw:space": "cosine"}
    )


def extract_text_from_pdf(file_path: str) -> Dict[int, str]:
    pages = {}
    doc = fitz.open(file_path)
    for page_num in range(len(doc)):
        page = doc[page_num]
        text = page.get_text()
        if text.strip():
            pages[page_num + 1] = text
    doc.close()
    return pages


def chunk_text_semantically(text: str, page_num: int,
                             max_chunk_size: int = 500,
                             overlap: int = 50) -> List[Dict]:
    chunks = []
    paragraphs = [p.strip() for p in text.split('\n\n') if p.strip()]
    current_chunk = ""

    for para in paragraphs:
        if len(current_chunk) + len(para) < max_chunk_size:
            current_chunk += para + "\n\n"
        else:
            if current_chunk.strip():
                chunks.append({
                    "text": current_chunk.strip(),
                    "page": page_num,
                    "chunk_index": len(chunks)
                })
            overlap_text = current_chunk[-overlap:] if overlap > 0 else ""
            current_chunk = overlap_text + para + "\n\n"

    if current_chunk.strip():
        chunks.append({
            "text": current_chunk.strip(),
            "page": page_num,
            "chunk_index": len(chunks)
        })
    return chunks


def embed_chunks(chunks: List[Dict]) -> List[Dict]:
    texts = [chunk["text"] for chunk in chunks]
    embeddings = EMBEDDING_MODEL.encode(
        texts, batch_size=32, show_progress_bar=False
    )
    for i, chunk in enumerate(chunks):
        chunk["embedding"] = embeddings[i].tolist()
    return chunks


def store_in_chromadb(chunks: List[Dict],
                       document_name: str,
                       document_id: int) -> int:
    collection = get_collection()
    ids, embeddings, documents, metadatas = [], [], [], []

    for chunk in chunks:
        chunk_id = f"{document_name}_p{chunk['page']}_c{chunk['chunk_index']}"
        ids.append(chunk_id)
        embeddings.append(chunk["embedding"])
        documents.append(chunk["text"])
        metadatas.append({
            "source": document_name,
            "page": chunk["page"],
            "chunk_index": chunk["chunk_index"],
            "document_id": document_id
        })

    collection.upsert(
        ids=ids,
        embeddings=embeddings,
        documents=documents,
        metadatas=metadatas
    )
    return len(chunks)


async def ingest_document(file_path: str,
                           filename: str,
                           file_content: bytes) -> Dict:
    start_time = time.time()
    file_hash = compute_file_hash(file_content)

    existing = await get_document_by_hash(file_hash)
    if existing and existing["status"] == "indexed":
        return {
            "status": "already_indexed",
            "filename": filename,
            "message": "This file was already processed.",
            "document_id": existing["id"]
        }

    document_id = await save_document_metadata(
        filename=filename,
        file_hash=file_hash,
        file_path=file_path,
        file_size=len(file_content)
    )

    await update_document_status(document_id, "processing")
    DOCUMENTS_PROCESSING.inc()

    try:
        pages = extract_text_from_pdf(file_path)
        if not pages:
            raise ValueError("No text could be extracted from this PDF.")

        all_chunks = []
        for page_num, page_text in pages.items():
            page_chunks = chunk_text_semantically(
                text=page_text,
                page_num=page_num
            )
            all_chunks.extend(page_chunks)

        if not all_chunks:
            raise ValueError("Document produced no chunks.")

        embedded_chunks = embed_chunks(all_chunks)
        chunks_stored = store_in_chromadb(
            chunks=embedded_chunks,
            document_name=filename,
            document_id=document_id
        )

        await update_document_status(
            document_id=document_id,
            status="indexed",
            chunk_count=chunks_stored
        )

        DOCUMENTS_PROCESSING.dec()
        DOCUMENTS_INDEXED.inc()
        INGESTION_LATENCY.observe(time.time() - start_time)

        return {
            "status": "success",
            "filename": filename,
            "document_id": document_id,
            "pages_processed": len(pages),
            "chunks_created": chunks_stored,
            "processing_time_seconds": round(time.time() - start_time, 2)
        }

    except Exception as e:
        DOCUMENTS_PROCESSING.dec()
        await update_document_status(
            document_id=document_id,
            status="failed",
            error_message=str(e)
        )
        raise
    