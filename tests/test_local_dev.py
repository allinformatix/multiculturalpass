"""Verify the local pilot cannot expose its database or application network."""

import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('local_dev', ROOT / 'scripts/local_dev.py')
dev = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dev)


class LocalPilotTests(unittest.TestCase):
    def test_first_initialization_creates_private_runtime_without_previous_config(self):
        with tempfile.TemporaryDirectory() as folder:
            runtime = Path(folder) / 'fresh-runtime'
            with patch.object(dev, 'RUNTIME', runtime), patch.object(
                    dev, 'export_addons', return_value=runtime / 'addons'):
                dev.init(Path('/synthetic/modules'))
            cfg = json.loads((runtime / 'compose.json').read_text())
            self.assertEqual(runtime.stat().st_mode & 0o777, 0o700)
            self.assertEqual(cfg['name'], dev.PROJECT)
            self.assertTrue((runtime / 'admin-password').read_text() !=
                            (runtime / 'postgres-password').read_text())
            self.assertTrue((runtime / 'admin-password').read_text() not in json.dumps(cfg))

    def test_only_proxy_and_mail_viewer_publish_loopback_ports(self):
        lock = json.loads(dev.LOCK.read_text())
        cfg = dev.configuration(Path('/synthetic/runtime'), Path('/synthetic/addons'), lock)
        services = cfg['services']
        self.assertEqual(services['proxy']['ports'], ['127.0.0.1:18069:8080'])
        self.assertEqual(services['mailpit']['ports'], ['127.0.0.1:18025:8025'])
        for name in ('odoo', 'db'):
            self.assertNotIn('ports', services[name])
            self.assertNotIn('edge', services[name]['networks'])
            self.assertNotIn('network_mode', services[name])
        for name in ('database', 'application'):
            self.assertTrue(cfg['networks'][name]['internal'])
        self.assertTrue(any('/mnt/extra-addons:ro' in value
                            for value in services['odoo']['volumes']))
        self.assertEqual(services['odoo']['environment']['AIX_DEPLOYMENT_ENV'], 'dev')
        self.assertEqual(services['db']['environment'], {
            'POSTGRES_PASSWORD_FILE': '/run/secrets/postgres-password'})
        for service in services.values():
            self.assertNotIn('privileged', service)
            self.assertIn('no-new-privileges:true', service['security_opt'])

    def test_reinitialization_preserves_credentials_and_rejects_changed_lock(self):
        with tempfile.TemporaryDirectory() as folder:
            runtime = Path(folder)
            lock = json.loads(dev.LOCK.read_text())
            (runtime / 'compose.json').write_text('{}')
            (runtime / 'lock.json').write_text(json.dumps(lock))
            password = runtime / 'admin-password'
            password.write_text('synthetic-sentinel')
            with patch.object(dev, 'RUNTIME', runtime), patch.object(dev, 'run') as run:
                dev.init(Path('/does-not-need-to-exist'))
                run.assert_not_called()
                self.assertEqual(password.read_text(), 'synthetic-sentinel')
                changed = dict(lock, modules_commit='0' * 40)
                (runtime / 'lock.json').write_text(json.dumps(changed))
                with self.assertRaisesRegex(SystemExit, 'another lock'):
                    dev.init(Path('/does-not-need-to-exist'))
                self.assertEqual(password.read_text(), 'synthetic-sentinel')

    def test_addon_update_rejects_image_changes_before_touching_containers(self):
        with tempfile.TemporaryDirectory() as folder:
            runtime = Path(folder)
            lock = json.loads(dev.LOCK.read_text())
            previous = json.loads(json.dumps(lock))
            previous['images']['odoo'] = 'odoo:18.0@sha256:' + '0' * 64
            (runtime / 'lock.json').write_text(json.dumps(previous))
            with patch.object(dev, 'RUNTIME', runtime), patch.object(dev, 'run') as run:
                with self.assertRaisesRegex(SystemExit, 'separate migration'):
                    dev.upgrade(Path('/unused'))
                run.assert_not_called()

    def test_addon_selection_changes_are_never_silent(self):
        with tempfile.TemporaryDirectory() as folder:
            runtime = Path(folder)
            lock = json.loads(dev.LOCK.read_text())
            previous = dict(lock, addons=lock['addons'][:-1])
            (runtime / 'lock.json').write_text(json.dumps(previous))
            with patch.object(dev, 'RUNTIME', runtime), patch.object(dev, 'run') as run:
                with self.assertRaisesRegex(SystemExit, '--install-new-addons'):
                    dev.upgrade(Path('/unused'))
                run.assert_not_called()
                previous['addons'] = lock['addons'] + ['synthetic_removed_addon']
                (runtime / 'lock.json').write_text(json.dumps(previous))
                with self.assertRaisesRegex(SystemExit, 'Removing addons'):
                    dev.upgrade(Path('/unused'), allow_new_addons=True)
                run.assert_not_called()


if __name__ == '__main__':
    unittest.main()
