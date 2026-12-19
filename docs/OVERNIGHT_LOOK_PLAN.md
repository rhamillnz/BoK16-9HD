# Overnight look upgrade (night of 18–19 Dec 2026)

Goal: lift the world from "1993 remake" to a detailed, modern action-RPG look (the ground, rock and foliage detail of
recent Diablo / Path of Exile titles, as a quality bar only: no copying their art). The biggest single ask is **what
grows on the cliffs and on their tops**. Work through the queue below, as many items as fit, best quality first.

## Where and how

- Worktree `C:\BoK16-9HD-tatami`, branch `tatami`. Never `C:\BoK16-9HD` (main, the user's game).
- Everything new stays behind `?pbr=1`, so the default look is untouched.
- One commit per item, local only. **Never push, merge, or delete branches.**
- Gate every commit: `set -o pipefail; npx tsc --noEmit -p . && npm run lint && npx vitest run && npx prettier --check <changed files>`.
  A piped `| tail` once hid a failing test, so check real exit codes.
- Nothing from the original game data (or derived from it) goes into commits. Renders under `shots/` are gitignored
  and stay private. New textures go in `public/materials/<name>/` (generated, OK to commit).
- Add unit tests for any pure logic (placement rules, masks computed on the CPU, field bakes).
- Film server: one only, `npx vite --config scripts/film/vite.film.config.ts --port 5191 --strictPort`. HMR is off,
  so restart it after code changes. Stop it when idle.
- Shots: `node scripts/film/isoshots.mjs --pbr-only` (ISO high / mid / low at party, start, town) and
  `shots/one.mjs <spot> <pitch> <dist> <fov> <lift> <out>` (env `Q` adds URL params). Take before/after for each
  item and keep them in `shots/pbr/night/<item>/`. The first shot after a page load can be stale: render it twice.

## Tools available tonight

- Existing PBR maps in `public/materials/`: cliff_rock, meadow_ground, dirt_road, gravel_road, cobble_road,
  hedge_leaves, old_wood. Shared helpers in `src/render/pbrRock.ts` (triplanar, groundSample, colourDetail).
- Procedural TSL (noise, masks, slope/height blends, vertex wind).
- Blender headless for meshes (`blender --background --python ...`), CC0 kits already in `art/incoming/`.
- **ComfyUI + Tatami** (`tools/textures/comfy_tatami.py texture|maps`) for new tileable PBR sets. It needs the GPU,
  and the Basalt model server (port 8080) holds most of the VRAM. Only use ComfyUI if the file
  `shots/pbr/night/GPU_WINDOW_OK` exists (Hermes creates it once it has confirmed nothing needs Basalt). Then stop Basalt,
  generate **every** texture you need in one batch, stop ComfyUI, and restart Basalt with
  `Start-Process C:\Users\user\basalt\basalt-server.cmd -WindowStyle Minimized`. Without the flag, work from the
  existing maps plus procedural detail.
- Cheap workers: Antigravity / Gemini Flash for boilerplate and tests (review every diff yourself).
- **GPU update (22:50, Reuben):** Basalt is stopped for the night and the GPU is free; Hermes runs on Gemini.
  ComfyUI + Tatami may be used freely. **Do not restart Basalt.** Stop ComfyUI when a texture batch is done.
- **TreeGen Studio (ProcThreeTree)** is at `C:\Users\user\extern\ProcThreeTree` (MIT, deps installed with
  `--ignore-scripts`; Studio: `npx vite` there, on a port other than 5191). It has a WebGPU/TSL module
  (`src/webgpu.js`: TSL materials, wind node, forest helpers) for three >= 0.187. Use it for item 3: generate pines,
  broadleaf trees, bushes and cliff shrubs, export GLB with LODs into the override pipeline. Prefer trees you generate
  from its recipes; for library models, check each one's licence before committing. Don't copy its code into BaK;
  if we want its TSL wind or materials, add it as a dependency later (ask Reuben).
- **Nightglass Afterstrike** is at `C:\Users\user\extern\nightglass-afterstrike` (MIT, GLSL/WebGL2). Reference only
  for spell VFX; optional last item: port one effect to TSL as a test.

## Decisions: ask Google's Decision model (via Hermes)

Gemini Decision 2 only picks between fixed options, so phrase every taste call as either
- an **A/B/C choice**: render the candidates side by side on one labelled sheet ("A", "B", "C"); or
- a **yes/no defect check** on one render ("Is there a dark stripe down the road?", "Do the rocks look like flat
  grey plastic?", "Are there visible repeating tiles?", "Is anything floating or cut off?").

Protocol (Hermes runs the model on Nunes; the API key never comes to this PC):
1. Make `shots/pbr/decide/<item-id>/` with `sheet.png` and `request.json`:
   `{"image": "sheet.png", "questions": [{"id": "pick", "question": "...", "options": ["A", "B", "C"]}]}`.
2. Hermes collects it, asks the model, and writes `result.json`:
   `{"answers": [{"id": "pick", "probs": {"A": 0.61, "B": 0.27, "C": 0.12}}]}`.
3. Take the top option, note the probabilities in the commit message, carry on.
4. Don't block on it: work on the next item meanwhile. If no `result.json` appears within ~20 minutes, decide
   yourself and log it as "undecided (no reply)".

Use it for the look choices and for a defect sweep at the end of each item. Defect checks that come back "yes"
above 0.5 go back on the queue.

## Queue (in order)

1. **Boulders.** The grey rocks in and below the cliffs: cliff_rock maps triplanar, colour matched to the cliff strata,
   moss and dirt on upward faces, darker contact band where they meet the ground, scale variety.
2. **Cliff ledges and tops (the user's priority).** Grass, moss, ferns and small shrubs on upward-facing ledges and
   along the cliff rims; overhanging grass tufts on the edges; scree and fallen stones at the foot; darker damp
   streaks running down from ledges. Use slope and height masks in the hill shader plus instanced ledge foliage
   (see `scatter.ts`). Variety by noise so it doesn't read as a stripe.
3. **Trees and bushes.** Bark material (triplanar, ridged), leaf cards with translucency and colour variation,
   darker inner canopy, bushes with more mass. Wind sway in TSL (vertex) for trees, bushes and grass: gentle,
   with gusts that travel across the field.
4. **Animated ground life.** Grass ripple in gusts, a few drifting leaves or pollen near trees, birds optional.
   Keep it cheap and subtle.
5. **Road props (already approved):** fences and hedges near towns (old_wood / hedge_leaves), milestones on highways,
   small wayside shrines. Give solid ones collision footprints.
6. **Sunken lanes and verges:** raised earth banks on some country stretches, and fill the verge gaps on the outside of
   bends.
7. **River banks and water edges:** wet dark band, reeds, stones.
8. **Lighting and grading for the ARPG feel:** stronger ambient occlusion, warmer key light with cooler shadows, light
   fog in the distance, careful contrast. Compare A/B/C via Decision.
9. **Bridges and signposts:** wood and stone materials.

For each item: before shots → change → after shots → Decision checks → gate → commit → one line in the log below.

## Log (Opus appends one line per item: commit, what changed, Decision result)


- **1. Boulders** (637e6fb): cliff_rock triplanar at half tile, regional tint and strata shared with the hills, soil in
  crevices, moss cushions from a new Tatami `cliff_moss` map, damp soiled contact band; flatter slabs, more outcrops and
  broken-off stone clusters (?pbr=1 placement only). Decision: brightness B 0.39 (C 0.32, A 0.29); plastic no 0.89,
  floating no 0.83. Night texture batch (8 Tatami sets) made in one ComfyUI run; ComfyUI stopped, Basalt left off.
- **2. Cliff ledges and tops** (this commit, "Cliff ledges and tops"): hill shader (?pbr=1) lays Tatami turf on tops and
  ledges, moss rings and moderate slopes, scree at the foot (new per-vertex `aboveFoot`), plumb damp streaks on steep
  faces; masks use the geometric normal. Grass tufts stream around the view focus (`ledgeTufts.ts`): clumps on ledges
  in patches and longer tufts hanging over level rims. Kit flowers and ferns cut to an accent. Decision: tiles no 0.61,
  stripe no 0.72, floating no 0.79, lawn no 0.89; streaks "natural?" no 0.86, so streaks were redone (straight, soft);
  re-check filed as 2-ledges-streaks.
  Streak re-check (2-ledges-streaks): artificial pattern no 0.68, "natural damp streaks" no 0.89. Follow-up: the
  streaks may be too faint to read; revisit or drop them.
- **3. Trees and bushes** (this commit, "Trees and bushes from TreeGen"): with ?pbr=1 the kit trees and hill bushes
  are drawn from nine TreeGen species (Scots pine, Norway spruce, oak, birch, beech, bare oak, hawthorn, hazel,
  holly; mobile preset, crossed branch cards, 512 WebP textures, 0.06-1.2 MB each) through `tg_*` manifest keys
  scaled to each kit slot's height. Own TSL material: no metal/AO/vertex colour, matte leaf cards with glow and wind
  sway driven by TreeGen's `_wind` attribute. Ferns, bush4, grove and the Pixal3D extras keep the kit look (TreeGen's
  bracken exported as a 4-triangle card). Decision 3-trees filed (better / blobs / floating / glow A-B).
  Decision 3-trees: better yes 0.71, floating no 0.74, glow B 0.73 (kept), blobs yes 0.52, so back on the queue.
- **3b. Tree blobs** (this commit, "Trees: no dark blobs"): the hill holly read as dark dots and the Pixal3D dead
  spruce as a black tree, so under ?pbr=1 the holly slots use hazel and the Pixal3D extras are not placed.
  Re-check filed as 3-trees-blobs.
- **4. Animated ground life** (this commit, "Ground life"): one wind (`windField.ts`: breeze plus wavy gust fronts
  travelling downwind, CPU twin for tests) drives a gust lean and tip sheen on the grass and a downwind push on the
  TreeGen leaves; `driftMotes.ts` adds 220 pollen specks and 70 tumbling leaves in a box around the view's ground
  point, all placed in the vertex shader (one draw call). All ?pbr=1 only. The first pollen was too big and bright
  (read as confetti) and was cut down. Decision 4-life filed (confetti / distracting).
  Re-check 3-trees-blobs: blobs no 0.88 (fixed). Decision 4-life: distracting no 0.87, but confetti yes 0.81, so the
  motes go back on the queue.
- **5. Road props** (this commit, "Road props"): fences and hedges in runs along the outer streets of towns,
  milestones in the country (one per 150-unit block), rare wayside shrines facing the road. Set out from the
  1-unit road-mask edge cells along their outward normals (the pbr road field is 5.7-unit cells, too coarse), clear
  of other roads and slopes. Procedural instanced meshes with triplanar old_wood / dressed_stone (new maps) /
  hedge_leaves; each prop gets an oriented collision box. Zone 1: 99 fence, 79 hedge, 239 milestone, 92 shrine.
  Decision 5-props filed (better / floating / boxy).
- **4b. Motes, less confetti** (this commit): pollen is now 140 soft round specks (faded from the centre, dimmer),
  leaves 40 long, narrow and darker. Re-check filed as 4-life-2.
- **6. Sunken lanes and verges** (this commit, "Sunken lanes"): verge gaps on the outside of bends are filled with fans
  around the shared corner (`bendFans`, outer side only, so decals never double up); low grassy banks rise beyond the
  ditch on some country stretches (`roadBanks.ts`, a smooth field of position, so they swell and fade along the road;
  no banks on short junction quads). The banks reuse the meadow's own material, after a first darker bank material
  read as a bald ridge. Decision 6-lanes filed (natural / artifact).
  Results in: 5-props boxy yes 0.74, floating yes 0.57; 4-life-2 confetti yes 0.60. All three back on the queue.
- **5b/4c. Props and motes rework** (this commit): hedges get an uneven crown, rounded ends, stronger lumps and a leaf
  bump (no glow); every prop stands on the lowest ground under its footprint; shrines moved out to 5.4 (they stood in
  the ditch, which read as floating). Pollen is off (confetti twice); 40 tumbling leaves remain. Re-checks filed as
  5-props-2 and 4-life-3.
- **7. River banks** (this commit, "River banks"): the river's outline (edges used by one river triangle, normals
  inland) carries a wet mud band (new river_mud maps, glossy at the water, fading 1-3 units into the bank and a
  little over the water to soften the seam), reed beds (tall narrow tufts in clumps from a slow field, leaning out
  over the water) and a few stones. Decision 7-river filed (better / artifact).
  Results in: 5-props-2 all pass (floating no 0.63, boxy no 0.85, better yes 0.82); 6-lanes artifact yes 0.93,
  natural no 0.65 (banks back on the queue); 4-life-3 confetti yes 0.52 (borderline, back on the queue).
- **6b. Banks removed, fewer leaves** (this commit): the sunken-lane banks failed both checks (artifact yes 0.93,
  natural no 0.65), so they are gone; the bend fans stay (a small effect: the verge gaps were mostly narrow).
  Raised banks remain an open idea; they would need grass on top and collision. Falling leaves cut to 24.
  Re-checks filed as 6-lanes-2 and 4-life-4.
- **8. Grading** (this commit): three pbr grades over the medium/high post presets (`?grade=a|b|c` to compare; AO
  depth and radius, saturation, contrast, warm/cool split, vignette); A (warm, gentle AO) is the default until
  Decision 8-grade answers. Key light and fog untouched. Results in: 7-river pass (better yes 0.91, artifact no
  0.86); 6-lanes-2 pass (artifact no 0.93); 4-life-4 confetti yes 0.69 again, so the motes go off next.
- **4d. Motes opt-in** (this commit): after a third confetti verdict (4-life-4 yes 0.69), drift motes are off unless
  `?motes=1`; the grass gusts from item 4 stay.
- **9. Way stones** (this commit): zone 1 has no bridges; its signposts are the kit's sign2/3/4 stone markers. Under
  pbr they keep their carved map with a weathered cliff_rock scan over it (colour detail, roughness, fine bump in
  world space), lifted out of the near-black they rendered as. Dressed stone was tried first and read as brickwork.
  Decision 9-signs filed (better / artifact). Bridges stay open for a zone that has them.
- **8b. Grade B default** (this commit): Decision 8-grade picked B (0.79, A 0.11, C 0.10) but found it too dark (yes
  0.90), so B is lightened (AO 1.4, contrast 1.13, vignette 0.22) and made the default. Re-check 8-grade-2 filed.
- **2c. Streaks redone** (this commit): the faint hairline streaks (2-ledges-streaks: natural no 0.89) become runs of
  varied width (hairline to broad seepage), darker, slightly glossy (lower roughness), fading out towards the wall's
  foot. Re-check 2-streaks-3 filed. Results in: 9-signs better yes 0.66, artifact no 0.62; 8-grade-2 better yes 0.79,
  dark no 0.66.
- **9b. Wooden signs** (this commit): sign1 and signpost are wooden boards, so they get the old_wood scan instead of
  rock (the first version matched every sign*); glowing parts (the signpost's lantern) keep their emissive. Checked
  in the film by pointing sign2 at signpost.glb temporarily (not committed). Decision 9-wood filed.
- **9c. Wooden signs left alone** (this commit): 9-wood said better yes 0.70 but artifact yes 0.94 (the scan's grain
  striped across the boards, still there at a fifth of the strength), so wooden signs keep the kit material and only
  the stone markers get the scan. 2-streaks-3: natural no 0.51 / yes 0.49, pattern no 0.86, so the streaks stay (up
  from no 0.89; no fault found), borderline, logged. Bridges: no bridge models exist in the manifest or code.
- **10. Nightglass port (optional)** (this commit): the crater decal from Afterstrike's Fault Engine ported to TSL
  (`impactCrater.ts`, credited, MIT): radial cracks glow gold, a ring runs ahead, everything cools by 2.5 s. Not yet
  hooked to any game event; shown in the film through a test script (the film API gains `groundAt` for that).
  Decision 10-crater filed.
- **10b. Crater rework** (this commit): 10-crater said better no 0.79 (artifact no 0.77): it read as a firework. Now
  a dark scorch under the cracks that outlasts the glow, fewer and more irregular branching cracks, 8 units across,
  normal blending. Re-check 10-crater-2 filed.
- **Wrap-up** (this commit): 10-crater-2 better no 0.63 (up from 0.79), artifact no 0.88; the crater stays an
  unhooked test module (the TSL port itself works). Open for the morning: the crater's look (bigger blow, debris,
  a camera-facing flash), raised sunken-lane banks done properly (grass on top, collision), bridges for a zone that
  has them, the item-2 streaks at a coin flip, and the river code building a second height field (load time only).

## Default look (19 Dec, Reuben's picks from compare.html)

- **Default look on** (this commit): the new look is the game's default in the game and the film; `?pbr=0` gives the
  old look (`pbrLookFromSearch`, tested). HEAD already matched the picks (boulders brightness B 1.25, ledges after13,
  trees after6, motes off, props after4, verges after5, river after3, grade b2, way stones after2, road mixes by
  place); the wooden signs get the light old-wood scan again (wood-after3). Real game, uncapped, 1600x900:
  Chapter 1 start 87 -> 67 fps, first town (zone 1 village) 91 -> 74 fps. Shots in shots/pbr/night/default-look/.
- 2026-12-19 10:52 11-flora: TreeGen ground flora (13 species: bracken, lady/deer/royal fern, heather, gorse, daisy, poppy, bluebell, yarrow, aster, hair grass, reed; recipes from TreeGen, MIT, see NOTICE). flora.ts places them by habitat (meadow, ledge, verge, shore) in single-species patches; floraField.ts streams 24-unit cells with LOD0 near and LOD1 far. Kit purple flowers/fern cover and tuft reeds removed. Fix: Blender export now writes the real vertex colour (export_vertex_color NAME 'Color'); flora materials use it. Real game fps: start 67 -> 86, town 74 -> 78. Shots shots/pbr/night/11-flora/{before,after}; decision 11-flora asked. Ledge ferns/heather read dark against the turf.
- 2026-12-19 11:12 12-cliff-foot B: cliff-foot distance field (cliffFoot.ts, walls only: |ny| < 0.55, rasterised from above, exact EDT, unit-tested); meadow apron by it: scree at the wall, darker soil, then thinner yellower grass, noise-wobbled, soft contact shadow. Cells ~2.8 units on zone 1 (2048-cell cap), smoothed by bilinear sampling and noise.
- 2026-12-19 11:12 12-cliff-foot A: the hill's last 1.5 units above the foot fade (ragged noise edge) into the same foot scree as the apron (same texture, scale, projection), darken towards the foot, and lose most of the bounce emissive so they match the meadow.
- 2026-12-19 11:42 12-cliff-foot C: rocks and scree drifts along the foot from the same field (footSpots: patchy, 4 tries per cell, open ground only via the field's hill coverage; blocks nearest the wall, part-buried a third; boulder PBR material; chunk-culled; rockpile left out, it reads black), plus a 'foot' flora habitat (lady/deer fern, bracken, hair grass) hugging the base. Real game fps start ~79, town ~77 (flora step 86/78). D (talus mesh) skipped: the apron and the hill fade already remove the line, and it would need collision-neutral geometry per hill. Decision 12-cliff-foot asked (line/float/stripe/better).
- 2026-12-19 11:55 11-flora fix: before shots re-rendered at 8de4935 with the same views (f2/f5 had moved) and settings as after; fps re-measured same session: 8de4935 start ~81 town ~95; flora+foot HEAD town ~76, so FLORA_NEAR 34->20 and FLORA_RADIUS 90->75: town ~87, start ~77. Reeds thinned (shore density 2.2->1.1, cover 0.85->0.6): they read as a hedge. Decision 11-flora-2 asked (adds the ledge row). Earlier '67 -> 86' start figure was across sessions; disregard.
- 2026-12-19 12:00 12-cliff-foot B fix: the field is now the exact distance from each cell centre to the walls' top-down outlines (no EDT, no dilation fudge), so ~2.8-unit cells still follow straight and diagonal walls (test at coarse cells within 0.25). The apron bands are now true widths (scree <1.5, soil <2.8, thin grass <5.5 units). Decision 12-cliff-foot-2 asked.
- 2026-12-19 13:05 13-spells: every castable spell (34) gets its own look in src/render/spellLooks.ts (travel + impact + colours), drawn by spellFx.ts with soft TSL glows, instanced sparks of varied size, jagged lightning, rune-lattice dome, lamp helix, smoke-with-embers for dark spells, and a flash light hidden when idle; combat cast events carry spellIndex; world casts (light/heal/sense) play in front of the party. References: Nano Banana 2x2 grids per spell (prompts in my own words, kept out of the repo), best version picked per spell. Shots shots/pbr/night/13-spells (before = HEAD's gather/bolt/aura). fps same session: town 82, start 88 (earlier ~87/~77, within noise). Gate: tsc, lint, 1380 tests, prettier. Commit dbd3117. Decision 13-spells asked.
- 2026-12-19 14:00 14-buildings: one Tatami batch (ComfyUI started and stopped by me, Basalt left off): lime_plaster, roof_tiles, oak_timber, fieldstone_wall, old_brick (+ thatch, unused, not kept). src/render/buildingMaterial.ts swaps kit building materials by family in the new look: plaster/brick/stone scans in world triplanar (kit hue tints plaster a little), roofs recoloured (kit tile rows x clay scan), timber overlay (kit trims, toned down, oak detail). UnevenBrick is painted stonework so it maps to fieldstone. Shots shots/pbr/night/14-buildings (before = same spot at dbd3117). fps town 82 -> 84 (no cost). Gate: tsc, lint, 1382 tests, prettier. Commit 94f126f. Decision 14-buildings asked.
- 2026-12-19 14:30 13-spells polish: all Nano Banana grids done (34 spells, picks in scratchpad, not committed); every pick matched its look except #31 (now grey smoke) and #42 (spiral drain stream). Gate: tsc, lint, render tests, prettier. Commit 7fb5898.
- 2026-12-19 16:10 15-regions A: survey of every chapter start (zones 1,3,5,7,9 outdoors; 10-12 underground). Dirt, sand and bank strips (new look) now take the dirt/river-mud scans' detail, AO, roughness and bump over their coarse-mip colour (createScanTerrainMaterial, BARE_SCAN); the meadow's straw/clover tints and painted flowers only show where the zone's ground is green, so the red world keeps its own colour. Shots shots/pbr/night/15-regions (before/after per zone, bank/ close-up). fps NOT comparable this round: Basalt (PID 2144) runs elevated and could not be stopped (access denied), and its load swings the game from ~85 to ~15 fps on the same view; Reuben told via Signal. Worktree note: node_modules is a junction to the main checkout, so the game dev server needs shots/night/vite.game.config.ts (fs.allow) or Cinzel 403s and chapters 2/4/6/9 fail to start. Gate: tsc, lint, 1383 tests, prettier. Commit 8605d38. Decision 15-regions asked.
- 2026-12-19 16:50 16-underground: the sewers, mines and dungeons are all slot surfaces (no terrain strips). New look: createSlotMaterial gives every slot a relief and roughness from its own image's brightness, 80% saturation; the mine lantern is lifted 0.9 above the eye (grazing light) and is warm white 0xffc488 instead of 0xffb060. Shots shots/pbr/night/16-underground (zones 11, 10, 12). fps same session: 386/623/546 -> 392/597/596 (noise; Basalt still busy on the GPU). Gate: tsc, lint, 1385 tests, prettier. Commit 722007a. Decision 16-underground asked.
- 2026-12-19 17:20 17-barren-flora: zones whose ground strip's green share is under 0.38 (greenShare, same threshold as the ground shader) drop the flowering TreeGen species and use barrenFlora (meadow x0.3, verge x0.5, ledge x0.7; shore and foot kept). Red world (zone 9) loses its daisies; zone 1 unchanged. Shots shots/pbr/night/17-barren-flora. fps z9 ~180 both; town not comparable (Basalt load). Gate: tsc, lint, full tests, prettier. Commit a68580c. Decision 17-barren-flora asked.
- 2026-12-19 18:10 18-water: shoreField.ts bakes exact distance to the river outline (SHORE_MAX 6, tested on straight, diagonal and coarse grids); the new-look water uses it for greener, less reflective shallows (0.6-4.5 from the bank), choppier ripples by the bank and a broken moving foam band just past the mud band's 0.4 overlap. Rivers in every outdoor zone. Shots shots/pbr/night/18-water (film river close-ups, game town). fps same session town 12 -> 10-12: inconclusive, Basalt (PID 2144, elevated) was loading the GPU again. Gate: tsc, lint, full tests, prettier. Commit 347dc2d. Decision 18-water asked.
- 2026-12-19 19:00 19-red-sand: Basalt stopped by Reuben, GPU free. One ComfyUI batch (started/stopped by me): red_soil, sand. New look: barren zones' Ground strip uses createScanTerrainMaterial with red_soil (BARREN_GROUND) instead of the grass material; Sand strips use the sand scan. Clean fps, same session, before -> after: z1 town 66 -> 67, z3 108 -> 121, z5 86 -> 73 (noise, unchanged code path), z7 83 -> 89, z9 170 -> 174. Note: town was 82-93 this morning, now ~67; bisecting next. Gate: tsc, lint, full tests, prettier. Commit 2b67320. Decision 19-red-sand asked.
- 2026-12-19 19:20 fps bisect (clean GPU): town at 94f126f 71-77, at a68580c 69-75, HEAD 67-77: all within noise; no regression from steps 15-19. This morning's 82-93 were under other machine conditions.
- 2026-12-19 19:45 20-grass: the visible tall blades are the 'grass' instanced mesh (found by hiding meshes; ?grass=off is overridden by settings). New look: blade colour x1.45 like the ground's VGA lift, root 0.8 -> tip 1.2, tips follow the ground's macro/patch noise (STRAW_TIP on dry, LUSH_TIP in hollows). fps same session: town 69 -> 74, z3 109 -> 112 (unchanged cost). Gate: tsc, lint, full tests, prettier. Commit cd67ead. Decision 20-grass asked.
- 2026-12-19 20:00 note on 19-red-sand: no outdoor zone (1, 3, 5, 7, 9) has a Sand strip (terrain6), so the sand scan is wired but not visible anywhere yet; the red_soil change is the visible part.
- 2026-12-19 21:00 21-yards: buildingYards.ts: footprints of the kit town buildings (Box3 of the model x each placement; the original models carry lot-sized geometry, half sizes up to 150, so not those), one draped grid mesh per zone (YARD_MARGIN 4.2, step 0.8) whose shader takes the exact rectangle distance: bare trodden earth at the walls, patchy to ~2.6 out, ragged noise, contact shadow. Also checked: road edges are already ragged (every road face in z5 has a known across coordinate). fps same session: town 64-72 -> 62-78, z3 112 -> 112. Gate: tsc, lint, full tests (1394), prettier. Commit 7b267f4. Decision 21-yards asked.
- 2026-12-19 21:40 22-floors: Basalt still stopped, GPU free. ComfyUI batch (started/stopped by me): cave_floor. createSlotMaterial(map, floor?) lays it on upward-facing slot surfaces (normal y 0.6-0.85) of zones without terrain strips: colour detail x0.75 (keeps each floor's colour and layout), height relief 0.05, roughness. fps same session: z11 355 -> 369, z10 630 -> 623, z12 573 -> 618 (unchanged). Gate: tsc, lint, full tests, prettier. Commit 89457bc. Decision 22-floors asked.
- 2026-12-19 22:30 23-red-stones (dropped, nothing committed): tried kit stones/rocks as barren-only flora species on the red plain (streamed via the flora field, tinted to the ground). Kit scatter_stone models are flat slabs: large and dense they read as paving (fps 170 -> 126), small they vanish; kit boulders are huge and mossy. Reverted. A red world needs its own small rock/pebble models (TreeGen/Tatami rock set) first. Shots in shots/pbr/night/23-red-stones.
- 2026-12-19 23:00 23-red-stones (second try): tools/blender/pebbles.py (headless Blender 5.2) makes pebble1-4 and stone_rock1-2 (displaced flat-bottomed icospheres, LOD0/LOD1, cave_floor texture, ~33 KB each) in public/models/nature/tg/stones. FLORA barrenOnly species (meadow/foot/verge), barrenFlora meadow density 0.3 -> 0.9 (most sites go to stones), stoneLods tints a material copy by groundTint x1.6. fps same session z9 170 -> 172, town unchanged (green zones skip them). Gate: tsc, lint, full tests, prettier. Commit 5518d54. Decision 23-red-stones asked.
- 2026-12-19 23:40 24-meadow: shared meadowPatches(p) in terrainMaterial.ts for ground and grass blades: dryness = macro 0.7 + mid (0.07) 0.22 + fine 0.08 (was 0.6 macro + 0.4 fine), lushness likewise; wider thresholds. Camouflage blobs gone, broad soft dry areas. fps same session town 64 -> 76, z3 103 -> 106. Gate: tsc, lint, full tests, prettier. Commit 3d7920e. Decision 24-meadow asked. Noted for next: river foam reads as a cow-hide pattern at the near bank (step 18).
- 2026-12-20 00:10 25-foam: river bank foam from sin(fromShore*9 + t*1.3) bands (lines drifting shoreward), broken by slow noise, band 0.3-1.9 from shore, strength 0.5 (was hard-thresholded fine noise: cow-hide blobs). fps same session town 64 -> 66 (unchanged). Gate: tsc, lint, full tests, prettier. Commit 53ee37c. Decision 25-foam asked.
- 2026-12-20 00:50 26-skirt: worldSkirt.ts: non-zone tiles within 2 of the zone (6x6 grid each) at the nearest inside-edge height minus 0.08, zone's own Ground material, so the edge view in z7 shows land into the fog (fog full at 1200, skirt reaches 1280). fps same session: town 74 -> 67, z3 106 -> 107, z5 73 -> 73, z7 86 -> 86, z9 161 -> 163 (noise). Gate: tsc, lint, full tests, prettier. Commit 30ef331. Decision 26-skirt asked.
- 2026-12-20 01:40 27-groves: skirtGroves (jittered 9-unit grid, patchNoise cell 70 > 0.55-0.70 by distance, 6-420 units past the edge) + skirtHeight; green zones only, the zone's 3 commonest tree models, styleInstances, chunked (720) with far = FOG_FAR + 100, no shadows. fps same session: town 72 -> 71, z3 112 -> 112, z5 77 -> 74, z7 86 -> 95, z9 184 -> 171 (no trees there: noise). Gate: tsc, lint, full tests, prettier. Commit 43a3f89. Decision 27-groves asked.
- 2026-12-20 02:30 28-windows: MI_WindowGlass (6 kit buildings) swapped in useBuildingMaterials for a glossy glass node material whose emissive = WINDOW_GLOW (1, 0.52, 0.2) x 1.6 x (1 - smoothstep(0.15, 0.6, sunVis)) x lit (65% of 1.6-unit world cells) x per-window level and faint flicker. Night shots via shots/night/nightshot.mjs (] x26 = 21:00). fps same session: night 63 -> 61, day 59 -> 63 (noise). Gate: tsc, lint, full tests, prettier. Commit 41f676c. Decision 28-windows asked.
- 2026-12-20 03:20 29-smoke: chimneySmoke.ts: CHIMNEY_TOPS for blcksmth, house, house1, illhouse, inn (highest brick verts, found by a scratch numpy script over the GLBs); 75% of chimneys smoke (position hash); 18 sprite puffs each, 9 s life, rise 7, drift 6 downwind, swell 0.6 -> 4.4, opacity 0.38, colour by sunVis. fps same session: day 70 -> 68, dusk 72 -> 71. Gate: tsc, lint, full tests, prettier. Commit ea9d34a. Decision 29-smoke asked.
- 2026-12-20 04:20 30-litter: treeLitter.ts: per tree/grove placement a 6x6 draped grid, radius 3.6 x scale, shader fades brown litter (0.12, 0.085, 0.045) x dirt-scan detail x trunk shade by distance plus noise; green zones only. fps same session town 67 -> 74, z3 100 -> 110, z5 84 -> 83. Gate: tsc, lint, full tests, prettier. Commit ad7b606. Decision 30-litter asked.
- 2026-12-20 05:10 31-fireflies: fireflies.ts: additive SpriteNodeMaterial instanced mesh, 4 sites per tree/grove (litterSpots) plus river shoreSpots, cap 8000 thinned evenly; wander loop +-1.6 units, height 0.5-1.7, size 0.55, blink pulse^4 glow 0.4-3.2, faded out by sunVis. Green zones only. fps same session: night by trees 64 -> 64, town night 64 -> 63, z3 night 98 -> 108, day 66 -> 62 (run noise). Gate: tsc, lint, full tests, prettier. Commit 4c42bd0. Decision 31-fireflies asked.
- 2026-12-20 05:50 32-dust: windDust.ts: barren zones only; 1600 sprite motes in a 72-unit box wrapped round the camera, blown along WIND_DIR at 3-6 u/s, grit 0.035-0.085 near the ground plus ~10% soft wisps up to 3.4 wide; colour groundTint x (0.75, 0.48, 0.36), dimmer by night. First tries read as white balls (groundTint is normalised + 35% white), then invisible; settled between. fps same session z9 175 -> 170, z9 facing S 184 -> 179; town unaffected (66). Subtle in stills, meant to read in motion. Gate: tsc, lint, full tests, prettier. Commit cc0fa5a. Decision 32-dust asked.
- 2026-12-20 06:30 33-cavedust: windDust.ts gains DustStyle {count, speed, lift, wisps}; CAVE_DUST = 900 motes, 0.25 u/s, height band 2.6, no wisps, colour (0.4, 0.36, 0.3); used when a zone has no terrain batches (underground). First try kept wisps: grey blobs in the dark, dropped. Red-plain dust unchanged (defaults). fps same session z11 366 -> 385, z10 616 -> 596, z12 600 -> 560 (all far above refresh). Gate: tsc, lint, full tests, prettier. Commit ecfb3f9. Decision 33-cavedust asked.
- 2026-12-20 07:40 34-butterflies: butterflies.ts: 30 sprite butterflies per green zone, homes wrapped round the camera in a 40-unit box (fade at edge, none within 3 units), wandering loop +-3.5, height 0.6-2.4 above camera ground, flap squeezes width, wings drawn in the shader (two lobes each side, dark edges, body), colours 40% white / 30% yellow / 20% orange / 10% blue, hidden when sunVis < 0.25. Tried first: one per 6, then 3, then 2 tree/river sites (too sparse to see near the party), then 80 wrapped (confetti, one across the lens). fps same session: by trees 61 -> 68, z3 107 -> 104. Gate: tsc, lint, full tests, prettier. Commit 8b48719. Decision 34-butterflies asked.
- 2026-12-20 08:40 35-weather: buildingMaterial.ts weathered(): walls (plaster, brick, fieldstone, ashlar, wood) darken toward DAMP (0.5, 0.52, 0.42) x0.85 below 1.1 units of model height (positionGeometry.y; kit bases sit at y=0), ragged by two noise octaves; roof tiles facing up (normalWorld.y 0.3-0.6) get moss (0.22, 0.27, 0.09) where three-octave noise passes 0.3, mixed 0.55. First try was one big flat moss smear; made finer. fps same session town 67 -> 70. Gate: tsc, lint, full tests, prettier. Commit 1e5416c. Decision 35-weather asked.
- 2026-12-20 09:30 36-gusts (dropped, nothing committed): tried carrying the grass gust fronts (gustNode) into the meadow ground shader beyond the blades (paling x0.2, faded in 12-35 units from the camera). From the party's eye height the ground past 35 units is a thin strip at the horizon; even at x2 strength the waves barely showed, and nearer in the blades already carry the gusts. Reverted. fps unchanged either way (z3 ~95). Shots shots/pbr/night/36-gusts.
- 2026-12-20 10:40 36b/37-deadwood: tools/blender/deadwood.py (headless Blender 5.2) makes log1 (3.6 long, r 0.2), log2 (2.2, r 0.32), stump1 (r 0.3, root flares), old_wood scan at 512 px, moss by vertex colour on up-facing sides, LOD0/LOD1, 110-280 KB, in public/models/nature/tg/deadwood + manifest. deadwood.ts: 25% of tree/grove trunks (hash) get one piece 2.2-5.5 units away, random turn, scale 1.1-1.6; instanced LOD0 with shadows; zoneOverrides preloads them when the zone has trees. First tried them as rare flora species: floraSpeciesAt never lets a weight under ~0.5 win a site, so none appeared; then found the zone only preloads listed models. Stumps read a bit pale/pink at dusk. fps same session: by trees 68 -> 65, z3 102 -> 98 (noise range). Gate: tsc, lint, full tests, prettier. Commit 0a56d41. Decision 37-deadwood asked.
- 2026-12-20 11:40 38-walls: first a fix (commit cb258c7): butterflies were flying underground (gated only on !barren; terrain-less zones never count as barren); now they need terrain. Then slotMaterial.ts takes wall maps: cliff_rock triplanar (tile 3) colour detail x0.6 and relief 0.04 on every surface not facing up, underground zones only. Walls are nearly black in the default views; only z11 facing N shows one, so the sheet is brightened (gamma 1.8). fps same session z11 N 335 -> 343, z10/z12 unchanged. Gate: tsc, lint, full tests, prettier. Commit 2eda09f. Decision 38-walls asked.
- 2026-12-20 12:40 39-birds: birds.ts: 6 flocks x 7, flock centres wrapped round the camera in a 320-unit box (none within 40 units), each bird circling 14-32 units round its centre at 12-28 units up, V wings (size 1.2 x 0.65) gliding with bursts of beats, near-black, hidden when sunVis < 0.2; all outdoor zones (terrain present). First version (22-42 up within 90 units) put every flock above the top of a level view. fps same session: town 62 -> 62, z3 100 -> 100, z5 70 -> 72, z9 170 -> 173. Gate: tsc, lint, full tests, prettier. Commit 06b8c1b. Decision 39-birds asked.
- 2026-12-20 13:30 40-dustwisps: the 32-dust wisps (about 10% of motes, soft sprites up to 3.4 wide) read as pale round blobs over the red plain in the 39-birds shots. Tried flattening them into 6 x 1.1 streaks, fainter: they read as glowing puddles. Wisps now off by default (DustStyle.wisps stays); red plain keeps the grit only. fps same session z9 N 165 -> 171, S 167 -> 164. Gate: tsc, lint, full tests, prettier. Commit adcf7c5. Decision 40-dustwisps asked (supersedes the wisp part of 32-dust).
- 2026-12-20 14:30 41-stumps: deadwood.py stump_colours(): sides BARK (0.34, 0.31, 0.27) with moss creeping up below ~45% height (noisy), faces with normal z > 0.8 get CUT (0.68, 0.58, 0.44); logs unchanged (rebuilt byte-identical). First try BARK (0.5, 0.38, 0.28) came out red-orange over the warm scan. Only stump1.glb changes. fps same session by trees 68 -> 69. Gate: tsc, lint, full tests. Commit 9dca2e3. Decision 41-stumps asked (follows 37-deadwood's stump question).
- 2026-12-20 15:40 42-butterflies-near: survey of the region shots showed butterflies 2-4 units from the lens filling a corner (the 3-unit limit was on the home spot; the wander loop adds ~4). Limit now on the actual position, 7 units; wings 0.42 x 0.32 (were 0.5 x 0.38). fps same session town 62 -> 66, z3 108 -> 107, z5 71 -> 74, z7 85 -> 91, z9 173 -> 180 (noise). Gate: tsc, lint, full tests, prettier. Commit 6960740. Decision 42-butterflies-near asked.
- 2026-12-20 16:50 43-ivy: buildingMaterial.ts weathered(): non-roof, non-wood walls get ivy where a broad patch field (noise at 0.11, threshold IVY_SHARE -0.25, ~a quarter of walls) meets a ragged climb (top 1.5-3.5 units of model height) and clump noise, near-vertical faces only; colour hedge_leaves triplanar (tile 1.1) x (0.62, 0.72, 0.55), mix 0.92. Shading only (no leaf relief). fps same session town 64 -> 64 (three headings). Gate: tsc, lint, full tests, prettier. Commit 25c0afd. Decision 43-ivy asked.
- 2026-12-20 17:50 44-crystals: crystalMaterial.ts swaps the cryst* override materials (flat baseColor + strong emissive, no textures) in zoneOverrides: hue = colour + emissive normalised; colour mix(hue x0.6, hue half-white, up the model height); roughness 0.12; emissive = hue x (fresnel^3 x 1.2 + 0.45 glow x height ramp) x 0.5. First tries (bases x0.35, glow 0.25) turned the white crystals into grey stone. Still not truly glassy (no environment reflections). fps same session z9 N 181 -> 166, S 166 -> 162 (~7,000 crystal instances). Gate: tsc, lint, full tests, prettier. Commit c62b24f. Decision 44-crystals asked.
- 2026-12-20 18:40 45-shelter: rain look check (?weather=rain) showed butterflies flying in the downpour. weatherUniforms.ts dryAir = 1 - smoothstep(0.1, 0.3, weatherLight.rain) multiplies butterfly, bird and firefly opacity (drizzle 0.35 and rain 1 hide them). Roads already darken and gloss when wet. fps same session z5 rain 75 -> 68, clear 68 -> 67 (noise). Gate: tsc, lint, full tests, prettier. Commit b260260. Decision 45-shelter asked.
- 2026-12-20 19:30 46-rain: rain look check showed thick bright-white bars close to the lens. weather.ts streak half-width = camDist x 0.0008 (~1.5 px at any range, was fixed 0.009), length 0.85 (was 0.6), colour (0.66, 0.7, 0.76), opacity 0.28 (was 0.35) fading over 0.3-0.5 of the box. fps same session (rain) z5 73 -> 94, z1 68 -> 76. Gate: tsc, lint, full tests, prettier. Commit 2288af6. Decision 46-rain asked.
- 2026-12-20 20:20 47-veiled: mist look check showed full sun and crisp shadows near the camera (mist only moved fog). main.ts passes max(overcast, mist x 0.75) to sky.setOvercast; sky.ts key shadow intensity = 1 - 0.65 x that (OVERCAST_SHADOW_FADE), kept when shadows are toggled. Sun dimming unchanged (x(1-0.5 cover)). Clear weather identical. fps same session z5 mist 84 -> 76, rain 85 -> 98, clear 65 -> 87; z7 all ~96 (noise). Gate: tsc, lint, full tests, prettier. Commit 9dda2b5. Decision 47-veiled asked.
- 2026-12-20 00:30 48-snow (overnight queue item 1, winter): zone 6 ground drew as blue-tinted red_soil (wet gravel). One ComfyUI batch (started/stopped by me, Basalt already stopped): snow_ground, lake_ice. flora.ts isSnowGround (blue the strongest channel of the ground strip) -> snowy; terrainMaterial.ts createSnowGroundMaterial (scan colour x0.9, 12% strip tint, drift noise, cooler slopes, bump 0.05, roughness 0.62-0.87, tile 4). Trees still summer (next step). fps same session z6 N 76 -> 76, S 90 -> 88. Gate: tsc, lint, full tests, prettier. Commit e054bd6. Decision 48-snow asked.
- 2026-12-20 01:20 49-wintertrees: seasonUniforms.ts snowCover (zoneScene sets 1 when snowy, else 0); treeGenMaterial.ts colorNode = map with snow (0.82, 0.85, 0.9) on up faces (leaves ny 0.15-0.6, bark 0.45-0.8) x clump noise (2.2/unit) x cover, leaves desaturated to winter green (0.6 under cover). Kit trees (the bare oak) and hill tufts/cliff tops not covered yet. Zone 5 shot identical. fps same session z6 N 74 -> 68, S 85 -> 78, z5 76 -> 74. Gate: tsc, lint, full tests, prettier. Commit 6177e38. Decision 49-wintertrees asked.
- 2026-12-20 02:00 50-snowhills: hillMaterial.ts mixes HILL_SNOW (0.62, 0.66, 0.72) over the pbr cover where normalGeometry.y + noise passes 0.6-0.78, x snowCover; damp streaks masked off snow. ledgeTufts.ts tufts mix to dead winter grass (0.3, 0.24, 0.14) x snowCover. Zone 5 identical. fps same session z6 N 71 -> 70, S 83 -> 81, z5 73 -> 67 (noise; unchanged path, uniform 0). Gate: tsc, lint, full tests, prettier. Commit 4812357. Decision 50-snowhills asked.
- 2026-12-20 03:00 51-snowfall: weather.ts with snowCover: fall amount max(rain, mist x 0.45), speed 0.16 (rain 1.7), sideways flutter 0.5, flake half-width camDist x 0.0008 x 4.6, square quads masked to soft discs, colour (0.92, 0.94, 0.97), opacity 0.95; mesh also shown in mist when snowy. zoneScene: wind dust over snow is white (0.85, 0.88, 0.93), not ruddy. Zone 5 rain identical. fps same session z6 mist 70 -> 72, storm 69 -> 72, z5 rain 64 -> 64. Gate: tsc, lint, full tests, prettier. Commit b0432d1. Decision 51-snowfall asked.
- 2026-12-20 04:00 52-ice: iceMaterial.ts for the River strip when snowy: lake_ice scan x1.1 (tile 6), drifts (noise -0.15..0.25) and a ragged 0.3-2.2 unit shore bank of snow (0.8, 0.83, 0.88), roughness 0.3 ice / 0.75 snow, light bump. River band uses createSnowGroundMaterial (map now optional); shore-only flora (reeds, royal fern) skipped when snowy; stone tint grey (0.8, 0.8, 0.82) when snowy. The brown planks by the river are a wooden dock model (props step). Bare ice is grey: no environment map to reflect. fps same session z6 river 80 -> 87, S 92 -> 93. Gate: tsc, lint, full tests, prettier. Commit 714b867. Decision 52-ice asked.
- 2026-12-20 04:40 53-roofsnow: buildingMaterial.ts roof weathering mixes ROOF_SNOW (0.78, 0.81, 0.86) where normalWorld.y + moss noise x0.15 passes 0.35-0.6, x snowCover, mix 0.92. Zone 6's buildings sit where the URL start drops the camera into walled pits, so the shots are the zone 1 town with snowCover forced to 1 (temporary line, not committed) before/after this change. fps same session (forced) 56 -> 58. Gate: tsc, lint, full tests, prettier. Commit e1d5d05. Decision 53-roofsnow asked.
- 2026-12-20 05:10 54-snowbanks: zone 6 'planks' by the river were the Bank strip (river_mud scan in the orange-brown strip colour). zoneScene: Bank and Sand strips use createSnowGroundMaterial(undefined, snow) when snowy. Thin bright straight seams across the bank remain; they were on the mud before too (terrain triangle seams, not the material). fps same session z6 river 80 -> 80. Gate: tsc, lint, full tests, prettier. Commit af0b8ee. Decision 54-snowbanks asked.
- 2026-12-20 06:00 55-rockpile (queue item 1, town props): survey of zone 1 props: buildings, fences, hedges, milestones and shrines already converted; no lamps, docks or bridges exist in zone 1. Biggest leftover: rockpile (1,700 instances, kit 'Rocks'). scatterRockMaterial.ts isScree no longer excludes rockpile (excluded since 637e6fb with no reason given). Next leftovers: kit fence (MI_WoodTrim), trough, corn, grave mounds, tstones, inn sign, blacksmith props. fps same session pile 63 -> 61, town 58 -> 58, z3 91 -> 93, z5 66 -> 65. Gate: tsc, lint, full tests, prettier. Commit e0a4a37. Decision 55-rockpile asked.
- 2026-12-20 06:50 56-kitprops: buildingMaterial.ts wood family now also matches MI_Trim_Furniture* and trough; KIT_PROP_MODELS (fence, trough, box, chest_nl) run useBuildingMaterials in zoneOverrides like the buildings. Test updated. Close fence shot: orange-red -> weathered brown with grain and damp feet. Trough/box shots missed (house wall; chest far, encounter text). fps same session fence 58 -> 60, town spots ~55 both. Gate: tsc, lint, full tests, prettier. Commit 6ba9ae3. Decision 56-kitprops asked.
- 2026-12-20 08:10 57-figures (queue item 1, character PBR): film party close-up showed near-black silhouettes on lit ground; figure GLBs have sane PBR (metal only on blades/fittings). fighterModels.ts figureFill: emissive = colour x FIGURE_BOUNCE 0.3 x (1 - 0.7 metalness), emissiveMap = map, skipped if it already glows; in loadPartyModel when the new look is on, and in npcFigures idleMaterial. Test added. Far before-shot kept rendering a stale frame; the close pair is the sheet. Gate: tsc, lint, full tests, prettier. Commit a230fda. Decision 57-figures asked.
- 2026-12-20 09:30 58-figurenight: advisor check of 57 at night: the enemy at the chest spot (8825, -6555) stood lit as by day on a dark field (57-figures/ba_enemy.png). fighterModels.ts keeps filled materials in a set; updateFigureFill(sunVis, underground) each frame from main.ts sets emissiveIntensity = 0.2 + 0.8 sunVis, x0.5 underground. Test added. fps at the chest spot, same session: 57 before/after day 52 -> 52, night 53 -> 55; 58 before/after day 53 -> 50, night 54 -> 53 (noise). shots/night/fight.mjs reaches the fight when the clock is stepped (combat view seen at 21:00). Gate: tsc, lint, full tests, prettier. Commit 22562ef. Decision 58-figurenight asked.
- 2026-12-20 10:10 59-grid (queue item 1, combat arena): first headless look at the arena (fight.mjs at the chest spot, clock stepped). combatView.ts: cells get a 0-1 uv; new look draws each as a soft frame (rim 0.72-0.96 of the half-width full alpha, inside x CELL_FILL 0.4, rounded corners) with the vertex colour; old look unchanged. Idle cells (alpha 0.06) now nearly vanish, so the arena edge shows less. Night fight runs did not reach combat this time (timing). fps same session day fight 44 -> 54, night 47 -> 52 (noise). Gate: tsc, lint, full tests, prettier. Commit 869b87c. Decision 59-grid asked.
- 2026-12-20 10:40 60-winterflies: fireflies.ts opacity x (1 - snowCover) (advisor note). Night shots: z6 loses its few fireflies, z1 keeps them. fps same session z6 night 77 -> 78, z1 night 59 -> 59. Gate: tsc, lint, full tests, prettier. Commit f781472. No Decision (no visible change worth asking about beyond the absence).
- 2026-12-20 04:30 61-c12 (queue item 2, Ch1 cutscenes; user OK'd reading C:/BoK16-9HD/art/cutscenes read-only and committing redrawn frames). Also read (no writes) the original frame exports in art/derived/cutscene-frames (symlink) and the Pug and party refs in C:/BoK16-9HD/art/characters, art/cutscenes/c11_v2. C11: its 2 unreplaced frames are black and plain parchment, nothing to do. INTRO.TTM is publisher/author/title logos: left alone (trademarks). C12: 104 frames = 8 poses + wall + 4 black/white. 13 ComfyUI runs (Qwen Image Edit, comfy_scene.py), masters untracked in art/cutscenes/c12; takes used: arutha_pug_wide/raise/cast, hall_hooded2, hall_hands3, hall_unhooded4 (unhooded with hands down; original keeps them up), wall3 (first take cropped past its torch), caster2. New tools/cutscenes/make_c12_frames.py: arrow drawn from scratch at the original head/tail place (head = pixels at brightness >= 195), spell screen-blended as light from the original's outline, wall and caster colours moved 60% toward the original. In-game check: ?cutscene=C12.ADS,C12.TTM vs &cutscenes=original, plays through (61-c12/ba_all.png). Characters: the text names Arutha, Pug, Locklear, Gorath; the remake puts Owyn in the middle and Locklear in armour on the right, as in C11. fps n/a (static frames). FLAGGED FOR MORNING REVIEW. Gate: tsc, lint, full tests, prettier. Commit 4e89ef9. Decision 61-c12 asked.
- 2026-12-20 05:10 62-ch1card: CHAPTER1.TTM (11 picture frames + a black one shared with C12). 3 ComfyUI runs: card.png (lettering kept correctly), card_I.png (numeral too big, unused), card_I2.png (small numeral after 'hapter'); untracked in art/cutscenes/ch1card. New tools/cutscenes/make_chapter_card.py: whole-screen palette pass (640x400 blocks, 56 colours), parchment 50% toward the original tan, flame painted over (light does not show on parchment) from the original flame's outline, frames 2-9; numeral from frame 9. In-game check ?cutscene=CHAPTER1.ADS,CHAPTER1.TTM vs &cutscenes=original (62-ch1card/after2, before2). fps n/a (static frames). Chapters 2-9 cards share the layout: same tool, new masters per chapter. FLAGGED FOR MORNING REVIEW. Gate: tsc, lint, full tests, prettier. Commit 4bfeefb. Decision 62-ch1card asked.
- 2026-12-20 06:10 63-z1stills: CHOICE FOR REUBEN: Ch1's 'other 2D drawn screens' are taken to be the town and location stills (user said so 20 Dec); all 98 exported scene stills (art/derived/scenes/index.json) are chapter 1's, named GDS<zone><letter>; started with zone 1, GDS1A-1D (LaMut by day and night, Blue Wheel Inn, Fletcher's Post), going zone by zone. sceneHd.ts: REMAKE_SCENES, remakeSceneUrl, scenePictureUrl, ?scenes=original; tests. New tools/cutscenes/make_scene_stills.py (window 15,11 289x101, border 77,28,24, C11 palette pass; night moved 60% toward the original's colours). 4 ComfyUI runs (night = edit of the redrawn day, so they match); masters untracked in art/scenes/z1. In-game ?scene=1A..1D vs &scenes=original (63-z1stills/ba.png). Known: the inn's back door moved right (its hotspot may no longer sit on it), the shop lost the arrows on its walls, the night lost its lit windows. fps n/a (still pictures). FLAGGED FOR MORNING REVIEW. Gate: tsc, lint, full tests, prettier. Commit dd1f5b8. Decision 63-z1stills asked.
