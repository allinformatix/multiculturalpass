#!/usr/bin/env python3
"""Synthetic, isolated loopback DEV; adapted from the reviewed platform template."""

import argparse
from datetime import datetime, timezone
import io
import json
from pathlib import Path
import re
import secrets
import subprocess
import tarfile
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / '.runtime/local-dev'
DATABASE = 'mcp_dev'
PROJECT = 'mcp-local-dev'
LOCK = ROOT / 'config/local-dev.lock.json'
WEBSITE_SETUP = '''
assert env.cr.dbname == 'mcp_dev'
if env['ir.module.module'].search_count([('name', '=', 'mcp_website'), ('state', '=', 'installed')]):
    from odoo.addons.mcp_website.setup import configure_website
    website = env.ref('website.default_website')
    marker = 'mcp.website.configured.%s' % website.id
    if env['ir.config_parameter'].sudo().get_param(marker) != 'true':
        env.company.currency_id = env.ref('base.EUR')
        configure_website(env, website)
        env.cr.commit()
print('Optional website project setup checked; existing configuration preserved.')
'''


def run(args, **kwargs):
    return subprocess.run(args, check=True, **kwargs)


def compose(*args, **kwargs):
    return run(['docker', 'compose', '--project-name', PROJECT,
                '-f', str(RUNTIME / 'compose.json'), *args], **kwargs)


def configuration(runtime, addons, lock):
    """Compose contains file references, never credential values."""
    def mount(source, target):
        return f'{runtime / source}:{target}:ro'

    services = {
        'db': {
            'image': lock['images']['postgres'],
            'environment': {'POSTGRES_PASSWORD_FILE': '/run/secrets/postgres-password'},
            'volumes': ['postgres:/var/lib/postgresql/data',
                        mount('postgres-password', '/run/secrets/postgres-password'),
                        mount('bootstrap.sql', '/docker-entrypoint-initdb.d/10-odoo.sql')],
            'networks': ['database'],
            'healthcheck': {'test': ['CMD', 'pg_isready', '-U', 'postgres'],
                            'interval': '3s', 'timeout': '3s', 'retries': 30},
        },
        'odoo': {
            'image': lock['images']['odoo'],
            'entrypoint': ['/usr/bin/odoo'],
            'command': ['-c', '/etc/odoo/odoo.conf'],
            'environment': {'AIX_DEPLOYMENT_ENV': 'dev'},
            'depends_on': {'db': {'condition': 'service_healthy'},
                           'mailpit': {'condition': 'service_started'}},
            'volumes': ['filestore:/var/lib/odoo', f'{addons}:/mnt/extra-addons:ro',
                        mount('odoo.conf', '/etc/odoo/odoo.conf'),
                        mount('admin-password', '/run/secrets/admin-password')],
            'networks': ['database', 'application'],
            'cap_drop': ['ALL'],
            'healthcheck': {
                'test': ['CMD', 'python3', '-c',
                         "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8069/web/health', timeout=4)"],
                'interval': '5s', 'timeout': '5s', 'retries': 30, 'start_period': '30s'},
        },
        'proxy': {
            'image': lock['images']['nginx'],
            'ports': ['127.0.0.1:18069:8080'],
            'volumes': [mount('nginx.conf', '/etc/nginx/nginx.conf')],
            'networks': ['application', 'edge'],
            'depends_on': {'odoo': {'condition': 'service_healthy'}},
        },
        'mailpit': {
            'image': lock['images']['mailpit'],
            'ports': ['127.0.0.1:18025:8025'],
            'networks': ['application', 'edge'],
            'environment': {'MP_MAX_MESSAGES': '500', 'MP_DISABLE_VERSION_CHECK': 'true'},
        },
    }
    for service in services.values():
        service['security_opt'] = ['no-new-privileges:true']
        service['logging'] = {'driver': 'local', 'options': {'max-size': '10m', 'max-file': '3'}}
    return {'name': PROJECT, 'services': services,
            'volumes': {'postgres': {}, 'filestore': {}},
            'networks': {'database': {'internal': True},
                         'application': {'internal': True}, 'edge': {}}}


def validate_lock(lock):
    if lock['modules_series'] != '18.0':
        raise SystemExit('This pilot supports Odoo 18.0 only; major migrations are separate.')
    if not re.fullmatch(r'[0-9a-f]{40}', lock['modules_commit']):
        raise SystemExit('The module lock must use a complete commit SHA.')
    if any(not re.fullmatch(r'[a-z][a-z0-9_]+', name) for name in lock['addons']):
        raise SystemExit('Invalid addon selection.')
    if any(not re.fullmatch(r'.+@sha256:[0-9a-f]{64}', pin) for pin in lock['images'].values()):
        raise SystemExit('All images must be digest pinned.')


