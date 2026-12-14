# 契約與接入｜M0 v1

## 資料與處理

Python 的 `server/contracts.py`、`server/wire.py` 和 Java 的 `Protocol.java` 是執行中的契約。`contracts/fixture.json`、三份 .multipart、tiles.png、crop.png、crop.rgb、vector.f32le 使用同一組資料。單位統一為 ms 和 bytes。欄位未註明可空者需提供，JSON 關鍵字均用小寫布林，ID 使用英數或底線開頭，之後可含點和連字號，至多 96 個字元。ID 絕不作任意檔案路徑。

| 類別 | 必備資料與不變量 |
|---|---|
| Task | experiment_id、origin、task_id 是唯一鍵。stage、profile、payload_key、waited_ms、visited、path、steps 隨任務移動。payload_key 為 run/origin/task/stage/v1。entered、parent 只在本機保存。換階段清空累積等待與 visited，保留前一交接鍵。 |
| Payload | 每張照片一個任務。S1 一張 PNG/JPEG 原圖，≤16 MiB、≤2400 萬像素。S2 每個有效臉一個 112×112 PNG，依 RGB 比對，允許完整不透明的 RGBA。S3 每個有效臉 512 個 finite float32，little endian、2048 bytes。S2 不帶原圖，S3 不帶 crop。 |
| FaceMetadata | face_id 為 origin:task_id#f0 等，face_index 從 0 起且穩定。原始座標左上原點，bbox 為 [left,top,right,bottom)，landmarks 為空或五組 [x,y]，det_score 介於 0 至 1。width、height 在 item。error 為 null 或錯誤代碼，失敗臉保留 metadata，part 位置為 null，hits 為空。最多 16 臉。 |
| Profile | detector_id、model_id、exif_policy、align_ver、mask_policy、denoise、color_order、collection_ver、top_k。M0 以影像編碼方向、RGB、無去噪、top_k 5、mock-v1 運行。正式接入須另建 profile，兩者不可混接。 |
| Snapshot | node_id、epoch、sequence、age_ms、supported_stages、profile、stages、available_bytes、incoming、success、completed、last_latency_ms。每 Stage 有 waiting、eligible、reserved、capacity、running、remaining、service、workload、oldest、avg_bytes、max_bytes。free 由 capacity−waiting−reserved 算出。oldest 是最長相對等待，沒有候選為 null。 |
| 決策 | DECISION 含來源、接收方快照、策略、stage、mode、候選列、count、score、reason、age_ms、link、threshold。B1 的 score 是等待差，B2 僅採用時為改善毫秒。 |
| Offer | offer_id、server_id、stage、available_count、proposed_count、profile、estimated_workload、estimated_bytes。手機僅接受管理者的 S1/S2，數量不超過提案、可交件數、空位、批次與 bytes。回覆相同 offer_id、stage、grant，拒絕時 grant 為 null。 |
| Grant | grant_key、source、receiver、source_epoch、receiver_epoch、stage、mode、count、max_bytes、ttl_ms、profile。mode 為 pull、mandatory、assist。每批 ≤32 張、≤32 MiB，TTL 以接收端本地建立時間為準。Stage 與 epoch 不相符不得消耗合法授權。 |
| Receipt | grant_key、accepted_items、rejected_items、accepted_bytes、verdict。逐件含三段唯一鍵及 transfer_key，拒絕附 reason。closed 表示依名單核銷，expired 代表整張授權無效。未知只查詢，未查證不得重跑。 |
| Result | 三段唯一鍵、transfer_key、status、faces、error、execution_summary、processing_mode。來源本地結果的 transfer_key 可空。步驟記錄 stage/node/ms，path 記交接節點。錯誤臉不中斷其他臉。零臉 SUCCESS，部分成功 PARTIAL，全錯 FAILED，初始未准入 REJECTED，不明 UNKNOWN。 |
| Event | experiment_id、node、epoch、event_id、type、mono_ms、timestamp_ms，依適用性附 task_id、origin、stage、attempt、transfer、grant、必要量測欄位。禁止在事件寫原圖、向量或秘密。 |

## 交換

