# PR #30 integration diagnosis & non-destructive reconciliation plan

**Date:** 2026-12-08 · **Head:** `ac083bc` · **Base (GitHub):** `feat/sut-08-09-temporal-anatomy` (PR #28)

## Diagnosis

GitHub's UI/connector reports PR #30 as **not mergeable**. REST API state on
head `0f913bf` (re-verified 2026-12-08 after the review's discrepancy report):

- `GET /pulls/30` → `mergeable: true`, `mergeable_state: clean`, base
  `feat/sut-08-09-temporal-anatomy` at `510c343` (unmoved), base branch
  `protected: false`.
- `GET /compare/main...head` → ahead 29, behind 0 (no conflicts).

The connector's `mergeable: false` therefore contradicts the REST API at
the current SHA. Known causes for such a mismatch: the GraphQL `mergeable`
field returns `UNKNOWN` while GitHub recomputes (connectors sometimes
coerce UNKNOWN to false), a cached computation from a moment when the base
branch was being updated, or a different comparison target than the PR's
configured base. This document records the discrepancy instead of asserting
either side; re-check with:

```
curl -s https://api.github.com/repos/CosmasMandikonza/Sutryn/pulls/30 | jq '{mergeable, mergeable_state}'
```

Original diagnosis (checked 2026-12-08 at `ac083bc`, unchanged in substance):

- `mergeable: true`, `mergeable_state: clean` — **there are no file conflicts** with the configured base branch.
- Comparison `main...feat/sut-10-12-intelligence-frontend`: **ahead 29, behind 0** — `main` has not moved since the stack diverged, so there is nothing to conflict against.
- The blocker is the **stack**: PR #30 targets PR #28's branch (`feat/sut-08-09-temporal-anatomy`). GitHub will not merge #30 until its base branch itself merges (#28 → then #26/#25/#24/#23/#22/#21/#20/#19 in the accepted stacking order; #27 was closed as superseded). "Not mergeable" is therefore a **dependency constraint, not a content conflict**.

## Non-destructive reconciliation options (founder-controlled; no auto-merge)

### Option A — merge the stack in order (recommended)
1. Merge #19 → #20 → #21 → #22 → #23 → #24 → #25 → #26 → #28 in the accepted review order (each is already conflict-free against its parent).
2. Retarget #30's base to `main` AFTER #28 merges (a single GitHub UI action; because `main` has not moved, no rebase is required and no commit is rewritten).
3. #30 becomes mergeable immediately, containing exactly the reviewed commits.

- Pros: preserves every reviewed PR, every sha, and the acceptance trail. Zero force-push, zero discarded work.
- Cons: requires the founder (or reviewer) to click merge in order.

### Option B — retarget #30 to `main` now
Because `main...head` is behind-by-0 / conflict-free, GitHub allows retargeting the base to `main` today and merging directly. When #28 later merges, its commits are already ancestors of `main` via #30 and GitHub auto-closes it as merged without duplication.

- Pros: unblocks #30 immediately.
- Cons: changes the accepted review pairing; #28's own review state would show as "merged via #30" which may confuse the acceptance trail. Requires founder approval.

### Option C — rebase #30 onto `main`
NOT recommended: rewrites 29 commit shas, invalidating the reviewed commit list and risking duplicate-PR noise. Discards nothing but breaks the audit trail the founder required ("preserve all existing PRs and source history").

## Recommendation

**Option A**, executed manually by the founder in the accepted stacking order, then retarget #30 → `main`. No action below requires or performs a merge automatically.

## Post-merge checklist

- [ ] Run full backend suite + `npm run build` on `main` after each merge step.
- [ ] Verify the additive SQLite migration path on the dev DB (`backend/scripts/quarantine_qa_evidence.py` runs clean).
- [ ] Keep `docs/evaluation/ws-f-results.md` external-gates section visible in the submission narrative.
