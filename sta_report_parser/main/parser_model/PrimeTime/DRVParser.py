import re
import os
import logging
from ..BaseParser import BaseParser

class TransitionParser:
    def __init__(self):
        # 例如: "0 NID: 877 ..."，我們要把行首序號(0)當成 nid
        self.re_row_nid = re.compile(r"^\s*(\d+)\s+NID:\s+(\d+)")
        # 後備: 若行首序號不存在，才退回舊格式抓 NID 欄位
        self.re_nid = re.compile(r"NID:\s+(\d+)")
        self.re_worst_tr = re.compile(r"WORST_TR:\s+([-.\d]+)")
        self.re_max_tr = re.compile(r"MAX_TR:\s+([-.\d]+)")
        self.re_tran_slk = re.compile(r"tran_slk:\s+([-.\d]+)")
        self.re_drv_ref = re.compile(r"DRV_REF:\s+(\S+)")
        self.re_ref = re.compile(r"REF:\s+(\S+)")
        self.re_drv_n = re.compile(r"DRV_N:\s+(\S+)")
        self.re_pin = re.compile(r"PIN:\s+(\S+)")

    def run_process(self, line: str, version_id: int, view_id: int):
        row_nid_m = self.re_row_nid.search(line)
        if row_nid_m:
            nid = int(row_nid_m.group(1))
        else:
            nid_m = self.re_nid.search(line)
            if not nid_m:
                return None
            nid = int(nid_m.group(1))

        worst_tr = float(m.group(1)) if (m := self.re_worst_tr.search(line)) else 0.0
        max_tr = float(m.group(1)) if (m := self.re_max_tr.search(line)) else 0.0
        slack = float(m.group(1)) if (m := self.re_tran_slk.search(line)) else 0.0
        drive_cell = m.group(1) if (m := self.re_drv_ref.search(line)) else ""
        violation_cell = m.group(1) if (m := self.re_ref.search(line)) else ""
        drive_pin = m.group(1) if (m := self.re_drv_n.search(line)) else ""
        violation_pin = m.group(1) if (m := self.re_pin.search(line)) else ""

        return {
            "version_id": version_id,
            "view_id": view_id,
            "nid": nid,
            "drive_pin": drive_pin,
            "drive_cell": drive_cell,
            "violation_pin": violation_pin,
            "violation_cell": violation_cell,
            "max_tr": max_tr,
            "worst_tr": worst_tr,
            "slack": slack
        }

class CapacitanceParser:
    def __init__(self):
        self.cid_counter = 0
        # 匹配: Pin名稱 需求電容 實際電容 Slack (VIOLATED)
        self.re_line = re.compile(r"^\s*(\S+)\s+([-.\d]+)\s+([-.\d]+)\s+([-.\d]+)\s+\(VIOLATED\)")

    def run_process(self, line: str, version_id: int, view_id: int):
        match = self.re_line.search(line)
        if not match:
            return None
        
        pin = match.group(1)
        require_cap = float(match.group(2))
        actual_cap = float(match.group(3))
        slack = float(match.group(4))
        
        cid = self.cid_counter
        self.cid_counter += 1
        
        return {
            "version_id": version_id,
            "view_id": view_id,
            "cid": cid,
            "pin": pin,
            "require_cap": require_cap,
            "actual_cap": actual_cap,
            "slack": slack
        }

class MinPulseParser:
    def __init__(self):
        self.id_counter = 0
        # Example:
        # PIN (low)   0.2391  -0.0470  -0.2861 (VIOLATED) vsp_clk_in
        self.re_line = re.compile(
            r"^\s*(?P<pin>.+?)\s+"
            r"(?P<require>[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?)\s+"
            r"(?P<actual>[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?)\s+"
            r"(?P<slack>[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?)\s+"
            r"\(VIOLATED\)\s+"
            r"(?P<clock>\S+)\s*$"
        )

    def run_process(self, line: str, version_id: int, view_id: int):
        match = self.re_line.search(line)
        if not match:
            return None

        row_id = self.id_counter
        self.id_counter += 1

        return {
            "version_id": version_id,
            "view_id": view_id,
            "id": row_id,
            "pin": match.group("pin"),
            "require_pulse_width": float(match.group("require")),
            "actual_pulse_width": float(match.group("actual")),
            "slack": float(match.group("slack")),
            "clock": match.group("clock"),
        }

