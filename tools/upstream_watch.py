#!/usr/bin/env python3
"""Daily upstream watch: new releases, new security advisories and licence changes of what we pin.

Reads `deployment/upstream-watch.json` and asks public sources only (GitHub and OSV.dev). It changes nothing.

    python3 tools/upstream_watch.py            # exit 0 nothing new, 1 a source failed, 2 something to review

Review a finding by following docs/sop/upstream-watch.md.
"""
import json
import os
import pathlib
import re
import sys
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
CONFIG = ROOT / 'deployment' / 'upstream-watch.json'
GITHUB = 'https://api.github.com'
OSV = 'https://api.osv.dev/v1/query'
STABLE = re.compile(r'v?\d+(?:\.\d+)+')


def fetch(url, data=None):
    """One public JSON answer. The GitHub token, when present, is sent to GitHub only."""
    headers = {'User-Agent': 'upstream-watch', 'Accept': 'application/json'}
    if url.startswith(GITHUB + '/') and os.environ.get('GITHUB_TOKEN'):
        headers['Authorization'] = 'Bearer ' + os.environ['GITHUB_TOKEN']
    body = json.dumps(data).encode() if data is not None else None
    with urllib.request.urlopen(urllib.request.Request(url, data=body, headers=headers), timeout=60) as response:
        return json.load(response)


def key(tag):
    """Version tuple of a tag; a prefix before the first digit ("v", "version/") is ignored (P3)."""
    return tuple(int(part) for part in re.sub(r'^\D*', '', tag).split('.'))


def newest(source, get):
    repo = f"{GITHUB}/repos/{source['github']}"
    if source['releases'] == 'releases':
        return get(repo + '/releases/latest')['tag_name']
    tags = [t['name'] for t in get(repo + '/tags?per_page=100') if STABLE.fullmatch(t['name'])]
    return max(tags, key=key)


def findings(name, source, get=fetch):
    """What is new for one source since it was last reviewed."""
    repo = f"{GITHUB}/repos/{source['github']}"
    found = []
    latest = newest(source, get)
    if key(latest) > key(source['reviewed']):
        found.append(f"{name}: new release {latest} (reviewed up to {source['reviewed']}, we run {source['version']})")
    if get(repo + '/license')['sha'] != source['licence_sha']:
        found.append(f'{name}: the licence file changed; stay on our version until it is read')
    ids = {a['ghsa_id'] for a in get(repo + '/security-advisories?per_page=100&state=published')}
    if source.get('osv'):
        answer = get(OSV, {'package': {'ecosystem': 'GIT', 'name': source['osv']}, 'version': 'v' + source['version']})
        ids |= {v['id'] for v in answer.get('vulns', [])}
    for advisory in sorted(ids - set(source['advisories'])):
        found.append(f'{name}: advisory {advisory} not reviewed')
    return found


def main(get=fetch):
    sources = json.loads(CONFIG.read_text(encoding='utf-8'))['sources']
    found, failed = [], []
    for name, source in sources.items():
        try:
            found += findings(name, source, get)
        except (OSError, ValueError, KeyError) as error:
            failed.append(f'{name}: could not be checked ({type(error).__name__})')
    for line in failed + found:
        print(line)
    print(f'upstream watch: {len(sources)} sources, {len(found)} to review, {len(failed)} failed')
    return 2 if found else 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
