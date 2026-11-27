# Task: crotch webbing between the legs on trouser characters (run / sprint / attack)

Your garments round fixed the walk, but your own render disproves one claim: Owyn's run still shows a large dark sheet
stretched from the crotch to the back of the trailing thigh, exactly like the user's screenshot 173206:
compare shots/_tmp_garments/screenshots/before/173206_owyn_run_f16.png and .../after/173206_owyn_run_f16.png (almost
identical). The report said "seat follows thigh cleanly". Do not report a fix your render does not show.

Likely cause (check it): crotch/inner-seat vertices of the trousers carry weight from BOTH thighs (plus pelvis), so
when the legs split in a run they stretch into a membrane between the legs. That is fit_party.py weighting, not cloth.

Fix: below the crotch, no vertex may mix left and right thigh/calf weights. Assign each trouser vertex to its own
side's leg (by which leg it belongs to geometrically, e.g. nearest leg segment / side of the mid-plane measured in
the leg's own frame, not just x), with only a short, smooth pelvis blend near the top of the inner thigh. Check the
inner thighs and seat from below, behind and the side in run f6/f16, sprint and attack (big leg splits).

Characters: every `trousers` character in garments.json (locklear, james, gorath, owyn, farmer, archer, nighthawk).
Farmgirl stays locked; do not touch her files. Keep everything else that works.

Verify: for each trouser character, (1) count vertices below the crotch with weight on both thigh_l/calf_l and
thigh_r/calf_r above 0.05 (before/after, should be ~0), (2) the longest triangle edge in run/sprint/attack frames
(before/after), (3) before/after renders of run f16 side and back34 and sprint, and LOOK at them. Copy fixed
`<name>_cloth.glb` files to public/models/compare/. No commits, no downloads. Report as before, with times.
