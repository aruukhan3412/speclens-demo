# SpecLens Demo

[中文](README.md) · [Evaluation notes](benchmark/README.md)

SpecLens checks product limits across pricing tables, support articles and technical documentation. It compares registered values in Python without a model call or API key. A pull request can expose a page that nobody edited.

Suppose the pricing table and disk guide now say 64 TB, while the support page still says 60 TB. SpecLens reports the conflicting values and their locations. If the support page keeps the original sentence but adds “This limit increased to 64 TB” on the next line, the baseline comparison can flag the correction for review.

The same checker is also packaged as a Claude skill that reviews a set of pages once and writes a report: [speclens.skill](skills/speclens.skill). Its source is in `skills/speclens-report`.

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

1. Create speclens.json at the repository root using the example as a starting point. Register at least two distinct source files per rule. Use `{value}` for the target, `{_}` for another number, and a column name for a table. Name the measure and the plan in `scope`, because the full scan relies on it. Review units and applicability with a product owner.
2. Add a workflow that checks out the candidate and the base revision, then runs `uses: aruukhan3412/speclens-demo@FULL_COMMIT_SHA` with `root` and `base`. The [Chinese README](README.md) has a complete example. Copying tools/speclens and the workflow into your repository also works.
3. Start with `"mode": "trial"`. Try an incomplete update, a synchronized update and a harmless rewrite.
4. Require the status check in the target branch rules if it should prevent merges.

**Protect the configuration.** A pull request runs its own copy of the workflow file, so its author can edit the workflow and make the check pass. The checker cannot prevent that. Assign owners with [CODEOWNERS](.github/CODEOWNERS), then turn on "Require review from Code Owners" and disallow bypassing.

## Full scan, exceptions and ignored lines

Every run reads all documents in the folders that hold registered pages. It looks at prose, tables, HTML tables and MDX attributes in English and Chinese, and hints at amounts that differ from the rule. A contradiction stays in the report after it is merged, until it is corrected or ignored. Add other folders with `"scan": ["blog/**/*.md"]`. Pages outside the scan are listed in the report. Storage, traffic, backups and prices are known measures. Teach the scan others with `terms` on a rule, for example `["seat", "member"]`, and add plan names with a top-level `plans` map.

~~~json
"approvals": [{"rule": "rule-1", "reason": "Adds an example; the limit is unchanged"}],
"ignore": [{"file": "docs/history.md", "text": "The Pro disk limit is 40 TB.", "reason": "Old version"}]
~~~

An approval lets one change retire a rule, unlink it from an approved value, or reword a registered sentence. It covers only the change that adds it, and never lets a wrong or conflicting number through. New ignored lines, a smaller scan and a looser mode are announced in the report. An ignored line stops being ignored when its text changes.

Standard mode flags changed scope for review and can block conflicting corrections or expired terms. Strict mode also blocks detected context changes and coverage loss. Set the top-level mode to `strict` to enable it. Neither mode verifies the live product.

## Approved values

Comparing documents with each other cannot catch a mistake made in all of them at once. An optional `policies.json` records values confirmed by an owner, and a rule links to one with `"policy": "pro-storage"`. The check then fails when documents agree with each other but not with the approved value. Changing an approved value requires a new `reason`, and the report lists the documents that still need an update. The program does not verify that the value is right or that anybody approved it; enforce that with CODEOWNERS and required reviews.

Set the mode to `trial` to receive full reports without blocking merges. The setting takes effect only after it has been merged.

A nearby correction blocks when it gives another amount or another currency. When it names a future date, it is a hint until that day, judged by the local calendar of the machine. Run the check on a schedule if you need to know on the day itself.

## Start without rules

`python -B tools/speclens/discover.py --root PROJECT` needs no configuration and calls no model. It lists measures that have different values on different pages, for a person to judge, and drafts rules where pages agree. Name special plans with `--plan launch=Launch`.

On 2026-10-01 Neon raised its Free storage limit from 0.5 GB to 1 GB and changed 54 files. Run on `content/docs` after that commit (ad879d925), the command lists a migration guide that still says 512 MB. The commit had not touched it, and Neon deleted the page seven days later. The same run also lists amounts that do not conflict. We picked this commit, so it says nothing about how often the tool finds something.

Documents may quote JSON data as `{limits.pro.disk}`. Register the file with `"variables": {"limits": "data/limits.json"}`. New sentences with an amount that the program cannot place are listed in the report and under `unread` in coverage.json.

## Source files and amounts

A rule may name a line in a `.tsx`, `.ts`, `.vue`, `.html`, `.json`, `.yaml` or similar file. Use `after` when the same line appears more than once. It reads the first match below that text.

~~~json
{"file": "web/Pricing.tsx", "after": ["const diskTypes = [", "name: 'General Purpose',"], "line": "maxSize: '{value} TB',", "unit": "TB"}
~~~

Files are read line by line, without comments. Code is never executed, and only registered lines are checked. Amounts such as `10k requests`, `$2 million` and `10 万次` are compared by their real value. `python benchmark/supabase.py CLONE` replays the Supabase change that motivated the project. Versions before 1.2 could not read that pricing page.

## Evidence and limits

The original evaluation used historical changes and synthetic mutations. The [Chinese README](README.md) identifies the measured revision and denominators. The newer context checks have local regression tests. Their real-world recall is unknown.

Only registered facts are checked systematically. Context detection uses enclosing headings, explicit same-line corrections, the preceding visible line and up to three following visible lines. Table notes are measured from the edges of the table. Distant corrections, complex markup and references to external files may be missed. The demo ships with a prebuilt contract. An optional [repository Skill](skills/speclens/SKILL.md) guides a host assistant through extraction. Run `python -B tools/speclens/draft.py skills/speclens/example.json` to validate reviewed, single-number quotations and create a draft for manual integration. The blocking check never calls a model. An optional second workflow, `ai-hint.yml`, asks DeepSeek for contradictions outside the rules and comments on the pull request. It needs a `DEEPSEEK_API_KEY` secret, is skipped without one, sends the documents to DeepSeek and never blocks a merge. Run `python -B benchmark/demo.py` for a three-stage HTML demonstration. The checker rescans explicit nearby corrections even without a baseline. With a baseline it also tracks persistent and missing findings across two snapshots.