def export_addons(modules, lock):
    remote = run(['git', '-C', str(modules), 'remote', 'get-url', 'origin'],
                 capture_output=True, text=True).stdout.strip()
    if remote.removesuffix('.git') != lock['modules_repository'].removesuffix('.git'):
        raise SystemExit('Use the authorized modules checkout with its original HTTPS remote.')
    archive = run(['git', '-C', str(modules), 'archive', lock['modules_commit'],
                   *lock['addons']], capture_output=True).stdout
    addons = RUNTIME / 'addons' / lock['modules_commit']
    addons.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(archive)) as bundle:
        bundle.extractall(addons, filter='data')
    return addons


def init(modules):
    lock = json.loads(LOCK.read_text())
    validate_lock(lock)
    if (RUNTIME / 'compose.json').exists():
        if json.loads((RUNTIME / 'lock.json').read_text()) != lock:
            raise SystemExit('Existing DEV uses another lock. Upgrade explicitly; do not replace its data.')
        print('DEV already initialized; data and credentials preserved.')
        return
    RUNTIME.mkdir(parents=True, exist_ok=True, mode=0o700)
    RUNTIME.chmod(0o700)
    addons = export_addons(modules, lock)
    db_password = secrets.token_hex(32)
    files = {
        'postgres-password': secrets.token_hex(32),
        'admin-password': secrets.token_hex(24),
        'bootstrap.sql': f"CREATE ROLE odoo LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD '{db_password}';\nCREATE DATABASE {DATABASE} OWNER odoo;\n",
        'odoo.conf': f'''[options]
admin_passwd = {secrets.token_hex(32)}
db_host = db
db_user = odoo
db_password = {db_password}
db_name = {DATABASE}
dbfilter = ^{DATABASE}$
list_db = False
proxy_mode = True
workers = 0
max_cron_threads = 1
data_dir = /var/lib/odoo
addons_path = /mnt/extra-addons
smtp_server = mailpit
smtp_port = 1025
log_level = warn
log_handler = werkzeug:WARNING,odoo.sql_db:CRITICAL
''',
        'nginx.conf': '''events {}
http {
  access_log off;
  server_tokens off;
  server {
    listen 8080;
    client_max_body_size 2m;
    location ^~ /web/database { return 404; }
    location / {
      proxy_pass http://odoo:8069;
      proxy_set_header Host $http_host;
      proxy_set_header X-Forwarded-Host $http_host;
      proxy_set_header X-Forwarded-For $remote_addr;
      proxy_set_header X-Forwarded-Proto $scheme;
      proxy_cookie_flags session_id httponly samesite=lax;
    }
  }
}
''',
        'lock.json': json.dumps(lock, indent=2) + '\n',
    }
    for name, content in files.items():
        path = RUNTIME / name
        path.write_text(content)
        # Directory is 0700; the unprivileged container can read its explicit bind mounts.
        path.chmod(0o644)
    (RUNTIME / 'compose.json').write_text(json.dumps(configuration(RUNTIME, addons, lock), indent=2) + '\n')
    print('Initialized synthetic DEV. Login admin; password file .runtime/local-dev/admin-password.')


def shell(source):
    compose('run', '--rm', '--no-deps', '-T', 'odoo', 'shell', '-c',
            '/etc/odoo/odoo.conf', '-d', DATABASE, '--no-http', input=source, text=True)


def up():
    compose('up', '-d', '--wait', '--wait-timeout', '120', 'db', 'mailpit')
    installed = compose('exec', '-T', 'db', 'psql', '-U', 'postgres', '-d', DATABASE,
                        '-Atc', "SELECT to_regclass('public.ir_module_module') IS NOT NULL",
                        capture_output=True, text=True).stdout.strip() == 't'
    if not installed:
        addons = ','.join(json.loads(LOCK.read_text())['addons'])
        compose('run', '--rm', '--no-deps', '-T', 'odoo', '-c', '/etc/odoo/odoo.conf',
                '-d', DATABASE, '-i', addons, '--load-language=de_DE',
                '--without-demo=all', '--stop-after-init', '--no-http')
    shell('''from pathlib import Path
import base64
assert env.cr.dbname == 'mcp_dev'
params = env['ir.config_parameter'].sudo()
if params.get_param('mcp.dev.initialized') != 'true':
    env.ref('base.user_admin').write({'login': 'admin', 'password': Path('/run/secrets/admin-password').read_text().strip()})
    env.company.write({'name': 'Synthetic MultiCulturalPass DEV',
        'aix_brand_name': 'MultiCulturalPass', 'aix_brand_primary': '#6B43D6',
        'aix_brand_accent': '#BCA5FF',
        'aix_brand_logo': base64.b64encode(Path('/mnt/extra-addons/mcp_branding/static/src/img/logo.png').read_bytes()),
        'aix_brand_favicon': base64.b64encode(Path('/mnt/extra-addons/mcp_branding/static/src/img/favicon.png').read_bytes())})
    params.set_param('web.base.url', 'http://127.0.0.1:18069')
    params.set_param('mcp.dev.initialized', 'true')
    env.cr.commit()
print('DEV bootstrap checked; existing configuration and credentials preserved.')
''')
    shell(WEBSITE_SETUP)
    compose('up', '-d', '--wait', '--wait-timeout', '180')
    verify()


