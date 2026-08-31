# FinSight — AI Financial Research Assistant

> A production-grade AI system for querying financial documents using natural language. Built with MCP, LangGraph, RAG, and full observability.

---

## What Is FinSight

FinSight is a financial research assistant that lets analysts ask natural language questions about uploaded financial documents and receive structured, sourced answers with confidence scores.

The system is built around three core ideas:

**MCP-first architecture** — Tools are exposed to the AI agent via a Model Context Protocol server, making them discoverable, composable, and independently testable.

**Autonomous agent reasoning** — A LangGraph state graph with conditional edges allows the agent to retry on failure, gather more information when confidence is low, and degrade gracefully rather than crash.

**Production engineering standards** — Full observability with Prometheus and Grafana, input and output guardrails, incremental document indexing, and Docker Compose deployment.

---

## Live Demo

```bash
git clone https://github.com/pareen-harsora/finsight.git
cd finsight
cp .env.example .env
# Add your Anthropic API key to .env
docker compose up --build
```

Open http://localhost:3000

---

## Architecture

```
┌─────────────────────────────────────────────────┐
│                  React Frontend                  │
│         Chat · Document Manager · Dashboard      │
└──────────────────────┬──────────────────────────┘
                       │
┌──────────────────────▼──────────────────────────┐
│              FastAPI Backend                     │
│     Input Guardrails → Agent → Output Guardrails │
└──────────────────────┬──────────────────────────┘
                       │
┌──────────────────────▼──────────────────────────┐
│           LangGraph Autonomous Agent             │
│                                                  │
│  PLANNER → TOOL EXECUTOR → SYNTHESIZER           │
│      ↑          ↓ (failed)      ↓ (low conf)    │
│      └──── RETRY (max 2) ───────┘               │
│                  ↓ (confident)                   │
│          RESPONSE GENERATOR                      │
└──────────────────────┬──────────────────────────┘
                       │
┌──────────────────────▼──────────────────────────┐
│                 MCP Server                       │
│                                                  │
│  search_documents    · Semantic RAG search       │
│  calculate_metrics   · P/E, ROI, CAGR, Sharpe   │
│  summarize_document  · Structured overview       │
│  analyze_sentiment   · Bullish/bearish/neutral   │
│  manage_watchlist    · Persistent PostgreSQL     │
└───────────────┬──────────────────┬──────────────┘
                │                  │
┌───────────────▼──────┐  ┌────────▼──────────────┐
│      ChromaDB        │  │      PostgreSQL        │
│   Vector Database    │  │   Relational Database  │
│                      │  │                        │
│  Document embeddings │  │  Documents · Watchlist │
│  Semantic search     │  │  Query history         │
│  384-dim vectors     │  │  Agent state           │
└──────────────────────┘  └───────────────────────┘
                │
┌───────────────▼──────────────────────────────────┐
│           Document Ingestion Pipeline            │
│  PDF → Text Extraction → Semantic Chunking       │
│  → Embedding (all-MiniLM-L6-v2) → ChromaDB      │
│  → Hash stored in PostgreSQL (incremental index) │
└──────────────────────────────────────────────────┘
                │
┌───────────────▼──────────────────────────────────┐
│              Observability Stack                 │
│         Prometheus + Grafana Dashboard           │
│  Query rate · Latency · Tool calls · Confidence │
└──────────────────────────────────────────────────┘
```

---

## The MCP Server

Five tools exposed to the LangGraph agent. The agent reads tool descriptions at runtime and selects the appropriate tool based on the user query.

| Tool | Purpose | When Agent Uses It |
|---|---|---|
| `search_documents` | Semantic search via ChromaDB RAG | Any question about document content |
| `calculate_metrics` | Financial math in Python code | P/E ratio, ROI, CAGR, Sharpe ratio |
| `summarize_document` | Structured document overview | Overview or key points of a file |
| `analyze_sentiment` | Bullish/bearish/neutral classification | Tone and outlook questions |
| `manage_watchlist` | PostgreSQL CRUD for tracked items | Add/show/remove from watchlist |

**Key engineering decision:** Tool descriptions are written like API documentation for a machine reader that reasons about intent — not just for human readers. Each description includes explicit guidance on when NOT to use the tool to prevent incorrect tool selection.

