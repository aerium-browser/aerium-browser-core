# Copyright 2026 Aerium Browser
# SPDX-License-Identifier: GPL-3.0-only

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from refresh import git_env

CHROMIUM = 'https://github.com/chromium/chromium'
REVIEWED = [os.path.join(ROOT, 'tools', 'upstream_reviewed.txt'),
            os.path.join(ROOT, 'tools', 'google_known.txt')]
DEFAULTS = os.path.join(ROOT, 'defaults', 'aerium_defaults.cc')

SHIPPED = ('base/', 'build/config/', 'cc/', 'chrome/', 'components/', 'content/', 'crypto/',
           'device/', 'extensions/', 'gpu/', 'media/', 'mojo/', 'net/', 'printing/', 'services/',
           'skia/', 'sql/', 'storage/', 'third_party/blink/', 'ui/', 'url/')
SKIPPED = re.compile(
    r'(^|/)(test|tests|testing|test_support|test_utils?|testdata|test_data|javatests|junit|'
    r'unittests?|fuzzers?|mocks?|fakes?|benchmarks?|perftests?|docs?|tools|ios|chromeos|ash|'
    r'fuchsia|win|mac|linux|lacros|cros|chromecast|remote_cocoa|updater|installer|web_tests|wpt_internal|'
    r'android_webview|webview)(/|$)'
    r'|_(unit|browser|interactive_ui|api|perf|ui|integration)?tests?\.|_test_utils?\.|Test\.java$'
    r'|_fuzzer\.|_(win|mac|linux|chromeos|ios|fuchsia|cros|ash|lacros)(_[a-z]+)?\.(cc|h|mm)$')
CODE = re.compile(r'\.(cc|h|java|kt|mojom|grd|grdp|json|json5|ts|js|html|xml)$')

FEATURE = re.compile(r'BASE_FEATURE\(\s*k(\w+)\s*,(.*?)\);', re.S)
PREF = re.compile(r'Register(?:Boolean)?Pref\(\s*([\w:.]+)\s*,\s*(true|false)\b')
MESSAGE = re.compile(r'<message\s+name="(IDS_[A-Z0-9_]+)"[^>]*>(.*?)</message>', re.S)
TEXT = re.compile(r'\b(Google|Gemini)\b')
STRINGS = re.compile(r'(^|/)android/|^components/[^/]+\.grdp?$')
HOST = re.compile(
    r'(?<![\w.@-])((?:[a-z0-9-]+\.)*(?:google(?:apis|usercontent|adservices|syndication|'
    r'tagmanager|-analytics|video)?\.com|gstatic\.com|gvt[12]\.com|ggpht\.com|doubleclick\.net|'
    r'withgoogle\.com|g\.co|goo\.gl|google\.[a-z]{2,3}(?:\.[a-z]{2})?|youtube\.com|ytimg\.com))'
    r'(?![\w-])', re.I)
COMMENT = re.compile(r'^\s*(//|#|\*|/\*|<!--)')
LABEL = re.compile(r'^\s*(api_service_name|legacy_api_url):|\btype\.googleapis\.com/')
LISTS = re.compile(r'kFeatures\w+\[\] = \{(.*?)\};', re.S)
SETTING = re.compile(r'SetDefault\(\s*registry,\s*"([^"]+)"')
NAME = re.compile(r'BASE_FEATURE\(\s*k(\w+)\s*,(?:\s*"(\w+)"\s*,)?')
RUNTIME = re.compile(r'^\s*name:\s*"(\w+)"', re.M)
QUOTED = re.compile(r'"([\w.]+)"')
WATCHED_NAME = re.compile(
    r'Google|Gemini|Glic|Actor|Signin|SignIn|Account|Sync|Lens|Aim|AiMode|Gsa|Promo|Discover|'
    r'Feed|Hats|Survey|Ntp|Optimization|Telemetry|Metrics|Report|Upload|Assistant|Cloud|Uma|Ukm|'
    r'Crash|FieldTrial|Variations|SafeBrowsing|ClientSideDetection|Gaia|Identity|Translate|'
    r'Spell|Suggest|Prefetch|Prerender|Topics|Fledge|ProtectedAudience|Attribution|'
    r'PrivacySandbox|SharedStorage|Fcm|Gcm|Push|Rlz|Search|Iph|FeatureEngagement|Feedback|'
    r'Wallet|Gmail|Leak|Insights|Remote|Component|WebApk|Webapk')
