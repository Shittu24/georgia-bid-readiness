# Development sections v2

Run notebooks/14_prepare_development_sections_v2.ipynb on CPU after installing.
No PostgreSQL or GPU required. Uses the same five frozen development pages only.

Changes: preserve numbered sections, their lists/timetables/addresses; retain whole
unnumbered pages; remove fake answer text and evidence IDs from the prompt. The
character limit is advisory, not a truncation instruction. Token fit must be checked
before inference. Unsupported heading-only obligations remain a model error; we do
not hard-code negative outputs. Cross-page continuation still requires boundary review.

All source lines are retained exactly once. This does not establish semantic recall.
No model inference or new accuracy results are included. Prompt and grouping both
change, so this is not a controlled chunk-size-only ablation. Keep the prior runs.
Stop after the CPU summary and inspect the generated HTML before GPU execution.
