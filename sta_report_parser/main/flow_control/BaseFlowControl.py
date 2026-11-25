import os
import re
import fnmatch
import concurrent.futures
import logging
import time
from abc import ABC, abstractmethod

TEST_LOG_LEVEL = 25
logging.addLevelName(TEST_LOG_LEVEL, "test")


def log_test(message: str) -> None:
    logging.getLogger("TEST").log(TEST_LOG_LEVEL, message)


def _safe_filename_token(value) -> str:
    token = str(value or "").strip()
    token = re.sub(r"[^A-Za-z0-9_.-]+", "_", token)
    return token or "unknown"


def _sqlite_file_sizes(db_path):
    sizes = {}
    for suffix, key in (("", "db_bytes"), ("-wal", "wal_bytes"), ("-shm", "shm_bytes")):
        p = db_path + suffix
        sizes[key] = os.path.getsize(p) if os.path.exists(p) else 0
    sizes["total_bytes"] = sum(sizes.values())
    return sizes


def _join_limited(items, limit=8):
    values = [str(item) for item in (items or [])]
    if len(values) <= limit:
        return ",".join(values)
    return ",".join(values[:limit]) + f",...(+{len(values) - limit})"


class BaseFlowControl(ABC):
    """Tool-neutral report discovery, worker, and database merge flow."""

    def __init__(self, block_mapping, db_manager, sta_file=None, drv_file=None,
                 critical_path_config=None):
        self.block_mapping = block_mapping
        self.db_manager = db_manager
        self.sta_file = sta_file or {}
        self.drv_file = drv_file or {}
        self.critical_path_config = critical_path_config or {}

    @staticmethod
    def normalize_version_plan(version_plan):
        if isinstance(version_plan, dict):
            return [version_plan]
        return list(version_plan or [])

    @staticmethod
    @abstractmethod
    def _build_parser_by_type(parser_type: str, block_mapping: dict, critical_path_config=None):
        """Return the tool-specific STA or DRV parser."""
        raise NotImplementedError

    @staticmethod
    def _dispatch_parse_file(
        parser_type: str,
        parser_obj,
        file_path: str,
        version_id: int,
        view_id: int,
        block_id_map,
        db_manager,
        file_mode: str,
        timing_path_limit=None,
        drv_max_violations_limit=None,
    ):
        parser_key = str(parser_type).upper()
        if parser_key == "STA":
            if timing_path_limit == 0:
                return
            parser_obj.parse_file(
                file_path,
                version_id,
                view_id,
                block_id_map,
                db_manager,
                file_type_override=file_mode,
                timing_path_limit=timing_path_limit,
            )
            return
        if parser_key == "DRV":
            if drv_max_violations_limit == 0:
                return
            parser_obj.parse_file(
                file_path,
                version_id,
                view_id,
                block_id_map,
                db_manager,
                file_type_override=file_mode,
                drv_max_violations_limit=drv_max_violations_limit,
            )
            return
        raise ValueError(f"不支援的 parser_type: {parser_type}")

    @classmethod
    def _parse_single_view_task(
        cls,
        view_id,
        view_name,
        version_id,
        block_id_map,
        file_jobs,
        write_queue,
        db_path,
        block_mapping,
        parser_type,
        critical_path_config,
        run_id,
        timing_path_limit=None,
        drv_max_violations_limit=None,
    ):
        """
        獨立的 Worker 行程，負責平行解析單一個 View 寫入本地臨時資料庫，並通知合併。
        """
        import random
        from db.DBManager import DBManager
        from db_queue.QueueWriter import QueueWriter

        view_start = time.perf_counter()
        parsed_file_count = 0
        pid = os.getpid()
        log_test(
            "worker_view_start "
            f"run_id={run_id} pid={pid} parser={parser_type} "
            f"version_id={version_id} view={view_name} view_id={view_id} files={len(file_jobs)}"
        )
        parser_obj = cls._build_parser_by_type(
            parser_type,
            block_mapping,
            critical_path_config=critical_path_config,
        )

        # 建立本地暫存的資料庫檔案
        db_dir = os.path.dirname(db_path) or "."
        parser_token = _safe_filename_token(str(parser_type).lower())
        view_token = _safe_filename_token(view_name)
        run_token = _safe_filename_token(run_id)
        random_token = random.randint(1000, 9999)
        merge_task_id = (
            f"{parser_token}_run{run_token}_v{version_id}_"
            f"viewid{view_id}_pid{pid}_{random_token}"
        )
        temp_db_name = f"temp_view_{merge_task_id}_view{view_token}.db"
        temp_db_path = os.path.join(db_dir, temp_db_name)

        # 建立獨立的 DBManager 實例
        temp_create_start = time.perf_counter()
        temp_db_manager = DBManager(temp_db_path, enable_wal=True)
        temp_create_elapsed = time.perf_counter() - temp_create_start
        # 暫存資料庫不驗證外鍵，避開資料同步開銷並提升速度
        temp_db_manager.conn.execute("PRAGMA foreign_keys = OFF;")
        temp_db_manager.conn.execute("PRAGMA journal_mode = OFF;")
        temp_db_manager.conn.execute("PRAGMA synchronous = OFF;")
        temp_db_manager.conn.execute("PRAGMA temp_store = MEMORY;")

        for item in file_jobs:
            file_path = str(item.get("file_path", "")).strip()
            file_mode = str(item.get("mode", "")).strip().lower()
            if file_path and os.path.exists(file_path):
                file_start = time.perf_counter()
                log_test(
                    "file_parse_insert_start "
                    f"pid={pid} parser={parser_type} view={view_name} "
                    f"mode={file_mode} file={os.path.basename(file_path)}"
                )
                cls._dispatch_parse_file(
                    parser_type,
                    parser_obj,
                    file_path,
                    version_id,
                    view_id,
                    block_id_map,
                    temp_db_manager,
                    file_mode,
                    timing_path_limit=timing_path_limit,
                    drv_max_violations_limit=drv_max_violations_limit,
                )
                parsed_file_count += 1
                log_test(
                    "file_parse_insert_done "
                    f"pid={pid} parser={parser_type} view={view_name} "
                    f"mode={file_mode} file={os.path.basename(file_path)} "
                    f"elapsed={time.perf_counter() - file_start:.3f}s"
                )

        # 關閉暫存資料庫連線，釋放鎖定
        temp_db_manager.conn.close()
        temp_db_sizes = _sqlite_file_sizes(temp_db_path)

        # 通知單一寫入行程合併該本地資料庫
        merge_metadata = {
            "run_id": run_id,
            "parser_type": parser_type,
            "version_id": version_id,
            "view_id": view_id,
            "view_name": view_name,
            "worker_pid": pid,
            "parsed_file_count": parsed_file_count,
            "input_file_count": len(file_jobs),
        }
        queue_writer = QueueWriter(write_queue)
        queue_writer.merge_temp_db(
            temp_db_path,
            view_id,
            task_id=merge_task_id,
            metadata=merge_metadata,
        )

        view_elapsed = time.perf_counter() - view_start
        log_test(
            "worker_view_done "
            f"run_id={run_id} task_id={merge_task_id} pid={pid} "
            f"parser={parser_type} version_id={version_id} view={view_name} view_id={view_id} "
            f"files={parsed_file_count} elapsed={view_elapsed:.3f}s "
            f"temp_db={temp_db_name} temp_total_bytes={temp_db_sizes['total_bytes']}"
        )
        return {
            "view_name": view_name,
            "view_id": view_id,
            "parser_type": parser_type,
            "version_id": version_id,
            "run_id": run_id,
            "merge_task_id": merge_task_id,
            "temp_db_path": temp_db_path,
            "temp_db_name": temp_db_name,
            "temp_db_sizes": temp_db_sizes,
            "temp_create_elapsed": temp_create_elapsed,
            "worker_pid": pid,
            "file_count": parsed_file_count,
            "elapsed": view_elapsed,
        }

    @staticmethod
    def _log_merge_queue_event(payload, default_run_id="", default_parser="", default_version_id=""):
        metadata = payload.get("metadata") or {}
        size = payload.get("size") or payload.get("temp_db_sizes") or {}
        cleanup = payload.get("cleanup") or {}
        event = str(payload.get("event") or "merge_event")
        task_id = str(payload.get("task_id") or payload.get("merge_task_id") or "")
        temp_db_path = str(payload.get("temp_db_path") or "")
        temp_db_name = str(payload.get("temp_db_name") or os.path.basename(temp_db_path))
        run_id = str(metadata.get("run_id") or payload.get("run_id") or default_run_id)
        parser_type = str(metadata.get("parser_type") or payload.get("parser_type") or default_parser)
        version_id = metadata.get("version_id", payload.get("version_id", default_version_id))
        view_id = metadata.get("view_id", payload.get("view_id", ""))
        view_name = metadata.get("view_name", payload.get("view_name", ""))
        worker_pid = metadata.get("worker_pid", payload.get("worker_pid", ""))
        writer_pid = payload.get("writer_pid", "")
        elapsed = payload.get("elapsed", "")
        elapsed_text = f"{float(elapsed):.3f}s" if isinstance(elapsed, (float, int)) else ""
        fields = [
            f"run_id={run_id}",
            f"task_id={task_id}",
            f"status={payload.get('status', '')}",
            f"parser={parser_type}",
            f"version_id={version_id}",
            f"view={view_name}",
            f"view_id={view_id}",
            f"worker_pid={worker_pid}",
            f"writer_pid={writer_pid}",
            f"temp_db={temp_db_name}",
            f"db_bytes={size.get('db_bytes', 0)}",
            f"wal_bytes={size.get('wal_bytes', 0)}",
            f"shm_bytes={size.get('shm_bytes', 0)}",
            f"total_bytes={size.get('total_bytes', 0)}",
        ]
        if elapsed_text:
            fields.append(f"elapsed={elapsed_text}")
        if cleanup:
            fields.extend([
                f"cleanup_deleted={_join_limited(cleanup.get('deleted'))}",
                f"cleanup_missing={_join_limited(cleanup.get('missing'))}",
                f"cleanup_failed={_join_limited(cleanup.get('failed'))}",
                f"cleanup_remaining={_join_limited(cleanup.get('remaining'))}",
            ])
            if cleanup.get("detach_error"):
                fields.append(f"detach_error={str(cleanup.get('detach_error')).replace(' ', '_')}")
            if cleanup.get("skipped_reason"):
                fields.append(f"cleanup_skipped={cleanup.get('skipped_reason')}")
        if payload.get("error"):
            fields.append(f"error={str(payload.get('error')).replace(' ', '_')}")
        if payload.get("traceback"):
            fields.append(f"traceback={payload.get('traceback')}")
        log_test(f"{event} " + " ".join(fields))

    @staticmethod
    def _wait_for_merge_acks(ack_queue, pending_merge_tasks, writer_process, parser_key, version_id, run_id):
        import queue as queue_module

        pending = {
            str(item.get("merge_task_id") or item.get("task_id")): item
            for item in (pending_merge_tasks or [])
            if item.get("merge_task_id") or item.get("task_id")
        }
        if not pending:
            return

        failures = []
        log_test(
            "merge_ack_wait_start "
            f"run_id={run_id} parser={parser_key} version_id={version_id} "
            f"pending={len(pending)} writer_pid={writer_process.pid}"
        )

        while pending:
            try:
                payload = ack_queue.get(timeout=30)
            except queue_module.Empty:
                pending_ids = _join_limited(pending.keys())
                log_test(
                    "merge_ack_waiting "
                    f"run_id={run_id} parser={parser_key} version_id={version_id} "
                    f"pending={len(pending)} pending_tasks={pending_ids} "
                    f"writer_alive={writer_process.is_alive()} writer_exitcode={writer_process.exitcode}"
                )
                if not writer_process.is_alive():
                    log_test(
                        "merge_ack_writer_dead "
                        f"run_id={run_id} parser={parser_key} version_id={version_id} "
                        f"pending={len(pending)} pending_tasks={pending_ids} "
                        f"writer_exitcode={writer_process.exitcode}"
                    )
                    break
                continue

            if not isinstance(payload, dict):
                log_test(
                    "merge_ack_unknown_payload "
                    f"run_id={run_id} parser={parser_key} version_id={version_id} payload={payload}"
                )
                continue

            BaseFlowControl._log_merge_queue_event(
                payload,
                default_run_id=run_id,
                default_parser=parser_key,
                default_version_id=version_id,
            )

            if payload.get("kind") != "ack":
                continue

            task_id = str(payload.get("task_id") or "")
            if task_id in pending:
                pending.pop(task_id, None)
            else:
                log_test(
                    "merge_ack_unexpected_task "
                    f"run_id={run_id} parser={parser_key} version_id={version_id} task_id={task_id}"
                )

            if payload.get("status") != "done":
                failures.append(payload)

        if pending:
            pending_ids = _join_limited(pending.keys())
            raise RuntimeError(
                f"Writer did not ack all merge tasks: run_id={run_id}, "
                f"parser={parser_key}, version_id={version_id}, pending={len(pending)}, "
                f"pending_tasks={pending_ids}, writer_exitcode={writer_process.exitcode}"
            )

        if failures:
            failed_ids = _join_limited([item.get("task_id", "") for item in failures])
            raise RuntimeError(
                f"Writer reported failed merge tasks: run_id={run_id}, "
                f"parser={parser_key}, version_id={version_id}, failed_tasks={failed_ids}"
            )

        log_test(
            "merge_ack_wait_done "
            f"run_id={run_id} parser={parser_key} version_id={version_id} "
            f"acked={len(pending_merge_tasks)} writer_pid={writer_process.pid}"
        )

    @staticmethod
    def _infer_sta_mode_from_filename(file_path: str) -> str:
        """
        僅依檔名判斷 STA mode，避免被資料夾名稱中的 setup/hold 影響。
        """
        file_name = os.path.basename(file_path).lower()
        if "hold" in file_name:
            return "hold"
        if "setup" in file_name:
            return "setup"
        return ""

    def run_multi_process_by_view(self, view_dict, version_id: int, parser_type: str):
        import multiprocessing
        from db_queue.QueueReader import sqlite_writer_loop

        parser_key = str(parser_type).upper()
        run_id = f"{int(time.time() * 1000)}_{os.getpid()}"
        print(f"[{type(self).__name__}] {parser_key} view 個數: {len(view_dict)}")
        if not view_dict:
            return

        if parser_key not in ("STA", "DRV"):
            raise ValueError(f"不支援的 parser_type: {parser_type}")

        test_parser_start = time.perf_counter()
        input_file_count = sum(len(files or []) for files in view_dict.values())
        log_test(
            "parser_type_start "
            f"run_id={run_id} parser={parser_key} version_id={version_id} "
            f"views={len(view_dict)} files={input_file_count}"
        )

        block_id_map = (
            self.db_manager.get_block_id_map(version_id)
            if parser_key in ("STA", "DRV")
            else None
        )

        limit = None
        if isinstance(self.critical_path_config, dict):
            limit = self.critical_path_config.get("multi_parser_version_limit")

        # 啟動唯一的資料庫寫入進程
        manager = multiprocessing.Manager()
        write_queue = manager.Queue(maxsize=100)
        ack_queue = manager.Queue()
        enable_wal = True
        if isinstance(self.critical_path_config, dict):
            enable_wal = self.critical_path_config.get("sqlite_wal_mode", True)

        writer_process = multiprocessing.Process(
            target=sqlite_writer_loop,
            args=(write_queue, self.db_manager.db_path, enable_wal, ack_queue)
        )
        writer_process.daemon = True
        writer_process.start()
        log_test(
            "sqlite_writer_start "
            f"run_id={run_id} parser={parser_key} version_id={version_id} "
            f"writer_pid={writer_process.pid} queue_maxsize=100"
        )

        try:
            with concurrent.futures.ProcessPoolExecutor(max_workers=limit) as executor:
                future_to_view = {}
                pending_merge_tasks = []
                worker_errors = []
                for view_name, file_jobs in view_dict.items():
                    if not file_jobs:
                        continue

                    view_id = self.db_manager.get_or_create_view(version_id, view_name)
                    normalized_jobs = []
                    for item in file_jobs:
                        file_path = str(item.get("file_path", "")).strip()
                        mode = str(item.get("mode", "")).strip().lower()
                        if not file_path:
                            continue
                        if parser_key == "STA" and not mode:
                            mode = self._infer_sta_mode_from_filename(file_path)
                        if not mode:
                            mode = "unknown"

                        self.db_manager.register_parser_file(version_id, view_id, mode, file_path)
                        normalized_jobs.append({"file_path": file_path, "mode": mode})

                    if not normalized_jobs:
                        continue

                    future = executor.submit(
                        self._parse_single_view_task,
                        view_id,
                        view_name,
                        version_id,
                        block_id_map,
                        normalized_jobs,
                        write_queue,
                        self.db_manager.db_path,
                        self.block_mapping,
                        parser_key,
                        self.critical_path_config,
                        run_id,
                        getattr(self, "timing_path_limit", None),
                        getattr(self, "drv_max_violations_limit", None),
                    )
                    future_to_view[future] = {
                        "view_name": view_name,
                        "view_id": view_id,
                    }

                for future in concurrent.futures.as_completed(future_to_view):
                    view_context = future_to_view.get(future, {})
                    try:
                        result = future.result()
                    except Exception as exc:
                        worker_errors.append(exc)
                        log_test(
                            "parser_view_failed "
                            f"run_id={run_id} parser={parser_key} version_id={version_id} "
                            f"view={view_context.get('view_name', '')} "
                            f"view_id={view_context.get('view_id', '')} error={str(exc).replace(' ', '_')}"
                        )
                        continue

                    v_name = result.get("view_name", "")
                    elapsed = float(result.get("elapsed", 0.0) or 0.0)
                    file_count = int(result.get("file_count", 0) or 0)
                    pending_merge_tasks.append(result)
                    self._log_merge_queue_event(
                        {
                            "kind": "event",
                            "event": "merge_task_queued",
                            "status": "queued",
                            "run_id": run_id,
                            "parser_type": parser_key,
                            "version_id": version_id,
                            "view_id": result.get("view_id", ""),
                            "view_name": v_name,
                            "worker_pid": result.get("worker_pid", ""),
                            "merge_task_id": result.get("merge_task_id", ""),
                            "temp_db_path": result.get("temp_db_path", ""),
                            "temp_db_name": result.get("temp_db_name", ""),
                            "temp_db_sizes": result.get("temp_db_sizes", {}),
                            "elapsed": elapsed,
                        },
                        default_run_id=run_id,
                        default_parser=parser_key,
                        default_version_id=version_id,
                    )
                    print(f"  [-] 完成解析 ({v_name})")
                    log_test(
                        "parser_view_done "
                        f"run_id={run_id} task_id={result.get('merge_task_id', '')} "
                        f"parser={parser_key} version_id={version_id} "
                        f"view={v_name} view_id={result.get('view_id', '')} "
                        f"files={file_count} elapsed={elapsed:.3f}s "
                        f"temp_db={result.get('temp_db_name', '')} "
                        f"temp_total_bytes={result.get('temp_db_sizes', {}).get('total_bytes', 0)}"
                    )

                self._wait_for_merge_acks(
                    ack_queue,
                    pending_merge_tasks,
                    writer_process,
                    parser_key,
                    version_id,
                    run_id,
                )

                if worker_errors:
                    raise RuntimeError(
                        f"{len(worker_errors)} {parser_key} view worker(s) failed; "
                        "see parser_view_failed test logs for details"
                    )
        finally:
            # 確保 Writer 進程被關閉
            log_test(
                "sqlite_writer_stop_signal "
                f"run_id={run_id} parser={parser_key} version_id={version_id} "
                f"writer_pid={writer_process.pid} writer_alive={writer_process.is_alive()}"
            )
            try:
                write_queue.put("STOP")
            except Exception as exc:
                log_test(
                    "sqlite_writer_stop_signal_failed "
                    f"run_id={run_id} parser={parser_key} version_id={version_id} "
                    f"writer_pid={writer_process.pid} error={str(exc).replace(' ', '_')}"
                )
            writer_process.join(timeout=5)
            if writer_process.is_alive():
                log_test(
                    "sqlite_writer_stop_timeout "
                    f"run_id={run_id} parser={parser_key} version_id={version_id} "
                    f"writer_pid={writer_process.pid} action=terminate"
                )
                writer_process.terminate()
                writer_process.join()
            log_test(
                "sqlite_writer_exit "
                f"run_id={run_id} parser={parser_key} version_id={version_id} "
                f"writer_pid={writer_process.pid} exitcode={writer_process.exitcode}"
            )

        log_test(
            "parser_type_done "
            f"run_id={run_id} parser={parser_key} version_id={version_id} "
            f"elapsed={time.perf_counter() - test_parser_start:.3f}s"
        )

    def _run_single_version(self, parser_path, version_name: str, version_id: int):
        if not parser_path:
            print("[BaseFlowControl] 沒有可用的 parser_path，略過解析。")
            return

        base_path = parser_path[0]
        version_dir = os.path.join(base_path, version_name)
        if not os.path.isdir(version_dir):
            print(f"[STAReportLauncher] Warning: 目錄找不到 version: {version_name}")
            return

        test_version_start = time.perf_counter()
        print(f"[STAReportLauncher] 開始解析 version: {version_name}")
        log_test(
            "version_start "
            f"version={version_name} version_id={version_id}"
        )

        self.db_manager.insert_block_mapping(version_id, self.block_mapping)
        self.db_manager.clear_version_raw_data(version_id)

        test_scan_start = time.perf_counter()
        sta_dict, drv_dict = ReportFileFinder.find_filepath(
            parser_path,
            version_name,
            self.sta_file,
            self.drv_file,
        )
        sta_file_count = sum(len(files or []) for files in sta_dict.values())
        drv_file_count = sum(len(files or []) for files in drv_dict.values())
        log_test(
            "file_scan_done "
            f"version={version_name} sta_views={len(sta_dict)} sta_files={sta_file_count} "
            f"drv_views={len(drv_dict)} drv_files={drv_file_count} "
            f"elapsed={time.perf_counter() - test_scan_start:.3f}s"
        )

        if not sta_dict and not drv_dict:
            print("[BaseFlowControl] 沒有找到任何對應的 STA/DRV 檔案，略過解析。")

        parser_jobs = [
            ("STA", sta_dict),
            ("DRV", drv_dict),
        ]
        for parser_type, view_dict in parser_jobs:
            self.run_multi_process_by_view(view_dict, version_id, parser_type)

        log_test(
            "version_done "
            f"version={version_name} version_id={version_id} "
            f"elapsed={time.perf_counter() - test_version_start:.3f}s"
        )

    def run_process(self, parser_path, version_plan):
        for item in self.normalize_version_plan(version_plan):
            version_name = item.get("version_name")
            version_id = item.get("version_id")
            if version_name is None or version_id is None:
                raise ValueError("version_plan 需要包含 version_name 與 version_id")
            self._run_single_version(parser_path, str(version_name), int(version_id))


