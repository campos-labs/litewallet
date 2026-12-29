import os
import shutil
import subprocess
import sys
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
PRIVATE_MARKER = 'LiteWalletFakeSensitiveValue'
API_VALUES = {
    'APP_ENV': 'test',
    'POSTGRES_HOST': '127.0.0.1',
    'POSTGRES_PORT': '5432',
    'POSTGRES_DB': 'litewallet_fixture',
    'POSTGRES_USER': 'litewallet_api',
    'POSTGRES_PASSWORD': PRIVATE_MARKER,
}


def copy_migration_environment(directory: Path) -> Path:
    shutil.copy2(PROJECT / 'alembic.ini', directory)
    shutil.copytree(
        PROJECT / 'migrations',
        directory / 'migrations',
        ignore=shutil.ignore_patterns('versions', '__pycache__'),
    )
    versions = directory / 'migrations/versions'
    versions.mkdir()
    return versions


def run_python(
    cwd: Path, *args: str, env: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    """Run process entry points without inheriting application credentials."""
    return subprocess.run(
        [sys.executable, *args],
        cwd=cwd,
        env={
            'PATH': os.environ.get('PATH', os.defpath),
            'PYTHONPATH': str(PROJECT),
            'PYTHONNOUSERSITE': '1',
            **(env or {}),
        },
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
