"""Every setting has a default and a range; out-of-range values are refused; the README and guide list them all."""
import re
from pathlib import Path

import pytest

from flyp_api.settings import SETTINGS, SettingError, check_value, from_environment

ROOT = Path(__file__).resolve().parents[3]


def test_defaults():
    c = from_environment({})
    assert (c.min_passkeys, c.desktop_sessions_max, c.session_idle_minutes, c.session_absolute_hours) == (2, 1, 30, 12)


@pytest.mark.parametrize('name', list(SETTINGS))
def test_ranges(name):
    s = SETTINGS[name]
    assert s.minimum <= s.default <= s.maximum
    check_value(name, s.minimum)
    check_value(name, s.maximum)
    with pytest.raises(SettingError):
        check_value(name, s.maximum + 1)
    with pytest.raises(SettingError):
        check_value(name, s.minimum - 1)


def test_environment_out_of_range_stops_start():
    with pytest.raises(SettingError):
        from_environment({'FLYP_MIN_PASSKEYS': '9'})
    with pytest.raises(SettingError):
        from_environment({'FLYP_SESSION_IDLE_MINUTES': 'soon'})
    assert from_environment({'FLYP_MIN_PASSKEYS': '3'}).min_passkeys == 3


def test_readme_and_guide_list_every_setting_and_refusal_code():
    readme = (ROOT / 'modules/flyp-api/README.md').read_text(encoding='utf-8')
    guide = (ROOT / 'docs/guides/sign-in-and-locked-spaces.md').read_text(encoding='utf-8')
    utc_guide = (ROOT / 'docs/guides/unified-threaded-communication.md').read_text(encoding='utf-8')
    for name, s in SETTINGS.items():
        line = next((x for x in readme.splitlines() if f'`FLYP_{name.upper()}`' in x), '')
        assert f'| {s.default} |' in line and f'{s.minimum} to {s.maximum}' in line, name
        assert f'`{name}`' in (utc_guide if name.startswith('utc_') else guide), name
    code = (ROOT / 'modules/flyp-api/flyp_api/app.py').read_text(encoding='utf-8')
    code += (ROOT / 'modules/flyp-api/flyp_api/security.py').read_text(encoding='utf-8')
    for refusal in set(re.findall(r"Refusal\('([a-z_]+)'", code)) | {'origin_refused'}:
        assert f'`{refusal}`' in guide, refusal
    utc_code = ''.join(p.read_text(encoding='utf-8')
                       for p in (ROOT / 'modules/flyp-api/flyp_api/utc').glob('*.py'))
    for refusal in set(re.findall(r"Refusal\('([a-z_]+)'", utc_code)):
        assert f'`{refusal}`' in utc_guide, refusal
