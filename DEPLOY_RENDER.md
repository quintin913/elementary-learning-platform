# 國小期末衝刺平台雲端部署說明

這個資料夾是可部署到 Render 的雲端版。

## 內容

- `app.py`：Flask API + 靜態網頁伺服器
- `static/index.html`：平台前端
- `seed_questions.json`：目前 SQLite 題庫匯出的初始資料
- `requirements.txt`：Python 套件
- `render.yaml`：Render Blueprint，會建立 Web Service + PostgreSQL

## 部署步驟

1. 建立一個 GitHub repo。
2. 把 `cloud_app` 資料夾內容放到 repo 根目錄。
3. 到 Render Dashboard 選 `New` -> `Blueprint`。
4. 連到該 GitHub repo。
5. Render 會讀取 `render.yaml`，自動建立：
   - Python Web Service
   - PostgreSQL Database
   - `DATABASE_URL`
   - `ADMIN_PASSWORD`
6. 部署完成後，Render 會給你一個 HTTPS 網址。
7. iPad 用 Safari 開該 HTTPS 網址，再加入主畫面。

## 注意

- 第一次啟動會把 `seed_questions.json` 匯入 PostgreSQL，題庫約 14,406 題。
- 如果使用 Render free plan，服務閒置後可能會休眠，第一次打開會慢一些。
- 題庫管理與家長頁仍有登入欄阻擋孩子誤操作。
- 若要正式長期使用，建議之後把家長登入改成真正帳號登入。
