# Copyright 2026 Aerium Browser
# SPDX-License-Identifier: GPL-3.0-only

import argparse
import base64
import http.client
import json
import os
import socket
import statistics
import struct
import sys
import time

TIMING = ("(()=>{const n=performance.getEntriesByType('navigation')[0];"
          "return n&&n.loadEventEnd>0?{u:location.href,r:n.responseStart,e:n.loadEventEnd}:null})()")


class Page:
    def __init__(self, port, path):
        self.sock = socket.create_connection(('127.0.0.1', port), timeout=30)
        key = base64.b64encode(os.urandom(16)).decode()
        self.sock.sendall((f'GET {path} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nUpgrade: websocket\r\n'
                           f'Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\n'
                           'Sec-WebSocket-Version: 13\r\n\r\n').encode())
        self.data = b''
        while b'\r\n\r\n' not in self.data:
            self.fill()
        head, self.data = self.data.split(b'\r\n\r\n', 1)
        if b' 101 ' not in head.split(b'\r\n', 1)[0] + b' ':
            raise ConnectionError(head.split(b'\r\n', 1)[0].decode('latin-1'))
        self.last = 0

    def fill(self):
        part = self.sock.recv(65536)
        if not part:
            raise ConnectionError('closed')
        self.data += part

    def take(self, size):
        while len(self.data) < size:
            self.fill()
        part, self.data = self.data[:size], self.data[size:]
        return part

    def send(self, opcode, payload):
        mask = os.urandom(4)
        size = len(payload)
        head = bytes([0x80 | opcode])
        if size < 126:
            head += bytes([0x80 | size])
        elif size < 65536:
            head += bytes([0x80 | 126]) + struct.pack('>H', size)
        else:
            head += bytes([0x80 | 127]) + struct.pack('>Q', size)
        self.sock.sendall(head + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(payload)))

    def receive(self):
        message = b''
        while True:
            first, second = self.take(2)
            size = second & 127
            if size == 126:
                size = struct.unpack('>H', self.take(2))[0]
            elif size == 127:
                size = struct.unpack('>Q', self.take(8))[0]
            payload = self.take(size)
            opcode = first & 15
            if opcode == 8:
                raise ConnectionError('closed')
            if opcode == 9:
                self.send(10, payload)
                continue
            if opcode == 10:
                continue
            message += payload
            if first & 128:
                return json.loads(message)

    def call(self, method, **params):
        self.last += 1
        self.send(1, json.dumps({'id': self.last, 'method': method, 'params': params}).encode())
        while True:
            reply = self.receive()
            if reply.get('id') == self.last:
                if 'error' in reply:
                    raise RuntimeError(f'{method}: {reply["error"].get("message")}')
                return reply['result']


def pages(port):
    link = http.client.HTTPConnection('127.0.0.1', port, timeout=20)
    link.request('GET', '/json/list')
    found = json.loads(link.getresponse().read())
    link.close()
    return [t for t in found if t.get('type') == 'page' and t.get('webSocketDebuggerUrl')]


def open_page(port, url, limit, urls):
    found = pages(port)
    target = next((t for t in found if t.get('url', '').startswith(tuple(urls))), found[0])
    path = '/' + target['webSocketDebuggerUrl'].split('/', 3)[3]
    page = Page(port, path)
    try:
        page.call('Page.navigate', url=url)
        end = time.monotonic() + limit
        while time.monotonic() < end:
            time.sleep(0.25)
            try:
                value = page.call('Runtime.evaluate', expression=TIMING, returnByValue=True)
            except RuntimeError:
                continue
            value = value.get('result', {}).get('value')
            if value and value['u'] == url:
                return value['r'], value['e']
    finally:
        page.sock.close()
    return None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--port', type=int, default=9222)
    parser.add_argument('--count', type=int, default=10)
    parser.add_argument('--wait', type=float, default=6)
    parser.add_argument('--limit', type=float, default=30)
    parser.add_argument('urls', nargs='+')
    args = parser.parse_args()
    first, loaded = [], []
    for i in range(args.count + 1):
        base = args.urls[i % len(args.urls)]
        url = f'{base}{"&" if "?" in base else "?"}n={i}'
        try:
            result = open_page(args.port, url, args.limit, args.urls)
        except (OSError, ConnectionError, RuntimeError, IndexError, ValueError) as error:
            print(f'{url}: {error}', file=sys.stderr)
            result = None
        if result and i:
            first.append(result[0])
            loaded.append(result[1])
        time.sleep(args.wait)
    if not loaded:
        print('? ? 0')
        return 1
    print(f'{statistics.median(first):.0f} {statistics.median(loaded):.0f} {len(loaded)}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
