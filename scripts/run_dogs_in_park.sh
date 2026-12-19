#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
IMAGE_NAME="${DOGS_DOCKER_IMAGE:-go2-quadruped-control:latest}"
BUILD_VOL="${DOGS_BUILD_VOL:-guanxin_dogs_build}"
INSTALL_VOL="${DOGS_INSTALL_VOL:-guanxin_dogs_install}"
LOG_VOL="${DOGS_LOG_VOL:-guanxin_dogs_log}"
CONTAINER_NAME="${DOGS_CONTAINER_NAME:-guanxin_dogs_sim}"

GUI="false"
MODE="run"
REBUILD="false"
CLEAN_VOLS="false"
TELEOP_TERMINAL="false"
TIMEOUT_SEC="180"

while [[ $# -gt 0 ]]; do
    case "$1" in
        --gui)
            GUI="true"
            shift
            ;;
        --verify)
            MODE="verify"
            shift
            ;;
        --build-only)
            MODE="build"
            shift
            ;;
        --shell)
            MODE="shell"
            shift
            ;;
        --teleop)
            MODE="teleop"
            shift
            ;;
        --terminal)
            TELEOP_TERMINAL="true"
            shift
            ;;
        --rebuild)
            REBUILD="true"
            shift
            ;;
        --clean-volumes)
            CLEAN_VOLS="true"
            shift
            ;;
        --timeout)
            TIMEOUT_SEC="$2"
            shift 2
            ;;
        -h|--help)
            echo "Usage: $0 [--gui] [--verify] [--teleop] [--build-only] [--rebuild] [--shell] [--clean-volumes] [--timeout SEC]"
            echo "  Runs Dog A (quad-sdk Unitree Go2, robot_1) and Dog B (standalone Go2, go2_standalone)"
            echo "  simultaneously inside Guanxin Park using ${IMAGE_NAME} without modifying external/dog_for_gazebo."
            echo "  Use --teleop in a second terminal while the sim container is running to drive both dogs."
            exit 0
            ;;
        *)
            echo "Unknown option: $1" >&2
            exit 1
            ;;
    esac
done

if [[ "$MODE" == "teleop" ]]; then
    if ! docker ps --format '{{.Names}}' | grep -qx "$CONTAINER_NAME"; then
        echo "[run_dogs_in_park] Error: container '$CONTAINER_NAME' is not running. Start with './scripts/run_dogs_in_park.sh --gui' first." >&2
        exit 1
    fi
    TELEOP_FLAG=""
    if [[ "$TELEOP_TERMINAL" == "true" ]]; then
        TELEOP_FLAG="--terminal"
    else
        xhost +local:root >/dev/null 2>&1 || true
    fi
    exec docker exec -it \
        --env "DISPLAY=${DISPLAY:-:0}" \
        --env "QT_X11_NO_MITSHM=1" \
        --env "ROS_LOCALHOST_ONLY=1" \
        "$CONTAINER_NAME" \
        bash -c "source /opt/ros/jazzy/setup.bash && source /dog_ws/install/setup.bash && exec python3 /dog_ws/scripts/teleop_both_dogs.py ${TELEOP_FLAG}"
fi

if [[ "$CLEAN_VOLS" == "true" ]]; then
    docker volume rm -f "$BUILD_VOL" "$INSTALL_VOL" "$LOG_VOL" >/dev/null 2>&1 || true
    echo "[run_dogs_in_park] Removed Docker volumes: $BUILD_VOL $INSTALL_VOL $LOG_VOL"
    if [[ "$MODE" == "run" && "$REBUILD" == "false" ]]; then
        exit 0
    fi
fi

if ! docker image inspect "$IMAGE_NAME" >/dev/null 2>&1; then
    echo "[run_dogs_in_park] Error: Docker image '$IMAGE_NAME' not found locally." >&2
    exit 1
fi

if [[ ! -f "${REPO_ROOT}/external/dog_for_gazebo/src/go2_sim/scripts/gait_controller.py" ]]; then
    echo "[run_dogs_in_park] Error: external/dog_for_gazebo submodule not initialized." >&2
    exit 1
