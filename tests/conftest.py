"""Pytest fixtures and synthetic media/document fixture factory."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

# Ensure src/ is importable without editable install
SRC_DIR = Path(__file__).resolve().parents[1] / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from tests.fixtures.generator import FixtureBundle, build_all_fixtures


@pytest.fixture(scope="session")
def fixture_bundle(tmp_path_factory: pytest.TempPathFactory) -> FixtureBundle:
    root = tmp_path_factory.mktemp("mc_fixtures")
    return build_all_fixtures(root)
