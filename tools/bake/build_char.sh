#!/bin/sh
# Party character from an empty-handed A-pose sheet (front, right profile, back), following the tripo-to-game skill's
# rules but with local tools: Hunyuan3D-2mv shape -> Hi3D v1.0 refine -> Hunyuan paint -> bake to a game GLB -> renders.
#   sh build_char.sh <character> <height m> [hi3d resolution 512|1024|0 to skip]
set -e
c=$1; h=$2; res=${3:-1024}
G=C:/BoK16-9HD/art/characters/$c; V=$G/ref/views; M=$G/ref/mesh; P=$G/ref/hypaint
PY=/c/Users/user/ml/Hunyuan3D-2/.venv/Scripts/python
DOCKER="/c/Program Files/Docker/Docker/resources/bin/docker.exe"
B="/c/Program Files/Blender Foundation/Blender 5.2/blender.exe"
T=C:/BoK16-9HD/tools
mkdir -p $M $P
[ -f $V/tg_front.png ] || $PY $T/refs/split_sheet.py $V/tg_sheet.png $V tg --names front,right,back
# SIDE=0 leaves the profile out (when its arms don't match the front's A-pose).
if [ "${SIDE:-1}" = 0 ]; then views="--front $V/tg_front.png --back $V/tg_back.png"
else views="--front $V/tg_front.png --right $V/tg_right.png --back $V/tg_back.png --mirror-right-to-left"; fi
[ -f $M/tg_mv.glb ] || $PY $T/refs/hunyuan_mv.py $M/tg_mv.glb $views
shape=$M/tg_mv.glb
if [ "$res" != 0 ]; then
  if [ ! -f $M/tg_hi3d.glb ]; then
    HW=C:/Users/user/ml/hi3d_work; cp $V/tg_front.png $HW/${c}_tg_front.png; cp $M/tg_mv.glb $HW/${c}_tg_mv.glb
    MSYS_NO_PATHCONV=1 "$DOCKER" run --rm --gpus all -v C:/Users/user/ml/Hi3Dv1.0:/opt/sparc3d       -v C:/Users/user/ml/hi3d_models:/models -v $HW:/work hi3d-blackwell       python demo/refine_mesh.py --model /models/Hi3Dv1.0 --image /work/${c}_tg_front.png       --coarse-mesh /work/${c}_tg_mv.glb --output /work/${c}_tg_hi3d.glb --resolution $res
    cp $HW/${c}_tg_hi3d.glb $M/tg_hi3d.glb
  fi
  shape=$M/tg_hi3d.glb
fi
[ -f $P/tg_paint.glb ] || $PY $T/refs/hy_paint.py $shape $V/tg_front.png $V/tg_front_mask.png $P/tg_paint.glb --faces 200000
rm -rf C:/BoK16-9HD/art/characters/_bake/${c}_tg
sh $T/bake/run.sh ${c}_tg $P/tg_paint.glb z $h 30000 4096 2048 0.03
W=C:/BoK16-9HD/art/characters/_bake/${c}_tg
"$B" -b -P $T/blender/glb_to_blend.py -- $W/${c}_tg.glb $W/view.blend --min-part 0.001 >/dev/null 2>&1
"$B" -b -P $T/blender/render_sheet3d.py -- $W/view.blend $G/renders/tg_v1 $c $h >/dev/null 2>&1
echo "BUILT $c -> $G/renders/tg_v1"
