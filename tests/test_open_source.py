"""The credits, the tracking list and the pinned versions in the workflows agree; the watch reports what is new."""
import json
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import open_source  # noqa: E402
import upstream_watch as watch  # noqa: E402

SOURCES = json.loads(watch.CONFIG.read_text(encoding='utf-8'))['sources']
WORKFLOWS = [p.read_text(encoding='utf-8') for p in sorted((ROOT / '.github/workflows').glob('*.yml'))]


class InStep(unittest.TestCase):
    def test_the_list_credits_and_page_agree(self):
        self.assertEqual(open_source.main(['check']), 0)

    def test_a_watched_source_without_a_credit_fails(self):
        errors = open_source.validate({'projects': []}, {'sources': {'x': {}}})
        self.assertIn('does not credit it', errors[0])

    def test_every_action_used_is_pinned_to_the_watched_commit(self):
        pins = {s['github']: s['pin'] for s in SOURCES.values() if 'pin' in s}
        for text in WORKFLOWS:
            for line in text.splitlines():
                if 'uses:' in line:
                    action, commit = line.split('uses:')[1].split()[0].split('@')
                    self.assertEqual(commit, pins.get(action), action)

    def test_python_is_the_watched_version(self):
        for text in WORKFLOWS:
            self.assertIn(f"python-version: '{SOURCES['cpython']['version']}'", text)


SOURCE = {'github': 'o/r', 'version': '1.0.0', 'reviewed': 'v1.0.0', 'releases': 'releases', 'licence_sha': 'a',
          'advisories': ['GHSA-old']}


def answers(tag='v1.0.0', licence='a', advisories=('GHSA-old',)):
    def get(url, data=None):
        if url.endswith('/releases/latest'):
            return {'tag_name': tag}
        if url.endswith('/license'):
            return {'sha': licence}
        return [{'ghsa_id': i} for i in advisories]
    return get


class Watch(unittest.TestCase):
    def test_nothing_new_is_quiet(self):
        self.assertEqual(watch.findings('r', SOURCE, answers()), [])

    def test_release_licence_and_advisory_are_reported(self):
        found = watch.findings('r', SOURCE, answers('v1.1.0', 'b', ('GHSA-old', 'GHSA-new')))
        self.assertEqual(len(found), 3)

    def test_tags_pick_the_newest_stable_version(self):
        source = dict(SOURCE, releases='tags')
        get = lambda url, data=None: [{'name': n} for n in ('v1.2.0', 'v1.10.0', 'v2.0.0a1')]
        self.assertEqual(watch.newest(source, get), 'v1.10.0')

    def test_a_tag_prefix_is_ignored(self):
        self.assertEqual(watch.key('version/2026.11.0'), (2026, 11, 0))
        self.assertGreater(watch.key('version/2026.11.1'), watch.key('2026.11.0'))

    def test_a_source_that_cannot_be_read_is_a_failure(self):
        def broken(url, data=None):
            raise OSError('down')
        self.assertEqual(watch.main(broken), 1)


if __name__ == '__main__':
    unittest.main()
