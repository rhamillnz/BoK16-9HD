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

## Progress log (Claude, overnight 2026-12-12)
- DONE `CREDITS.md`: Gemini concept pictures (Pug/Katala scenes, Crydee) credited. ISOBaK `iso/tactics-fixes` fa7e17e.
- DONE history-cleaning plan drafted (NOT run): `C:\ISOBaK-wt\fixes\docs\HISTORY_CLEAN_PLAN.md`, 859b0c9. Finding: only
  `scratch_tmp/` (commit c4c892a, 85 local branches) carries original text; nothing else matched.
- DONE lookout/warning bug: the scheduler dropped a story stage for good if the party left its circle while banter or a
  scene was playing (silent woods warning, so the lookout too). Fixed with a two-radius grace; tests added.
  94737f2. Not playtested (no GPU/browser tonight): needs Reuben to walk the silent woods road once.
- DONE Neon item 2, reviewed by Claude: LaMut painted-town-art mechanism + hotspots, branch `iso/lamut-scenes`
  (worktree `C:\ISOBaK-wt\lamut-scenes`), commit f39e481 (source + tests only, no art or game data). I read the whole
  diff; 140 targeted tests, tsc, eslint, prettier all clean. Falls back to the 1993 scenes if a picture won't load.
  Not played in a browser (no Chrome tonight). Neon's commit message lacks the Co-Authored-By line (cosmetic).
- DONE Neon item 3, reviewed by Claude, verdict ACCEPT: `iso/tactics-qa` has no unmerged code. Checked myself:
  `git cherry` shows both QA commits (2f72c71, 63fdeda) are already on `iso/tactics-fixes`, and the three files they
  touch are identical on both branches. Neon's three notes hold: (1) the cycleCast mode-clearing fix has no dedicated
  test, (2) the mode toggles (`toggleMove/Slash/Shoot/Assess`, `cycleCast`) in `src/game/combatController.ts` do not
  check `yourTurn()` (confirmed in code; low risk, the panel greys buttons off-turn, but keyboard shortcuts could still
  flip a mode during auto-combat), (3) the notes file is untracked in the qa worktree. None is urgent; left as a
  tidy-up for a later session, no code changed.
- WAITING FOR GPU: Neon item 1 (Blender character-pipeline leftovers: `CARBON_TASK_next.md`, `NEON_TASK_james_hem.md`).
- Whole overnight queue is now done or parked; nothing runnable is left that avoids the GPU or needs Reuben.

## Morning list (needs Reuben)
1. Rout survivors (checked in code, `src/combat/turns.ts:106`, `battle.ts:234`): a runner who reaches the edge is
   `fled`; once every enemy is dead or fled the fight counts as WON (story stages continue as normal), but a fled
   enemy leaves no body, so no loot from it, and it never comes back. Should runners (a) stay as is, (b) drop their
   loot where they fled, or (c) return later as a fresh problem? Design call; nothing changed.
2. Fire fights when an enemy sees the party, and hiding bushes elsewhere: my notes say "ask first"; not touched.
3. Walk the silent woods road once to confirm the warning and lookout now play.
4. Approve the history clean-up plan (and whether to install git-filter-repo, a download), then it can be run.
5. Painted LaMut art is ON by default on `iso/lamut-scenes` (`?towns=original` switches it off). Keep that default?
   Art licence still to be confirmed before release. Try it: open `?scene=1A` (street), `1B` (inn), `1C:smithy`.
6. Neon's two combat UI questions:
   (a) DONE (Reuben confirmed): End turn and T are gone in `?combat=classic` only (`e9104ea`; not tried in a browser).
   (b) DONE (Reuben confirmed): Shove/Trip is greyed and V does nothing unless an enemy is directly beside the hero
   (`e5adbef` on iso/tactics-fixes; not tried in a browser).
7. Merge/push decisions, Katala look, Crydee art direction, Gorath speed, GPU switch work (as before).
8. House model (`docs/HOUSE_PLAN_OPUS.md`; Google imagery may not be used for it): which country is the
   house in, does the council property file have drawings, and can you take the wall photos and tape measurements (section 3)?
9. Check that free RAM stayed stable overnight (rubinskiPC). After the basalt restart (2 GB resident budget, 3 GB
   reserve) it read 11.1 GB free, then 5.4 of 31.1 GB at a later check the same evening with basalt at 15.3 GB working
   set. The libsignal clean-up step fixed the full disk, not RAM.
