from langgraph.graph import StateGraph, END
from typing import Literal
from agent.state import AgentState
from agent.nodes import (planner_node, tool_executor_node,
                          synthesizer_node, response_generator_node)
from observability.metrics import AGENT_RETRIES

MAX_RETRIES = 2


def route_after_execution(state: AgentState) -> Literal["synthesizer", "planner", "response_generator"]:
    tool_results = state.get("tool_results", [])
    retry_count = state.get("retry_count", 0)
    tools_called = state.get("tools_to_call", [])
    n_latest = len(tools_called) if tools_called else 1
    latest = tool_results[-n_latest:] if tool_results else []

    all_failed = all(r["status"] == "failed" for r in latest) if latest else True

    if all_failed and retry_count < MAX_RETRIES:
        AGENT_RETRIES.inc()
        return "planner"
    elif all_failed:
        return "response_generator"
    else:
        return "synthesizer"


def route_after_synthesis(state: AgentState) -> Literal["response_generator", "planner"]:
    confidence = state.get("confidence", 0.0)
    retry_count = state.get("retry_count", 0)
    has_info = state.get("has_sufficient_info", False)

    if confidence >= 0.65 or has_info:
        return "response_generator"
    elif retry_count < MAX_RETRIES:
        AGENT_RETRIES.inc()
        return "planner"
    else:
        return "response_generator"


def increment_retry(state: AgentState) -> dict:
    return {"retry_count": state.get("retry_count", 0) + 1}


def build_agent_graph():
    graph = StateGraph(AgentState)
    graph.add_node("planner", planner_node)
    graph.add_node("tool_executor", tool_executor_node)
    graph.add_node("increment_retry", increment_retry)
    graph.add_node("synthesizer", synthesizer_node)
    graph.add_node("response_generator", response_generator_node)

    graph.set_entry_point("planner")
    graph.add_edge("planner", "tool_executor")
    graph.add_conditional_edges(
        "tool_executor", route_after_execution,
        {"synthesizer": "synthesizer",
         "planner": "increment_retry",
         "response_generator": "response_generator"}
    )
    graph.add_edge("increment_retry", "planner")
    graph.add_conditional_edges(
        "synthesizer", route_after_synthesis,
        {"response_generator": "response_generator",
         "planner": "increment_retry"}
    )
    graph.add_edge("response_generator", END)
    return graph.compile()


async def run_agent(query: str, session_id: str = "default") -> dict:
    initial_state = AgentState(
        query=query, session_id=session_id, plan="",
        tools_to_call=[], tool_arguments={},
        tool_calls=[], tool_results=[],
        synthesis="", has_sufficient_info=False,
        final_response="", sources=[],
        confidence=0.0, retry_count=0,
        error=None, last_failure=None
    )
    agent = build_agent_graph()
    final_state = await agent.ainvoke(initial_state)
    return {
        "response": final_state.get("final_response", "No response generated"),
        "sources": final_state.get("sources", []),
        "confidence": final_state.get("confidence", 0.0),
        "tools_used": list(set([
            tc["tool"] for tc in final_state.get("tool_calls", [])
            if tc.get("status") == "success"
        ])),
        "tool_calls": final_state.get("tool_calls", []),
        "retry_count": final_state.get("retry_count", 0),
        "plan": final_state.get("plan", "")
    }