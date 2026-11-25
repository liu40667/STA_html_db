"""Streaming parser for Tempus constraint/DRV summary reports."""
import gzip
import re

from ..base.DRV_BaseParser import DRV_BaseParser
from ..models.CapacitanceResult import CapacitanceResult
from ..models.MinPulseResult import MinPulseResult
from ..models.TransitionResult import TransitionResult


NUMBER = r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?"
SUMMARY_ROW = re.compile(
    rf"^\s*(?P<pin>\S+)\s+(?P<required>{NUMBER})\s+"
    rf"(?P<actual>{NUMBER})\s+(?P<slack>{NUMBER})"
    # Tempus appends a human-readable View column.  As with PrimeTime DRV,
    # database view_id comes from Flow Control, so trailing columns are ignored.
    rf"(?:\s+\S+)*\s*$"
)


class Tempus_DRVParser(DRV_BaseParser):
    report_type = "tempus"
    supported_modes = {"clock_transition", "data_transition", "capacitance", "min_pulse"}

    def __init__(self, block_mapping=None):
        self.block_mapping = block_mapping or {}

    @staticmethod
    def _rows(raw_text):
        for line in str(raw_text or "").splitlines():
            match = SUMMARY_ROW.match(line)
            if match:
                yield match.groupdict()

    def parse_transition(self, raw_text, transition_type):
        if transition_type not in ("clock_transition", "data_transition"):
            raise ValueError(f"Tempus: unsupported transition type {transition_type!r}")
        for nid, row in enumerate(self._rows(raw_text)):
            yield TransitionResult(
                transition_type=transition_type,
                nid=nid,
                drive_pin=None,
                drive_cell=None,
                violation_pin=row["pin"],
                violation_cell=None,
                max_tr=float(row["required"]),
                worst_tr=float(row["actual"]),
                slack=float(row["slack"]),
            )

    def parse_capacitance(self, raw_text):
        for cid, row in enumerate(self._rows(raw_text)):
            yield CapacitanceResult(
                cid=cid,
                pin=row["pin"],
                require_cap=float(row["required"]),
                actual_cap=float(row["actual"]),
                slack=float(row["slack"]),
            )

    def parse_min_pulse(self, raw_text):
        # Current Tempus corpus contains only the explicit no-violation marker.
        # A future non-empty format must be mapped from a real sample.
        return iter(())

    def parse_noise(self, raw_text, mode):
        raise ValueError("Tempus noise DRV rules are not implemented")

    def parse_double_switch(self, raw_text):
        raise ValueError("Tempus double-switch DRV rules are not implemented")

    @staticmethod
    def _open_report(path):
        return gzip.open(path, "rt", encoding="utf-8", errors="replace") if str(path).endswith(".gz") else open(path, "r", encoding="utf-8", errors="replace")

    def _block_id(self, pin, block_id_map):
        for name, keywords in self.block_mapping.items():
            if any(keyword in pin for keyword in keywords):
                return block_id_map.get(name, block_id_map.get("top"))
        return block_id_map.get("top")

    def parse_file(self, file_path, version_id=0, view_id=0, block_id_map=None,
                   db_manager=None, file_type_override="", block_timing_dict=None,
                   drv_max_violations_limit=None):
        del block_timing_dict
        mode = str(file_type_override or "").strip().lower()
        if mode not in self.supported_modes:
            raise ValueError(f"Tempus: unsupported DRV mode {mode!r}")
        if drv_max_violations_limit == 0:
            return {"count": 0, "mode": mode}
        if mode in ("clock_transition", "data_transition"):
            insert = db_manager.insert_clock_transition_bulk if mode == "clock_transition" else db_manager.insert_data_transition_bulk
        elif mode == "capacitance":
            insert = db_manager.insert_capacitance_bulk
        else:
            insert = db_manager.insert_min_pulse_bulk

        batch = []
        count = 0
        limit = (
            None
            if drv_max_violations_limit is None
            else int(drv_max_violations_limit)
        )
        with self._open_report(file_path) as stream:
            for line in stream:
                row = SUMMARY_ROW.match(line)
                if not row or mode == "min_pulse":
                    continue
                values = row.groupdict()
                if mode in ("clock_transition", "data_transition"):
                    model = TransitionResult(
                        mode, count, None, None, values["pin"], None,
                        float(values["required"]), float(values["actual"]),
                        float(values["slack"]),
                    )
                else:
                    model = CapacitanceResult(
                        count, values["pin"], float(values["required"]),
                        float(values["actual"]), float(values["slack"]),
                    )
                record = model.to_record()
                record.pop("transition_type", None)
                record.update(
                    version_id=version_id,
                    view_id=view_id,
                    block_id=self._block_id(values["pin"], block_id_map or {}),
                )
                batch.append(record)
                count += 1
                if len(batch) >= 5000:
                    insert(batch)
                    batch = []
                if limit is not None and count >= limit:
                    break
        if batch:
            insert(batch)
        return {"count": count, "mode": mode}
