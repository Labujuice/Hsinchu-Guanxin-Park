# 新竹關新路街區模擬環境 (Hsinchu Guanxin Park)

以 **真實地理座標（OSM ENU 公尺）→ Blender 程序化建模 → GLB → Gazebo SDF** 管線建構的新竹市東區「關新路街區」（光復路一段／新莊街／關東路／新莊車站圍成的範圍，含關新公園／日光公園）。

> [!IMPORTANT]
> **執行前必讀（Fresh Clone 無法直接跑）**
> 1. **只版控 Blender 建模腳本與資料，不提交 `.blend` / `.glb`**：為了維持 repo 體積與版控單純，所有二進位網格（`*.blend`、`src/guanxin_sim/models/*/meshes/*.glb`）皆列入 `.gitignore`。**執行 Gazebo 前請先在主機安裝 Blender 與 `fonts-noto-cjk` 並完成編譯**（`blender -b -P scripts/build_stage46_blender.py` 或 `bash run.sh --build --local`）。
> 2. **Docker 容器內不含 Blender、`scripts/`、`data/`**：`run.sh` Docker 模式只掛載 `./src:/ros2_ws/src`，無法在容器內重新編譯 GLB，請先在主機編譯好再啟動 Docker。
> 3. **專案現況**：自 `1214_officially_rebuild` 起，原先手排的舊 SDF 世界（原點偏離真實路口約 352 m、主軸方位差 15.3°）及可駕駛載具已全面移除，改以 Blender 重建管線為主力，優先把真實街區環境校準到位。舊版內容完整保留在 `main` 分支的 Git 歷史中。

---

## 🧭 座標基準與建模管線

- **座標系**：ENU（單位：公尺）
- **原點**：光復路一段 × 關新路路口（WGS84 `24.7831766, 121.0178128`）
- **核心管線**：

```mermaid
flowchart LR
    OSM["OSM / 田野調查資料<br>(data/*.json)"] --> BL["Blender 程序化建模<br>(scripts/build_stage46_blender.py)"]
    BL --> BLEND["guanxin_stage46.blend<br>(預覽 / 稽核 / Cycles 出圖)"]
    BL --> GLB["visual.glb<br>(src/guanxin_sim/models/guanxin_city/meshes/)"]
    GLB --> SDF["Gazebo 世界<br>(guanxin.sdf + model.sdf)"]
```

### 建置階段與內容
- **Stage 1**：真實比例基準與分批計畫（[stage1_rebuild_plan.md](docs/stage1_rebuild_plan.md)）
- **Stage 2**：252 段路網實體（[stage2_report.md](docs/stage2_report.md)）
- **Stage 3**：155 棟建築 massing＋collision box（[stage3_report.md](docs/stage3_report.md)）
- **Stage 4+5**：立面窗面、鐵路高架／車站量體、招牌雨遮、街景家具（[stage45_report.md](docs/stage45_report.md)）
- **Stage 4.5 細化（現行主力）**：田野調查與街景巡覽驅動建模——六家線道碴雙線軌道／新莊站／EMU600、關新公園遊具與植栽、關新路中央分隔島與停車格、斑馬線／紅綠燈／電線桿／機車排、建築外牆貼合招牌（含康是美立柱與麥當勞 M 立柱）、OSM 缺漏區透天厝 infill（173 棟，並自動同步 `<collision>` 至 `model.sdf`）、法線與道路空洞修正（[stage46_report.md](docs/stage46_report.md)）

---

## 📂 目錄結構

