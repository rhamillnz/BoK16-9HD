#!/bin/sh
# High-poly GLB -> light game GLB (adapted from the tripo-to-game Claude Code skill, scripts h_*.py, for Windows/OPTIX).
#   sh run.sh NAME SRC.glb AXIS SIZE TRIS RES MAPS CAGE
#   AXIS SIZE: the axis whose real size you know (z height in Blender axes) and that size in metres
#   TRIS: game-mesh triangles; RES: bake resolution; MAPS: game map size; CAGE: bake cage in metres (~1-2 % of SIZE)
#   Result: $WORK/NAME/NAME.glb (+ NAME.blend, tex/). One bake at a time: two on one GPU lose maps.
set -e
S=$(cd "$(dirname "$0")" && pwd)
BL="${BLENDER:-/c/Program Files/Blender Foundation/Blender 5.2/blender.exe}"
PY=${BAKE_PY:-/c/Users/user/ml/Hunyuan3D-2/.venv/Scripts/python}
WK=${BAKE_WORK:-C:/BoK16-9HD/art/characters/_bake}
[ $# -eq 8 ] || { sed -n 2,6p "$0"; exit 1; }
N=$1; D=$WK/$N; B=$D/$N; G=${N}_game
mkdir -p "$D/tex"
[ -f "$D/src.glb" ] || cp "$2" "$D/src.glb"
"$BL" -b -P "$S/h_prep.py" -- "$D/src.glb" "$B.blend" "$5" "$3" "$4" 2>&1 | grep -E "scale|welded|lp tris|Error" || true
"$PY" "$S/h_uv.py" "$B"
"$BL" -b -P "$S/h_game.py" -- "$B" "$G" 2>&1 | grep -E "verts|Error" || true
rm -f "$D"/tex/m_*.png "$D/tex/g_emit.png"
"$BL" -b -P "$S/h_bake.py" -- "$B" "$6" "$G" "$8" 2>&1 | grep -E "baked|Error" || true
for m in base normal rough metal ao; do [ -f "$D/tex/m_$m.png" ] || { echo "BAKE LOST m_$m.png: rerun $N alone"; exit 2; }; done
"$PY" "$S/h_maps.py" "$D/tex/" "$7"
"$BL" -b "$B.blend" -P "$S/h_export.py" -- "$D/$N.glb" "$G" "$N" 2>&1 | grep -E "FINISHED|Error" || true
ls -la "$D/$N.glb"
