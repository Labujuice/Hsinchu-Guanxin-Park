#!/bin/bash
# Spawn a vehicle into the running Guanxin world (or start the world first),
# open a GUI window, remove the vehicle when the window closes.
# Usage: run_vehicle.sh <model_y_juniper|corolla_2015|gr_yaris|m4_sherman>
set -e
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
NAME="${1:?usage: run_vehicle.sh <vehicle_name>}"
WORLD="${GZ_WORLD:-guanxin}"
export GZ_SIM_RESOURCE_PATH="${REPO_ROOT}/src/guanxin_sim/models:${REPO_ROOT}/models${GZ_SIM_RESOURCE_PATH:+:${GZ_SIM_RESOURCE_PATH}}"

# Random intersection spawn points (ENU m, from stage2 intersection audit)
SPAWNS=("0 0" "95 180" "150 285" "280 523" "-250 111" "478 -182")
read -r SX SY <<< "${SPAWNS[$RANDOM % ${#SPAWNS[@]}]}"

world_running() { gz topic -l 2>/dev/null | grep -q "/world/${WORLD}/"; }

if ! world_running; then
  echo "[vehicle] world '${WORLD}' not running, starting it first..."
  gz sim -r "${REPO_ROOT}/src/guanxin_sim/worlds/guanxin.sdf" &
  WORLD_PID=$!
  for i in $(seq 1 60); do world_running && break; sleep 1; done
fi

echo "[vehicle] spawning ${NAME} at (${SX}, ${SY})"
gz service -s "/world/${WORLD}/create" --reqtype gz.msgs.EntityFactory --reptype gz.msgs.Boolean --timeout 5000 \
  --req "sdf_filename: \"model://${NAME}\", name: \"${NAME}\", pose: {position: {x: ${SX}, y: ${SY}, z: 0.5}}"

cleanup() {
  echo "[vehicle] window closed, removing ${NAME} from world"
  gz service -s "/world/${WORLD}/remove" --reqtype gz.msgs.Entity --reptype gz.msgs.Boolean --timeout 5000 \
    --req "name: \"${NAME}\", type: MODEL" || true
}
trap cleanup EXIT

python3 "${REPO_ROOT}/scripts/vehicle_teleop.py" "${NAME}" &
TELEOP_PID=$!
gz sim -g || true
kill "${TELEOP_PID}" 2>/dev/null || true
