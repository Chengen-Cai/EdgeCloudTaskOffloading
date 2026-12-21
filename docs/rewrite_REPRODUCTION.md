# Group13｜復現實驗指南（精煉檢查表）

供已備妥實驗環境的隊友重跑 `E01–E25` 任一條件並回收紀錄。本檔只列必要流程與防呆提醒；首次安裝 Android Studio、編譯 APK 與詳細除錯步驟請查既有 `docs/Acceptance.md`。

## 驗證狀態

| 層級 | 目前狀態 |
|---|---|
| 程式碼與條件定義核對 | 已核對（`Group13_quick.py`、`scripts/lab.ps1`、`docs/Acceptance.md`） |
| 原開發環境驗證 | 已完成 25 輪正式實驗，快速工具已通過歷史資料分析與模擬流程測試 |
| 乾淨環境／接手者電腦實跑 | **待實測** |

---

## 必備環境與私有資產

**軟體環境**：Windows、PowerShell 7（`pwsh`）、Python 3.12（含專案 `.venv`）、Docker Desktop（Linux 容器 + Compose v2）、JDK 17、Android SDK 34（含模擬器與 `adb`）。

**不可隨公開 GitHub 提供的私有資產**（缺件來源：`{{私有資產取得位置}}`）：

| 資產 | 用途 / 位置 |
|---|---|
| FEI 人臉資料集 | `resource/fei/`，批次測試圖片輸入 |
| SCRFD / ArcFace ONNX 模型 | 手機與伺服器 S1 / S2 推論使用 |
| Milvus 向量庫索引 | 各伺服器執行 S3 比對使用 |
| Gradle Debug APK | `android/app/build/outputs/apk/debug/app-debug.apk` |

---

## 快速重跑一輪（推薦）

確認 `Group13_quick.py` 位於專案根目錄、上一輪容器已停止且模擬器閒置，再執行：

```powershell
python Group13_quick.py --list       # 列出 E01–E25 條件
python Group13_quick.py E03 --plan   # 只預覽步驟（不驗證環境）
python Group13_quick.py E03          # 互動啟動重跑
```

### 手機端人工操作（4 步）

1. 在電腦終端機輸入 `GO`，等工具啟動叢集並推送排程到模擬器。
2. 手機「設定」填入工具顯示的資訊：網址 `http://10.0.2.2:8011`、節點 `P`、新的 Run ID、對應策略與能力（**來源開、協助關**），按「套用並連線」。
3. 切到「批次」→ 重新載入排程 → 確認 **1,000 筆** → 保持畫面在前景，按「暖機並開始輸入」。
4. 等所有節點排空、待回與 ACK 歸零後，匯出**原檔名 ZIP**（`<run>-P-xxxxxx.zip`）到手機 `Download`，回電腦輸入 `DONE` 回收並關閉。

### 完成判斷

確認 `collected/quick/<run>/` 內已產出以下檔案（不會覆蓋歷史 25 輪資料）：

- `phone.zip`、`servers.zip`（原始紀錄，確認無缺節點）
- `summary.json`、`report.zip`（統計摘要與報表）
- `replay.html`（該輪離線重播頁）

---

## 手動備援與防呆提醒

若需手動操作叢集，可透過 `scripts/lab.ps1`（參數依實際條件填入 `-Run`、`-Mode Real`、`-Servers`、`-Policy`）：

```powershell
.\scripts\lab.ps1 -Action start   ...
.\scripts\lab.ps1 -Action verify  ...
.\scripts\lab.ps1 -Action collect -PullPhone ...
.\scripts\lab.ps1 -Action stop    ...
```

- **限速輪先解除再回收**：`E20–E25` 回收前必須先還原 `normal` 頻寬並驗證通過（`Group13_quick.py` 會自動執行；手動操作須留意）。
- **出錯先保留容器**：若回收缺檔或 App 顯示 `INVALID`，在提示處輸入 `Q` 保留容器與資料作診斷，先不要執行 `stop`。
- **不要並行執行**：同一時間只跑一輪，每次重跑使用新的 Run ID，避免紀錄互蓋。
- **別公開敏感資料**：Token、FEI 原圖、模型、向量與原始紀錄請勿直接提交到公開 GitHub。
