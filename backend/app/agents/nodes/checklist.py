"""Answers "which documents?" and "how do I apply?" for a known scheme from its reviewed
checklist, deterministically. Without a published checklist the question goes to retrieval."""
from langchain_core.runnables import RunnableConfig

from app.agents.state import JanSahayakState
from app.core.messages import msg
from app.services.sources.checklists import published_checklist

INTENT_KIND = {"documents": "documents", "application_process": "steps"}


def checklist_node(state: JanSahayakState, config: RunnableConfig) -> JanSahayakState:
    deps = config["configurable"]["deps"]
    kind = INTENT_KIND[state["intent"]]
    language = state.get("language", "en")
    found = published_checklist(deps.db, state["scheme_id"], kind, language)
    if not found:
        return {}
    src = found["source"]
    lines = [msg(f"checklist_{kind}", language)]
    for n, item in enumerate(found["items"], start=1):
        bullet = f"{n}." if kind == "steps" else "•"
        lines.append(f"{bullet} {item['text']} [S1]")
    if found["language"] != language:
        lines.append(f"({msg('source_language_note', language)})")
    pages = sorted({p for item in found["items"] for p in item["pages"]})
    citation = {
        "marker": "S1", "source_id": src["source_id"], "title": src["title"], "publisher": src["publisher"],
        "url": src["url"], "pages": ", ".join(map(str, pages)), "section": "Reviewed checklist",
        "version": src["version"], "effective_from": src["effective_from"], "quote": "",
    }
    return {"response": "\n".join(lines), "citations": [citation], "verification_status": "verified",
            "generation_mode": "reviewed_checklist"}


def after_checklist(state: JanSahayakState) -> str:
    return "done" if state.get("response") else "retrieve_evidence"
