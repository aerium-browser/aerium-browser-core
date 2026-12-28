#!/usr/bin/env python3
# Copyright 2026 Aerium Browser
# SPDX-License-Identifier: GPL-3.0-only

import argparse
import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile

SAVED = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'crl_set.bin')
KEY_SHA256 = '75daf8cb77684033654c97e5c51bcd817b1eeb112ce1a4338cf5725eedb84397'
URL = ('https://clients2.google.com/service/update2/crx?response=redirect&os=linux&arch=x64'
       '&prod=chromium&prodversion={version}&acceptformat=crx3'
       '&x=id%3Dhfnkpimlhhgieaddgfemjhofmfblmnib%26v%3D0.0.0.0%26uc')
LIMIT = 4 * 1024 * 1024


def fields(data):
    at = 0

    def varint():
        nonlocal at
        value = shift = 0
        while True:
            byte = data[at]
            at += 1
            value |= (byte & 0x7f) << shift
            if not byte & 0x80:
                return value
            shift += 7

    while at < len(data):
        tag = varint()
        if tag & 7 != 2:
            raise ValueError('unexpected field in the header')
        size = varint()
        if at + size > len(data):
            raise ValueError('the header is cut off')
        yield tag >> 3, data[at:at + size]
        at += size


def signed_by(key, signature, message):
    with tempfile.TemporaryDirectory() as folder:
        paths = [os.path.join(folder, name) for name in ('key', 'signature', 'message')]
        for path, content in zip(paths, (key, signature, message)):
            with open(path, 'wb') as out:
                out.write(content)
        return subprocess.run(
            ['openssl', 'dgst', '-sha256', '-keyform', 'DER', '-verify', paths[0],
             '-signature', paths[1], paths[2]],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0


def unpack(crx):
    if crx[:8] != b'Cr24\x03\x00\x00\x00':
        raise ValueError('not a CRX3 file')
    size = int.from_bytes(crx[8:12], 'little')
    header = list(fields(crx[12:12 + size]))
    archive = crx[12 + size:]
    signed = b''.join(value for number, value in header if number == 10000)
    message = b'CRX3 SignedData\x00' + len(signed).to_bytes(4, 'little') + signed + archive
    for number, value in header:
        if number not in (2, 3):
            continue
        proof = dict(fields(value))
        key = proof.get(1, b'')
        if hashlib.sha256(key).hexdigest() == KEY_SHA256:
            if not signed_by(key, proof.get(2, b''), message):
                raise ValueError('the signature is wrong')
            with zipfile.ZipFile(io.BytesIO(archive)) as files:
                if files.getinfo('crl-set').file_size > LIMIT:
                    raise ValueError('the list is too large')
                return files.read('crl-set')
    raise ValueError('not signed with the expected key')


def sequence(data):
    size = int.from_bytes(data[:2], 'little')
    header = json.loads(data[2:2 + size])
    if header.get('ContentType') != 'CRLSet' or header.get('Version') != 0:
        raise ValueError('not a certificate list')
    at = 2 + size
    parents = 0
    while at < len(data):
        serials = int.from_bytes(data[at + 32:at + 36], 'little')
        at += 36
        for _ in range(serials):
            at += 1 + data[at]
        parents += 1
    if at != len(data) or parents != header.get('NumParents') or not header.get('BlockedSPKIs'):
        raise ValueError('the certificate list is damaged')
    return int(header['Sequence'])


def download(version):
    request = urllib.request.Request(URL.format(version=version))
    with urllib.request.urlopen(request, timeout=60) as reply:
        crx = reply.read(LIMIT + 1)
    if len(crx) > LIMIT:
        raise ValueError('the download is too large')
    data = unpack(crx)
    sequence(data)
    return data


def newest(version, tries):
    with open(SAVED, 'rb') as file:
        saved = file.read()
    for left in range(tries, 0, -1):
        try:
            data = download(version)
        except Exception as error:
            print(f'[aerium] certificate list: {error}', file=sys.stderr)
            if left > 1:
                time.sleep(10)
            continue
        return data if sequence(data) >= sequence(saved) else saved
    print('[aerium] certificate list: using the saved copy', file=sys.stderr)
    return saved


def write(path, content):
    if os.path.exists(path):
        with open(path, 'rb') as file:
            if file.read() == content:
                return
    with open(path + '.new', 'wb') as out:
        out.write(content)
    os.replace(path + '.new', path)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--version', required=True)
    parser.add_argument('--tries', type=int, default=4)
    parser.add_argument('--out')
    parser.add_argument('--save', action='store_true')
    args = parser.parse_args()
    if args.save:
        write(SAVED, download(args.version))
    if args.out:
        data = newest(args.version, args.tries)
        rows = [', '.join(map(str, data[i:i + 20])) + ',\n' for i in range(0, len(data), 20)]
        write(args.out, ''.join(rows).encode())
        print(f'[aerium] certificate list {sequence(data)}, {len(data)} bytes')


if __name__ == '__main__':
    main()
