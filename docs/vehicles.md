# Vehicles

Blender 程序化建模（`scripts/build_vehicles_blender.py`）→ GLB → SDF（`scripts/gen_vehicle_sdf.py`）。
GLB 不進版控，首次使用先 build。

| 車款 | 長×寬×高 (m) | 軸距 | 極速 | 加速 | 最大轉向 | 最小迴轉半徑約 |
|---|---|---|---|---|---|---|
| Tesla Model Y Juniper | 4.79×1.92×1.62 | 2.89 | 200 km/h | 5.5 m/s² | 0.55 rad | 4.7 m |
| Toyota Corolla 2015 | 4.63×1.78×1.46 | 2.70 | 180 km/h | 3.2 m/s² | 0.60 rad | 3.9 m |
| Toyota GR Yaris | 4.00×1.81×1.46 | 2.56 | 230 km/h | 6.2 m/s² | 0.62 rad | 3.6 m |
| M4 Sherman | 5.89×2.62×2.74 | 履帶 | 40 km/h | 2.0 m/s² | 原地迴轉 | 0 |

迴轉半徑 = 軸距 / tan(最大轉向角)，由 AckermannSteering plugin 依各車參數計算。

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
