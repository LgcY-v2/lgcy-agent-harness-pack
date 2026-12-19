# Skill: Perspective-Modeled Handoffs & Token-ROI Audit

Drop this file into `.agents/skills/` or append to your project's `AGENTS.md`.

## 1. Mid-Run & Nightly Token-ROI Check
Ask the lead agent every 15 minutes and in every nightly review:
> "Is progress per token burned increasing or decreasing over time? If decreasing, what is the root cause, and how do we fix it?"

Track `progress_per_1k_tokens` per task. When a workflow executes cleanly 3 times, compile it into a deterministic CLI subcommand or script (Skills 2.0 Rule of Three) so run 4 burns 0 reasoning tokens.

## 2. Four-Part Perspective Filter (Before Every Handoff)
Before sending a brief, review request, or user update, answer four questions:
1. What does the recipient already know? (Never repeat it.)
2. What exact delta do they need to act right now?
3. What must stay out (noise, unrelated logs, raw credentials)?
4. What will they falsely infer if omitted?

## 3. Effort Tiering + Blind Fresh Eyes
- Default standard implementation and review seats to `medium` reasoning; escalate to `xhigh` only when a hidden replay check drops.
- Ban author self-grading: send completed patches (diff only, no author rationale) to a fresh blind reader before merge.
