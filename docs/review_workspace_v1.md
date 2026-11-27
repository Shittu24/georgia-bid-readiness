# Review and checklist workspace

CPU only, using the existing dashboard environment and PostgreSQL migrations 001–005.
Run the installer, then notebooks/16_review_checklist_setup.ipynb. Start app/core_app.py
instead of app/dashboard.py with the existing proxy flags. The original dashboard
is reachable as Document explorer and is not modified by the installer.

## Included

- Live checklist from current candidate and split assertions, plus accepted ungrouped reviews.
- Exact evidence and page references; PDF download in the review screen when the recorded PDF exists.
- Accept, correct, reject, or request follow-up with an explicitly confirmed reviewer decision.
- Atomic append-only saves, stale-form protection and source-evidence checks.
- Review history, CSV/JSON downloads, and recorded amendment relationships.
- Manual stage/category tags saved in review-event notes (not claimed as model classification).

The app uses live reporting views, so dbt refresh is not needed to see a saved decision.
Existing dbt materializations need a separate dbt build to reflect changes. Do not
rerun historical fixed-batch promotion scripts to reapply old decisions after editing:
their fixed expected reviews may now be stale. Revised canonical items appear as
accepted ungrouped items pending a new grouping decision; no automatic regrouping
or supersession is inferred. Existing relation status becomes unusable if its source
review is superseded. Split parents are read-only here to avoid double counting.

## What the counts mean

Checklist rows are reviewed source assertions, not necessarily unique obligations.
The existing pilot normally has 18 source items across 17 groups, including four
split items. Actual current counts are reported by the setup script. Multiple sources
and contradictory instructions can remain. Nothing here certifies completeness or
eligibility. Unknown stage/category is preserved for older reviews.

## Remaining integration

This package reads candidates already loaded in PostgreSQL. It does not import the
new sections-v2/rules experiment files, accept new PDF uploads, run inference, create
missing requirements, or create amendment relations. Those adapters and upload flow
are the next core deliverable. Do not represent this as a complete upload-based app yet.
Corrected checklist quality is separate from raw-model evaluation.

This is a single-user school Jupyter prototype. Reviewer identity is user-entered;
it is not a separate authenticated identity service. The school session controls access.
No new school Python packages or database migrations are installed by this package.

## Validation

Run tests/test_interactive_review.py using .venv-de with GBR_RUN_DB_TESTS=1.
Database tests reuse the existing synthetic fixtures and roll back all their rows.
Run tests/test_review_app.py with a Python containing Streamlit and pytest; UI tests
use synthetic service responses. Local database testing used PostgreSQL 18;
the setup notebook repeats database tests on school PostgreSQL 17.

## Try it

1. Choose Hotel Feasibility Analysis and inspect the checklist and source evidence.
2. Download CSV and JSON; inspect the four split items and group IDs.
3. Open Review candidates and inspect a source and its history.
4. Save only an actual decision you intend to make. Saving appends a new review and
   can invalidate the previous grouping. Do not create fake live reviews for testing.
5. Switch to Document explorer to use the existing document/page dashboard.

Rollback: stop Streamlit and relaunch app/dashboard.py to return to the old explorer.
Keep database review history; corrections require another review, not row deletion.
