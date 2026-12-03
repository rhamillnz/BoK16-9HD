---
name: character-pipeline
description: How to rig, cloth, review and deploy the party characters (fit_party.py, add_cloth.py, review_sheet.py) and the rules learned.
---

# Character pipeline

Two bake steps, then a review sheet, then deploy. Work from `C:/BoK16-9HD`.
`B` below means `"C:/Program Files/Blender Foundation/Blender 5.2/blender.exe"`.

## 1. Rig: `tools/bake/fit_party.py`

Rigs a baked Tripo character (A-pose, front -y in Blender) onto the game's
65-bone party skeleton and carries over every clip of the reference model.

- Skeleton: root, pelvis, spine_01..03, neck_01, Head, clavicle/upperarm/
  lowerarm/hand + fingers, thigh/calf/foot/ball.
- The reference skeleton is scaled to the new mesh by head-top height; spine to
  the centre of the torso slices; knee/ankle to the leg slices; elbow/wrist to
  slices along the shoulder -> hand-tip line (A-pose arms).
- Heat weights on a welded copy (the baked mesh is split along UV seams and heat
  weights fail on it), copied back by nearest vertex. Fingers go to the hand
  (Tripo hands are solid); unweighted bits go to the nearest bone.
- Each clip is re-baked so every bone keeps its pose relative to its parent,
  which converts the reference's T-pose rest to the new A-pose rest. Root and
  pelvis travel is scaled with the skeleton.
- Skips a character whose `garments.json` entry has `"locked": true`.
  `CHAR` (env) overrides the character id taken from the output file name.

```
ROBE=1 B -b -P tools/bake/fit_party.py -- C:/ISOBaK/public/models/party/<ref>.glb <W>/<n>_tripo.glb <W>/<n>_carbon.glb
```

`ROBE=1` only for pug, patrus, farmwife.

## 2. Cloth: `tools/bake/add_cloth.py`

Adds garment-category `cloth_*` bone chains (at most 30 extra bones) and a
Verlet/PBD cloth simulation driven by `tools/bake/garments.json`, keeping all 65
standard bones' rest transforms and clip tracks unchanged.

```
B -b -P tools/bake/add_cloth.py -- <W>/<n>_carbon.glb <W>/<n>_cloth.glb
```

`W` = `art/characters/_bake/<n>_tripo/`. Outputs there are
`<n>_carbon.glb` (rig) and `<n>_cloth.glb` (rig + cloth). The compare page shows
`public/models/compare/<name>_cloth.glb`.

Loop clips that simulate: idle, idle_relaxed, walk, run, sprint, block.
Gait clips: walk, run, sprint.

## 3. `tools/bake/garments.json`

One entry per character (keyed by lower-case name) with:

- `legs`: `long_robe`, `dress_short`, or `trousers`.
- `upper`: `none`, `apron`, `tunic`, `long_tunic`, or `coat_split`.
- `hem`, `belt`: heights as a fraction of character height (`0.032` = ankle).
- `apron_hem`: only for apron characters.
- `cloak`: bool.
- `locked`: bool (farmgirl only).
- `notes`: the garment description to follow when weighting.

Read the notes before touching a character: they say where the hem and belt sit,
whether a cowl/hood is attached, and whether a coat is split front and back.

## 4. References

- pug, patrus, gorath, owyn, locklear, james: use their own party model.
- farmer, archer, nighthawk, farmwife: use james as the reference.

## 5. Farmgirl (special, never rebuild)

Her model is built from her locked backup
`art/characters/_bake/farmgirl_tripo/farmgirl_cloth_KEEP.glb`:

1. `fix_farmgirl_spikes.py` removes the underskirt cavity cap / knee spikes and
   the lower-body seam tears, keeping the armature and all 9 clips:
   `blender.exe -b --factory-startup --python-exit-code 1 -P tools/bake/fix_farmgirl_spikes.py -- IN_KEEP.glb OUT_cloth.glb`
2. `fg_knee_pass.py` lowers the high knee lift of run/sprint so the knee stays
   inside the skirt. It re-keys only `thigh_l`/`thigh_r`; mesh, weights, skirt
   bones and other clips are untouched. Thigh forward swing above `A_MAX`
   (default 35 deg) is softly compressed with `SOFT` (default 0.25); the calf
   and foot keep their local rotations, so the knee bend is kept:
   `blender.exe -b --factory-startup -P tools/bake/fg_knee_pass.py -- IN_cloth.glb OUT_cloth.glb [A_MAX] [SOFT]`

