# Core comparison protocol — draft for development

Compare rules, basic prompting and improved prompting on identical source pages and target categories. Preserve raw predictions. Development results guide selection; use fresh solicitation packets after settings are frozen for final evaluation. Group amendments with originals. The inspected hotel packet is no longer untouched test data.

Primary scoring unit: one atomic gold requirement on its annotated source page. One prediction matches at most one gold requirement, and one gold requirement matches at most one prediction. A compound output can earn at most one match under this strict primary metric; report compound-output frequency separately. Do not silently split only one method's answers. If introducing common atomic normalization, version it, apply it to all methods, and report it as a separate experiment.

Action match requires the correct actor, action/prohibition and essential details. Vague references such as 'specified address' do not satisfy an exact destination requirement. An added unsupported action invalidates a full match. Assign unmatched predictions as FP and unmatched gold items as FN; use TP/(TP+FP), TP/(TP+FN), and harmonic F1. Report undefined precision when there are no predictions, rather than inventing successful precision. Duplicate predictions cannot earn additional matches.

Report action matching separately from strict grounded matching. Strict grounded matches require evidence sufficient to support the action and essential details, not merely valid IDs or exact substrings. Missing context is a limitation, not grounds to remove gold requirements. Keep cross-page ownership consistent with frozen annotations.

For action-matched pairs, report deadline and condition correctness with applicable-pair counts. Missing extracted fields are errors when gold fields apply. Also report end-to-end counts so weak recall is visible. Category and stage accuracy require reviewed labels; unknown counts as incorrect where a known gold label exists. Do not pretend existing four-field model outputs include stage/category. They require a clearly identified classification component or are reported as unsupported.

Malformed outputs are not silently repaired. Record parse/structure failure, zero usable predictions and all corresponding gold omissions. Report negative-page correctness, truncation, human edits/rejections, and runtime with hardware and load time separated. Rules select paragraphs and can combine instructions; this is a deliberately simple baseline, not a completed checklist generator.

Reviewers must mark semantic judgments and mappings explicitly. The generated template is pending, not scored or approved. Assistant judgments need disclosure. Frozen labels remain unchanged; suspected label errors get a separately documented review before any new evaluation version.
