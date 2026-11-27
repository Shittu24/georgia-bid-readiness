# AI phase 2: development preparation

The pilot DE closeout is complete based on the school run and green CI reported by Ibrahim. This package starts extraction improvement; it does not run a GPU or claim improved accuracy.

## Existing baseline
The preserved scoring report uses assistant semantic adjudication on seven hotel pages with 39 manually reviewed labels. Zero-shot: 0% precision/recall under that strict action-matching policy, despite 7/7 schema-valid outputs. Two-shot: 48.3% precision, 35.9% recall, 41.2% F1; 5/7 valid outputs; two output-limit failures. Neither approach returned the correct empty result on the one negative page. The two-shot strict evidence score was 20.7%. These are small pilot results, not statewide reliability estimates. The 17 canonical requirements after human correction are NOT raw model performance or replacements for these metrics.

## What changes in the next experiment
Keep the same pinned base model initially. Try a shorter zero-shot instruction and compact evidence IDs rather than asking the model to recopy long quotes. Evidence IDs map deterministically to original lines; each output must cite at least one target-page line. This can reduce quoting/output overhead and explicitly reject unknown or context-only citations. It cannot prove the action, date or condition follows from the cited text. Semantic review is still required. This is a proposed combined prompt/output-format revision; no benefit has been measured yet.

Prepare only the five frozen janitorial development pages. Preserve preceding context for cross-page sentences. Do not hide the negative page with a hard-coded title rule. Inspect failures before deciding whether section-based extraction, multi-stage extraction or another model is justified. Never silently repair/truncate outputs or turn a failed response into an empty successful extraction. Keep raw response, resolved response, validation failures, token counts, timings and receipt separately in the eventual GPU runner. Budget-limit responses should be recorded as failures or explicit retries, not counted as successful empty outputs.

## Run now on CPU
Open notebooks/12_ai_phase2_start.ipynb. Use the existing .venv-de environment. It runs five contract tests and generates development jobs under experiments/requirement_phase2_v3/prepared. The frozen labels, existing GPU outputs, PostgreSQL and original evaluation stay unchanged. No new dependencies or API credentials are required.

After preparation, share its output. Next we will check the active GPU/environment, preview token counts and run a receipt-recorded development smoke test. The current package intentionally contains no GPU runner. Generated jobs use a NEW output contract and must not be passed to the old v2 runner/warehouse loader without the explicit evidence-resolution adapter.

## Evaluation protocol and remaining AI sequence
1. Preserve the original baseline. The hotel solicitation has now been inspected repeatedly: treat it as a known regression benchmark for future revisions, not a fresh held-out evaluation.
2. Develop using janitorial pages and separately assigned new development documents. For the next small evaluation, plan at least three untouched complete solicitation packets from at least two agencies, including addenda and negative pages where available. This is a target, not a claim of collection or sufficient statistical coverage. Keep all related versions/addenda in one split and identify shared boilerplate.
3. Freeze model revision, prompts, chunking, generation configuration, schema, validation and matching policy before final inference. Gold labels remain out of prompts. Manually review the final answer key; distinguish annotations from assistant-only scoring judgments.
4. Report precision/recall/F1, target-page correctness, semantic evidence support, strict quote matching, valid-output rate, truncation, negative-page behavior and latency with denominators. Compare old/new approaches on the SAME fresh set and score failures consistently. Exact evidence recovered from IDs is not evidence-semantic accuracy.
5. Build retrieval and a cited bot, vendor profiles/checklists, and app integration after the extraction experiment. Evaluate those features separately. LoRA is optional after enough suitable labels are available.

This phase has started, but the improved extraction, new corpus, bot and readiness service are not yet complete.
