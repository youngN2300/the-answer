from pathlib import Path

from nba_sim.config import Settings


def test_default_settings():
    config = Settings(_env_file=None)

    assert config.app_env == "development"
    assert config.log_level == "INFO"
    assert config.random_seed == 42
    assert config.default_simulations == 10_000


def test_settings_can_be_overridden():
    config = Settings(
        _env_file=None,
        app_env="testing",
        log_level="DEBUG",
        random_seed=123,
        default_simulations=500,
    )

    assert config.app_env == "testing"
    assert config.log_level == "DEBUG"
    assert config.random_seed == 123
    assert config.default_simulations == 500


def test_data_directories_are_paths():
    config = Settings(_env_file=None)

    assert isinstance(config.data_dir, Path)
    assert isinstance(config.artifacts_dir, Path)
