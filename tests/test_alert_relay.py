"""The alert relay routes by severity, keeps the rest for the daily summary, hides secrets; the rule file splits."""
import datetime
import importlib.machinery
import importlib.util
import os
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]


def load(name, path):
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(name, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


relay = load('relay', ROOT / 'deployment/base/monitoring/alert-relay/relay.py')
rules = load('flyp_alert_rules', ROOT / 'deployment/base/bin/flyp-alert-rules')
NOW = 1_800_000_000.0
CFG = {'members': ['demo1'], 'digest_time': '08:00', 'zone': datetime.timezone.utc,
       'now_severities': {'critical'}, 'digest_empty': True, 'outage_minutes': 2, 'repeat_hours': 12}


def alert(name, sev, status='firing', summary='it broke', fp=None):
    return {'status': status, 'fingerprint': fp or name, 'startsAt': '2027-01-15T08:00:00Z',
            'labels': {'alertname': name, 'severity': sev}, 'annotations': {'summary': summary}}


def state():
    return {'outbox': [], 'alerts': {}, 'status': {}}


class Routing(unittest.TestCase):
    def test_critical_is_posted_at_once_and_its_resolution_too(self):
        s = state()
        relay.take(s, {'alerts': [alert('ServiceDown', 'critical')]}, CFG, NOW)
        self.assertEqual([m['kind'] for m in s['outbox']], ['firing'])
        self.assertIn('FIRING (critical): ServiceDown', s['outbox'][0]['plain'])
        relay.take(s, {'alerts': [alert('ServiceDown', 'critical')]}, CFG, NOW + 3600)  # Grafana's repeat
        self.assertEqual(len(s['outbox']), 1)
        relay.take(s, {'alerts': [alert('ServiceDown', 'critical', 'resolved')]}, CFG, NOW + 7200)
        self.assertEqual([m['kind'] for m in s['outbox']], ['firing', 'resolved'])

    def test_still_firing_after_the_repeat_hours(self):
        s = state()
        relay.take(s, {'alerts': [alert('SsdCopyFailed', 'critical')]}, CFG, NOW)
        relay.take(s, {'alerts': [alert('SsdCopyFailed', 'critical')]}, CFG, NOW + 12 * 3600)
        self.assertEqual([m['kind'] for m in s['outbox']], ['firing', 'still'])

    def test_warning_waits_for_the_daily_summary(self):
        s = state()
        relay.take(s, {'alerts': [alert('DiskSpaceOver80Percent', 'warning', summary='/ is 85% full')]}, CFG, NOW)
        relay.take(s, {'alerts': [alert('ContainerDown', 'critical')]}, CFG, NOW)
        self.assertEqual([m['kind'] for m in s['outbox']], ['firing'])
        plain, _ = relay.digest(s, CFG, NOW + 60)
        self.assertIn('2 still firing', plain)
        self.assertIn('[warning] DiskSpaceOver80Percent: / is 85% full', plain)

    def test_empty_summary_is_sent_or_not_by_setting(self):
        self.assertIn('Nothing to report', relay.digest(state(), CFG, NOW)[0])
        self.assertIsNone(relay.digest(state(), dict(CFG, digest_empty=False), NOW))

    def test_resolved_alerts_leave_the_summary_after_a_day(self):
        s = state()
        relay.take(s, {'alerts': [alert('HostMemoryLow', 'warning')]}, CFG, NOW)
        relay.take(s, {'alerts': [alert('HostMemoryLow', 'warning', 'resolved')]}, CFG, NOW + 60)
        self.assertIn('1 resolved', relay.digest(s, CFG, NOW + 3600)[0])
        self.assertIn('0 resolved', relay.digest(s, CFG, NOW + 2 * 86400)[0])
        relay.prune(s, NOW + 3 * 86400)
        self.assertEqual(s['alerts'], {})

    def test_an_alert_no_longer_reported_leaves_still_firing(self):
        s = state()
        relay.take(s, {'alerts': [alert('FlypTestAlert', 'critical')]}, CFG, NOW)
        relay.prune(s, NOW + 2 * 3600)
        self.assertEqual(s['alerts']['FlypTestAlert']['status'], 'firing')
        relay.prune(s, NOW + 4 * 3600)
        self.assertIn('0 still firing, 1 resolved', relay.digest(s, CFG, NOW + 5 * 3600)[0])

    def test_digest_is_due_once_a_day_after_its_time(self):
        st = {}
        due, day = relay.digest_due(st, CFG, 1_800_000_000)  # 2027-01-15 08:00 UTC
        self.assertTrue(due)
        st['digest_day'] = day
        self.assertFalse(relay.digest_due(st, CFG, 1_800_000_000 + 3600)[0])
        self.assertFalse(relay.digest_due({}, CFG, 1_800_000_000 - 60)[0])


class ChatOutage(unittest.TestCase):
    def test_an_outage_is_reported_when_chat_is_back_before_what_waited(self):
        import tempfile

        class FakeChat:
            up = False
            sent = []

            def healthy(self):
                return self.up

            def load_token(self):
                return 'x'

            def ensure_room(self, members):
                return '!room'

            def send(self, room, item):
                self.sent.append(item['kind'])

        with tempfile.TemporaryDirectory() as d:
            relay.DATA = d
            r = relay.Relay(dict(CFG, digest_time='23:59'))
            r.chat = FakeChat()
            r.tick(NOW)
            r.receive({'alerts': [alert('ServiceDown', 'critical')]})
            r.tick(NOW + 60)
            self.assertEqual(r.chat.sent, [])
            r.chat.up = True
            r.tick(NOW + 300)
            self.assertEqual(r.chat.sent, ['outage', 'firing'])


class NoSecrets(unittest.TestCase):
    def test_secret_like_text_is_hidden(self):
        for text, secret in (('password=hunter2', 'hunter2'), ('token: s3cr3t', 's3cr3t'),
                             ('Bearer xyz.abc', 'xyz.abc'), ('mct_abcdefgh12345678', 'abcdefgh'),
                             ('https://user:pw99@host/x', 'pw99'), ('api_key=k3y', 'k3y')):
            self.assertNotIn(secret, relay.scrub(text), text)
            self.assertIn('[hidden]', relay.scrub(text), text)

    def test_long_text_is_cut(self):
        self.assertEqual(len(relay.scrub('x' * 5000)), 600)


class Settings(unittest.TestCase):
    def test_out_of_range_stops(self):
        os.environ['FLYP_ALERT_CHAT_OUTAGE_MINUTES'] = '0'
        try:
            with self.assertRaises(SystemExit):
                relay.settings()
        finally:
            del os.environ['FLYP_ALERT_CHAT_OUTAGE_MINUTES']

    def test_defaults(self):
        cfg = relay.settings()
        self.assertEqual((cfg['digest_time'], cfg['outage_minutes'], cfg['repeat_hours']), ('08:00', 2, 12))


class RuleFile(unittest.TestCase):
    def test_every_group_and_rule_is_split(self):
        text = (ROOT / 'deployment/base/monitoring/prometheus/rules.yml').read_text(encoding='utf-8')
        groups = rules.split(text)
        self.assertIn('flyp-uptime', groups)
        self.assertEqual(sum(g.count('\n  - alert: ') for g in groups.values()), text.count('\n      - alert: '))
        for name, y in groups.items():
            self.assertTrue(y.startswith(f'name: {name}\nrules:\n'), name)

    def test_serious_alerts_are_critical(self):
        text = (ROOT / 'deployment/base/monitoring/prometheus/rules.yml').read_text(encoding='utf-8')
        for name in ('ServiceDown', 'SsdCopyFailed', 'SmartWarning', 'CertificateExpiresWithinAWeek',
                     'ProbedCertificateExpiresWithinAWeek'):
            block = text.split(f'alert: {name}\n')[1].split('- alert:')[0]
            self.assertIn('severity: critical', block, name)


if __name__ == '__main__':
    unittest.main()
