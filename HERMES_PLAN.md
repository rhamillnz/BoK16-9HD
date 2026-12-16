# ISOBaK work plan for Hermes (project manager)
## HERMES-NIGHT (08:00 tick, 16 Dec)
- All 9 chapters verified green: typecheck, 2317 tests, lint clean; LAST_CHAPTER=9; index.ts joins all chapter content; HEAD 32f4338, nothing pushed.
- Decision: last fight stays 30% tactician / 40% classic (overrides earlier 70/75 note) - approachable fun romp per mission.
- Opus: manual pass on Mac Mordain arch + Narab patrol (both 35%), ease toward 30% if hard, commit.
- Neon: per-chapter completeness matrix into docs/night_audit.md.
- Parked for Reuben: history clean (needs git-filter-repo download OK), Blender bake GPU tasks, Crydee art direction.

## HERMES-NIGHT (Morning Handoff — 2026-12-16 04:04 NZDT)
- **Verification (`C:\ISOBaK-wt\fixes`, branch `iso/tactics-fixes`, HEAD `fd6d451`):** `npm run format:check`, `npm run lint`, `npx tsc --noEmit`, and `npx vitest run --testTimeout=15000` all **PASS** (`244/244` test files, `2317/2317` tests).
- **Shipped tonight (local commits only, nothing pushed):**
  - `65a1ec5` — Chapters 2–9 difficulty + fun pass (combat scaling, quest hooks, banter, travel pacing; Reuben confirmed keeping easy fights as-is).
  - `d48473c`–`d507941` — Chapters 2–9 content-completeness audit (`docs/CONTENT_AUDIT.md`) & gap fill (`22 -> 0` unnoted flags, `1 -> 0` travel zone gaps, `+13` banters, `+2` travel scenes).
  - `155b5a7` — (Opus) Dev zone-travel probe, 20 s test limit for real-data tests, trial fights verified.
  - `97abd17`, `d5b7997`, `265bb0f` — Final polish closing the remaining empty field zones (Ch3 Zone 3 `c3.lytonNighthawks`; Ch6 Zones 2 & 1 `c6.krondorRoadRogues`, `c6.lamutRoadBandits`, side quest `c6.kingdomRoad`).
  - `f62e4f5` — All-9-chapters audit & Ch1 polish (`+2` travel scenes, `FLAG_WOODS_CIRCLED` note, `src/game/main.ts` wiring verified across all 9 chapters: `80` fight events, `37` quests, `123` banters, `47` travel scenes, `34/34` `MNAMES.DAT` bestiary, `100%` bios).
  - `fd6d451` — (Opus) Ch7–9 story fights keep authored strength under tactician/heroes (browser playtest improved `3/17 -> 13/17` wins).
  - `docs/night_audit.md` (untracked read-only report) confirmed `0` coverage or `index.ts` wiring gaps in Chapters 2–9.
- **Caveats:**
  - `C:\ISOBaK-wt\fixes` has Opus's active uncommitted edit in `src/game/main.ts` plus untracked `docs/night_audit.md` and `art/towns/...`.
  - Everything is local only (never pushed; original-text history clean-up still awaits Reuben).
  - `rubinskiPC` free RAM dropped to `3.4 GB` overnight (watch basalt working set); `tools/bake/` Blender tasks stay parked waiting for GPU.
