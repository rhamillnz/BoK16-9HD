# House model in Blender: plan

Draft, 2026-12-13. No address or coordinates appear here on purpose (this repo has a GitHub remote). Keep all
house data in a folder outside any repo, for example `C:\House\`.

## 1. Google is not a usable source

Google's terms forbid deriving geometry from its imagery, by script or by hand:

- [Map Tiles API policies](https://developers.google.com/maps/documentation/tile/policies): no tracing or digitizing
  satellite imagery, no building 3D or terrain models, nothing traced or derived from Photorealistic 3D Tiles.
- [Geo Guidelines](https://about.google/brand-resource-center/products-and-services/geo-guidelines/): no data created
  from Street View; no reconstructing 3D models from Google Earth output.
- [Consumer Maps terms](https://www.google.com/help/terms_maps/): no copying beyond what the guidelines allow.

I found no personal-use exception. (The main Platform terms page would not load fully; the wording above comes from
the other three pages.) So: no Static API, Street View or 3D Tiles. That also avoids an API key and billing.

## 2. Sources to use instead

In order of value:

1. **Council property file**, if it holds consent drawings: floor plan and elevations with dimensions. If these exist,
   most of section 4 is just typing them in.
2. **Reuben's photos and tape measure** (section 3). Needed in any case for windows, doors and colours.
3. **Open survey data**, if the house is in New Zealand: [LINZ Data Service](https://data.linz.govt.nz/), CC BY 4.0
   with attribution. [1 m LiDAR DEM](https://catalogue.data.govt.nz/dataset/new-zealand-lidar-1m-dem1) and regional
   1 m DSMs exist; coverage at the address must be checked. Also check the catalogue for point clouds, aerial imagery
   and building outlines (not confirmed). Elsewhere, look for the national LiDAR equivalent.
4. **OpenStreetMap footprint** (Overpass, ODbL) as a fallback. Often missing or rough for single houses. Query a wide
   box, not the house itself.

## 3. What Reuben collects (one visit, outside)

- One straight-on photo of each wall, the whole wall and roof edge in frame, from as far back as possible, on an
  overcast day. Plus the four corners at 45 degrees.
- Tape measurements: every outside wall length; ground to eave at one corner; eave overhang; one window and one door
  (width, height, sill height).
- Notes: roof material, wall cladding, anything hidden from the photos (rear, between house and fence).
- A rough sketch of the outline with the walls numbered.

## 4. From data to numbers

Everything goes into one file, `house.json`, in metres. The build script reads only that.

| Item | Method | Check |
|---|---|---|
| Scale and axes | LINZ grid (NZTM2000, EPSG:2193) is metres; origin at one corner; keep true north | Each taped wall within 5 cm (tape wins) |
| Footprint | Tape and sketch; LiDAR/outline as cross-check. A roof outline includes eaves: subtract the overhang | Outline closes within 5 cm |
| Heights | Tape for eave. LiDAR: DSM minus DEM inside the footprint gives ridge and eave | Within 20 cm (1 m grid is coarse) |
| Roof | Hip or gable read from photos; pitch from a gable-end photo or plane fit to LiDAR points | Render overlaid on photo |
| Windows, doors | Rectify each wall photo (4-point homography against the measured width and height), mark opening corners, read off metres | Taped window within 3 cm |

Without a taped eave height, photo rectification has no vertical scale, so that measurement is not optional.

## 5. Blender build (headless)

`blender -b --factory-startup --python-exit-code 1 -P build_house.py -- house.json out\`

1. **Walls:** one bmesh quad grid per wall, split at opening edges, opening faces left out, then extruded to wall
   thickness. This avoids boolean modifiers.
2. **Roof:** split an L or T plan into rectangles and build each gable or hip from eave, pitch and overhang; join at
   the valleys. Add fascia and gutters.
3. **Openings:** frame, glazing and sill meshes instanced from the list; door panels.
4. **Site:** ground from the DEM patch (flat plane if none), paths and deck as simple slabs.
5. **Materials:** Principled BSDF; procedural brick, weatherboard and corrugated iron, or textures cut from Reuben's
   own photos. Simple glass.
6. **Light:** Sky Texture plus sun aimed for a chosen date and time using true north.
7. **Outputs:** `.blend`, `.glb`, eight renders (four elevations in orthographic, four corners), and a text report of
   model dimensions against measurements.
8. **Verify:** match a camera to each corner photo and overlay the render at 50%. Fix `house.json`, rebuild.

Renders: EEVEE needs the GPU, which is in use. Until it is free, use Cycles on the CPU at low samples.

## 6. Order of work

1. Reuben: confirms country, checks for council drawings, takes photos and measurements.
2. Block model (footprint, walls, roof) from those numbers. Review.
3. Openings. Review overlays.
4. Materials, ground, light, export.

The script and a test `house.json` for an invented house can be written before step 1 is done.

## 7. Needs Reuben's OK

- Any download: LiDAR or imagery tiles (LINZ may also need a free account, which he creates).
- Extra tools, only if wanted: `laspy` for point clouds, a GeoTIFF reader if Blender cannot load the tiles, COLMAP for
  photogrammetry (not installed). None is needed for the tape-and-photo route.
- Sending the address or house photos to any outside service, cloud models included.
