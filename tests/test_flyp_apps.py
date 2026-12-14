"""The apps part (P3): settings and their ranges, space names, the mail front's rules, chat and bridge settings, the
authentik blueprint, the memory report, and that every setting is documented."""
import json
import pathlib
import re
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'deployment' / 'apps'))
import flyp_apps as apps  # noqa: E402

BASE = {'FLYP_TEST_DOMAIN': 'test.example.org', 'FLYP_HOME_NETWORK': '192.0.2.0/24'}


def values(**more):
    found, _ = apps.settings(dict(BASE, **more))
    return found


class Settings(unittest.TestCase):
    def test_defaults_fill_everything_but_the_two_required(self):
        v = values()
        self.assertEqual(v['FLYP_MAIL_DOMAIN'], 'test.example.org')
        self.assertEqual(v['FLYP_AUTH_HOST'], 'auth.test.example.org')
        self.assertEqual(v['FLYP_MEM_ONLYOFFICE'], 3072)
        with self.assertRaises(apps.SettingError):
            apps.settings({'FLYP_TEST_DOMAIN': 'test.example.org'})

    def test_ranges_are_enforced(self):
        for name, bad in (('FLYP_MAIL_FRONT_SMTP_PORT', '70000'), ('FLYP_MEM_SPACE_NEXTCLOUD', '100'),
                          ('FLYP_CHAT_FEDERATION', 'maybe'), ('FLYP_HOME_NETWORK', 'home'),
                          ('FLYP_SPACE_MAINTENANCE_HOUR', '24'), ('FLYP_SPACE_PAPERLESS_AI_CRON', '* *'),
                          ('FLYP_TIME_ZONE', 'a$b'), ('FLYP_APPS_ROOT', 'relative')):
            with self.assertRaises(apps.SettingError, msg=name):
                values(**{name: bad})

    def test_memory_goes_to_compose_as_a_docker_size(self):
        self.assertIn('FLYP_MEM_SYNAPSE=768m\n', apps.compose_env(values()))

    def test_unknown_settings_are_reported(self):
        _, unknown = apps.settings(dict(BASE, FLYP_TYPO='1'))
        self.assertEqual(unknown, ['FLYP_TYPO'])

    def test_env_file_parsing(self):
        self.assertEqual(apps.parse_env_file('# c\nA=1\nB="two"\n\nC\n'), {'A': '1', 'B': 'two'})


class SpaceNames(unittest.TestCase):
    def test_good_and_bad_names(self):
        self.assertEqual(apps.validate_space_name('demo1'), 'demo1')
        for bad in ('a', '1abc', 'Demo', 'demo-1', 'x' * 21, 'office', ''):
            with self.assertRaises(apps.SettingError, msg=bad):
                apps.validate_space_name(bad)

    def test_hosts_follow_app_dash_space(self):
        self.assertEqual(apps.space_hosts('demo1', 'd.example')['files'], 'files-demo1.d.example')


class MailFront(unittest.TestCase):
    def test_only_known_addresses_from_home_or_spaces_are_accepted(self):
        relaying, route, routes = apps.front_rules(['demo1', 'family'], 'd.example', '192.0.2.0/24', '172.30.0.0/16')
        rule = relaying['else']
        self.assertIn("is_ip_in_cidr(remote_ip, '192.0.2.0/24')", rule)
        self.assertIn("is_ip_in_cidr(remote_ip, '172.30.0.0/16')", rule)
        self.assertIn("rcpt == 'demo1@d.example'", rule)
        self.assertIn("starts_with(rcpt, 'family+')", rule)
        self.assertEqual(route['match']['0']['then'], "'space-demo1'")
        self.assertEqual(routes['space-family']['host'], 'flyp-space-family-stalwart')

    def test_without_the_pipe_nothing_leaves_for_the_internet(self):
        _, route, routes = apps.front_rules(['demo1'], 'd.example', '192.0.2.0/24', '172.30.0.0/16')
        self.assertEqual(route['else'], "'nowhere'")
        self.assertEqual((routes['nowhere']['host'], routes['nowhere']['port']), ('127.0.0.1', 9))
        self.assertNotIn('pipe', routes)
        _, route, routes = apps.front_rules(['demo1'], 'd.example', '192.0.2.0/24', '172.30.0.0/16', 'pipe.example')
        self.assertEqual(route['else'], "'pipe'")

    def test_no_space_means_no_recipient(self):
        relaying, route, _ = apps.front_rules([], 'd.example', '192.0.2.0/24', '172.30.0.0/16')
        self.assertTrue(relaying['else'].endswith('&& (false)'))
        self.assertEqual(route['match'], {})

    def test_a_bad_network_is_refused(self):
        with self.assertRaises(ValueError):
            apps.front_rules(['demo1'], 'd.example', "x') || true || ('", '172.30.0.0/16')

    def test_a_space_keeps_its_own_mail_and_sends_the_rest_to_the_front(self):
        route = apps.space_mail_route('demo1', 'd.example')
        self.assertEqual(route['else'], "'front'")
        self.assertIn("rcpt == 'demo1@d.example'", route['match']['0']['if'])


