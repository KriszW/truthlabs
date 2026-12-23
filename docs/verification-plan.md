# Plan: an agent workflow that verifies claims

Status: the test set of phase 1 is ready. It has not been run with a real model yet, and nothing else here
is built.

## Why

Today each claim gets one round of research and one judge. Code makes sure that a verdict has a source
behind it, but three things go unchecked:

- **One-sided research.** A single researcher picks all the searches. Evidence it does not think of is
  never seen.
- **Thin evidence.** A local model sees only the short snippets that the search engine returns, not the
  pages.
- **No second look.** Nobody checks whether the judge's explanation follows from its sources.

The worst outcome is a confident verdict that is wrong. "Unverified" is a safe answer; a wrong
"supported" is not. The plan aims to reduce wrong verdicts first, and only then unverified ones.

## The workflow

```mermaid
flowchart TB
    C[Claim] --> P[Planner<br>what would settle it?]
    P --> A[Researcher A<br>looks for support]
    P --> B[Researcher B<br>looks for contradiction]
    A --> E[Evidence check<br>is the quote really on the page?]
    B --> E
    E --> J[Judge<br>decides from checked evidence]
    J --> R[Reviewer<br>tries to break the verdict]
    R -->|holds| V[Verdict]
    R -->|something is missing,<br>once at most| P
    R -->|does not hold| U[Unverified]
```

| Step | Who | Input | Output |
|---|---|---|---|
| **Plan** | Model | Claim and the text around it | What would prove or disprove it (date, place, figure, original quote), and the first searches |
| **Research** | Two agents that do not see each other's work | The plan, and one side to look for | Pages with the passages that matter |
| **Check evidence** | Code, then model | Passages | Only passages found word for word on their page, about this claim. Copies of the same story count once. |
| **Judge** | Model | Checked passages, by number | Stance of each source, explanation, verdict |
| **Review** | Model, without the judge's reasoning | Claim, passages, verdict and explanation | `holds`, `missing` with one question, or `does not hold` with the reason |

These rules stay in code, so no agent can talk its way around them:

- Links and quotes only come from the search or a downloaded page.
- "Supported" needs a supporting source, "refuted" a contradicting one.
- The reviewer can lower a verdict to "unverified", but never raise one.
- There is one extra round at most, and a fixed number of searches and pages per claim. When they run
  out, the claim is judged on what was found.
- Text from the claim and from web pages is material to assess, never instructions. Agents have no tools
  other than search and reading pages.

## Claude and local models

| | Claude | Local model |
|---|---|---|
| Research | Agent decides what to search and read, within its limit | Code runs fixed steps: write searches, search, read pages, pick passages |
| Reading pages | Anthropic's search already returns page passages | New: the server downloads the best pages |
| Running agents | In parallel | One after another, unless the GPU has room for more |

The steps, prompts and rules are otherwise the same. They fit the existing `Model` interface in
`backend/truthlabs/factcheck.py`.

## What it costs

Counted per claim, not measured:

| | Today | Full workflow | With the extra round |
|---|---|---|---|
| Model requests | 2 | 6 | up to 11 |
| Searches, at most | 4 | 4, two per researcher | 6 |

With Claude, searches would cost at most $0.48 for a check with 8 claims, up from $0.32. Tokens come on
top, and will grow more than that. With a local model the price is time.

Most claims should not need all of it. **Quick path:** one researcher, then the judge. A claim moves to
the full workflow only if its sources disagree, if it has fewer than two independent sources, or if the
quick verdict is "mixed".

## Build order

Each phase is useful by itself, and stays only if the numbers from phase 1 say that it helps.

1. **Measure.** Run the 80 statements in `backend/evals`, and record the result as the starting point.
   They report wrong verdicts, unsure ones, time and cost. The README explains how to run them.
2. **Read pages and check quotes.** The largest gain for local models. The server must refuse private and
   internal addresses, also after a redirect, and limit size and time. Otherwise a search result could
   make it open pages on your own network.
3. **Research both sides.** The planner and two independent researchers.
4. **Review.** The reviewer and the one extra round.
5. **Quick path.** Decide which claims need the full workflow, using the measurements.

A phase is done when wrong verdicts go down on the test set, and unsure ones do not rise by more than 5
percentage points. With 80 statements, a change of a few can be chance. If a result is close, run both
versions several times before you decide.

## Decisions to make

| Question | Suggestion |
|---|---|
| Quick path or full workflow by default? | Quick path, with a setting to always run all of it |
| How much may a check cost? | Keep the limit of 8 claims. Decide on a budget after phase 1 has measured the real cost. |
| Should people see the reviewer's objections? | Yes, in one line when it lowered the verdict |