---

## The LangGraph Agent

The agent is a state graph with four nodes and conditional edges that determine the execution path based on results at each step.

```
START
  ↓
PLANNER — reads query, selects tools, creates plan
  ↓
TOOL EXECUTOR — calls MCP server, records results
  ↓
  ├── All tools failed + retry < 2 → INCREMENT RETRY → PLANNER
  ├── All tools failed + retry = 2 → RESPONSE GENERATOR
  └── Tools succeeded → SYNTHESIZER
                           ↓
                           ├── Confidence ≥ 65% → RESPONSE GENERATOR
                           ├── Confidence < 65% + retry < 2 → PLANNER
                           └── Confidence < 65% + retry = 2 → RESPONSE GENERATOR
                                                    ↓
                                                   END
```

**State persists across nodes** — every tool call, result, retry count, and confidence score is tracked in the agent state and saved to PostgreSQL for multi-turn conversation support.

---

## The RAG Pipeline

**Ingestion:**
```
PDF Upload
  → PyMuPDF text extraction (per page)
  → Semantic chunking at paragraph boundaries
    (max 500 chars per chunk, 50 char overlap)
  → Embedding with all-MiniLM-L6-v2
    (384-dimensional vectors, runs locally)
  → Storage in ChromaDB with page metadata
  → SHA-256 hash stored in PostgreSQL
    (skip re-embedding if content unchanged)
```

**Retrieval:**
```
User Query
  → Same embedding model (critical — must match ingestion)
  → Cosine similarity search in ChromaDB
  → Top-k chunks returned with relevance scores
  → Injected into agent context for response generation
```

**Why semantic chunking over fixed-size:**
Fixed-size chunking cuts at arbitrary character positions, splitting concepts across chunk boundaries. Semantic chunking at paragraph boundaries keeps conceptually related content together, producing significantly better retrieval quality.

---

## Observability

Prometheus metrics exposed at `/metrics`, visualized in Grafana.

| Metric | Type | What It Tells You |
|---|---|---|
| `finsight_queries_total` | Counter | Total queries by success/error status |
| `finsight_query_latency_seconds` | Histogram | End-to-end response time distribution |
| `finsight_tool_calls_total` | Counter | Tool usage frequency by tool and status |
| `finsight_tool_latency_seconds` | Histogram | Per-tool latency for bottleneck detection |
| `finsight_confidence_scores` | Histogram | Answer quality distribution over time |
| `finsight_agent_retries_total` | Counter | Retry frequency — spikes indicate retrieval issues |
| `finsight_rag_retrieval_latency_seconds` | Histogram | Vector search performance |
| `finsight_documents_indexed_total` | Gauge | Current indexed document count |

**Why p99 matters more than average:**
A p50 latency of 2 seconds with a p99 of 18 seconds means 1 in 100 users waits 18 seconds. The average looks healthy but the tail experience is broken. Histograms catch this. Averages hide it.

---

## Guardrails

Two validation checkpoints ensure safe and honest responses.

**Input validation (before LLM sees anything):**
- Empty query detection
- PII pattern detection (credit card, SSN, SIN numbers)
- Prompt injection blocking
- Query length limits

**Output validation (before user sees response):**
- Source citation verification
- Confidence disclaimer injection below 50%
- PII redaction from document content

**Core principle:** The LLM handles language. Code handles anything that needs to be deterministically correct. The financial calculator tool computes in Python — never in the model.

---

## Tech Stack

| Layer | Technology |
|---|---|
| Frontend | React 18, TypeScript, Fetch API |
| Backend | Python 3.11, FastAPI, Uvicorn |
| Agent Framework | LangGraph, LangChain |
| LLM | Anthropic Claude (claude-sonnet-4-6) |
| Vector Database | ChromaDB 0.5.0 |
| Relational Database | PostgreSQL 15, asyncpg |
| Embeddings | sentence-transformers (all-MiniLM-L6-v2) |
| PDF Processing | PyMuPDF (fitz) |
| Monitoring | Prometheus, Grafana |
| Deployment | Docker, Docker Compose |

---

## Project Structure

