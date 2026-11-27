# Automated development passages — CPU preparation

Open notebooks/13_prepare_development_passages.ipynb after installing this additive package. Use the existing .venv-de environment; PostgreSQL and the GPU are not needed. The source is the frozen five-page janitorial development input, verified against its snapshot manifest. Gold labels, hotel evaluation answers and prior model predictions are not read.

## What is implemented

Every blank-line-delimited paragraph becomes a target passage. Paragraphs exceeding 1,000 characters are split only between complete original lines. Long single lines are preserved and flagged; token counts are checked later with the actual tokenizer. Every nonblank target line must occur exactly once across passage targets, with its original text, PDF page, source page ID and line number. Headings are retained; truly blank pages get an empty-text job. No keyword or gold-label-based selection is used. Whitespace-only lines define boundaries but are not separate evidence units.

Primary prompts contain only the target passage. The preceding block (or the final block of the supplied preceding page) is preserved separately for boundary review; it is not silently included in the prompt. Cross-passage obligations, interrupted sentences, lists, tables and cross-page instructions may require that context. Exact line coverage does NOT prove that all requirements have sufficient context or will be extracted. This is why we must inspect boundaries and later test a separate boundary-completion pass before evaluating complete page-level recall. The limited stored context may itself be insufficient; the source page remains available for human review.

The output schema requested in prompts remains the v3 requirement/condition/deadline/evidence-ID format. Each job has its own evidence map. The existing resolver can check against that map when integrated into the next GPU runner; the old page-level inference loop cannot be used unchanged. The configured model is the pinned 3B model already downloaded for the diagnostic. No weights are loaded or downloaded by this package.

## Expected outputs

experiments/requirement_phase2_passages_v1/prepared/ contains:
- development_passages.json: all passage jobs and separate boundary context.
- coverage_report.json: per-page counts and exact-once coverage result.
- preparation_config.json: source/prompt hashes, model plan and limitations.
- passage_review.html: expandable source/prompt preview.
- artifact_hashes.json: hashes of the generated files.

Reruns reuse identical outputs and refuse to overwrite different preparation. Use a new version directory for intentional changes, retaining old runs. Reports and jobs remain under the persistent project folder; no database or approved requirements are altered.

## What comes next (not implemented or claimed complete here)

1. Inspect coverage and source boundaries, then check actual tokenizer lengths. Do not silently truncate.
2. Run a receipt-recorded extraction pass across ALL prepared passages, preserving raw failures and legitimate empty arrays separately.
3. Evaluate boundary completion for cross-passage/page obligations; never treat context-only obligations as target predictions.
4. Test an explicit atomization step for compound requirements. Splitting must preserve shared conditions, dates and evidence and must not introduce new obligations. Keep the unsplit output as the baseline.
5. Consolidate only equivalent obligations within a target page. Keep source links; do not deduplicate across pages when comparing to the original page-level labels.
6. Join predictions to the 34 frozen development labels only in a separate scoring stage, with explicit one-to-one semantic adjudication. Report raw and atomized results separately, missed labels, false positives, citations, negative pages and timing. Gold labels must never enter inference prompts.

The short-passage diagnostic also changed instructions; this broader experiment is a combined pipeline revision, not proof that chunk size alone improved accuracy. These five pages have been used for tuning. The hotel pilot is a known benchmark. New untouched solicitation packets are still required for a fresh final evaluation. This package does not implement the bot, readiness checks or LoRA.
