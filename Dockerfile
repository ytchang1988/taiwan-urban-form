# Urban Form 互動網頁 — 部署用容器（Render / Hugging Face Space / Railway / Fly 皆可）
FROM python:3.12-slim

WORKDIR /app

# geopandas / shapely / pyproj / pyogrio 的 wheel 已內含 GEOS/GDAL/PROJ，
# 一般不需系統套件；保留最小映像。
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# 平台會以 PORT 環境變數指定埠（Render/Railway 自動給；HF Space 用 7860）。
ENV PORT=7860
EXPOSE 7860

# 單一 process 執行（server.py 用模組全域狀態管理工作窗，不可多 worker）。
CMD ["python", "server.py"]
