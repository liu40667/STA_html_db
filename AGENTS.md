# STA_html_db 開發指南

本文件適用於整個 repository，供開發代理與維護者快速掌握專案。使用者當次明確需求優先；先完成要求的範圍，額外重構或功能建議另外提出，不擅自擴大修改。架構或行為改變時同步更新本文件。

## 用途與正式使用情境

- 解析 IC 設計後段 Static Timing Analysis（STA）工具產生的 report，目前包含 Synopsys PrimeTime 與 Cadence Tempus。
- 資料包含 timing violation（setup／hold 等路徑）及 DRV violation（transition、capacitance、min pulse、noise、double switching 等）。不同工具的格式與支援欄位以各 parser 及測試為準。
- 正式資料規模為百萬筆以上，單一路徑還有多筆 cell／pin 明細；不能以小型測試報告推論正式環境的時間、記憶體與磁碟需求。
- 解析結果存入 SQLite，提供 PySide6 GUI 查詢、逐層下鑽、原始路徑檢視與實體位置相關視覺化；另保留可選 HTML 報表輸出。
- 正式環境經常為 Linux，程式、報告或輸出可能位於 NFS 磁碟。開發機的 macOS／本機 SSD 表現不代表正式環境表現。

## 架構與入口

| 路徑 | 職責 |
| --- | --- |
| `sta_report_parser/init.ini` | report 類型、輸入路徑、version、STA／DRV 檔名規則、資料量限制、並行設定、DB／HTML 輸出 |
| `sta_report_parser/main/main_launcher.py` | 讀取與驗證設定、建立 version、啟動解析、建立索引、refresh 聚合、選擇性輸出 HTML |
| `sta_report_parser/main/flow_control/` | 共用流程、報告掃描、依 view 分派 worker、管理合併與錯誤；工具差異由 PrimeTime／Tempus flow 處理 |
| `sta_report_parser/main/parser_model/base/` | 共用 parser 合約、STA／DRV 基底、解析結果驗證 |
| `sta_report_parser/main/parser_model/PrimeTime/`、`tempus/` | 工具專屬報告解析；注意 Linux 路徑大小寫 |
| `sta_report_parser/main/parser_model/models/`、`contracts/` | 解析資料模型與 DB 欄位合約／catalog |
| `sta_report_parser/main/critical_path_finder/` | timing path 特徵檢查及 GUI／HTML 標示 metadata；另有 `critical_path_finder_launcher.py` |
| `sta_report_parser/main/db/DBManager.py` | SQLite schema 初始化、migration、批次寫入、string pool、索引與聚合入口 |
| `sta_report_parser/main/db/schema_sqlite.sql`、`refresh_level_tables.sql` | schema 與衍生統計／GID／PID 建立流程 |
| `sta_report_parser/main/db_queue/` | worker 通知、單一主 DB writer、暫存 DB 合併與 acknowledgment |
| `sta_report_parser/main/gen_html/`、`sta_report_parser/js/` | DB 驅動的 HTML 輸出及前端互動 |
| `path_checker_gui_pyside6/main/` | `main_launcher.py`／`bootstrap.py` 啟動與套件路徑；`config.py` 設定；`repository.py` SQL 查詢；`models.py` 資料模型；`main_window.py` 與 `views/` 呈現 |
| `fp_shape_parser/` | floorplan shape 輸入與 DB 寫入，供 GUI 實體圖相關功能使用 |
| `path_checker_gui_pyside6/tests/` | 不只 GUI 測試，也包含 parser、flow、DB、launcher、critical path 的回歸測試與 fixtures／golden |

## 現有資料流程

1. Launcher 讀取 `init.ini`，建立／取得 version 與設定。
2. Flow 依版本處理 block mapping、清除既有原始資料、掃描 STA／DRV reports，再依 view 分派解析工作。
3. Worker 將解析結果寫入各自的暫存 SQLite DB，透過 queue 通知主 DB writer 合併。這不是所有 worker 同時直接寫主 DB 的設計。
4. 單一 writer 合併資料與 string ID／timing path ID 對應，回傳成功或失敗訊息。成功的暫存 DB 會清理；失敗的保留供診斷。不要破壞 ack、錯誤傳遞與清理的順序。
5. 全部合併完成後建立後置索引，再 refresh 聚合表及 GID／PID mapping。
6. GUI 透過 repository 讀取 DB；設定 `generate_html=true` 時另外產生 HTML。

