from dataclasses import asdict

from langchain_core.runnables import RunnableConfig

from app.agents.state import JanSahayakState
from app.services.eligibility.service import evaluate_for_scheme


def eligibility_node(state: JanSahayakState, config: RunnableConfig) -> JanSahayakState:
    deps = config["configurable"]["deps"]
    outcome, results, sources = evaluate_for_scheme(deps.db, state["scheme_id"], state.get("user_facts") or {}, deps.today)
    missing = sorted({f for r in results for f in r.missing_fields})
    return {
        "eligibility": {"status": outcome.value, "rules": [asdict(r) for r in results]},
        "missing_information": missing,
        "citations": sources,
    }
