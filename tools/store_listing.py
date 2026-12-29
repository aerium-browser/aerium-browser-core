#!/usr/bin/env python3
# Copyright 2026 Aerium Browser
# SPDX-License-Identifier: GPL-3.0-only
import argparse
import hashlib
import json
import os
import re
import struct
import sys

from play_release import Play, PlayError, commit

LIMITS = {'title': 30, 'short': 80, 'full': 4000}
FIELDS = {'title': 'title', 'short': 'shortDescription', 'full': 'fullDescription'}
SHOTS = 8


def jpeg_size(data):
    at = 2
    while at + 9 < len(data) and data[at] == 0xFF:
        kind = data[at + 1]
        if 0xC0 <= kind <= 0xCF and kind not in (0xC4, 0xC8, 0xCC):
            height, width = struct.unpack('>HH', data[at + 5:at + 9])
            return width, height
        at += 2 + struct.unpack('>H', data[at + 2:at + 4])[0]
    return None


def png_size(data):
    return struct.unpack('>II', data[16:24]) if data[:8] == b'\x89PNG\r\n\x1a\n' else None


def read(folder):
    with os.scandir(folder) as entries:
        names = sorted(entry.name for entry in entries if entry.is_dir())
    listings = {}
    problems = []
    for name in names:
        base = os.path.join(folder, name)
        if not re.fullmatch(r'[a-z]{2,3}(-([A-Z]{2}|\d{3}))?', name):
            problems.append(f'{name} is not a language code')
            continue
        item = {'texts': {}, 'shots': []}
        try:
            for part, limit in LIMITS.items():
                with open(os.path.join(base, part + '.txt'), encoding='utf-8') as file:
                    text = file.read().strip()
                if not 0 < len(text) <= limit:
                    problems.append(f'{name}: {part} has {len(text)} characters, the limit is {limit}')
                item['texts'][FIELDS[part]] = text
            for number in range(1, SHOTS + 1):
                with open(os.path.join(base, f'{number}.jpg'), 'rb') as file:
                    data = file.read()
                if jpeg_size(data) != (1080, 1920):
                    problems.append(f'{name}: {number}.jpg is not 1080 x 1920')
                item['shots'].append(data)
            with open(os.path.join(base, 'feature.png'), 'rb') as file:
                item['feature'] = file.read()
            if png_size(item['feature']) != (1024, 500):
                problems.append(f'{name}: feature.png is not 1024 x 500')
        except FileNotFoundError as error:
            problems.append(f'{name}: {os.path.basename(error.filename)} is missing')
        listings[name] = item
    if problems or not listings:
        raise SystemExit('\n'.join(problems) or 'There are no store pages here.')
    return listings


def images(play, edit, language, kind, files, media):
    tail = f'edits/{edit}/listings/{language}/{kind}'
    wanted = [hashlib.sha256(data).hexdigest() for data in files]
    for attempt in range(3):
        have = [image.get('sha256', '').lower() for image in play.call('GET', tail).get('images') or []]
        if have == wanted:
            return attempt > 0
        play.call('DELETE', tail)
        for data in files:
            with play.request('POST', play.path(tail, '/upload') + '?uploadType=media', data,
                              {'Content-Type': media}) as answer:
                answer.read()
    have = [image.get('sha256', '').lower() for image in play.call('GET', tail).get('images') or []]
    if have != wanted:
        raise SystemExit(f'{language}: Google Play did not keep the {kind} pictures in order.')
    return True


def send(play, listings, publish):
    edit = play.call('POST', 'edits', {})['id']
    done = False
    try:
        current = {item['language']: item for item in play.call('GET', f'edits/{edit}/listings').get('listings') or []}
        print('Languages on Google Play now: ' + (', '.join(sorted(current)) or 'none'))
        others = sorted(set(current) - set(listings))
        if others:
            print('These stay as they are: ' + ', '.join(others))
        for language, item in listings.items():
            body = dict(item['texts'], language=language)
            old = current.get(language) or {}
            if old.get('video'):
                body['video'] = old['video']
            words = any(old.get(field) != text for field, text in item['texts'].items())
            if words:
                play.call('PUT', f'edits/{edit}/listings/{language}', body)
            shots = images(play, edit, language, 'phoneScreenshots', item['shots'], 'image/jpeg')
            feature = images(play, edit, language, 'featureGraphic', [item['feature']], 'image/png')
            changed = [name for name, new in (('texts', words), ('screenshots', shots), ('feature graphic', feature)) if new]
            print(f'{language}: ' + (', '.join(changed) or 'no changes'), flush=True)
        play.call('POST', f'edits/{edit}:validate')
        print('Google Play accepts all texts and pictures.')
        if publish:
            commit(play, edit)
            done = True
            print('Saved on Google Play.')
        else:
            print('This was a test, nothing on Google Play was changed.')
    finally:
        if not done:
            try:
                play.call('DELETE', f'edits/{edit}', tries=1)
            except PlayError:
                pass


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('folder')
    parser.add_argument('--package', default='com.aeriumbrowser.android')
    parser.add_argument('--only', default='')
    parser.add_argument('--publish', action='store_true')
    args = parser.parse_args()
    listings = read(args.folder)
    only = [name for name in re.split(r'[\s,]+', args.only) if name]
    unknown = [name for name in only if name not in listings]
    if unknown:
        raise SystemExit('There is no store page for ' + ', '.join(unknown))
    if only:
        listings = {name: listings[name] for name in only}
    try:
        key = json.loads(os.environ['PLAY_SERVICE_ACCOUNT'])
        key['client_email'], key['private_key']
    except (KeyError, ValueError, TypeError):
        raise SystemExit('PLAY_SERVICE_ACCOUNT is missing or is not a service account key.') from None
    if os.environ.get('GITHUB_ACTIONS'):
        print('::add-mask::' + key['client_email'], flush=True)
    try:
        send(Play(key, args.package), listings, args.publish)
    except PlayError as error:
        raise SystemExit(str(error)) from None


if __name__ == '__main__':
    sys.exit(main())