1. 手機主動連 A。相鄰 Server 由 ID 較小者主動連另一方，單條全雙工 WS。`/ws/node/{node_id}` 以主動者命名。除基本健康檢查與無資料的 dashboard 外，API 與 WS 需 `Authorization: Bearer <實驗權杖>`。只用於可信隔離 LAN。明文測試不適合公網與敏感照片。
2. JSON 外層 `type/version/message_id/sender/sender_epoch/experiment_id/body`。version 1。hello 核對 node_id、epoch、ws_conn_id、protocol_version、role、capabilities、profile、processing_mode、experiment_id。其餘訊息為 status、grant、receipt、offer、offer_reply、batch_ready、query、result、result_ack、probe、probe_ack。手機不開 listener。
3. `POST /api/offload/batch` 由來源上傳。`GET /api/offload/batch/{grant_key}` 只提供預先固定好的協助批次。兩者都帶 X-Peer、X-Epoch、X-Grant-Key、X-Stage、X-Experiment-ID、X-Protocol-Version。GET 的 peer 是接收者。重複 GET 在固定資料釋放前取得同批，確認釋放後回 404。
4. `multipart/form-data; boundary=M0-<32 位小寫 hex>`。manifest 是第一個 part，Content-Type 為 application/json，含 version、grant、items。item 包含 transfer_key、task、width、height、faces、parts。parts 依序列出 name、size、type，無檔名或路徑。二進位 part 名為 p0、p1…，型別為 image/png、image/jpeg、application/octet-stream。Python 與 Java 以相同次序寫 Content-Disposition、Content-Type 和 CRLF。請沿用編碼器。JSON manifest ≤1 MiB，HTTP 緩衝另保留 128 KiB 邊界空間。
5. POST 回應與 WS receipt 是同一份入列結果。手機完成 GET 驗證與入列才回 WS receipt。query 帶 grant_key。result_ack 帶 transfer_key。多次回傳均 ACK，同一來源只提交一次。活動大資料在確認後釋放。保留小型終止索引到 run 結束，無持久復原。
6. 接收端以本機讀取 HTTP 請求體耗時與有效 payload bytes 更新方向估計，GET 由請求開始計至收完，驗證時間獨立。probe 以本地時鐘量測來回時間。status 的 incoming 是對方傳至發送快照者的估計。沒有樣本先用校準初值。快取、排程、首包及框架緩衝會影響估計，特別是小圖。需用真鏈路量測校準，這些值不等於實際線速。
7. `GET /api/monitor/local`、`GET /api/monitor/global`、`GET /api/export/events`、`POST /api/control/config`。可設 policy、threshold、batch、capacity 與 locked。閒置且該輪尚未接件才允許變更，鎖定不可透過 API 解鎖。`{"emergency":true}` 停止新取件並記無效，既有工作繼續排空。

## 如何替換隊友元件

原始 `手機人臉辨識POC_src` 是 Python 的 `src` 套件。保留原 `src.web.server:app` 和 `/api/search` 的欄位與行為，包括 aligned_b64。M0 的獨立 FastAPI 服務只運行新協定，未在該服務複製舊搜尋端點。既有服務仍從完整 EdgeComputing 根目錄啟動。正式比較時不要同時呼叫舊 API。

| 階段 | 參考位置 | 需保持的條件 |
|---|---|---|
| S1 | `server/teammate.py · TeamDetector.process` | 原 load_image_bgr 處理 EXIF，SCRFD 門檻 0.4、IoU 0.4，按 landmarks 呼叫 align_crop，denoise_background 依正式 profile。OpenCV 內部 BGR，PNG 跨端無損解碼。 |
| S2 | `TeamRecognizer.embed` | 將 RGB crop 轉回 BGR 再呼叫原 extract，沿用 swap_rb、正規化及 L2。arcface_r50 和 glint360k_r100 為 RGB，adaface_ir100 為 BGR。輸出轉小端。 |
| S3 | `TeamSearch.search` | 只委派既有 manager.search，不自建或清除集合。保留每個 face_id 的 Top-K。M0 預設只用 MockVectorSearch，不查真庫。 |
| Android | `Images.process`、`Toy` | 可由 Java 呼叫現有 Kotlin 函式。正式接入前核對 ONNX 檔案雜湊、通道、遮罩、EXIF、向量正規化與錯誤回傳。 |

先讓完整 EdgeComputing 專案可匯入 `src`，模型與 resource 保留原位置。`load_team_stages(model_id)` 回傳所載入的 profile 和 S1/S2 字典，偵測器若偷偷 fallback 則拒絕。這是後續接入點，M0 沒有開放 Real 模式。正式要在兩端增加一致的 Real profile、模型版本和 collection 設定後，才將這些元件交給 Processor。不要用 Simulation 或 Reference 身分送真向量。

可直接以 `Processor(cfg, search=my_search, overrides={"S1":my_stage})` 替換元件。介面是 `process(task,payload)`，S1/S2 回 Payload，S3 回依原 face_index 順序排列的結果陣列。`search(embeddings,top_k)` 收到 face_id 對 bytes 字典，回傳 face_id 對 hits 字典，缺少的 ID 要標個別錯誤。可執行例見 `tests/test_core.py · test_P10_replace_process_and_search_partial`。替換無須編輯 Controller 或 Planner。

## 模型與測試圖來源

`contracts/toy.json` 的權重為本案手工設定。S1 對四個圖塊的中心 RGB 做 logistic 分類，S2 用 8×8 平均池化、每格 8 個仿射投影、ReLU、L2 正規化，產生 512 維。權重固定，輸出依圖片變化。這只測運算與編解碼，未做生物辨識訓練。Simulation 採固定數目與等差向量。`contracts/make_fixtures.py` 生成純色圖樣，無第三方人臉或外部權重。PNG 比較要求像素完全一致，向量門檻事前設為最大絕對差 ≤ 10⁻⁶。測試版 APK 使用 Gson 2.10，正式建置另依賴 OkHttp 4.12.0，皆為 Apache-2.0 套件。Gradle wrapper 沿用 PhotoFaceDetect 提供的檔案。團隊原始碼、權重與資料的授權由各自提供者管理。
