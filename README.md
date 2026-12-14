# Group 13｜Edge–Cloud M0

此版本把原決策 POC 接上實體工作執行緒、資料傳輸、手機與監控。最短的檢查方式是開啟 [M0_Replay.html](M0_Replay.html)，無需安裝。畫面載入已保存的 DR03 試跑事件。原始記錄在 `verification/dry/DR03-3f8fcee0405d/`。也可自行載入同輪 `nodes` 目錄下的所有 JSONL。

[開發與測試報告](docs/M0_Development_Report.md) · [資料契約與隊友接入](docs/Contracts_and_Integration.md) · [部署與實機驗收](docs/Deployment.md) · [Android 測試版](release/Group13-M0-Lab.apk)

**驗證邊界**　離線運行、FastAPI 行程內請求、JVM 共用資料及 SDK 測試版建置已驗。正式 OkHttp 組建、實機、真網路、Milvus、容器限速與實際瀏覽器尚待驗證。M0 不提供真實身分辨識。請使用內附合成圖，僅在受控實驗網路操作。

## 1．離線跑一輪

以下命令從解壓後的 `M0` 執行，採 PowerShell 7、Python 3.12。已有 Pillow 的環境可直接執行最後一行。僅做行程內模擬時只需 Pillow，psutil 可補 CPU 與記憶體。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install Pillow==11.0.0 psutil==6.1.0
.\run-demo.ps1 -Case DR03 -Count 24
```

可用 `.\run-demo.ps1 -Python "你的 Python 完整路徑"` 指定既有環境。若 PowerShell 不允許執行本機腳本，直接用 Python 模組入口。以下各節的 `python` 指已安裝依賴的同一個解譯器。

```powershell
.\.venv\Scripts\Activate.ps1
python -m experiments.run --case DR01 --count 1
python -m experiments.run --case DR03 --mode Reference --count 6
python -m experiments.run --case DR02 --helper --count 36
python -m experiments.run --case DR07 --chain --count 48
python -m experiments.run --case all
python -m experiments.analyze verification/dry/DR03-3f8fcee0405d
python -m experiments.replay verification/dry/DR03-3f8fcee0405d replay.html
```

每次產生獨立的 `runs/<實驗 ID>`，含 config、workload、window、nodes、tasks 與 summary。`--image` 可換一張有使用權的 PNG/JPEG。固定入口會暖機一張後排空，依時間表提交，完成或截止才輸出。`Ctrl+C` 會中斷當輪，該輪不能列入完整結果。DR08／09 在離線模式永遠記為未套用限速。這些數據只能做流程檢查。

## 2．啟動一台 Server 與 Python 手機

需要可用的本機 TCP 及完整依賴。先在同一終端建立短期權杖與新 ID，服務預設只綁定 loopback。每個 run 的 JSONL 採排他建立，同一 ID 不可重用。啟動第二個行程前，讓它繼承相同環境。以下做法讓 Python 手機留在目前終端。

```powershell
python -m pip install -r requirements.txt
$env:M0_TOKEN=[guid]::NewGuid().ToString("N")
$env:M0_RUN="demo"+(Get-Date -Format "MMddHHmmss")
$env:M0_POLICY="B0"
$env:M0_MODE="Simulation"
$server = Start-Process -FilePath (Get-Command python).Source -ArgumentList "-m","server.network" -WorkingDirectory $PWD -PassThru -WindowStyle Hidden
python -m experiments.live --count 1
```

前往 [本機觀測台](http://127.0.0.1:8011/dashboard)，輸入同一短期權杖後按「開始監看」。可用 `$env:M0_TOKEN | Set-Clipboard` 在自己的受控電腦複製，貼完清除剪貼簿。一次連線試驗結束後，匯出紀錄並以 `Stop-Process -Id $server.Id` 停止這個範例的專用行程。若要優雅關機，可在獨立前景終端執行 `python -m server.network`，結束時按 Ctrl+C。

批次測試請使用新的 run 並重啟 Server，改跑 `python -m experiments.live --count 24 --load high`。兩至三台 Server 的部署、單張 Android、批次資料集、停止輸入及匯出詳見 [部署手冊](docs/Deployment.md)。服務已啟動時，勿在相同埠執行測試套件。

## 3．驗證與封裝

```powershell
python -m unittest discover -s tests -v
python -m tests.verify_evidence
node tests/ui_test.cjs
python -m tests.compare_public "../給AI的指令/edge-task-offloading-public-main.zip"
.\android\check\run.ps1
python -m tests.from_java
```

第一條需 requirements.txt。第二條會用暫存副本核對交付的全部試跑紀錄。第三條需要 Node.js 22，使用測試 DOM。第四條需另備原始 ZIP，可傳入絕對路徑，檔案指紋必須與本次採用版相符。末兩條需要 JDK 17、Gson 2.10 和 Android SDK 對應路徑，另可傳 `-Gson` 指向 JAR。

獨立封裝未附隊友原始專案、ONNX 權重、私有照片、簽章金鑰與環境快取。原始碼之下的 `SHA256SUMS.txt` 可逐檔核對。`verification` 內的數值為該次輸出，時鐘、執行緒和裝置不同時不要求相同延遲。