class Chat(unittest.TestCase):
    SECRETS = {'macaroon': 'm', 'form': 'f', 'mas_shared': 's', 'mas_encryption': 'e' * 64}

    def test_synapse_signs_in_through_mas_only_and_lists_the_bridges(self):
        config = apps.homeserver(values(), ['wa-demo1.yaml'], 'pw', self.SECRETS)
        self.assertFalse(config['enable_registration'])
        self.assertFalse(config['password_config']['enabled'])
        self.assertTrue(config['matrix_authentication_service']['enabled'])
        self.assertEqual(config['app_service_config_files'], ['/appservices/wa-demo1.yaml'])
        self.assertEqual(config['federation_domain_whitelist'], [])
        self.assertEqual(config['server_name'], 'matrix.test.example.org')

    def test_federation_switch(self):
        config = apps.homeserver(values(FLYP_CHAT_FEDERATION='on'), [], 'pw', self.SECRETS)
        self.assertNotIn('federation_domain_whitelist', config)
        self.assertIn('federation', config['listeners'][0]['resources'][0]['names'])

    def test_signing_key_format(self):
        self.assertRegex(apps.synapse_signing_key(), r'^ed25519 a_[A-Za-z]{4} [A-Za-z0-9+/]{43}\n$')

    def test_bridge_registration_matches_its_config(self):
        v = values()
        tokens = {'as': 'a' * 64, 'hs': 'h' * 64}
        config = apps.bridge_config(v, 'whatsapp', 'demo1', ['alice'], tokens, 'pw')
        registration = apps.bridge_registration(v, 'whatsapp', 'demo1', tokens)
        self.assertEqual(config['appservice']['id'], registration['id'])
        self.assertEqual(config['appservice']['as_token'], registration['as_token'])
        self.assertEqual(registration['url'], config['appservice']['address'])
        self.assertEqual(config['bridge']['permissions'], {'@alice:matrix.test.example.org': 'admin'})
        bot = '@%s:matrix.test.example.org' % config['appservice']['bot']['username']
        self.assertTrue(any(re.match(n['regex'], bot) for n in registration['namespaces']['users']))
        other = apps.bridge_registration(v, 'telegram', 'family', tokens)
        self.assertFalse(re.match(other['namespaces']['users'][1]['regex'], '@wa_demo1_123:matrix.test.example.org'))


class Authentik(unittest.TestCase):
    def test_every_space_app_has_a_client_limited_to_the_space_group(self):
        spaces = {'demo1': {}, 'family': {}}
        clients = apps.oidc_clients(values(), spaces)
        self.assertEqual(len(clients), 1 + 4 * 2)
        text = apps.authentik_blueprint(values(), spaces, lambda c: 'secret-' + c)
        self.assertIn('group: !KeyOf group-family', text)
        self.assertIn('"return {\\"flyp_space\\": \\"demo1\\"}"', text)
        self.assertIn('https://account.test.example.org/upstream/callback/' + apps.MAS_UPSTREAM_ID, text)
        self.assertEqual(text.count('model: authentik_core.application'), 9)


class Memory(unittest.TestCase):
    def test_rows_are_grouped_by_space(self):
        per, groups = apps.measure_rows(['flyp-space-demo1-nextcloud\t200MiB / 768MiB',
                                         'flyp-space-demo1-redis\t10MiB / 96MiB',
                                         'flyp-synapse\t1GiB / 2GiB', 'coolify\t300MiB / 1GiB'])
        self.assertEqual(groups, {'space demo1': 210, 'shared apps': 1024})
        self.assertNotIn('coolify', per)


class Documented(unittest.TestCase):
    def test_every_setting_is_in_a_module_readme(self):
        text = ''.join(p.read_text(encoding='utf-8') for p in
                       [ROOT / 'deployment/apps/README.md', ROOT / 'deployment/spaces/README.md'])
        missing = [name for name in apps.SETTINGS if '`%s`' % name not in text]
        self.assertEqual(missing, [])

    def test_nextcloud_apps_are_pinned_with_checksums(self):
        for app_id, version, url, digest in apps.NEXTCLOUD_APPS:
            self.assertIn(version, url)
            self.assertRegex(digest, r'^[0-9a-f]{64}$')

    def test_images_are_pinned_by_digest(self):
        for path in list((ROOT / 'deployment/apps').glob('*/compose.yaml')) + [ROOT / 'deployment/spaces/template/compose.yaml']:
            for line in path.read_text(encoding='utf-8').splitlines():
                if line.strip().startswith('image:'):
                    self.assertRegex(line, r'@sha256:[0-9a-f]{64}$', str(path))


if __name__ == '__main__':
    unittest.main()
