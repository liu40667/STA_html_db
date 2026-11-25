from abc import abstractmethod
from typing import Iterable

from .BaseParser import BaseParser
from ..models.CapacitanceResult import CapacitanceResult
from ..models.MinPulseResult import MinPulseResult
from ..models.NoiseResult import NoiseResult
from ..models.TransitionResult import TransitionResult


class DRV_BaseParser(BaseParser):
    """Template contract that every DRV report vendor must implement."""

    report_type = "unknown"

    @abstractmethod
    def parse_transition(self, raw_text: str, transition_type: str) -> Iterable[TransitionResult]:
        raise NotImplementedError

    @abstractmethod
    def parse_capacitance(self, raw_text: str) -> Iterable[CapacitanceResult]:
        raise NotImplementedError

    @abstractmethod
    def parse_min_pulse(self, raw_text: str) -> Iterable[MinPulseResult]:
        raise NotImplementedError

    @abstractmethod
    def parse_noise(self, raw_text: str, mode: str) -> Iterable[NoiseResult]:
        raise NotImplementedError

    @abstractmethod
    def parse_double_switch(self, raw_text: str) -> Iterable[dict]:
        """Temporary dict contract until the DoubleSwitch model decision is made."""
        raise NotImplementedError