```
finsight/
├── docker-compose.yml
├── .env.example
├── README.md
├── backend/
│   ├── Dockerfile
│   ├── requirements.txt
│   ├── main.py                    # FastAPI app + endpoints
│   ├── agent/
│   │   ├── state.py               # AgentState TypedDict
│   │   ├── nodes.py               # 4 processing nodes
│   │   └── graph.py               # LangGraph state graph
│   ├── mcp/
│   │   └── server.py              # MCP server + 5 tools
│   ├── rag/
│   │   ├── ingestion.py           # PDF → chunks → vectors
│   │   └── retrieval.py           # Query → relevant chunks
│   ├── db/
│   │   ├── init.sql               # PostgreSQL schema
│   │   └── database.py            # Async DB operations
│   ├── guardrails/
│   │   └── validator.py           # Input + output validation
│   └── observability/
│       └── metrics.py             # Prometheus metrics
├── frontend/
│   ├── Dockerfile
│   ├── package.json
│   └── src/
│       └── App.js                 # Chat + Documents + Dashboard
└── monitoring/
    ├── prometheus.yml
    └── grafana/
        └── provisioning/
            └── datasources/
                └── prometheus.yml
```

---

## Running Locally

**Prerequisites:**
- Docker Desktop installed and running
- Anthropic API key

**Setup:**

```bash
# Clone the repository
git clone https://github.com/pareen-harsora/finsight.git
cd finsight

# Configure environment
cp .env.example .env
# Edit .env and add your ANTHROPIC_API_KEY

# Start all services
docker compose up --build
```

**First time build takes 8-12 minutes** — downloads models and installs dependencies.

**Access:**

| Service | URL | Credentials |
|---|---|---|
| FinSight App | http://localhost:3000 | — |
| Backend API | http://localhost:8000 | — |
| API Docs | http://localhost:8000/docs | — |
| Grafana | http://localhost:3001 | admin / admin |
| Prometheus | http://localhost:9090 | — |

---

## Sample Queries

Once a financial document is uploaded and indexed:

```
What are the main risk factors in this document?
Is the overall tone bullish or bearish?
Summarize the key points of this document
Calculate the ROI if I invested 10000 and it grew to 14500
What is the PE ratio if price is 150 and earnings per share is 10
Add Vanguard S&P 500 to my watchlist
Show my watchlist
```

---

## Known Gaps and Future Improvements

**Hybrid search:**
Current retrieval uses pure vector similarity. Adding BM25 keyword search alongside vector search would improve precision for exact terms like fund names and ticker symbols.

**Cross-encoder reranking:**
After initial retrieval, a cross-encoder reranker would re-score chunks by reading query and chunk together — significantly improving result ordering.

**Streaming responses:**
Currently the full response is generated before being sent to the frontend. Streaming would show text as it is generated, improving perceived performance.

**Amazon Bedrock integration:**
The current implementation calls the Anthropic API directly. Porting to Amazon Bedrock would enable AWS-native deployment with IAM-based auth and VPC integration.

---

## Design Decisions

**Why LangGraph over basic LangChain agents?**
LangGraph models agent logic as a state graph with conditional edges. This enables retry logic, graceful failure handling, and auditable execution traces — all essential for production agent systems.

**Why ChromaDB and PostgreSQL together?**
They serve different purposes. ChromaDB handles unstructured similarity search — find content that means something similar to this query. PostgreSQL handles exact structured queries — give me all indexed documents, or this user's watchlist. Using the right database for the right job.

**Why do financial calculations in code not in the LLM?**
LLMs occasionally make arithmetic errors. Financial calculations require deterministic precision. The calculate_metrics tool computes in Python and the LLM only explains the result — clear separation of what each layer is responsible for.

**Why semantic chunking over fixed-size?**
Fixed character splits cut mid-concept. Paragraph boundary splits keep related content together. Better chunks mean better retrieval. Better retrieval means better answers. Retrieval quality is foundational to the entire system.

---

## Author

**Pareen Suresh Harsora**

AI Engineer and Cloud Architect with 5+ years of experience building production AI systems, cloud infrastructure, and data analytics platforms.

- LinkedIn: linkedin.com/in/pareenharsora
- GitHub: github.com/pareen-harsora
- Portfolio: read.cv/pareen_harsora
- Email: pareenharsora8@gmail.com

---

## License

MIT License — feel free to use, modify, and build on this project.
