# 部署與實機驗收

從 M0 根目錄執行。依 README 進入 Python 3.12 虛擬環境，安裝 requirements.txt。實驗網路不得公開，請用非敏感合成資料。服務只接受已列入拓樸的節點。不要將權杖、密碼或個資寫入設定檔。下方情境均需在具備對應環境時重跑。

## A．在一般電腦驗證傳輸

```powershell
python -m tests.live_suite
```

僅使用空閒 loopback 8011–8013。每案例啟動獨立 Uvicorn 服務，完成後只停止自己啟動的子行程。檢查 T01 的 P→A、T02 的 A→B、T03 的 A→B→C、星狀 A→C 以及協助 GET。每次採新 ID。自然負載若不足以產生指定交接，測試會失敗，保留輸出並確認瓶頸，不能手動指定取件。

## B．PC 部署

Docker 引擎需能執行 Linux 容器。`deploy/compose.py` 可產出一到三台配置。A、B、C 的主機埠為 8011、8012、8013。服務名 node-a、node-b、node-c，容器內使用 8011。每節點 CPU 1 核、768 MiB 是測試上限，同機資源共享不能推論物理擴展。以下先以 Python 手機執行一輪。`--action up` 則只部署並等待手機端開始。

```powershell
$env:M0_TOKEN=[guid]::NewGuid().ToString("N")
$env:M0_DB_KEY=[guid]::NewGuid().ToString("N")
$env:M0_BIND="127.0.0.1"
$run="lab"+(Get-Date -Format "MMddHHmmss")
python -m deploy.lab DR03 --run $run --action trial
python -m deploy.lab DR03 --run $run --action down
```

每次更換小寫英數 run ID，使用同一組 ID、case 和環境變數收尾。down 不移除 Volume，不會刪除已收集結果。若啟動中斷也沿用同一指令收尾。每個節點的日誌新建，不能覆寫同一輪。`deploy.lab` 固定 Simulation、鎖定參數。要改拓樸、Reference 或功能試驗可用以下入口。

```powershell
$env:M0_RUN="ref"+(Get-Date -Format "MMddHHmmss")
$env:M0_POLICY="B2"
$env:M0_MODE="Reference"
$env:M0_PHONES="P"
python -m deploy.compose --servers 3
docker compose -f deploy/compose.generated.json up --build -d --wait
python -m experiments.live --servers 3 --count 12
docker compose -f deploy/compose.generated.json down
```

三台預設 A–B/A–C，`--chain` 才是 A–B–C。若要開手機協助請先設 `$env:M0_PHONES="P,H"`，使用 B1 或 B2，並把 Simulation 的負載調到能形成等待。`M0_LOCK=0` 僅供空閒測試調整策略、容量、門檻及批次，所有節點需在試驗前鎖定。`M0_UI=0` 可在直接啟動 Python Server 時停用 dashboard。使用 Ctrl+C 前先停止新輸入、排空，再收集。緊急停止會使該輪無效。

## C．Android

交付的 `release/Group13-M0-Lab.apk` 是測試版，適用最低 API 28，目標 34。使用平台 Socket 實作主動 WS 與 HttpURLConnection 上下載，沒有監聽端。正式 Gradle 原始碼選擇 `src/okhttp`，使用 OkHttp 4.12.0。兩者建置時擇一，執行中沒有自動切換傳輸。測試簽章每次建置更換，現有同套件若簽章不同無法原地更新。請先保留舊實驗輸出，不要覆蓋其他 App。

```powershell
adb devices
adb install .\release\Group13-M0-Lab.apk
```

正式專案建置需 JDK 17、Android SDK 34、Gradle 8.4、AGP 8.3.1 及可用套件來源。Windows 可用短 ASCII 路徑解壓。`JAVA_HOME`、`ANDROID_HOME` 請指到各自安裝位置。

```powershell
Push-Location android
.\gradlew.bat :app:assembleDebug
Pop-Location
adb install .\android\app\build\outputs\apk\debug\app-debug.apk
```

離線建置替代版用 `.\android\build-sdk.ps1`，需要 build-tools 35.0.0 和 Gson 2.10。可設 `M0_GSON` 指向本機 Gson JAR。輸出在 `android/build/Group13-M0-Lab.apk`。JVM 測試命令在 README。