### Floorplan 匯入範圍（2026-12-02）

- `FPShapeParser.insert_db()` 以本次資料中的 `(design_name, version_name)` 為替換單位：先刪除該組舊 shapes，再寫入新資料；匯入 B 不刪除同 design 的 A，也不影響其他 design。
- 空資料不清除既有 dataset；重跑同組資料不累積重複 shapes。既有 schema 相容與重複資料整理流程保留。
- `test_fp_shape_import.py` 使用暫存 DB 驗證跨版本保留、重跑替換、空資料及寫入失敗 rollback。GUI 佈局仍由使用者手動選擇。

### Merge string cache 一致性（2026-12-02）

- 主 writer 的共用 string cache 僅保存已提交的字串 ID；merge 新增的字串先存於該次操作的 `pending_strings`，供 worker-local ID 轉換使用，僅在主 DB commit 成功後更新共用 cache。
- SQL 或 commit 失敗並 rollback 時，不發布新增 ID，避免後續 merge 誤用已回滾、可能重新分配的 ID。既有失敗暫存 DB 保留、成功後清理與 ack 流程維持不變。
- `test_merge_string_cache.py` 使用暫存 DB 驗證 SQL 故障、commit 故障、ID 重用及重試後的 clock／明細字串對應；未代表百萬級或 NFS 驗證。

主要資料關係：`basic_info` 表示版本，`view_info` 表示版本內的 view，`block_mapping` 管理 block，`parser_files` 記錄來源；`timing_path`、`timing_path_detail`、`critical_path_finder` 保存 timing 資料；DRV 使用各類型資料表。`string_pool` 共用重複字串。`level0_summary`、`level1_summary`、`level2_groups`、`level3_paths`、`gid_pid_mapping` 與 DRV summary 是衍生查詢資料。

### 首頁 timing 明細（2026-12-01）

- `level1_summary` 的粒度為 version／view／block／path_group，主鍵包含 path_group；仍保存 setup／hold 各自的 WNS、TNS、CNT。`setup_path_count`／`hold_path_count` 記錄全部路徑數（包含 MET），不是違規數；只有該 mode 有資料的項目才參與 WNS MIN，真實零值不能排除。
- 聚合鏈為 `timing_path → level1_summary → level0_summary`。`level1_totals` 相容 view 將 path_group 合併回舊 Level1 粒度，供舊 Level1 頁面與 HTML 使用。`home_all_summary` 從 Level1 預先合併 ALL；`home_summary_ready` 區分尚未建置與成功但零筆資料。Level2 使用獨立聚合，詳細規則見下方。
- `get_home_path_groups()` 僅 SELECT 新聚合資料，ALL 也不在 GUI 執行 GROUP BY 或掃 timing_path。未升級／未 refresh 時顯示明確錯誤；不要退回原始路徑做即時計算。
- DBManager 開啟舊 schema 時會在 transaction 內升級並回填 Level1／Level0／ALL，會花費原始路徑聚合時間；保留 Level2／3 與其識別值。不要把這個維護動作放到 GUI 點擊事件中。新 parser refresh 同時更新首頁聚合；清除版本原始資料時會先失效該版本的首頁 readiness／ALL。
- 首頁 `home_timing.py` 使用背景查詢、model/delegate 明細與凍結 View 欄；各 cell 獨立展開。View 固定 60px／8px，數字 10px，摘要 12px。負數紅、非負數綠，setup／hold 標籤白；缺少群組以破折號顯示。
- 僅 block／path_group 可調寬。各 version 同名群組共享目前展開內容所需的最大寬度；Qt 字型量測避免數字截斷，block 至少容納四個基本群組，固定順序為 `in2reg`、`reg2reg`、`reg2out`、`in2out`。額外群組向右捲動。全部收合的 block 回到緊湊寬度；手動展開寬度保留供下次使用。明細最多 320px 高。
- 已載入明細只保留於目前 HomeView；重新整理／切換 DB／重新進入首頁會建立新 HomeView，重新查詢，沒有跨 DB 全域快取。Level1 版本連結、歷史圖表與 DRV 保留；點擊首頁明細數值會將 version／block／view／mode／path_group 帶入 Level2。
- 既有 DB 可在維護時單獨重建首頁聚合，不必重跑 parser：`python3 -m sta_report_parser.main.db.refresh_home --db /path/to/report.db`；可加 `--version ID` 限制重建版本，但首次舊 schema migration 仍會升級所有既有 Level1 資料。此命令會寫 DB，執行前確認是目標資料庫且沒有解析 writer。

