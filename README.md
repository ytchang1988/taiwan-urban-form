# Taiwan Urban Form — 台灣都市型態程序化模擬工具

以**都市計畫法規驅動**的程序化都市量體 (procedural urban massing) 生成器。
輸入街廓與使用分區圖資，依台北市土地使用分區管制規定推算量體，輸出 **3D GIS (CityJSON / CityGML)**。

## 資料來源（不含在本 repo）

為避免散布大型政府開放資料，圖資**未包含在版本庫**，請自行下載後放到專案根目錄：

| 資料 | 資料夾 | 來源 |
|------|--------|------|
| 台北市細部計畫圖（街廓/使用分區，Big5、EPSG:3826） | `1150409細部計畫圖/` | 台北市政府都發局 / 地理資訊 e 點通 |
| 台北市主要計畫圖 | `1150409主要計畫圖/` | 同上 |
| 臺灣通用電子地圖（道路/水域/建物底圖） | `2+3+4_..._臺灣通用電子地圖_.../TWD97_121/臺北市/` | 內政部國土測繪中心 |

沒有這些圖資也能跑 `examples/run_synthetic.py`（合成街廓）。`data/taipei_zoning.json`（分區→建蔽/容積參數）已含在 repo。

**線上 demo 用的精簡圖資**（僅台北、僅必要圖層，約 66MB）放在 `gisdata/`，已含在 repo 供部署；
`server.py` 會優先讀 `gisdata/`，本機有完整下載資料夾時則沿用。

資料來源與授權：都市計畫圖資 © 台北市政府都市發展局；臺灣通用電子地圖 © 內政部國土測繪中心。
依《政府資料開放授權條款》第 1 版釋出，本專案僅重製必要圖層供研究/展示，著作權仍屬原機關。

## 管線 (pipeline)

| 步驟 | 都市計畫概念 | 模組 |
|------|------------|------|
| (1) 街廓線 | 計畫道路圍出的街廓 polygon | `urbanform/blocks.py` |
| (2) 對應圖資 | 使用分區 → 建蔽率 BCR / 容積率 FAR | `urbanform/zoning.py` + `data/taipei_zoning.json` |
| (3) 建築線 / 退縮 | buildable envelope = 街廓 − 退縮 | `urbanform/setback.py` |
| (4) 單元面積 + 棟距 | 可建範圍細分為建築 footprint | `urbanform/massing.py` |
| (5) 建築高度 | 樓層 = (FAR × 基地面積) / 樓地板；× 樓層高 | `urbanform/height.py` |
| 輸出 | LoD1 量體 → CityJSON | `urbanform/cityjson.py` |

## 快速開始

```bash
# 用內建合成街廓端到端跑通，輸出 output/synthetic.city.json
py examples/run_synthetic.py
```

用 [ninja / cjval](https://validator.cityjson.org/) 或 QGIS（裝 CityJSON Loader）開啟輸出檔即可看到 3D 量體。

### 真實台北圖資

```bash
py examples/run_taipei.py          # 裁一塊密集區驗證
py examples/run_taipei.py --full   # 全區
```

會同時輸出 `output/taipei_*.city.json`（GIS 用）與 `web/data/preview.json`（網頁用）。

### 網頁互動量體生成器（推薦）

啟動 Flask 後端（啟動時載入圖資、融合街廓；之後每次生成很快）：

```bash
py server.py
# 瀏覽器開 http://localhost:8000
```

操作流程：**點選街廓（可多選）→ 拉參數 → 按「生成選取街廓」或「全部生成」**。
three.js 即時渲染量體，滑鼠拖曳旋轉、滾輪縮放、指到街廓或建物看資訊。

> 注意：只能有**一個** `server.py` 在跑。若之前用 `py server.py` 起過，換 `python server.py` 會變成兩個都搶 8000、狀態不一致。重啟前先確認 8000 沒有殘留 process。

功能：
- **可移動工作窗**：左上角台北小地圖，點任一處即把工作窗移過去、重載該區
- **參數**：退縮、棟距、單元 footprint 面積、單元長寬比、**量體軸向角度**、樓層高、高度上限
- **定位**：行政區、經緯度、Google Maps 連結、主要路名標籤、指北針
- **完整量體**：勾選後只放「完整落在可建範圍內」的整塊 footprint（形狀一致、不裁切邊緣）
- **底圖**：道路／河川／公園等 context 圖層（可切換顯示）
- **圖例**：每個使用分區旁標示建蔽率／容積率
- **匯出**：一鍵「匯出目前成果為 CityJSON」下載

後端 API：`GET /api/blocks`、`GET /api/context`、`GET /api/defaults`、
`POST /api/generate`（`{block_ids, params}` → 量體）、`POST /api/export`（`{buildings, center}` → CityJSON）。
工作窗半徑由 `server.py` 的 `WINDOW_R` 設定。

## 接你的真實圖資

把 shapefile 放進 `data/`，然後參考 `examples/run_synthetic.py` 把 `synthetic_blocks()`
換成 `load_blocks("data/你的街廓.shp", zone_field="使用分區欄名")`。詳見各模組 docstring。

## 線上部署（讓別人點網址就能玩）

### GitHub Pages 靜態版（推薦，免主機、免冷啟動）

`docs/` 是**純瀏覽器版**：所有運算在前端做（three.js 顯示、ClipperLib 平面幾何、
proj4 座標轉換），圖資是預先算好的靜態 JSON（`docs/data/`，全台北約 6.4MB）。

啟用：GitHub repo → Settings → Pages → Source 選 **main 分支 `/docs` 資料夾** → Save。
幾分鐘後網址就是 `https://ytchang1988.github.io/<repo>/`，別人點開即玩，無伺服器成本。

重新產生靜態圖資（改了資料或參數時）：
```bash
py build_static.py    # 讀 gisdata/ → 輸出 docs/data/*.json
```

本機預覽靜態版：`py -m http.server 8090 -d docs` → 開 `http://localhost:8090`。

### Docker 後端版（Render / Hugging Face）

若想跑完整 Python 後端（例如要即時換更大範圍），本專案也含 `Dockerfile`，
可部署到任何會跑 Docker 的免費平台。後端用單一 process
（`server.py` 以模組全域狀態管理工作窗，**不可多 worker**）。

**Render**（連 GitHub 最快）：
1. [render.com](https://render.com) → New → Web Service → 連本 repo
2. Runtime 選 **Docker**，其餘預設（Render 會自動給 `PORT`）
3. Create → 等 build → 得到公開網址

**Hugging Face Space**（免費 16GB RAM，適合此運算量）：
1. huggingface.co → New Space → SDK 選 **Docker**
2. 把本 repo 內容 push 進 Space（含 `gisdata/`、`Dockerfile`）
3. 自動 build 後即有公開網址

> 免費方案閒置會休眠，第一位訪客需等 20–30 秒冷啟動（載入圖資、融合全市街廓）。
> 前端全用相對路徑，任何埠皆可；埠由平台的 `PORT` 環境變數提供。

## 座標系統

預設 **EPSG:3826（TWD97 / TM2 中央經線121°E）**，台灣都市計畫圖資標準投影。
