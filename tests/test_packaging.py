# coding: utf-8
#

from pathlib import Path

try:
    import tomllib
except ImportError:  # Python < 3.11
    import tomli as tomllib

ROOT = Path(__file__).resolve().parents[1]
PYPROJECT = ROOT / "pyproject.toml"


def _build_artifacts():
    with PYPROJECT.open("rb") as f:
        config = tomllib.load(f)
    return config["tool"]["hatch"]["build"]["artifacts"]


def test_u2_apk_is_a_hatch_build_artifact():
    """u2.apk is gitignored, hatchling's VCS selection drops it unless declared.

    Without this entry the sdist and the wheel both miss assets/u2.apk and an
    installed package fails at connect() with
    FileNotFoundError: Resource assets/u2.apk not found in uiautomator2 package.
    """
    assert "uiautomator2/assets/u2.apk" in _build_artifacts()
