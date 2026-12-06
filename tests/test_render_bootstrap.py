"""Cloud demo bootstrap: isolated files only, no cloud calls."""
import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'app'))
spec=importlib.util.spec_from_file_location('render_bootstrap',ROOT/'app/start-render.py')
bootstrap=importlib.util.module_from_spec(spec)
spec.loader.exec_module(bootstrap)


class BootstrapTests(unittest.TestCase):
    def test_missing_secret_fails_closed(self):
        with self.assertRaises(ValueError):bootstrap.configure({})
    def test_short_secret_fails_closed(self):
        with self.assertRaises(ValueError):bootstrap.configure({'OFFICE_DEMO_PASSCODE':'short'})
    def test_port_secret_hash_and_session_survive_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            env={'OFFICE_DEMO_PASSCODE':'fixture-only-passphrase','PORT':'12345','VO_STATUS_DIR':tmp}
            self.assertEqual(bootstrap.configure(env),'12345')
            self.assertEqual(env['VO_PORT'],'12345');self.assertNotIn('OFFICE_DEMO_PASSCODE',env)
            store=bootstrap.AccessStore(tmp,env=env);self.assertTrue(store.protected)
            self.assertNotIn('fixture-only-passphrase',(Path(tmp)/'access.json').read_text())
            session=store.create_session();env['OFFICE_DEMO_PASSCODE']='fixture-only-passphrase'
            bootstrap.configure(env);self.assertTrue(bootstrap.AccessStore(tmp,env=env).session_valid(session))
    def test_changed_secret_invalidates_session(self):
        with tempfile.TemporaryDirectory() as tmp:
            env={'OFFICE_DEMO_PASSCODE':'fixture-only-passphrase','VO_STATUS_DIR':tmp};bootstrap.configure(env)
            store=bootstrap.AccessStore(tmp,env=env);session=store.create_session()
            env['OFFICE_DEMO_PASSCODE']='different-fixture-passphrase';bootstrap.configure(env)
            store=bootstrap.AccessStore(tmp,env=env);self.assertFalse(store.session_valid(session));self.assertTrue(store.check_passcode('different-fixture-passphrase'))
    def test_invalid_port_fails(self):
        for value in ['0','65536','invalid']:
            with self.assertRaises(ValueError):bootstrap.configure({'OFFICE_DEMO_PASSCODE':'fixture-only-passphrase','PORT':value})


if __name__=='__main__':unittest.main()
