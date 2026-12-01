"""Secrets (design §16.3), never in a file.

Windows: Credential Manager, through advapi32 with ctypes. Each secret is a generic credential, encrypted by Windows
with your sign-in (DPAPI) and kept for this Windows account on this laptop only. Control Panel > Credential Manager >
Windows Credentials lists them under "Generic Credentials" as MWB/api-key/<provider>.

Linux: the desktop keyring (GNOME Keyring, or any Secret Service), encrypted with your login password and unlocked
when you log in. Seahorse ("Passwords and Keys") lists them under Login as MWB/api-key/<provider>.

read(target) -> Stored or None; write(target, secret, user='', comment=''); delete(target) -> bool. Failures raise
OSError."""
import datetime, sys
from dataclasses import dataclass


@dataclass(frozen=True)
class Stored:
    secret: str
    saved: datetime.datetime        # local time of the last write


def api_key_target(provider_id):
    return f'MWB/api-key/{provider_id}'


if sys.platform == 'win32':
    from mwb.credentials_win import delete, read, write        # noqa: E402,F401
else:
    from mwb.credentials_linux import delete, read, write      # noqa: E402,F401
