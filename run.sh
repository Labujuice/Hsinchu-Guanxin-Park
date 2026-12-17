#!/bin/bash
set -e

# 為維持 repo 體積與版控單純，本專案只版控 Blender 建模腳本與輸入資料（scripts/、data/），
# 不提交 *.blend / *.glb；執行 Gazebo 前請先於主機完成編譯（加 --build 或自行執行 blender）。

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
MODELS_DIR="${REPO_ROOT}/src/guanxin_sim/models"
WORLDS_DIR="${REPO_ROOT}/src/guanxin_sim/worlds"
CITY_GLB="${MODELS_DIR}/guanxin_city/meshes/visual.glb"
ROADS_GLB="${MODELS_DIR}/guanxin_roads/meshes/visual.glb"
CJK_FONT="/usr/share/fonts/opentype/noto/NotoSerifCJK-Bold.ttc"

MODE="docker"
WORLD_FILE="guanxin.sdf"
RUN_SIM="true"
BUILD_MODEL="false"
REBUILD_WS="false"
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
        --rebuild-ws)
            REBUILD_WS="true"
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
        --vehicle)
            VEHICLE_NAME="${2:?usage: $0 --vehicle <model_y_juniper|corolla_2015|gr_yaris|m4_sherman>}"
            exec "${REPO_ROOT}/scripts/run_vehicle.sh" "${VEHICLE_NAME}"
            ;;
        --build-vehicles)
            exec "${REPO_ROOT}/scripts/build_all_vehicles.sh" "${BLENDER:-blender}"
            ;;
        --dogs)
            shift
            exec "${REPO_ROOT}/scripts/run_dogs_in_park.sh" "$@"
            ;;
        --help|-h)
            echo "================================================================="
            echo "  新竹關新路街區模擬啟動腳本 (Hsinchu Guanxin Park Launcher)"
            echo "================================================================="
            echo "注意：為維持 repo 體積與版控單純，*.glb 不進版控（只控 Blender 腳本/資料）。"
            echo "      首次 clone 或更新 scripts/、data/ 後，請先加 --build 在主機編譯 GLB。"
            echo "      Docker 容器內僅掛載 src/ 且無 Blender，無法於容器內重編 GLB。"
            echo ""
            echo "用法: $0 [選項] [自訂 Docker 指令]"
            echo ""
            echo "選項:"
            echo "  --local, -l    使用本機 gz sim 直接啟動 (不進 Docker)"
            echo "  --docker, -d   使用 Docker 容器啟動 (預設，ROS 2 Jazzy + Gazebo Harmonic)"
            echo "  --build, -b    啟動前先以本機 Blender 編譯產生 GLB (並同步 infill collision)"
            echo "  --rebuild-ws   Docker 模式下強制重新執行 colcon build"
            echo "  --roads        載入純路網世界 (guanxin_roads.sdf)"
            echo "  --verify       載入相機驗證世界 (guanxin_verify.sdf，預設暫停避免持續存圖)"
            echo "  --paused, -p   以暫停狀態啟動 Gazebo"
            echo "  --run, -r      啟動後立即執行模擬"
            echo "  --vehicle <name>  在關新路世界 spawn 車輛駕駛 (model_y_juniper|corolla_2015|gr_yaris|m4_sherman)"
            echo "  --build-vehicles  一次建四台車 GLB + SDF (Model Y 高精度版 + 其餘三台)"
            echo "  --dogs [opts]     在關新公園同時啟動雙狗 (Dog A quad-sdk + Dog B standalone)；支援 --gui/--verify/--rebuild"
            echo "  --help, -h     顯示此說明訊息"
            echo ""
            echo "常用範例:"
            echo "  $0 --build -l  首次使用：先編譯 GLB 再以本機 gz sim 啟動"
            echo "  $0 --local     已有最新 GLB：直接用本機 gz sim 啟動"
            echo "  $0 --build     先在主機編譯 GLB，再進 Docker 啟動"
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

check_blender_env() {
    if ! command -v blender &> /dev/null; then
        echo "[run.sh] 錯誤：找不到 blender，無法編譯 GLB。"
        echo "[run.sh] 請先安裝 Blender（例如: sudo apt install blender）後再執行。"
        return 1
    fi
    if [ ! -f "$CJK_FONT" ]; then
        echo "[run.sh] 警告：找不到中文字型 ${CJK_FONT}，招牌中文會變缺字框。"
        echo "[run.sh] 建議先安裝：sudo apt install fonts-noto-cjk"
    fi
    return 0
}

