"""Offline tests: no real keys, no paid API calls. AGPL-3.0-or-later."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import urllib.error
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import community_openrouter as setup


class SetupTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.env=patch.dict(os.environ,{'VO_OPENCODE_CONFIG_DIR':self.tmp.name+'/config'})
        self.env.start()
        self.models=patch.object(setup,'models',return_value=[{'id':'example/tool-model'}])
        self.models.start()

    def tearDown(self):
        self.models.stop()
        self.env.stop()
        self.tmp.cleanup()

    def test_secret_storage_and_response(self):
        with patch.object(setup,'_request',return_value={'data':{}}) as request:
            result,code=setup.save({'key':'dummy-test-only','model':'example/tool-model'})
        self.assertEqual(code,200)
        self.assertNotIn('dummy-test-only',json.dumps(result))
        self.assertEqual(setup.key_path().read_text(),'dummy-test-only')
        self.assertEqual(setup.key_path().stat().st_mode&0o777,0o600)
        config=json.loads((setup.config_dir()/'opencode.json').read_text())
        self.assertNotIn('dummy-test-only',json.dumps(config))
        self.assertEqual(config['permission']['*'],'deny')
        self.assertEqual(config['permission']['external_directory'],'deny')
        self.assertEqual(config['enabled_providers'],['openrouter'])
        self.assertTrue(setup.status()['configured'])
        self.assertNotIn('dummy-test-only',json.dumps(setup.status()))
        self.assertEqual(request.call_args.args[0],'https://openrouter.ai/api/v1/key')

    def test_bad_model_does_not_connect(self):
        with patch.object(setup,'_request') as request:
            self.assertEqual(setup.save({'key':'test','model':'https://example.com'})[1],400)
            request.assert_not_called()

    def test_invalid_key_does_not_overwrite(self):
        with patch.object(setup,'_request',return_value={}):
            setup.save({'key':'dummy-original','model':'example/tool-model'})
        with patch.object(setup,'_request',side_effect=urllib.error.HTTPError('https://openrouter.ai/api/v1/key',401,'Unauthorized',{},None)):
            self.assertEqual(setup.save({'key':'dummy-invalid','model':'example/tool-model'})[1],400)
        self.assertEqual(setup.key_path().read_text(),'dummy-original')

    def test_keep_existing_key(self):
        with patch.object(setup,'_request',return_value={}):
            setup.save({'key':'dummy-test','model':'example/tool-model'})
            self.assertEqual(setup.save({'key':'','model':'example/tool-model'})[1],200)
        self.assertEqual(setup.key_path().read_text(),'dummy-test')

    def test_missing_and_malformed_key(self):
        for key in ['', 'bad\nkey', 'bad key', 'á'*10, 'x'*1025]:
            with patch.object(setup,'_request') as request:
                self.assertEqual(setup.save({'key':key,'model':'example/tool-model'})[1],400)
                request.assert_not_called()

    def test_catalog_failure(self):
        with patch.object(setup,'models',side_effect=OSError('offline')):
            result,code=setup.save({'key':'dummy','model':'example/tool-model'})
        self.assertEqual(code,502)
        self.assertNotIn('dummy',json.dumps(result))

    def test_status_before_setup(self):
        self.assertFalse(setup.status()['configured'])

    def seed(self, cfg=None):
        setup.config_dir().mkdir(parents=True, exist_ok=True)
        config = setup.config_dir()/'opencode.json'
        config.write_text(json.dumps(cfg if cfg is not None else {'model':'openrouter/old'}))
        setup.key_path().write_text('dummy-original')
        return config

    def save_dummy(self):
        with patch.object(setup, '_request', return_value={}):
            return setup.save({'key':'dummy-replacement','model':'example/tool-model'})

    def test_preserve_custom_settings_and_restrictive_permissions(self):
        original = {'instructions':['rules.md'], 'custom':{'flag':True},
                    'permission':{'*':'deny','read':'deny'}, 'autoupdate':True,
                    'enabled_providers':['other'],
                    'provider':{'other':{'custom':True},'openrouter':{'name':'My router',
                                'options':{'timeout':123,'apiKey':'old-reference'}}}}
        config = self.seed(original)
        result, code = self.save_dummy()
        self.assertEqual(code, 200, result)
        cfg = json.loads(config.read_text())
        for field in ('instructions','custom','permission','autoupdate'):
            self.assertEqual(cfg[field], original[field])
        self.assertEqual(cfg['enabled_providers'], ['other','openrouter'])
        self.assertEqual(cfg['provider']['other'], original['provider']['other'])
        self.assertEqual(cfg['provider']['openrouter']['name'], 'My router')
        self.assertEqual(cfg['provider']['openrouter']['options']['timeout'], 123)
        self.assertEqual(cfg['provider']['openrouter']['options']['apiKey'], '{file:'+str(setup.key_path())+'}')
        self.assertEqual(config.stat().st_mode & 0o777, 0o600)

    def test_invalid_existing_config_never_overwritten(self):
        for raw in ('{bad', '[]', 'null', '{"provider":[]}',
                    '{"provider":{"openrouter":{"options":[]}}}',
                    '{"enabled_providers":"other"}'):
            with self.subTest(raw=raw):
                config = self.seed()
                config.write_text(raw)
                result, code = self.save_dummy()
                self.assertEqual(code, 409, result)
                self.assertEqual(config.read_text(), raw)
                self.assertEqual(setup.key_path().read_text(), 'dummy-original')

    def test_unreadable_existing_config_never_overwritten(self):
        config = self.seed()
        before = config.read_bytes()
        with patch.object(setup, '_read_config', side_effect=PermissionError('test-only')):
            self.assertEqual(self.save_dummy()[1], 409)
        self.assertEqual(config.read_bytes(), before)
        self.assertEqual(setup.key_path().read_text(), 'dummy-original')

    def test_failed_replacement_restores_previous_pair(self):
        for fail_at in (1, 2):
            with self.subTest(fail_at=fail_at):
                config = self.seed()
                before = config.read_bytes()
                real_replace = os.replace
                calls = 0
                def replace(source, target):
                    nonlocal calls
                    calls += 1
                    if calls == fail_at:
                        raise OSError('injected write failure')
                    return real_replace(source, target)
                with patch.object(setup.os, 'replace', side_effect=replace):
                    result, code = self.save_dummy()
                self.assertEqual(code, 500, result)
                self.assertEqual(config.read_bytes(), before)
                self.assertEqual(setup.key_path().read_text(), 'dummy-original')
                self.assertFalse(list(Path(self.tmp.name).rglob('.setup-*')))
                self.assertNotIn('dummy-', json.dumps(result))

    def test_initial_setup_failure_leaves_no_live_key(self):
        real_replace = os.replace
        def replace(source, target):
            if Path(target).name == 'opencode.json':
                raise OSError('injected config failure')
            return real_replace(source, target)
        with patch.object(setup.os, 'replace', side_effect=replace):
            self.assertEqual(self.save_dummy()[1], 500)
        self.assertFalse(setup.key_path().exists())
        self.assertFalse((setup.config_dir()/'opencode.json').exists())
        self.assertFalse(setup.status()['configured'])

    def test_staging_failure_keeps_original_pair(self):
        config = self.seed()
        before = config.read_bytes()
        real_stage = setup._stage_private
        def stage(path, data):
            if path == config:
                raise OSError('injected storage failure')
            return real_stage(path, data)
        with patch.object(setup, '_stage_private', side_effect=stage):
            self.assertEqual(self.save_dummy()[1], 500)
        self.assertEqual(config.read_bytes(), before)
        self.assertEqual(setup.key_path().read_text(), 'dummy-original')
        self.assertFalse(list(Path(self.tmp.name).rglob('.setup-*')))

    def test_rollback_failure_keeps_private_recovery_copy(self):
        config = self.seed()
        real_replace = os.replace
        calls = 0
        def replace(source, target):
            nonlocal calls
            calls += 1
            if calls >= 2:
                raise OSError('storage unavailable')
            return real_replace(source, target)
        with patch.object(setup.os, 'replace', side_effect=replace):
            result, code = self.save_dummy()
        self.assertEqual(code, 500)
        self.assertIn('restauração', result['message'])
        copies = list(Path(self.tmp.name).rglob('.setup-*'))
        self.assertTrue(any(p.read_text() == 'dummy-original' for p in copies))
        self.assertTrue(all(p.stat().st_mode & 0o777 == 0o600 for p in copies))
        self.assertNotIn('dummy-', json.dumps(result))

    def test_status_tolerates_malformed_config(self):
        config = self.seed()
        for raw in ('[]', '{bad', '{"model":42}'):
            config.write_text(raw)
            self.assertFalse(setup.status()['configured'])


if __name__=='__main__':
    unittest.main()
