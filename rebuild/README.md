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

```bash
python3 scripts/prepare_stage2.py        # OSM 原始資料 -> data/stage2_data.json
blender -b -P scripts/build_stage3_blender.py   # 生成 .blend + visual.glb
```

注意：.blend / .glb / render PNG 為二進位產出，未隨此 branch 上傳，
由上述腳本在本機生成；model.sdf 引用的 meshes/visual.glb 生成後
放到 models/guanxin_city/meshes/ 即可。腳本內路徑為產生環境的絕對
路徑，移植時請改為 repo 相對路徑。
