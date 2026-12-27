"""The deploy rehearsal's database copy must carry no personal data
(privacy audit step 10).

`rehearsal-dump` in deploy/deploy-allowed-commands.sh keeps every table's
structure but leaves out the rows of every table tied to a user account.
These tests keep that list in step with the models, and run the wrapper
with a stand-in `docker` to check the exact pg_dump arguments it builds.
"""

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

import app.models  # noqa: F401  (registers every table on Base.metadata)
from app.database import Base

WRAPPER = Path(__file__).resolve().parents[2] / "deploy" / "deploy-allowed-commands.sh"


def _wrapper_personal_tables() -> list[str]:
    text = WRAPPER.read_text(encoding="utf-8")
    match = re.search(r"^PERSONAL_TABLES=\((.*?)^\)", text, re.S | re.M)
    assert match, "PERSONAL_TABLES=( ... ) not found in the wrapper"
    return [line.strip() for line in match.group(1).splitlines() if line.strip() and not line.strip().startswith("#")]


def _tables_tied_to_users() -> set[str]:
    """users, plus every table with a foreign key to a table already in
    the set, repeated until nothing more is added."""
    tied = {"users"}
    changed = True
    while changed:
        changed = False
        for table in Base.metadata.sorted_tables:
            if table.name not in tied and any(fk.column.table.name in tied for fk in table.foreign_keys):
                tied.add(table.name)
                changed = True
    return tied


def test_every_user_linked_table_is_left_out_of_the_rehearsal_dump():
    listed = _wrapper_personal_tables()
    assert len(listed) == len(set(listed)), "a table is listed twice"
    tied = _tables_tied_to_users()
    missing = tied - set(listed)
    extra = set(listed) - tied
    assert not missing, (
        f"user-linked tables missing from PERSONAL_TABLES in {WRAPPER.name}: {sorted(missing)}. "
        "Add them there, then re-install the wrapper on the server (DEPLOYMENT.md)."
    )
    assert not extra, f"PERSONAL_TABLES lists tables that are not user-linked or don't exist: {sorted(extra)}"


def test_no_other_table_has_an_email_column():
    """A personal column outside the user-linked tables would slip through
    the exclusion list, since that list follows foreign keys."""
    tied = _tables_tied_to_users()
    for table in Base.metadata.sorted_tables:
        if table.name in tied:
            continue
        for column in table.columns:
            assert "email" not in column.name, f"{table.name}.{column.name} looks personal but its rows are dumped"


def _bash() -> str | None:
    found = shutil.which("bash")
    if found and os.name == "nt" and "system32" in found.lower():
        return None  # WSL's launcher, not a usable bash for this test
    return found


@pytest.fixture
def fake_docker(tmp_path):
    """A `docker` on PATH that records its arguments, one per line."""
    if _bash() is None:
        pytest.skip("bash not available")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    record = tmp_path / "docker-args.txt"
    script = bin_dir / "docker"
    script.write_text(f'#!/bin/bash\nprintf "%s\\n" "$@" > "{record.as_posix()}"\n', encoding="utf-8")
    script.chmod(0o755)
    app_dir = tmp_path / "app"
    app_dir.mkdir()
    return bin_dir, app_dir, record


def _run_wrapper(command: str, bin_dir: Path, app_dir: Path) -> subprocess.CompletedProcess:
    env = {
        **os.environ,
        "PATH": f"{bin_dir.as_posix()}{os.pathsep}{os.environ.get('PATH', '')}",
        "SSH_ORIGINAL_COMMAND": command,
        "NUTRI_MATIC_DIR": app_dir.as_posix(),
    }
    return subprocess.run([_bash(), WRAPPER.as_posix()], env=env, capture_output=True, text=True, timeout=30)


def test_rehearsal_dump_runs_pg_dump_without_personal_rows(fake_docker):
    bin_dir, app_dir, record = fake_docker
    result = _run_wrapper("rehearsal-dump", bin_dir, app_dir)
    assert result.returncode == 0, result.stderr
    args = record.read_text(encoding="utf-8").split()
    assert args[:6] == ["compose", "exec", "-T", "postgres", "pg_dump", "-U"]
    assert args[-1] == "nutrimatic"
    excluded = {a.removeprefix("--exclude-table-data=public.") for a in args if a.startswith("--exclude-table-data=")}
    assert excluded == set(_wrapper_personal_tables())
    # nothing else that would widen or narrow the dump
    assert not [a for a in args if a.startswith(("-t", "--table", "-n", "--schema", "--exclude-table="))]


def test_wrapper_rejects_variations_of_the_command(fake_docker):
    bin_dir, app_dir, record = fake_docker
    for command in (
        "rehearsal-dump; echo injected",
        "rehearsal-dump --table=users",
        "pg_dump nutrimatic",
        # the old full dump, personal data included, is no longer allowed
        "cd nutri-matic && docker compose exec -T postgres pg_dump -U nutrimatic -Fc nutrimatic",
    ):
        result = _run_wrapper(command, bin_dir, app_dir)
        assert result.returncode != 0, command
        assert "Rejected" in result.stderr
    assert not record.exists()
