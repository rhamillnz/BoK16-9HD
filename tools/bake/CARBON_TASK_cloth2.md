# Task: cloth and legs, round 2 (the user's review of your cloth and arm work)

Your arm and cloth work is committed (d56d31b). The user looked at every character in the compare viewer and it is
NOT done. Their notes (quoted, then what to look for):

1. **Pug: "jaw is still bung."** When the head turns or tilts, the lower face/jaw does not follow the head cleanly
   (the hood and collar sit close around his jaw). See the face/beard/neck blocks in fit_party.py (`m_face`, `m_beard`,
   `m_neck`). Render posed close-ups of the face (idle, walk, attack, cast) from the front and three-quarter view.
2. **Pug: "the cloth still doesn't hang down behind his legs and acts kinda weird when he walks, like his knees have
   big pads on them."** The robe bulges out in front of the knees (the leg-capsule push-out pad is probably too big, or
   pushes the wrong way) and the back of the robe does not fall behind the legs.
3. **Locklear: "pants whose bum seems to move independently of his legs."** Trouser seat/buttock vertices are probably
   being weighted to `cloth_*` bones (or to the pelvis) instead of following the thighs. Trousers and buttocks are body,
   not cloth: only cloth hanging clear of the body should go on cloth bones.
4. **Gorath: "cloth around his legs does a weird flick out that makes no sense. His butt also acts weird."** Look
   for chains snapping or popping (cone clamp, collision push-out jumping, the gait "wind" term), and the same
   buttock problem as 3.
5. **Owyn: butt acts weird too.** Same as 3.
6. **Patrus: the same thing (butt), and the robe as in 2.**
7. **Farmwife: the same.**
8. **Farmgirl: "very strange legs in a few different ways."** Check her legs closely in every clip: shape, volume
   (stockings must stay round), knees, feet, and cloth passing through or pulling the legs.
9. **Bandit archer and Nighthawk: "look less crazy but walk with a bit of a limp."** This may be a regression from
   your fit_party.py changes (you changed `restS`/`restHS` to include the source matrix and set
   `arm.matrix_world = Identity`) rather than from the cloth. Compare their walk against the version before your work:
   `git show 329dbba:tools/bake/fit_party.py > some_temp_file.py` and rig with that. Measure left and right leg timing,
   stride length, knee angles and hip height over the walk cycle; both legs should be symmetric (half a cycle apart).
   Check every character for this, not only these two.

## How to work this time

- For EACH numbered point, make a before/after close-up render of exactly the thing the user describes (camera on the
  hips/legs or face, a few frames of walk and run, side, back and three-quarter views), and look at it yourself. Do not
  rely on aggregate numbers alone; your penetration counts went down but the user still sees these problems.
- Fix causes, not symptoms. Keep what already works: feet planted, knees bending forward (not sideways), posture, arm
  fixes, seamless loops.
- Outputs: re-run fit_party.py into `<name>_carbon.glb` and add_cloth.py into `<name>_cloth.glb` as before. When a
  character is fixed and checked, copy its `<name>_cloth.glb` to `C:/BoK16-9HD/public/models/compare/<name>_cloth.glb`
  so the user can see it in the viewer (this is allowed now). Still do not touch `*_rigged.glb`.
- You may edit tools/bake/fit_party.py and tools/bake/add_cloth.py. Do not commit. No downloads.

## Report

Per numbered point: the cause you found (with numbers), what you changed, and the before/after render paths. Then:
which characters were copied to public/, anything you could not fix, time taken, and any usage figures agy shows.
