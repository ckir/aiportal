"""The only code that talks to the gateway."""

from dataclasses import dataclass


@dataclass(frozen=True)
class RoutedVia:
    platform: str
    upstream_id: str


def parse_routed_via(value: str | None) -> RoutedVia | None:
    """Split an `X-Routed-Via` header at its first `/`; None if either part is missing."""
    platform, _, upstream_id = (value or "").partition("/")
    if not platform or not upstream_id:
        return None
    return RoutedVia(platform, upstream_id)


@dataclass(frozen=True)
class ModelEntry:
    id: str
    name: str | None
    context_window: int | None
    execution_status: str | None

    @property
    def is_alias(self) -> bool:
        return self.execution_status is None

    @property
    def is_ready(self) -> bool:
        return self.execution_status == "ready"