class NoiseParser:
    def __init__(self):
        self.nid_counter = 0
        self.current_region = ""
        self.current_noise = None
        self.current_aggressors = []
        self.last_agg_net = ""
        self.collecting_aggressors = False
        
        # Regexes
        self.re_region = re.compile(r"noise_region:\s+(\S+)")
        self.re_pin_net = re.compile(r"^\s*(\S+)\s+\((\S+)\)")
        self.re_agg_vals = re.compile(r"^\s*([-.\d]+)\s+([-.\d]+)$")
        self.re_total = re.compile(r"^\s*Total:\s+([-.\d]+)\s+([-.\d]+)\s+([-.\d%]+)")

    def process_line(self, line: str, version_id: int, view_id: int, mode_label: str):
        line_clean = line.strip()
        if not line_clean:
            return None

        # Region切換
        m_reg = self.re_region.search(line)
        if m_reg:
            self.current_region = m_reg.group(1)
            return None

        # 遇到 Total：區塊結束
        m_tot = self.re_total.search(line)
        if m_tot and self.current_noise:
            total_width = float(m_tot.group(1))
            total_height = float(m_tot.group(2))
            slack_str = m_tot.group(3).replace('%', '').strip()

            self.current_noise.update({
                "width": total_width,
                "height": total_height,
                "slack": slack_str
            })
            
            result = (self.current_noise, self.current_aggressors)
            
            # 重置狀態
            self.current_noise = None
            self.current_aggressors = []
            self.collecting_aggressors = False
            return result

        # 遇到 Pin (Net)：區塊開始
        m_pn = self.re_pin_net.search(line)
        if m_pn:
            self.nid_counter += 1
            self.current_noise = {
                "version_id": version_id,
                "view_id": view_id,
                "nid": self.nid_counter,
                "mode": mode_label,
                "noise_region": self.current_region,
                "pin": m_pn.group(1),
                "net": m_pn.group(2),
            }
            self.current_aggressors = []
            self.collecting_aggressors = False
            return None

        # 遇到 Aggressors 標題
        if "Aggressors:" in line:
            self.collecting_aggressors = True
            return None

        # 處理 Aggressors 清單
        if self.collecting_aggressors and self.current_noise:
            m_av = self.re_agg_vals.search(line)
            if m_av:
                if self.last_agg_net:
                    self.current_aggressors.append({
                        "version_id": version_id,
                        "view_id": view_id,
                        "mode": mode_label,
                        "nid": self.current_noise["nid"],
                        "agg_net": self.last_agg_net,
                        "width": float(m_av.group(1)),
                        "height": float(m_av.group(2))
                    })
                    self.last_agg_net = ""
                return None
            
            # 必須是有效的字串行（排除分隔線與表頭）
            if line_clean and not line_clean.startswith("-") and not line_clean.startswith("Pin"):
                self.last_agg_net = line_clean
        
        return None

class DoubleSwitchParser:
    def __init__(self):
        # Regex to match the data columns
        # Victim Net | Direction | Actual Bump | Required Bump | Slack
        self.re_data = re.compile(r"^\s*(\S+)\s+(\S+)\s+([-.\d]+)\s+([-.\d]+)\s+([-.\d]+)")

    def process_line(self, line: str, version_id: int, view_id: int):
        line_clean = line.strip()
        if not line_clean or line_clean.startswith("~") or "Victim" in line_clean:
            return None
            
        m = self.re_data.search(line)
        if m:
            return {
                "version_id": version_id,
                "view_id": view_id,
                "victim_net": m.group(1),
                "switch_direction": m.group(2),
                "actual_bump_height": float(m.group(3)),
                "required_bump_height": float(m.group(4)),
                "double_switch_slack": float(m.group(5))
            }
        return None

