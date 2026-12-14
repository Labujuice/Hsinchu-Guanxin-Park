# Gazebo 載入驗證（2026-12-13）

環境：conda-forge gz-harmonic（Gazebo Sim 8.16.0），Xvfb + Mesa 軟體渲染。

已驗證：
- `gz sdf -k models/guanxin_city/model.sdf` → Valid.
- `gz sim -s -r --iterations 8000 guanxin_verify.world` → exit 0，world 載入、physics 初始化、guanxin_city model 解析成功、兩台 camera sensor 建立並 advertise image topic，無 mesh/texture 載入錯誤。

未達成：截圖。此 VM 無 GPU，Mesa 軟體 GL 下 camera save 不產出 frame（官方 boundingbox_camera 範例同樣不產出），GUI 視窗存在但畫面全黑，gz-transport 跨程序 discovery 亦不通（gz topic -l 為空）。截圖需在有 GPU 或正常 GL 的機器上執行 verify world 取得。