# 決定目標 GLB 與其來源檔案
if [ "$WORLD_FILE" = "guanxin_roads.sdf" ]; then
    TARGET_GLB="$ROADS_GLB"
    BUILD_SCRIPT="${REPO_ROOT}/scripts/build_stage2_blender.py"
    BUILD_LABEL="純路網模型 (guanxin_roads)"
    SOURCE_FILES=(
        "${BUILD_SCRIPT}"
        "${REPO_ROOT}/data/stage2_data.json"
    )
else
    TARGET_GLB="$CITY_GLB"
    BUILD_SCRIPT="${REPO_ROOT}/scripts/build_stage46_blender.py"
    BUILD_LABEL="主街區模型 (guanxin_city)"
    SOURCE_FILES=(
        "${BUILD_SCRIPT}"
        "${REPO_ROOT}/data/stage2_data.json"
        "${REPO_ROOT}/data/stage45_data.json"
        "${REPO_ROOT}/data/shops_extra.json"
    )
fi

# 依需要執行 Blender 建置（必須在主機進行，容器內不含 Blender/scripts/data）
if [ "$BUILD_MODEL" = "true" ]; then
    check_blender_env || exit 1
    echo "[run.sh] 正在以 Blender 編譯 ${BUILD_LABEL}..."
    blender -b -P "${BUILD_SCRIPT}"
fi

# 檢查所需 GLB 是否存在與是否過期 (未執行自訂指令時)
if [ ${#CUSTOM_COMMAND[@]} -eq 0 ]; then
    if [ ! -f "$TARGET_GLB" ]; then
        echo "================================================================="
        echo "[run.sh] 找不到 ${TARGET_GLB}"
        echo "[run.sh] 為維持 repo 體積與版控單純，本專案只版控 Blender 腳本與資料，"
        echo "[run.sh] GLB 不進 repo，執行 Gazebo 前必須先在主機完成編譯："
        echo ""
        echo "    bash run.sh --build$([ "$MODE" = "local" ] && echo " --local")$([ "$WORLD_FILE" = "guanxin_roads.sdf" ] && echo " --roads")"
        echo "  或："
        echo "    blender -b -P scripts/$(basename "$BUILD_SCRIPT")"
        echo "================================================================="
        check_blender_env || true
        exit 1
    fi

    STALE_SOURCES=()
    for src in "${SOURCE_FILES[@]}"; do
        if [ -f "$src" ] && [ "$src" -nt "$TARGET_GLB" ]; then
            STALE_SOURCES+=("$(basename "$src")")
        fi
    done
    if [ ${#STALE_SOURCES[@]} -gt 0 ]; then
        echo "[run.sh] 警告：${TARGET_GLB} 舊於以下來源檔：${STALE_SOURCES[*]}"
        echo "[run.sh] 建議加上 --build 重新編譯，以確保視覺網格與 collision 一致。"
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

GLB_REL="guanxin_city/meshes/visual.glb"
if [ "$WORLD_FILE" = "guanxin_roads.sdf" ]; then
    GLB_REL="guanxin_roads/meshes/visual.glb"
fi

if [ ${#CUSTOM_COMMAND[@]} -eq 0 ]; then
    COMMAND="ros2 launch guanxin_sim sim.launch.py world:=${WORLD_FILE} run:=${RUN_SIM}"
    echo "[run.sh] 啟動 Docker 模擬: ${WORLD_FILE} (run=${RUN_SIM})；註：容器內僅掛載 src/，重編 GLB 請在主機執行 --build"
else
    COMMAND="${CUSTOM_COMMAND[*]}"
    echo "[run.sh] 執行自訂指令: $COMMAND"
fi

BUILD_STEP=""
if [ "$REBUILD_WS" = "true" ]; then
    BUILD_STEP="colcon build --symlink-install > /dev/null && "
else
    BUILD_STEP="if [ ! -d /ros2_ws/install/guanxin_sim ] || [ ! -e /ros2_ws/install/guanxin_sim/share/guanxin_sim/models/${GLB_REL} ]; then colcon build --symlink-install > /dev/null; fi && "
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
    bash -c "source /opt/ros/jazzy/setup.bash && ${BUILD_STEP}source /ros2_ws/install/setup.bash && $COMMAND"
