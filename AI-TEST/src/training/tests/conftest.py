"""pytest configuration — register custom markers."""
from __future__ import annotations


def pytest_configure(config):
    config.addinivalue_line(
        "markers",
        "slow: marks tests as slow (deselect with `-m \"not slow\"`)",
    )