WATCHED_PATH = re.compile(
    r'(^|/)(safe_browsing|signin|sync|metrics|ukm|variations|component_updater|'
    r'optimization_guide|lens|glic|actor|private_insights|enterprise|feed|ntp_[a-z_]+|'
    r'new_tab_page|search|search_engines|omnibox|translate|password_manager|payments|crash|'
    r'feedback|commerce|history_embeddings|on_device_model|segmentation_platform|'
    r'feature_engagement|user_education|promos|device_signals|data_sharing|collaboration|'
    r'saved_tab_groups|plus_addresses|webapps?|safety_check|spellcheck|speech|'
    r'contextual_[a-z_]+|composebox|sharing|send_tab_to_self|readaloud|image_annotation|'
    r'notebooks|stream_transport|private_verification_tokens|network_time|minidump_uploader|'
    r'reporting|policy|invalidation|gcm_driver|push_messaging|ai)(/|$)')


def git(args, cwd, **kw):
    return subprocess.run(['git', '--literal-pathspecs', *args], cwd=cwd, env=git_env(cwd), **kw)


def fetch(work, versions):
    os.makedirs(work)
    git(['init', '-q'], work, check=True)
    git(['remote', 'add', 'origin', os.environ.get('CHROMIUM_SOURCE') or CHROMIUM], work, check=True)
    git(['config', 'remote.origin.promisor', 'true'], work, check=True)
    git(['config', 'remote.origin.partialclonefilter', 'blob:none'], work, check=True)
    refs = [f'+refs/tags/{v}:refs/tags/{v}' for v in versions]
    for _ in range(3):
        if git(['fetch', '-q', '--depth', '1', '--filter=blob:none', 'origin', *refs],
               work).returncode == 0:
            return
    sys.exit('[aerium] FATAL: the Chromium versions could not be fetched')


def changed(work, old, new):
    out = git(['diff', '--name-status', '--no-renames', '-z', old, new], work,
              capture_output=True, check=True).stdout.decode('utf-8', 'replace').split('\0')
    files = {}
    for status, path in zip(out[0::2], out[1::2]):
        if status in ('A', 'M', 'D') and path.startswith(SHIPPED) and CODE.search(path) \
                and not SKIPPED.search(path):
            files[path] = status
    return files


class Blobs:
    def __init__(self, work, old, new, paths):
        for i in range(0, len(paths), 2000):
            git(['diff', '--no-renames', '--no-ext-diff', '-U0', old, new, '--', *paths[i:i + 2000]],
                work, stdout=subprocess.DEVNULL, check=True)
        self.cat = subprocess.Popen(['git', 'cat-file', '--batch'], cwd=work, env=git_env(work),
                                    stdin=subprocess.PIPE, stdout=subprocess.PIPE)

    def read(self, spec):
        self.cat.stdin.write(spec.encode() + b'\n')
        self.cat.stdin.flush()
        head = self.cat.stdout.readline().split()
        if head[-1] == b'missing':
            return ''
        data = self.cat.stdout.read(int(head[2]))
        self.cat.stdout.read(1)
        return data.decode('utf-8', 'replace')

    def close(self):
        self.cat.stdin.close()
        self.cat.wait()


def features(text):
    return {m.group(1): 'ENABLED_BY_DEFAULT' in m.group(2) for m in FEATURE.finditer(text)}


def hosts(text):
    found = {}
    for line in text.splitlines():
        if COMMENT.match(line) or LABEL.search(line):
            continue
        for host in HOST.findall(line):
            found[host.lower()] = found.get(host.lower(), 0) + 1
    return found


def prefs(text):
    return {m.group(1).split('::')[-1]: m.group(2) == 'true' for m in PREF.finditer(text)}


