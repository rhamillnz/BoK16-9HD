# Task: long robes in idle (Pug, Patrus; check Farmwife too)

The user says walking is now fixed for everyone. Remaining: "patrus and pug have an odd shape to their robe when in
idle". Their screenshots (C:/Users/user/Pictures/Screenshots/):
- `Screenshot 2026-11-29 1848111.png`: Pug from above in idle. The robe splays into a wedge/tent toward the feet.
- `Screenshot 2026-11-29 184912.png`, `...18492.png`: Patrus from the side in idle. The robe is a stiff tent pushed
  out by both legs of the wide fighting stance, bulging at the front knee and flaring at the hem.
- `Screenshot 2026-11-29 184950.png`, `...1849502.png`: Patrus from below. The closed bottom cap Tripo modelled across
  the inside of the robe is stretched into a dark box between the legs, and the legs show through it.

What to do:
1. Idle (and block, cast and other standing clips): the robe should hang under gravity from the hips and fall between
   the legs, with the hem roughly level and only gently pushed by the knees. It should not stand off the legs like a
   tent. Look at the collision capsules/pad, stiffness toward rest and cone limits for standing poses; a wide stance
   should give a robe that drapes between the feet, not one that wraps both legs from the outside.
2. The bottom cap: find the faces that close the bottom of the robe tube (below the hem height, inside the tube,
   facing down or inward) and either remove them from the mesh in add_cloth.py, or skin them so they follow the hem and
   never stretch. Removing them is fine: the game camera looks down from above. Make sure the robe's outer surface and
   hem edge stay intact and the inside does not show holes from normal viewing angles.
3. Keep walk/run as they are now. The user is happy with walking. Compare before and after on walk and run, and do
   not make them worse.

Characters: pug, patrus, and check farmwife (long_robe) for the same thing. Farmgirl stays locked. Do not change the
trouser characters.

Verify: before/after renders of idle frames 0 and mid from above, the side, three-quarter and below for each robe
character, plus walk and run side views to prove nothing regressed. LOOK at them. Copy fixed `<name>_cloth.glb` to
public/models/compare/. No commits, no downloads. Report with render paths, times and anything left.
