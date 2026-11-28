
from abc import ABC, abstractmethod
from typing import Any


class BaseInstrument(ABC):
    """Abstract Base Class for hardware instruments.

    An instrument manages a collection of properties (readable inputs,
    writeable outputs, or read-write), dependency checking methods,
    and reset capability.
    """

    def __init__(self) -> None:
        self._properties: dict[str, dict[str, Any]] = {}

    def add_property(
        self,
        property_id: str,
        hardware_name: str,
        visible_name: str,
        readable: bool = True,
        writeable: bool = False,
    ) -> None:
        """Register a property definition for this instrument."""
        self._properties[property_id] = {
            "hardware_name": hardware_name,
            "visible_name": visible_name,
            "readable": readable,
            "writeable": writeable,
        }

    def get_properties(self) -> dict[str, dict[str, Any]]:
        """Return a copy of the available properties and their metadata."""
        return {prop_id: dict(meta) for prop_id, meta in self._properties.items()}

    def list_properties(self, mode: str | None = None) -> list[str]:
        """List property IDs.

        Args:
            mode: Optional filter ('r' for readable, 'w' for writeable, 'rw' for read-write).
        """
        if mode == "r":
            return [p for p, meta in self._properties.items() if meta.get("readable")]
        elif mode == "w":
            return [p for p, meta in self._properties.items() if meta.get("writeable")]
        elif mode == "rw":
            return [
                p
                for p, meta in self._properties.items()
                if meta.get("readable") and meta.get("writeable")
            ]
        return list(self._properties.keys())

    def is_readable(self, property_id: str) -> bool:
        """Check if a property is readable."""
        if property_id not in self._properties:
            raise KeyError(f"Property '{property_id}' not found in instrument.")
        return bool(self._properties[property_id].get("readable", False))

    def is_writeable(self, property_id: str) -> bool:
        """Check if a property is writeable."""
        if property_id not in self._properties:
            raise KeyError(f"Property '{property_id}' not found in instrument.")
        return bool(self._properties[property_id].get("writeable", False))

    def read_property(self, property_id: str) -> Any:
        """Read a property value by property identifier."""
        if not self.is_readable(property_id):
            raise PermissionError(f"Property '{property_id}' is not readable.")
        hw_name = self._properties[property_id]["hardware_name"]
        return self._read_property_impl(hw_name)

    def write_property(self, property_id: str, value: Any) -> None:
        """Write a value to a property by property identifier."""
        if not self.is_writeable(property_id):
            raise PermissionError(f"Property '{property_id}' is not writeable.")
        hw_name = self._properties[property_id]["hardware_name"]
        self._write_property_impl(hw_name, value)

    def _read_property_impl(self, hardware_name: str) -> Any:
        """Subclass implementation for reading a hardware property."""
        raise NotImplementedError("Subclass must implement _read_property_impl")

    def _write_property_impl(self, hardware_name: str, value: Any) -> None:
        """Subclass implementation for writing a hardware property."""
        raise NotImplementedError("Subclass must implement _write_property_impl")

    @classmethod
    @abstractmethod
    def check_python_dependencies(cls) -> tuple[bool, list[str]]:
        """Check whether python dependencies for this instrument are available.

        Returns:
            bool: True if all python dependencies are installed and available.
            list[str]: Missing package names formatted for 'uv add [pkg]'.
        """
        raise NotImplementedError

    @classmethod
    @abstractmethod
    def check_system_dependencies(cls) -> tuple[bool, str]:
        """Check whether system dependencies for this instrument are available.

        Returns:
            bool: True if all system dependencies are satisfied, else False.
            str: Custom message explaining missing dependencies and install advice.
        """
        raise NotImplementedError

    @abstractmethod
    def reset(self) -> bool:
        """Reset instrument state.

        Returns:
            bool: True if reset was successful, False otherwise.
        """
        raise NotImplementedError


    