def verify():
    for path in ('/web/health', '/web/login'):
        with urllib.request.urlopen('http://127.0.0.1:18069' + path, timeout=20) as response:
            assert response.status == 200
            body = response.read().decode()
            if path == '/web/login':
                assert 'name="login"' in body and '--mcp-primary:' in body
    with urllib.request.urlopen('http://127.0.0.1:18025/api/v1/info', timeout=10) as response:
        assert response.status == 200
    try:
        urllib.request.urlopen('http://127.0.0.1:18069/web/database/manager', timeout=10)
    except urllib.error.HTTPError as error:
        assert error.code == 404
    else:
        raise AssertionError('Database manager must not be exposed.')
    print('Odoo health/login and Mailpit HTTP checks passed. Synthetic DEV only.')


def upgrade(modules, allow_new_addons=False):
    """Explicit same-image addon update, with stopped-app DB and filestore checkpoint."""
    lock = json.loads(LOCK.read_text())
    validate_lock(lock)
    previous = json.loads((RUNTIME / 'lock.json').read_text())
    if any(lock[key] != previous[key] for key in (
            'images', 'modules_series', 'modules_repository')):
        raise SystemExit('Image, repository or major changes need a separate migration.')
    if set(previous['addons']) - set(lock['addons']):
        raise SystemExit('Removing addons needs a separate migration.')
    added = [name for name in lock['addons'] if name not in previous['addons']]
    if added and not allow_new_addons:
        raise SystemExit('New addons require explicit --install-new-addons approval by the operator.')
    if lock == previous:
        print('Already using the selected addon commit; no update performed.')
        return
    addons = export_addons(modules, lock)
    backup = RUNTIME / 'backups' / datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    backup.mkdir(parents=True, mode=0o700)
    for name in ('compose.json', 'lock.json'):
        (backup / name).write_bytes((RUNTIME / name).read_bytes())
    compose('up', '-d', '--wait', 'db')
    compose('stop', 'proxy', 'odoo')
    for name, command in (
            ('database.dump', ('exec', '-T', 'db', 'pg_dump', '-U', 'postgres', '-Fc', DATABASE)),
            ('filestore.tar', ('run', '--rm', '--no-deps', '-T', '--entrypoint', '/bin/tar',
                               'odoo', '-C', '/var/lib/odoo', '-cf', '-', '.'))):
        path = backup / name
        with path.open('xb') as output:
            path.chmod(0o600)
            compose(*command, stdout=output)
    # The checkpoint retains the old source lock and compose definition. Never auto-rollback data.
    current_config = json.loads((RUNTIME / 'compose.json').read_text())
    next_config = configuration(RUNTIME, addons, lock)
    next_config['volumes'] = current_config['volumes']
    (RUNTIME / 'compose.json').write_text(json.dumps(next_config, indent=2) + '\n')
    (RUNTIME / 'lock.json').write_text(json.dumps(lock, indent=2) + '\n')
    try:
        command = ['run', '--rm', '--no-deps', '-T', 'odoo', '-c', '/etc/odoo/odoo.conf',
                   '-d', DATABASE, '-u', ','.join(previous['addons']), '--without-demo=all',
                   '--stop-after-init', '--no-http']
        if added:
            command += ['-i', ','.join(added)]
        compose(*command)
        shell(WEBSITE_SETUP)
        compose('up', '-d', '--wait', '--wait-timeout', '180')
        verify()
    except (subprocess.CalledProcessError, OSError, AssertionError) as error:
        (RUNTIME / 'upgrade-failed').write_text(str(backup))
        try:
            compose('stop', 'proxy', 'odoo')
        except subprocess.CalledProcessError:
            pass
        raise SystemExit(f'Update failed; automatic restart is blocked. Checkpoint: {backup}') from error
    print(f'Addon update passed; DB and filestore checkpoint: {backup}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['init', 'up', 'stop', 'status', 'verify', 'upgrade'])
    parser.add_argument('--modules-dir', type=Path,
                        default=ROOT / '.runtime/multiculturalpass-modules')
    parser.add_argument('--install-new-addons', action='store_true',
                        help='Explicitly permit additions in the reviewed lock; never removals or image changes.')
    args = parser.parse_args()
    if args.command == 'init':
        init(args.modules_dir.resolve())
        return
    if not (RUNTIME / 'compose.json').exists():
        parser.error('Run init first.')
    if (RUNTIME / 'upgrade-failed').exists() and args.command not in ('stop', 'status'):
        parser.error('Previous update failed. Resolve using the saved checkpoint before restarting.')
    if args.command in ('up', 'verify') and (
            json.loads((RUNTIME / 'lock.json').read_text()) != json.loads(LOCK.read_text())):
        parser.error('Runtime and source lock differ; explicit upgrade required.')
    if args.command == 'up':
        up()
    elif args.command == 'upgrade':
        upgrade(args.modules_dir.resolve(), allow_new_addons=args.install_new_addons)
    elif args.command == 'stop':
        compose('stop')
    elif args.command == 'status':
        compose('ps')
    else:
        verify()


if __name__ == '__main__':
    main()
