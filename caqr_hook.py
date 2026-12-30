"""Compatibility entry point for the ASTER plan exporter."""

from scripts.caqr_hook import (
    active_and_compaction,
    capture_plan,
    chains_from_map_post,
    main,
    target_budgets,
)

__all__ = [
    "active_and_compaction",
    "capture_plan",
    "chains_from_map_post",
    "main",
    "target_budgets",
]


if __name__ == "__main__":
    raise SystemExit(main())
