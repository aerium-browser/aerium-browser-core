# Copyright 2026 Aerium Browser
# SPDX-License-Identifier: GPL-3.0-only

import argparse
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from refresh import assigned, git_env, patch_files, touched

CHROMIUM = 'https://github.com/chromium/chromium'
MIRRORS = {
    'https://chromium.googlesource.com/devtools/devtools-frontend':
        'https://github.com/ChromeDevTools/devtools-frontend',
}


def git(args, cwd, **kw):
    return subprocess.run(['git', '--literal-pathspecs', *args], cwd=cwd, env=git_env(cwd), **kw)


def read(args, cwd):
    return git(args, cwd, capture_output=True, text=True, check=True).stdout


def fetch(work, sources, ref):
    os.makedirs(work)
    git(['init', '-q'], work, check=True)
    for index, url in enumerate(sources):
        remote = f'source{index}'
        git(['remote', 'add', remote, url], work, check=True)
        git(['config', f'remote.{remote}.promisor', 'true'], work, check=True)
        git(['config', f'remote.{remote}.partialclonefilter', 'blob:none'], work, check=True)
        for _ in range(3):
            r = git(['fetch', '-q', '--depth', '1', '--filter=blob:none', remote, ref], work)
            if r.returncode == 0:
                return True
    return False


def checkout(work, rev, paths):
    present = read(['ls-tree', '-r', '-z', '--name-only', rev, '--', *paths], work)
    present = [p for p in present.split('\0') if p]
    if present:
        git(['checkout', '-q', rev, '--pathspec-from-file=-', '--pathspec-file-nul'], work,
            input='\0'.join(present).encode(), check=True)
    present = set(present)
    return [p for p in paths if p not in present]


def files_of(patch):
    out = []
    with open(patch, encoding='utf-8', errors='surrogateescape') as f:
        for line in f:
            if line.startswith('diff --git '):
                out.append(line.split()[2][2:])
    return out


def failing(work, patch):
    files = files_of(patch)
    bad = [f for f in files if git(['apply', '--check', '--whitespace=nowarn', f'--include={f}', patch],
                                   work, capture_output=True).returncode]
    return bad or files


def apply(work, patch):
    if git(['apply', '--check', '--whitespace=nowarn', patch], work,
           capture_output=True).returncode == 0:
        git(['apply', '--index', '--whitespace=nowarn', patch], work, check=True,
            capture_output=True)
        return 'clean'
    before = read(['write-tree'], work).strip()
    r = git(['apply', '--3way', '--whitespace=nowarn', patch], work,
            capture_output=True, text=True)
    if r.returncode == 0 and 'with conflicts' not in r.stderr:
        return 'merged'
    git(['read-tree', '--reset', '-u', before], work, check=True)
    return 'failed'


def source_of(deps, path):
    entry = assigned(deps, 'deps').get('src/' + path)
    if isinstance(entry, dict):
        entry = entry.get('url')
    if not entry:
        return None, None
    url, _, rev = entry.format(**assigned(deps, 'vars')).partition('@')
    return [u for u in (MIRRORS.get(url), url) if u], rev


def run(version, roots, keep):
    shown, hidden = ([os.path.abspath(f) for f in group] for group in roots)
    folders = shown + hidden
    repos = [''] + sorted({os.path.relpath(r, f) for f in folders for r, _, n in os.walk(f)
                           if r != f and any(x.endswith('.patch') for x in n)})
    tmp = tempfile.mkdtemp(prefix='aerium-dryrun-')
    report = {'clean': [], 'merged': [], 'failed': [], 'missing': [], 'hidden': {}}
    deps = None
    try:
        for repo in repos:
            series = [(p, f in hidden) for f in folders
                      for p in patch_files([os.path.join(f, repo) if repo else f])]
            if not series:
                continue
            seen, created = touched([p for p, _ in series])
            need = [p for p in seen if p not in created]
            work = os.path.join(tmp, repo or 'src')
            if repo:
                if deps is None:
                    deps = read(['show', f'{version}:DEPS'], os.path.join(tmp, 'src'))
                sources, rev = source_of(deps, repo)
                if not sources or not fetch(work, sources, rev):
                    print(f'[aerium] {repo} could not be fetched', file=sys.stderr)
                    report['missing'].append(repo)
                    continue
                rev = 'FETCH_HEAD'
            else:
                if not fetch(work, [os.environ.get('CHROMIUM_SOURCE') or CHROMIUM],
                             f'+refs/tags/{version}:refs/tags/{version}'):
                    sys.exit(f'[aerium] FATAL: {version} could not be fetched')
                rev = version
            gone = checkout(work, rev, need)
            public = {f for p, secret in series if not secret for f in files_of(p)}
            for path in gone:
                if path in public:
                    report['missing'].append(os.path.join(repo, path))
                else:
                    report['hidden']['missing'] = report['hidden'].get('missing', 0) + 1
            if keep:
                for path in need:
                    if path not in gone:
                        dst = os.path.join(keep, repo, path)
                        os.makedirs(os.path.dirname(dst), exist_ok=True)
                        shutil.copyfile(os.path.join(work, path), dst)
            git(['add', '-A'], work, check=True)
            for patch, secret in series:
                state = apply(work, patch)
                if secret:
                    report['hidden'][state] = report['hidden'].get(state, 0) + 1
                    continue
                name = os.path.join(repo, os.path.basename(patch))
                if state == 'failed':
                    name += ': ' + ', '.join(failing(work, patch))
                report[state].append(name)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return report


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--version')
    ap.add_argument('--hide', action='append', default=[])
    ap.add_argument('--keep')
    ap.add_argument('--markdown')
    ap.add_argument('patches', nargs='*')
    args = ap.parse_args()
    version = args.version or open(os.path.join(ROOT, 'chromium.pin')).read().strip()
    report = run(version, (args.patches, args.hide), args.keep)
    hidden = report['hidden']
    total = (len(report['clean']) + len(report['merged']) + len(report['failed'])
             + sum(v for k, v in hidden.items() if k != 'missing'))
    failed = len(report['failed']) + hidden.get('failed', 0)
    merged = len(report['merged']) + hidden.get('merged', 0)
    lines = [f'Dry run against {version}: {total - failed} of {total} patches apply'
             + (f', {merged} of them only with a three-way merge' if merged else '') + '.']
    if report['failed']:
        lines += ['', 'Patches that do not apply:'] + [f'- `{n}`' for n in report['failed']]
    if report['merged']:
        lines += ['', 'Patches that need a three-way merge:'] + [f'- `{n}`' for n in report['merged']]
    if hidden.get('failed') or hidden.get('merged') or hidden.get('missing'):
        failed_n, merged_n, missing_n = (hidden.get(k, 0) for k in ('failed', 'merged', 'missing'))
        lines += ['', f'Other patches: {failed_n} {"does" if failed_n == 1 else "do"} not apply, '
                      f'{merged_n} {"needs" if merged_n == 1 else "need"} a three-way merge, '
                      f'{missing_n} of their files {"is" if missing_n == 1 else "are"} gone.']
    if report['missing']:
        lines += ['', 'Patched files that are gone:'] + [f'- `{n}`' for n in report['missing']]
    text = '\n'.join(lines) + '\n'
    print(text, end='')
    if args.markdown:
        open(args.markdown, 'w', encoding='utf-8').write(text)
    return 1 if failed or report['missing'] or hidden.get('missing') else 0


if __name__ == '__main__':
    sys.exit(main())