fi

DISPLAY_ARGS=()
if [[ "$GUI" == "true" ]]; then
    xhost +local:root >/dev/null 2>&1 || true
    DISPLAY_ARGS=(-e "DISPLAY=${DISPLAY:-:0}" -v /tmp/.X11-unix:/tmp/.X11-unix:rw)
    if [[ -d /dev/dri ]]; then
        DISPLAY_ARGS+=(--device /dev/dri:/dev/dri)
    fi
fi

ENV_SETUP='
set -eo pipefail
source /opt/ros/jazzy/setup.bash
if [ ! -f /dog_ws/install/RBDL/lib/cmake/RBDL/RBDLConfig.cmake ] && [ ! -f /dog_ws/install/RBDL/share/rbdl/RBDLConfig.cmake ] && [ ! -f /dog_ws/install/RBDL/lib/cmake/rbdl/RBDLConfig.cmake ] || [ "'"$REBUILD"'" = "true" ]; then
    echo "[dog_ws] Building RBDL (with URDFREADER) into /dog_ws/install/RBDL..."
    cmake -S /dog_ws/src/dog_for_gazebo/quad-sdk/external/rbdl-orb \
          -B /dog_ws/build/RBDL \
          -DCMAKE_POLICY_VERSION_MINIMUM=3.5 \
          -DCMAKE_BUILD_TYPE=Release \
          -DRBDL_BUILD_ADDON_URDFREADER=ON \
          -DCMAKE_INSTALL_PREFIX=/dog_ws/install/RBDL
    cmake --build /dog_ws/build/RBDL -j4
    cmake --install /dog_ws/build/RBDL
fi
export CMAKE_PREFIX_PATH="/dog_ws/install/RBDL:${CMAKE_PREFIX_PATH:-}"
export RBDL_DIR="$(dirname "$(find /dog_ws/install/RBDL -name RBDLConfig.cmake | head -n 1)")"
if [ ! -f /dog_ws/install/setup.bash ] || [ ! -d /dog_ws/install/local_planner ] || [ ! -d /dog_ws/install/gazebo_plugins ] || [ "'"$REBUILD"'" = "true" ]; then
    echo "[dog_ws] Building minimal packages into persistent Docker volumes..."
    colcon --log-base /dog_ws/log build \
        --base-paths /dog_ws/src/guanxin_sim /dog_ws/src/dog_for_gazebo \
        --build-base /dog_ws/build \
        --install-base /dog_ws/install \
        --symlink-install \
        --parallel-workers 4 \
        --cmake-args -DCMAKE_BUILD_TYPE=Release "-DRBDL_DIR=${RBDL_DIR}" \
        --packages-up-to \
            guanxin_sim \
            go2_sim \
            local_planner \
            robot_driver \
            body_force_estimator \
            gazebo_plugins \
            go2_description \
            sensor_description \
            quad_utils
elif [ ! -f /dog_ws/install/guanxin_sim/share/guanxin_sim/models/guanxin_city/meshes/park_hills.stl ] || [ ! -f /dog_ws/install/guanxin_sim/share/guanxin_sim/scripts/park_hills.py ] || [ ! -f /dog_ws/install/guanxin_sim/share/guanxin_sim/scripts/dog_a_plan_bridge.py ]; then
    echo "[dog_ws] Refreshing guanxin_sim symlinks..."
    colcon --log-base /dog_ws/log build \
        --base-paths /dog_ws/src/guanxin_sim \
        --build-base /dog_ws/build \
        --install-base /dog_ws/install \
        --symlink-install \
        --packages-select guanxin_sim
