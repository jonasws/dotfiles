#!/usr/bin/env python3
"""Exit 0 when the keychain file given as the only argument is unlocked, 1 when
it is locked or cannot be opened. Reads the lock state with
SecKeychainGetStatus, which never shows a dialog: `security find-generic-password`
on a locked keychain pops the macOS keychain-password prompt instead of failing.
Used by bin/host-secrets-keychain, which runs it with -I under mise's python3
(or /usr/bin/python3 when mise is missing); stdlib only.
"""
import ctypes
import sys

K_SEC_UNLOCK_STATE_STATUS = 1


def unlocked(path):
    sec = ctypes.CDLL("/System/Library/Frameworks/Security.framework/Security")
    ref = ctypes.c_void_p()
    if sec.SecKeychainOpen(path.encode(), ctypes.byref(ref)) != 0 or not ref:
        return False
    status = ctypes.c_uint32()
    if sec.SecKeychainGetStatus(ref, ctypes.byref(status)) != 0:
        return False
    return bool(status.value & K_SEC_UNLOCK_STATE_STATUS)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: keychain-unlocked.py KEYCHAIN")
    sys.exit(0 if unlocked(sys.argv[1]) else 1)
