"""
FEATURE RUNNER as a LangGraph graph: takes ONE feature (one BRD document) through the agents in order.

    START -> test-cases -> review -> locators -> scripts -> execution -> finish -> END
                              |  ^        |  ^
                              v  |        v  |
                       wait_review   wait_locators        (human gates: interrupt() until a person acts)

 - an agent already succeeded or skipped is not run again, so the same graph serves start, resume and retry
   (also after a server restart, when the in-memory checkpoint is gone: the run file holds the step statuses);
 - an agent that needs a person sets the run to 'waiting' and the graph pauses in its wait node (interrupt);
   resuming re-runs the agent, which checks again and either continues or waits again;
 - a failed agent or a cancel ends the run; 'finish' builds the user-facing result (verdict, totals, problems, report).
"""
from __future__ import annotations

from typing import Any, Callable, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from .types import RuntimeAgent

FINISH = "finish"


class GraphState(TypedDict):
    run_id: str
    project_id: str


def wait_node_name(agent_id: str) -> str:
    return f"wait_{agent_id}"


def build_graph(agents: list[RuntimeAgent], *, run_agent: Callable[[str, RuntimeAgent], str], finish: Callable[[str], None],
                route_info: Callable[[str], dict[str, Any]], checkpointer: Any):
    """run_agent(run_id, agent) runs one step and returns its status; route_info(run_id) gives {status, cancelRequested}."""
    g = StateGraph(GraphState)

    def agent_node(agent: RuntimeAgent):
        def node(state: GraphState) -> dict:
            run_agent(state["run_id"], agent)
            return {}
        return node

    def wait_node(agent: RuntimeAgent):
        def node(state: GraphState) -> dict:
            info = route_info(state["run_id"])
            # pauses the graph; Command(resume=...) continues from here (back to the agent, which checks again)
            interrupt({"runId": state["run_id"], "step": agent.id, "waitingFor": info.get("waitingFor"), "message": info.get("message")})
            return {}
        return node

    def finish_node(state: GraphState) -> dict:
        finish(state["run_id"])
        return {}

    for a in agents:
        g.add_node(a.id, agent_node(a))
        if a.human_gate:
            g.add_node(wait_node_name(a.id), wait_node(a))
    g.add_node(FINISH, finish_node)
    g.add_edge(START, agents[0].id)

    for i, a in enumerate(agents):
        nxt = agents[i + 1].id if i + 1 < len(agents) else FINISH

        def route(state: GraphState, a=a, nxt=nxt) -> str:
            info = route_info(state["run_id"])
            if info.get("cancelRequested") or info.get("stepStatus", {}).get(a.id) == "failed":
                return FINISH
            if info.get("stepStatus", {}).get(a.id) == "waiting":
                return wait_node_name(a.id) if a.human_gate else FINISH
            return nxt

        targets = [nxt, FINISH] + ([wait_node_name(a.id)] if a.human_gate else [])
        g.add_conditional_edges(a.id, route, {t: t for t in dict.fromkeys(targets)})
        if a.human_gate:
            g.add_edge(wait_node_name(a.id), a.id)
    g.add_edge(FINISH, END)
    return g.compile(checkpointer=checkpointer)
