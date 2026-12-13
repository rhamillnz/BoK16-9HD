# Plan: Modelling Reuben's House in Headless Blender 5.2.2

Written independently by **Neon** for Reuben / Hermes / Claude. Targets headless **Blender 5.2.2 LTS** (`C:\Program Files\Blender Foundation\Blender 5.2\blender.exe`) on `rubinskipc`.

---

## 1. Goal & Deliverables

Produce a clean, real-world-scale 3D exterior model of Reuben's house cleanly rebuilt from real-world imagery and GIS/mesh data (not raw photogrammetry blobs):

- **Coordinate convention:** `1 Blender unit = 1 metre`, Z-up, `+X = East`, `+Y = North`, origin `(0, 0, 0)` at footprint ground centroid.
- **Deliverables (stored in a private local output folder outside git, never committed):**
  - `house.blend` — structured parametric/clean mesh scene (`Terrain`, `Walls`, `Roof`, `Openings`, `Details`, `Ref_Overlay`, `Cameras`).
  - `house.glb` — clean game/viewer-ready GLB export (`Ref_Overlay` excluded).
  - `verify_sheet.png` — headless contact sheet comparing top-down ortho over the calibrated satellite tile, 4 cardinal elevations, and virtual cameras matched to Street View pano headings.

---

## 2. Data Sources (Priority Order & Fallbacks)

| Priority | Source | What It Gives | Access / Caveats |
| :--- | :--- | :--- | :--- |
| **1** | **Google Map Tiles API — Photorealistic 3D Tiles** (`tile.googleapis.com/v1/3dtiles/root.json`) | Textured metric glTF/b3dm 3D mesh of roof ridges, dormers, garages, terrain slope, and adjacent trees/houses. | Best direct height & 3D massing truth, **but** requires a billing-enabled Google Maps Platform API key; raw mesh is noisy/melted and used strictly as a tracing guide (`Ref_Overlay`), not the final model. |
| **2** | **Google Maps Static API (Satellite) + Street View Static API (+ Metadata API)** | **Satellite:** crisp orthogonal roof plan (`zoom=20..21`, `scale=2`). **Street View Metadata:** exact pano `(lat, lon)`, capture date, `pano_id` before fetching tiles. **Street View Imagery:** street-level facades (`fov=60..90`, `pitch=0..15`) for windows, doors, storey count, roof pitch, porch/verandah, cladding, trim colours. | Requires Google Maps API key with Static Maps & Street View enabled. Rarely shows rear or side-alley facades; best paired with oblique compass angles (`maptype=satellite` at max zoom + Street View sweeps left/right along the frontage). |
| **3** | **OpenStreetMap Overpass API** (`overpass-api.de`) | Free, zero-key `way["building"]` polygon vertices in WGS84 lat/lon plus any `building:levels`, `height`, `roof:shape`, `roof:orientation` tags. | Best zero-cost footprint fallback. Caveats: residential polygons are sometimes 1–2 m offset from imagery, simplified into boxes, or missing height/roof tags altogether. |
| **4 (NZ)** | **LINZ Data Service / OpenTopography** *(if property is in New Zealand)* | High-accuracy **NZ Building Outlines** (traced from aerial ortho), **1 m LiDAR DSM & DEM** (`roof_z = DSM - DEM` to ~±0.15 m plus exact ground slope), and open high-res urban aerial imagery. | Free account/API key; often significantly cleaner than OSM footprints and gives true metric elevation even without Google 3D Tiles. |
| **5** | **User-Supplied Phone Photos & Tape Check** | Rear/side elevations invisible from the street + 1 known width measurement (e.g., garage door opening or front wall width). | Eliminates guesswork on hidden back decks/windows and locks overall model scale to within ±1–2%. |

---

## 3. Extracting Footprint, Heights & Architectural Spec (`house_spec.json`)

Instead of hardcoding vertices in a one-off Python script, split extraction and mesh generation across an explicit intermediate spec file **`house_spec.json`** (kept local/private with the property data):

### A. Footprint Extraction
1. **Seed polygon:** Query OSM Overpass (and LINZ Building Outlines if in NZ) around `(lat0, lon0)` and project vertices to local East-North meters `(x, y)`.
2. **Satellite trace & overlay check:** Render the seed polygon onto the calibrated Google Static satellite image (or high-res ortho). Because roofs overhang walls (`0.45–0.60 m` eaves on typical houses), visually distinguish **roof outer edge** vs **wall line**: inset traced roof edges by the estimated eave width when no Street View/eave shadow clarifies it.
3. **Wing decomposition & orthogonality:** Split L/T/garage shapes into overlapping/adjacent rectangular wings (`main_wing`, `garage_wing`, `porch_wing`) and snap near-right angles (`±2°`) to crisp `90°` corners unless the facade visibly angles (bay window / octagonal nook).

