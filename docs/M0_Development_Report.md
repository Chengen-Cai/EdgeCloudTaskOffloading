# Group 13｜M0 開發紀錄

2026-12-14（臺北） · Fast Track V1.1 · 參考實作與可重現驗證 · 尚未人工驗收

**本次可交付**　M0 獨立專案、Python 節點與手機模擬端、Java App 和已簽章的 SDK 測試 APK、離線事件回放、Web 觀測台、部署與實驗工具。核心與行程內的端到端流程已有可重算紀錄。**M0-5 尚未通過**。真實傳輸、正式 OkHttp 組建、實機、Milvus、容器及雙向限速仍需在具備條件的環境執行。請勿用本次時間數據推論正式研究成效。

[最短啟動路徑](../README.md) · [直接回放 DR03](../M0_Replay.html) · [接入契約](Contracts_and_Integration.md) · [部署與實機驗收](Deployment.md)

## 1．開發範圍與版本依據

採用 `給AI的指令/M0_FastTrack_Development_Instruction.md`。V1.1 取代舊版分包等待授權條款，WP00 先唯讀盤點，再實作 WP01–09。五份設計基線、舊 Project_Status、WP00 清單和先前盤點紀錄用於需求核對。另對照原 B-Lite、V2.0、歷史交接與本機 EdgeComputing 的 src。原 src(1).zip 未獨立驗證；開發中承恩新增的兩份原始碼優先作為實作對照。

開發目錄原本只有指令與 WP00 紀錄，沒有可提交的本案 Git 工作樹。已在 `AI開發資料夾2/M0` 建立獨立整合版，保留既有原碼和隊友工作檔。未更改外部庫、上傳分支或重建既有資料庫。無新 commit，以 SHA-256 提供核對。

| 來源 | 調查結果與使用方式 |
|---|---|
| Fast Track V1.1 | SHA-256 `5ebaaa5b870e3ae169e68331ddb070876a42f301e75cc1294c8a46116feb89b1`，依此一次推進。 |
| 新增 edge-task-offloading-public-main.zip | `ece776389da616f6e211ab14d552c7d08125b884794c0e4656b2d345eea016d8`。五個 .py 移除說明字串與註解後，語法樹和本機原模擬器相符。直接載入這份 ZIP 的 Planner 及 StageQueue 作對照。 |
| 原決策 POC | `決策程式測試/edge-task-offloading.zip` 雜湊 `a6490125efc3ae0bede2891212209c6aeb889804ce27082c2be0ae9a12b5903e`，無 Git。保留選件、等待估計、B1/B2 及回程關係，替換虛擬時間與通訊。 |
| 新增手機人臉辨識POC_src | 18 份檔案逐位元組等於本機 EdgeComputing/src。依相對路徑排序的內容清單雜湊 `3bc422c21ce2ee063db461633eef7ab8de78b706bfaa34589834134397a61f21`。它本身是 Python 套件。核對 web/server.py 的 search_faces 與 core、db 方法，新增 `server/teammate.py`，保留原 API。 |
| 原 EdgeComputing 與 PhotoFaceDetect | 前者 main 未有 commit，src.zip 雜湊 `75b4bb4fa8b1eff01fa67659a5111b6b7b0ef0fed290511cf82eb6c569cc3438`。後者既有盤點為 `59c309a18bef69fcfc04eac97772e2681fad1b9c`，有工作檔變動。採用既有 Gradle wrapper 與 SDK 基線。未覆寫 Kotlin 模型，未取用私人測試圖與未確認授權的權重。 |
| 本次程式 | 78 份程式、建置與契約檔的 `verification/SOURCE-SHA256.txt` 清單雜湊 `26231cde1fc512f6604884f0340c65abe3d034226d002db5fb504924a5bc28da`。完整封裝中的 `SHA256SUMS.txt` 另涵蓋說明、證據、測試 APK、回放頁。 |

**環境。** Windows 11，既有 WP00 記載 Ryzen 9 7950X、約 127 GiB RAM 及兩張 RTX 4060 Ti，本輪未做 GPU 效能測試。預設 Python 3.12.6 缺依賴，另找到 Anaconda 的 Python 3.12.7，採 `-B -s` 使用現有套件，未修改該環境。FastAPI 0.115.5、Starlette 0.41.3、HTTPX 0.27.2、aiohttp 3.11.4、Pillow 11.0.0、psutil 6.1.0。JDK 17.0.12、Android SDK 34、Build Tools 35.0.0、Gson 2.10、Node 22.11.0、Docker CLI 27.4.0、Compose 2.31.0。依賴檔包含部署候選版本，未在全新網路環境完成安裝驗證。

