"""Check stage isolation in the actual rendered application definition."""

import json
from pathlib import Path
import unittest

from jinja2 import Environment, StrictUndefined
import yaml


ROOT = Path(__file__).resolve().parents[1]


class ApplicationStage(unittest.TestCase):
    def render(self, stage):
        values = json.loads((ROOT / 'config/defaults.json').read_text())
        values.update(name='synthetic-' + stage, slug='synthetic', environment=stage,
                      tenant_id='synthetic', application_odoo_uid=1000,
                      application_odoo_gid=1001)
        template = Environment(undefined=StrictUndefined).from_string(
            (ROOT / 'ansible/roles/application/templates/compose.yml.j2').read_text())
        return yaml.safe_load(template.render(**values))

    def test_nonproduction_has_internal_mail_sink_without_public_smtp(self):
        for stage in ('dev', 'stg'):
            with self.subTest(stage=stage):
                config = self.render(stage)
                app = config['services']['odoo']
                sink = config['services']['mailpit']
                self.assertEqual(app['environment']['AIX_DEPLOYMENT_ENV'], stage)
                self.assertIn('mail', app['networks'])
                self.assertTrue(config['networks']['mail']['internal'])
                self.assertEqual(sink['networks'], ['mail'])
                self.assertEqual(sink['ports'], ['127.0.0.1:8025:8025'])
                self.assertNotIn('egress', sink['networks'])

    def test_production_does_not_inherit_development_mail_mode(self):
        config = self.render('prd')
        app = config['services']['odoo']
        self.assertEqual(app['environment']['AIX_DEPLOYMENT_ENV'], 'prd')
        self.assertNotIn('mailpit', config['services'])
        self.assertNotIn('mailpit', app['depends_on'])
        self.assertNotIn('mail', config['networks'])
        self.assertEqual(app['user'], '1000:1001')


if __name__ == '__main__':
    unittest.main()
