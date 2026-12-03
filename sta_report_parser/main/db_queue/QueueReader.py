import os
import sys
import time
import sqlite3
import logging
import traceback
from db.DBManager import DBManager

TEST_LOG_LEVEL = 25
logging.addLevelName(TEST_LOG_LEVEL, "test")


def log_test(message: str) -> None:
    logging.getLogger("TEST").log(TEST_LOG_LEVEL, message)


def _sqlite_file_sizes(db_path):
    sizes = {}
    for suffix, key in (("", "db_bytes"), ("-wal", "wal_bytes"), ("-shm", "shm_bytes")):
        p = db_path + suffix
        sizes[key] = os.path.getsize(p) if os.path.exists(p) else 0
    sizes["total_bytes"] = sum(sizes.values())
    return sizes


def _emit_writer_event(ack_queue, payload):
    if ack_queue is None:
        return
    try:
        ack_queue.put(payload)
    except Exception:
        pass
def sqlite_writer_loop(queue, db_path, enable_wal, ack_queue=None):
    """
    Dedicated worker process loop for single-threaded SQLite writing.
    Supports in-memory string caching (Option 1).
    """
    total_write_time = 0.0
    task_count = 0
    try:
        # DBManager instance is locally held inside this process only
        db_manager = DBManager(db_path, enable_wal=enable_wal)
        
        # Enable large cache on the main database connection
        db_manager.conn.execute("PRAGMA cache_size = -262144;") # 256MB Cache
        db_manager.conn.execute("PRAGMA temp_store = MEMORY;")
        db_manager.conn.execute("PRAGMA synchronous = OFF;")
        
        # 方案一：主線程啟動時加載全量 string_pool 至記憶體中做去重快取
        string_cache = {}
        try:
            cursor = db_manager.conn.cursor()
            cursor.execute("SELECT id, value FROM string_pool")
            for str_id, val in cursor.fetchall():
                string_cache[val] = str_id
            print(f"[SQLiteWriter] Loaded {len(string_cache)} strings into memory cache.")
        except Exception as e:
            logging.error(f"[SQLiteWriterError] Failed to pre-load string_pool: {e}")

        writer_pid = os.getpid()

        while True:
            msg = queue.get()
            if msg == "STOP":
                break
            
            action = msg.get("action")
            args = msg.get("args", ())
            kwargs = msg.get("kwargs", {})
            start_time = time.perf_counter()
            
            try:
                if action == "merge_temp_db_task":
                    temp_db_path = args[0] if args else ""
                    view_id = args[1] if len(args) > 1 else None
                    task_id = str(kwargs.get("task_id", "") or "")
                    metadata = kwargs.get("metadata") or {}
                    start_sizes = _sqlite_file_sizes(temp_db_path)
                    
                    _emit_writer_event(ack_queue, {
                        "kind": "event",
                        "event": "merge_task_start",
                        "status": "running",
                        "task_id": task_id,
                        "writer_pid": writer_pid,
                        "temp_db_path": temp_db_path,
                        "view_id": view_id,
                        "metadata": metadata,
                        "size": start_sizes,
                        "event_time": time.time(),
                    })
                    
                    cleanup_result = merge_temp_db(
                        db_manager.conn,
                        temp_db_path,
                        view_id,
                        string_cache,
                    )
                    
                    elapsed = time.perf_counter() - start_time
                    total_write_time += elapsed
                    task_count += 1
                    
                    _emit_writer_event(ack_queue, {
                        "kind": "ack",
                        "event": "merge_task_done",
                        "status": "done",
                        "task_id": task_id,
                        "writer_pid": writer_pid,
                        "temp_db_path": temp_db_path,
                        "view_id": view_id,
                        "metadata": metadata,
                        "elapsed": elapsed,
                        "size": start_sizes,
                        "cleanup": cleanup_result,
                        "event_time": time.time(),
                    })
                else:
                    # Fallback to standard DBManager execution
                    func = getattr(db_manager, action)
                    start_time = time.perf_counter()
                    func(*args, **kwargs)
                    elapsed = time.perf_counter() - start_time
                    total_write_time += elapsed
                    task_count += 1
            except Exception as inner_ex:
                logging.error(f"[SQLiteWriterError] Exception executing action {action}: {inner_ex}")
                logging.exception(inner_ex)
        
        print(f"[SQLiteWriter] Total DB write (insert) time: {total_write_time:.3f}s across {task_count} batch tasks.")
    except Exception as ex:
        logging.error(f"[SQLiteWriterError] Writer loop failed: {ex}")
        logging.exception(ex)

