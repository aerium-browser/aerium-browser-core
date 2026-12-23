#!/usr/bin/env python3
# Copyright 2026 Aerium Browser
# SPDX-License-Identifier: GPL-3.0-only
import argparse
import base64
import hashlib
import http.client
import json
import os
import re
import struct
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = os.environ.get('PLAY_API_ROOT', 'https://androidpublisher.googleapis.com')
SCOPE = 'https://www.googleapis.com/auth/androidpublisher'
CHUNK = int(os.environ.get('PLAY_CHUNK', 64 * 1024 * 1024))
PAUSE = float(os.environ.get('PLAY_PAUSE', 10))
RETRY = (429, 500, 502, 503, 504)
CERTS = (
    'fc200d571c5912e38d02a2cb8221f32cf47934202e612dca76b51e073cfb274b',
    'bded2812df1d3154c01ae71389d452d921000200d466c1904d9adfa845685dd4',
)


class PlayError(Exception):
    def __init__(self, code, message):
        super().__init__(f'Google Play answered {code}: {message}')
        self.code = code
        self.message = message


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if code == 308:
            return None
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new and urllib.parse.urlsplit(newurl).netloc != urllib.parse.urlsplit(req.full_url).netloc:
            new.remove_header('Authorization')
        return new


OPENER = urllib.request.build_opener(NoRedirect)


def b64(data):
    return base64.urlsafe_b64encode(data).rstrip(b'=')


def reason(error):
    text = error.read().decode('utf-8', 'replace')
    try:
        body = json.loads(text)
        inner = body.get('error')
        if isinstance(inner, dict):
            return inner.get('message', '')
        return body.get('error_description') or str(inner)
    except (ValueError, AttributeError):
        return text[:300]


class Play:
    def __init__(self, key, package):
        self.key = key
        self.package = package
        self.token = None
        self.expires = 0

    def auth(self):
        if self.token and time.time() < self.expires - 300:
            return self.token
        now = int(time.time())
        uri = self.key.get('token_uri') or 'https://oauth2.googleapis.com/token'
        claims = {'iss': self.key['client_email'], 'scope': SCOPE, 'aud': uri, 'iat': now, 'exp': now + 3600}
        head = {'alg': 'RS256', 'typ': 'JWT', 'kid': self.key.get('private_key_id', '')}
        unsigned = b64(json.dumps(head).encode()) + b'.' + b64(json.dumps(claims).encode())
        with tempfile.NamedTemporaryFile('w', dir='/dev/shm' if os.path.isdir('/dev/shm') else None) as pem:
            pem.write(self.key['private_key'])
            pem.flush()
            signature = subprocess.run(['openssl', 'dgst', '-sha256', '-sign', pem.name], input=unsigned,
                                       capture_output=True, check=True).stdout
        form = urllib.parse.urlencode({
            'grant_type': 'urn:ietf:params:oauth:grant-type:jwt-bearer',
            'assertion': (unsigned + b'.' + b64(signature)).decode(),
        }).encode()
        with self.open(urllib.request.Request(uri, data=form, method='POST'), tries=5) as answer:
            body = json.load(answer)
        self.token = body['access_token']
        self.expires = now + int(body.get('expires_in', 3600))
        return self.token

    def open(self, request, tries=1):
        for attempt in range(1, tries + 1):
            try:
                return OPENER.open(request, timeout=600)
            except urllib.error.HTTPError as error:
                if error.code not in RETRY or attempt == tries:
                    raise PlayError(error.code, reason(error)) from None
            except (urllib.error.URLError, http.client.HTTPException, OSError) as error:
                if attempt == tries:
                    raise PlayError('nothing', type(error).__name__) from None
            time.sleep(PAUSE * attempt)
        raise AssertionError

    def request(self, method, url, data=None, headers=None, tries=5):
        headers = dict(headers or {}, Authorization='Bearer ' + self.auth())
        return self.open(urllib.request.Request(url, data=data, headers=headers, method=method), tries)

    def path(self, tail, prefix=''):
        return f'{ROOT}{prefix}/androidpublisher/v3/applications/{self.package}/{tail}'

    def call(self, method, tail, body=None, tries=5):
        data = None if body is None else json.dumps(body).encode()
        headers = {'Content-Type': 'application/json'}
        if method == 'POST' and data is None:
            data = b''
        with self.request(method, self.path(tail), data, headers, tries) as answer:
            text = answer.read()
        return json.loads(text) if text.strip() else {}

    def offset(self, session, size):
        request = urllib.request.Request(session, data=b'', method='PUT', headers={
            'Authorization': 'Bearer ' + self.auth(), 'Content-Range': f'bytes */{size}'})
        try:
            with OPENER.open(request, timeout=600) as answer:
                return size, json.loads(answer.read() or b'{}')
        except urllib.error.HTTPError as error:
            if error.code != 308:
                raise
            seen = re.match(r'bytes=0-(\d+)', error.headers.get('Range') or '')
            return (int(seen.group(1)) + 1 if seen else 0), None

    def upload(self, tail, file):
        size = os.path.getsize(file)
        url = self.path(tail, '/resumable/upload') + '?uploadType=resumable'
        with self.request('POST', url, b'', {
                'X-Upload-Content-Type': 'application/octet-stream',
                'X-Upload-Content-Length': str(size)}) as answer:
            session = answer.headers['Location']
        position = 0
        failures = 0
        with open(file, 'rb') as source:
            while True:
                source.seek(position)
                part = source.read(CHUNK)
                request = urllib.request.Request(session, data=part, method='PUT', headers={
                    'Authorization': 'Bearer ' + self.auth(),
                    'Content-Type': 'application/octet-stream',
                    'Content-Range': f'bytes {position}-{position + len(part) - 1}/{size}'})
                try:
                    with OPENER.open(request, timeout=1800) as answer:
                        return json.loads(answer.read() or b'{}')
                except urllib.error.HTTPError as error:
                    if error.code == 308:
                        seen = re.match(r'bytes=0-(\d+)', error.headers.get('Range') or '')
                        moved = int(seen.group(1)) + 1 if seen else 0
                        if moved > position:
                            position = moved
                            failures = 0
                            continue
                    elif error.code not in RETRY:
                        raise PlayError(error.code, reason(error)) from None
                except (urllib.error.URLError, http.client.HTTPException, OSError):
                    pass
                failures += 1
                if failures > 6:
                    raise PlayError('nothing', 'the upload kept failing')
                time.sleep(PAUSE * failures)
                try:
                    position, done = self.offset(session, size)
                    if done is not None:
                        return done
                except urllib.error.HTTPError as error:
                    if error.code not in RETRY:
                        raise PlayError(error.code, reason(error)) from None
                except (urllib.error.URLError, http.client.HTTPException, OSError):
                    pass


