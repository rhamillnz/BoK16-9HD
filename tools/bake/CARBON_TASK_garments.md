# Task: rig clothing by garment type, not one rule for everyone

The user's verdict on round 2: "It is not aware of when people have pants vs a long robe. It's applying the same thing
to all of them. It should break them into categories and rig them differently."

Right now fit_party.py has one `ROBE=1` flag and add_cloth.py guesses robe-or-not from vertex counts, then applies
largely the same machinery to everyone. Replace that with explicit garment categories.

## 1. Classify every character (by looking, not by vertex counts)

Render each character at rest from front, side and back (and look at the source images in
`C:/Users/user/Pictures/Krondor Tripo/1 Ready for Tripo/` if helpful), and write a table in a new file
`tools/bake/garments.json`, one entry per character, for example:

    "locklear": {"legs": "trousers", "upper": "tunic", "hem": 0.47, "cloak": false, "notes": "..."}

`hem` = the lowest edge of the hanging garment as a fraction of the character's height. Suggested categories (adjust if
a character does not fit, and say why):

- **legs**: `trousers` (separate trouser legs visible to the boots), `long_robe` (one tube of cloth to the ankles, legs
  not visible), `dress_short` (skirt/dress ending at the knee to mid-calf, lower legs or stockings visible below).
- **upper** (the garment hanging over the hips): `none` (ends at the waist/belt), `tunic` (hem above mid-thigh),
  `long_tunic` (hem around the knee), `coat_split` (long coat or coat tails split front/back or at the sides, open
  between the legs), `apron` (a panel in front of a skirt).
- **cloak**: true/false (a cape or cloak hanging down the back from the shoulders).

Characters: pug, patrus, farmwife, farmgirl, locklear, james, gorath, owyn, farmer, archer, nighthawk. Write the table
first and put it in your report so the user can correct it.

## 2. Rig each category its own way

The scripts read `garments.json` (fit_party.py instead of the ROBE env var; add_cloth.py instead of detection).

- **trousers**: legs are body. Plain leg weights, follow the thighs and calves exactly, including the seat/buttocks
  (the thigh and pelvis share there the way real hips do). No skirt blending, no cloth bones on any trouser vertex.
- **tunic** over trousers: only the hem band that hangs clear of the trousers moves, a little: a few short chains
  (or none; a hem that is short and close to the body may only need pelvis weighting). The trousers under it are
  untouched.
- **long_tunic / coat_split**: front and back panels (and side panels for a split coat) as separate short chains that
  follow their own thigh mostly and swing a little, so a stepping leg carries the panel in front of it and the back
  panel trails. Never stretch cloth across the gap between the legs.
- **long_robe**: one tube: the skirt chains all round, blended so it moves as one piece, back hanging behind the legs,
  front pushed by the stepping knee without bulging ("knee pads"). Legs inside are hidden, so feet just need to plant.
- **dress_short**: skirt chains above the hem; everything below the hem (shins, stockings, boots) is plain leg with no
  cloth weight at all.
- **apron**: a front panel on the robe/dress.
- **cloak**: chains from the shoulders/upper back down the back, colliding with the back and the backs of the legs.

Keep: knees as hinges, feet planted, symmetric walk (no limp), posture, arm fixes, seamless loops, faces.

## 3. Verify

- For each character, render a **weight map** (colour the mesh: legs/body one colour, each cloth chain another, mixed
  in between) from front, side and back at rest. This shows at a glance whether trousers were wrongly put on cloth
  bones. Put these in the report and look at them yourself.
- Before/after close-ups (hips and legs, walk and run, side, back and three-quarter) for every character.
- Leave Pug's jaw for now unless it is quick. If you touch it, show front and three-quarter face renders in turned-head
  poses.

## Rules

- You may edit tools/bake/fit_party.py and tools/bake/add_cloth.py and create tools/bake/garments.json and helper
  scripts. Do not commit. No downloads. Do not touch `*_rigged.glb`.
- When a character is done and checked, copy its `<name>_cloth.glb` to
  `C:/BoK16-9HD/public/models/compare/<name>_cloth.glb` (overwriting the round-2 file is fine).
- Report: the garments table, per category what you did, the weight-map and before/after render paths, what still
  looks wrong, time taken, any usage figures agy shows.
