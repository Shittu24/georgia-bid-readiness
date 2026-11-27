# Georgia Bid Readiness

An individual CS 7050 project by Ibrahim Shittu at Kennesaw State University.

This prototype turns procurement PDFs into candidate requirements, retains their source evidence, and lets a reviewer approve, edit, reject, or split items before exporting a checklist. It combines a PostgreSQL warehouse, dbt reporting, a rules baseline, Qwen extraction, and a Streamlit interface.

**Status:** the workflow is implemented. Extraction is not complete enough for unattended use. The application does not determine eligibility or guarantee a complete bid checklist.

## Final evaluation

One previously unused Decatur County solicitation (DC-2025-02), seven pages, and 65 approved page-level atomic requirements. Original RFP only; amendment completeness was not established.

| Method | Matched requirements | Precision | Recall | F1 |
|---|---:|---:|---:|---:|
| Rules: action matching | 12 / 65 | 50.0% | 18.5% | 27.0% |
| Qwen: action matching | 14 / 65 | 70.0% | 21.5% | 32.9% |
| Qwen: evidence-supported matching | 7 / 65 | 35.0% | 10.8% | 16.5% |

Rules produced 24 paragraph outputs. Qwen produced 20 usable outputs from four valid responses; three responses failed validation. One output can match at most one atomic label, even if it bundles several obligations. The rules evidence-supported scores equal their action scores. These are small-case results, not evidence of broad reliability or measured time savings.

- [Final report](reports/final/Georgia_Bid_Readiness_Final_Report.pdf)
- [Approved scoring and individual decisions](results/final_evaluation/scoring_approved.json)
- [Readable scoring report](results/final_evaluation/Final_Evaluation_Results.html) (download and open locally)
- [Frozen inputs and raw predictions](results/final_evaluation/artifacts/)
- [Review disclosure](results/final_evaluation/human_review_record.json)

Scoring proposals were AI-assisted. Ibrahim and five others independently reviewed them, as confirmed by Ibrahim. Individual rating sheets were not collected in the project artifacts; inter-rater agreement was not measured.

## What is implemented

- PDF ingestion with checksums, document versions, repeat-load protection, and processing history.
- Page extraction and text-quality flags for manual inspection.
- PostgreSQL core tables and dbt dimensions, facts, and reporting marts.
- Rules extraction and a fixed Qwen2.5-3B-Instruct batch workflow.
- Source-linked review, history preservation, splitting, and CSV checklist export.
- Tests covering source identity, rollback, repeated imports, validation, and review behavior.

The app starts at `app/ai_app.py`. Older app files and notebooks are retained as development history. Follow the current entry point rather than running every notebook in order.

## Run in the existing school environment

From the project root, with the existing PostgreSQL server running:

```bash
.venv-de/bin/python scripts/check_review_workspace.py
```

For the school Jupyter proxy:

```bash
GBR_BASE="${JUPYTERHUB_SERVICE_PREFIX%/}/proxy/absolute/8501"
.venv-dashboard/bin/python -m streamlit run app/ai_app.py \
  --server.address 127.0.0.1 --server.port 8501 \
  --server.headless true --server.baseUrlPath "$GBR_BASE"
```

Open your school Jupyter host followed by that base path and a trailing slash. Do not open the remote machine's `127.0.0.1` URL on your laptop.

For a local environment with PostgreSQL configured, omit `--server.baseUrlPath` and use the local Streamlit URL. Connection settings use `PGHOST`, `PGPORT`, `PGUSER`, `PGDATABASE`, and libpq authentication (`PGPASSWORD` or `.pgpass`). The historical `GBR_DATABASE_URL` example is not the connector used by the current service.

## Environments and setup

Use separate environments to avoid the NumPy/Arrow conflicts encountered during development:

| Environment | Dependency record | Purpose |
|---|---|---|
| CPU / warehouse | `requirements-de.txt`, plus `pypdf==6.21.0` | dbt, review scripts, upload support |
| Dashboard | `requirements-dashboard.txt` | Recorded working Streamlit environment |
| GPU | [GPU environment record](docs/GPU_ENVIRONMENT.md) | Pinned Qwen inference |

These are the project's recorded environments, not a claim that every operating system has been tested. The school PostgreSQL installation is separate from Python. Do not rerun initial database creation on an existing project database.

