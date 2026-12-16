# Brief: "Road to town", a one-take flyover film of the BaK remake

Written 2026-12-16. Inspired by github.com/StarKnightt/bottle-sea (MIT): a film that is just the running
engine, driven by a scripted camera and recorded frame by frame. Read its `src/film/` and `tools/record.mjs`
for the pattern, but write our own code.

## The film

One continuous drone shot, no cuts, about 60–75 s, 2560x1440 at 60 fps, in our own engine and art (the
stylised direction chosen 2026-10-07, not photoreal).

- **Start:** the Chapter 1 start spot in zone 1 (`chapterStart` in `src/game/main.ts`), at the party's eye
  height, looking down the road the way the party faces. Hold 1.5 s so the first frame reads as "the game".
- **Rise and go:** lift to drone height and follow the road toward the town.
- **The land on the way:** fly low past the cliffs, buttes and terraces from `hillCliffs.ts`/`hillDetail.ts`
  (skim along at least one cliff face, close enough to see the scree and foliage), through and over the
  tree lines, over any river, bridge or ruins on the route, and past roadside props.
- **Arrival:** come over a rise so the town appears all at once, then sweep low over the rooftops of
  the HD buildings (inn, houses, blacksmith, church), round the main building, and settle into a slow
  high orbit or pull-back over the whole town. Hold 2–3 s. End.
- **Pacing rule (from bottle-sea):** something new enters the frame every 3–4 s. Never hold an empty shot.
- **Light:** pick one game-clock time (default: late afternoon, warm low sun, long shadows) and let it drift
  about 30 game-minutes over the film toward golden hour. No weather unless it looks good (`?weather=`).
- **Sound:** one music track from the game's own score (default: an exploration song from `EXPLORE_SONGS`;
  Reuben picks), faded in at the start and out at the end.

## How to build it

1. **Survey first, before any code.** Render a top-down map of zone 1 showing the road, hills/cliffs, trees,
   water, the start point and the town (the town nearest the start along the road; confirm its name from
   `FMAP_TWN.DAT`). Mark 8–12 points of interest along the route. Take a still at each with
   `scripts/shoot.mjs` and the fly camera.
2. **Storyboard and check with Reuben.** Turn those into a shot list with times (like bottle-sea's
   README table) plus the stills, and send it to Reuben for approval before building the full film. The
   route and framing are a matter of taste.
3. **Film mode.** Add a `?film=1` URL mode in its own module (`src/film/`), touching `src/game/main.ts`
   only to install it:
   - The camera is a list of keys `[t, pos xyz, look-at xyz, roll, fov]` joined by a smooth spline
     (Catmull-Rom or similar), so the drone never stops. Use eased speed, and keep it above the
     terrain/height field at every point (check every frame of the path in a test).
   - **Everything that moves is a function of film time `t` only**: camera, game clock/sky, grass wind,
     water, foliage sway, NPCs/birds if any. Find every `performance.now()`/delta-time use on the world
     render path and route it through a film clock in film mode. Seeking to any `t` must give the
     same image.
   - No HUD, no party, no encounters, no input, no dialogue. Load every model and texture on the route
     before frame 0 (no pop-in, no LOD switches in view). Highest graphics tier (post, shadows, grass);
     push grass/draw distance higher in film mode if the frame time allows.
   - `?film=1&t=12.5` shows a single frame (for stills and checks); `?film=1&play=1` plays in real time.
4. **Recorder.** Write `scripts/record-film.mjs` (Playwright Chromium on the real GPU, like
   `scripts/shoot.mjs`). Wait for shader compilation (the hills take ~10 s), then for each frame call a
   `window.__film.render(t)` that draws film time `t`. For motion blur, draw each frame from 4
   sub-frame times inside a short shutter, average them, at 2x resolution, then scale down. Pipe the raw
   RGBA frames to ffmpeg (`h264_nvenc`, high quality), then mux the music (OGG from the GOG install) with
   fades. Render in segments so a crash doesn't lose everything. Output `shots/film/road-to-town.mp4`,
   plus 5 stills of the best moments.
5. **Check it like a viewer.** Watch the MP4, and extract frames every second with ffmpeg and look at
   them. Fix: camera clipping into hills or trees, missing/black textures, floating objects, visible
   tiling, shimmering, dull empty stretches, and jerky camera (step in speed or direction).

## Rules

- Work on a branch `film`, in its own worktree. `npm run typecheck`, `npm test`, `npm run lint` and
  `format:check` must pass with `set -o pipefail`. The normal game must behave exactly as before
  without `?film`.
- **The film contains original game data** (terrain, sprites, music from the GOG install). Never commit
  the MP4, stills or frames (add `shots/film/` to `.gitignore`). It's for Reuben's private use and must
  not be published.
- No new runtime dependencies. The recorder may use playwright-core and ffmpeg, which are already here.
- If the town or route has an engine bug (black town, missing buildings), write it up and work around
  it in the route rather than fixing unrelated game code without asking.
- Keep `docs/FLYOVER_PROGRESS.md` updated with the exact next step, in case the session stops.

## Reuben's answers (2026-12-17)

1. Town: the first town along the road from the Chapter 1 start.
2. Length: 70 s.
3. Time of day: late afternoon.
4. Music: an exploration song.
5. The party: standing at the entrance to the town, seen as the camera arrives (not at the start).
