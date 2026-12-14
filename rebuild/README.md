# 關新路街區 Blender 重建（Stage 1–4.5）

舊 SDF 世界的原點偏離真路口約 352 m、主軸方位差 15.3°，因此改走
「真實座標（OSM）→ Blender 程序化建模 → GLB → Gazebo SDF」管線重建
光復路一段／新莊街／關東路／新莊車站圍成的街區。

- 座標系：ENU 公尺，原點光復×關新路口 24.7831766, 121.0178128
- Stage 1：真實比例基準與分批計畫（docs/stage1_rebuild_plan.md）
- Stage 2：252 段路網實體（docs/stage2_report.md）
- Stage 3：155 棟建築 massing＋collision box（docs/stage3_report.md）
- Stage 4+5：立面窗面、鐵路高架/車站量體、招牌雨遮、路燈/行道樹/號誌/停放車輛（docs/stage45_report.md）
- Stage 4.5 細化：田野調查驅動的公園器材、六家線道碴軌道與新莊站、EMU600，
  加上馬路自我審查修正、339 處斑馬線、20 個主要路口紅綠燈、
  全店家招牌 196 面（OSM 69＋九條路田野調查 127，歇業店不掛）（docs/stage46_report.md）
- 田野調查：docs/field_survey.md、docs/field_survey_park_rail.md、docs/field_survey_shops.md

## 重現

在 `rebuild/` 目錄下執行（腳本以自身位置推算 repo 相對路徑，
clone 到任何位置都能跑）：

```bash
blender -b -P scripts/build_stage2_blender.py   # 路網 .blend + models/guanxin_roads/meshes/visual.glb
blender -b -P scripts/build_stage3_blender.py   # 建築 .blend + models/guanxin_city/meshes/visual.glb
blender -b guanxin_stage3.blend -P scripts/render_stage3.py   # 上帝視角＋斜視圖（Cycles CPU，headless 可跑；換 stage2 .blend 亦可）
blender -b -P scripts/build_stage45_blender.py  # Stage 4+5 .blend + models/guanxin_city/meshes/visual.glb（覆寫 Stage 3 的 GLB）
blender -b guanxin_stage45.blend -P scripts/render_stage45.py  # 上帝視角＋斜視＋街景＋車站圖
blender -b -P scripts/build_stage46_blender.py  # Stage 4.5 細化 .blend + GLB（最新版，覆寫 Stage 4+5 的 GLB）
blender -b guanxin_stage46.blend -P scripts/render_stage46.py  # 公園＋店家＋車站＋上帝視角圖（可加 -- park|shops|station|god 只跑單張）
blender -b guanxin_stage46.blend -P scripts/audit_roads.py  # 道路淨空稽核：樹/路燈/號誌桿等在車道上應為 0、公園器材應全在公園內
```

輸入資料 `data/stage2_data.json`、`data/stage45_data.json` 與
`data/shops_extra.json`（全店家調查招牌）已隨 repo 提交，不需先跑前處理。
招牌文字需要 CJK 字型：腳本會嘗試載入 Noto Serif CJK Bold
（`/usr/share/fonts/opentype/noto/NotoSerifCJK-Bold.ttc`），找不到時
退回 Blender 內建字型，中文招牌會變成缺字框，請先安裝 Noto CJK 字型。
`scripts/prepare_stage2.py` 與 `scripts/make_stage1_map.py` 需要
`data/osm_raw.json`（OSM/Overpass 原始下載，未提交），只有要從
新下載的 OSM 資料重新產生 `stage2_data.json` 或重畫 Stage 1
基準圖時才需要。

.blend / .glb / render PNG 為二進位產出，未隨此 branch 上傳，
由上述腳本在本機生成（build 腳本不做 Workbench render，
headless 無 EGL 時會無聲失敗），生成位置即 model.sdf 引用的
`models/<model>/meshes/visual.glb`，不需手動搬移。Gazebo 載入時
把 `rebuild/models` 加進 `GZ_SIM_RESOURCE_PATH`，再開
`worlds/guanxin_stage2.world` 或 `worlds/guanxin_stage3.world`。
