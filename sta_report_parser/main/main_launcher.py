import os
import json
import configparser
import sys
import logging
import time
from datetime import datetime

try:
    from .db.DBManager import DBManager
    from .flow_control import create_flow_control
except ImportError:
    from db.DBManager import DBManager
    from flow_control import create_flow_control

TEST_LOG_LEVEL = 25
logging.addLevelName(TEST_LOG_LEVEL, "test")


def log_test(message: str) -> None:
    logging.getLogger("TEST").log(TEST_LOG_LEVEL, message)


class StreamToLogger:
    def __init__(self, logger, log_level=logging.INFO):
        self.logger = logger
        self.log_level = log_level
    def write(self, buf):
        for line in buf.rstrip().splitlines():
            self.logger.log(self.log_level, line.rstrip())
    def flush(self):
        pass

def setup_logging():
    log_dir = os.path.abspath(
        os.path.join(os.path.dirname(__file__), "..", "logs")
    )
    os.makedirs(log_dir, exist_ok=True)
    log_filename = os.path.join(
        log_dir, datetime.now().strftime("%m%d_%H%M") + ".log"
    )
    
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s | %(levelname)s | %(message)s',
        handlers=[
            logging.FileHandler(log_filename, encoding='utf-8'),
            logging.StreamHandler(sys.__stdout__)
        ]
    )
    sys.stdout = StreamToLogger(logging.getLogger('STDOUT'), logging.INFO)
    sys.stderr = StreamToLogger(logging.getLogger('STDERR'), logging.ERROR)