def merge_temp_db(main_conn, temp_db_path, view_id, string_cache):
    """
    Performs high-speed ATTACH DATABASE merging using In-Memory string alignment (Option 1).
    Ensures absolute transaction safety by executing COMMIT before DETACH.
    """
    cursor = main_conn.cursor()
    attached = False
    transaction_started = False
    merge_succeeded = False
    t_start = time.perf_counter()
    try:
        cursor.execute("ATTACH DATABASE ? AS temp_db", (temp_db_path,))
        attached = True
        
        # 1. 讀取小庫的 string_pool 字串
        cursor.execute("SELECT id, value FROM temp_db.string_pool")
        temp_strings = cursor.fetchall()
        
        # 2. 在 Python 記憶體中進行比對，尋找新字串並建立 ID 對照表
        new_strings = []
        temp_to_main_id_map = {}
        for temp_id, val in temp_strings:
            if val not in string_cache:
                new_strings.append((val,))
            else:
                temp_to_main_id_map[temp_id] = string_cache[val]
                
        # 3. 開始獨立的事務
        main_conn.execute("BEGIN IMMEDIATE")
        transaction_started = True

        # 4. 新 ID 先留在本次 merge，COMMIT 成功後才發布至共用 cache。
        # SQLite rollback 不會還原 Python dict，不能提前快取未提交的 ID。
        pending_strings = {}
        if new_strings:
            cursor.executemany("INSERT INTO string_pool (value) VALUES (?)", new_strings)
            
            # 分批查詢新插入字串的 ID，避免 "too many SQL variables" 錯誤 (限制 999)
            batch_size = 900
            new_string_values = [x[0] for x in new_strings]
            for i in range(0, len(new_string_values), batch_size):
                batch = new_string_values[i : i + batch_size]
                placeholders = ",".join(["?"] * len(batch))
                cursor.execute(
                    f"SELECT id, value FROM string_pool WHERE value IN ({placeholders})",
                    batch
                )
                for main_id, val in cursor.fetchall():
                    pending_strings[val] = main_id
            
            # 重新對照新增的字串 ID
            for temp_id, val in temp_strings:
                if temp_id not in temp_to_main_id_map:
                    temp_to_main_id_map[temp_id] = pending_strings[val]
                    
        # 5. 將對照關係寫入記憶體臨時表，為 SQL 跨庫聯表提供 0 延遲 JOIN
        cursor.execute("CREATE TEMP TABLE IF NOT EXISTS temp.id_mapping (temp_id INTEGER PRIMARY KEY, main_id INTEGER);")
        cursor.execute("DELETE FROM temp.id_mapping;")
        mapping_rows = [(t_id, m_id) for t_id, m_id in temp_to_main_id_map.items()]
        cursor.executemany("INSERT INTO temp.id_mapping (temp_id, main_id) VALUES (?, ?)", mapping_rows)
        
        t_align = time.perf_counter() - t_start
        t_sql_start = time.perf_counter()
        
        # 6. Merge min_pulse (使用 temp.id_mapping 避開 NFS 隨機查詢)
        cursor.execute("""
            INSERT INTO min_pulse (
                version_id, view_id, id, block_id, pin_id, require_pulse_width,
                actual_pulse_width, slack, clock_id
            )
            SELECT 
                t.version_id, t.view_id, t.id, t.block_id,
                m_pin.main_id, t.require_pulse_width, t.actual_pulse_width, t.slack,
                m_clk.main_id
            FROM temp_db.min_pulse t
            LEFT JOIN temp.id_mapping m_pin ON t.pin_id = m_pin.temp_id
            LEFT JOIN temp.id_mapping m_clk ON t.clock_id = m_clk.temp_id
        """)
        
        # 7. Merge capacitance
        cursor.execute("""
            INSERT INTO capacitance (
                version_id, view_id, cid, block_id, pin, require_cap, actual_cap, slack
            )
            SELECT 
                t.version_id, t.view_id, t.cid, t.block_id, t.pin, t.require_cap, t.actual_cap, t.slack
            FROM temp_db.capacitance t
        """)
        
        # 8. Merge clock_transition
        cursor.execute("""
            INSERT INTO clock_transition (
                version_id, view_id, nid, block_id, drive_pin_id, drive_cell_id,
                violation_pin_id, violation_cell_id, max_tr, worst_tr, slack
            )
            SELECT 
                t.version_id, t.view_id, t.nid, t.block_id,
                m_dp.main_id, m_dc.main_id, m_vp.main_id, m_vc.main_id,
                t.max_tr, t.worst_tr, t.slack
            FROM temp_db.clock_transition t
            LEFT JOIN temp.id_mapping m_dp ON t.drive_pin_id = m_dp.temp_id
            LEFT JOIN temp.id_mapping m_dc ON t.drive_cell_id = m_dc.temp_id
            LEFT JOIN temp.id_mapping m_vp ON t.violation_pin_id = m_vp.temp_id
            LEFT JOIN temp.id_mapping m_vc ON t.violation_cell_id = m_vc.temp_id
        """)
        
        # 9. Merge data_transition
        cursor.execute("""
            INSERT INTO data_transition (
                version_id, view_id, nid, block_id, drive_pin_id, drive_cell_id,
                violation_pin_id, violation_cell_id, max_tr, worst_tr, slack
            )
            SELECT 
                t.version_id, t.view_id, t.nid, t.block_id,
                m_dp.main_id, m_dc.main_id, m_vp.main_id, m_vc.main_id,
                t.max_tr, t.worst_tr, t.slack
            FROM temp_db.data_transition t
            LEFT JOIN temp.id_mapping m_dp ON t.drive_pin_id = m_dp.temp_id
            LEFT JOIN temp.id_mapping m_dc ON t.drive_cell_id = m_dc.temp_id
            LEFT JOIN temp.id_mapping m_vp ON t.violation_pin_id = m_vp.temp_id
            LEFT JOIN temp.id_mapping m_vc ON t.violation_cell_id = m_vc.temp_id
        """)
        
        # 10. Merge noise
        cursor.execute("""
            INSERT INTO noise (
                version_id, view_id, nid, block_id, mode, noise_region, pin, net, width, height, slack
            )
            SELECT 
                t.version_id, t.view_id, t.nid, t.block_id, t.mode, t.noise_region, t.pin, t.net, t.width, t.height, t.slack
            FROM temp_db.noise t
        """)
        
        # 11. Merge noise_detail
        cursor.execute("""
            INSERT INTO noise_detail (
                version_id, view_id, mode, nid, agg_net, width, height
            )
            SELECT 
                t.version_id, t.view_id, t.mode, t.nid, t.agg_net, t.width, t.height
            FROM temp_db.noise_detail t
        """)
        
        # 12. Merge double_switch_si
        cursor.execute("""
            INSERT INTO double_switch_si (
                version_id, view_id, block_id, victim_net, switch_direction,
                actual_bump_height, required_bump_height, double_switch_slack
            )
            SELECT 
                t.version_id, t.view_id, t.block_id, t.victim_net, t.switch_direction,
                t.actual_bump_height, t.required_bump_height, t.double_switch_slack
            FROM temp_db.double_switch_si t
        """)

        # 13. Merge rejected timing paths.  These rows have no timing_path/GID/PID
        # relationship, so they are copied as independent diagnostics records.
        cursor.execute("""
            INSERT INTO skip_error (
                version_id, view_id, block_id, mode, source_file, path_number,
                path_group, start_point, end_point, raw_timing_path
            )
            SELECT
                version_id, view_id, block_id, mode, source_file, path_number,
                path_group, start_point, end_point, raw_timing_path
            FROM temp_db.skip_error
        """)
        
        # 14. Merge timing_path (順序追加，免隨機 `SELECT` 掃描)
        t_tp_start = time.perf_counter()
        cursor.execute("""
            INSERT INTO timing_path (
                _temp_old_id, version_id, view_id, block_id, mode, status, path_group,
                launch_clock_id, capture_clock_id, start_point_id, end_point_id,
                start_point_pin_id, end_point_pin_id, launch_latency, capture_latency,
                data_latency, clock_skew, slack_no_derate, slack, arrival_time,
                required_time, raw_timing_path
            )
            SELECT 
                t.id, t.version_id, t.view_id, t.block_id, t.mode, t.status, t.path_group,
                m_lc.main_id, m_cc.main_id, m_sp.main_id, m_ep.main_id, m_spp.main_id, m_epp.main_id,
                t.launch_latency, t.capture_latency, t.data_latency, t.clock_skew,
                t.slack_no_derate, t.slack, t.arrival_time, t.required_time, t.raw_timing_path
            FROM temp_db.timing_path t
            LEFT JOIN temp.id_mapping m_lc ON t.launch_clock_id = m_lc.temp_id
            LEFT JOIN temp.id_mapping m_cc ON t.capture_clock_id = m_cc.temp_id
            LEFT JOIN temp.id_mapping m_sp ON t.start_point_id = m_sp.temp_id
            LEFT JOIN temp.id_mapping m_ep ON t.end_point_id = m_ep.temp_id
            LEFT JOIN temp.id_mapping m_spp ON t.start_point_pin_id = m_spp.temp_id
            LEFT JOIN temp.id_mapping m_epp ON t.end_point_pin_id = m_epp.temp_id
        """)
        t_tp_elapsed = time.perf_counter() - t_tp_start
        
        # 14. Merge timing_path_detail (絕對 1 對 1 整數匹配，0 跨庫 JOIN 延遲)
        t_tpd_start = time.perf_counter()
        cursor.execute("""
            INSERT INTO timing_path_detail (
                timing_path_id, data_type, line_idx, point_id, cell_type_id,
                net, fanout, cap, mean, sensit, trans, dtrans, derate, delta, incr,
                annotation_symbol, flags, path, voltage, location
            )
            SELECT 
                tp_main.id,
                t.data_type, t.line_idx,
                m_p.main_id, m_c.main_id,
                t.net, t.fanout, t.cap, t.mean, t.sensit, t.trans, t.dtrans, t.derate, t.delta, t.incr,
                t.annotation_symbol, t.flags, t.path, t.voltage, t.location
            FROM temp_db.timing_path_detail t
            JOIN temp_db.timing_path tp_old ON t.timing_path_id = tp_old.id
            JOIN main.timing_path tp_main ON 
                tp_main.view_id = tp_old.view_id AND
                tp_main._temp_old_id = tp_old.id
            LEFT JOIN temp.id_mapping m_p ON t.point_id = m_p.temp_id
            LEFT JOIN temp.id_mapping m_c ON t.cell_type_id = m_c.temp_id
        """)
        t_tpd_elapsed = time.perf_counter() - t_tpd_start
        
        # 15. Merge critical_path_finder
        t_cpf_start = time.perf_counter()
        cursor.execute("""
            INSERT INTO critical_path_finder (
                timing_path_id,
                setup_at_same_cycle_flag, setup_at_same_cycle_target,
                hold_at_diff_cycle_flag, hold_at_diff_cycle_target,
                different_clock_source_flag, different_clock_source_target,
                latest_common_point_flag, latest_common_point_target,
                cell_delay_flag, cell_delay_target,
                transition_delay_flag, transition_delay_target,
                large_fanout_flag, large_fanout_target,
                large_cap_flag, large_cap_target,
                large_uncertainty_flag, large_uncertainty_target,
                IO_delay_flag, IO_delay_target,
                wrong_rc_annotated_type_flag, wrong_rc_annotated_type_target,
                delta_trans_flag, delta_trans_target,
                delta_delay_flag, delta_delay_target,
                large_library_setup_value_flag, large_library_setup_value_target,
                large_library_hold_value_flag, large_library_hold_value_target,
                clock_network_ideal_flag, clock_network_ideal_target,
                helf_cycle_path_flag, helf_cycle_path_target
            )
            SELECT 
                tp_main.id AS timing_path_id,
                t.setup_at_same_cycle_flag, t.setup_at_same_cycle_target,
                t.hold_at_diff_cycle_flag, t.hold_at_diff_cycle_target,
                t.different_clock_source_flag, t.different_clock_source_target,
                t.latest_common_point_flag, t.latest_common_point_target,
                t.cell_delay_flag, t.cell_delay_target,
                t.transition_delay_flag, t.transition_delay_target,
                t.large_fanout_flag, t.large_fanout_target,
                t.large_cap_flag, t.large_cap_target,
                t.large_uncertainty_flag, t.large_uncertainty_target,
                t.IO_delay_flag, t.IO_delay_target,
                t.wrong_rc_annotated_type_flag, t.wrong_rc_annotated_type_target,
                t.delta_trans_flag, t.delta_trans_target,
                t.delta_delay_flag, t.delta_delay_target,
                t.large_library_setup_value_flag, t.large_library_setup_value_target,
                t.large_library_hold_value_flag, t.large_library_hold_value_target,
                t.clock_network_ideal_flag, t.clock_network_ideal_target,
                t.helf_cycle_path_flag, t.helf_cycle_path_target
            FROM temp_db.critical_path_finder t
            JOIN temp_db.timing_path tp_old ON t.timing_path_id = tp_old.id
            JOIN main.timing_path tp_main ON 
                tp_main.view_id = tp_old.view_id AND
                tp_main._temp_old_id = tp_old.id
        """)
        t_cpf_elapsed = time.perf_counter() - t_cpf_start
        
        # 16. Clean up _temp_old_id mapping references to save memory/state cleanliness
        t_clean_start = time.perf_counter()
        cursor.execute("UPDATE timing_path SET _temp_old_id = NULL WHERE view_id = ?", (view_id,))
        t_clean_elapsed = time.perf_counter() - t_clean_start
        
        t_sql = time.perf_counter() - t_sql_start
        
        t_commit_start = time.perf_counter()
        main_conn.commit()
        t_commit = time.perf_counter() - t_commit_start
        
        transaction_started = False
        merge_succeeded = True
        string_cache.update(pending_strings)
        
        print(f"[SQLiteWriterProfile] View {view_id} merged. Total={time.perf_counter()-t_start:.3f}s (Align={t_align:.3f}s, SQL={t_sql:.3f}s [TP={t_tp_elapsed:.3f}s, TPD={t_tpd_elapsed:.3f}s, CPF={t_cpf_elapsed:.3f}s, Clean={t_clean_elapsed:.3f}s], Commit={t_commit:.3f}s)", flush=True)
    except Exception as e:
        if transaction_started:
            try:
                main_conn.execute("ROLLBACK")
            except sqlite3.Error:
                logging.exception("[SQLiteWriterError] ROLLBACK failed")
        raise e
    finally:
        detach_error = ""
        if attached:
            try:
                # 為了避免 cursor 對 temp_db 有任何未釋放的 active 鎖，我們建立一個全新乾淨的 cursor 來 DETACH
                detach_cursor = main_conn.cursor()
                detach_cursor.execute("DETACH DATABASE temp_db")
                detach_cursor.close()
            except sqlite3.Error as detach_ex:
                detach_error = str(detach_ex)
                logging.exception("[SQLiteWriterError] DETACH DATABASE temp_db failed")

    cleanup_result = {
        "deleted": [],
        "missing": [],
        "failed": [],
        "remaining": [],
        "detach_error": detach_error,
    }
    # Keep failed merge temp DBs for postmortem; successful merges should be removed.
    if not merge_succeeded:
        cleanup_result["skipped_reason"] = "merge_failed"
        for suffix in ("", "-wal", "-shm"):
            p = temp_db_path + suffix
            if os.path.exists(p):
                cleanup_result["remaining"].append(os.path.basename(p))
        return cleanup_result

    for suffix in ("", "-wal", "-shm"):
        p = temp_db_path + suffix
        base_name = os.path.basename(p)
        if os.path.exists(p):
            try:
                os.remove(p)
                cleanup_result["deleted"].append(base_name)
            except OSError as ex:
                cleanup_result["failed"].append(f"{base_name}:{ex}")
        else:
            cleanup_result["missing"].append(base_name)
        if os.path.exists(p):
            cleanup_result["remaining"].append(base_name)
    return cleanup_result