class ReportFileFinder:
    """Scan the shared numeric-view/reports directory layout."""

    @staticmethod
    def _match_file_rule(file_name: str, rule: str) -> bool:
        """
        檔名規則:
        - 規則含 wildcard(*, ?, []) 時使用 fnmatch 比對整個檔名
        - 規則不含 wildcard 時做完全同名比對
        """
        wildcard_chars = ("*", "?", "[", "]")
        if not any(ch in str(rule) for ch in wildcard_chars):
            return file_name == rule
        return fnmatch.fnmatch(file_name, rule)

    @staticmethod
    def _collect_files_by_mode(reports_dir: str, mode_to_files: dict, fuzzy: bool = False):
        found_files = []
        seen = set()
        for mode, file_list in (mode_to_files or {}).items():
            mode_key = str(mode).strip().lower()
            if not mode_key or not isinstance(file_list, list):
                continue
            for name in file_list:
                name = str(name).strip()
                if not name:
                    continue

                wildcard_chars = ("*", "?", "[", "]")
                use_pattern_match = fuzzy or any(ch in name for ch in wildcard_chars)

                if use_pattern_match:
                    if not os.path.isdir(reports_dir):
                        continue
                    for f in os.listdir(reports_dir):
                        if ReportFileFinder._match_file_rule(f, name):
                            file_path = os.path.join(reports_dir, f)
                            key = (mode_key, file_path)
                            if key in seen:
                                continue
                            seen.add(key)
                            found_files.append({"file_path": file_path, "mode": mode_key})
                else:
                    # 精確路徑比對
                    file_path = os.path.join(reports_dir, name)
                    if os.path.exists(file_path):
                        key = (mode_key, file_path)
                        if key in seen:
                            continue
                        seen.add(key)
                        found_files.append({"file_path": file_path, "mode": mode_key})
        return found_files

    @staticmethod
    def find_stafile(reports_dir, sta_file):
        return ReportFileFinder._collect_files_by_mode(reports_dir, sta_file, fuzzy=False)

    @staticmethod
    def find_drvfile(reports_dir, drv_file):
        return ReportFileFinder._collect_files_by_mode(reports_dir, drv_file, fuzzy=True)

    @staticmethod
    def find_filepath(parser_path_list, version_name, sta_file, drv_file):
        sta_dict = {}
        drv_dict = {}

        if not parser_path_list:
            print("[BaseFlowControl] 提供的 parser_path 是空的。")
            return sta_dict, drv_dict

        base_path = parser_path_list[0]
        version_dir = os.path.join(base_path, version_name)

        if not os.path.exists(version_dir):
            print(f"[!] 找不到 Version 目錄: {version_dir}")
            return sta_dict, drv_dict

        print(f"[*] 開始掃描目錄: {version_dir}")
        for folder_name in os.listdir(version_dir):
            if folder_name and folder_name[0].isdigit() and "_" in folder_name:
                view_name = folder_name.split("_")[0]
                reports_dir = os.path.join(version_dir, folder_name, "reports")

                if os.path.isdir(reports_dir):
                    sta_files = ReportFileFinder.find_stafile(reports_dir, sta_file)
                    if sta_files:
                        if view_name not in sta_dict:
                            sta_dict[view_name] = []
                        sta_dict[view_name].extend(sta_files)

                    drv_files = ReportFileFinder.find_drvfile(reports_dir, drv_file)
                    if drv_files:
                        if view_name not in drv_dict:
                            drv_dict[view_name] = []
                        drv_dict[view_name].extend(drv_files)

        return sta_dict, drv_dict