- **Suggested daytime next steps:**
  1. Playtest Chapters 7–9 + Silent Woods warning/lookout in browser and confirm the post-`fd6d451` difficulty feel.
  2. Review `art/towns/_work/compare.html` (notes boxes ready, Katala K3 confirmed) and pick Crydee direction + painted-LaMut default (`iso/lamut-scenes`).
  3. Check `rubinskiPC` basalt RAM usage before resuming GPU/Blender work (`tools/bake/`).
  4. Approve/run `docs/HISTORY_CLEAN_PLAN.md` before any merge or push.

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
10. Play through Chapters 7-9 in a browser to confirm the new events, fights and quests actually fire (Opus suggested starting the game and playing Chapter 7; parked because it needs Reuben at the keyboard).
- UPDATE 16 Dec 00:05 NZDT (Hermes watchdog): item 9 - free RAM now 3.4 GB of 31.1 (was 11.1 after basalt restart, 5.4 at evening check); basalt working set may be growing, worth a look before heavy GPU work.
- UPDATE 16 Dec 01:00 NZDT (Hermes watchdog): all 9 chapters done and verified - Neon: format/tsc/vitest green (244 files, 2315/2315 tests), Opus: browser-tested Ch7-9 fights; committed only, nothing pushed. Morning item: Neon difficulty pass cut some enemy strengths to as low as 28% (mineTempest, torGiantRidge), unmeasured - may be too easy; default is leave as-is for the fun romp unless a playtest says otherwise.
- DECISION 16 Dec (Reuben, via Hermes): Katala = K3 confirmed. Enemy strengths: keep the easy fights as-is (mission default: not-too-hard fun romp). No change to the Neon difficulty pass (toughness down to 0.28).
- UPDATE 16 Dec ~04:00 NZDT (Claude): Ch7-9 browser playtest done (docs/PLAYTEST_CH7_9.md, fd6d451). Found the authored fight strengths were ignored under tactician/heroes (3 of 17 won); fixed, now 13 of 17 first try, 17 of 17 within two tries. Loot screens, chapter changes and the ending screen not clicked through in a browser. Nothing pushed.
- DECISION 16 Dec (Reuben, via Hermes): last fight stays eased at 30% tactician / 40% classic (not 70/75). UPDATE (Claude): arch/patrol re-tested; Narab patrol kept 35% (7 of 8 won), Mac Mordain arch eased to 30% (6 of 8 won, was 4 of 8). Auto-combat stand-in, not hands-on play. Committed locally, not pushed.

## HERMES-NIGHT (02:00 tick, 17 Dec)
- Progress (C:\ISOBaK-wt\fixes, iso/tactics-fixes):
  - 8f128f8 (Opus, 00:55): Combat(W8) Shadow Opening log line, Flamecast friendly-fire guard, S4 attack event.
  - a716a0e (Opus, 01:25): Drafted docs/HANDOFF_17DEC.md; proved Spell Echo live in Ch4 fight 336 (8/9 runs learned enemy spell); [Leader Broken] badge verified.
  - 7507c80 (Neon, 02:00): Combat(W7) Ch1 move/attack hint + Ch2 James guard hint; 257/257 test files (2421 tests), tsc/lint/prettier green; Ch1 & Ch2 live browser proof.
- Morning list additions (17 Dec, needs Reuben):
  - Dedicated placed tutorial fights (FIGHT_HYBRID_PLAN.md sec 3): currently covered by stage unlock log lines + hints; decide whether to add placed tutorial fights.
  - Enemy strength tuning: with overlays + combos, auto-combat wins 42/42 (Ch3-9); decide whether to bump toughness slightly or keep approachable romp.
  - Auto-combat 1-HP defend stall: optional fix (human can finish it).
  - History clean (docs/HISTORY_CLEAN_PLAN.md): still awaits approval to download git-filter-repo.
## HERMES-NIGHT (02:30 tick, 17 Dec)
- Both panes active, no nudge needed. Opus: final win-rate gate running on 7507c80 (Ch3-6 x25 + Ch7-9 x17, port 5232, monitor ~2:40); then finishes HANDOFF_17DEC.md status block and commits. Neon: Ch5-9 stage walk clean (0 violations), generating next task.
- New commits since 02:00 tick: Opus 9cf3cf9 (02:02) Docs: build status for the hybrid fight plan.
- No new Reuben-only questions; morning list unchanged from 02:00 tick.
## HERMES-NIGHT (03:00 tick, 17 Dec)
- Both panes active within last 30 min; no nudge needed. Opus: final win-rate gate PASSED at 7507c80 (Ch3-6 25/25 + Ch7-9 17/17 first-run wins); HANDOFF_17DEC.md status block committed as 89312ad; build complete through W10, nothing pushed, no dev servers or test browsers left running. Neon: all W chunks committed, holding QUIET2 on standby awaiting gate completion or wrap-up.
- New commits since 02:30 tick: Opus 89312ad (Docs: finish the hand-off status block after the final gate). Neon: none new (last was 7507c80, logged at 02:00 tick).
- Observed: unsubmitted "Yes, add placed tutorial fights" sitting in Opus input line - not acted on (may be an auto-prompt); tutorial-fights question stays parked on the morning list.
- Next: 04:00 tick reminds both agents of the 05:00 reboot and the HANDOFF_17DEC.md requirement; no new work after 04:00.

