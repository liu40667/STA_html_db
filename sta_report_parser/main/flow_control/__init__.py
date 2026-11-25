from .PrimeTimeBaseFlow import PrimeTimeBaseFlow


def create_flow_control(
    report_type: str,
    block_mapping: dict,
    db_manager,
    sta_file=None,
    drv_file=None,
    critical_path_config=None,
):
    normalized = str(report_type or "").strip().lower()
    if normalized in ("primetime", "tempus"):
        from .TempusBaseFlow import TempusBaseFlow
        flow_type = TempusBaseFlow if normalized == "tempus" else PrimeTimeBaseFlow
        return flow_type(
            block_mapping,
            db_manager,
            sta_file,
            drv_file,
            critical_path_config=critical_path_config,
        )
    raise ValueError(f"不支援的 report_type: {report_type}")
