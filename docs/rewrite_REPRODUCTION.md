# Group13｜復現實驗指南

供已備妥環境的隊友重跑 `E01–E25` 任一條件並回收紀錄。原開發環境已完成 25 輪實測，乾淨環境／接手者電腦實跑狀態：`{{實機測試狀態}}`。首次安裝與除錯詳見 `docs/Acceptance.md`。

## 環境與私有資產

- **軟體需求**：Windows、PowerShell 7（`pwsh`）、Python 3.12（`.venv`）、Docker Desktop（Linux 容器 + Compose v2）、JDK 17、Android SDK 34（含模擬器與 `adb`）。
- **必備私有資產**（不隨公開倉庫提供，來源：`{{私有資產取得位置}}`）：FEI 資料集（`resource/fei/`）、SCRFD / ArcFace ONNX 模型、Milvus 向量庫索引、Gradle Debug APK（`android/app/build/outputs/apk/debug/app-debug.apk`）。

---

## 快速重跑一輪（推薦）

確認 `Group13_quick.py` 位於專案根目錄、上一輪容器已停止且模擬器閒置，再執行：

```powershell
python Group13_quick.py --list       # 列出 E01–E25 條件
python Group13_quick.py E03 --plan   # 只預覽步驟（不驗證環境）
python Group13_quick.py E03          # 互動啟動重跑
```

### 手機端人工操作（4 步）

1. 在電腦輸入 `GO`，等工具啟動叢集並推送排程到模擬器。
2. 手機「設定」填入顯示的網址（模擬器為 `http://10.0.2.2:8011`）、節點 `P`、新的 Run ID、對應策略與能力（**來源開、協助關**），按「套用並連線」。
3. 切到「批次」→ 重新載入排程 → 確認 **1,000 筆** → 保持前景按「暖機並開始輸入」。
4. 等所有節點排空、待回與 ACK 歸零後，匯出**原檔名 ZIP**（`<run>-P-xxxxxx.zip`）到手機 `Download`，回電腦輸入 `DONE` 回收並關閉。

**完成檢查**：確認 `collected/quick/<run>/` 內已產出 `phone.zip`、`servers.zip`、`summary.json`、`report.zip`、`replay.html`（不覆蓋歷史 25 輪）。

---

## 手動備援與防呆提醒

手動操作請用 `scripts/lab.ps1`（依序 `-Action start` / `verify` / `collect -PullPhone` / `stop`，搭配對應 `-Run`、`-Mode Real`、`-Servers`、`-Policy`）。

- **限速輪先解除再回收**：`E20–E25` 回收前須先還原 `normal` 頻寬並驗證通過（快速工具會自動執行；手動操作須留意）。
- **出錯先保留容器**：回收缺檔或 App 顯示 `INVALID` 時，輸入 `Q` 保留容器與資料作診斷，先別 `stop`。
- **不要並行執行**：同一時間只跑一輪，每次重跑換新 Run ID，避免紀錄互蓋。
- **別公開敏感資料**：Token、FEI 原圖、模型、向量與原始紀錄請勿直接提交到公開 GitHub。
