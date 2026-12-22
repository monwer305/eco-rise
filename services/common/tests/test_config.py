from __future__ import annotations

from pydantic import BaseModel

from eco_common.config import SettingsManager


class _Settings(BaseModel):
    ECO_TEST_VALUE: str


def _write(path, name: str) -> str:
    path.write_text(f'ECO_TEST_VALUE: "{name}"\n', encoding="utf-8")
    return str(path)


def test_get_honours_config_file_env(tmp_path, monkeypatch):
    monkeypatch.setenv("CONFIG_FILE", _write(tmp_path / "ci.yml", "from-env"))
    assert SettingsManager(_Settings).get().ECO_TEST_VALUE == "from-env"


def test_set_without_path_honours_config_file_env(tmp_path, monkeypatch):
    monkeypatch.setenv("CONFIG_FILE", _write(tmp_path / "ci.yml", "from-env"))
    assert SettingsManager(_Settings).set().ECO_TEST_VALUE == "from-env"


def test_explicit_path_beats_env(tmp_path, monkeypatch):
    monkeypatch.setenv("CONFIG_FILE", _write(tmp_path / "ci.yml", "from-env"))
    explicit = _write(tmp_path / "explicit.yml", "explicit")
    assert SettingsManager(_Settings).set(explicit).ECO_TEST_VALUE == "explicit"


def test_env_var_overrides_file_value(tmp_path, monkeypatch):
    monkeypatch.setenv("CONFIG_FILE", _write(tmp_path / "ci.yml", "from-file"))
    monkeypatch.setenv("ECO_TEST_VALUE", "from-env-var")
    assert SettingsManager(_Settings).get().ECO_TEST_VALUE == "from-env-var"