class STAReportLauncher:
    """Orchestrates parsing flow and keeps timing-report data in memory."""

    @staticmethod
    def _default_init_ini_path():
        return os.path.abspath(
            os.path.join(os.path.dirname(__file__), "..", "init.ini")
        )

    @staticmethod
    def resolve_multi_parser_limits(v_limit, p_limit) -> tuple[int, int]:
        """
        Resolve version_limit and timing_path_limit dynamically based on CPU load if set to 'auto'.
        """
        if v_limit != "auto" and p_limit != "auto":
            return int(v_limit), int(p_limit)

        import os
        total_cores = os.cpu_count() or 1
        try:
            load_1min, _, _ = os.getloadavg()
        except (AttributeError, OSError):
            load_1min = 1.0 # fallback

        idle_cores = max(1.0, float(total_cores) - float(load_1min))
        
        # Capped at 64 total workers to prevent SQLite/NFS bottlenecks
        allocated_capacity = min(64, max(1, int(idle_cores * 0.5)))

        resolved_v = v_limit
        resolved_p = p_limit

        if v_limit != "auto" and p_limit == "auto":
            resolved_v = int(v_limit)
            resolved_p = max(1, allocated_capacity // resolved_v)
        elif v_limit == "auto" and p_limit != "auto":
            resolved_p = int(p_limit)
            resolved_v = max(1, allocated_capacity // resolved_p)
        else: # both are "auto"
            resolved_v = min(2, allocated_capacity)
            resolved_p = max(1, allocated_capacity // resolved_v)

        print(f"[STAReportLauncher] Detected CPU Cores = {total_cores}, 1-min Load Average = {load_1min:.2f}.")
        print(f"[STAReportLauncher] Auto-configured parallel limits:")
        print(f"                    multi_parser_version_limit = {resolved_v}")
        print(f"                    multi_parser_timing_path_limit = {resolved_p}")

        return resolved_v, resolved_p

    def __init__(self, init_ini_path=None, init_config=None):
        self.init_ini_path = init_ini_path or self._default_init_ini_path()
        self.init_config = init_config or self.load_init_config(self.init_ini_path)
        self.output_dir = self.init_config["output_dir"]
        self.db_output_path = self.init_config["db_output_path"]

    @staticmethod
    def _normalize_file_rule_map(rule_map, field_name: str, required_keys=None):
        if not isinstance(rule_map, dict):
            raise ValueError(f"{field_name} 必須是 dict[str, list[str]]")

        normalized = {}
        for mode_key, file_list in rule_map.items():
            mode = str(mode_key).strip().lower()
            if not mode:
                raise ValueError(f"{field_name} 的 key 不能是空字串")
            if not isinstance(file_list, list):
                raise ValueError(f"{field_name}[{mode}] 必須是 list")
            normalized_files = []
            for file_name in file_list:
                file_str = str(file_name).strip()
                if file_str:
                    normalized_files.append(file_str)
            normalized[mode] = normalized_files

        required = [str(k).strip().lower() for k in (required_keys or [])]
        missing = [k for k in required if k not in normalized]
        if missing:
            raise ValueError(f"{field_name} 缺少必要 key: {missing}")

        return normalized

    @staticmethod
    def _resolve_basic_info_section(config: configparser.ConfigParser) -> str:
        """Prefer [basic_info], keep backward compatibility with [parser]."""
        if config.has_section("basic_info"):
            return "basic_info"
        if config.has_section("parser"):
            return "parser"
        raise ValueError("init.ini 找不到 [basic_info] 或 [parser] 區段")

    @staticmethod
    def _parse_pattern_list(raw_key) -> list:
        """
        Accept:
        - '*MSRAM'
        - '["*MSRAM","*TSRAM"]'
        - '[*MSRAM,*TSRAM]'
        """
        key_text = str(raw_key).strip()
        if not key_text:
            return []

        if key_text.startswith("[") and key_text.endswith("]"):
            inner = key_text[1:-1].strip()
            if not inner:
                return []
            # Try strict JSON list first.
            try:
                parsed = json.loads(key_text)
            except json.JSONDecodeError:
                parsed = None
            if isinstance(parsed, list):
                result = []
                for item in parsed:
                    pattern = str(item).strip()
                    if pattern:
                        result.append(pattern)
                return result

            # Fallback for loose style: [*MSRAM,*TSRAM]
            result = []
            for token in inner.split(","):
                pattern = str(token).strip().strip('"').strip("'")
                if pattern:
                    result.append(pattern)
            return result

        return [key_text]

    @staticmethod
    def _normalize_category_rule_map(raw_rules, category_name: str):
        """
        Normalize threshold config into:
        {
            "<pattern>": <float_threshold>,
            ...
        }
        """
        if raw_rules in (None, ""):
            return {}
        if not isinstance(raw_rules, dict):
            raise ValueError(f"critical_path_finder.{category_name} 必須是 JSON dict")

        normalized = {}
        for raw_key, raw_value in raw_rules.items():
            patterns = STAReportLauncher._parse_pattern_list(raw_key)
            if not patterns:
                raise ValueError(
                    f"critical_path_finder.{category_name} 的 key 不能為空"
                )

            try:
                threshold = float(raw_value)
            except (TypeError, ValueError) as exc:
                raise ValueError(
                    f"critical_path_finder.{category_name} 的 value 需為數字: key={raw_key}, value={raw_value}"
                ) from exc
            if threshold <= 0:
                raise ValueError(
                    f"critical_path_finder.{category_name} 的 value 必須 > 0: key={raw_key}, value={raw_value}"
                )

            for pattern in patterns:
                normalized[pattern] = float(threshold)
        return normalized

    @staticmethod
    def _parse_positive_threshold(value, field_name: str, default_value: float):
        if value in (None, ""):
            return float(default_value)
        try:
            parsed = float(str(value).strip())
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{field_name} 必須是正數") from exc
        if parsed <= 0:
            raise ValueError(f"{field_name} 必須 > 0")
        return parsed

    @staticmethod
    def _parse_record_limit(value, field_name: str):
        """Return None for unlimited, otherwise a non-negative record limit."""
        text = str(value if value is not None else "all").strip().lower()
        if text == "all":
            return None
        try:
            parsed = int(text)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{field_name} 必須是非負整數或 'all'") from exc
        if parsed < 0:
            raise ValueError(f"{field_name} 必須是非負整數或 'all'")
        return parsed

    @staticmethod
    def load_init_config(init_ini_path):
        """Load launcher settings from init.ini."""
        config = configparser.ConfigParser()
        loaded_files = config.read(init_ini_path, encoding="utf-8")
        if not loaded_files:
            raise FileNotFoundError(f"找不到配置檔: {init_ini_path}")

        section = STAReportLauncher._resolve_basic_info_section(config)
        cpf_section = "critical_path_finder" if config.has_section("critical_path_finder") else None

        try:
            parser_path = json.loads(config.get(section, "parser_path"))
            block_list = json.loads(config.get(section, "block_list"))
            version_name = json.loads(config.get(section, "version_name"))
            sta_file = json.loads(
                config.get(
                    section,
                    "sta_file",
                    fallback='{"setup": ["all_violators_setup_clk_expanded.rpt.gz"], "hold": ["all_violators_hold_clk_expanded.rpt.gz"]}',
                )
            )
            drv_file = json.loads(config.get(section, "drv_file", fallback='{}'))
            sram_raw_text = (
                config.get(cpf_section, "sram", fallback="{}")
                if cpf_section
                else "{}"
            )
            ip_raw_text = (
                config.get(cpf_section, "ip", fallback="{}")
                if cpf_section
                else "{}"
            )
            std_cell_raw_text = (
                config.get(cpf_section, "std_cell", fallback="0.05")
                if cpf_section
                else "0.05"
            )
            sram_rules = STAReportLauncher._normalize_category_rule_map(
                json.loads(sram_raw_text),
                category_name="sram",
            )
            ip_rules = STAReportLauncher._normalize_category_rule_map(
                json.loads(ip_raw_text),
                category_name="ip",
            )
            std_cell_threshold = STAReportLauncher._parse_positive_threshold(
                std_cell_raw_text,
                field_name="critical_path_finder.std_cell",
                default_value=0.05,
            )
        except (configparser.Error, json.JSONDecodeError) as exc:
            raise ValueError(f"init.ini 解析失敗: {exc}") from exc

        report_type = config.get(section, "report_type", fallback="primetime").strip()
        output_dir = config.get(section, "output_dir", fallback="./output_html").strip()
        generate_html = config.getboolean(section, "generate_html", fallback=False)
        ini_dir = os.path.dirname(os.path.abspath(init_ini_path))
        if output_dir and not os.path.isabs(output_dir):
            output_dir = os.path.abspath(os.path.join(ini_dir, output_dir))
        drv_level2_rows_per_page = config.getint(section, "drv_level2_rows_per_page", fallback=5000)
        level3_rows_per_page = config.getint(section, "level3_rows_per_page", fallback=1000)
        if cpf_section:
            process_number = config.getint(
                cpf_section,
                "Process_Number",
                fallback=config.getint(section, "Process_Number", fallback=0),
            )
        else:
            process_number = config.getint(section, "Process_Number", fallback=0)

        timing_path_limit = STAReportLauncher._parse_record_limit(
            config.get(section, "timing_path_limit", fallback="all"),
            "timing_path_limit",
        )
        drv_max_violations_limit = STAReportLauncher._parse_record_limit(
            config.get(section, "drv_max_violations_limit", fallback="all"),
            "drv_max_violations_limit",
        )
        sqlite_wal_mode = config.get(section, "sqlite_wal_mode", fallback="true").strip().lower() == "true"
        v_limit_str = config.get(section, "multi_parser_version_limit", fallback="2").strip().lower()
        p_limit_str = config.get(section, "multi_parser_timing_path_limit", fallback="1").strip().lower()

        if v_limit_str == "auto":
            v_limit = "auto"
        else:
            try:
                v_limit = int(v_limit_str)
                if v_limit < 1:
                    raise ValueError
            except ValueError:
                raise ValueError("multi_parser_version_limit 必須是正整數或 'auto'")

        if p_limit_str == "auto":
            p_limit = "auto"
        else:
            try:
                p_limit = int(p_limit_str)
                if p_limit < 1:
                    raise ValueError
            except ValueError:
                raise ValueError("multi_parser_timing_path_limit 必須是正整數或 'auto'")

        multi_parser_version_limit, multi_parser_timing_path_limit = STAReportLauncher.resolve_multi_parser_limits(v_limit, p_limit)

        sta_file = STAReportLauncher._normalize_file_rule_map(
            sta_file,
            "sta_file",
            required_keys=[] if report_type.lower() == "tempus" else ["setup", "hold"],
        )
        if report_type.lower() == "tempus" and not any(
            sta_file.get(mode) for mode in ("setup", "hold")
        ):
            raise ValueError("Tempus sta_file 至少需要一個 setup 或 hold report")
        drv_file = STAReportLauncher._normalize_file_rule_map(drv_file, "drv_file")
        conflict_modes = set(drv_file.keys()) & {"setup", "hold"}
        if conflict_modes:
            raise ValueError(f"drv_file 的 key 不能使用 setup/hold: {sorted(conflict_modes)}")

        default_db_output_path = os.path.join(
            os.path.dirname(__file__),
            "output",
            "report.db",
        )
        db_output_path = config.get(section, "db_output_path", fallback=default_db_output_path).strip()
        if db_output_path and not os.path.isabs(db_output_path):
            db_output_path = os.path.abspath(os.path.join(ini_dir, db_output_path))

        if not isinstance(parser_path, list) or not parser_path:
            raise ValueError("parser_path 必須是 list")
        if not isinstance(block_list, dict):
            raise ValueError("block_list 必須是 dict")
        if not isinstance(version_name, list) or not version_name:
            raise ValueError("version_name 必須是 list")
        if not output_dir:
            raise ValueError("output_dir 不能為空")
        if not db_output_path:
            raise ValueError("db_output_path 不能為空")
        if not report_type:
            raise ValueError("report_type 不能為空")
        if drv_level2_rows_per_page <= 0:
            raise ValueError("drv_level2_rows_per_page 必須 > 0")
        if level3_rows_per_page <= 0:
            raise ValueError("level3_rows_per_page 必須 > 0")
        if process_number < 0:
            raise ValueError("Process_Number 必須 >= 0")
        # multi_parser limits are already validated and resolved above

        return {
            "parser_path": parser_path,
            "block_list": block_list,
            "version_name": version_name,
            "report_type": report_type,
            "output_dir": output_dir,
            "generate_html": generate_html,
            "db_output_path": db_output_path,
            "sta_file": sta_file,
            "drv_file": drv_file,
            "drv_level2_rows_per_page": drv_level2_rows_per_page,
            "level3_rows_per_page": level3_rows_per_page,
            "process_number": process_number,
            "timing_path_limit": timing_path_limit,
            "drv_max_violations_limit": drv_max_violations_limit,
            "critical_path_finder": {
                "sram": sram_rules,
                "ip": ip_rules,
                "std_cell": std_cell_threshold,
                "process_number": process_number,
                "multi_parser_version_limit": multi_parser_version_limit,
                "multi_parser_timing_path_limit": multi_parser_timing_path_limit,
                "sqlite_wal_mode": sqlite_wal_mode,
                "library_threshold": {
                    "sram": sram_rules,
                    "ip": ip_rules,
                    "std_cell": std_cell_threshold,
                },
            },
        }

    def _load_init_config(self):
        if self.init_config is None:
            self.init_config = self.load_init_config(self.init_ini_path)
        return self.init_config

    def run_process(self):
        """Parse reports and store them into DB directly."""
        test_total_start = time.perf_counter()
        print("Starting STA parser flow...")
        log_test("launcher_start")

        init_cfg = self._load_init_config()
        parser_path = init_cfg["parser_path"]
        block_list = init_cfg["block_list"]
        version_name = init_cfg["version_name"]
        report_type = init_cfg["report_type"]
        db_out_path = init_cfg["db_output_path"]
        sta_file = init_cfg["sta_file"]
        drv_file = init_cfg["drv_file"]
        process_number = int(init_cfg.get("process_number", 0))
        critical_path_config = init_cfg.get("critical_path_finder", {})
        generate_html = bool(init_cfg.get("generate_html", False))

        base_path = parser_path[0]
        available_versions = []
        for per_version_name in version_name:
            version_dir = os.path.join(base_path, per_version_name)
            if not os.path.isdir(version_dir):
                print(f"[STAReportLauncher] Warning: 目錄找不到 version: {per_version_name} ({version_dir})")
                continue
            available_versions.append(per_version_name)

        if not available_versions:
            print("[STAReportLauncher] 沒有可用的 version 資料夾，結束執行。")
            return

        db_out_dir = os.path.dirname(db_out_path) or "."
        os.makedirs(db_out_dir, exist_ok=True)
        db_manager = DBManager(db_out_path, enable_wal=critical_path_config.get("sqlite_wal_mode", True))

        timing_path_limit = init_cfg.get("timing_path_limit")

        version_plan = []
        for per_version_name in available_versions:
            version_id = db_manager.insert_or_get_version(
                per_version_name, base_path, process_number
            )
            version_plan.append({
                "version_name": per_version_name,
                "version_id": version_id,
            })

        flow_ctrl = create_flow_control(
            report_type,
            block_list,
            db_manager,
            sta_file,
            drv_file,
            critical_path_config=critical_path_config,
        )
        flow_ctrl.timing_path_limit = timing_path_limit
        flow_ctrl.drv_max_violations_limit = init_cfg.get("drv_max_violations_limit")
        test_parse_insert_start = time.perf_counter()
        log_test(
            "parser_insert_start "
            f"versions={len(version_plan)} db={db_out_path}"
        )
        flow_ctrl.run_process(parser_path, version_plan)
        test_parse_insert_elapsed = time.perf_counter() - test_parse_insert_start
        log_test(f"parser_insert_done elapsed={test_parse_insert_elapsed:.3f}s")

        # 方案四：在所有合併任務結束後，一次性批次高速構建大表索引
        db_manager.create_post_indexes()

        print("[STAReportLauncher] 所有 parser 皆已完成，開始執行 refresh_level_tables.sql 聚合資料...")
        test_refresh_start = time.perf_counter()
        log_test("refresh_level_tables_start")
        db_manager.execute_refresh_level_tables()
        test_refresh_elapsed = time.perf_counter() - test_refresh_start
        log_test(f"refresh_level_tables_done elapsed={test_refresh_elapsed:.3f}s")


        if not generate_html:
            print("[STAReportLauncher] 聚合完成，略過 HTML 報表產生。")
            log_test(f"launcher_done elapsed={time.perf_counter() - test_total_start:.3f}s")
            print("Parsing and DB generation done!")
            return

        print("[STAReportLauncher] 聚合完成，開始產生 HTML 報表...")
        test_html_start = time.perf_counter()
        log_test("html_generate_start")
        import sys
        sys.path.append(os.path.dirname(__file__))
        from gen_html import DBHTMLGenerator
        
        # We respect the origin output_dir meant for HTML files 
        generator = DBHTMLGenerator(self.output_dir, db_out_path)
        generator.report_type = report_type
        generator.drv_level2_rows_per_page = int(init_cfg["drv_level2_rows_per_page"])
        generator.level3_rows_per_page = int(init_cfg["level3_rows_per_page"])
        generator.generate_all()
        log_test(f"html_generate_done elapsed={time.perf_counter() - test_html_start:.3f}s")
        log_test(f"launcher_done elapsed={time.perf_counter() - test_total_start:.3f}s")

        print("Parsing, DB generation, and HTML generation done!")


if __name__ == "__main__":
    setup_logging()
    launcher = STAReportLauncher()
    launcher.run_process()
