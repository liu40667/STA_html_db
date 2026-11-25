import gzip
import logging
from typing import Iterable

from ..base.DRV_BaseParser import DRV_BaseParser
from ..models.CapacitanceResult import CapacitanceResult
from ..models.MinPulseResult import MinPulseResult
from ..models.NoiseResult import NoiseAggressorResult, NoiseResult
from ..models.TransitionResult import TransitionResult
from .DRVParser import (
    CapacitanceParser,
    DoubleSwitchParser,
    DRVParser as LegacyPrimeTimeDRVParser,
    MinPulseParser,
    NoiseParser,
    TransitionParser,
)


class PrimeTime_DRVParser(DRV_BaseParser):
    """PrimeTime DRV implementation of the canonical result contracts."""

    report_type = "primetime"

    def __init__(self, block_mapping=None):
        self.legacy = LegacyPrimeTimeDRVParser(block_mapping)

    def parse_transition(self, raw_text: str, transition_type: str) -> Iterable[TransitionResult]:
        parser = TransitionParser()
        for line in str(raw_text or "").splitlines():
            if "NID:" not in line:
                continue
            row = parser.run_process(line, 0, 0)
            if row:
                yield TransitionResult(
                    transition_type=transition_type,
                    nid=row["nid"],
                    drive_pin=row["drive_pin"],
                    drive_cell=row["drive_cell"],
                    violation_pin=row["violation_pin"],
                    violation_cell=row["violation_cell"],
                    max_tr=row["max_tr"],
                    worst_tr=row["worst_tr"],
                    slack=row["slack"],
                )

    def parse_capacitance(self, raw_text: str) -> Iterable[CapacitanceResult]:
        parser = CapacitanceParser()
        for line in str(raw_text or "").splitlines():
            row = parser.run_process(line, 0, 0)
            if row:
                yield CapacitanceResult(
                    cid=row["cid"],
                    pin=row["pin"],
                    require_cap=row["require_cap"],
                    actual_cap=row["actual_cap"],
                    slack=row["slack"],
                )

    def parse_min_pulse(self, raw_text: str) -> Iterable[MinPulseResult]:
        parser = MinPulseParser()
        for line in str(raw_text or "").splitlines():
            row = parser.run_process(line, 0, 0)
            if row:
                yield MinPulseResult(
                    row_id=row["id"],
                    pin=row["pin"],
                    require_pulse_width=row["require_pulse_width"],
                    actual_pulse_width=row["actual_pulse_width"],
                    slack=row["slack"],
                    clock=row["clock"],
                )

    def parse_noise(self, raw_text: str, mode: str) -> Iterable[NoiseResult]:
        parser = NoiseParser()
        for line in str(raw_text or "").splitlines():
            parsed = parser.process_line(line, 0, 0, mode)
            if not parsed:
                continue
            row, aggressors = parsed
            yield NoiseResult(
                nid=row["nid"],
                mode=row["mode"],
                noise_region=row["noise_region"],
                pin=row["pin"],
                net=row["net"],
                width=row["width"],
                height=row["height"],
                slack=float(row["slack"]),
                aggressors=[
                    NoiseAggressorResult(
                        agg_net=agg["agg_net"],
                        width=agg["width"],
                        height=agg["height"],
                    )
                    for agg in aggressors
                ],
            )

    def parse_double_switch(self, raw_text: str) -> Iterable[dict]:
        parser = DoubleSwitchParser()
        for line in str(raw_text or "").splitlines():
            row = parser.process_line(line, 0, 0)
            if row:
                row.pop("version_id", None)
                row.pop("view_id", None)
                yield row

    def parse_file(self, file_path, *args, **kwargs):
        return self._parse_file(file_path, *args, **kwargs)

    @staticmethod
    def _open_report(file_path):
        if str(file_path).endswith(".gz"):
            try:
                with gzip.open(file_path, "rt", encoding="utf-8", errors="ignore") as probe:
                    probe.readline()
                return gzip.open(file_path, "rt", encoding="utf-8", errors="ignore")
            except gzip.BadGzipFile:
                pass
        return open(file_path, "r", encoding="utf-8", errors="ignore")

    def _block_id(self, value, block_id_map):
        block_name = self.legacy.get_block_name(value)
        if not isinstance(block_id_map, dict):
            return None
        return block_id_map.get(block_name, block_id_map.get("top"))

    @staticmethod
    def _with_context(record, version_id, view_id, block_id):
        record.update(version_id=version_id, view_id=view_id, block_id=block_id)
        return record

    def _parse_file(
        self,
        file_path,
        version_id=0,
        view_id=0,
        block_id_map=None,
        db_manager=None,
        file_type_override="",
        block_timing_dict=None,
        drv_max_violations_limit=None,
    ):
        mode = str(file_type_override or "").strip().lower()
        if drv_max_violations_limit == 0:
            return {"count": 0, "mode": mode}
        if not db_manager:
            return self.legacy.parse_file(
                file_path, version_id, view_id, block_id_map, db_manager,
                file_type_override, block_timing_dict, drv_max_violations_limit,
            )
        try:
            if mode in ("clock_transition", "data_transition"):
                return self._parse_transition_file(
                    file_path, mode, version_id, view_id, block_id_map,
                    db_manager, drv_max_violations_limit,
                )
            if mode == "capacitance":
                return self._parse_capacitance_file(
                    file_path, version_id, view_id, block_id_map,
                    db_manager, drv_max_violations_limit,
                )
            if mode == "min_pulse":
                return self._parse_min_pulse_file(
                    file_path, version_id, view_id, block_id_map,
                    db_manager, drv_max_violations_limit,
                )
            if mode in ("noise_at_source", "noise_at_endpoint"):
                return self._parse_noise_file(
                    file_path, mode, version_id, view_id, block_id_map,
                    db_manager, drv_max_violations_limit,
                )
            if mode == "double_switch_si":
                return self._parse_double_switch_file(
                    file_path, version_id, view_id, block_id_map,
                    db_manager, drv_max_violations_limit,
                )
        except Exception as exc:
            logging.exception("[PrimeTime_DRVParser] 解析 %s 檔案失敗 %s: %s", mode, file_path, exc)
        return {}

    def _parse_transition_file(self, path, mode, version_id, view_id, block_map, db, limit):
        parser = TransitionParser()
        batch = []
        count = 0
        insert = db.insert_clock_transition_bulk if mode == "clock_transition" else db.insert_data_transition_bulk
        with self._open_report(path) as report:
            for line in report:
                row = parser.run_process(line, version_id, view_id) if "NID:" in line else None
                if not row:
                    continue
                model = TransitionResult(
                    mode, row["nid"], row["drive_pin"], row["drive_cell"],
                    row["violation_pin"], row["violation_cell"], row["max_tr"],
                    row["worst_tr"], row["slack"],
                )
                record = model.to_record()
                record.pop("transition_type")
                batch.append(self._with_context(record, version_id, view_id, self._block_id(model.drive_pin, block_map)))
                count += 1
                if len(batch) >= 5000:
                    insert(batch); batch = []
                if limit is not None and count >= limit:
                    break
        if batch:
            insert(batch)
        return {}

    def _parse_capacitance_file(self, path, version_id, view_id, block_map, db, limit):
        parser = CapacitanceParser(); batch = []; count = 0
        with self._open_report(path) as report:
            for line in report:
                row = parser.run_process(line, version_id, view_id)
                if not row:
                    continue
                model = CapacitanceResult(row["cid"], row["pin"], row["require_cap"], row["actual_cap"], row["slack"])
                batch.append(self._with_context(model.to_record(), version_id, view_id, self._block_id(model.pin, block_map)))
                count += 1
                if len(batch) >= 5000:
                    db.insert_capacitance_bulk(batch); batch = []
                if limit is not None and count >= limit:
                    break
        if batch:
            db.insert_capacitance_bulk(batch)
        return {}

    def _parse_min_pulse_file(self, path, version_id, view_id, block_map, db, limit):
        parser = MinPulseParser(); batch = []; count = 0
        with self._open_report(path) as report:
            for line in report:
                row = parser.run_process(line, version_id, view_id)
                if not row:
                    continue
                model = MinPulseResult(row["id"], row["pin"], row["require_pulse_width"], row["actual_pulse_width"], row["slack"], row["clock"])
                batch.append(self._with_context(model.to_record(), version_id, view_id, self._block_id(model.pin, block_map)))
                count += 1
                if len(batch) >= 5000:
                    db.insert_min_pulse_bulk(batch); batch = []
                if limit is not None and count >= limit:
                    break
        if batch:
            db.insert_min_pulse_bulk(batch)
        return {}

    def _parse_noise_file(self, path, mode, version_id, view_id, block_map, db, limit):
        parser = NoiseParser(); noise_batch = []; agg_batch = []; count = 0
        with self._open_report(path) as report:
            for line in report:
                parsed = parser.process_line(line, version_id, view_id, mode)
                if not parsed:
                    continue
                row, aggressors = parsed
                model = NoiseResult(
                    row["nid"], row["mode"], row["noise_region"], row["pin"],
                    row["net"], row["width"], row["height"], float(row["slack"]),
                    [NoiseAggressorResult(a["agg_net"], a["width"], a["height"]) for a in aggressors],
                )
                record = model.to_record(); model_aggressors = record.pop("aggressors")
                noise_batch.append(self._with_context(record, version_id, view_id, self._block_id(model.pin, block_map)))
                for agg in model_aggressors:
                    agg.update(version_id=version_id, view_id=view_id, mode=mode, nid=model.nid)
                    agg_batch.append(agg)
                count += 1
                if len(noise_batch) >= 1000:
                    db.insert_noise_bulk(noise_batch); db.insert_noise_detail_bulk(agg_batch)
                    noise_batch = []; agg_batch = []
                if limit is not None and count >= limit:
                    break
        if noise_batch:
            db.insert_noise_bulk(noise_batch)
        if agg_batch:
            db.insert_noise_detail_bulk(agg_batch)
        return {}

    def _parse_double_switch_file(self, path, version_id, view_id, block_map, db, limit):
        parser = DoubleSwitchParser(); batch = []; count = 0
        with self._open_report(path) as report:
            for line in report:
                row = parser.process_line(line, version_id, view_id)
                if not row:
                    continue
                row["block_id"] = self._block_id(row["victim_net"], block_map)
                batch.append(row); count += 1
                if len(batch) >= 2000:
                    db.insert_double_switch_si_bulk(batch); batch = []
                if limit is not None and count >= limit:
                    break
        if batch:
            db.insert_double_switch_si_bulk(batch)
        return {}
