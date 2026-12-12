# Source manifests

One JSON file per official document version. The PDFs themselves are **not** committed (see `.gitignore`); keep them in `data/raw/` locally or in private object storage.

`TEMPLATE.json` shows every field. Rules enforced by `backend/app/services/sources/manifest.py`:

- `source_url` must be `https://` on a `.gov.in` or `.nic.in` domain.
- `language` is one of `en`, `hi`, `mr`.
- `document_type` is one of `guideline`, `gr`, `notification`, `faq`, `procedure_manual`, `scheme_page`.
- `effective_to` cannot be before `effective_from`.
- `scheme_id`, if set, must already exist (create it with `POST /api/v1/admin/schemes`).

Copy the publisher's own title, dates and version wording exactly. Leave a date empty rather than guess it.

Discovery portals to start from (confirm that each document is current before you register it):
myScheme (https://www.myscheme.gov.in/), MahaSchemes (https://mahaschemes.maharashtra.gov.in/),
Aaple Sarkar (https://aaplesarkar.mahaonline.gov.in/) and MahaDBT (https://mahadbt.maharashtra.gov.in/).
