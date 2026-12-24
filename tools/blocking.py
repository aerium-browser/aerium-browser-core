#!/usr/bin/env python3
# Copyright 2026 Aerium Browser
# SPDX-License-Identifier: GPL-3.0-only

import argparse
import collections
import http.server
import json
import os
import re
import subprocess
import sys
import threading
import time
from urllib.parse import parse_qs, urlparse

PORT = 8099
LITE = 'ddkjiahejlhfcafbddmgiahcphecmpfh'
FLAGS = ('_ --disable-breakpad --disable-crashpad-for-testing '
         '--disable-features=WebAssemblyTrapHandler,PartitionAllocMemoryTagging --js-flags=--jitless '
         '"--host-resolver-rules=MAP *.doubleclick.net 127.0.0.1"')
PAGE = '''<!doctype html><title>%(who)s</title><script>
let n = 0;
setInterval(() => {
  n++;
  fetch('/beat?who=%(who)s&n=' + n, {cache: 'no-store'});
  const s = document.createElement('script');
  s.src = 'http://ad.doubleclick.net:%(port)d/x.js?who=%(who)s&n=' + n;
  document.head.append(s);
}, 1000);
</script>'''

seen = collections.defaultdict(list)
known = {}


class Site(http.server.BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.0'

    def do_GET(self):
        url = urlparse(self.path)
        who = parse_qs(url.query).get('who', [''])[0]
        body, kind = b'', 'text/javascript'
        if url.path == '/page':
            body, kind = (PAGE % {'who': who, 'port': PORT}).encode(), 'text/html'
            known.setdefault(who, 'visited=yes' in self.headers.get('Cookie', ''))
        seen[who, url.path].append(time.monotonic())
        self.send_response(200)
        self.send_header('Content-Type', kind)
        self.send_header('Cache-Control', 'no-store')
        if who.startswith('normal'):
            self.send_header('Set-Cookie', 'visited=yes; Max-Age=86400')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def adb(*args, check=False, data=None):
    r = subprocess.run(['adb', *args], capture_output=True, input=data, timeout=180)
    if check and r.returncode:
        sys.exit(f'adb {args[0]} failed: {r.stderr.decode(errors="replace")[:300]}')
    return r.stdout.decode(errors='replace')


def shell(line, **more):
    return adb('shell', line, **more)


def screen():
    shell('uiautomator dump /sdcard/blocking.xml')
    return shell('cat /sdcard/blocking.xml')


def tap(xml, pattern):
    m = re.search(r'text="(?:%s)"[^>]*bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"' % pattern, xml)
    if not m:
        return False
    a, b, c, d = map(int, m.groups())
    shell(f'input tap {(a + c) // 2} {(b + d) // 2}')
    return True


def picture(name):
    shell('screencap -p /sdcard/blocking.png')
    adb('pull', '/sdcard/blocking.png', f'out/{name}.png')


def setup(pause):
    end = time.monotonic() + 420
    while time.monotonic() < end:
        xml = screen()
        if tap(xml, 'Start browsing'):
            time.sleep(pause)
            return
        for name in ('Get started', r'Install \d+', 'Continue', 'Got it'):
            if tap(xml, name):
                break
        time.sleep(pause)
    picture('setup')
    sys.exit('The setup screens did not finish')


def installed(prefs):
    return prefs.get('extensions', {}).get('settings', {}).get(LITE)


def read(path):
    text = shell(f'cat {path}')
    return json.loads(text) if text.strip().startswith('{') else {}


def write(path, value):
    adb('push', value, '/data/local/tmp/blocking.json', check=True)
    shell(f'cat /data/local/tmp/blocking.json > {path}')


def wait_installed(path, pause):
    end = time.monotonic() + 300
    while time.monotonic() < end:
        entry = installed(read(path))
        if entry:
            return entry
        time.sleep(pause)
    picture('install')
    sys.exit('The blocker was not installed')


def visit(package, who, settle, count):
    shell(f"am start -a android.intent.action.VIEW -d 'http://localhost:{PORT}/page?who={who}' -p {package}")
    end = time.monotonic() + 120
    while not seen[who, '/beat'] and time.monotonic() < end:
        time.sleep(0.5)
    if not seen[who, '/beat']:
        picture(who)
        sys.exit(f'{who}: the page never opened')
    time.sleep(settle)
    start = time.monotonic()
    time.sleep(count)
    beats = sum(t >= start for t in seen[who, '/beat'])
    ads = sum(t >= start for t in seen[who, '/x.js'])
    picture(who)
    print(f'{who}: {beats} checks, {ads} ads loaded, {len(seen[who, "/x.js"])} since the page opened', flush=True)
    if beats < count / 4:
        sys.exit(f'{who}: the page stopped running')
    return ads == 0


def main():
    p = argparse.ArgumentParser()
    p.add_argument('apk')
    p.add_argument('package')
    p.add_argument('--pause', type=float, default=4)
    p.add_argument('--settle', type=float, default=45)
    p.add_argument('--count', type=float, default=20)
    a = p.parse_args()
    os.makedirs('out', exist_ok=True)

    server = http.server.ThreadingHTTPServer(('127.0.0.1', PORT), Site)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    adb('install', '-r', '-g', a.apk, check=True)
    adb('root')
    time.sleep(a.pause)
    adb('wait-for-device')
    adb('reverse', f'tcp:{PORT}', f'tcp:{PORT}', check=True)
    with open('out/flags', 'w') as f:
        f.write(FLAGS + '\n')
    adb('push', 'out/flags', '/data/local/tmp/chrome-command-line', check=True)
    shell('chmod 644 /data/local/tmp/chrome-command-line')
    shell(f'monkey -p {a.package} -c android.intent.category.LAUNCHER 1')
    time.sleep(a.pause * 5)
    setup(a.pause)

    path = f'/data/data/{a.package}/app_chrome/Default/Preferences'
    entry = wait_installed(path, a.pause)
    print(f'installed, allowed in Aerogel: {entry.get("incognito")}', flush=True)
    good = {'normal': visit(a.package, 'normal', a.settle, a.count)}

    shell('input keyevent KEYCODE_HOME')
    time.sleep(a.pause * 3)
    for name in ('normal-again', 'aerogel', 'aerogel-never-asked'):
        aerogel = name.startswith('aerogel')
        shell(f'am force-stop {a.package}')
        time.sleep(a.pause)
        prefs = read(path)
        entry = installed(prefs)
        if not entry:
            sys.exit('The blocker disappeared')
        if aerogel:
            if name == 'aerogel-never-asked':
                entry.pop('incognito', None)
            prefs.setdefault('aerium', {})['external_links_in_aerogel'] = True
            with open('out/prefs.json', 'w') as f:
                json.dump(prefs, f)
            write(path, 'out/prefs.json')
        good[name] = visit(a.package, name, a.settle, a.count)
        if known[name] == aerogel:
            sys.exit(f'{name}: this was not {"an Aerogel" if aerogel else "a normal"} tab')
        shell('input keyevent KEYCODE_HOME')
        time.sleep(a.pause * 3)

    for name, blocked in good.items():
        print(f'{name}: {"blocked" if blocked else "NOT BLOCKED"}')
    if not all(good.values()):
        sys.exit(1)


if __name__ == '__main__':
    main()