原始路徑文字可能為壓縮 BLOB，閱讀與修改時檢查既有解壓縮及文字正規化流程；GUI／HTML 標示行號需與顯示文字一致。

## Level2 path_group 聚合（2026-12-01）

- Level2 粒度為 version／view／mode／block／path_group／launch clock／capture clock；唯一鍵包含 path_group。GID 仍在 version／view／mode 內統一編號，不因 path_group 重新從 1 起算；Level3 配對同時匹配 path_group，避免路徑混入其他群組。
- WNS／TNS／CNT 與最大絕對值 clock skew 在同一個 GROUP BY 計算；skew 絕對值相同時取正值，保持原規則。先按 clock ID 聚合，再查 string_pool 名稱，省去原本逐路徑 skew window 排序及重複聚合 JOIN。
- 延遲索引 idx_timing_path_group_scan 更新為 version／view／mode／block／path_group／launch_clock_id／capture_clock_id／slack；既有不同定義會在 build_deferred_indexes 時重建，worker 寫入期間不新增此索引。
- 舊 Level2 schema 於 execute_refresh_level_tables 明確執行時，在同一交易重建 Level2 及所有版本的 Level3／GID／PID；首次升級即使指定 version 也需全版本重建。後續 refresh 恢復指定 version 範圍。GUI 開啟與首頁專用 refresh 不會觸發這次重建；原有 GID 連結在升級後需重新查詢。
- Level2 表格在 Block 後顯示 `Path Group`；舊 DB 尚無此欄位時顯示「需重建聚合」，不猜測群組。首頁明細格會帶入 version／block／view／mode／path_group 開啟 Level2 並預選該群組；Level2 的 View 後方提供 Path Group 下拉選單，可切換目前條件下的其他群組或全部群組。
- 本機 macOS Python 3.9 合成測量：100 萬筆 timing_path、2 萬群組、單程序 SQLite、temp_store=FILE；無 report／cell/pin／worker merge。輸入建立 0.265 秒，無索引 GROUP BY 0.827 秒，索引建立 0.725 秒，有索引 GROUP BY 0.814 秒；EXPLAIN 顯示 GROUP BY 暫存 B-tree 消失。DB 從 49,614,848 增至 89,116,672 bytes，程序峰值 RSS 72,974,336 bytes；未量測暫存峰值或完整 refresh。測試位置為本機暫存目錄，儲存硬體未鑑別，不能推論 Linux／NFS 效能。

## 百萬級資料的開發原則

- 報告處理優先採串流讀取與有上限的批次；不要新增整份巨大報告 `read()`、無界 list、全表 `fetchall()` 或每筆一次 SQL／commit。
- 控制 worker 數、queue 背壓、批次大小及各程序記憶體總和；增加 CPU 並行度不一定增加 NFS 吞吐。
- 保留主 DB 單一 writer 的設計，除非需求本身要求重新設計並已驗證替代方案。
- 資料欄位新增需檢查完整鏈路：parser 合約 → model → validation → schema／migration → bulk insert → 暫存 DB merge／ID mapping → 聚合 → repository → GUI／HTML。
- 保持工具語意：setup／hold、clock／data path、單位、slack 正負號、derate、缺值與零值不可混為一談。不要用預設 0 掩蓋解析失敗。
- GUI 明細查詢應在 SQL 層篩選與分頁，避免把百萬筆載入後在 Python 切頁；既有 Level3 與 DRV 明細包含 LIMIT／OFFSET，深頁效能需另外量測。
- 查詢修改依實際 WHERE／JOIN／ORDER BY 評估索引，必要時用 `EXPLAIN QUERY PLAN`；索引也增加合併時間與磁碟使用，勿無條件替每欄建索引。
- 長時間查詢與資料處理不得新增 GUI 主執行緒阻塞；遵守 Qt 執行緒邊界，背景工作需回報錯誤與完成狀態。
- 效能變更記錄筆數、report 大小、worker 數、儲存介質、總時間、峰值記憶體、暫存與最終 DB 大小；分開量測掃描、解析、merge、索引、refresh、GUI 查詢。

