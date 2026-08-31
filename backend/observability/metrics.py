from prometheus_client import Counter, Histogram, Gauge
import time
from functools import wraps

QUERY_COUNTER = Counter(
    'finsight_queries_total',
    'Total number of queries processed',
    ['status']
)

QUERY_LATENCY = Histogram(
    'finsight_query_latency_seconds',
    'End-to-end query processing time',
    buckets=[0.5, 1.0, 1.5, 2.0, 3.0, 5.0, 8.0, 10.0, 15.0]
)

CONFIDENCE_HISTOGRAM = Histogram(
    'finsight_confidence_scores',
    'Distribution of agent confidence scores',
    buckets=[0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0]
)

AGENT_RETRIES = Counter(
    'finsight_agent_retries_total',
    'Number of times agent retried'
)

TOOL_CALL_COUNTER = Counter(
    'finsight_tool_calls_total',
    'Number of MCP tool calls',
    ['tool_name', 'status']
)

TOOL_LATENCY = Histogram(
    'finsight_tool_latency_seconds',
    'Time taken for each MCP tool call',
    ['tool_name'],
    buckets=[0.1, 0.25, 0.5, 1.0, 2.0, 3.0, 5.0]
)

RAG_RETRIEVAL_LATENCY = Histogram(
    'finsight_rag_retrieval_latency_seconds',
    'Time taken for ChromaDB vector search',
    buckets=[0.05, 0.1, 0.25, 0.5, 1.0, 2.0]
)

RAG_CHUNKS_RETRIEVED = Histogram(
    'finsight_rag_chunks_retrieved',
    'Number of chunks retrieved per search',
    buckets=[1, 2, 3, 5, 7, 10]
)

INGESTION_LATENCY = Histogram(
    'finsight_document_ingestion_seconds',
    'Time to process and index a document',
    buckets=[1.0, 5.0, 10.0, 30.0, 60.0, 120.0]
)

DOCUMENTS_INDEXED = Gauge(
    'finsight_documents_indexed_total',
    'Total number of documents currently indexed'
)

DOCUMENTS_PROCESSING = Gauge(
    'finsight_documents_processing',
    'Number of documents currently being processed'
)

GUARDRAIL_BLOCKS = Counter(
    'finsight_guardrail_blocks_total',
    'Number of requests blocked by guardrails',
    ['reason']
)


def track_tool_call(tool_name: str):
    def decorator(func):
        @wraps(func)
        async def wrapper(*args, **kwargs):
            start_time = time.time()
            try:
                result = await func(*args, **kwargs)
                TOOL_CALL_COUNTER.labels(tool_name=tool_name, status="success").inc()
                return result
            except Exception as e:
                TOOL_CALL_COUNTER.labels(tool_name=tool_name, status="error").inc()
                raise
            finally:
                TOOL_LATENCY.labels(tool_name=tool_name).observe(time.time() - start_time)
        return wrapper
    return decorator


class QueryTimer:
    def __init__(self):
        self.start_time = None
        self.elapsed_ms = 0

    async def __aenter__(self):
        self.start_time = time.time()
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        elapsed = time.time() - self.start_time
        self.elapsed_ms = int(elapsed * 1000)
        QUERY_LATENCY.observe(elapsed)
        return False