### B. Height, Roof Pitch & Facade Detail Extraction
- **Path 1 — 3D Tiles or LiDAR DSM/DEM available:**
  - Sample/slice terrain `z` along the wall perimeter to get foundation ground slope (`z_min`, `z_max`, plinth rise above low corner).
  - Read roof `z_eave` and `z_ridge` over each wing span `W`: `wall_height = z_eave - z_ground`, `roof_pitch = atan2(z_ridge - z_eave, W / 2)`.
- **Path 2 — Satellite + Street View only (no 3D height data):**
  - Read roof form (`hip`, `gable`, `skillion`, `Dutch gable`, `flat parapet`) and ridge orientation visually from satellite shading + Street View silhouette.
  - Estimate vertical dimensions using standard architectural anchors visible in Street View frames:
    - Exterior entry door height `~2.04–2.10 m`
    - Single / double garage door `~2.10 m` high × `~2.40 m` / `~4.80–5.00 m` wide
    - Standard timber/concrete storey height `~2.40–2.70 m` floor-to-ceiling (`~2.8–3.0 m` floor-to-floor on two-storey builds)
    - Timber boundary fence `~1.80 m`
  - Using Street View Metadata pano `(lat_cam, lon_cam)` → ground distance `D` to the front facade and known vertical `FOV`, compute elevation deltas from pixel positions: `Δz ≈ D * (tan(pitch + Δθ) - tan(pitch))`.
- **Facade openings (`openings[]` per wing wall):**
  - Record normalized horizontal position `u` along each wall (`0..1` or meters from corner), `sill_z`, `width`, `height`, and `kind` (`window_casement`, `window_slider`, `entry_door`, `garage_door`, `sliding_glass`, `bay`).
  - Record exterior features (verandah/porch posts, chimney `[x, y, w, d, top_z]`, attached deck/steps, carport, material palette sampled from Street View crops).

---

## 4. Scale Calibration & Coordinate Transforms

1. **Google Static Satellite resolution (`m/px`):**
   $$\text{m\_per\_px} = \frac{156543.03392 \cdot \cos(\text{lat}_0 \cdot \pi / 180)}{2^{\text{zoom}} \cdot \text{scale}}$$
   *(Fetch with `scale=2` and `size=640x640` for `1280x1280` effective pixels; `scale=2` halves meters-per-pixel over the exact same Web Mercator ground tile.)*
2. **WGS84 → Local Tangent Plane (ENU metres):**
   With local centroid `(lat0, lon0)` in degrees (or exact ECEF `ecef_to_enu(lat0, lon0)` matrix when converting glTF 3D Tiles):
   - Fetch bounding tile / 3D Tiles glTFs, convert tile `transform` / `RTC_CENTER` from **ECEF (Earth-Centered Earth-Fixed)** to local ENU `(X=East, Y=North, Z=Up)`, and apply glTF `Y-up -> Blender Z-up` rotation.
