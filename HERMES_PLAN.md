# ISOBaK work plan for Hermes (project manager)

Written 2026-12-12 by Claude from its notes. Statuses are unverified unless marked. Claude owns this file; Hermes should track progress elsewhere and ask Claude to update it.

## Project
ISOBaK: TypeScript/three.js remake of Betrayal at Krondor. Worktree `C:\ISOBaK-wt\fixes`, branch `iso/tactics-fixes`, dev port 5230. The user's own game (main, port 5173) and the 5210 test copy are never touched.

## Workers
- Claude (Sonnet): code that needs judgement, reviews everything delegated.
- Neon: Gemini agent in herdr (pane w3:p5). Cloud only, built-in image tool. Coding goes to its Orchestrator.
- Creatures (w3:pV), DeepSeek (w3:pH), local Qwen (needs the GPU).

## Hard rules
- Commit, never push. Unpushed main contains original game text; history must be cleaned before any push.
- No original game data (or anything derived from it) in commits.
- No downloads; no model downloads without explicit permission.
- Credit art in `CREDITS.md`.
- Test browsers are launched muted.
- Image tasks to Neon must ask it to report the number of images generated, retries included.
- GPU: the user is testing Qwen and it has the GPU. Do not use Chrome or ComfyUI until told. If Claude ever takes the GPU for work, thinking must move to the backup model, and Claude says so first.
- Never trigger the Signal webhook.

## Queue (no user decision needed, safe overnight)
Neon:
1. Character-pipeline leftovers: `tools/bake/CARBON_TASK_next.md`, `tools/bake/NEON_TASK_james_hem.md` (older CARBON_TASK_* files may be done).
2. Hotspot data and scene mechanism so the approved LaMut town art can run in the game (art ready in `art/towns/`).
3. Re-review the old QA branch `iso/tactics-qa`.

Claude:
1. Review all Neon output before it counts as done.
2. Open combat bugs on `iso/tactics-fixes`: lookout/warning stage not firing, rout survivors escaping, enemy fire fights.
3. Draft (do not run) the history-cleaning plan for the original game text.
4. Update `CREDITS.md` for the art made so far.

## Waiting for Reuben (do not do, do not wake him; put on the morning list)
- Try the three combat versions; decide Gorath speed (1 or 2 steps).
- Choose the Katala look (Asian-looking versions are on the vote page).
- Choose a Crydee art direction (`art/towns/crydee/`: neon_v1-3 and six style_* tests).
- Any merge, any push, anything needing the GPU.
- GPU switch: live test, autostart and stage 2.

## Pokes
Claude answers in a few lines: done, running, blocked. Taste decisions are parked, not escalated at night. Irreversible actions (push, delete, publish, spend) always wait for Reuben, even if relayed by Hermes.
