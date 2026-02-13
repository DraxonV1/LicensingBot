"""Simple terminal logger with compact symbols and solid colors."""

from __future__ import annotations

from datetime import datetime
import sys
from typing import Any

import easygradients as eg


class TerminalLogger:
    """Minimal logger that prints simple one-line logs to terminal."""

    _LEVELS = {"DEBUG", "INFO", "SUCCESS", "WARNING", "ERROR", "CRITICAL"}

    def __init__(self) -> None:
        self.min_level = "INFO"
        self._level_order = {
            "DEBUG": 10,
            "INFO": 20,
            "SUCCESS": 25,
            "WARNING": 30,
            "ERROR": 40,
            "CRITICAL": 50,
        }
        self._level_symbol = {
            "DEBUG": "?",
            "INFO": "?",
            "SUCCESS": "+",
            "WARNING": "-",
            "ERROR": "!",
            "CRITICAL": "!",
        }
        self._level_color = {
            "DEBUG": "#7F8C8D",
            "INFO": "#3498DB",
            "SUCCESS": "#2ECC71",
            "WARNING": "#F39C12",
            "ERROR": "#E74C3C",
            "CRITICAL": "#C0392B",
        }
    # Compatibility with previous logger setup calls.
    def remove(self, *_args: Any, **_kwargs: Any) -> None:
        return None

    def add(self, *_args: Any, **kwargs: Any) -> None:
        level = str(kwargs.get("level", "INFO")).upper()
        if level in self._LEVELS:
            self.min_level = level

    def debug(self, message: Any) -> None:
        self._emit("DEBUG", message)

    def info(self, message: Any) -> None:
        self._emit("INFO", message)

    def success(self, message: Any) -> None:
        self._emit("SUCCESS", message)

    def warning(self, message: Any) -> None:
        self._emit("WARNING", message)

    def error(self, message: Any) -> None:
        self._emit("ERROR", message)

    def critical(self, message: Any) -> None:
        self._emit("CRITICAL", message)

    def _emit(self, level: str, message: Any) -> None:
        if self._level_order[level] < self._level_order.get(self.min_level, 20):
            return

        ts = datetime.now().strftime("%H:%M:%S")
        symbol = self._level_symbol.get(level, "?")
        line = f"[{ts}] [{symbol}] {message}"
        print(eg.color(line, self._level_color.get(level, "#3498DB")), file=sys.stderr)


logger = TerminalLogger()
