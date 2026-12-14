# Stage 3：建築 massing

日期：2026-12-13

## 做了什麼

- 155 棟 OSM building footprint 全部拉高成量體：117 棟用 OSM building:levels × 3.2 m，38 棟無樓層資料以 footprint 面積估（>900 m²→12F、>300 m²→7F、其餘 3F），逐棟記錄於 `stage3/building_manifest.json` 並標 source=osm_levels/estimate。
- 12 層以上塔樓與一般建築分開材質，屋頂獨立深色材質；先求街廓體量與天際線正確，不做立面（Stage 4）。
- Gazebo model 更新為 `guanxin_city`：visual GLB（330 KB）＋155 個建物 collision box（footprint 外接框）＋地面 collision，world 檔 `guanxin_stage3.world`，XML 驗證通過；gz 載入驗證仍待有 Gazebo 環境。
- 產出上帝視角 `stage3_god_view.png` 與西南向斜視 `stage3_oblique.png`（沿關新路往車站方向）。

## 已知落差

- OSM footprint 覆蓋不完整：新莊街西側老聚落、關東路老街許多透天沒有 footprint，圖上是空地，Stage 4/5 需補測或以街廓填充。
- 38 棟估計高度未查證，manifest 已標記，不可當實測。
- 裙樓、陽台、冠頂、騎樓未建；塔樓目前是素色量體。
- collision box 為軸對齊外接框，斜向建築碰撞範圍偏大。