```text
Hsinchu-Guanxin-Park/
├── data/                           # 建模輸入資料（已隨 repo 提交）
│   ├── stage2_data.json            # 路網、建物 footprint、公園多邊形（ENU）
│   ├── stage45_data.json           # 鐵路、POI 與 Stage 4+5 補充資料
│   ├── shops_extra.json            # 九條路田野調查店家清單
│   └── building_manifest.json      # 155 棟建築高度來源清單
├── scripts/                        # Blender 建模、稽核與出圖腳本
│   ├── build_stage46_blender.py    # 現行主力：產生 guanxin_stage46.blend 與 guanxin_city/meshes/visual.glb
│   ├── build_stage45_blender.py    # Stage 4+5（歷史階段，會覆寫 guanxin_city GLB）
│   ├── build_stage3_blender.py     # Stage 3（歷史階段，會覆寫 guanxin_city GLB）
│   ├── build_stage2_blender.py     # 純路網模型（產生 guanxin_stage2.blend 與 guanxin_roads/meshes/visual.glb）
│   ├── audit_roads.py              # 道路淨空與公園器材範圍稽核
│   ├── render_stage46.py           # Cycles CPU 預覽出圖（公園/店家/車站/上帝視角）
│   ├── render_stage45.py           # Stage 4+5 Cycles 出圖
│   ├── render_stage3.py            # Stage 2/3 Cycles 出圖
│   ├── prepare_stage2.py           # 由原始 data/osm_raw.json 重新產生 stage2_data.json
│   └── make_stage1_map.py          # 由原始 data/osm_raw.json 重畫 Stage 1 基準圖
├── src/
│   └── guanxin_sim/                # ROS 2 (ament_cmake) 套件
│       ├── CMakeLists.txt
│       ├── package.xml
│       ├── launch/
│       │   └── sim.launch.py       # 啟動 Gazebo 世界（參數：world、run）
│       ├── worlds/
│       │   ├── guanxin.sdf         # 主世界（guanxin_city + ENU 原點 + 太陽光 + 完整 plugin）
│       │   ├── guanxin_roads.sdf   # 純路網檢視世界（guanxin_roads）
│       │   └── guanxin_verify.sdf  # 無頭相機驗證世界（播放時存圖到 frames_top/frames_oblique）
│       └── models/
│           ├── guanxin_city/       # 完整街區（model.sdf 含地面 + 155 棟 OSM + 173 棟 infill 碰撞箱 + visual.glb）
│           └── guanxin_roads/      # 純路網（model.sdf + visual.glb）
├── docs/                           # 重建報告、田野調查與實景參考圖
│   ├── stage*_report.md            # 各階段建置報告
│   ├── field_survey*.md            # 現場／店家／公園鐵路田野調查
│   ├── streetview_survey_*.md      # 街景巡覽紀錄
│   ├── verify_report.md            # Gazebo 載入驗證紀錄
│   ├── images/                     # 店家實景參考照片
│   └── ref_map_material/           # 衛星圖與街景參考截圖
├── Dockerfile                      # ROS 2 Jazzy + Gazebo Harmonic 容器映像
├── docker-compose.yml              # Docker Compose 啟動設定
├── entrypoint.sh                   # 容器環境變數初始化
├── run.sh                          # 啟動腳本（支援 Docker 與本機 --local）
└── README.md
```

> `.blend`、`visual.glb`、預覽 PNG 與 `data/osm_raw.json` 屬於可重現產出或原始下載，皆已列入 `.gitignore`，不隨 repo 提交。

---

## 🚀 快速開始

### 1. 前置需求
- **Blender**（已於 Blender 3.0.1 實測通過）
- **Noto CJK 字型**（招牌中文文字需要 `/usr/share/fonts/opentype/noto/NotoSerifCJK-Bold.ttc`，未安裝會退回內建字型出現缺字框）：
  ```bash
  sudo apt install fonts-noto-cjk
  ```
- **Gazebo Sim**（本機 Garden 7+，或透過 **Docker** 使用 ROS 2 Jazzy + Gazebo Harmonic 8）

### 2. 用 Blender 產生模型

在 repo 根目錄執行（腳本會自動定位 `data/` 與 `src/guanxin_sim/models/`）：

```bash
# 產生現行主力街區模型（guanxin_stage46.blend + src/guanxin_sim/models/guanxin_city/meshes/visual.glb）
blender -b -P scripts/build_stage46_blender.py
```

其他常用指令：

```bash
# 在 Blender GUI 打開預覽（右上角切到 Material Preview 才看得到材質顏色）
blender guanxin_stage46.blend

# 道路淨空與公園器材範圍稽核
blender -b guanxin_stage46.blend -P scripts/audit_roads.py

# Cycles CPU 離線預覽出圖（可指定 park | shops | station | god）
blender -b guanxin_stage46.blend -P scripts/render_stage46.py -- park shops station god

# （選用）產生純路網模型供 guanxin_roads.sdf 使用
blender -b -P scripts/build_stage2_blender.py
```

> 只有想從新的 OSM/Overpass 下載重新產生 `data/stage2_data.json` 或重畫 Stage 1 基準圖時，才需要自行準備 `data/osm_raw.json` 並執行 `prepare_stage2.py`／`make_stage1_map.py`。

### 3. 在 Gazebo 中開啟