def signing_certs(apk):
    with open(apk, 'rb') as file:
        data = file.read()
    end = data.rfind(b'PK\x05\x06')
    if end < 0:
        return set()
    directory = struct.unpack('<I', data[end + 16:end + 20])[0]
    if data[directory - 16:directory] != b'APK Sig Block 42':
        return set()
    size = struct.unpack('<Q', data[directory - 24:directory - 16])[0]
    block = data[directory - size:directory - 24]
    found = set()
    for match in re.finditer(b'\x30\x82', block):
        at = match.start()
        if at < 4 or at + 4 > len(block):
            continue
        length = struct.unpack('>H', block[at + 2:at + 4])[0] + 4
        if struct.unpack('<I', block[at - 4:at])[0] == length and at + length <= len(block):
            found.add(hashlib.sha256(block[at:at + length]).hexdigest())
    return found


def normal(value):
    value = value or ''
    plain = value.replace(':', '').lower()
    if re.fullmatch('[0-9a-f]{64}', plain):
        return plain
    try:
        raw = base64.b64decode(value.replace('-', '+').replace('_', '/') + '=' * (-len(value) % 4))
        return raw.hex()
    except ValueError:
        return plain


def commit(play, edit):
    try:
        play.call('POST', f'edits/{edit}:commit?changesInReviewBehavior=ERROR_IF_IN_REVIEW', tries=1)
    except PlayError as error:
        if 'changesNotSentForReview' not in error.message:
            raise
        play.call('POST', f'edits/{edit}:commit?changesInReviewBehavior=ERROR_IF_IN_REVIEW'
                          '&changesNotSentForReview=true', tries=1)


def notes(args):
    if not args.notes:
        return ''
    with open(args.notes, encoding='utf-8') as file:
        text = file.read().strip().replace('@MAJOR@', args.version.split('.')[0])
    if len(text) > 500:
        print('::warning::The release notes are longer than 500 characters, so they were left out.')
        return ''
    return text


def draft(play, edit, args, code):
    track = play.call('GET', f'edits/{edit}/tracks/{args.track}')
    releases = track.get('releases') or []
    mine = re.compile(r'^[0-9.]+ build [0-9]+$')
    for release in releases:
        if release.get('status') == 'draft' and not mine.match(release.get('name') or ''):
            print(f'The {args.track} track already has a draft made by hand, so it stays as it is.')
            return
    kept = [release for release in releases if release.get('status') != 'draft']
    fresh = {'name': f'{args.version} build {args.build}', 'status': 'draft', 'versionCodes': [str(code)]}
    text = notes(args)
    if text:
        fresh['releaseNotes'] = [{'language': 'en-US', 'text': text}]
    kept.append(fresh)
    try:
        play.call('PUT', f'edits/{edit}/tracks/{args.track}', {'track': args.track, 'releases': kept})
    except PlayError as error:
        if not fresh.pop('releaseNotes', None):
            raise
        print(f'::warning::The release notes were not accepted. {error}')
        play.call('PUT', f'edits/{edit}/tracks/{args.track}', {'track': args.track, 'releases': kept})
    print(f'Added a draft to the {args.track} track.')


