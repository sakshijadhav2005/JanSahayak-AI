# Evaluation set

The guide asks for at least 50–100 manually reviewed questions before the MVP. Write them **after** the first real sources are registered, so expected answers point to real pages.

One JSON object per line in `questions.jsonl`:

```json
{"id": "Q001", "language": "mr", "question": "...", "jurisdiction": "Maharashtra",
 "category": "direct|ambiguous|multilingual|outdated_trap|conflict|missing_facts|prompt_injection|out_of_scope",
 "expected_source_ids": ["MH-SCHEME-0001"], "expected_pages": [3],
 "expected_behavior": "answer_with_citation|abstain|ask_clarification",
 "notes": "who reviewed it and when"}
```

Measure at least: Recall@k for `expected_source_ids`/`expected_pages`, abstention correctness for `abstain` cases, and citation precision (does the cited page support the claim). Recalibrate the thresholds in `backend/app/services/retrieval/retriever.py` with this set; don't tune them by feel.
