# SpecLens

[中文](README.md)

The same product rule often appears in several documents: the pricing page, the help centre, the API guide. When one page changes, the others are easy to forget. SpecLens finds the pages that disagree and shows the file, the line and the text.

A real example: in September 2026 the Supabase technical docs raised a disk limit from 16 TB to 64 TB. The pricing page followed 32 days later ([details, in Chinese](guide/evaluation.md#真实案例supabase-磁盘上限)).

On 25 December 2026, SpecLens flagged that the Supabase docs disagree on what the `verify_jwt` check accepts. About six days later, Supabase opened a pull request on the same topic ([timeline and review, in Chinese](guide/supabase-2026-12.md)).

## Two ways to use it

- **Claude skill**, for checking a few pages once. Download [speclens.skill](skills/speclens.skill), add it to Claude and give it documents or links. It writes a report.
- **GitHub check**, for documents that change often. It runs on every pull request. See the [setup steps, in Chinese](guide/manual.md#4-接入-github).

![Sample report about a fictional product](skills/sample-report.png)

## Who does what

The program and the AI check a change at the same time.

| | Program | AI hints (optional) |
| --- | --- | --- |
| Checks | Registered rules, such as prices, quotas and periods | All pages, but reports only contradictions that the rules do not cover |
| On a problem | **Blocks the merge** | **Leaves a comment** for a person to judge |
| Why | Same result every time | Understands text, but can be wrong |

The program checks every quotation of the AI, asks again with the surrounding text, and sorts the hints by a fixed standard: a real contradiction, a missing condition, or for a person to decide. Only a person calls a hint a false alarm. A contradiction between two numbers can become a rule, which the program then checks without the AI.

Statements that are neither registered nor mentioned by the AI are not guaranteed to be correct. AI hints need a `DEEPSEEK_API_KEY` secret and send the documents to DeepSeek. Without the secret they are skipped.

## Demo

| Pull request | Result |
| --- | --- |
| [One of three pages was not updated](https://github.com/aruukhan3412/speclens-demo/pull/1) | Blocked |
| [All pages were updated](https://github.com/aruukhan3412/speclens-demo/pull/2) | Allowed |
| [Rewording and a new page](https://github.com/aruukhan3412/speclens-demo/pull/3) | Allowed, with notes to confirm |

The product in `docs/` is fictional.

## Results and limits

| Test | Result |
| --- | --- |
| Changing each of 58 registered numbers in a complex project | All blocked |
| Replaying 1,406 real changes of the Neon docs | 4 of 23 rules blocked, 2 of them false alarms |
| AI: 76 written questions, three runs each | None missed, 7.9% false alarms on correct text |
| AI: public Supabase docs (25 December 2026) | 12 hints. After human review, 5 are real contradictions, 5 leave something out and 2 are false alarms ([report, in Chinese](guide/supabase-2026-12.md)) |
| AI: public Appwrite, Clerk and Upstash docs (1 January 2027) | 38 hints. After human review, 17 are real contradictions, 13 leave something out and 8 are false alarms ([report, in Chinese](guide/unseen-2027-01.md)) |

- The questions were written by an AI, so they do not show real-world accuracy. The hints on public docs were reviewed by a person, and most are not confirmed by Supabase.
- Someone with write access can change the workflow, or change the documents and the approved value together. The report shows this, but only a second reviewer can stop it. This repository has one maintainer, so that process is untested.
- No real team has used it yet.

## Run locally

Python 3.10 or later. No packages are needed.

~~~bash
python -B tools/speclens/docs_ci.py
python -B tools/speclens/docs_ci.py --base PREVIOUS_CHECKOUT
python -B -m unittest discover -s tests   # two to three minutes
~~~

The full [manual](guide/manual.md) and [evaluation](guide/evaluation.md) are in Chinese. Built with the help of AI coding tools. [MIT license](LICENSE).