1. PC 與手機連接同一隔離 LAN。把 `M0_BIND` 設為 PC 實際私有 IPv4，勿用對外地址。建立新 run，以 `python -m deploy.lab DR03 --run $run --action up` 啟動。於 PC 瀏覽 `http://私有IPv4:8011/dashboard`。
2. 手機「設定」填管理端 `http://私有IPv4:8011`、同一權杖與 run，ID 填 P，來源開、協助關，模式 Simulation。按套用，在總覽確認握手成功。手機端設定需在開始前完成，運行時保持前景。
3. 「單張」可直接提交合成圖，查看各階段和節點。另一輪使用新的 run 並重啟 Server，至「批次」選多張測試圖及 CSV 或固定間隔。檔名限英數字、點、底線和連字號，總量 ≤64 MiB。批次先做一張暖機並排空。停止輸入只阻止新提交，既有工作繼續至排空或截止。
4. 在「觀察」確認 S3 僅等待，且每階段物理槽不超過一個。結束後「批次」匯出 ZIP，PC 收集完成後再停止容器。`--host` 用 A 的私有 IPv4，B、C 從 PC 本機取得。若已有伺服器原始檔，改用 `--logs` 指向含 A.jsonl 等檔的資料夾。
5. T04 一台 P 一台 A。T05 P–A–B。T06 需第二支 H 連同一 A，手機 ID H，來源關、協助開，PC 允許 P,H。加上 `--helper H.zip`，檢查 Offer、batch_ready、GET、手機 S1/S2、必要 S3 與反向 ACK。T07 三台 Server 使用星狀。正式研究關閉協助。

```powershell
python -m experiments.dataset labdata --size 512 --images 4 --count 24
python -m experiments.collect P.zip --servers 2 --host 192.168.1.10
python -m experiments.analyze collected/實驗ID
```

## D．獨立資料庫與限速

`python -m deploy.compose --servers 2 --db` 加入各自的 etcd、MinIO、Milvus 與 Volume。先設定 M0_TOKEN、M0_RUN、M0_DB_KEY。只在隔離的本機 SDK 環境執行下列命令。不得指向正式庫。測試集合以 m0_smoke 命名，已存在便停止建立。Mock 任務從不連到 DB。

```powershell
python -m pip install -r deploy/requirements-db.txt
python -m deploy.compose --servers 2 --db
docker compose -f deploy/compose.generated.json up -d --build --wait
$tag="test"+(Get-Date -Format "MMddHHmmss")
python -m deploy.db_smoke $tag --servers 2
docker compose -f deploy/compose.generated.json restart m0-milvus-a m0-milvus-b
docker compose -f deploy/compose.generated.json up -d --wait
python -m deploy.db_smoke $tag --servers 2 --verify
docker compose -f deploy/compose.generated.json stop m0-milvus-a m0-milvus-b
python -m experiments.live --servers 2 --count 10
docker compose -f deploy/compose.generated.json down
```

限速只在獲授權的專用 Linux 容器做。DR08、DR09 需要 NET_ADMIN，僅對另一台 Server 的 IP 套用 tc/prio + TBF。雙向各跑一次 iperf3，測得的頻寬、計數與命令輸出在 measurements/ID。示範值 20、4 Mbit/s，暫用目標的 65% 至 115% 判斷，正常鏈路示例需大於 25 Mbit/s。這些值皆待校準。手機 LAN 不套用此規則。

```powershell
python -m deploy.lab DR08 --run medium01 --action trial --dataset labdata
python -m deploy.lab DR08 --run medium01 --action down
python -m deploy.lab DR09 --run strict01 --action trial --dataset labdata
python -m deploy.lab DR09 --run strict01 --action down
```

另可用 `python -m deploy.compose --servers 2 --shape` 啟動同配置後，依序 `python -m deploy.shape normal`、`medium`、`strict`，確認形狀與方向，最後恢復 normal 再 down。手機匯出收集時用 `--bandwidth measurements/ID/實測檔.json` 核對 ID。若容器無權限、映像取不到或測量不符，該輪不可作為成功的限速驗收。正式研究另需測量兩向資料樣本、確認 A 的手機通道不受影響，並校準流量和硬體預算。