Never send her through fit_party/add_cloth, and never overwrite a KEEP file.

## 6. Approved characters — do not change

- **Patrus** and **farmwife**: approved as they are now in `public/`. The shared
  long-robe code changed after they were built (5e8b503), so do not rebuild or
  redeploy them unless a task says so explicitly.
- **Pug**: rebuilt and deployed in 5e8b503 (robe hangs straight in idle, brown
  shoes kept). Keep that result.
- **Farmgirl**: locked (see above).

- **Gorath's sword**: the deployed `party_tripo/gorath.glb` in ISOBaK has its `weapon` node moved by
  (+0.060, +0.057, -0.035) so the grip sits in the palm (2026-12-03). A rebuild or re-export loses this.

## 7. Rules learned

- Trousers never get cloth bones.
- Knees are hinges: no twist, no stretch across the knee.
- Feet stay planted; the foot/ball must not slide or float in contact.
- Walks are symmetric; left and right must read the same.
- No cloth stretch between the legs (a coat tail joined to a trouser leg in the
  Tripo mesh will tear in the run — weight that strip to the coat).
- Robes hang straight in standing clips (idle/block/cast), not flared or kinked.
- Boots stay under robe hems; no boot peeking through the hem.
- Do not overwrite `*_rigged.glb` or any `*KEEP.glb`.
- Only edit `tools/bake/*.py`, helper scripts and skill files. Do not commit, do
  not download, do not touch anything outside `C:/BoK16-9HD`.
- Deploy to `public/models/compare/<name>_cloth.glb` only after the before/after
  sheet is clean.
- Fix an approved character with a small post-pass script on its deployed GLB
  (re-key only the bones/clip involved, or change only the weights/faces at
  fault), not a rebuild. Back up the deployed file first (`<name>_cloth_prev_*.glb`).
  Examples: `fg_knee_pass.py`, `pug_jaw_pass.py`, `robe_death_boots_pass.py`,
  `gorath_coat_pass.py`. Post-passes are not replayed by a rebuild, so a
  rebuilt character needs them run again.

## 8. Review: `tools/bake/review_sheet.py`

Usage, exactly as in its header:

```
blender -b --factory-startup --python-exit-code 1 -P review_sheet.py -- \
    IN.glb OUT_PREFIX [--before BEFORE.glb]
```

It writes `OUT_PREFIX_<clip>.png` (one sheet per clip) and
`OUT_PREFIX_legend.md` (which frames were picked and why). One sheet per clip
(idle, walk, run, sprint, attack, block, cast, hit, death); rows are the
auto-picked frames (gaits: max back-kick, max knee lift, contact; attack:
fastest hand, last frame; idle/block/cast/hit: first and middle; death: last).
Columns are the views: `game` (orthographic ~55 deg
elevation, three-quarter from behind, as the game sees characters), `side`,
`back`, `front34`, and `legs` (hips-to-feet close-up from the side). EEVEE,
textured, a floor and a shadow. With `--before` the before and after are side by
side. Every cell is labelled with clip, frame and view; the long side stays
under ~4096 px.

Run it, for example:

```
B -b --factory-startup --python-exit-code 1 -P tools/bake/review_sheet.py -- C:/BoK16-9HD/public/models/compare/<name>_cloth.glb C:/BoK16-9HD/art/characters/_review/<name>
```

Procedure for every round:

1. Make the sheet **before** you change anything and again **after**. Use
   `--before` for the pairs where you can.
2. Look at **every cell**, not just the angles you chose. A number is not a fix.
3. Write down, per character, what is wrong in each sheet, before saying
   anything is fixed. Never report "fixed" from numbers alone.
4. Only then deploy.

## 9. GLB inspector

For triangle counts, weight checks and moving-clip checks use the inspector at
`C:/Users/user/tools_ext/image-to-3d-scripts`:

```
node inspect.mjs file.glb
```

It cannot read Draco, so inspect an uncompressed re-export of the file.
