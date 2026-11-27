# Task: cloth that behaves like cloth (robes, skirts, cloaks, tunic and jerkin hems)

Do this after the arm task (CARBON_TASK_arms.md) is finished. Build on your arm changes; do not undo them.

## What we have found so far (read this first)

`tools/bake/fit_party.py` rigs each Tripo character onto the game's 65-bone party skeleton (see the header comment and
CARBON_TASK_arms.md for the pipeline). There are NO cloth bones: every cloth vertex is skinned only to body bones. The
clothing hanging around the legs is therefore pulled around by the thighs and calves, and that is the source of most
of the "weird things around the legs and knees" the user keeps reporting. What has been tried:

1. Plain heat weights: skirts and tunic hems split into trouser legs, cling to the backs of the legs, and fold at the
   knee.
2. `ROBE=1` (pug, patrus, farmwife, farmgirl): between hips and hem, weights are blurred across the left and right legs
   (so the skirt moves as one piece), calf weight is moved onto the thighs, and the pelvis gets a share near the top.
   Better, but the cloth still only follows an average of the legs: it never swings, lags or settles, and it can
   still pass through a leg that steps forward.
3. Below and just above the knee, real leg surface (shins, stockings, boots) gets its own plain weights back, so legs
   showing under a hem keep their shape (this fixed the farmgirl's "deflated" legs, and before that, detached feet).
4. Non-robe characters: tunic and jerkin hems that hang clear of the thigh give part of their thigh/calf weight to the
   pelvis so they fall from the hips instead of clinging.
5. Knees now bend as true hinges and stance width follows hip width (fixed knees swinging up to 18 cm sideways).

What is still wrong: cloth is weight-blended to legs, so it moves rigidly with them. Long robes look stiff, hems
stretch or fold at the knees, cloaks do not move at all, and cloth passes through the legs in walk/run/attack.

## The idea to try

Give the cloth its own bones and simulate them, then bake the motion into every clip (the game just plays baked
clips, so it needs no physics):

- Add short bone chains for the skirt/hem (for example 6 to 8 chains around the hips, 2 or 3 bones each, parented to
  the pelvis) and for a cloak if the character has one (chains from spine_03 / clavicles down the back). Keep the total
  extra bones modest (roughly 30 or fewer). Name them `cloth_*`. Do not change or rename the 65 existing bones.
- Re-weight the cloth vertices (hem/skirt/cloak region, NOT the legs themselves; keep the leg protection from point 3)
  onto those chains, blending smoothly to pelvis/spine at the top.
- Simulate the chains per clip: a simple spring/pendulum (verlet) simulation is enough. Gravity, damping, stiffness
  back toward rest, and collision against capsules around the thighs and calves (and the trunk for cloaks) so cloth
  is pushed out of the way by a stepping leg instead of passing through it. Make looping clips seamless: simulate the
  loop two or three times and keep the last pass, then blend the first and last few frames.
- Bake the result as keyframes on the `cloth_*` bones in every clip.

The user approved downloading the "Spring Bones" Blender add-on (github.com/artellblender, listed as a cheap way to
make a cloak swing) if you want it. If you use it: put it in a new empty folder outside the repo, read its code before
running it, and make sure it works headless (`blender -b`). Writing your own small simulation in Python inside Blender
is fine too, and is probably easier to run headless. No other downloads.

## How to build it

Prefer a separate post-process script, `tools/bake/add_cloth.py`:

    blender -b -P tools/bake/add_cloth.py -- IN_rigged.glb OUT_cloth.glb

so it can run after fit_party.py. Export with the same glTF settings fit_party.py uses. Check how the game loads
characters (`src/compare/main.ts` and the game code under `src/`) and confirm that extra bones and per-clip baked cloth
tracks will work there. If they will not, stop and report why.

Characters (rigged files in `C:/BoK16-9HD/art/characters/_bake/<name>_tripo/<name>_rigged.glb`):
- Long robes/skirts: pug, patrus, farmwife, farmgirl.
- Tunic/jerkin hems and cloaks: locklear, james, gorath, owyn, farmer, archer, nighthawk.
Start with one robe (patrus or pug) and one tunic (locklear). When those look right, do the rest.
Write outputs as `<name>_cloth.glb`. Do not overwrite `*_rigged.glb` or anything in `public/`.

## Verify (show the numbers)

1. Cloth through legs: per clip (walk, run, sprint, attack), count cloth vertices inside the leg capsules, before
   (the rigged file) and after.
2. Seamless loops: cloth bone pose at the first and last frame of each looping clip differs by under 1 degree.
3. Nothing else broken: feet planted, knees bending forward, arms as fixed in the arm task, faces, the 65 standard
   bones' animation unchanged from the input file.
4. Renders, front and side, of walk, run and attack (`tools/bake/render_clips.py`, env CAMDIR, see the arm task),
   before and after. Look at them yourself: the cloth should hang, swing and lag a little, and not stretch or fold at
   the knees.

## Rules

- You may create tools/bake/add_cloth.py and helper scripts, and edit fit_party.py only if really needed (say why).
  Do not edit other files. Do not commit. No downloads except Spring Bones as above.
- Report: what you built, the numbers above, render paths, any limits or problems, time taken, and any token/usage
  figures agy shows.
