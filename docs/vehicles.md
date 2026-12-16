# Vehicles

Blender 程序化建模（`scripts/build_vehicles_blender.py`）→ GLB → SDF（`scripts/gen_vehicle_sdf.py`）。
Model Y Juniper 改用高精度獨立建模（`scripts/build_model_y_juniper.py`，含 Gazebo 轉換：
+Y 車頭轉 +X、車身/輪圈分件、Sub-D Level 2 後減面至車身約 81k 面、右輪視覺翻面）；
`build_vehicles_blender.py` 會跳過 Model Y 以免覆蓋。
GLB 不進版控，首次使用先 build。參數經網路規格核實（2026-12-14）：

| 車款 | 長×寬×高 (m) | 軸距 | 輪距 | 極速 | 0-100 | 最小迴轉直徑 | 最大轉向角 |
|---|---|---|---|---|---|---|---|
| Tesla Model Y Juniper LR | 4.79×1.92×1.624 | 2.89 | 1.636 | 201 km/h | 4.8 s | 12.13 m | 0.445 rad |
| Toyota Corolla 2015 (E170 1.6) | 4.62×1.775×1.465 | 2.70 | 1.535 | 190 km/h | 10.0 s | 10.8 m | 0.464 rad |
| Toyota GR Yaris | 3.995×1.805×1.455 | 2.56 | 1.536 | 230 km/h | 5.2 s | 10.6 m | 0.450 rad |
| M4 Sherman | 5.89×2.62×2.74 | 履帶 | 2.1 | 39 km/h | — | 原地迴轉 | 砲塔 360°/15 s |

最大轉向角由迴轉半徑反推：atan(軸距/迴轉半徑)。加速上限取 0-100 平均加速度。
來源：auto-data.net（Model Y Juniper / Corolla E170）、Toyota 官方規格（GR Yaris）、
Wikipedia/wardrawings（M4 Sherman）。

## 駕駛

```bash
bash run.sh                      # 先起世界（或不先起，--vehicle 會自動起）
bash run.sh --vehicle gr_yaris   # 在任意路口生成 + 開獨立視窗
```

- `--vehicle <name>`：檢查 world 是否存在，存在就在路口生成車輛並開 GUI 視窗；
  不存在就先啟動世界再生成。視窗關閉時車輛自動從 world 移除。
- 操作：W 前進、S 煞車/倒車（反向油門抵銷）、A/D 轉向、空白鍵停車、Esc 離開。
  M4 另有 Q/E 轉砲塔。
- 視角：`/model/<name>/driver_cam` 車內視角（統一內裝：儀表、方向盤、座椅、
  左右後視鏡與上方後視鏡模型）、`/model/<name>/chase_cam` 第三人稱後上視角。
- 車輛也可當裝置藝術品靜態放置：直接在 world SDF `<include>` 對應 model 即可，
  不給 cmd_vel 就不會動。
