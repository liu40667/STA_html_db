# Version 重跑刪除流程計劃表

更新日期：2026-11-10

本文件記錄討論結果與待確認事項；目前僅建立計劃，尚未修改程式。
「指定 version」指本次重跑的版本，不代表刪除 DB 中其他版本。

## 已確認原則

1. 清除以 version 為單位：重跑該 version 時，所有 view 的舊解析資料都應清除，不保留未重跑 view 的舊資料。
2. 舊 `view_info` 也是清除範圍，不能只刪底下資料卻留下失效的 view 登記。
3. 先確定清除範圍，集中清除舊資料，再開始新增；避免解析與聚合階段散落刪除舊資料的操作。
4. 不得誤刪其他 version。現行結尾全版本 refresh 的影響需另外處理。

## 修改計劃與討論狀態

| 編號 | 項目 | 現況／問題 | 計劃方向 | 狀態 |
| --- | --- | --- | --- | --- |
| 1 | Version 清除範圍 | 原始資料已按 version 全部清除 | 保持以指定 version 全部 view 為範圍 | 已確認 |
| 2 | `view_info` | 沒有清除，本次不存在的舊 view 仍保留 | 加入指定 version 的集中清除，後續依本次掃描結果建立 | 已確認加入 |
| 3 | 原始資料與明細 | 原始資料直接刪除；明細依外鍵連鎖刪除 | 納入集中清除與清除後驗證 | 原則已確認；執行順序待設計 |
| 4 | 聚合統計及 mapping | 部分聚合表留到最後 refresh 才刪除，失敗時可能新舊不一致 | 將該 version 舊聚合資料納入開始前的集中清除；解析完成後建立新聚合資料 | 本輪討論方向；refresh 拆分細節待確認 |
| 5 | 跨 version refresh | launcher 未傳 version_id，結尾重建所有版本；其他版本 ID、日期會變動 | 後續聚合只處理本次指定版本，與刪除範圍一致 | 原盤點第 3 項，待逐項討論 |
| 6 | 先清除才掃描 | version 資料夾存在但報告未命中時，舊資料仍已清掉 | 討論清除前掃描、空報告與零筆限制的規則 | 原盤點第 4 項，待逐項討論 |
| 7 | 清除交易 | 現況 metadata 更新、原始資料清除分別 commit | 建議同一 transaction 完成指定範圍清除，失敗 rollback | 技術建議，尚未確認實作 |
| 8 | 新解析失敗後狀態 | 可能已有部分新資料，且無整個 version 回復機制 | 另行決定保留部分資料、清空失敗結果或保留舊版本等策略 | 待討論，不把「刪除 transaction」等同整次解析可回復 |
| 9 | 版本身分與 block | basic_info 沿用；block_mapping 目前先更新並移除舊 block，會觸發 cascade | 討論 basic_info／block_mapping 保留與更新時機；避免清除散落在新增階段 | 待確認細節 |
| 10 | 共用與其他功能資料 | string_pool 共用；fp_shape 屬另一功能；sqlite_sequence 為全域計數 | 建議不按 STA version 直接刪這些表；未引用字串清理另外規劃 | 保留方案待確認，不擅改其他功能 |

## 集中清除需涵蓋的資料表

- View 登記：`view_info`。
- 報告登記：`parser_files`。
- STA 原始資料：`timing_path`、`timing_path_detail`、`critical_path_finder`。
- DRV 原始資料：`data_transition`、`clock_transition`、`capacitance`、`min_pulse`、`noise`、`noise_detail`、`double_switch_si`。
- STA 聚合與路由：`level0_summary`、`level1_summary`、`level2_groups`、`level3_paths`、`gid_pid_mapping`。
- 首頁衍生資料：`home_all_summary`、`home_summary_ready`；2026-12-01 首頁變更已在原始資料清除入口失效這兩張表的指定 version 資料，其他集中清除計畫仍維持原狀。
- DRV 聚合：`drv_level0_summary`、`drv_level1_summary`。

部分表可透過外鍵 cascade 清除，但需驗證結果，不要求每張表都額外執行 DELETE。
`basic_info`、`block_mapping`、`fp_shape`、`string_pool`、`sqlite_sequence` 的保留／更新規則見上表，不代表已授權整表清除。

## 為什麼目前 refresh 有 DELETE

`refresh_level_tables.sql` 是從原始資料重建衍生表的流程：先刪舊聚合資料，再重新 INSERT，並重算 timing_path 的 GID／PID。
這讓已有聚合資料的 DB 可再次產生統計，避免重複資料、唯一鍵衝突，以及舊資料不再符合新分組但仍殘留。
這是現有程式可確認的功能用途；沒有證據可斷言當初作者的設計動機。

對於 version 全量重跑，若開始前已完整清除舊聚合資料，結尾建立新聚合時不需要再刪一次。
若仍需支援「不重跑 parser，只重算統計」，該操作應另有明確的清除與重建流程，不應隱含在一般新增流程中。

## 待確認的預定順序

1. 確定指定 version、報告範圍及清除策略。
2. 集中清除該 version 的舊解析資料、view 登記、聚合與 mapping。
3. 清除成功後建立本次 metadata、解析並寫入新原始資料。
4. 只對本次版本建立聚合及 mapping，不附帶全版本清除。
5. 驗證無舊資料殘留、外鍵正確，其他 version 的資料與識別值不變。

掃描不到 report、解析中途失敗、metadata 保留及獨立重算統計的規則仍待逐項確認。

## 驗收項目

- A／B 雙版本：重跑 A 後，B 所有業務表資料（含 ID、日期）不變；全域自增計數另行判讀。
- A 原有 001／002、本次只有 001：002 舊登記、原始資料與聚合結果都不能殘留。
- STA／DRV 明細、CPF、Level0～3、GID／PID mapping 全部覆蓋。
- 清除失敗時驗證 rollback；新資料解析失敗依另行確認的策略驗證。
- 外鍵檢查與版本歸屬檢查皆通過。
- 其他功能資料與仍被引用的共用字串不受影響。
