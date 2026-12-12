# Build status against the implementation guide

Last updated: 2026-12-12. Everything below was run locally: 153 backend tests pass with Tesseract language data available (one more runs only against a real Redis), the frontend type-checks and builds, and a live server was smoke-tested in a browser on the synthetic demo data.

## Done (vertical slice, guide section 20)

| Guide section | What exists |
|---|---|
| 7 Source governance | Manifest validation (official domains only), SHA-256, duplicate detection, pending → approved/rejected → superseded, audit events |
| 7.3 Parsing/chunking | PyMuPDF page by page, real page numbers, heading detection, section-based chunks, pages without text flagged for OCR |
| 8 Retrieval | BM25 that handles Devanagari, optional Chroma + Gemini embeddings, RRF fusion, DB-side filters (approved, in effect, jurisdiction + central), abstention on low coverage |
| 8.3–8.5 Answering | Evidence-only prompt, documents treated as data, deterministic verifier (citation validity, numbers must appear in cited text), extractive fallback |
| 9 LangGraph | classify → route → retrieve → compose/verify, or → eligibility → deterministic message; dependencies injected per request; recursion limit |
| Scheme summaries | Versioned per language, draft → approved/rejected → superseded; numbers must appear on cited pages; hidden when the source is no longer approved; language fallback to English; admin review screen at `#/admin` (cited page text beside the draft, numbers highlighted, author cannot approve own draft, author/reviewer identity from real accounts) |
| 16 Staff accounts | Email/password accounts (scrypt), reviewer/admin roles, HTTP-only SameSite=Strict session cookies with server-side revocation, CSRF token, 15-minute lockout after 5 failures, forced change of temporary passwords, People screen for admins, CLI for the first admin; audit log uses account ids |
| 17 Two-factor sign-in | TOTP (RFC 6238), required for admins and optional for reviewers; QR setup; 10 single-use recovery codes; secrets encrypted with AES-GCM; replay protection; lockout after 5 wrong codes; admin and CLI reset; the session is held at the code step until it's verified |
| 18 Password reset by email | Single-use links that expire after 30 minutes (stored as SHA-256), same answer for every email, 3 requests an hour per account, sign-out everywhere, "password changed" notice email; admins can email a link from People; two-factor and lockouts stay in place; SMTP or console (dev) sender; links built from PUBLIC_BASE_URL |
| 10 Eligibility | Versioned rules; operators eq/ne/lt/lte/gt/gte/between/in/not_in; AND across rules; conflict detection; drafts block matches; effective dates; review requires an approved source |
| 14 API | chat, schemes, scheme detail, scheme sections (about/eligibility/documents/application, quoted from approved documents by heading), eligibility-fields, eligibility/evaluate, feedback, health; admin schemes/sources/rules + review |
| 15 Frontend | Mobile-first pink/plum app: home (search, check-eligibility and saved tiles, ask card, scheme list), scheme detail (header with share/save, "see if you may qualify" banner, section accordions with page citations, inline eligibility check), saved schemes (on-device only), ask/chat; en/hi/mr with the bundled Mukta font |
| 19 Rate limits, timeouts | Per-client limits (chat, sign-in, password reset, feedback, eligibility, global) with Retry-After; 64 KB JSON cap; request timeout; LLM/embedding timeouts; trusted-proxy aware client address |
| 20 Migrations | Alembic, applied at startup; databases made before migrations are matched to their revision and upgraded; a test fails if models and migrations drift |
| 21 Conversation | Follow-up questions use recent turns (kept only in the browser tab); with an LLM, questions are rewritten into standalone English and Marathi search queries; LLM intent classification when keywords miss, validated against the allowed intents |
| 22 Cross-lingual search | en/hi/mr glossary: each translated phrasing must pass the coverage checks on its own; Marathi questions now find English documents without an LLM |
| 23 Reranker | Deterministic: prefers the section that answers the question type and in-order word pairs; pluggable for a cross-encoder |
| 24 Answer translation | With an LLM, quotes in another language are translated, and the translation is used only if every citation marker and number survives |
| 25 Checklists | Reviewed documents-to-bring and steps-to-apply lists per scheme and language, each item cited to pages with the number check, four-eyes review; shown on the scheme page and used to answer "which documents?"/"how to apply?" for a known scheme |
| 26 Evaluation harness | `scripts/evaluate.py`: recall@k by source and page, abstention accuracy, clarification, citation precision, per-category results, threshold sweep, CI gate |
| 27 Identity-provider sign-in | OpenID Connect with PKCE, single-use browser-bound state, full ID-token checks, existing accounts only, optional trust of provider MFA, password sign-in can be turned off |
| 28 Release 2 | OCR for scanned pages (Tesseract, optional; OCR pages marked for reviewers); official-document change detection with saved copies and admin alerts; staff Overview (queues, sources, change status, feedback, source review); scheme comparison from reviewed data; "Updated" badge on saved schemes (on-device only); voice questions and read-aloud answers through the browser; review digest emails |
| 29 Rule review screen | Staff screen to draft eligibility rules (conditions shown back in plain words), review them beside the cited page text and the version in force, with a warning when another rule on the scheme sets the same field; rules now record their author and need a second reviewer (existing rules get their author from the audit log) |
| 30 Shared rate limits | `RATE_LIMIT_REDIS_URL`: one sliding window in Redis for every worker and server (atomic script, Redis clock); if Redis is unreachable each process counts on its own for 30 s and logs it |
| 31 Opt-in scheme alerts | "Tell me when this changes" on a scheme page: Web Push with no name, number or account; sent when a source, summary, checklist or rule for the scheme is approved, at most once an hour per browser; only to known push services; encryption checked against RFC 8291's test vector |
| 32 Real OCR | Scanned pages go to the Tesseract program (PyMuPDF's built-in OCR drops the spaces between Devanagari words); tested on a scanned page in English, Hindi and Marathi; missing program or language data is reported before a document is processed |

## Not built yet

1. **Real data.** No official document has been registered. The first 1–3 schemes need to be chosen (guide section 23). This needs the department: which schemes, and the current official PDFs.
2. **The evaluation questions.** The harness exists; the 50–100 reviewed questions can only be written against real documents. Then run `evaluate.py --sweep` and set the thresholds in `retriever.py`.
3. **Semantic search benchmark.** `VECTOR_BACKEND=chroma` needs an embedding model chosen and benchmarked on en/hi/mr with the evaluation set.
4. **Real push delivery not yet seen end to end.** The encryption matches the RFC and the server path is tested against a fake push service, but automated browsers refuse push subscriptions, so a real phone receiving an alert hasn't been checked. Try it once in a normal Chrome or Edge window over HTTPS (or localhost) with `VAPID_*` set.
5. **Redis store not run against a real Redis.** Its fallback and wiring are tested; the Redis script runs only with `REDIS_TEST_URL` set, and no Redis was available here.
6. **SMS alerts.** Deliberately not built: they need phone numbers and consent records. Web Push covers smartphones without collecting either.
7. **Native speech in every browser.** Voice uses the browser's own speech service (good in Chrome and Edge, missing in Firefox). An on-premise speech model would avoid sending audio to the browser vendor.

## Needs human review

- Hindi and Marathi strings in `backend/app/core/messages.py` and `frontend/src/i18n.ts`, and the cross-lingual glossary in `backend/app/services/retrieval/glossary.py`: written by the developer, not yet checked by a native speaker.
- The stopword lists in `backend/app/services/retrieval/text.py`.
- Model names in `.env`: check them against the provider's current documentation before use.
- Which identity provider the department uses, and whether its multi-factor sign-in should be trusted (`OIDC_TRUST_IDP_MFA`).