3. **Triple Calibration Cross-Check:**
   Compare at least three independent measurements before detailing:
   1. Known Street View architectural width (e.g. double garage door `~4.8–5.0 m` or front facade length from pano distance + FOV span).
   2. Satellite Web Mercator pixel span × `m_per_px`.
   3. OSM / LINZ footprint edge length.
   Require `< 5%` agreement across sources (or calibrate to user's tape measurement if provided).

---

## 5. Headless Blender 5.2.2 LTS Workflow (`rubinskipc`)

Invoke deterministically from shell (no GUI):

```powershell
"C:\Program Files\Blender Foundation\Blender 5.2\blender.exe" -b -P tools/house/build_house.py -- <private_dir>/house_spec.json <private_dir>/house.blend <private_dir>/house.glb
```

### Modular Script Stages (`build_house.py`)
1. **Metric Scene Init:** Reset factory scene cleanly, set `unit_settings.system = 'METRIC'`, `scale_length = 1.0`, create clean collections (`Terrain`, `Walls`, `Roof`, `Openings`, `Details`, `Ref_Overlay`, `Cameras`).
2. **Reference Alignment (`Ref_Overlay` only):**
   - Spawn calibrated satellite quad at `Z = -0.02` scaled to exact `(img_w * m_per_px, img_h * m_per_px)`.
   - Optionally import raw 3D Tiles `.glb` aligned into local ENU so heights/ridges can be visually verified against clean geometry. *(Exclude `Ref_Overlay` from `house.glb` export.)*
3. **Ground / Plinth Mesh:** Build gentle sloped site mesh from DEM / 3D-tile ground samples (or flat concrete/lawn pad around perimeter + concrete foundation slab under walls down to lowest grade so zero walls float on sloped lots).
4. **Wall Massing (`bmesh`):** Construct rectangular/polygonal wall wings cleanly from `house_spec.json`, extrude vertically per wing `wall_height`, solidify/thicken outer shell (`~0.24 m`), and keep crisp sharp edge creases or bevels.
5. **Roof Builder:** Generate parametric gable, hip, skillion, or multi-wing intersecting roof geometry per wing with specified pitch (`degrees`), `eave_overhang`, fascia boards, soffit undersides, ridge capping, gutters, and chimneys.
6. **Window, Door & Porch Geometry:** Cut clean facade openings (grid-aligned `bmesh` wall splits or clean manifold boolean cutters), insert recessed window frames, mullions, glass panes, sills, panelled entry/garage doors, and porch posts/roofs.
7. **Materials & UV Projection:** Apply box/cube UV mapping scaled in real-world metres; set clean `Principled BSDF` materials matching cladding (weatherboard horizontal normal/bump, brick, stucco/plaster), roof (corrugated/metal/tile), timber trim, glass (`Roughness ~0.05`, `IOR 1.5`), concrete driveway/path.
8. **Export:** Save `house.blend` (packing small textures cleanly) and export `house.glb` (`export_selected` or excluding `Ref_Overlay` & `Cameras`).
9. **Headless Verification Renders:**
   - **GPU-safety note:** While Qwen or any user job holds the GPU on `rubinskipc`, **never run EEVEE or GPU Cycles**. Render verification sheets using **`BLENDER_WORKBENCH`** or **`CYCLES` with `--cycles-device CPU`** at low samples (`32–64`)! Once GPU is idle, EEVEE/GPU Cycles can render full PBR beauty shots.
   - Camera rig for `verify_sheet.png`:
     - Top-down orthographic overlaid on the calibrated satellite quad (alignment check).
     - 4 cardinal orthographic/low elevations (N/S/E/W).
     - Street View match cameras placed at each Street View pano's ENU `(x, y, z + ~2.4m)` looking at the Street View heading & FOV for direct visual comparison.

---

## 6. Honest Division of Labour: Neon vs Claude

| Strength Area | Best Agent | Why & How We Split Work |
| :--- | :--- | :--- |
| **Satellite, Aerial & Street View Visual Interpretation** | **Neon (Gemini)** | Inspecting multi-wing roof ridges/hips/valleys, identifying weatherboard vs brick cladding, spotting recessed porches, chimneys, dormers, solar panels, reading architectural ratios cleanly, authoring `house_spec.json` from visual evidence, and visually comparing Blender verification contact sheets against Street View photos to spot proportion or detail misses. |
| **ECEF/ENU Geodesy, 3D Tiles & Overpass API Code** | **Claude** | Exact WGS84 ellipsoid / ECEF-to-ENU matrix math, parsing Google 3D Tiles `tileset.json` hierarchy (`RTC_CENTER`, bounding boxes, glTF axis transforms), Overpass/LINZ GeoJSON conversion, and building clean retry/cache fetchers. |
| **Complex `bmesh` Procedural Roofs & Cutters** | **Claude** | Clean intersecting hip/valley roof math without non-manifold geometry, boolean/split window-cut topology, modular Python architecture, and Blender 5.2 API nuances. |
| **Clean Reference Texture Cleanup *(if needed)*** | **Neon (built-in image tool)** | Turning cropped cladding/roof samples into clean seamless textures if custom PBR maps are wanted (reporting exact image counts). |

**Recommended joint flow:** Claude writes the headless fetchers (`fetch_house_refs.py`) and Blender builder (`build_house.py`); Neon inspects the fetched satellite + Street View + 3D-tile overlay shots to draft and refine `house_spec.json` and review every verification render until silhouette, window rhythm, roof pitch, and materials match accurately.

---

## 7. Inputs Needed from Reuben (Before Starting)

1. **Property address or `(lat, lon)`** — kept strictly in a private untracked folder outside `BoK16-9HD` / `ISOBaK` git repos (never committed or pushed).
2. **Data-access choice:** Whether a Google Maps Platform API key (with billing enabled for Static Satellite / Street View / 3D Tiles) is available, or whether to start with free OSM Overpass (+ LINZ open data if NZ) + manually saved Street View / aerial screenshots.
3. **Missing-angle references & target detail:** Whether Reuben can snap 2–3 quick phone photos of the back/sides (unseen by Street View) + one real measurement (e.g. garage width), and whether the target is a clean architectural blockout or detailed PBR showcase asset.
