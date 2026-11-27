"""
Remote PC: Base Platform Class
Defines the interface for OS-specific directories, system theme detection, and font selection.
"""

from abc import ABC, abstractmethod
from pathlib import Path
from typing import List

class PlatformBase(ABC):
    @property
    @abstractmethod
    def name(self) -> str:
        """Operating system identifier name."""
        pass

    @property
    @abstractmethod
    def is_tested(self) -> bool:
        """Whether this platform has been physically tested and verified."""
        pass

    @abstractmethod
    def get_app_data_dir(self) -> Path:
        """Return the user-level persistent application data directory."""
        pass

    @abstractmethod
    def is_dark_theme(self) -> bool:
        """Detect whether the operating system is currently using a dark theme."""
        pass

    @abstractmethod
    def get_preferred_fonts(self) -> List[str]:
        """Return the preferred system font family names."""
        pass
