from .BaseFlowControl import BaseFlowControl


class PrimeTimeBaseFlow(BaseFlowControl):
    """PrimeTime-specific parser selection on the shared report flow."""

    @staticmethod
    def _build_parser_by_type(parser_type: str, block_mapping: dict,
                              critical_path_config=None):
        parser_key = str(parser_type).upper()
        if parser_key == "STA":
            try:
                from ..parser_model.PrimeTime.PrimeTime_STAParser import PrimeTime_STAParser
            except ImportError:
                from parser_model.PrimeTime.PrimeTime_STAParser import PrimeTime_STAParser
            return PrimeTime_STAParser(
                block_mapping,
                critical_path_config=critical_path_config,
            )
        if parser_key == "DRV":
            try:
                from ..parser_model.PrimeTime.PrimeTime_DRVParser import PrimeTime_DRVParser
            except ImportError:
                from parser_model.PrimeTime.PrimeTime_DRVParser import PrimeTime_DRVParser
            return PrimeTime_DRVParser(block_mapping)
        raise ValueError(f"不支援的 parser_type: {parser_type}")