For a new database, the schema sequence is `warehouse/ddl/001_core_schema.sql`, then the scripts `apply_requirement_schema.py`, `apply_canonical_schema.py`, `apply_de_completion_schema.py`, and `apply_split_closeout_schema.py`. The migration scripts validate checksums; do not edit applied migrations. See the existing setup notebooks and docs for source ingestion and reviewed-data loading. The original operational database and school-specific approval packages are not distributed as a ready-to-run demo database.

## Inspect the final experiment without GPU or PostgreSQL

```bash
python scripts/verify_submission_results.py
```

This verifies the published artifact checksums and reports the approved metrics. It does not rerun the model or independently replace semantic review. The final inference script deliberately refuses to overwrite an existing run. Source inputs, frozen code references, model revision, settings, and raw outputs are retained in `results/final_evaluation` and `final_eval_kit`.

## Tests

The additional CPU workflow runs these tests without a GPU or database:

```bash
python -m pytest tests/test_ai_phase2_preparation.py \
  tests/test_development_passages.py tests/test_development_sections_v2.py \
  tests/test_rules_baseline_v1.py -q
```

Existing GitHub workflows exercise warehouse and review integration using disposable PostgreSQL services. Database tests require `GBR_RUN_DB_TESTS=1`; run them on a test database, not your only copy of the project database. Some Streamlit tests skip when their dependencies are unavailable. Check actual workflow results rather than treating a skipped test as a pass.

## Repository structure

```text
app/                  Current Streamlit app and earlier entry points
src/                  Ingestion, extraction, transformation
scripts/              Pipeline, migrations, model runner, verification
warehouse/            SQL migrations and data-quality checks
dbt_gbr/              Dimensions, facts, marts, dbt tests
tests/                Synthetic tests and fixtures
notebooks/            Development and setup history; saved outputs cleared
final_eval_kit/        Frozen preparation code and references
final_inference_kit/   Final inference orchestration
results/final_evaluation/  Approved scores and preserved final artifacts
reports/final/        Final project report
```

## Limits and changes from the proposal

The verified development/pilot corpus contains two Commerce solicitations, 15 PDFs, and 47 pages; the final Decatur document is separate. The proposed 30-solicitation target was not reached. Automatic OCR, evaluated obligation-stage classification, and automatic conflict/change detection were not completed. Document history and reviewed amendment relationships exist. LoRA was optional and was not attempted. The planned model changed to Qwen2.5-3B. The report explains these changes.

Review can correct a visible candidate but cannot reveal a missed requirement without reading the source. No claim is made about automatic eligibility, guaranteed completeness, or proven time savings.

## Sources and access

- [City of Commerce bid opportunities](https://www.commercega.gov/business/bid-opportunities)
- [Decatur County source PDF](https://www.decaturcountyga.gov/wp-content/uploads/2025/11/Residential-Garbage-Sx-RFP.pdf)
- [Qwen2.5-3B-Instruct](https://huggingface.co/Qwen/Qwen2.5-3B-Instruct), revision `aa8e72537993ba99e69dfaafa59ed015b17504d1`

Public-source document excerpts are preserved for evaluation. No new license for third-party documents or model weights is asserted. Credentials, model weights, virtual environments, database storage, and database backups are excluded. Earlier experiments remain in the author's backup rather than being deleted by repository cleanup.

## Installer notebooks

Root-level `install_*.ipynb` files are historical package installers. They require their original ZIP packages and are not the normal entry point after cloning this repository. Use the setup guidance above and `app/ai_app.py`. Numbered notebooks preserve the development sequence.

| Notebook | Purpose |
|---|---|
| `install_ai_experiments.ipynb` | Historical package installer |
| `install_rules_baseline.ipynb` | Historical package installer |
| `install_warehouse_closeout.ipynb` | Historical package installer |
| `install_warehouse_pipeline.ipynb` | Historical package installer |
| `install_llm_integration.ipynb` | Historical package installer |
| `install_pdf_upload_workflow.ipynb` | Historical package installer |
| `install_passage_preparation.ipynb` | Historical package installer |
| `install_review_workspace.ipynb` | Historical package installer |
| `install_section_preparation.ipynb` | Historical package installer |
| `notebooks/configure_github_actions.ipynb` | GitHub Actions setup |
| `final_eval_kit/prepare_final_evaluation.ipynb` | Final evaluation preparation on CPU |
| `final_eval_kit/USAGE.txt` | Final evaluation instructions |
| `final_inference_kit/evaluate_frozen_packet.ipynb` | Final evaluation inference workflow |
