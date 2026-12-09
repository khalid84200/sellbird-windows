"""Windows ACL and process-tree checks with synthetic credentials."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest


if sys.platform != "win32":
    pytest.skip("Windows ACLs and job objects", allow_module_level=True)

from sellbird import codex_windows  # noqa: E402


def test_native_binary_validation_rejects_a_script_renamed_as_an_executable(tmp_path):
    script = tmp_path / "codex.exe"
    script.write_text("echo simulated", encoding="utf-8")
    assert not codex_windows.is_native_executable(script)
    assert codex_windows.is_native_executable(Path(sys.executable))


def test_private_login_dacl_is_inherited_and_rechecked(tmp_path):
    import win32security

    home = tmp_path / "login"
    codex_windows.prepare_login_directory(home)
    codex_windows.prepare_login_directory(home)
    login = home / "auth.json"
    with pytest.raises(FileNotFoundError):
        codex_windows.read_private_auth(login)
    login.write_text('{"mode":"fixture"}', encoding="utf-8")
    assert codex_windows.read_private_auth(login) == '{"mode":"fixture"}'

    dacl = win32security.GetNamedSecurityInfo(
        str(login), win32security.SE_FILE_OBJECT, win32security.DACL_SECURITY_INFORMATION,
    ).GetSecurityDescriptorDacl()
    dacl.AddAccessAllowedAce(win32security.ACL_REVISION, 0x120089,
                             win32security.ConvertStringSidToSid("S-1-1-0"))  # Everyone
    win32security.SetNamedSecurityInfo(
        str(login), win32security.SE_FILE_OBJECT, win32security.DACL_SECURITY_INFORMATION,
        None, None, dacl, None,
    )
    with pytest.raises(OSError, match="another Windows account"):
        codex_windows.read_private_auth(login)


def test_fresh_private_runtime_protects_children(tmp_path, monkeypatch):
    monkeypatch.setattr("tempfile.tempdir", str(tmp_path))
    runtime = Path(codex_windows.private_runtime_directory("sellbird-runtime-test-"))
    child = runtime / "auth.json"
    child.write_text("fixture", encoding="utf-8")
    assert runtime.parent == tmp_path
    assert codex_windows.read_private_auth(child) == "fixture"


def test_administrators_file_owner_must_be_the_process_default(monkeypatch):
    import win32security

    descriptor = win32security.ConvertStringSecurityDescriptorToSecurityDescriptor(
        "O:BAD:P(A;;FA;;;BA)", win32security.SDDL_REVISION_1,
    )
    monkeypatch.setattr(win32security, "GetSecurityInfo", lambda *_: descriptor)
    monkeypatch.setattr(codex_windows, "_default_owner_sid", lambda: codex_windows._ADMINISTRATORS_SID)
    codex_windows._verify_acl(None)
    with pytest.raises(OSError, match="owned and protected"):
        codex_windows._verify_acl(None, directory=True)

    monkeypatch.setattr(codex_windows, "_default_owner_sid", codex_windows._user_sid)
    with pytest.raises(OSError, match="owned and protected"):
        codex_windows._verify_acl(None)


def test_closing_job_terminates_the_cli_and_its_descendant():
    import win32api
    import win32con
    import win32event

    stub = (
        "import subprocess, sys, time\n"
        "input()\n"
        "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'])\n"
        "print(child.pid, flush=True)\n"
        "time.sleep(30)\n"
    )
    proc = subprocess.Popen(
        [sys.executable, "-B", "-u", "-c", stub], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        text=True, creationflags=subprocess.CREATE_NO_WINDOW,
    )
    job = descendant = None
    try:
        job = codex_windows.WindowsCodexJob(proc.pid)
        proc.stdin.write("run\n")
        proc.stdin.flush()
        child_pid = int(proc.stdout.readline())
        descendant = win32api.OpenProcess(win32con.SYNCHRONIZE, False, child_pid)
        job.close()
        proc.wait(timeout=4)
        assert win32event.WaitForSingleObject(descendant, 4000) == win32con.WAIT_OBJECT_0
    finally:
        if job is not None:
            job.close()
        if descendant is not None:
            descendant.Close()
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=4)
        proc.stdin.close()
        proc.stdout.close()
