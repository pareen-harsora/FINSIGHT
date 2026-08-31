import json
import os
import anthropic
from typing import Any, Dict, List
from rag.retrieval import retrieve_relevant_chunks
from db.database import add_to_watchlist, get_watchlist, remove_from_watchlist
from observability.metrics import track_tool_call

claude = anthropic.Anthropic(api_key=os.getenv("ANTHROPIC_API_KEY"))

TOOL_DEFINITIONS = [
    {
        "name": "search_documents",
        "description": """Searches ingested financial documents using semantic similarity.
        USE THIS for questions about fund performance, risks, company financials, analyst opinions.
        DO NOT USE for math calculations (use calculate_metrics) or whole document overviews (use summarize_document).
        Returns relevant text chunks with source citations.""",
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Search query in natural language"
                },
                "n_results": {
                    "type": "integer",
                    "description": "Number of chunks to retrieve",
                    "default": 5
                },
                "source_filter": {
                    "type": "string",
                    "description": "Optional: limit to specific document filename"
                }
            },
            "required": ["query"]
        }
    },
    {
        "name": "calculate_metrics",
        "description": """Performs precise financial calculations.
        USE THIS for: pe_ratio, roi, portfolio_weight, cagr, sharpe_ratio.
        DO NOT USE for finding information in documents.""",
        "input_schema": {
            "type": "object",
            "properties": {
                "metric": {
                    "type": "string",
                    "enum": ["pe_ratio", "roi", "portfolio_weight", "cagr", "sharpe_ratio"]
                },
                "values": {
                    "type": "object",
                    "description": "Input values for the calculation"
                }
            },
            "required": ["metric", "values"]
        }
    },
    {
        "name": "summarize_document",
        "description": """Generates structured summary of a specific uploaded document.
        USE THIS when user wants overview of a specific file.
        DO NOT USE for specific detail questions (use search_documents instead).""",
        "input_schema": {
            "type": "object",
            "properties": {
                "document_name": {
                    "type": "string",
                    "description": "Exact filename to summarize"
                },
                "focus_area": {
                    "type": "string",
                    "enum": ["all", "performance", "risk", "outlook", "fees"],
                    "default": "all"
                }
            },
            "required": ["document_name"]
        }
    },
    {
        "name": "analyze_sentiment",
        "description": """Analyzes sentiment and tone of financial text.
        USE THIS when user asks about tone, outlook, bullish/bearish language.
        DO NOT USE for finding specific facts.""",
        "input_schema": {
            "type": "object",
            "properties": {
                "text": {
                    "type": "string",
                    "description": "Financial text to analyze"
                },
                "context": {
                    "type": "string",
                    "description": "Optional context about the document type"
                }
            },
            "required": ["text"]
        }
    },
    {
        "name": "manage_watchlist",
        "description": """Manages user's personal watchlist of funds and companies.
        USE THIS when user says add/show/remove from watchlist.""",
        "input_schema": {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": ["add", "get", "remove"]
                },
                "item_name": {
                    "type": "string",
                    "description": "Fund or company name"
                },
                "item_type": {
                    "type": "string",
                    "enum": ["fund", "stock", "etf", "company"],
                    "default": "fund"
                }
            },
            "required": ["action"]
        }
    }
]


@track_tool_call("search_documents")
async def search_documents_tool(query: str,
                                 n_results: int = 5,
                                 source_filter: str = None) -> Dict:
    chunks = retrieve_relevant_chunks(
        query=query,
        n_results=n_results,
        source_filter=source_filter
    )
    if not chunks:
        return {
            "found": False,
            "message": "No relevant content found. Make sure documents are uploaded and indexed.",
            "chunks": []
        }
    return {
        "found": True,
        "query": query,
        "results_count": len(chunks),
        "chunks": [
            {
                "text": c["text"],
                "source": c["source"],
                "page": c["page"],
                "relevance_score": c["relevance_score"]
            }
            for c in chunks
        ]
    }


@track_tool_call("calculate_metrics")
async def calculate_metrics_tool(metric: str, values: Dict) -> Dict:
    if metric == "pe_ratio":
        price = float(values["price"])
        eps = float(values["earnings_per_share"])
        if eps == 0:
            return {"error": "EPS cannot be zero"}
        pe = price / eps
        return {
            "metric": "P/E Ratio",
            "result": round(pe, 2),
            "formula": f"{price} / {eps} = {pe:.2f}",
            "interpretation": f"Investors pay ${pe:.2f} per $1 of earnings"
        }

    elif metric == "roi":
        gain = float(values["gain"])
        cost = float(values["cost"])
        if cost == 0:
            return {"error": "Cost cannot be zero"}
        roi = ((gain - cost) / cost) * 100
        return {
            "metric": "ROI",
            "result": round(roi, 2),
            "formula": f"({gain} - {cost}) / {cost} x 100 = {roi:.2f}%"
        }

    elif metric == "portfolio_weight":
        asset = float(values["asset_value"])
        total = float(values["total_portfolio"])
        if total == 0:
            return {"error": "Total portfolio cannot be zero"}
        weight = (asset / total) * 100
        return {
            "metric": "Portfolio Weight",
            "result": round(weight, 2),
            "formula": f"{asset} / {total} x 100 = {weight:.2f}%"
        }

    elif metric == "cagr":
        start = float(values["start_value"])
        end = float(values["end_value"])
        years = float(values["years"])
        if start == 0 or years == 0:
            return {"error": "Start value and years cannot be zero"}
        cagr = ((end / start) ** (1 / years) - 1) * 100
        return {
            "metric": "CAGR",
            "result": round(cagr, 2),
            "formula": f"({end}/{start})^(1/{years}) - 1 = {cagr:.2f}%"
        }

    elif metric == "sharpe_ratio":
        ret = float(values["portfolio_return"])
        rf = float(values["risk_free_rate"])
        std = float(values["std_deviation"])
        if std == 0:
            return {"error": "Standard deviation cannot be zero"}
        sharpe = (ret - rf) / std
        return {
            "metric": "Sharpe Ratio",
            "result": round(sharpe, 2),
            "assessment": "Good" if sharpe > 1.0 else "Acceptable" if sharpe > 0.5 else "Below average"
        }

    return {"error": f"Unknown metric: {metric}"}


