# CPU PDF upload workflow

Run notebooks/17_upload_workflow_setup.ipynb after installing. Launch app/upload_app.py
with the same proxy settings. Earlier app/core_app.py and app/dashboard.py remain intact.

## What works

Upload one original and optionally numbered addenda, preserve source PDF hashes and
versions, reuse page extraction and warehouse loading, select rule candidate spans,
review evidence with the existing append-only service, and export accepted items.
No GPU or paid API is used. Packet limit: 12 PDFs, 50 MiB total, 250 pages.

Repeated identical packets reuse processing artifacts and candidate identities.
Changed file contents preserve earlier versions and reviews. The app does not infer
which version or amendment supersedes another. Processing source/text and candidate
imports are separate transactions; a failure may leave source/text committed. The
status artifact explains this, and retrying the same packet safely completes the load.
Partially failed extraction is retained on disk but is not loaded as a complete packet.

Scanned/low-text pages remain flagged. No automatic OCR or human approval occurs.
An empty rules output is not evidence of no requirements. Candidate paragraphs may
bundle obligations; reviewers can correct them or mark them for follow-up. Adding
missing requirements, interactive splitting and LLM processing are not included yet.

## Warehouse interpretation

To reuse the existing candidate/review lineage, the legacy core.model_runs and
core.model_responses tables store this deterministic method explicitly as
model_id=deterministic/rules-v1, approach=rules_v1, method_kind=deterministic_rules.
There are no token counts, GPU receipts or fabricated generation times. Existing
warehouse report fields named model_calls can include these rule executions after
dbt refresh; filter approach != rules_v1 when reporting actual LLM calls. Do not
report operational upload results as held-out experimental results. Evaluation on
new documents still requires a frozen protocol and reviewed answer key.

Source URL metadata is recorded, not downloaded or independently verified. User
upload observations use upload://sha256 identities. Existing agency+solicitation
matches reuse their warehouse ID and source-page metadata; title conflicts stop.

## Setup and testing

Only pypdf==6.21.0 is installed into .venv-de if missing. Dashboard uses its existing
environment; extraction runs in a subprocess using .venv-de to avoid altering it.
The UI still requires PostgreSQL to be running. No migration is needed.
Database tests create temporary gbr_upload_test_* databases, load only synthetic
data, and drop those databases afterward. They never write test data into the
production database. The account needs the same createdb permission used by the
existing backup/restore verification.

## First real use

Use a genuinely new, text-based public solicitation PDF. Enter its actual agency,
number and title. If using addenda, click Show addendum fields, enter printed numbers,
and confirm them. Do not call a test upload an official agency document. After
processing, choose the solicitation on Review & checklist, inspect the source, save
an actual reviewed decision, then export the checklist. Inspect text flags in
Document explorer. Use a development packet for this integration test; reserve a
separate untouched packet for final evaluation.