def send(play, args):
    edit = play.call('POST', 'edits', {})['id']
    try:
        with open(args.bundle, 'rb') as file:
            digest = hashlib.file_digest(file, 'sha256').hexdigest()
        existing = play.call('GET', f'edits/{edit}/bundles').get('bundles') or []
        for bundle in existing:
            if normal(bundle.get('sha256')) == digest:
                print(f'Google Play already has this bundle as {bundle["versionCode"]}.')
                play.call('DELETE', f'edits/{edit}')
                return bundle['versionCode']
        code = play.upload(f'edits/{edit}/bundles', args.bundle)['versionCode']
        print(f'Uploaded the bundle as {code}.')
        for kind, file in (('proguard', args.mapping), ('nativeCode', args.symbols)):
            if not file:
                print(f'::warning::There is no {kind} file for this build.')
                continue
            try:
                play.upload(f'edits/{edit}/apks/{code}/deobfuscationFiles/{kind}', file)
                print(f'Uploaded the {kind} file.')
            except PlayError as error:
                print(f'::warning::The {kind} file was not accepted. {error}')
        draft(play, edit, args, code)
        commit(play, edit)
        print('Saved the changes on Google Play.')
        return code
    except BaseException:
        try:
            play.call('DELETE', f'edits/{edit}', tries=1)
        except PlayError:
            pass
        raise


def fetch(play, code, out, wait):
    deadline = time.time() + wait
    while True:
        try:
            groups = play.call('GET', f'generatedApks/{code}').get('generatedApks') or []
        except PlayError as error:
            if error.code not in (400, 404):
                raise
            groups = []
        groups = [group for group in groups if (group.get('generatedUniversalApk') or {}).get('downloadId')]
        if groups:
            break
        if time.time() > deadline:
            raise SystemExit('Google Play has no signed universal APK for this build yet, run this again later.')
        time.sleep(PAUSE * 3)
    groups.sort(key=lambda group: CERTS.index(normal(group.get('certificateSha256Hash')))
                if normal(group.get('certificateSha256Hash')) in CERTS else len(CERTS))
    for group in groups:
        ident = urllib.parse.quote(group['generatedUniversalApk']['downloadId'], safe='')
        part = out + '.part'
        for attempt in range(1, 6):
            try:
                with play.request('GET', play.path(f'generatedApks/{code}/downloads/{ident}:download?alt=media')) as answer, \
                        open(part, 'wb') as target:
                    expected = answer.headers.get('Content-Length')
                    while True:
                        data = answer.read(1024 * 1024)
                        if not data:
                            break
                        target.write(data)
                if expected is None or os.path.getsize(part) == int(expected):
                    break
            except (urllib.error.URLError, http.client.HTTPException, OSError):
                pass
            if attempt == 5:
                raise SystemExit('The signed APK could not be downloaded.')
            time.sleep(PAUSE * attempt)
        if set(CERTS) <= signing_certs(part):
            os.replace(part, out)
            print(f'Downloaded the signed APK, {os.path.getsize(out)} bytes.')
            return
        os.remove(part)
    raise SystemExit('The APK from Google Play does not have the expected certificates.')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--package', default='com.aeriumbrowser.android')
    parser.add_argument('--bundle', required=True)
    parser.add_argument('--mapping')
    parser.add_argument('--symbols')
    parser.add_argument('--notes')
    parser.add_argument('--version', required=True)
    parser.add_argument('--build', required=True)
    parser.add_argument('--track', default='internal')
    parser.add_argument('--out', required=True)
    parser.add_argument('--wait', type=int, default=3600)
    args = parser.parse_args()
    try:
        key = json.loads(os.environ['PLAY_SERVICE_ACCOUNT'])
        key['client_email'], key['private_key']
    except (KeyError, ValueError, TypeError):
        raise SystemExit('PLAY_SERVICE_ACCOUNT is missing or is not a service account key.') from None
    if os.environ.get('GITHUB_ACTIONS'):
        print('::add-mask::' + key['client_email'], flush=True)
    play = Play(key, args.package)
    try:
        code = send(play, args)
        if os.environ.get('GITHUB_OUTPUT'):
            with open(os.environ['GITHUB_OUTPUT'], 'a') as file:
                file.write(f'code={code}\n')
        fetch(play, code, args.out, args.wait)
    except PlayError as error:
        raise SystemExit(str(error)) from None


if __name__ == '__main__':
    sys.exit(main())
