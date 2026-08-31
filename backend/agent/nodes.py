import json
import os
import anthropic
from typing import Dict
from agent.state import AgentState
from mcp.server import TOOL_DEFINITIONS, execute_tool
from observability.metrics import AGENT_RETRIES

claude = anthropic.Anthropic(api_key=os.getenv("ANTHROPIC_API_KEY"))


async def planner_node(state: AgentState) -> Dict:
    retry_context = ""
    if state.get("retry_count", 0) > 0:
        retry_context = f"""
PREVIOUS ATTEMPT FAILED:
Retry: {state['retry_count']}
Failure: {state.get('last_failure', 'Unknown')}
Previous results: {json.dumps(state.get('tool_results', [])[-2:], indent=2)}
Try a DIFFERENT approach.
"""

    tools_summary = "\n".join([
        f"- {t['name']}: {t['description'][:150]}"
        for t in TOOL_DEFINITIONS
    ])

    # Get list of indexed documents for context
    tool_results = state.get("tool_results", [])
    previous_search_results = ""
    for r in tool_results:
        if r.get("status") == "success" and r.get("tool") == "search_documents":
            result = r.get("result", {})
            if result.get("found") and result.get("chunks"):
                chunks_text = "\n".join([
                    c["text"][:200] for c in result["chunks"][:3]
                ])
                previous_search_results = f"\nPreviously retrieved text:\n{chunks_text}"

    response = claude.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=1000,
        messages=[{"role": "user", "content": f"""You are a financial research assistant.

User question: {state['query']}

Available tools:
{tools_summary}

{retry_context}
{previous_search_results}

IMPORTANT RULES:
1. For sentiment questions: FIRST call search_documents to get text, THEN call analyze_sentiment with that text
2. For summary questions: call summarize_document with the exact filename
3. For calculation questions: call calculate_metrics with the numbers
4. For watchlist questions: call manage_watchlist
5. For general document questions: call search_documents

If you need to analyze sentiment, you must search first to get the text to analyze.

Respond ONLY with valid JSON:
{{
    "plan": "Your reasoning here",
    "tools_to_call": ["tool_name_1"],
    "tool_arguments": {{
        "tool_name_1": {{"param": "value"}}
    }}
}}

Maximum 2 tools per iteration."""}]
    )

    try:
        text = response.content[0].text.strip()
        if "```" in text:
            text = text.split("```")[1]
            if text.startswith("json"):
                text = text[4:]
        plan = json.loads(text)
        return {
            "plan": plan.get("plan", ""),
            "tools_to_call": plan.get("tools_to_call", []),
            "tool_arguments": plan.get("tool_arguments", {})
        }
    except Exception:
        return {
            "plan": "Fallback: basic search",
            "tools_to_call": ["search_documents"],
            "tool_arguments": {
                "search_documents": {"query": state["query"]}
            }
        }


