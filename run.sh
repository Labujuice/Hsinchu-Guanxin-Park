#!/bin/bash
set -e

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
MODELS_DIR="${REPO_ROOT}/src/guanxin_sim/models"
WORLDS_DIR="${REPO_ROOT}/src/guanxin_sim/worlds"
CITY_GLB="${MODELS_DIR}/guanxin_city/meshes/visual.glb"
ROADS_GLB="${MODELS_DIR}/guanxin_roads/meshes/visual.glb"

MODE="docker"
WORLD_FILE="guanxin.sdf"
RUN_SIM="true"
BUILD_MODEL="false"
CUSTOM_COMMAND=()

while [[ $# -gt 0 ]]; do
    case "$1" in
        --local|-l)
            MODE="local"
            shift
            ;;
        --docker|-d)
            MODE="docker"
            shift
            ;;
        --build|-b)
            BUILD_MODEL="true"
            shift
            ;;
        --roads)
            WORLD_FILE="guanxin_roads.sdf"
            shift
            ;;
        --verify)
            WORLD_FILE="guanxin_verify.sdf"
            RUN_SIM="false"
            shift
            ;;
        --paused|-p)
            RUN_SIM="false"
            shift
            ;;
        --run|-r)
            RUN_SIM="true"
            shift
            ;;
        --help|-h)
            echo "================================================================="
            echo "  新竹關新路街區模擬啟動腳本 (Hsinchu Guanxin Park Launcher)"
            echo "================================================================="
            echo "用法: $0 [選項] [自訂 Docker 指令]"
            echo ""
            echo "選項:"
            echo "  --local, -l    使用本機 gz sim 直接啟動 (不進 Docker)"
            echo "  --docker, -d   使用 Docker 容器啟動 (預設，ROS 2 Jazzy + Gazebo Harmonic)"
            echo "  --build, -b    啟動前先以本機 Blender 重新產生 GLB 模型"
            echo "  --roads        載入純路網世界 (guanxin_roads.sdf)"
            echo "  --verify       載入相機驗證世界 (guanxin_verify.sdf，預設暫停避免持續存圖)"
            echo "  --paused, -p   以暫停狀態啟動 Gazebo"
            echo "  --run, -r      啟動後立即執行模擬"
            echo "  --help, -h     顯示此說明訊息"
            echo ""
            echo "常用範例:"
            echo "  $0             在 Docker 中啟動主世界 guanxin.sdf"
            echo "  $0 --local     直接用本機 gz sim 啟動主世界 guanxin.sdf"
            echo "  $0 --build -l  用 Blender 重建最新 GLB 後以本機 gz sim 啟動"
            echo "  $0 bash        進入 Docker 容器 Bash 終端"
            echo "================================================================="
            exit 0
            ;;
        *)
            CUSTOM_COMMAND+=("$1")
            shift
            ;;
    esac
done

# 依需要執行 Blender 建置
if [ "$BUILD_MODEL" = "true" ]; then
    if ! command -v blender &> /dev/null; then
        echo "[run.sh] 找不到 blender，請先安裝 Blender 後再使用 --build。"
        exit 1
    fi
    if [ "$WORLD_FILE" = "guanxin_roads.sdf" ]; then
        echo "[run.sh] 正在以 Blender 建置純路網模型 (guanxin_roads)..."
        blender -b -P "${REPO_ROOT}/scripts/build_stage2_blender.py"
    else
        echo "[run.sh] 正在以 Blender 建置主街區模型 (guanxin_city)..."
        blender -b -P "${REPO_ROOT}/scripts/build_stage46_blender.py"
    fi
fi

# 檢查所需 GLB 是否存在 (未執行自訂指令時)
if [ ${#CUSTOM_COMMAND[@]} -eq 0 ]; then
    if [ "$WORLD_FILE" = "guanxin_roads.sdf" ] && [ ! -f "$ROADS_GLB" ]; then
        echo "[run.sh] 找不到 ${ROADS_GLB}"
        echo "[run.sh] 請先執行: blender -b -P scripts/build_stage2_blender.py (或加 --build)"
        exit 1
    elif [ "$WORLD_FILE" != "guanxin_roads.sdf" ] && [ ! -f "$CITY_GLB" ]; then
        echo "[run.sh] 找不到 ${CITY_GLB}"
        echo "[run.sh] 請先執行: blender -b -P scripts/build_stage46_blender.py (或加 --build)"
        exit 1
    fi
fi

# ==================== 本機 Gazebo 直接啟動 ====================
if [ "$MODE" = "local" ]; then
    if ! command -v gz &> /dev/null; then
        echo "[run.sh] 本機找不到 gz，請改用 Docker 模式或安裝 Gazebo Sim。"
        exit 1
    fi
    GZ_ARGS=()
    if [ "$RUN_SIM" = "true" ]; then
        GZ_ARGS+=("-r")
    fi
    GZ_ARGS+=("${WORLDS_DIR}/${WORLD_FILE}")
    echo "[run.sh] 以本機 gz sim 啟動: ${WORLD_FILE} (run=${RUN_SIM})"
    export GZ_SIM_RESOURCE_PATH="${MODELS_DIR}${GZ_SIM_RESOURCE_PATH:+:${GZ_SIM_RESOURCE_PATH}}"
    exec gz sim "${GZ_ARGS[@]}"
fi

# ==================== Docker 容器啟動 ====================
xhost +local:root > /dev/null 2>&1 || true

GPU_FLAG=""
if nvidia-smi &> /dev/null; then
    echo "[run.sh] 檢測到可用 NVIDIA GPU，啟用 GPU 加速模式 (--gpus all)"
    GPU_FLAG="--gpus all"
else
    echo "[run.sh] 未檢測到可用 NVIDIA 驅動或 GPU，啟用 Mesa / DRI CPU 渲染模式"
fi

DRI_FLAG=""
if [ -d /dev/dri ]; then
    DRI_FLAG="--device /dev/dri:/dev/dri"
fi

if [[ "$(docker images -q guanxin_sim:latest 2> /dev/null)" == "" ]]; then
    echo "[run.sh] 找不到 guanxin_sim:latest 映像檔，開始自動執行建置..."
    docker build -t guanxin_sim:latest "${REPO_ROOT}"
fi

if [ ${#CUSTOM_COMMAND[@]} -eq 0 ]; then
    COMMAND="ros2 launch guanxin_sim sim.launch.py world:=${WORLD_FILE} run:=${RUN_SIM}"
    echo "[run.sh] 啟動 Docker 模擬: ${WORLD_FILE} (run=${RUN_SIM})"
else
    COMMAND="${CUSTOM_COMMAND[*]}"
    echo "[run.sh] 執行自訂指令: $COMMAND"
fi

docker run -it --rm \
    $GPU_FLAG \
    $DRI_FLAG \
    --net=host \
    --ipc=host \
    -e DISPLAY="${DISPLAY:-:0}" \
    -v /tmp/.X11-unix:/tmp/.X11-unix:rw \
    -v "${REPO_ROOT}/src:/ros2_ws/src" \
    --name guanxin_sim_container \
    guanxin_sim:latest \
    bash -c "source /opt/ros/jazzy/setup.bash && colcon build --symlink-install > /dev/null && source /ros2_ws/install/setup.bash && $COMMAND"
