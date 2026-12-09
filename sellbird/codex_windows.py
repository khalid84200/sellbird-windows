"""Windows filesystem and process containment for Sellbird's Codex runtime."""

from __future__ import annotations

import tempfile
import uuid
from pathlib import Path

import pywintypes
import win32api
import win32con
import win32file
import win32job
import win32security


_MAX_AUTH_BYTES = 1024 * 1024
_FILE_AND_OWNER = (win32security.OWNER_SECURITY_INFORMATION
                   | win32security.DACL_SECURITY_INFORMATION)
_ADMINISTRATORS_SID = "S-1-5-32-544"
_TRUSTED_SYSTEM_SIDS = frozenset({"S-1-5-18", _ADMINISTRATORS_SID})


def _user_sid() -> str:
    token = win32security.OpenProcessToken(win32api.GetCurrentProcess(), win32con.TOKEN_QUERY)
    try:
        sid, _ = win32security.GetTokenInformation(token, win32security.TokenUser)
        return win32security.ConvertSidToStringSid(sid)
    finally:
        token.Close()


def _default_owner_sid() -> str:
    token = win32security.OpenProcessToken(win32api.GetCurrentProcess(), win32con.TOKEN_QUERY)
    try:
        owner = win32security.GetTokenInformation(token, win32security.TokenOwner)
        return win32security.ConvertSidToStringSid(owner)
    finally:
        token.Close()


def _create_private_directory(path: Path) -> None:
    sid = _user_sid()
    attributes = pywintypes.SECURITY_ATTRIBUTES()
    attributes.SECURITY_DESCRIPTOR = win32security.ConvertStringSecurityDescriptorToSecurityDescriptor(
        f"O:{sid}D:P(A;OICI;FA;;;{sid})(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)",
        win32security.SDDL_REVISION_1,
    )
    win32file.CreateDirectory(str(path), attributes)


def _verify_acl(handle, *, directory: bool = False) -> None:
    sid = _user_sid()
    security = win32security.GetSecurityInfo(handle, win32security.SE_FILE_OBJECT, _FILE_AND_OWNER)
    owner = security.GetSecurityDescriptorOwner()
    owner_sid = win32security.ConvertSidToStringSid(owner) if owner is not None else ""
    dacl = security.GetSecurityDescriptorDacl()
    # Windows can assign Administrators by default to files created by an
    # elevated process. The private directory still names the user explicitly.
    owned_by_account = owner_sid == sid or (
        not directory and owner_sid == _ADMINISTRATORS_SID and owner_sid == _default_owner_sid()
    )
    if not owned_by_account or dacl is None:
        raise OSError("The Windows Codex login must be owned and protected by this Windows account.")
    if directory and not security.GetSecurityDescriptorControl()[0] & win32security.SE_DACL_PROTECTED:
        raise OSError("The Windows Codex login directory must have a protected access list.")

    trusted = _TRUSTED_SYSTEM_SIDS | {sid}
    for index in range(dacl.GetAceCount()):
        ace = dacl.GetAce(index)
        ace_type, _ = ace[0]
        if ace_type == win32security.ACCESS_DENIED_ACE_TYPE:
            continue
        if (ace_type != win32security.ACCESS_ALLOWED_ACE_TYPE
                or win32security.ConvertSidToStringSid(ace[2]) not in trusted):
            raise OSError("The Windows Codex login grants access to another Windows account.")


def private_runtime_directory(prefix: str) -> str:
    """Create the runtime root with its protected DACL before writing any files."""
    path = Path(tempfile.gettempdir()) / (prefix + uuid.uuid4().hex)
    try:
        _create_private_directory(path)
    except pywintypes.error:
        raise OSError("Could not create a private Windows directory for Codex.") from None
    return str(path)


def prepare_login_directory(path: Path) -> None:
    """Create a dedicated Codex home or verify its existing owner, type and DACL."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            _create_private_directory(path)
        except pywintypes.error as error:
            if error.winerror != 183:  # already exists
                raise
        directory = win32file.CreateFile(
            str(path), win32con.READ_CONTROL, win32con.FILE_SHARE_READ, None,
            win32con.OPEN_EXISTING,
            win32file.FILE_FLAG_BACKUP_SEMANTICS | win32file.FILE_FLAG_OPEN_REPARSE_POINT,
            None,
        )
        try:
            flags = win32file.GetFileInformationByHandle(directory)[0]
            if not flags & win32con.FILE_ATTRIBUTE_DIRECTORY or flags & win32con.FILE_ATTRIBUTE_REPARSE_POINT:
                raise OSError("The Windows Codex login directory must be a regular directory.")
            _verify_acl(directory, directory=True)
        finally:
            directory.Close()
    except pywintypes.error:
        raise OSError("Could not open or protect the Windows Codex login directory.") from None


def read_private_auth(path: Path) -> str:
    """Verify the ACL and read credentials from the same, read-only file handle."""
    try:
        handle = win32file.CreateFile(
            str(path), win32con.GENERIC_READ | win32con.READ_CONTROL,
            win32con.FILE_SHARE_READ, None, win32con.OPEN_EXISTING,
            win32file.FILE_FLAG_OPEN_REPARSE_POINT, None,
        )
    except pywintypes.error as error:
        if error.winerror in (2, 3):  # file or parent is missing
            raise FileNotFoundError(str(path)) from None
        raise OSError("Could not open the Windows Codex login file.") from None
    try:
        flags = win32file.GetFileInformationByHandle(handle)[0]
        if (flags & (win32con.FILE_ATTRIBUTE_REPARSE_POINT | win32con.FILE_ATTRIBUTE_DIRECTORY)
                or win32file.GetFileType(handle) != win32con.FILE_TYPE_DISK):
            raise OSError("The Windows Codex login must be a regular file.")
        _verify_acl(handle)
        size = win32file.GetFileSize(handle)
        if size > _MAX_AUTH_BYTES:
            raise OSError("The Windows Codex login file is too large.")
        if not size:
            return ""
        _, content = win32file.ReadFile(handle, size)
        return content.decode("utf-8")
    except pywintypes.error:
        raise OSError("Could not verify the Windows Codex login file permissions.") from None
    finally:
        handle.Close()


def is_native_executable(path: Path) -> bool:
    """A native executable can be launched without a cmd/npm wrapper."""
    try:
        return path.suffix.lower() == ".exe" and win32file.GetBinaryType(str(path)) in (0, 6)
    except pywintypes.error:
        return False


class WindowsCodexJob:
    """A non-inheritable job handle whose close kills the CLI and its children."""

    def __init__(self, pid: int):
        self._handle = None
        try:
            self._handle = win32job.CreateJobObject(None, "")
            info = win32job.QueryInformationJobObject(self._handle, win32job.JobObjectExtendedLimitInformation)
            info["BasicLimitInformation"]["LimitFlags"] |= win32job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            win32job.SetInformationJobObject(self._handle, win32job.JobObjectExtendedLimitInformation, info)
            child = win32api.OpenProcess(win32con.PROCESS_SET_QUOTA | win32con.PROCESS_TERMINATE, False, pid)
            try:
                win32job.AssignProcessToJobObject(self._handle, child)
            finally:
                child.Close()
        except pywintypes.error:
            self.close()
            raise OSError("Could not isolate the native Codex process in a Windows job.") from None

    def close(self) -> None:
        if self._handle is not None:
            self._handle.Close()
            self._handle = None