fi
source /dog_ws/install/setup.bash
export DOG_FOR_GAZEBO_SRC=/dog_ws/src/dog_for_gazebo
export GZ_SIM_SYSTEM_PLUGIN_PATH="${GZ_SIM_SYSTEM_PLUGIN_PATH:-/opt/ros/jazzy/lib}:/dog_ws/install/gazebo_plugins/lib"
export LD_LIBRARY_PATH="${LD_LIBRARY_PATH:-/usr/local/lib}:/dog_ws/install/gazebo_plugins/lib:/dog_ws/install/quad_utils/lib:/dog_ws/install/robot_driver/lib:/dog_ws/install/nmpc_controller/lib:/dog_ws/install/RBDL/lib:/dog_ws/install/unitree_sdk2/lib"
export GZ_SIM_RESOURCE_PATH="/dog_ws/install/guanxin_sim/share/guanxin_sim/models:/dog_ws/install/go2_description/share/go2_description/models:/dog_ws/install/sensor_description/share/sensor_description/models:${GZ_SIM_RESOURCE_PATH:-/opt/ros/jazzy/share}"
'

if [[ "$MODE" == "build" ]]; then
    INNER_CMD="${ENV_SETUP}
echo '[run_dogs_in_park] Build complete.'
du -sh /dog_ws/build /dog_ws/install /dog_ws/log"
elif [[ "$MODE" == "shell" ]]; then
    INNER_CMD="${ENV_SETUP}
exec bash"
elif [[ "$MODE" == "verify" ]]; then
    INNER_CMD="${ENV_SETUP}
mkdir -p /dog_ws/log
SIM_LOG=/dog_ws/log/dogs_in_park_sim.log
ros2 launch guanxin_sim dogs_in_park.launch.py gui:=${GUI} run:=true > \"\$SIM_LOG\" 2>&1 &
SIM_PID=\$!
cleanup() {
    kill -TERM \$SIM_PID 2>/dev/null || true
    wait \$SIM_PID 2>/dev/null || true
    pkill -TERM -f '[g]z sim' 2>/dev/null || true
    pkill -TERM -f '[d]og_b_runner' 2>/dev/null || true
    echo \"[run_dogs_in_park] cleanup done (returning \$RC)\"
}
trap cleanup EXIT INT TERM
set +e
python3 /dog_ws/scripts/verify_dogs_in_park.py --timeout ${TIMEOUT_SEC} --sim-log \"\$SIM_LOG\"
RC=\$?
echo \"[run_dogs_in_park] verify exit code: \$RC\"
echo '=== Sim log tail (last 40 lines) ==='
tail -n 40 \"\$SIM_LOG\" || true
echo '=== Sim log error scan ==='
grep -iE 'fatal|segmentation|exception|traceback|nan|failed to load' \"\$SIM_LOG\" | head -n 30 || echo '(none)'
exit \$RC"
else
    INNER_CMD="${ENV_SETUP}
exec ros2 launch guanxin_sim dogs_in_park.launch.py gui:=${GUI} run:=true"
fi

TTY_FLAGS=()
if [[ "$MODE" == "shell" ]] || { [[ "$MODE" == "run" ]] && [[ -t 0 ]]; }; then
    TTY_FLAGS=(-it)
fi

exec docker run --rm "${TTY_FLAGS[@]}" \
    --name "$CONTAINER_NAME" \
    --network host \
    --ipc host \
    --env "QT_X11_NO_MITSHM=1" \
    --env "RMW_IMPLEMENTATION=${RMW_IMPLEMENTATION:-rmw_fastrtps_cpp}" \
    --env "ROS_LOCALHOST_ONLY=1" \
    "${DISPLAY_ARGS[@]}" \
    -v "${REPO_ROOT}/src/guanxin_sim:/dog_ws/src/guanxin_sim:ro" \
    -v "${REPO_ROOT}/external/dog_for_gazebo/src:/dog_ws/src/dog_for_gazebo:ro" \
    -v "${REPO_ROOT}/scripts:/dog_ws/scripts:ro" \
    -v "${BUILD_VOL}:/dog_ws/build" \
    -v "${INSTALL_VOL}:/dog_ws/install" \
    -v "${LOG_VOL}:/dog_ws/log" \
    -w /dog_ws \
    "$IMAGE_NAME" \
    bash -c "$INNER_CMD"
