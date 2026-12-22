# Copyright 2026 Aerium Browser
# SPDX-License-Identifier: GPL-3.0-only

import argparse
import collections
import mmap
import re
import struct
import subprocess
import sys

NAMESPACE = re.compile(r'(?<![\w:])([A-Za-z_]\w*)::')
SKIP = {'std', '__Cr', '__1', '__gnu_cxx', 'core', 'alloc', 'base'}
NOISE = re.compile(r'^(?:vtable for |typeinfo (?:name )?for |guard variable for |'
                   r'(?:non-)?virtual thunk to |construction vtable for )')
PLAIN = [
    (r'^(?:ff_|av_|avcodec|avformat|swr_)', 'ffmpeg'),
    (r'^(?:aom_|av1_|dav1d|cdef_)', 'av1'),
    (r'^(?:vp8|vp9|vpx_)', 'vpx'),
    (r'^(?:xnn_|pthreadpool|cpuinfo)', 'xnnpack'),
    (r'^(?:Tfl|tflite|Litert)', 'tflite'),
    (r'^(?:sqlite3|sqlite)', 'sqlite'),
    (r'^(?:SSL_|EVP_|EC_|RSA_|X509|ASN1|BN_|CRYPTO_|bssl|aes_|sha\d|mlkem|mldsa|ossl)', 'boringssl'),
    (r'^(?:FT_|tt_|cff_|af_|sfnt)', 'freetype'),
    (r'^(?:hb_|_hb)', 'harfbuzz'),
    (r'^(?:u[a-z]*_\w+_\d\d$|icu)', 'icu'),
    (r'^(?:opus_|celt_|silk_)', 'opus'),
    (r'^(?:png_|jpeg_|jsimd|WebP|VP8|webp)', 'images'),
    (r'^(?:xml|xslt|html[A-Z])', 'libxml'),
    (r'^(?:Builtins_|embedded)', 'v8 builtins'),
    (r'^(?:Java_|JNI_)', 'jni'),
    (r'^(?:gl[A-Z]|GL_|EGL_)', 'gl'),
    (r'^\.L|^\$|^OUTLINED', 'compiler'),
]
PLAIN = [(re.compile(p), n) for p, n in PLAIN]
SPLIT = {'blink', 'content', 'media', 'gpu', 'webrtc', 'net', 'ui', 'extensions', 'v8', 'tint',
         'dawn', 'skgpu', 'autofill', 'optimization_guide', 'chrome'}


def symbols(path):
    with open(path, 'rb') as f:
        data = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)
    if data[:5] != b'\x7fELF\x02':
        sys.exit('not a 64-bit library')
    start = struct.unpack_from('<Q', data, 40)[0]
    count = struct.unpack_from('<H', data, 60)[0]
    sections = [struct.unpack_from('<IIQQQQIIQQ', data, start + 64 * i) for i in range(count)]
    code = {i for i, s in enumerate(sections) if s[2] & 4}
    stored = {i for i, s in enumerate(sections) if s[2] & 2 and s[1] != 8}
    table = next((s for s in sections if s[1] == 2), None)
    if table is None:
        sys.exit('no symbol table')
    names = sections[table[6]]
    seen = {}
    for offset in range(table[4], table[4] + table[5], 24):
        name, info, _, section, value, size = struct.unpack_from('<IBBHQQ', data, offset)
        if not size or section not in stored or info & 15 not in (1, 2):
            continue
        if (section, value) in seen and seen[section, value][1] >= size:
            continue
        begin = names[4] + name
        seen[section, value] = (data[begin:data.find(b'\0', begin)].decode('latin-1'), size)
    whole = sum(s[5] for i, s in enumerate(sections) if i in code)
    return [(n, s, sec in code) for (sec, _), (n, s) in seen.items()], whole


def group(raw, name):
    if 'aerium' in name.lower():
        return 'aerium', ''
    name = NOISE.sub('', name)
    found = [n for n in NAMESPACE.findall(name.split('(anonymous namespace)::', 1)[-1]
                                          if name.startswith('(anonymous') else name)]
    parts = [n for n in found if n not in SKIP]
    if parts:
        top = parts[0]
        if top[0].isupper():
            return 'classes without a namespace', ''
        return top, parts[1] if len(parts) > 1 else ''
    if found:
        return found[0], ''
    for pattern, label in PLAIN:
        if pattern.search(raw):
            return label, ''
    return 'other', ''


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('library')
    parser.add_argument('--top', type=int, default=60)
    args = parser.parse_args()
    entries, whole = symbols(args.library)
    plain = subprocess.run(['c++filt'], input='\n'.join(re.sub(r'\.llvm\.\d+|\.cold$|\.\d+$', '', n)
                                                        for n, _, _ in entries),
                           stdout=subprocess.PIPE, text=True, check=True).stdout.split('\n')
    total, inner = collections.Counter(), collections.defaultdict(collections.Counter)
    code = 0
    for (raw, size, is_code), name in zip(entries, plain):
        top, sub = group(raw, name)
        total[top] += size
        code += size if is_code else 0
        if top in SPLIT:
            inner[top][sub or '-'] += size
    print(f'{len(entries)} symbols, {code / 1e6:.1f} of {whole / 1e6:.1f} MB of code named')
    print()
    print('| Part | MB | Largest inside |')
    print('| --- | --- | --- |')
    for name, size in total.most_common(args.top):
        inside = ', '.join(f'{n} {s / 1e6:.1f}' for n, s in inner[name].most_common(8) if s > 2e5)
        print(f'| {name} | {size / 1e6:.2f} | {inside} |')


if __name__ == '__main__':
    main()
