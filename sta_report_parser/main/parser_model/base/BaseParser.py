from abc import ABC, abstractmethod


class BaseParser(ABC):
    """Common root contract for all report parsers."""

    @abstractmethod
    def parse_file(self, file_path, *args, **kwargs):
        """Parse one report file and pass its canonical results downstream."""
        raise NotImplementedError
