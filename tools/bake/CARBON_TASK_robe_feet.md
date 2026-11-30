# Task: robed characters' trailing foot sticks out of the robe as a hollow boot (Patrus, Pug, farmwife)

Your robe-idle round is committed (b53e731). The user looked again at the compare page and sent four screenshots of
Patrus walking/running (`C:/Users/user/Pictures/Screenshots/Screenshot 2026-11-29 205150.png` and
`Screenshot 2026-11-29 205215.png`; the other two are duplicates). Look at them first.

## What is wrong

1. **Side/low view, mid-stride:** the trailing foot is lifted behind him and sits completely outside the robe, with a
   gap of air between the hem and the boot. There is no leg (Tripo modelled the robe as a tube with only boots to the
   ankle), so the boot looks detached and floating.
2. **Top (game camera) view:** the trailing boot pokes out behind the hem and its open top is visible: a dark, hollow
   boot collar with ragged edges.
3. The front foot also shows a dark open collar just under the hem.

The user said Pug and Patrus; check Pug and the farmwife too (same long_robe category).

## What we want

The boots should always look like they belong to legs under the robe: the hem covers the top of each boot in every
clip and from every angle (side, back, three-quarter, and the top-down game camera at roughly 50 to 60 degrees
elevation). Possible approaches; pick what works, ideally a combination:

- Let the back of the robe follow the trailing leg: the back chains (and side chains) collide with the calves and
  feet (add foot/ankle capsules if needed), so a leg swinging back carries the hem with it and the hem stays over the
  boot top instead of the boot leaving the tube.
- Reduce stride length and foot lift for long_robe characters in walk/run/sprint (a robed person takes shorter
  steps), keeping feet planted, knees as hinges and the walk symmetric.
- Close the boot tops: cap or darken the open collar so it never reads as a hole (only if the first two cannot hide
  it fully).

Do not change Farmgirl (locked) or the trouser characters.

## Verify

- Close-up renders of Patrus, Pug and the farmwife in walk, run and sprint at several frames (especially the frame of
  maximum back-swing), from side, back, three-quarter and the top-down game camera. Before (current cloth.glb) and
  after. Look at them yourself: no gap between hem and boot, no visible hollow collar.
- Keep what works: robe hangs straight in idle (b53e731), no knee pads, no web between legs, seamless loops, feet
  planted, no limp.

## Rules

- You may edit tools/bake/fit_party.py and tools/bake/add_cloth.py and create helper scripts. Do not commit. No
  downloads. Do not touch `*_rigged.glb`. Farmgirl: only the spike fix in the update below; keep her KEEP backup intact.
- When a character is fixed and checked, copy its `<name>_cloth.glb` to
  `C:/BoK16-9HD/public/models/compare/<name>_cloth.glb`.
- Report: the cause, what you changed, before/after render paths, what still looks wrong, time taken.

## Update 2026-11-30: the user's new screenshots (running, compare page = the committed b53e731 files)

Your in-progress changes to fit_party.py / add_cloth.py are still uncommitted and were not copied to public/, so
these show the state before this task. Look at all three:

- `C:/Users/user/Pictures/Screenshots/Screenshot 2026-11-30 095530.png` - **Pug running, from behind:** the trailing
  boot is completely detached from the body, lying behind him, with one long thin stretched triangle joining it to
  the robe hem (a few vertices weighted to both the foot and the hem/cloth). Also: the back of the robe is split into
  separate strips with gaps, and the white lining/underlayer shows through, and small torn flaps stick out at the waist.
- `.../Screenshot 2026-11-30 095610.png` - **Patrus running, side:** the trailing boot floats in the air behind the
  hem, clearly separate from the robe.
- `.../Screenshot 2026-11-30 095740.png` - **Farmgirl running, side:** dark jagged spikes/shards stick out in front of
  her legs at knee height (her legs "detach out the front"). She is locked, but the user now asks for this to be fixed:
  you may change ONLY what is needed to remove these spikes, starting from her locked backup
  `art/characters/_bake/farmgirl_tripo/farmgirl_cloth_KEEP.glb` / her current pipeline settings, and everything else
  about her must look the same. Show before/after of her in every clip.
- The user says the farmwife has the same detached boots when running.

The user's words: "Most things are looking better now but their feet/boots detach from their legs when running."

Priorities: (1) boots stay attached and covered by the hem in run/sprint/walk for pug, patrus, farmwife; (2) no
stretched triangles between foot and robe; (3) Pug's robe back stays one piece, no gaps showing the lining; (4)
farmgirl spikes. Check the run clip especially at the maximum back-kick frame, from behind, side and the game camera.

## Update 2 (2026-11-30 11:25): user review of your robe-feet round (committed as 110f11f)

User: "Pug's robe is looking pretty weird in idle again now. Patrus is fine now. Farmwife is fine. Farmgirl has broken
legs still, at the front." Screenshots:

- `C:/Users/user/Pictures/Screenshots/Screenshot 2026-11-30 112124.png` - **Pug idle, three-quarter front:** the
  robe no longer hangs straight like it did after the robe-idle round (b53e731): it is skewed and flared out to one
  side with deep wavy vertical folds, as if blown sideways, and the hem is ragged with torn bits. One foot under the
  hem looks pink/skin coloured (check the boot UV remap / boot-top cap you added: wrong texture on Pug's boot?).
  Fix Pug's idle (and the other standing clips: block, cast, hit) back to hanging straight and level, without losing
  your walk/run fix (boots under the hem, robe in one piece). Patrus and the farmwife are approved: do not change them.
- `.../Screenshot 2026-11-30 112243.png` - **Farmgirl running, side:** the front (leading) leg still looks broken
  where the stocking meets the skirt: the lower leg looks separate from the knee/thigh above, with jagged bits at the
  join. Make the leg read as one continuous leg from skirt to boot in every clip, especially run and sprint, while
  keeping the rest of her as in her KEEP file.

Same rules and verify steps as above. Render Pug idle/block/cast from the same three-quarter front view as the
screenshot plus side and game camera, before (current public file) and after; Farmgirl run/sprint/walk side and
three-quarter, before and after. Copy only Pug and Farmgirl to public/ when fixed.
