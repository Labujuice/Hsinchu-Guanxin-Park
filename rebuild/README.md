# 關新路街區 Blender 重建（Stage 1–3）

舊 SDF 世界的原點偏離真路口約 352 m、主軸方位差 15.3°，因此改走
「真實座標（OSM）→ Blender 程序化建模 → GLB → Gazebo SDF」管線重建
光復路一段／新莊街／關東路／新莊車站圍成的街區。

- 座標系：ENU 公尺，原點光復×關新路口 24.7831766, 121.0178128
- Stage 1：真實比例基準與分批計畫（docs/stage1_rebuild_plan.md）
- Stage 2：252 段路網實體（docs/stage2_report.md）
- Stage 3：155 棟建築 massing＋collision box（docs/stage3_report.md）
- 田野調查：docs/field_survey.md

## 重現

在 `rebuild/` 目錄下執行（腳本以自身位置推算 repo 相對路徑，
clone 到任何位置都能跑）：

```bash
blender -b -P scripts/build_stage2_blender.py   # 路網 .blend + models/guanxin_roads/meshes/visual.glb
blender -b -P scripts/build_stage3_blender.py   # 建築 .blend + models/guanxin_city/meshes/visual.glb
blender -b guanxin_stage3.blend -P scripts/render_stage3.py   # 上帝視角＋斜視圖（Cycles CPU，headless 可跑；換 stage2 .blend 亦可）
```

輸入資料 `data/stage2_data.json` 已隨 repo 提交，不需先跑前處理。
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