## 2．WP 與里程碑

DELIVERED 表示實作或文件已交付至下列範圍。BLOCKED 表示必要驗證仍有缺件。沒有標為 ACCEPTED 的工作包。

| 工作包 | 狀態 | 需求、實作及對應驗證 |
|---|---|---|
| WP00 | DELIVERED | 來源、雜湊、依賴及衝突見第 1、3 節。 |
| WP01 | DELIVERED | DM01–08、NC01–04。contracts、wire、Protocol、共用 fixtures。P07–09、JVM 雙向資料通過。 |
| WP02 | DELIVERED | CM01–04。controller、policy、state。AT01–03、3,000 筆決策及 200 組選件比對通過。 |
| WP03 | DELIVERED | CM05–06。transfers、ReservationBook、PayloadStore。N06、N07、N10–12、AT08 行程內案例通過。 |
| WP04 | IMPLEMENTING | NC01–08。runtime、network、experiments/live、tests/live_suite。FastAPI 行程內 WS 與 HTTP 通過，T01–03 真 TCP 仍 BLOCKED。 |
| WP05 | IMPLEMENTING | DM02。Simulation、Reference、MockVectorSearch、teammate、db_smoke。P01–10 參考路徑驗證完成，真 DB 與隊友 ONNX 尚未執行。 |
| WP06 | IMPLEMENTING | U01–05。Java 五頁、PhoneCore、雙建置來源、共用契約。JVM 與 SDK 測試 APK 通過，OkHttp Gradle、T04–07 BLOCKED。 |
| WP07 | IMPLEMENTING | AT07。Dashboard 本地與全域、B1/B2、逐跳、歷史、設定和拓樸動畫皆有實作。行程內 API、測試 DOM、停用 UI 通過。實際瀏覽器與操作驗收未完成。 |
| WP08 | IMPLEMENTING | EX、AT06、T08。deploy 與 experiments。七組正常網路條件的本機流程通過、兩組限速無效。真多容器、限速與硬體量測不足。 |
| WP09 | DELIVERED（當前成品） | AT09。封裝、接入指南、獨立替換 S1 和 VectorSearch 回歸。未把完整裝置驗收列為完成。 |

| 里程碑 | 結果 | 依據 |
|---|---|---|
| M0-1 | DELIVERED | 單機核心、合法資料、決策、等待保護、交接及逐跳反向回程均有斷言。待人工審查。 |
| M0-2 | BLOCKED | 缺真 WS/HTTP T01–03 與跨程序故障回歸。 |
| M0-3 | BLOCKED | 缺正式 App 組建、實體 P/H、Android codec、每台獨立 Milvus 的重啟驗證。 |
| M0-4 | BLOCKED | 缺真雙向限速、實機介面及完整多容器九輪。 |
| M0-5 | BLOCKED | 已提供現有可運行成果，不能認定全系統通過。 |

## 3．九個方法與規格差異

| 人工審查方法 | 新程式位置 | 新增的公開版原碼依據與採用行為 |
|---|---|---|
| choose | server/policy.py:54 | policy.py:20。B1 用等待差與預留。B2 的 Rs 只扣來源執行老化，成本同分選較小 k，改善須嚴格超過 θ。 |
| tick | server/controller.py:243 | controller.py:131。必要手機 S3 先按等待年齡、同齡輪派。B0 即止。普通依 S1→S2→S3，候選依分數降序、件數升序、ID 升序。預留後重算，最後協助。 |
| eligible | server/state.py:36 | model.py:79。僅 WAITING，普通目的未訪且累積等待小於保護值。手機必要 S3 例外。 |
| claim_for | server/state.py:40 | model.py:86。普通按本機入列時間、task_id 雙降序。必要件保留插入序。本地工作仍 FIFO。 |
| on_work_done | server/controller.py:125 | controller.py:89 的 finish。用 attempt_id 檢查實體退出。晚回呼不污染樣本，下一階段滿時明確失敗，零臉直接成功。 |
| reserve | server/transfers.py:27 | transfers.py:17。名額與資料額度同時預留，綁雙端 epoch、相對 TTL，ETA 順序計算 Wr。 |
| on_batch | server/transfers.py:96 | transfers.py:66。先核對身分及可重播回條，驗證後一次提交，再啟動工作。未用額度歸還。 |
| forward | server/transfers.py:229 | transfers.py:148。每次交接有唯一鍵。結果按當時保存的 parent 轉回。原始來源以實驗、來源、任務去重。 |
| choose_assist | server/policy.py:86；Java PhonePolicy.chooseAssist | controller.py:207 與 PhonePolicy.allows_offer。只接受管理者 S1/S2，受協助開關、提議上限、未決預留與可用空間限制。 |