async def tool_executor_node(state: AgentState) -> Dict:
    new_calls, new_results = [], []
    tool_results_so_far = state.get("tool_results", [])

    for tool_name in state.get("tools_to_call", []):
        arguments = state.get("tool_arguments", {}).get(tool_name, {})

        # Smart injection: if calling analyze_sentiment without text,
        # automatically inject text from previous search results
        if tool_name == "analyze_sentiment" and not arguments.get("text"):
            for prev_result in reversed(tool_results_so_far):
                if (prev_result.get("tool") == "search_documents"
                        and prev_result.get("status") == "success"):
                    result = prev_result.get("result", {})
                    if result.get("chunks"):
                        combined_text = "\n\n".join([
                            c["text"] for c in result["chunks"][:5]
                        ])
                        arguments["text"] = combined_text
                        print(f"Auto-injected search text into sentiment analysis")
                        break

            # Also inject from current iteration's results
            if not arguments.get("text"):
                for r in new_results:
                    if (r.get("tool") == "search_documents"
                            and r.get("status") == "success"):
                        result = r.get("result", {})
                        if result.get("chunks"):
                            combined_text = "\n\n".join([
                                c["text"] for c in result["chunks"][:5]
                            ])
                            arguments["text"] = combined_text
                            break

            # Last resort: search for sentiment-related content
            if not arguments.get("text"):
                print("No text found for sentiment - searching document first")
                search_result = await execute_tool(
                    "search_documents",
                    {"query": "outlook performance risk strategy tone", "n_results": 5}
                )
                if (isinstance(search_result, dict)
                        and search_result.get("chunks")):
                    arguments["text"] = "\n\n".join([
                        c["text"] for c in search_result["chunks"][:5]
                    ])

        try:
            result = await execute_tool(tool_name, arguments)
            new_calls.append({
                "tool": tool_name,
                "status": "success"
            })
            new_results.append({
                "tool": tool_name,
                "result": result,
                "status": "success"
            })
            print(f"Tool {tool_name} succeeded")

        except Exception as e:
            error_msg = str(e)
            print(f"Tool {tool_name} failed: {error_msg}")
            new_calls.append({
                "tool": tool_name,
                "status": "failed",
                "error": error_msg
            })
            new_results.append({
                "tool": tool_name,
                "result": None,
                "status": "failed",
                "error": error_msg
            })

    all_failed = (
        all(r["status"] == "failed" for r in new_results)
        if new_results else True
    )
    last_failure = None
    if all_failed:
        last_failure = "; ".join([
            f"{r['tool']}: {r.get('error', 'Unknown')}"
            for r in new_results
            if r["status"] == "failed"
        ])

    return {
        "tool_calls": new_calls,
        "tool_results": new_results,
        "last_failure": last_failure
    }


async def synthesizer_node(state: AgentState) -> Dict:
    successful = [
        r for r in state.get("tool_results", [])
        if r["status"] == "success"
    ]

    if not successful:
        return {
            "synthesis": "No results available.",
            "confidence": 0.1,
            "has_sufficient_info": False
        }

    results_text = ""
    for r in successful:
        results_text += f"\n=== {r['tool']} ===\n"
        results_text += json.dumps(r['result'], indent=2)[:1000]
        results_text += "\n"

    response = claude.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=600,
        messages=[{"role": "user", "content": f"""Question: {state['query']}

Tool results:
{results_text}

Synthesize and evaluate. Respond ONLY with valid JSON:
{{
    "synthesis": "Combined understanding of what the results tell us",
    "confidence": 0.85,
    "has_sufficient_info": true
}}

Confidence guide:
- 0.8-1.0: Clear answer with good sources
- 0.6-0.8: Good answer with minor gaps
- 0.4-0.6: Partial answer
- Below 0.4: Insufficient information"""}]
    )

    try:
        text = response.content[0].text.strip()
        if "```" in text:
            text = text.split("```")[1]
            if text.startswith("json"):
                text = text[4:]
        result = json.loads(text)
        return {
            "synthesis": result.get("synthesis", ""),
            "confidence": float(result.get("confidence", 0.5)),
            "has_sufficient_info": result.get("has_sufficient_info", False)
        }
    except Exception:
        return {
            "synthesis": response.content[0].text,
            "confidence": 0.5,
            "has_sufficient_info": True
        }


async def response_generator_node(state: AgentState) -> Dict:
    sources = []
    for result in state.get("tool_results", []):
        if result["status"] == "success" and result.get("result"):
            r = result["result"]
            if isinstance(r, dict) and "chunks" in r:
                for chunk in r.get("chunks", []):
                    s = chunk.get("source")
                    if s and s not in sources:
                        sources.append(s)

    confidence = state.get("confidence", 0.5)
    confidence_note = ""
    if confidence < 0.5:
        confidence_note = "\n\n⚠️ **Low confidence**: Please verify from primary sources."
    elif confidence < 0.7:
        confidence_note = "\n\n📊 **Moderate confidence**: Consider verifying key points."

    sources_text = (
        f"\n\n**Sources**: {', '.join(sources)}"
        if sources else ""
    )

    response = claude.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=1500,
        messages=[{"role": "user", "content": f"""Question: {state['query']}

Research findings:
{state.get('synthesis', 'No findings available')}

Write a clear, professional financial research response.
Be direct and specific.
Use only information from the findings above.
If sentiment was analyzed, clearly state bullish/bearish/neutral with reasoning."""}]
    )

    return {
        "final_response": (
            response.content[0].text + confidence_note + sources_text
        ),
        "sources": sources
    }