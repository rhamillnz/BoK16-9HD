#!/bin/sh
# Build a sheet character with Hunyuan3D-2's own paint model: body painted from the body front picture, head
# painted from the head close-up, head swapped onto the body, studio renders.
#   sh hy_build.sh <character> <height m> <body front view> <head front view> [recolour]
# "recolour" repaints pale gear on the upper body that the paint model washed out (recolour_white.py).
set -e
c=$1; h=$2; bf=$3; hf=$4
G=C:/BoK16-9HD/art/characters/$c
PY=/c/Users/user/ml/Hunyuan3D-2/.venv/Scripts/python
B="/c/Program Files/Blender Foundation/Blender 5.2/blender.exe"
T=C:/BoK16-9HD/tools
mkdir -p $G/ref/hypaint $G/ref/head_hy
[ -f $G/ref/hypaint/head_low.glb ] || $PY $T/refs/hy_paint.py $G/ref/mesh/head_mv.glb $G/ref/views/$hf.png $G/ref/views/${hf}_mask.png $G/ref/hypaint/head_low.glb --faces 120000 --low
[ -f $G/ref/hypaint/body_hi.glb ] || $PY $T/refs/hy_paint.py $G/ref/mesh/body_mv.glb $G/ref/views/$bf.png $G/ref/views/${bf}_mask.png $G/ref/hypaint/body_hi.glb --faces 150000
"$B" --background --python $T/blender/glb_to_blend.py -- $G/ref/hypaint/head_low.glb $G/ref/head_hy/body_painted.blend --min-part 0.1
body=$G/ref/hypaint/body_hi.glb
if [ "$5" = recolour ]; then $PY $T/refs/recolour_white.py $body $G/ref/hypaint/body_fix.glb --color 0.22,0.18,0.15; body=$G/ref/hypaint/body_fix.glb; fi
"$B" --background --python $T/blender/glb_to_blend.py -- $body $G/ref/hypaint/body_hi.blend --min-part 0.02
"$B" --background --python $T/blender/merge_head.py -- $G/ref/hypaint/body_hi.blend $G/ref/head $G/ref/hypaint/merged.blend --head-tex head_hy --no-backfill --neck 0.10 --body-neck 0.06
"$B" --background --python $T/blender/render_sheet3d.py -- $G/ref/hypaint/merged.blend $G/renders/hypaint_v2 $c $h --emit 0.4
echo "BUILT $c"