**正常流程。** 手機先保存原圖，在 S1/S2 空槽從隊首領取。接收者從直接鄰居快照決定是否預留，來源再從當下等待名單獨佔領取。服務端接收 POST，協助手機則憑 batch_ready 主動 GET 同一批。接收入列後才有執行權。回條確認釋放來源大型資料。每張圖片維持一件任務，臉以穩定 ID 關聯。結果從最後執行點循每一跳原鍵返回，來源只提交一次。

**取捨。** 舊 V2.0 的較久優先與來源程式不同。依 Fast Track 指示以新提供的可執行原碼判定，保留本地隊首與一般移轉尾端。將虛擬絕對時間改為相對等待量及本機重新計時。每筆 payload 以實際編碼 bytes 核算，用候選最大單筆大小保守預留，平均大小只進入延遲公式。來源未知不依舊程式推定拒絕，確定退件時若無空位明確失敗。移除無界緩衝和無限重試，終止索引達上限標記異常。滿額、週期、工時、頻寬初值與保護時間為測試選值，未定為研究參數。

## 4．測試與證據

| 命令或檢查 | 結果 | 可複查證據 |
|---|---|---|
| `python -m unittest discover -s tests -v` | PASS，28 項 | `verification/python-tests.txt`。含手動時鐘、真執行緒、多跳、部分退件、容量、重複與晚到、epoch、更換元件、資料集與匯出。 |
| `python -m tests.compare_public` | PASS | `verification/public-comparison.txt`。固定種子 13，每策略 1,000 筆，count、score、成本序列完全一致。另 200 組選件順序一致。這不是整套系統等價證明。 |
| `python -m unittest tests.test_asgi -v` | PASS，含在 28 項內 | FastAPI 行程內 ASGI WebSocket、POST/GET、授權、回條重播、兩路回條未交付後查詢、錯 epoch、配置鎖定與 UI 關閉。無網路 socket。 |
| `.\android\check\run.ps1`、`python -m tests.from_java` | PASS | `verification/java.txt`。RGB 37,632 bytes 一致、512 維誤差 0，Java 重編三種 Multipart 由 Python 解得 716、686、4096 bytes。 |
| `.\android\build-sdk.ps1` | PASS（SDK 版） | `verification/apk.txt`，APK v3 簽章有效，min 28/target 34。SHA-256 `2110021966a89ab89e7b3a711a3cc41009515e15bb7cd7d9afd9138d841b7330`。未安裝。 |
| `node tests/ui_test.cjs` | PASS（測試 DOM） | `verification/ui.txt`。DR03 實際資料檢查表格、候選、三節點、歷史、交接篩選、唯讀狀態。Chrome/Edge 無頭環境啟動失敗，實際排版與動畫未驗。 |
| `docker compose -f deploy/compose.generated.json config --quiet` | PASS（設定） | `verification/compose.txt`。一台含 DB、兩台一般及限速、三台鏈狀與三台獨立 DB。未拉映像。 |
| `python -m experiments.run --case all --root verification/dry` | 七組 PASS_LOCAL，兩組 BLOCKED | `verification/dry/matrix-0c9a0e88.csv` 及各 run 的原始檔。 |
| `python -m tests.verify_evidence` | PASS（重算） | `verification/replay.txt`。12 份輸出的任務表與摘要可從事件重新產生，停止時無活動工作。含兩組無效限速資料，其無效原因也一致。 |
| `python -m tests.live_suite`、正式 App、Milvus、tc | BLOCKED / NOT_RUN | 本機 TCP 連線 WinError 10013，環境缺 Uvicorn 與可用 Gradle 依賴，Docker 預設引擎 pipe 不存在。無實體手機驗收，無真 DB 或實際限速通過證據。 |

