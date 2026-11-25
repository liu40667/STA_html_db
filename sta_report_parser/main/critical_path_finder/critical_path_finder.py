import re
import zlib
from abc import ABC, abstractmethod


class critical_path_finder(ABC):
    """
    Central dispatcher for all critical-path checks.
    Add new checkers here as more flags are introduced.
    """

    def __init__(self):
        super().__init__()

    @staticmethod
    def build_display_text(raw_timing_path: str) -> str:
        """
        Build the canonical Level4 display text.
        This should be shared by HTML rendering and checker logic so line mapping stays consistent.
        """
        if isinstance(raw_timing_path, bytes):
            raw_timing_path = zlib.decompress(raw_timing_path).decode('utf-8')
        text = str(raw_timing_path or "").replace("\r\n", "\n").replace("\r", "\n")
        cleaned_lines = []
        for line in text.split("\n"):
            cleaned = re.sub(r"\\+\s*$", "", line).rstrip()
            if not cleaned:
                if cleaned_lines and cleaned_lines[-1] != "":
                    cleaned_lines.append("")
                continue
            cleaned_lines.append(cleaned)

        # Keep a visual separator between arrival summary and capture clock section
        # even if upstream sanitization has collapsed the original blank line.
        normalized_lines = []
        total = len(cleaned_lines)
        for idx, line in enumerate(cleaned_lines):
            normalized_lines.append(line)
            if not line.lower().startswith("data arrival time"):
                continue
            if idx + 1 >= total:
                continue
            next_line = cleaned_lines[idx + 1]
            if next_line == "":
                continue
            if next_line.lstrip().lower().startswith("clock "):
                normalized_lines.append("")
        return "\n".join(normalized_lines)

    def _on_setup_at_same_cycle_true(self, context=None):
        """
        TODO: [在此描述執行動作]
        This hook returns action metadata. Rendering/DOM behavior should
        be handled by Level4 frontend script, not in this backend checker.
        """
        _ = context
        return {
            "id": "setup_at_same_cycle",
            "type": "toggle_highlight_lines",
            "targets": [],
            "style": "green",
            "label": "setup_at_same_cycle",
        }

    def _on_helf_cycle_path_true(self, context=None):
        """
        TODO: [在此描述執行動作]
        This hook returns action metadata. Rendering/DOM behavior should
        be handled by Level4 frontend script, not in this backend checker.
        """
        _ = context
        return {
            "id": "helf_cycle_path",
            "type": "toggle_highlight_lines",
            "targets": [],
            "style": "brown",
            "label": "helf_cycle_path",
        }

    def _on_hold_at_different_cycle_true(self, context=None):
        """
        TODO: [在此描述執行動作]
        This hook returns action metadata. Rendering/DOM behavior should
        be handled by Level4 frontend script, not in this backend checker.
        """
        _ = context
        return {
            "id": "hold_at_different_cycle",
            "type": "toggle_highlight_lines",
            "targets": [],
            "style": "green",
            "label": "hold_at_different_cycle",
        }

    def _on_different_clock_source_true(self, context=None):
        """
        TODO: [在此描述執行動作]
        This hook returns action metadata. Rendering/DOM behavior should
        be handled by Level4 frontend script, not in this backend checker.
        """
        _ = context
        return {
            "id": "different_clock_source",
            "type": "toggle_highlight_lines",
            "targets": [],
            "style": "green",
            "label": "different_clock_source",
        }

    def _on_latest_common_point_true(self, context=None):
        """
        TODO: [在此描述執行動作]
        This hook returns action metadata. Rendering/DOM behavior should
        be handled by Level4 frontend script, not in this backend checker.
        """
        _ = context
        return {
            "id": "latest_common_point",
            "type": "toggle_highlight_lines",
            "targets": [],
            "style": "violet",
            "label": "latest_common_point",
        }

    def _on_cell_delay_true(self, context=None):
        """
        TODO: [在此描述執行動作]
        This hook returns action metadata. Rendering/DOM behavior should
        be handled by Level4 frontend script, not in this backend checker.
        """
        _ = context
        return {
            "id": "cell_delay",
            "type": "toggle_highlight_lines",
            "targets": [],
            "style": "emerald",
            "label": "cell_delay",
        }

    def _on_transition_delay_true(self, context=None):
        """
        TODO: [在此描述執行動作]
        This hook returns action metadata. Rendering/DOM behavior should
        be handled by Level4 frontend script, not in this backend checker.
        """
        _ = context
        return {
            "id": "transition_delay",
            "type": "toggle_highlight_lines",
            "targets": [],
            "style": "indigo",
            "label": "transition_delay",
        }

    def _on_large_fanout_true(self, context=None):
        """
        TODO: [在此描述執行動作]
        This hook returns action metadata. Rendering/DOM behavior should
        be handled by Level4 frontend script, not in this backend checker.
        """
        _ = context
        return {
            "id": "large_fanout",
            "type": "toggle_highlight_lines",
            "targets": [],
            "style": "magenta",
            "label": "large_fanout",
        }

    def _on_large_cap_true(self, context=None):
        """
        TODO: [在此描述執行動作]
        This hook returns action metadata. Rendering/DOM behavior should
        be handled by Level4 frontend script, not in this backend checker.
        """
        _ = context
        return {
            "id": "large_cap",
            "type": "toggle_highlight_lines",
            "targets": [],
            "style": "olive",
            "label": "large_cap",
        }

    def _on_large_uncertainty_true(self, context=None):
        """
        TODO: [在此描述執行動作]
        This hook returns action metadata. Rendering/DOM behavior should
        be handled by Level4 frontend script, not in this backend checker.
        """
        _ = context
        return {
            "id": "large_uncertainty",
            "type": "toggle_highlight_lines",
            "targets": [],
            "style": "crimson",
            "label": "large_uncertainty",
        }

    def _on_IO_delay_true(self, context=None):
        """
        TODO: [在此描述執行動作]
        This hook returns action metadata. Rendering/DOM behavior should
        be handled by Level4 frontend script, not in this backend checker.
        """
        _ = context
        return {
            "id": "IO_delay",
            "type": "toggle_highlight_lines",
            "targets": [],
            "style": "azure",
            "label": "IO_delay",
        }

    def _on_wrong_rc_annotated_type_true(self, context=None):
        """
        TODO: [在此描述執行動作]
        This hook returns action metadata. Rendering/DOM behavior should
        be handled by Level4 frontend script, not in this backend checker.
        """
        _ = context
        return {
            "id": "wrong_rc_annotated_type",
            "type": "toggle_highlight_lines",
            "targets": [],
            "style": "yellow",
            "label": "wrong_rc_annotated_type",
        }

    def _on_delta_trans_true(self, context=None):
        """
        TODO: [在此描述執行動作]
        This hook returns action metadata. Rendering/DOM behavior should
        be handled by Level4 frontend script, not in this backend checker.
        """
        _ = context
        return {
            "id": "delta_trans",
            "type": "toggle_highlight_lines",
            "targets": [],
            "style": "fuchsia",
            "label": "delta_trans",
        }

    def _on_delta_delay_true(self, context=None):
        """
        TODO: [在此描述執行動作]
        This hook returns action metadata. Rendering/DOM behavior should
        be handled by Level4 frontend script, not in this backend checker.
        """
        _ = context
        return {
            "id": "delta_delay",
            "type": "toggle_highlight_lines",
            "targets": [],
            "style": "lime",
            "label": "delta_delay",
        }

    def _on_large_library_setup_value_true(self, context=None):
        """
        TODO: [在此描述執行動作]
        This hook returns action metadata. Rendering/DOM behavior should
        be handled by Level4 frontend script, not in this backend checker.
        """
        _ = context
        return {
            "id": "large_library_setup_value",
            "type": "toggle_highlight_lines",
            "targets": [],
            "style": "copper",
            "label": "large_library_setup_value",
        }

    def _on_large_library_hold_value_true(self, context=None):
        """
        TODO: [在此描述執行動作]
        This hook returns action metadata. Rendering/DOM behavior should
        be handled by Level4 frontend script, not in this backend checker.
        """
        _ = context
        return {
            "id": "large_library_hold_value",
            "type": "toggle_highlight_lines",
            "targets": [],
            "style": "teal",
            "label": "large_library_hold_value",
        }

    def _on_clock_network_ideal_true(self, context=None):
        """
        TODO: [在此描述執行動作]
        This hook returns action metadata. Rendering/DOM behavior should
        be handled by Level4 frontend script, not in this backend checker.
        """
        _ = context
        return {
            "id": "clock_network_ideal",
            "type": "toggle_highlight_lines",
            "targets": [],
            "style": "gold",
            "label": "clock_network_ideal",
        }

    @abstractmethod
    def build_setup_at_same_cycle_targets(self, display_text: str, context=None):
        """
        EDA-specific hook for action payload line indexes.
        Subclasses must provide concrete line_idx rules.
        """
        raise NotImplementedError

    @abstractmethod
    def build_hold_at_different_cycle_targets(self, display_text: str, context=None):
        """
        EDA-specific hook for action payload line indexes.
        Subclasses must provide concrete line_idx rules.
        """
        raise NotImplementedError

    @abstractmethod
    def check_setup_at_same_cycle(self, display_text, context=None) -> bool:
        """EDA-specific implementation required by subclasses."""
        raise NotImplementedError

    @abstractmethod
    def check_hold_at_different_cycle(self, display_text, context=None) -> bool:
        """EDA-specific implementation required by subclasses."""
        raise NotImplementedError

    @abstractmethod
    def build_different_clock_source_targets(self, display_text: str, context=None):
        """
        EDA-specific hook for action payload line indexes.
        Subclasses must provide concrete line_idx rules.
        """
        raise NotImplementedError

    @abstractmethod
    def check_different_clock_source(self, display_text, context=None) -> bool:
        """EDA-specific implementation required by subclasses."""
        raise NotImplementedError

    @abstractmethod
    def build_latest_common_point_targets(self, display_text: str, context=None):
        """
        EDA-specific hook for action payload line indexes.
        Subclasses must provide concrete line_idx rules.
        """
        raise NotImplementedError

    @abstractmethod
    def check_latest_common_point(self, display_text, context=None) -> bool:
        """EDA-specific implementation required by subclasses."""
        raise NotImplementedError

    @abstractmethod
    def build_cell_delay_targets(self, display_text: str, context=None):
        """
        EDA-specific hook for action payload line indexes.
        Subclasses must provide concrete line_idx rules.
        """
        raise NotImplementedError

    @abstractmethod
    def check_cell_delay(self, display_text, context=None) -> bool:
        """EDA-specific implementation required by subclasses."""
        raise NotImplementedError

    @abstractmethod
    def build_transition_delay_targets(self, display_text: str, context=None):
        """
        EDA-specific hook for action payload line indexes.
        Subclasses must provide concrete line_idx rules.
        """
        raise NotImplementedError

    @abstractmethod
    def check_transition_delay(self, display_text, context=None) -> bool:
        """EDA-specific implementation required by subclasses."""
        raise NotImplementedError

    @abstractmethod
    def build_large_fanout_targets(self, display_text: str, context=None):
        """
        EDA-specific hook for action payload line indexes.
        Subclasses must provide concrete line_idx rules.
        """
        raise NotImplementedError

    @abstractmethod
    def check_large_fanout(self, display_text, context=None) -> bool:
        """EDA-specific implementation required by subclasses."""
        raise NotImplementedError

    @abstractmethod
    def build_large_cap_targets(self, display_text: str, context=None):
        """
        EDA-specific hook for action payload line indexes.
        Subclasses must provide concrete line_idx rules.
        """
        raise NotImplementedError

    @abstractmethod
    def check_large_cap(self, display_text, context=None) -> bool:
        """EDA-specific implementation required by subclasses."""
        raise NotImplementedError

    @abstractmethod
    def build_large_uncertainty_targets(self, display_text: str, context=None):
        """
        EDA-specific hook for action payload line indexes.
        Subclasses must provide concrete line_idx rules.
        """
        raise NotImplementedError

    @abstractmethod
    def check_large_uncertainty(self, display_text, context=None) -> bool:
        """EDA-specific implementation required by subclasses."""
        raise NotImplementedError

    @abstractmethod
    def build_IO_delay_targets(self, display_text: str, context=None):
        """
        EDA-specific hook for action payload line indexes.
        Subclasses must provide concrete line_idx rules.
        """
        raise NotImplementedError

    @abstractmethod
    def check_IO_delay(self, display_text, context=None) -> bool:
        """EDA-specific implementation required by subclasses."""
        raise NotImplementedError

    @abstractmethod
    def build_wrong_rc_annotated_type_targets(self, display_text: str, context=None):
        """
        EDA-specific hook for action payload line indexes.
        Subclasses must provide concrete line_idx rules.
        """
        raise NotImplementedError

    @abstractmethod
    def check_wrong_rc_annotated_type(self, display_text, context=None) -> bool:
        """EDA-specific implementation required by subclasses."""
        raise NotImplementedError

    @abstractmethod
    def build_delta_trans_targets(self, display_text: str, context=None):
        """
        EDA-specific hook for action payload line indexes.
        Subclasses must provide concrete line_idx rules.
        """
        raise NotImplementedError

    @abstractmethod
    def check_delta_trans(self, display_text, context=None) -> bool:
        """EDA-specific implementation required by subclasses."""
        raise NotImplementedError

    @abstractmethod
    def build_delta_delay_targets(self, display_text: str, context=None):
        """
        EDA-specific hook for action payload line indexes.
        Subclasses must provide concrete line_idx rules.
        """
        raise NotImplementedError

    @abstractmethod
    def check_delta_delay(self, display_text, context=None) -> bool:
        """EDA-specific implementation required by subclasses."""
        raise NotImplementedError

    @abstractmethod
    def build_large_library_setup_value_targets(self, display_text: str, context=None):
        """
        EDA-specific hook for action payload line indexes.
        Subclasses must provide concrete line_idx rules.
        """
        raise NotImplementedError

    @abstractmethod
    def check_large_library_setup_value(self, display_text, context=None) -> bool:
        """EDA-specific implementation required by subclasses."""
        raise NotImplementedError

    @abstractmethod
    def build_large_library_hold_value_targets(self, display_text: str, context=None):
        """
        EDA-specific hook for action payload line indexes.
        Subclasses must provide concrete line_idx rules.
        """
        raise NotImplementedError

    @abstractmethod
    def check_large_library_hold_value(self, display_text, context=None) -> bool:
        """EDA-specific implementation required by subclasses."""
        raise NotImplementedError

    @abstractmethod
    def build_clock_network_ideal_targets(self, display_text: str, context=None):
        """
        EDA-specific hook for action payload line indexes.
        Subclasses must provide concrete line_idx rules.
        """
        raise NotImplementedError

    @abstractmethod
    def check_clock_network_ideal(self, display_text, context=None) -> bool:
        """EDA-specific implementation required by subclasses."""
        raise NotImplementedError

    @abstractmethod
    def build_helf_cycle_path_targets(self, display_text: str, context=None):
        """
        EDA-specific hook for action payload line indexes.
        Subclasses must provide concrete line_idx rules.
        """
        raise NotImplementedError

    @abstractmethod
    def check_helf_cycle_path(self, display_text, context=None) -> bool:
        """EDA-specific implementation required by subclasses."""
        raise NotImplementedError

    def check_critical_path(self, mode, raw_timing_path, context=None, display_text=None):
        normalized_mode = str(mode or "").strip().lower()
        canonical_display_text = (
            display_text if display_text is not None else self.build_display_text(raw_timing_path)
        )

        result = {
            "mode": normalized_mode,
            "setup_at_same_cycle_flag": False,
            "setup_at_same_cycle_target": [],
            "hold_at_different_cycle_flag": False,
            "hold_at_diff_cycle_target": [],
            "different_clock_source_flag": False,
            "different_clock_source_target": [],
            "latest_common_point_flag": False,
            "latest_common_point_target": [],
            "cell_delay_flag": False,
            "cell_delay_target": [],
            "transition_delay_flag": False,
            "transition_delay_target": [],
            "large_fanout_flag": False,
            "large_fanout_target": [],
            "large_cap_flag": False,
            "large_cap_target": [],
            "large_uncertainty_flag": False,
            "large_uncertainty_target": [],
            "IO_delay_flag": False,
            "IO_delay_target": [],
            "wrong_rc_annotated_type_flag": False,
            "wrong_rc_annotated_type_target": [],
            "delta_trans_flag": False,
            "delta_trans_target": [],
            "delta_delay_flag": False,
            "delta_delay_target": [],
            "large_library_setup_value_flag": False,
            "large_library_setup_value_target": [],
            "large_library_hold_value_flag": False,
            "large_library_hold_value_target": [],
            "clock_network_ideal_flag": False,
            "clock_network_ideal_target": [],
            "helf_cycle_path_flag": False,
            "helf_cycle_path_target": [],
            "executed_checks": [],
            "skipped_checks": [],
            "actions": [],
        }

        def store_targets(target_key: str, targets):
            result[target_key] = targets if isinstance(targets, list) else []
            return result[target_key]

        if normalized_mode == "setup":
            result["executed_checks"].append("setup_at_same_cycle")
            result["setup_at_same_cycle_flag"] = bool(
                self.check_setup_at_same_cycle(
                    canonical_display_text, context=context
                )
            )

            if result["setup_at_same_cycle_flag"]:
                action = self._on_setup_at_same_cycle_true(context=context)
                if action:
                    action["targets"] = store_targets(
                        "setup_at_same_cycle_target",
                        self.build_setup_at_same_cycle_targets(
                            canonical_display_text, context=context
                        ),
                    )
                    result["actions"].append(action)
        else:
            result["skipped_checks"].append("setup_at_same_cycle (setup mode only)")

        if normalized_mode == "hold":
            result["executed_checks"].append("hold_at_different_cycle")
            result["hold_at_different_cycle_flag"] = bool(
                self.check_hold_at_different_cycle(
                    canonical_display_text, context=context
                )
            )

            if result["hold_at_different_cycle_flag"]:
                action = self._on_hold_at_different_cycle_true(context=context)
                if action:
                    action["targets"] = store_targets(
                        "hold_at_diff_cycle_target",
                        self.build_hold_at_different_cycle_targets(
                            canonical_display_text, context=context
                        ),
                    )
                    result["actions"].append(action)
        else:
            result["skipped_checks"].append("hold_at_different_cycle (hold mode only)")

        result["executed_checks"].append("different_clock_source")
        result["different_clock_source_flag"] = bool(
            self.check_different_clock_source(
                canonical_display_text, context=context
            )
        )
        if result["different_clock_source_flag"]:
            action = self._on_different_clock_source_true(context=context)
            if action:
                action["targets"] = store_targets(
                    "different_clock_source_target",
                    self.build_different_clock_source_targets(
                        canonical_display_text, context=context
                    ),
                )
                result["actions"].append(action)

        result["executed_checks"].append("clock_network_ideal")
        result["clock_network_ideal_flag"] = bool(
            self.check_clock_network_ideal(
                canonical_display_text, context=context
            )
        )
        clock_network_targets = self.build_clock_network_ideal_targets(
            canonical_display_text, context=context
        )
        if isinstance(clock_network_targets, list):
            result["clock_network_ideal_target"] = clock_network_targets
        else:
            result["clock_network_ideal_target"] = []
        if result["clock_network_ideal_target"]:
            action = self._on_clock_network_ideal_true(context=context)
            if action:
                action["targets"] = result["clock_network_ideal_target"]
                if result["clock_network_ideal_flag"]:
                    action["label"] = "clock_network_ideal"
                else:
                    action["label"] = "clock_network_propagated"
                result["actions"].append(action)

        if result["different_clock_source_flag"]:
            result["skipped_checks"].append(
                "latest_common_point (different_clock_source=true)"
            )
        else:
            result["executed_checks"].append("latest_common_point")
            result["latest_common_point_flag"] = bool(
                self.check_latest_common_point(
                    canonical_display_text, context=context
                )
            )
            if result["latest_common_point_flag"]:
                latest_common_targets = self.build_latest_common_point_targets(
                    canonical_display_text, context=context
                )
                if isinstance(latest_common_targets, list):
                    result["latest_common_point_target"] = latest_common_targets
                action = self._on_latest_common_point_true(context=context)
                if action:
                    action["targets"] = result["latest_common_point_target"]
                    result["actions"].append(action)

        result["executed_checks"].append("cell_delay")
        result["cell_delay_flag"] = bool(
            self.check_cell_delay(
                canonical_display_text, context=context
            )
        )
        if result["cell_delay_flag"]:
            action = self._on_cell_delay_true(context=context)
            if action:
                action["targets"] = store_targets(
                    "cell_delay_target",
                    self.build_cell_delay_targets(
                        canonical_display_text, context=context
                    ),
                )
                result["actions"].append(action)

        result["executed_checks"].append("transition_delay")
        result["transition_delay_flag"] = bool(
            self.check_transition_delay(
                canonical_display_text, context=context
            )
        )
        if result["transition_delay_flag"]:
            action = self._on_transition_delay_true(context=context)
            if action:
                action["targets"] = store_targets(
                    "transition_delay_target",
                    self.build_transition_delay_targets(
                        canonical_display_text, context=context
                    ),
                )
                result["actions"].append(action)

        if normalized_mode in ("setup", "hold"):
            result["executed_checks"].append("large_fanout")
            result["large_fanout_flag"] = bool(
                self.check_large_fanout(
                    canonical_display_text, context=context
                )
            )
            large_fanout_targets = self.build_large_fanout_targets(
                canonical_display_text, context=context
            )
            if isinstance(large_fanout_targets, list):
                result["large_fanout_target"] = large_fanout_targets
            else:
                result["large_fanout_target"] = []
            if result["large_fanout_target"]:
                action = self._on_large_fanout_true(context=context)
                if action:
                    action["targets"] = result["large_fanout_target"]
                    result["actions"].append(action)

            result["executed_checks"].append("large_cap")
            result["large_cap_flag"] = bool(
                self.check_large_cap(
                    canonical_display_text, context=context
                )
            )
            large_cap_targets = self.build_large_cap_targets(
                canonical_display_text, context=context
            )
            if isinstance(large_cap_targets, list):
                result["large_cap_target"] = large_cap_targets
            else:
                result["large_cap_target"] = []
            if result["large_cap_target"]:
                action = self._on_large_cap_true(context=context)
                if action:
                    action["targets"] = result["large_cap_target"]
                    result["actions"].append(action)

            result["executed_checks"].append("large_uncertainty")
            result["large_uncertainty_flag"] = bool(
                self.check_large_uncertainty(
                    canonical_display_text, context=context
                )
            )
            if result["large_uncertainty_flag"]:
                action = self._on_large_uncertainty_true(context=context)
                if action:
                    action["targets"] = store_targets(
                        "large_uncertainty_target",
                        self.build_large_uncertainty_targets(
                            canonical_display_text, context=context
                        ),
                    )
                    result["actions"].append(action)

            result["executed_checks"].append("IO_delay")
            result["IO_delay_flag"] = bool(
                self.check_IO_delay(
                    canonical_display_text, context=context
                )
            )
            if result["IO_delay_flag"]:
                action = self._on_IO_delay_true(context=context)
                if action:
                    action["targets"] = store_targets(
                        "IO_delay_target",
                        self.build_IO_delay_targets(
                            canonical_display_text, context=context
                        ),
                    )
                    result["actions"].append(action)

            result["executed_checks"].append("helf_cycle_path")
            result["helf_cycle_path_flag"] = bool(
                self.check_helf_cycle_path(
                    canonical_display_text, context=context
                )
            )
            if result["helf_cycle_path_flag"]:
                action = self._on_helf_cycle_path_true(context=context)
                if action:
                    action["targets"] = store_targets(
                        "helf_cycle_path_target",
                        self.build_helf_cycle_path_targets(
                            canonical_display_text, context=context
                        ),
                    )
                    result["actions"].append(action)

            result["executed_checks"].append("wrong_rc_annotated_type")
            result["wrong_rc_annotated_type_flag"] = bool(
                self.check_wrong_rc_annotated_type(
                    canonical_display_text, context=context
                )
            )
            if result["wrong_rc_annotated_type_flag"]:
                action = self._on_wrong_rc_annotated_type_true(context=context)
                if action:
                    action["targets"] = store_targets(
                        "wrong_rc_annotated_type_target",
                        self.build_wrong_rc_annotated_type_targets(
                            canonical_display_text, context=context
                        ),
                    )
                    result["actions"].append(action)

            result["executed_checks"].append("delta_trans")
            result["delta_trans_flag"] = bool(
                self.check_delta_trans(
                    canonical_display_text, context=context
                )
            )
            if result["delta_trans_flag"]:
                action = self._on_delta_trans_true(context=context)
                if action:
                    action["targets"] = store_targets(
                        "delta_trans_target",
                        self.build_delta_trans_targets(
                            canonical_display_text, context=context
                        ),
                    )
                    result["actions"].append(action)

            result["executed_checks"].append("delta_delay")
            result["delta_delay_flag"] = bool(
                self.check_delta_delay(
                    canonical_display_text, context=context
                )
            )
            if result["delta_delay_flag"]:
                action = self._on_delta_delay_true(context=context)
                if action:
                    action["targets"] = store_targets(
                        "delta_delay_target",
                        self.build_delta_delay_targets(
                            canonical_display_text, context=context
                        ),
                    )
                    result["actions"].append(action)

            if normalized_mode == "setup":
                result["executed_checks"].append("large_library_setup_value")
                result["large_library_setup_value_flag"] = bool(
                    self.check_large_library_setup_value(
                        canonical_display_text, context=context
                    )
                )
                if result["large_library_setup_value_flag"]:
                    action = self._on_large_library_setup_value_true(context=context)
                    if action:
                        action["targets"] = store_targets(
                            "large_library_setup_value_target",
                            self.build_large_library_setup_value_targets(
                                canonical_display_text, context=context
                            ),
                        )
                        result["actions"].append(action)
                result["skipped_checks"].append(
                    "large_library_hold_value (hold mode only)"
                )
            elif normalized_mode == "hold":
                result["executed_checks"].append("large_library_hold_value")
                result["large_library_hold_value_flag"] = bool(
                    self.check_large_library_hold_value(
                        canonical_display_text, context=context
                    )
                )
                if result["large_library_hold_value_flag"]:
                    action = self._on_large_library_hold_value_true(context=context)
                    if action:
                        action["targets"] = store_targets(
                            "large_library_hold_value_target",
                            self.build_large_library_hold_value_targets(
                                canonical_display_text, context=context
                            ),
                        )
                        result["actions"].append(action)
                result["skipped_checks"].append(
                    "large_library_setup_value (setup mode only)"
                )
        else:
            result["skipped_checks"].append("large_fanout (setup/hold mode only)")
            result["skipped_checks"].append("large_cap (setup/hold mode only)")
            result["skipped_checks"].append("large_uncertainty (setup/hold mode only)")
            result["skipped_checks"].append("IO_delay (setup/hold mode only)")
            result["skipped_checks"].append("helf_cycle_path (setup/hold mode only)")
            result["skipped_checks"].append("wrong_rc_annotated_type (setup/hold mode only)")
            result["skipped_checks"].append("delta_trans (setup/hold mode only)")
            result["skipped_checks"].append("delta_delay (setup/hold mode only)")
            result["skipped_checks"].append(
                "large_library_setup_value (setup mode only)"
            )
            result["skipped_checks"].append(
                "large_library_hold_value (hold mode only)"
            )

        return result
