# Stage 2：路網實體（Blender → GLB → Gazebo model）

日期：2026-12-13

## 做了什麼

- Blender 4.2.9 LTS 安裝於本機 headless 執行，程序化生成腳本可重跑：OSM 中心線＋路寬資料 → Blender Python 建模 → GLB 匯出 → Gazebo model/world。
- 路網：252 段道路 ribbon（瀝青面 z=0.16 m）、主要道路兩側人行道帶（寬 2.5 m、z=0.12 m）、雙向主幹道中央黃色虛線標線。
- 底圖層：地面、14 處公園綠地、155 棟建物 footprint（平面，Stage 3 拉高）。
- 座標：ENU 公尺，原點光復×關新路口，與 Stage 1 基準圖同座標系；上帝視角 render 為 Blender 正射投影實拍，非示意圖。
- Gazebo：`models/guanxin_roads/`（model.config＋model.sdf，visual GLB 以繞 X 軸 +90° 補償 Y-up，collision 為地面 box）、`guanxin_stage2.world`。XML 已驗證；本機未裝 gz，`gz sdf -k` 與 headless 載入驗證待有 Gazebo 的環境執行。

## 產出檔案

- `stage2/guanxin_stage2.blend`（Blender 來源）
- `stage2/models/guanxin_roads/meshes/visual.glb`（215 KB，2,400 polygons）
- `stage2/models/guanxin_roads/model.config`、`model.sdf`
- `stage2/guanxin_stage2.world`
- `stage2/stage2_god_view.png`

## 已知落差（誠實清單）

- 路寬為 Stage 1 初值（光復 20 m、關新每向車道 9 m、關東 13 m、新莊街 12 m），尚未逐段疊航照校正。
- 路口未做多邊形聯集，ribbon 直接重疊；視覺可接受，標線在路口有重疊小黑點。
- 人行道是等寬帶狀，未依實際退縮、騎樓、停車彎變化；路緣石只有高差、無獨立幾何。
- 斑馬線、機車待轉區、紅黃線未做（Stage 5 街道家具批次）。
- 鐵路高架與車站未建（Stage 4 地標批次），圖上右上為關東路北段與防汛道路。
- collision 目前只有地面平面，路緣與建物碰撞在 Stage 3/6 補。

## 田野調查補充（同日完成）

完整清單見 `field_survey.md`。重點修正：全聯在關新西街 163 號不在關新路；寶雅／起家雞同寫關新路 22 號待街景確認；關新公園 1.15 公頃設施集中關新北路側；新莊車站站前人行道 4.8 m × 216 m；昌益北歐 15F、豐邑 1 極 24F 等塔樓樓層已查證者才建模，其餘不猜。