class DRVParser(BaseParser):
    """Parses various Design Rule Violation (DRV) reports."""
    
    def __init__(self, block_mapping=None):
        # Regex generators for common formats
        self.block_mapping = block_mapping or {}
        self.re_cap = re.compile(r"Capacitance:\s+(\d+)")
        self.re_slack = re.compile(r"Slack:\s+([-\d\.]+)")

    def get_block_name(self, driven_pin: str) -> str:
        """依據 driven pin (DRV_N) 對應 block_list，找不到就歸 top。"""
        pin = str(driven_pin or "")
        for b_name, keywords in self.block_mapping.items():
            if not isinstance(keywords, list):
                keywords = [keywords]
            for kw in keywords:
                kw_str = str(kw).strip()
                if kw_str and kw_str in pin:
                    return b_name
        return "top"

    def parse_capacitance(self, raw_text):
        """Parses capacitance.tcl equivalent reports."""
        counts = self.re_cap.findall(raw_text)
        return {"type": "Capacitance", "violations": sum(map(int, counts)) if counts else 0}

    def parse_noise(self, raw_text):
        """Parses noise.tcl reports (WNS/CNT)."""
        match = self.re_slack.search(raw_text)
        slack = float(match.group(1)) if match else 0.0
        return {"type": "Noise", "wns": slack, "violations": 1 if slack < 0 else 0}

    def parse_si_reports(self, raw_text):
        """Handles double_switch_si.tcl results."""
        return {"type": "SI", "violations": len(re.findall(r"SI_Violation", raw_text))}

    def parse_generic_drv(self, drv_type, raw_text):
        """Generic parser for non_ck_cell, not_annotated, etc."""
        lines = [line for line in raw_text.splitlines() if line.strip() and not line.startswith('#')]
        return {"type": drv_type, "violations": len(lines)}

    def parse_file(self, file_path, version_id=0, view_id=0, block_id_map=None, db_manager=None, file_type_override="", block_timing_dict=None, drv_max_violations_limit=None):
        """
        統一介面。現在支援使用 db_manager 直接注入批量資料。
        """
        import gzip

        def open_report_text(path: str):
            if path.endswith(".gz"):
                try:
                    with gzip.open(path, "rt", encoding="utf-8", errors="ignore") as f_test:
                        f_test.readline()
                    return gzip.open(path, "rt", encoding="utf-8", errors="ignore")
                except gzip.BadGzipFile:
                    pass
            return open(path, "r", encoding="utf-8", errors="ignore")

        mode = str(file_type_override).strip().lower()
        if drv_max_violations_limit == 0:
            return {"count": 0, "mode": mode}

        if mode in ("clock_transition", "data_transition") and db_manager:
            transition_parser = TransitionParser()
            batch = []
            BATCH_SIZE = 5000
            count = 0
            try:
                with open_report_text(file_path) as f:
                    for line in f:
                        if "NID:" in line:
                            data = transition_parser.run_process(line, version_id, view_id)
                            if data:
                                block_name = self.get_block_name(data.get("drive_pin", ""))
                                block_id = None
                                if isinstance(block_id_map, dict):
                                    block_id = block_id_map.get(block_name, block_id_map.get("top"))
                                data["block_id"] = block_id
                                batch.append(data)
                                count += 1
                                if drv_max_violations_limit is not None and count >= drv_max_violations_limit:
                                    break
                            if len(batch) >= BATCH_SIZE:
                                if mode == "clock_transition":
                                    db_manager.insert_clock_transition_bulk(batch)
                                else:
                                    db_manager.insert_data_transition_bulk(batch)
                                batch = []
                if batch:
                    if mode == "clock_transition":
                        db_manager.insert_clock_transition_bulk(batch)
                    else:
                        db_manager.insert_data_transition_bulk(batch)
            except Exception as e:
                logging.exception(f"[DRVParser] 解析 Transition 檔案失敗 {file_path}: {e}")
            return {}

        elif mode == "capacitance" and db_manager:
            cap_parser = CapacitanceParser()
            batch = []
            BATCH_SIZE = 5000
            count = 0
            try:
                with open_report_text(file_path) as f:
                    for line in f:
                        data = cap_parser.run_process(line, version_id, view_id)
                        if data:
                            # 判定 Block ID
                            block_name = self.get_block_name(data.get("pin", ""))
                            block_id = None
                            if isinstance(block_id_map, dict):
                                block_id = block_id_map.get(block_name, block_id_map.get("top"))
                            data["block_id"] = block_id
                            
                            batch.append(data)
                            count += 1
                            if drv_max_violations_limit is not None and count >= drv_max_violations_limit:
                                break
                            if len(batch) >= BATCH_SIZE:
                                db_manager.insert_capacitance_bulk(batch)
                                batch = []
                if batch:
                    db_manager.insert_capacitance_bulk(batch)
            except Exception as e:
                logging.exception(f"[DRVParser] 解析 Capacitance 檔案失敗 {file_path}: {e}")
            return {}

        elif mode == "min_pulse" and db_manager:
            min_pulse_parser = MinPulseParser()
            batch = []
            BATCH_SIZE = 5000
            count = 0
            try:
                with open_report_text(file_path) as f:
                    for line in f:
                        data = min_pulse_parser.run_process(line, version_id, view_id)
                        if data:
                            block_name = self.get_block_name(data.get("pin", ""))
                            block_id = None
                            if isinstance(block_id_map, dict):
                                block_id = block_id_map.get(block_name, block_id_map.get("top"))
                            data["block_id"] = block_id

                            batch.append(data)
                            count += 1
                            if drv_max_violations_limit is not None and count >= drv_max_violations_limit:
                                break
                            if len(batch) >= BATCH_SIZE:
                                db_manager.insert_min_pulse_bulk(batch)
                                batch = []
                if batch:
                    db_manager.insert_min_pulse_bulk(batch)
            except Exception as e:
                logging.exception(f"[DRVParser] 解析 Min Pulse 檔案失敗 {file_path}: {e}")
            return {}

        elif mode in ("noise_at_source", "noise_at_endpoint") and db_manager:
            noise_parser = NoiseParser()
            noise_batch = []
            agg_batch = []
            BATCH_SIZE = 1000 # Noise 資料量大，Batch 設小一點點
            count = 0
            try:
                with open_report_text(file_path) as f:
                    for line in f:
                        parsed = noise_parser.process_line(line, version_id, view_id, mode)
                        if parsed:
                            noise_data, agg_list = parsed
                            # 判定 Block ID
                            block_name = self.get_block_name(noise_data.get("pin", ""))
                            block_id = None
                            if isinstance(block_id_map, dict):
                                block_id = block_id_map.get(block_name, block_id_map.get("top"))
                            noise_data["block_id"] = block_id
                            
                            noise_batch.append(noise_data)
                            agg_batch.extend(agg_list)
                            count += 1
                            if drv_max_violations_limit is not None and count >= drv_max_violations_limit:
                                break
                            if len(noise_batch) >= BATCH_SIZE:
                                db_manager.insert_noise_bulk(noise_batch)
                                db_manager.insert_noise_detail_bulk(agg_batch)
                                noise_batch = []
                                agg_batch = []
                if noise_batch:
                    db_manager.insert_noise_bulk(noise_batch)
                if agg_batch:
                    db_manager.insert_noise_detail_bulk(agg_batch)
            except Exception as e:
                logging.exception(f"[DRVParser] 解析 Noise 檔案失敗 {file_path}: {e}")
            return {}

        elif mode == "double_switch_si" and db_manager:
            ds_parser = DoubleSwitchParser()
            batch = []
            BATCH_SIZE = 2000
            
            def run_parse(file_handle):
                nonlocal batch
                count = 0
                for line in file_handle:
                    if isinstance(line, bytes):
                        line = line.decode('utf-8', errors='ignore')
                    data = ds_parser.process_line(line, version_id, view_id)
                    if data:
                        # Block ID determination
                        block_name = self.get_block_name(data.get("victim_net", ""))
                        block_id = None
                        if isinstance(block_id_map, dict):
                            block_id = block_id_map.get(block_name, block_id_map.get("top"))
                        data["block_id"] = block_id
                        
                        batch.append(data)
                        count += 1
                        if drv_max_violations_limit is not None and count >= drv_max_violations_limit:
                            break
                        if len(batch) >= BATCH_SIZE:
                            db_manager.insert_double_switch_si_bulk(batch)
                            batch = []

            try:
                # Try as Gzip first
                ext = os.path.splitext(file_path)[1].lower()
                if ext == ".gz":
                    import gzip
                    try:
                        with gzip.open(file_path, "rb") as f:
                            run_parse(f)
                    except Exception:
                        # Fallback to normal text
                        with open(file_path, "r", encoding="utf-8", errors='ignore') as f:
                            run_parse(f)
                else:
                    with open(file_path, "r", encoding="utf-8", errors='ignore') as f:
                        run_parse(f)
                        
                if batch:
                    db_manager.insert_double_switch_si_bulk(batch)
            except Exception as e:
                logging.exception(f"[DRVParser] 解析 Double Switch SI 檔案失敗 {file_path}: {e}")
            return {}

        # Fallback to legacy single file blob read
        if block_timing_dict is None:
            block_timing_dict = {}

        try:
            with open_report_text(file_path) as f:
                raw_text = f.read()
        except Exception as e:
            logging.exception(f"[DRVParser] 讀取檔案失敗 {file_path}: {e}")
            return block_timing_dict

        file_name = os.path.basename(file_path).lower()
        if "capacitance" in file_name:
            parsed = self.parse_capacitance(raw_text)
        elif "noise" in file_name:
            parsed = self.parse_noise(raw_text)
        elif "si" in file_name:
            parsed = self.parse_si_reports(raw_text)
        else:
            parsed = self.parse_generic_drv(os.path.basename(file_path), raw_text)

        block_timing_dict[os.path.basename(file_path)] = parsed
        return block_timing_dict