@track_tool_call("summarize_document")
async def summarize_document_tool(document_name: str,
                                   focus_area: str = "all") -> Dict:
    queries = {
        "all": [
            f"{document_name} overview objective",
            f"{document_name} performance returns",
            f"{document_name} risk factors",
            f"{document_name} outlook strategy"
        ],
        "performance": [f"{document_name} performance returns results"],
        "risk": [f"{document_name} risk factors volatility uncertainty"],
        "outlook": [f"{document_name} outlook forecast future strategy"],
        "fees": [f"{document_name} fees expense ratio costs"]
    }

    all_chunks = []
    for q in queries.get(focus_area, queries["all"]):
        chunks = retrieve_relevant_chunks(
            query=q,
            n_results=3,
            source_filter=document_name
        )
        all_chunks.extend(chunks)

    if not all_chunks:
        return {
            "error": f"Document '{document_name}' not found or not indexed."
        }

    seen, unique = set(), []
    for c in all_chunks:
        if c["text"] not in seen:
            seen.add(c["text"])
            unique.append(c)

    context = "\n\n---\n\n".join([
        f"[Page {c['page']}]: {c['text']}"
        for c in unique[:10]
    ])

    response = claude.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=1000,
        messages=[{
            "role": "user",
            "content": f"""Summarize '{document_name}' focused on: {focus_area}

Excerpts:
{context}

Provide:
1. Document Overview (2-3 sentences)
2. Key Points (bullet points)
3. Notable Risks or Concerns
4. Main Conclusions

Only use information from the excerpts provided."""
        }]
    )

    return {
        "document": document_name,
        "focus_area": focus_area,
        "summary": response.content[0].text,
        "chunks_analyzed": len(unique)
    }


@track_tool_call("analyze_sentiment")
async def analyze_sentiment_tool(text: str,
                                  context: str = "financial document") -> Dict:
    response = claude.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=400,
        messages=[{
            "role": "user",
            "content": f"""Analyze sentiment of this {context} text.

Text: {text[:2000]}

Respond ONLY with valid JSON:
{{
    "sentiment": "bullish" or "bearish" or "neutral",
    "confidence": 0.85,
    "tone": "optimistic" or "cautious" or "pessimistic" or "neutral",
    "key_phrases": ["phrase1", "phrase2"],
    "reasoning": "One sentence explanation"
}}"""
        }]
    )
    try:
        return json.loads(response.content[0].text)
    except json.JSONDecodeError:
        return {
            "sentiment": "neutral",
            "confidence": 0.0,
            "error": "Could not parse response"
        }


@track_tool_call("manage_watchlist")
async def manage_watchlist_tool(action: str,
                                 item_name: str = None,
                                 item_type: str = "fund") -> Dict:
    if action == "add":
        if not item_name:
            return {"error": "item_name required for add"}
        await add_to_watchlist(item_name, item_type)
        return {
            "action": "added",
            "item": item_name,
            "message": f"'{item_name}' added to your watchlist"
        }

    elif action == "get":
        items = await get_watchlist()
        return {
            "action": "retrieved",
            "count": len(items),
            "items": [
                {"name": i["item_name"], "type": i["item_type"]}
                for i in items
            ]
        }

    elif action == "remove":
        if not item_name:
            return {"error": "item_name required for remove"}
        removed = await remove_from_watchlist(item_name)
        return {
            "action": "removed" if removed else "not_found",
            "item": item_name
        }

    return {"error": f"Unknown action: {action}"}


async def execute_tool(tool_name: str, arguments: Dict) -> Any:
    tool_map = {
        "search_documents": lambda: search_documents_tool(
            query=arguments.get("query", ""),
            n_results=arguments.get("n_results", 5),
            source_filter=arguments.get("source_filter")
        ),
        "calculate_metrics": lambda: calculate_metrics_tool(
            metric=arguments.get("metric", ""),
            values=arguments.get("values", {})
        ),
        "summarize_document": lambda: summarize_document_tool(
            document_name=arguments.get("document_name", ""),
            focus_area=arguments.get("focus_area", "all")
        ),
        "analyze_sentiment": lambda: analyze_sentiment_tool(
            text=arguments.get("text", ""),
            context=arguments.get("context", "financial document")
        ),
        "manage_watchlist": lambda: manage_watchlist_tool(
            action=arguments.get("action", "get"),
            item_name=arguments.get("item_name"),
            item_type=arguments.get("item_type", "fund")
        )
    }

    if tool_name not in tool_map:
        return {"error": f"Unknown tool: {tool_name}"}

    return await tool_map[tool_name]()