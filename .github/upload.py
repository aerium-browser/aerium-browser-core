# Copyright 2026 Aerium Browser
# SPDX-License-Identifier: GPL-3.0-only

import hashlib
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

HOST = os.environ.get('DOWNLOADS_URL', 'https://dl.aeriumbrowser.com')


def fetch(url, data=None, headers=None, method=None):
    for turn in range(5):
        try:
            return urllib.request.urlopen(urllib.request.Request(url, data, headers or {}, method=method), timeout=300)
        except urllib.error.HTTPError as e:
            if e.code < 500 or turn == 4:
                sys.exit(f'{urllib.parse.urlsplit(url).path}: {e.code} {e.read(300).decode(errors="replace")}')
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            if turn == 4:
                sys.exit(f'{urllib.parse.urlsplit(url).path}: {e}')
        time.sleep(3 * 2 ** turn)


def token():
    ask = os.environ['ACTIONS_ID_TOKEN_REQUEST_URL'] + '&audience=aerium-downloads'
    with fetch(ask, headers={'Authorization': 'Bearer ' + os.environ['ACTIONS_ID_TOKEN_REQUEST_TOKEN']}) as r:
        return {'Authorization': 'Bearer ' + json.load(r)['value'], 'User-Agent': 'aerium-upload'}


def call(step, body):
    with fetch(f'{HOST}/api/{step}', json.dumps(body).encode(), {**token(), 'Content-Type': 'application/json'}) as r:
        return json.load(r)


def main(product, version, paths):
    files = []
    for path in map(Path, paths):
        data = path.read_bytes()
        f = {'name': path.name, 'size': len(data), 'sha256': hashlib.sha256(data).hexdigest()}
        files.append(f)
        start = call('start', {'version': version, 'file': f['name'], 'size': f['size'], 'sha256': f['sha256']})
        if start.get('have'):
            continue
        parts = []
        for n, at in enumerate(range(0, len(data), start['part']), 1):
            q = urllib.parse.urlencode({'version': version, 'file': f['name'], 'id': start['id'], 'n': n})
            with fetch(f'{HOST}/api/part?{q}', data[at:at + start['part']], {**token(), 'Content-Type': 'application/octet-stream'}, 'PUT') as r:
                parts.append(json.load(r))
        call('finish', {'version': version, 'file': f['name'], 'id': start['id'], 'parts': parts})
        seen = hashlib.sha256()
        with fetch(f'{HOST}/{product}/{version}/{f["name"]}', headers=token()) as r:
            while chunk := r.read(1 << 20):
                seen.update(chunk)
        if seen.hexdigest() != f['sha256']:
            sys.exit(f'{f["name"]} arrived damaged')
        print(f['name'], f['size'])
    print(call('publish', {'version': version, 'files': files}))


main(sys.argv[1], sys.argv[2], sys.argv[3:])
