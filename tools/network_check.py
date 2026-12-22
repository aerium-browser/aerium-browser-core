# Copyright 2026 Aerium Browser
# SPDX-License-Identifier: GPL-3.0-only

import argparse
import ipaddress
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KNOWN = os.path.join(ROOT, 'tools', 'network_known.txt')
FIELDS = ['frame.time_epoch', 'nflog.uid', 'ip.dst', 'ipv6.dst', 'tcp.stream', 'udp.stream',
          'tcp.dstport', 'udp.dstport', 'dns.flags.response', 'dns.qry.name', 'dns.a', 'dns.aaaa',
          'tls.handshake.extensions_server_name', 'http.host']
OUTER_NAMES = {'cloudflare-ech.com'}


def packets(path):
    cmd = ['tshark', '-n', '-r', path, '-T', 'fields', '-E', 'separator=/t', '-E', 'occurrence=a',
           '-E', 'aggregator=,']
    for field in FIELDS:
        cmd += ['-e', field]
    out = subprocess.run(cmd, stdout=subprocess.PIPE).stdout.decode('utf-8', 'replace')
    for line in out.splitlines():
        yield dict(zip(FIELDS, line.split('\t')))


def split(value):
    return [v.strip().rstrip('.').lower() for v in (value or '').split(',') if v.strip()]


def collect(path, uid):
    streams, names = {}, {}
    for p in packets(path):
        if p.get('dns.flags.response') in ('1', 'True'):
            for name in split(p.get('dns.qry.name'))[:1]:
                for address in split(p.get('dns.a')) + split(p.get('dns.aaaa')):
                    names.setdefault(address, set()).add(name)
            continue
        kind = 'tcp' if p.get('tcp.stream') else 'udp'
        stream = p.get(f'{kind}.stream')
        if not stream:
            continue
        entry = streams.setdefault((kind, stream), {
            'uid': '', 'time': float(p['frame.time_epoch']), 'port': p.get(f'{kind}.dstport'),
            'address': (split(p.get('ip.dst')) + split(p.get('ipv6.dst')) + [''])[0],
            'names': [], 'lookups': []})
        entry['uid'] = entry['uid'] or p.get('nflog.uid') or ''
        entry['names'] += split(p.get('tls.handshake.extensions_server_name'))
        entry['names'] += split(p.get('http.host'))
        entry['lookups'] += split(p.get('dns.qry.name'))
    return [e for e in streams.values() if e['uid'] == uid], names


def addresses(value):
    if isinstance(value, dict):
        for v in value.values():
            yield from addresses(v)
    elif isinstance(value, list):
        for v in value:
            yield from addresses(v)
    elif isinstance(value, str) and re.fullmatch(r'[0-9A-Fa-f:.]{3,45}', value):
        try:
            yield str(ipaddress.ip_address(value))
        except ValueError:
            pass


def read_net_log(path):
    hosts, names = {}, {}
    if not os.path.exists(path):
        return names
    with open(path, encoding='utf-8', errors='replace') as f:
        for line in f:
            try:
                event = json.loads(line.strip().rstrip(','))
                source, params = event['source']['id'], event['params']
            except (ValueError, KeyError, TypeError):
                continue
            if not isinstance(params, dict):
                continue
            host = params.get('host')
            if isinstance(host, str):
                host = re.sub(r'^[a-z]+://', '', host.lower()).split('/')[0]
                hosts[source] = re.sub(r':\d+$', '', host)
            if source in hosts:
                for address in addresses(params):
                    names.setdefault(address, set()).add(hosts[source])
    return names


def local(address):
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return False
    return ip.is_loopback or ip in ipaddress.ip_network('10.0.2.0/24') if ip.version == 4 \
        else ip.is_loopback


def contacted(streams, names):
    hosts = {}
    for e in streams:
        if e['port'] == '53' and e['lookups']:
            found = e['lookups']
        else:
            found = [n for n in e['names'] if n not in OUTER_NAMES]
            if not found and local(e['address']):
                continue
            found = found or names.get(e['address']) or [f"{e['address']}:{e['port']}"]
        for host in set(found):
            hosts.setdefault(host, []).append(e['time'])
    return hosts


def read_phases(path):
    phases = []
    with open(path, encoding='utf-8') as f:
        for line in f:
            when, _, name = line.strip().partition(' ')
            if name:
                phases.append((float(when), name))
    return sorted(phases)


def phase_of(phases, when):
    current = phases[0][1] if phases else ''
    for start, name in phases:
        if when >= start:
            current = name
    return current


def approved(host, known):
    return any(host == k or (k.startswith('*.') and host.endswith(k[1:])) for k in known)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('capture')
    ap.add_argument('--uid', required=True)
    ap.add_argument('--phases', required=True)
    ap.add_argument('--known', default=KNOWN)
    ap.add_argument('--opened', action='append', default=[])
    ap.add_argument('--net-log', action='append', default=[])
    ap.add_argument('--markdown')
    args = ap.parse_args()
    known = set(args.opened)
    with open(args.known, encoding='utf-8') as f:
        known.update(line.strip().lower() for line in f if line.strip())
    streams, names = collect(args.capture, args.uid)
    for path in args.net_log:
        for address, found in read_net_log(path).items():
            names.setdefault(address, set()).update(found)
    hosts = contacted(streams, names)
    phases = read_phases(args.phases)
    unknown = sorted(h for h in hosts if not approved(h, known))
    missing = [h for h in args.opened if h not in hosts]
    lines = [f'### Network check: {len(hosts)} hosts contacted, {len(unknown)} not approved', '']
    if missing:
        lines += [f'The capture did not see {", ".join(missing)}, so this result cannot be trusted.', '']
    if hosts:
        lines += ['| Host | When | Times | Approved |', '| --- | --- | --- | --- |']
    order = [name for _, name in phases]
    for host in sorted(hosts, key=lambda h: (approved(h, known), h)):
        seen = sorted({phase_of(phases, t) for t in hosts[host]},
                      key=lambda n: order.index(n) if n in order else 0)
        lines.append(f'| {host} | {", ".join(seen)} | {len(hosts[host])} | '
                     f'{"yes" if approved(host, known) else "**no**"} |')
    text = '\n'.join(lines) + '\n'
    print(text, end='')
    if args.markdown:
        with open(args.markdown, 'a', encoding='utf-8') as f:
            f.write(text)
    return 1 if unknown or missing else 0


if __name__ == '__main__':
    sys.exit(main())
