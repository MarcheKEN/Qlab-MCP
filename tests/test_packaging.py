from __future__ import annotations

from pathlib import Path
import os
import subprocess
import sys
import tarfile
import tomllib
from zipfile import ZipFile

import qlab_mcp
import pytest


ROOT = Path(__file__).resolve().parents[1]


def test_project_module_and_lock_versions_are_aligned() -> None:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())
    lock = tomllib.loads((ROOT / "uv.lock").read_text())
    locked_project = next(package for package in lock["package"] if package["name"] == "qlab-mcp")

    assert project["project"]["version"] == "0.5.2rc2"
    assert qlab_mcp.__version__ == project["project"]["version"]
    assert locked_project["version"] == qlab_mcp.__version__


def test_build_artifacts_contain_only_release_files(tmp_path: Path) -> None:
    output = tmp_path / "dist"
    try:
        subprocess.run(
            ["uv", "build", "--out-dir", str(output)],
            cwd=ROOT,
            check=True,
            capture_output=True,
            text=True,
            env={**os.environ, "UV_CACHE_DIR": os.environ.get("UV_CACHE_DIR", "/tmp/qlab-uv-cache")},
        )
    except subprocess.CalledProcessError as exc:
        if "Operation not permitted" in exc.stderr or "dns error" in exc.stderr:
            pytest.skip("uv build dependencies unavailable in this sandbox")
        raise

    dist = f"qlab_mcp-{qlab_mcp.__version__}"
    wheel = next(output.glob(f"{dist}-*.whl"))
    dist_info = f"{dist}.dist-info/"
    with ZipFile(wheel) as archive:
        wheel_members = set(archive.namelist())
        assert wheel_members
        assert all(
            name.startswith("qlab_mcp/") or name.startswith(dist_info)
            for name in wheel_members
        )
        metadata = archive.read(f"{dist_info}METADATA").decode()
        assert f"Version: {qlab_mcp.__version__}\n" in metadata
        assert "License-Expression: MIT\n" in metadata
        for notice in ("LICENSE", "NOTICE"):
            assert archive.read(f"{dist_info}licenses/{notice}") == (ROOT / notice).read_bytes()

    installed = tmp_path / "installed"
    subprocess.run(
        ["uv", "pip", "install", "--no-index", "--no-deps", "--target", str(installed), str(wheel)],
        check=True, capture_output=True, text=True,
    )
    subprocess.run(
        [sys.executable, "-I", "-c", """
import json
from pathlib import Path
import sys
sys.path.insert(0, sys.argv[1])
from qlab_mcp.write import video_fx
from qlab_mcp import saved_cue_settings
from qlab_mcp.cues.coverage import default_read_coverage_report
root = Path(sys.argv[1]).resolve()
assert root in Path(video_fx.__file__).resolve().parents
assert root in Path(saved_cue_settings.__file__).resolve().parents
assert video_fx.CATALOGUE
templates = Path(saved_cue_settings.__file__).parent / 'write' / 'saved_video_fx_templates.json'
assert json.loads(templates.read_text())['templates']
coverage = default_read_coverage_report()
assert coverage['status'] == 'available'
assert coverage == json.loads((root / 'qlab_mcp/cues/read_coverage.json').read_text(encoding='utf-8'))
""", str(installed)],
        cwd=tmp_path, check=True, capture_output=True, text=True,
    )

    sdist = output / f"{dist}.tar.gz"
    with tarfile.open(sdist, "r:gz") as archive:
        prefix = f"{dist}/"
        members = {member.name.removeprefix(prefix) for member in archive.getmembers()}
        assert members
        assert all(
            name.startswith("src/qlab_mcp/")
            or name in {".gitignore", "README.md", "pyproject.toml", "PKG-INFO", "LICENSE", "NOTICE"}
            for name in members
        )
        assert not any(
            name.startswith((".codex/", "engineering-review/", "local/"))
            for name in members
        )
        assert {"LICENSE", "NOTICE"} <= members