## Linux／NFS 特別注意

- 區分「程式放在 NFS」與「正在寫入的 SQLite DB 放在 NFS」，不要只根據路徑名稱推測儲存介質。
- SQLite 官方說明 WAL 不支援網路檔案系統；不要把預設 WAL 視為 NFS 安全保證。參考：https://sqlite.org/wal.html 。改成 DELETE journal 也不等於已驗證 NFS 鎖定與故障恢復。
- 需要改善 NFS 架構時，優先評估在主機本地 scratch 建立／合併 DB，完成後發布一致的 DB 快照到 NFS；這是設計方向，並非目前已實作功能。先確認本地空間、讀取者與發布方式。
- 不可在 DB 仍有 writer 時只複製 `.db` 並忽略 WAL；使用一致備份方式，或完成 checkpoint 並關閉相關連線後發布。跨檔案系統移動不保證原子性。
- 預估空間時包含原報告、worker 暫存 DB、主 DB、journal／WAL、索引／排序空間與發布副本。
- 降低大量小檔案、重複遞迴掃描、頻繁 metadata 查詢與過小 transaction 對 NFS 的壓力。不要用關閉同步／鎖定作為通用修復。
- 暫存與清理需帶 run／version／view 身分，避免不同工作互刪。支援中斷與磁碟不足的錯誤回報，保留可診斷資訊。
- 不引入開發者個人絕對路徑；Linux 大小寫、權限、Python／Qt 套件、顯示環境均需納入相容性。

## 已確認的現況與限制（2026-11-27）

以下是程式現況，不代表推薦配置；本文件不授權順便修正無關行為。

- Worker 的「暫存 DB」實際位於主 DB 的同一目錄；如果主 DB 位於 NFS，暫存 DB 也在 NFS，並非本地 scratch。
- `DBManager` 預設 WAL；launcher 的 `sqlite_wal_mode` 由 basic info 設定讀取，預設 true。Worker 初始化還會自行啟用 WAL，再切換 `journal_mode=OFF`、`synchronous=OFF`、`foreign_keys=OFF`。
- 主 writer 使用約 256 MiB SQLite cache、`temp_store=MEMORY`、`synchronous=OFF`，並將整個 `string_pool` 載入 Python cache。資料可靠性與百萬級記憶體壓力需實測，不能假設現況已解決。
- Flow 在報告掃描前清除該 version 原始資料；沒有命中報告或後續解析失敗，不代表可以恢復整個舊版本。
- Launcher 最後呼叫 `execute_refresh_level_tables()` 未傳 version ID，仍會走全版本 refresh；不要聲稱目前只更新本次版本。
- GUI repository 使用一般 SQLite 連線，並未以 read-only URI 強制唯讀；「GUI 主要查詢」不等於已隔離所有寫入可能。
- 目前提交的設定 `timing_path_limit=1000`、`drv_max_violations_limit=1000`，不是正式百萬筆測試。Launcher 接受 `all` 表示不限；測試前仍需確認各 parser 的實際限制範圍，勿自行修改使用者設定。
- `critical_path_finder.py` 的 17 處 TODO 為動作描述占位，不能直接當作 17 個尚未實作功能。
- `sta_report_parser/main/db/VERSION_DELETE_PLAN.md` 記錄版本清除計畫與未決策略，不是已完成實作或刪除授權。涉及重跑時先讀此文件，特別注意其他 version、共用字串與 fp_shape 資料。

## 啟動與測試

以下命令從 repository 根目錄執行；先確認 ini 的輸入與輸出指向測試資料，parser 重跑會修改 DB。

```bash
# STA／DRV parser
sh sta_report_parser/main/run.sh
# GUI
sh path_checker_gui_pyside6/main/run.sh
# Floorplan shape 匯入
sh fp_shape_parser/main/run.sh
```

啟動腳本支援 `PYTHON_BIN` 選擇 Python。GUI 的平台套件由 `bootstrap.py` 處理，詳見 `path_checker_gui_pyside6/vendor_lib/README.md`；vendored PySide6 runtime 未納入 Git，clone 後不代表已有 GUI 依賴。`STA_PYSIDE_VENDOR_LIB` 可指定套件目錄。

