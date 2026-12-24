# SpecLens Demo

[中文](README.md) · [Evaluation notes](benchmark/README.md)

SpecLens checks product limits across pricing tables, support articles and technical documentation. It compares registered values in Python without a model call or API key. A pull request can expose a page that nobody edited.

Suppose the pricing table and disk guide now say 64 TB, while the support page still says 60 TB. SpecLens reports the conflicting values and their locations. If the support page keeps the original sentence but adds “This limit increased to 64 TB” on the next line, the baseline comparison can flag the correction for review.

## Run locally

Use Python 3.10 or later at the repository root. The checker uses the standard library.

~~~bash
python -B tools/speclens/docs_ci.py
python -B tools/speclens/docs_ci.py --base ../previous-checkout
python -B -m unittest discover -s tests -v
~~~

The first command checks registered facts. The second needs an earlier checkout and also compares wording, coverage, nearby context and new statements. Reports appear in a new directory under reports/. Exit code 0 permits advisories, 1 requires review, and 2 signals a configuration or input error.

Use the per-rule blocking flag in report.json for automation. The current state alone cannot tell you whether a previous contract failed or nearby text changed. The context array pairs a changed line with the registered reference. coverage.json lists the declared files and skipped inputs.

## Connect a project

1. Copy the entire tools/speclens directory and the SpecLens workflow under .github/workflows. Create speclens.json at the repository root using the example as a starting point.
2. Register at least two distinct source files per rule. Use `{value}` for the target, `{_}` for another number, and a column name for a table. Review units and applicability with a product owner.
3. Install the checker and rules on the base branch first. Pull requests use the base checker. Run the separate test suite when editing the checker itself.
4. Try an incomplete update, a synchronized update and a harmless rewrite. Configure the actual status check as required in the target branch rules if it should prevent merges.

Standard mode flags changed scope for review and can block conflicting corrections or expired terms. Strict mode also blocks detected context changes and coverage loss. Set the top-level mode to `strict` to enable it. Neither mode verifies the live product.

## Approved values

Comparing documents with each other cannot catch a mistake made in all of them at once. An optional `policies.json` records values confirmed by an owner, and a rule links to one with `"policy": "pro-storage"`. The check then fails when documents agree with each other but not with the approved value. Changing an approved value requires a new `reason`, and the report lists the documents that still need an update. The program does not verify that the value is right or that anybody approved it; enforce that with CODEOWNERS and required reviews.

Keep the policy ID stable when renaming a policy. Switching an existing rule to another ID blocks even when the values match. Both schema versions must be the integer 1.

Nearby corrections include later sentences on the same line and up to three visible lines after the paragraph or table. A usage figure no longer ends that scan. Price corrections recognize common CNY, USD, EUR and GBP forms. A currency change requires review without conversion. For explicit effective dates such as “effective 2026-12-31”, standard mode warns before the date and checks the new amount on subsequent runs from that date, using the runner’s local calendar. No recheck is scheduled automatically.

The `result` field in `coverage.json` distinguishes `pass`, `warning` and `blocked`. Check `enforced` for trial mode. The arrays `blocking_rules`, `warning_rules` and `unlinked_policies` identify affected IDs.

Set the mode to `trial` to receive full reports without blocking merges. The setting takes effect only after it has been merged.

## Evidence and limits

The original evaluation used historical changes and synthetic mutations. The [Chinese README](README.md) identifies the measured revision and denominators. The newer context checks have local regression tests. Their real-world recall is unknown.

Only registered facts are checked systematically. Context detection uses enclosing headings, explicit same-line corrections, the preceding visible line and up to three following visible lines. Table notes are measured from the edges of the table. Distant corrections, complex markup and references to external files may be missed. The demo ships with a prebuilt contract. An optional [repository Skill](skills/speclens/SKILL.md) guides a host assistant through extraction. Run `python -B tools/speclens/draft.py skills/speclens/example.json` to validate reviewed, single-number quotations and create a draft for manual integration. CI never calls a model. Run `python -B benchmark/demo.py` for a three-stage HTML demonstration. The checker rescans explicit nearby corrections even without a baseline. With a baseline it also tracks persistent and missing findings across two snapshots.
