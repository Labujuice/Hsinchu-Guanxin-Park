#!/bin/bash
# Build all four vehicles in one go: high-detail Model Y Juniper,
# Corolla 2015 / GR Yaris / M4 Sherman, then regenerate every SDF.
# Usage: scripts/build_all_vehicles.sh [blender_binary]
set -e
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BLENDER="${1:-${BLENDER:-blender}}"
cd "$REPO_ROOT"
echo "[vehicles] 1/3 Model Y Juniper (high-detail)"
"$BLENDER" -b --python-exit-code 1 -P scripts/build_model_y_juniper.py
echo "[vehicles] 2/3 Corolla / GR Yaris / M4 Sherman"
"$BLENDER" -b --python-exit-code 1 -P scripts/build_vehicles_blender.py
echo "[vehicles] 3/3 regenerate SDF"
python3 scripts/gen_vehicle_sdf.py
for v in model_y_juniper corolla_2015 gr_yaris m4_sherman; do
  for f in "models/$v/model.sdf" "models/$v/model.config"; do
    [ -f "$f" ] || { echo "[vehicles] MISSING $f" >&2; exit 1; }
  done
  ls "models/$v/meshes/"*.glb >/dev/null 2>&1 || { echo "[vehicles] MISSING GLB in models/$v/meshes/" >&2; exit 1; }
done
echo "[vehicles] all four vehicles built: model_y_juniper corolla_2015 gr_yaris m4_sherman"
