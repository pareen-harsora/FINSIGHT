from typing import TypedDict, Annotated, List, Dict, Optional
import operator


class AgentState(TypedDict):
    query: str
    session_id: str
    plan: str
    tools_to_call: List[str]
    tool_arguments: Dict
    tool_calls: Annotated[List[Dict], operator.add]
    tool_results: Annotated[List[Dict], operator.add]
    synthesis: str
    has_sufficient_info: bool
    final_response: str
    sources: List[str]
    confidence: float
    retry_count: int
    error: Optional[str]
    last_failure: Optional[str]