```bash
# 挑選與變更相關的測試，例如 repository
python3 -m unittest path_checker_gui_pyside6.tests.test_repository
# 需要完整回歸時
QT_QPA_PLATFORM=offscreen python3 -m unittest discover -s path_checker_gui_pyside6/tests -v
```

完整測試包含 Qt 相關依賴；缺套件或跳過測試需明確回報，不當作全部通過。純文件修改不需跑整套 parser／GUI。

修改 parser 時以最小 report fixture 重現並驗證實際數值，涵蓋相關 PrimeTime／Tempus 與 setup／hold 格式。修改 DB／merge 時驗證明細外鍵、string ID 映射、聚合筆數與既有 DB 相容性；修改 version 清除時至少使用 A／B 兩版本，確認重跑 A 不變更 B。失敗合併、空報告、重複執行及中斷恢復依變更範圍補測。

不得用正式 report／DB 跑破壞性測試；使用暫存目錄和測試副本。小型單元測試不能代替百萬級與真實 NFS 效能／可靠性驗證。

## 新需求的工作方式

1. 確認需求屬於格式解析、流程、DB、查詢、GUI 或 HTML，閱讀對應入口與現有測試。
2. 先找既有合約與共用實作；工具專屬格式放在工具 parser，SQL 放在 DB／repository，呈現放在 view，不把各層混在一起。
3. 以最小必要變更完成需求；同步更新受影響的資料鏈路、測試與此文件。
4. 報告實際測試結果與未驗證環境，明確區分「程式已實作」「測試已通過」「正式規模已驗證」。

尚待使用者補充、僅在相關需求時確認：Linux／Python／SQLite 版本、NFS 版本與掛載設定、CPU／RAM、本地 scratch 可用空間、單次版本／view／報告規模、是否多主機共用同一 DB、GUI 是否在解析時讀取、可接受的耗時與中斷恢復策略。不要因這些資訊尚缺而阻擋不相關開發。

### PrimeTime clock latency 起訖點（2026-12-04）

- 起點搜尋共用單次掃描：先記住第一個非 net 的 cell instance/pin，遇到第一個 `(in)` 優先返回；整段沒有 `(in)` 才返回備選 pin。排除 clock 等說明行，不按數值有效性更換起點。這也涵蓋內部 macro PCLKOUT 起源，無須知道 cell 是否 FF。

- 僅修改 PrimeTime；正式群組名稱為 `in2reg`、`reg2reg`、`reg2out`、`in2out`，完整比對，不接受口語縮寫或前綴別名。
- Launch：in2reg／in2out 為 0；其他使用第一個 data arrival time 之前的第一個 `(in)` 作為起點，Startpoint instance 第一個非 net pin 作為終點，取 end Path − start Path。保留既有依報告順序選 pin 的限制，沒有用 library 驗證 clock pin 功能。
- Capture：第一個 data arrival time 之後的 required 段，第一個 `(in)` 為起點；register 類型用 Endpoint instance 第一個非 net pin，reg2out／in2out 用參考 clock 的最後一個 `(out)`（可能不同於 data endpoint）。在 CRPR、uncertainty、external delay、library check、data required time 之前截斷。
- 沒有展開邊界時，compact clock network delay 優先讀 Incr；只有 Path 時扣 source latency 行（支援 `clock source latency` 與 `clock <name> (source latency)`），沒有該行時扣 clock edge。不能把非零 source 延遲混入 network delay。
- 完全沒有 capture 邊界與 network delay 時，依使用者決策回傳 0；這是容錯政策，並非證明實際延遲為零。有部分邊界、缺數值或無效 network delay 時 canonical parser 保留 None／validation。Legacy delay 介面維持缺值回傳 0 的既有相容行為，共用 canonical 算法。
- 展開路徑不再依賴 source latency 行；起點改為 input port，若其累積 Path 不同於原 source latency 行，latency／skew 會改變。原 DB 不自動回填，需重新解析。Data latency、arrival／required、slack、finder 未修改。
- `test_primetime_capture_formats.py` 覆蓋四種群組、setup／hold、source 格式與缺省、port/source 值不同、capture 缺省零、compact 非零 network delay 與部分邊界缺值。完整 server report、百萬級與 NFS 效能尚未驗證。
