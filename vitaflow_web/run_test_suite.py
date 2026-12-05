#!/usr/bin/env python
"""Run test suite with temp DB and check real DB integrity, logging to file."""

import hashlib
import subprocess
import tempfile
import shutil
import os
from pathlib import Path

REPORT_FILE = Path(tempfile.mkdtemp(prefix="vitaflow-report-")) / "test_report.txt"

# Step 1: Check DB hash before
REAL_DB = Path(__file__).parent / 'instance' / 'vitaflow.db'
before_hash = hashlib.sha256(REAL_DB.read_bytes()).hexdigest() if REAL_DB.exists() else None

with open(REPORT_FILE, 'w', encoding='utf-8') as f:
    f.write("=" * 60 + "\n")
    f.write("VitaFlow Test Suite Report\n")
    f.write("=" * 60 + "\n\n")
    f.write(f"DB Hash BEFORE: {before_hash}\n")
    f.write(f"Real DB exists: {REAL_DB.exists()}\n\n")

# Step 2: Set environment for temp DB
env = dict(os.environ)
env['AUTO_CREATE_DB'] = '0'
env['SEED_DEMO'] = '0'
env['PYTHONPATH'] = r'D:\DevWorkspace\Projects\vitaflow\vitaflow_web'
tmp_dir = tempfile.mkdtemp(prefix="vitaflow-pytest-")
env['DATABASE_URL'] = f'sqlite:///{Path(tmp_dir, "default.db").as_posix()}'

with open(REPORT_FILE, 'a', encoding='utf-8') as f:
    f.write(f"Test DB temp dir: {tmp_dir}\n")
    f.write(f"PYTHONPATH: {env['PYTHONPATH']}\n")
    f.write(f"AUTO_CREATE_DB: {env['AUTO_CREATE_DB']}\n")
    f.write(f"SEED_DEMO: {env['SEED_DEMO']}\n\n")

# Step 3: Run pytest
with open(REPORT_FILE, 'a', encoding='utf-8') as f:
    f.write("=" * 60 + "\n")
    f.write("PYTEST OUTPUT\n")
    f.write("=" * 60 + "\n")

result = subprocess.run(
    ['python', '-m', 'pytest', '-q', 'tests/'],
    cwd=r'D:\DevWorkspace\Projects\vitaflow\vitaflow_web',
    capture_output=True,
    text=True,
    env=env,
)

with open(REPORT_FILE, 'a', encoding='utf-8') as f:
    f.write(f"Return code: {result.returncode}\n")
    f.write("\n--- STDOUT ---\n")
    f.write(result.stdout)
    f.write("\n--- STDERR ---\n")
    f.write(result.stderr)
    f.write("\n" + "=" * 60 + "\n")

# Step 4: Check DB hash after
after_hash = hashlib.sha256(REAL_DB.read_bytes()).hexdigest() if REAL_DB.exists() else None

with open(REPORT_FILE, 'a', encoding='utf-8') as f:
    f.write(f"DB Hash AFTER: {after_hash}\n")
    f.write(f"DB Changed: {before_hash != after_hash}\n")
    f.write(f"DB Integrity: {'PASS' if before_hash == after_hash else 'FAIL'}\n\n")

# Step 5: Cleanup temp dir
shutil.rmtree(tmp_dir, ignore_errors=True)

# Step 6: Append git status and file list
with open(REPORT_FILE, 'a', encoding='utf-8') as f:
    f.write("=" * 60 + "\n")
    f.write("GIT STATUS\n")
    f.write("=" * 60 + "\n")
    r = subprocess.run(
        ['git', '--git-dir', r'D:\DevWorkspace\Projects\vitaflow\.git', '--work-tree', r'D:\DevWorkspace\Projects\vitaflow', 'status', '--short'],
        capture_output=True,
        text=True,
    )
    f.write(result.stdout if result.stdout else result.stderr)
    f.write("\n" + "=" * 60 + "\n")
    f.write("UNTRACKED FILES LIST\n")
    f.write("=" * 60 + "\n")
    untracked = subprocess.run(
        ['git', '--git-dir', r'D:\DevWorkspace\Projects\vitaflow\.git', '--work-tree', r'D:\DevWorkspace\Projects\vitaflow', 'status', '--porcelain'],
        capture_output=True,
        text=True,
    )
    f.write(untracked.stdout if untracked.stdout else "")
    f.write("\n" + "=" * 60 + "\n")

# Print report location
print(f"Report written to: {REPORT_FILE}")
print(f"\nDB Hash Before: {before_hash}")
print(f"DB Hash After: {after_hash}")
print(f"DB Integrity: {'PASS' if before_hash == after_hash else 'FAIL'}")
print(f"Return code: {result.returncode}")
print(f"Untracked files: {untracked.stdout.strip() if untracked.stdout else 'none'}")