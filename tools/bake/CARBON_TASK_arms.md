# Task: find and fix two arm problems in the rigged characters

This is a diagnosis task: the cause is not known. Investigate, find the root cause, fix it, and prove the fix with
numbers and renders.

## Background

`tools/bake/fit_party.py` rigs a Tripo character mesh onto the game's 65-bone party skeleton and copies nine clips
(idle, walk, run, sprint, attack, block, cast, hit, death) from a reference character:

    "C:\Program Files\Blender Foundation\Blender 5.2\blender.exe" -b -P tools/bake/fit_party.py -- REF.glb SRC_tripo.glb OUT.glb

(env `ROBE=1` for long robes/skirts). Read the header comment and the code. In short:
- The skeleton is fitted to the mesh. Arm, hand and finger bones get their roll aligned to the reference's
  (`align_roll` block near the `ARMS` regex).
- Skin weights are heat weights on a welded copy, copied back by nearest vertex, with several weight fix-ups after.
- Clips are retargeted per frame. Trunk, legs and clavicles copy the reference's movement from rest; arms, hands and
  fingers copy the reference's absolute world rotation (`Rw0[n] = Rs` for `ARMS` bones). Then the pose is solved by
  hand (4x4 matrices) and keyed.

Reference rigs: `C:/ISOBaK/public/models/party/{james,locklear,gorath,owyn,pug,patrus}.glb`.
Rigged outputs: `C:/BoK16-9HD/art/characters/_bake/<name>_tripo/<name>_rigged.glb` (sources: `<name>_tripo.glb` in
the same folder). Which reference each character uses, and its ROBE flag:
locklear:locklear, james:james, gorath:gorath, owyn:owyn, pug:pug(ROBE=1), patrus:patrus(ROBE=1),
farmer/archer/nighthawk:james, farmwife/farmgirl:james(ROBE=1).

## The two problems (reported by the user from the game viewer)

1. **Sword users: the attack stroke ends with a dislocated wrist.** At the end of the `attack` clip the hand holding
   the sword is bent at an impossible angle to the forearm (compare James or Locklear rigged against their reference).
2. **Elbows stretch like chewing gum in some cases.** In some clips/frames the mesh around the elbow is pulled long
   and thin instead of bending. Find which characters and clips, and why.

## How to work

- Measure first. Compare the rigged character with its reference at the same frames: for example the wrist angle
  (hand vs lower arm direction, and twist about the forearm) over the attack clip, and the elbow angle and the
  upper/lower arm lengths. Find where they differ and why (bone placement, roll, retarget maths, weights?).
- Render to look: `tools/bake/render_clips.py` renders 4 frames of every clip
  (`blender -b -P tools/bake/render_clips.py -- IN.glb OUT_DIR`, env `CAMDIR="x,y,z"` sets the camera direction,
  e.g. "0,-4,1.4" front, "4,0,1.2" side). Write your own close-up render scripts if needed.
- When testing a change, write test outputs as `<name>_carbon.glb` next to the rigged files. Do not overwrite
  `*_rigged.glb`.
- Re-check that you have not broken what already works: feet planted, knees bending forward (not sideways), posture,
  faces (Patrus, Pug), robes.

## Rules

- You may edit `tools/bake/fit_party.py` and create scripts under `tools/bake/` or a temp folder. Do not edit other
  files. Do not commit. Do not download anything. Do not overwrite `*_rigged.glb` or anything in `public/`.
- Report at the end: the root cause of each problem (with the numbers that show it), what you changed (a summary of
  the diff), before/after numbers, render paths for before/after, which characters you tested, how long it took, and
  any token/usage figures agy shows.
