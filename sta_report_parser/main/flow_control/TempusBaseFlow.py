from .BaseFlowControl import BaseFlowControl


class TempusBaseFlow(BaseFlowControl):
    """Use the shared report flow with Tempus-specific parser selection.

    The supplied Tempus tree uses the same <view>/reports layout and numeric
    view prefix. No clock-name or path-group assumptions are made here.
    """

    def __init__(self, block_mapping, db_manager, sta_file=None, drv_file=None, critical_path_config=None):
        if sta_file is None:
            sta_file = {"setup": ["all_violators_setup_full_clock.rpt", "all_violators_setup_full_clock.rpt.gz"]}
        if any(mode not in ("setup", "hold") and patterns for mode, patterns in sta_file.items()):
            raise ValueError("Tempus STA files must use setup or hold mode keys")
        supported_drv = {"clock_transition", "data_transition", "capacitance", "min_pulse"}
        unsupported = [mode for mode, patterns in (drv_file or {}).items()
                       if patterns and mode not in supported_drv]
        if unsupported:
            raise ValueError(f"Tempus DRV modes are not implemented: {sorted(unsupported)}")
        super().__init__(block_mapping, db_manager, sta_file, drv_file, critical_path_config)

    @staticmethod
    def _build_parser_by_type(parser_type, block_mapping, critical_path_config=None):
        parser_key = str(parser_type).upper()
        if parser_key == "STA":
            try:
                from ..parser_model.tempus.Tempus_STAParser import Tempus_STAParser
            except ImportError:
                from parser_model.tempus.Tempus_STAParser import Tempus_STAParser
            return Tempus_STAParser(block_mapping, critical_path_config)
        if parser_key == "DRV":
            try:
                from ..parser_model.tempus.Tempus_DRVParser import Tempus_DRVParser
            except ImportError:
                from parser_model.tempus.Tempus_DRVParser import Tempus_DRVParser
            return Tempus_DRVParser(block_mapping)
        raise ValueError(f"不支援的 parser_type: {parser_type}")
