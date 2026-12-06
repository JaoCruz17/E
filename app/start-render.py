"""Render demo bootstrap. Require access protection before opening the HTTP port."""
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from vo_access import AccessStore


def configure(env):
    secret = env.pop('OFFICE_DEMO_PASSCODE', '')
    if not isinstance(secret, str) or not 12 <= len(secret) <= 200:
        raise ValueError('Set OFFICE_DEMO_PASSCODE in Render to a private passphrase of 12–200 characters.')
    port = str(env.get('PORT') or '10000')
    if not port.isdigit() or not 1 <= int(port) <= 65535:
        raise ValueError('Invalid PORT.')
    env['VO_PORT'] = port
    env.setdefault('VO_STATUS_DIR', '/tmp/office-demo')
    env.setdefault('VO_CONFIG', str(Path(env['VO_STATUS_DIR']) / 'vo-config.json'))
    Path(env['VO_STATUS_DIR']).mkdir(parents=True, exist_ok=True)
    store = AccessStore(env['VO_STATUS_DIR'], env=env)
    if not store.check_passcode(secret):
        store.set_passcode(secret)
    if not store.protected:
        raise ValueError('Office protection could not be initialized.')
    return port


if __name__ == '__main__':
    try:
        configure(os.environ)
    except ValueError as exc:
        raise SystemExit(str(exc)) from None
    os.chdir(ROOT)
    os.execv(sys.executable, [sys.executable, '-u', str(ROOT / 'server.py')])
