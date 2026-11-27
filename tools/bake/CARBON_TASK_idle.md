# Task: a relaxed standing idle clip for villagers

Context: `tools/bake/fit_party.py` rigs Tripo character models onto the game's 65-bone party skeleton and copies nine
combat clips (idle, walk, run, sprint, attack, block, cast, hit, death). The "idle" is a fighting stance, which looks
wrong on villagers. Add a calm standing idle.

## What to build

A new script `tools/bake/add_idle.py`:

    "C:\Program Files\Blender Foundation\Blender 5.2\blender.exe" -b -P tools/bake/add_idle.py -- IN_rigged.glb OUT.glb

It imports a rigged GLB (armature + skinned mesh "body", rest pose is an A-pose: arms straight, about 45 degrees down
and out, front of the character faces -Y in Blender, Z up), adds ONE new action named `idle_relaxed`, keeps every
existing action unchanged, and exports with the same settings fit_party.py uses (see its final `export_scene.gltf`
call: WebP images, Draco, skins, animations, ACTIONS mode, force sampling).

`idle_relaxed`, 72 frames, loops seamlessly (frame 72 equals frame 0):
- Standing upright and relaxed, weight evenly on both feet, feet flat and planted exactly at their rest positions
  (no sliding, no lifting).
- Arms hanging down at the sides from the A-pose: upper arms rotated in toward the body so the hands hang beside the
  thighs (a few cm clear of them, not inside them), elbows very slightly bent, hands relaxed.
- Subtle breathing: spine_02/spine_03 pitch about 1-1.5 degrees, period 72 frames.
- A very slight weight shift: pelvis sway of about 1 cm side to side over the loop, legs compensating so the feet do
  not move (solve the legs so the ankles stay put, or keep the sway small enough that they do).
- Head: a tiny slow turn (2-3 degrees).
Bone names: root, pelvis, spine_01, spine_02, spine_03, neck_01, Head, clavicle_l/r, upperarm_l/r, lowerarm_l/r,
hand_l/r, thigh_l/r, calf_l/r, foot_l/r, ball_l/r. Use quaternion rotations. Work out the correct local rotation
axes from the bones' rest matrices; do not assume an axis.

## Test models (do not modify them)

- C:/BoK16-9HD/art/characters/_bake/farmer_tripo/farmer_rigged.glb  -> write farmer_relaxed.glb next to it
- C:/BoK16-9HD/art/characters/_bake/farmwife_tripo/farmwife_rigged.glb -> write farmwife_relaxed.glb next to it

## Verify (all must pass, show the numbers)

1. Print the world position of foot_l, foot_r, ball_l, ball_r heads at frames 0, 18, 36, 54, 72: max movement < 5 mm.
2. Print the distance from each hand bone's head to the nearest thigh-surface vertex of the body at frame 0: > 2 cm.
3. Frame 0 and frame 72 poses identical (max bone rotation difference < 0.1 degree).
4. Render it: `tools/bake/render_clips.py` renders 4 frames of every clip
   (`blender -b -P tools/bake/render_clips.py -- OUT.glb OUT_DIR`, env CAMDIR="x,y,z" camera direction, e.g.
   "0,-4,1.4" front and "4,0,1.2" side). Look at the idle_relaxed images front and side and check that the pose
   reads as a natural relaxed standing person. Fix and repeat if not.

## Rules

- Only create tools/bake/add_idle.py and the two *_relaxed.glb outputs (plus renders in a temp folder). Do not edit
  fit_party.py or any other file. Do not commit. Do not download anything.
- Report at the end: what the script does, the verification numbers, the render paths, how long it took, and any
  token/usage figures agy shows.