```bash
# 方式 A：使用本機 gz sim 直接啟動
bash run.sh --local

# 方式 B：重建 GLB 後直接用本機 gz sim 啟動
bash run.sh --build --local

# 方式 C：使用 Docker 容器啟動（ROS 2 Jazzy + Gazebo Harmonic，自動偵測 NVIDIA GPU / Mesa）
bash run.sh

# 方式 D：手動指定資源路徑直接跑 gz sim
GZ_SIM_RESOURCE_PATH="$(pwd)/src/guanxin_sim/models" gz sim src/guanxin_sim/worlds/guanxin.sdf
```

其他 `run.sh` 常用參數：

| 參數 | 說明 |
| :--- | :--- |
| `--local` / `-l` | 使用本機 `gz sim`（不進 Docker） |
| `--docker` / `-d` | 使用 Docker 容器啟動（預設） |
| `--build` / `-b` | 啟動前先於主機執行 Blender 編譯對應 GLB（同時檢查 Blender 與 Noto CJK 字型） |
| `--rebuild-ws` | Docker 模式下強制重新執行 `colcon build`（預設僅在尚未安裝或缺少 GLB 連結時建置） |
| `--roads` | 載入純路網世界 `guanxin_roads.sdf` |
| `--verify` | 載入相機驗證世界 `guanxin_verify.sdf`（預設暫停避免持續寫圖） |
| `--paused` / `-p` | 以暫停狀態啟動 |
| `--run` / `-r` | 啟動後立即開始模擬 |
| `bash` | 進入 Docker 容器互動終端 |

`run.sh` 會在啟動前自動檢查目標 GLB 是否存在，以及是否舊於對應的 `scripts/build_stage*.py` 或 `data/*.json`：
- 缺少 GLB 時會直接停止並提示安裝/編譯指令（`--build`）。
- 來源檔較新時會顯示警告，建議加上 `--build` 重新編譯以確保視覺網格與 collision 一致。
- Docker 模式只掛載 `./src:/ros2_ws/src`（容器內不含 Blender、`scripts/`、`data/`），因此 `--build` 一律在主機執行。

或使用 ROS 2 launch / Docker Compose：

```bash
ros2 launch guanxin_sim sim.launch.py world:=guanxin.sdf run:=true
docker compose up
```

### 4. 驗證指令

```bash
# 檢查 SDF 語法
gz sdf -k src/guanxin_sim/models/guanxin_city/model.sdf
gz sdf -k src/guanxin_sim/models/guanxin_roads/model.sdf

# 進入 Gazebo 後快速定位重點區域（ENU 公尺，原點為光復×關新路口）
# - 店家 / 關新路街景：(82, 205) → (112, 240)
# - 關新公園：(85, 235) → (175, 330)
# - 新莊車站：(345, 455) → (432, 548)
```

> `guanxin_verify.sdf` 內建兩台開啟 `<save enabled="true">` 的相機，一旦取消暫停（`-r`）會在當前工作目錄持續輸出 `frames_top/` 與 `frames_oblique/`，日常檢視環境請使用主世界 `guanxin.sdf`。

---

## 📝 更新紀錄

### v4.0.0 - 2026-12-14
- **全面切換至 Blender 重建環境為主線**（分支 `1214_officially_rebuild`）：
  - 移除舊 SDF 世界檔（`src/guanxin_sim/worlds/guanxin.sdf`）、舊 68 個 SDF 模型（含 `model_y`）、舊 `teleop_vehicle.py`、舊 `scripts/*.py` 與舊規格書 `docs/*.md`（保留 `docs/images/` 與 `docs/ref_map_material/` 實景參考圖）。
  - 將 `rebuild/` 內容正式整合至 repo 主結構：`data/`、`docs/`、`scripts/`、`src/guanxin_sim/models/`、`src/guanxin_sim/worlds/`。
  - 更新 `scripts/build_stage*.py` 匯出路徑至 `src/guanxin_sim/models/*/meshes/visual.glb`，並修正 `build_stage46_blender.py` 將 `building_manifest.json` 寫入 `data/`。
  - 新增主世界 `src/guanxin_sim/worlds/guanxin.sdf`（真實 WGS84/ENU 原點、太陽光、完整系統外掛、無自動存圖相機）與 `guanxin_roads.sdf`，並保留 `guanxin_verify.sdf` 作為無頭驗證用。
  - 精簡 `CMakeLists.txt`、`package.xml`、`sim.launch.py`、`Dockerfile`、`docker-compose.yml`、`run.sh`（移除汽車模式切換，改提供 `--local`/`--build`/`--roads`/`--verify`/`--paused`），合併 `.gitignore` 並重寫本 `README.md`。
- 早期舊世界歷程（v1–v3）保留於 `main` 分支 Git 歷史。
