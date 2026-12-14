"""Lightweight tests for repository conventions that do not require ArcPy.

These tests intentionally avoid importing run_pipeline.py because ArcPy is only
available inside an ArcGIS Pro Python environment.
"""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONFIG_DIR = ROOT / "config"

REQUIRED_CONFIG_KEYS = {
    "state",
    "state_abbreviation",
    "county",
    "fips",
    "county_folder",
    "county_prefix",
    "target_wkid",
    "required_fields",
}


def load_example(name):
    with open(CONFIG_DIR / name, "r", encoding="utf-8") as f:
        return json.load(f)


def test_limestone_example_config():
    cfg = load_example("limestone_al.example.json")
    assert REQUIRED_CONFIG_KEYS.issubset(cfg)
    assert cfg["county"] == "Limestone"
    assert cfg["fips"] == "01083"
    assert cfg["target_wkid"] == 26916


def test_madison_example_config():
    cfg = load_example("madison_al.example.json")
    assert REQUIRED_CONFIG_KEYS.issubset(cfg)
    assert cfg["county"] == "Madison"
    assert cfg["fips"] == "01089"
    assert cfg["target_wkid"] == 26916


def test_required_identifier_fields_present():
    for filename in ["limestone_al.example.json", "madison_al.example.json"]:
        cfg = load_example(filename)
        fields = set(cfg["required_fields"])
        assert "ll_uuid" in fields
        assert "parcelnumb" in fields