def messages(text):
    return {m.group(1): ' '.join(re.sub(r'<[^>]+>', ' ', m.group(2)).split())
            for m in MESSAGE.finditer(text)}


def used(path):
    with open(path, encoding='utf-8') as f:
        text = f.read()
    names = {entry.split(':')[0] for body in LISTS.findall(text)
             for entry in re.findall(r'"([^"]+)"', body)}
    return names, set(SETTING.findall(text))


def defined(path, text, names, settings):
    found = set()
    if path.endswith('.json5'):
        found.update(RUNTIME.findall(text))
    elif path.endswith(('.cc', '.h')):
        for name, spelled in NAME.findall(text):
            found.add(spelled or name)
        return (found & names) | (settings.intersection(QUOTED.findall(text)) if settings else set())
    return found & names


def scan(old, new, names=frozenset(), settings=frozenset()):
    tmp = tempfile.mkdtemp(prefix='aerium-leftovers-')
    findings, others, had, has = {}, {}, set(), set()
    try:
        work = os.path.join(tmp, 'src')
        fetch(work, (old, new))
        files = changed(work, old, new)
        blobs = Blobs(work, old, new, sorted(files))
        for path, status in sorted(files.items()):
            after = blobs.read(f'{new}:{path}') if status != 'D' else ''
            before = blobs.read(f'{old}:{path}') if status != 'A' else ''
            had |= defined(path, before, names, settings)
            has |= defined(path, after, names, settings)
            if path.endswith(('.cc', '.h')):
                was = features(before)
                for name, on in features(after).items():
                    if on and not was.get(name):
                        how = 'now on' if name in was else 'new, on'
                        key = f'feature {name}'
                        if WATCHED_NAME.search(name) or WATCHED_PATH.search(path):
                            findings[key] = f'{how}, {path}'
                        else:
                            others[key] = f'{how}, {path}'
                was = prefs(before)
                for name, on in prefs(after).items():
                    if on and not was.get(name) and WATCHED_NAME.search(name):
                        findings[f'pref {name}'] = f'defaults to on, {path}'
            if path.endswith(('.grd', '.grdp')) and STRINGS.search(path):
                was = messages(before)
                for name, text in messages(after).items():
                    if name not in was and TEXT.search(text):
                        findings[f'string {name}'] = text[:120]
            was = hosts(before)
            for host, count in hosts(after).items():
                if count > was.get(host, 0):
                    findings[f'endpoint {host} {path}'] = 'new address'
        blobs.close()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return findings, others, had - has


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--from', dest='old', required=True)
    ap.add_argument('--to', dest='new')
    ap.add_argument('--reviewed', action='append')
    ap.add_argument('--defaults', default=DEFAULTS)
    ap.add_argument('--markdown')
    args = ap.parse_args()
    new = args.new or open(os.path.join(ROOT, 'chromium.pin')).read().strip()
    reviewed = set()
    for path in args.reviewed or REVIEWED:
        if os.path.exists(path):
            with open(path, encoding='utf-8') as f:
                reviewed.update(line.strip() for line in f if line.strip())
    findings, others, gone = scan(args.old, new, *used(args.defaults))
    open_items = {k: v for k, v in findings.items() if k not in reviewed}
    lines = [f'Upstream changes from {args.old} to {new}: {len(findings)} possible Google '
             f'leftovers, {len(open_items)} not reviewed yet.']
    if gone:
        lines += ['', 'Names in aerium_defaults.cc that Chromium no longer has:']
        lines += [f'- `{name}`' for name in sorted(gone)]
    if open_items:
        lines += ['', 'Not reviewed yet:'] + [f'- `{k}` {v}' for k, v in sorted(open_items.items())]
    if others:
        lines += ['', f'Other features turned on upstream ({len(others)}):']
        lines += [f'- `{k}` {v}' for k, v in sorted(others.items())]
    text = '\n'.join(lines) + '\n'
    print(text, end='')
    if args.markdown:
        with open(args.markdown, 'w', encoding='utf-8') as f:
            f.write(text)
    return 1 if open_items or gone else 0


if __name__ == '__main__':
    sys.exit(main())