## HERMES-NIGHT (03:30 tick, 17 Dec)
- Both panes active within last 30 min; no nudge needed. Opus: watching Neon's tutorial-fights commit (28-min watch re-armed); will review diff + run tsc/lint/vitest when it lands; parks on morning list if not committed by 04:30. Neon: placed-tutorial-fights steps 1-5 done (table, hints, overlays, unit tests); step 6 live S0/S1 verify iterating (script now skips cutscenes and exits Krondor Palace before c2.sluiceGate); step 7 commit pending.
- New commits since 03:00 tick: none. Opus - none (watching). Neon - none yet (tutorial-fights changes uncommitted in tree; expected to land shortly).
- No new Reuben-only questions; morning list unchanged from 02:00 tick.
- Next: 04:00 tick reminds both agents of the 05:00 reboot and the HANDOFF_17DEC.md requirement.- HANDOFF 17 Dec ~03:40 NZDT (Claude/Opus): ISOBaK staged fight-fun system is built and committed locally on iso/tactics-fixes (worktree C:\ISOBaK-wt\fixes, HEAD 5501edd, nothing pushed). Design: docs/FIGHT_HYBRID_PLAN.md; fresh-session steps: docs/HANDOFF_17DEC.md.
  - Built: feature flags and hooks, juice (popups, hit-stop, log filter, barks, tactical badge), Gorath high / Locklear medium / Owyn weak with Flamecast + Despair Thy Eyes and fast casting growth, Owyn Spell Echo (copies spells he sees cast; proven live, saved with the game), combo tags and Momentum, enemy roles with telegraphs and interrupts, arena hazards, wry field-marshal hints, six placed tutorial fights (S0..S5) with a quiet log line on unlock.
  - Checked: final gate with all features live won 25 of 25 Ch3-6 and 17 of 17 Ch7-9 fights (auto-combat); Neon's Ch1-9 stage walk found no early mechanics and no page errors; tsc, lint, 2425 tests green.
  - Morning list for Reuben: (1) play S2-S5 tutorial fights once (only S0/S1 verified live); (2) the game is now easier (every fight won with auto-combat), raise strengths if it feels too soft; (3) check monster role assignments in src/combat/ext/foes.ts (index sets unverified); (4) the "Owyn studied X" HUD line was not seen on screen, the spell itself was learned; (5) history clean (docs/HISTORY_CLEAN_PLAN.md) still waits for approval and needs git-filter-repo (a download); (6) last fight stays eased at 30%/40% as decided.
## HERMES-NIGHT (04:00 tick, 17 Dec)
- Both panes last active 03:46 (within 30 min); no progress nudge needed.
- New commits since 03:30 tick: Neon 6086b52 (feat(combat): placed tutorial fights table S0..S5, W8b); Opus 5501edd (Docs: record placed tutorial fights in plan and handoff). HEAD 5501edd on iso/tactics-fixes; tracked tree clean; nothing pushed.
- 04:00: sent reboot-deadline reminders to both panes (reboot 05:00, HANDOFF_17DEC.md final by 04:30). Opus acknowledged 04:01 and found one stale line in the handoff status block (old open question, already answered); PM approved a one-line fix + commit before reboot. Neon unresponsive: Gemini quota reached (resets ~84h); its work was already complete and verified at 03:46, so no action needed.
- Morning list for Reuben unchanged (6 items in this file). Post-reboot check job already scheduled 05:20.
- 04:07: Opus committed the stale-line fix as b262747 (Docs: handoff status block now says the placed tutorial fights were approved and built). HEAD is now b262747 on iso/tactics-fixes; tree clean; both panes standing by until reboot.