**決策與例外。** B1 六例依序為 4、3、2、0、0、0。B2 固定案例的 J 為 80、70、60、50、49 ms，改善 31 ms。θ=5 取 4，θ=31 取 0，Wr=140、慢鏈路、上限 2、無合格件各取 0、0、2、0。N06 以受控事件建立 P→A→B→A，回程 A→B→A→P，x3/x2/x1 分別 ACK，重送也只交付一次。保留三項原始故障測試，包含回條皆失、舊 epoch 與 result 先到。

**統計。** 來源手機以同一 monotonic 時鐘計實際提交到成功回程，P95 取 (n−1)p 線性插值。UNKNOWN 截止算 unfinished，未送與未完成皆讓 makespan 標記截尾。失敗與拒絕保留，無成功樣本延遲為 null。固定 12 件分類為 6 成功、1 部分、1 失敗、1 拒絕、2 未完成、1 未送。4 秒窗完成率 50%，吞吐 1.5/s，平均與 P50 均 35 ms，P95 57.5 ms。原始輸出 `verification/statistics.json`。

### 本次試跑紀錄

同一合成圖、Simulation、協助關閉、每組 24 件，使用 Python 模擬手機與各節點獨立的實體工作執行緒。行程內傳遞真正序列化控制資料與 Multipart，沒有量測實體網路。表中延遲只用於核對程式。暖機不納入主要指標，節點級事件計數與搬移次數可能含暖機。

| 案例 | 策略、Server、負載 | 成功 | P95 ms | 實際有執行工作的 Server | 結果 |
|---|---|---:|---:|---|---|
| DR01 | B0、2、高 | 24/24 | 1996.25 | A | PASS_LOCAL |
| DR02 | B1、2、高 | 24/24 | 609.00 | A、B | PASS_LOCAL |
| DR03 | B2、2、高 | 24/24 | 559.75 | A、B | PASS_LOCAL |
| DR04 | B2、2、低 | 24/24 | 188.00 | A | PASS_LOCAL |
| DR05 | B2、2、突發 | 24/24 | 544.60 | A、B | PASS_LOCAL |
| DR06 | B2、1、高 | 24/24 | 820.95 | A | PASS_LOCAL |
| DR07 | B2、3、高 | 24/24 | 570.95 | A、B、C | PASS_LOCAL |
| DR08 | B2、2、高、中等 | 24/24 | 不採用 | A、B | BLOCKED，未套用頻寬 |
| DR09 | B2、2、高、嚴格 | 24/24 | 不採用 | A、B | BLOCKED，未套用頻寬 |

另有三組獨立運行。`--case DR07 --chain --count 48` 全數完成，12 件經 P→A→B→C。`--case DR02 --helper --count 36` 全數完成，9 件經 P→A→H→A。`--case DR03 --mode Reference --count 6` 六筆完成，使用真正依像素計算的小型模型與模擬 S3。這些紀錄分別位於 verification/chain、assist、reference。未執行 95 輪正式研究。

## 5．剩餘限制與續作

1. 到能啟動本機 TCP 的環境依 README 安裝依賴，先跑 `python -m tests.live_suite`。真傳輸量測要分開看入站有效 bytes/ms、驗證耗時及 RTT，小圖、框架緩衝與 GET 首包都會影響估計。
2. 兩個 Android 版本共用核心。交付 APK 採 Android 平台網路 API，因本機缺 OkHttp 快取而另建，不計正式 OkHttp 驗收。正式版本請在 android 目錄執行 `.\gradlew.bat :app:assembleDebug` 建置，依部署手冊驗證 T04–07。先檢查 app 的儲存、前景生命週期、圖片解碼及單槽。雙機協助需真 P/H。
3. 以隔離測試集合做 Milvus 連線、插入、查詢、重啟、關庫後 Mock 回歸。再完成 T08 和 DR08/09 的雙向量測。此版能記 CPU/RSS 與階段工時，沒有完整 GPU、溫度與實體裝置資源採樣。程式的 bytes 預算核算編碼後的有效資料，不等同整個程序 RSS，需另做大圖記憶體壓測。
4. 原 POC 的 core 選件有可對照版本。正式模型的選型、授權、資料集、模型雜湊、頻寬與容量校準仍未確定。保留原搜尋服務為獨立入口，真模型／資料庫整合未驗證。服務限可信實驗網段，不提供生產級復原或外網防護。
5. 完成上述證據後，先審查第 3 節九個方法，再評估 M0-2 至 M0-5。若繼續交接，請使用此版程式與本報告，不以舊 WP00 停止條款取代已交付的實作。
