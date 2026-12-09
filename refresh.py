# Copyright 2026 Aerium Browser
# SPDX-License-Identifier: GPL-3.0-only

import argparse
import ast
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

SKIP = ('*.grd', '*.grdp', '*.xtb')
MANIFEST = '.aerium-created'


def patch_files(dirs):
    out = []
    for d in dirs:
        if os.path.isdir(d):
            out += sorted(os.path.join(d, n) for n in os.listdir(d) if n.endswith('.patch'))
    return out


def touched(patches):
    seen, created = [], set()
    known = set()
    for p in patches:
        fresh = False
        cur = None
        with open(p, encoding='utf-8', errors='surrogateescape') as f:
            for line in f:
                if line.startswith('diff --git '):
                    cur = line.split()[2][2:]
                    fresh = cur not in known
                    if fresh:
                        known.add(cur)
                        seen.append(cur)
                elif cur and fresh and line.startswith('new file mode'):
                    created.add(cur)
    return seen, created


def skipped(path, extra):
    if path in extra:
        return True
    return any(path.endswith(s[1:]) for s in SKIP)


def same(a, b):
    if not os.path.isfile(a) or not os.path.isfile(b):
        return False
    if os.path.getsize(a) != os.path.getsize(b):
        return False
    with open(a, 'rb') as x, open(b, 'rb') as y:
        return x.read() == y.read()


def put(src, dst):
    os.makedirs(os.path.dirname(dst) or '.', exist_ok=True)
    shutil.copyfile(src, dst)
    shutil.copymode(src, dst)


def write_manifest(cache, created):
    os.makedirs(cache, exist_ok=True)
    with open(os.path.join(cache, MANIFEST), 'w', encoding='utf-8') as f:
        f.write(''.join(path + '\n' for path in sorted(created)))


def read_manifest(cache):
    path = os.path.join(cache, MANIFEST)
    if not os.path.isfile(path):
        return set()
    with open(path, encoding='utf-8') as f:
        return {line.strip() for line in f if line.strip()}


def save(args):
    seen, created = touched(patch_files(args.patches))
    write_manifest(args.cache, created)
    n = 0
    for path in seen:
        if path in created:
            continue
        src = os.path.join(args.src, path)
        if os.path.isfile(src):
            put(src, os.path.join(args.cache, path))
            n += 1
    print(f'[aerium] pristine copies kept: {n}')


def git_env(tmp):
    env = dict(os.environ, GIT_CEILING_DIRECTORIES=os.path.dirname(tmp))
    env.pop('GIT_DIR', None)
    env.pop('GIT_WORK_TREE', None)
    count = int(env.get('GIT_CONFIG_COUNT') or 0)
    for key, value in (('gc.auto', '0'), ('maintenance.auto', 'false')):
        env[f'GIT_CONFIG_KEY_{count}'] = key
        env[f'GIT_CONFIG_VALUE_{count}'] = value
        count += 1
    env['GIT_CONFIG_COUNT'] = str(count)
    return env


def upstream_sources():
    out = []
    for source in (os.environ.get('CHROMIUM_SOURCE', ''), 'https://github.com/chromium/chromium'):
        if source and source not in out:
            out.append(source)
    return out


def fetch_upstream(src, paths, targets):
    got = set()
    if not paths:
        return got
    version = tree_version(src)
    tmp = tempfile.mkdtemp(prefix='aerium-pristine-')
    try:
        env = git_env(tmp)
        subprocess.run(['git', 'init', '-q'], cwd=tmp, check=True, env=env)
        ref = f'+refs/tags/{version}:refs/tags/{version}'
        fetched = False
        for index, source in enumerate(upstream_sources()):
            remote = f'source{index}'
            subprocess.run(['git', 'remote', 'add', remote, source], cwd=tmp, check=True, env=env)
            for _ in range(3):
                r = subprocess.run(['git', 'fetch', '-q', '--depth', '1', '--filter=blob:none',
                                    remote, ref], cwd=tmp, env=env)
                if r.returncode == 0:
                    fetched = True
                    break
            if fetched:
                break
        if not fetched:
            return got
        for path in paths:
            r = subprocess.run(['git', 'show', f'{version}:{path}'], cwd=tmp,
                               capture_output=True, env=env)
            if r.returncode:
                continue
            for target in targets:
                full = os.path.join(target, path)
                os.makedirs(os.path.dirname(full) or '.', exist_ok=True)
                with open(full, 'wb') as f:
                    f.write(r.stdout)
            got.add(path)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return got


def rebuild(args, missing, extra, tmp):
    if not args.base:
        print('[aerium] FATAL: no pristine copies and no base patches', file=sys.stderr)
        sys.exit(1)
    base = patch_files(args.base)
    bseen, _ = touched(base)
    bset = set(bseen)
    tb = tempfile.mkdtemp(prefix='aerium-base-')
    try:
        for path in bseen:
            if skipped(path, extra):
                continue
            src = os.path.join(args.src, path)
            if os.path.isfile(src):
                put(src, os.path.join(tb, path))
        includes = [f'--include={p}' for p in missing if p in bset]
        for p in reversed(base) if includes else []:
            r = subprocess.run(['git', 'apply', '-R', '--whitespace=nowarn', *includes, p],
                               cwd=tb, capture_output=True, text=True, env=git_env(tb))
            if r.returncode == 0:
                continue
            r = subprocess.run(['git', 'apply', '--check', '--whitespace=nowarn', *includes, p],
                               cwd=tb, capture_output=True, text=True, env=git_env(tb))
            if r.returncode:
                print(f'[aerium] FATAL: {os.path.basename(p)} did not reverse', file=sys.stderr)
                sys.exit(1)
            print(f'[aerium] {os.path.basename(p)} is new to this tree')
        for path in missing:
            orig = os.path.join(tb, path) if path in bset else os.path.join(args.src, path)
            if not os.path.isfile(orig):
                print('[aerium] FATAL: a pristine file could not be rebuilt', file=sys.stderr)
                sys.exit(1)
            put(orig, os.path.join(tmp, path))
            put(orig, os.path.join(args.cache, path))
        print(f'[aerium] pristine copies rebuilt: {len(missing)}')
    finally:
        shutil.rmtree(tb, ignore_errors=True)


def refresh(args):
    patches = patch_files(args.patches)
    seen, created = touched(patches)
    extra = set(args.skip or [])
    work = [p for p in seen if not skipped(p, extra)]
    need = [p for p in work if p not in created]
    tmp = tempfile.mkdtemp(prefix='aerium-refresh-')
    try:
        missing = []
        for path in need:
            cached = os.path.join(args.cache, path)
            if os.path.isfile(cached):
                put(cached, os.path.join(tmp, path))
            else:
                missing.append(path)
        if missing:
            got = fetch_upstream(args.src, missing, [tmp, args.cache])
            if got:
                print(f'[aerium] pristine copies fetched: {len(got)}')
            missing = [p for p in missing if p not in got]
        if missing:
            rebuild(args, missing, extra, tmp)
        excludes = [f'--exclude={s}' for s in SKIP] + [f'--exclude={p}' for p in extra]
        env = git_env(tmp)
        for p in patches:
            r = subprocess.run(['git', 'apply', '--whitespace=nowarn', *excludes, p],
                               cwd=tmp, capture_output=True, text=True, env=env)
            if r.returncode:
                print(f'[aerium] FATAL: {os.path.basename(p)} did not refresh', file=sys.stderr)
                sys.exit(1)
        for path in need:
            new = os.path.join(tmp, path)
            cached = os.path.join(args.cache, path)
            if os.path.isfile(new) and same(new, cached):
                print('[aerium] FATAL: patches were not applied during refresh', file=sys.stderr)
                sys.exit(1)
        for path in work:
            if path in created and not os.path.isfile(os.path.join(tmp, path)):
                print('[aerium] FATAL: patches were not applied during refresh', file=sys.stderr)
                sys.exit(1)
        n = 0
        for path in work:
            new = os.path.join(tmp, path)
            cur = os.path.join(args.src, path)
            if os.path.isfile(new) and not same(new, cur):
                put(new, cur)
                n += 1
        print(f'[aerium] patched files refreshed: {n} of {len(work)}')
        current = set(seen)
        restored = 0
        for root, _, names in os.walk(args.cache):
            for name in names:
                cached = os.path.join(root, name)
                path = os.path.relpath(cached, args.cache)
                if path == MANIFEST or path in current or skipped(path, extra):
                    continue
                cur = os.path.join(args.src, path)
                if os.path.isfile(cur) and not same(cached, cur):
                    put(cached, cur)
                    restored += 1
        print(f'[aerium] files no longer patched restored: {restored}')
        previous = read_manifest(args.cache)
        for base in args.base or []:
            previous |= touched(patch_files([base]))[1]
        removed = 0
        for path in sorted(previous - current):
            if skipped(path, extra) or os.path.isfile(os.path.join(args.cache, path)):
                continue
            cur = os.path.join(args.src, path)
            if os.path.isfile(cur):
                os.remove(cur)
                removed += 1
        write_manifest(args.cache, created)
        print(f'[aerium] files no longer created removed: {removed}')
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def tree_version(src):
    parts = {}
    with open(os.path.join(src, 'chrome', 'VERSION')) as f:
        for line in f:
            key, _, value = line.strip().partition('=')
            parts[key] = value
    return '.'.join(parts[k] for k in ('MAJOR', 'MINOR', 'BUILD', 'PATCH'))


def git(args, cwd, **kw):
    return subprocess.run(['git', *args], cwd=cwd, check=True, **kw)


def fatal(message):
    print(f'[aerium] FATAL: {message}', file=sys.stderr)
    sys.exit(1)


def git_read(args, cwd, env, out=None):
    error = ''
    for attempt in range(4):
        if attempt:
            time.sleep(20 * attempt)
        if out:
            with open(out, 'wb') as f:
                r = subprocess.run(['git', *args], cwd=cwd, env=env, stdout=f,
                                   stderr=subprocess.PIPE)
        else:
            r = subprocess.run(['git', *args], cwd=cwd, env=env, stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE)
        if r.returncode == 0:
            return '' if out else r.stdout.decode('utf-8', errors='replace')
        error = r.stderr.decode('utf-8', errors='replace').strip()
        print(f'[aerium] git {args[0]} failed, attempt {attempt + 1}: {error[-800:]}',
              file=sys.stderr)
    fatal(f'git {" ".join(args[:3])} kept failing: {error.splitlines()[-1] if error else ""}')


def split_raw(lines):
    files, links = [], []
    for line in lines:
        meta, _, path = line.partition('\t')
        parts = meta.split()
        old_mode, new_mode = parts[0].lstrip(':'), parts[1]
        if '160000' in (old_mode, new_mode):
            if old_mode != new_mode:
                return files, links, path
            links.append((path, parts[2], parts[3]))
        else:
            files.append(path)
    return files, links, None


def unexplained(diff_text, links):
    shas = {sha for _, old, new in links for sha in (old, new)}
    for line in diff_text.splitlines():
        if not line.startswith(('+', '-')) or line.startswith(('+++', '---')):
            continue
        body = line[1:].strip()
        if body and not body.startswith('#') and not any(sha in body for sha in shas):
            return body
    return None


def recursed(deps_text, base):
    text = '\n'.join(line.split('#', 1)[0] for line in deps_text.splitlines())
    m = re.search(r'^recursedeps\s*=\s*\[(.*?)\]', text, re.S | re.M)
    if not m:
        return set()
    out = set()
    for item in re.findall(r"""['"]([^'"]+)['"]""", m.group(1)):
        if item.startswith('src/'):
            out.add(item[4:])
        else:
            out.add(os.path.join(base, item) if base else item)
    return out


def plan_dep(src, path, old, new, recursing, moves):
    dep = os.path.join(src, path)
    env = git_env(dep)
    wanted = (old, new) if path in recursing else (new,)
    for rev in wanted:
        for _ in range(3):
            r = subprocess.run(['git', 'fetch', '-q', '--depth', '1', 'origin', rev],
                               cwd=dep, env=env)
            if r.returncode == 0:
                break
        else:
            fatal(f'{path} could not fetch {rev}')
    moves.append((path, new))
    if path not in recursing:
        return
    r = subprocess.run(['git', 'diff', '--quiet', old, new, '--', 'DEPS'], cwd=dep, env=env)
    if r.returncode not in (0, 1):
        fatal(f'{path} DEPS could not be compared')
    if r.returncode == 0:
        return
    raw = git(['diff', '--raw', '--no-abbrev', '--no-renames', old, new], dep, env=env,
              capture_output=True, text=True).stdout.splitlines()
    _, nested, odd = split_raw(raw)
    if odd:
        fatal(f'{path} adds or removes {odd}, a fresh build is needed')
    text = git(['diff', '-U0', '--no-renames', old, new, '--', 'DEPS'], dep, env=env,
               capture_output=True, text=True).stdout
    bad = unexplained(text, nested)
    if bad:
        fatal(f'{path} DEPS changes "{bad}", a fresh build is needed')
    shown = git(['show', f'{new}:DEPS'], dep, env=env, capture_output=True, text=True).stdout
    inner = recursed(shown, path)
    for inner_path, inner_old, inner_new in nested:
        full = os.path.join(path, inner_path)
        if os.path.exists(os.path.join(src, full, '.git')):
            plan_dep(src, full, inner_old, inner_new, inner, moves)


def move_dep(src, path, rev, patches):
    dep = os.path.join(src, path)
    env = git_env(dep)
    subprocess.run(['git', 'am', '--abort'], cwd=dep, env=env, capture_output=True)
    git(['-c', 'advice.detachedHead=false', 'checkout', '-q', '-f', '--detach', rev], dep, env=env)
    for root in patches:
        for p in patch_files([os.path.join(root, path)]):
            r = subprocess.run(['git', 'am', '-q', '-3', '--whitespace=nowarn', p],
                               cwd=dep, env=env, capture_output=True, text=True)
            if r.returncode:
                subprocess.run(['git', 'am', '--abort'], cwd=dep, env=env, capture_output=True)
                fatal(f'{path} patch {os.path.basename(p)} did not apply')


def literal(node):
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, (ast.List, ast.Tuple)):
        return [literal(e) for e in node.elts]
    if isinstance(node, ast.Dict):
        return {literal(k): literal(v) for k, v in zip(node.keys, node.values)}
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        return str(literal(node.left)) + str(literal(node.right))
    if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
            and node.func.id in ('Var', 'Str') and node.args):
        value = literal(node.args[0])
        return '{' + str(value) + '}' if node.func.id == 'Var' else value
    raise ValueError(type(node).__name__)


def assigned(text, name):
    for node in ast.parse(text).body:
        if isinstance(node, ast.Assign) and any(
                isinstance(t, ast.Name) and t.id == name for t in node.targets):
            return literal(node.value)
    return None


def run_hooks(src, deps_text, moved):
    try:
        hooks = assigned(deps_text, 'hooks') or []
    except (SyntaxError, ValueError):
        fatal('DEPS hooks could not be read')
    custom = {}
    gclient = os.path.join(os.path.dirname(os.path.abspath(src)), '.gclient')
    if os.path.isfile(gclient):
        try:
            with open(gclient, encoding='utf-8') as f:
                for solution in assigned(f.read(), 'solutions') or []:
                    custom.update(solution.get('custom_vars') or {})
        except (SyntaxError, ValueError):
            fatal('.gclient could not be read')
    ran = 0
    for hook in hooks:
        action = [str(a) for a in hook.get('action', [])]
        if not any(f'src/{path}' in a for a in action for path in moved):
            continue
        condition = hook.get('condition')
        if condition and not (re.fullmatch(r'\w+', condition) and custom.get(condition) is True):
            continue
        r = subprocess.run(action, cwd=os.path.dirname(os.path.abspath(src)))
        if r.returncode:
            fatal(f'hook {hook.get("name", action[0])} failed')
        ran += 1
    return ran


def upstream(args):
    current = tree_version(args.src)
    if current == args.version:
        print(f'[aerium] tree is at {current}')
        return
    tmp = tempfile.mkdtemp(prefix='aerium-upstream-')
    try:
        env = git_env(tmp)
        git(['init', '-q'], tmp, env=env)
        refs = [f'+refs/tags/{v}:refs/tags/{v}' for v in (current, args.version)]
        for index, source in enumerate(args.source):
            remote = f'source{index}'
            git(['remote', 'add', remote, source], tmp, env=env)
            git(['config', f'remote.{remote}.promisor', 'true'], tmp, env=env)
            git(['config', f'remote.{remote}.partialclonefilter', 'blob:none'], tmp, env=env)
        fetched = False
        for index, source in enumerate(args.source):
            remote = f'source{index}'
            for _ in range(3):
                r = subprocess.run(['git', 'fetch', '-q', '--depth', '1', '--filter=blob:none',
                                    remote, *refs], cwd=tmp, env=env)
                if r.returncode == 0:
                    fetched = True
                    break
            if fetched:
                break
        if not fetched:
            print('[aerium] FATAL: upstream tags could not be fetched', file=sys.stderr)
            sys.exit(1)
        raw = git_read(['diff', '--raw', '--no-abbrev', '--no-renames', current, args.version],
                       tmp, env).splitlines()
        files, links, odd = split_raw(raw)
        deleted = {line.partition('\t')[2] for line in raw
                   if line.partition('\t')[0].split()[-1:] == ['D']}
        if odd:
            fatal(f'{current} to {args.version} adds or removes {odd}, a fresh build is needed')
        if 'DEPS' in files:
            text = git_read(['diff', '-U0', '--no-renames', current, args.version, '--', 'DEPS'],
                            tmp, env)
            bad = unexplained(text, links)
            if bad:
                fatal(f'{current} to {args.version} changes DEPS "{bad}", '
                      'a fresh build is needed')
        moves = []
        shown = ''
        if links:
            shown = git_read(['show', f'{args.version}:DEPS'], tmp, env)
            recursing = recursed(shown, '')
            for path, old, new in links:
                if os.path.exists(os.path.join(args.src, path, '.git')):
                    plan_dep(args.src, path, old, new, recursing, moves)
        for path, rev in moves:
            move_dep(args.src, path, rev, args.patches or [])
        if moves and 'DEPS' in files and not os.path.isfile(os.path.join(args.cache, 'DEPS')):
            fresh_deps = os.path.join(tmp, 'DEPS.new')
            git_read(['show', f'{args.version}:DEPS'], tmp, env, out=fresh_deps)
            shutil.copyfile(fresh_deps, os.path.join(args.src, 'DEPS'))
            files.remove('DEPS')
        hooks = run_hooks(args.src, shown, [path for path, _ in moves]) if moves else 0
        diff = os.path.join(tmp, 'upstream.diff')
        git_read(['diff', '--binary', '--no-renames', current, args.version], tmp, env, out=diff)
        cache, tree = [], []
        for path in files:
            (cache if os.path.isfile(os.path.join(args.cache, path)) else tree).append(path)
        replaced = []
        for root, paths in ((args.cache, cache), (args.src, tree)):
            todo = list(paths)
            for _ in range(8):
                if not todo:
                    break
                include = [f'--include={p}' for p in todo]
                r = subprocess.run(['git', 'apply', '--whitespace=nowarn', *include, diff],
                                   cwd=root, capture_output=True, text=True, env=git_env(root))
                if r.returncode == 0:
                    break
                failed = set()
                for line in r.stderr.splitlines():
                    m = (re.match(r'error: patch failed: (.+):\d+$', line)
                         or re.match(r'error: (.+): patch does not apply$', line))
                    if m and m.group(1) in todo:
                        failed.add(m.group(1))
                if not failed:
                    print('[aerium] FATAL: upstream changes did not apply', file=sys.stderr)
                    print(r.stderr[-2000:], file=sys.stderr)
                    sys.exit(1)
                for path in sorted(failed):
                    target = os.path.join(root, path)
                    if path in deleted:
                        if os.path.lexists(target):
                            os.remove(target)
                    else:
                        git_read(['show', f'{args.version}:{path}'], tmp, env, out=target)
                    if root == args.src:
                        replaced.append(path)
                todo = [p for p in todo if p not in failed]
            else:
                fatal('upstream changes did not apply')
        if replaced:
            with open(os.path.join(args.src, 'out', 'aerium-upstream-replaced.txt'), 'a',
                      encoding='utf-8') as f:
                f.write(''.join(p + '\n' for p in replaced))
            print(f'[aerium] {len(replaced)} locally changed files taken from {args.version}')
        if tree_version(args.src) != args.version and 'chrome/VERSION' not in cache:
            print('[aerium] FATAL: the tree is not at the pinned version', file=sys.stderr)
            sys.exit(1)
        print(f'[aerium] tree moved from {current} to {args.version}: '
              f'{len(tree)} files, {len(cache)} pristine copies, {len(moves)} dependencies, '
              f'{hooks} hooks')
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def copy(args):
    n = 0
    for root, _, names in os.walk(args.from_dir):
        for name in names:
            src = os.path.join(root, name)
            dst = os.path.join(args.to_dir, os.path.relpath(src, args.from_dir))
            if not same(src, dst):
                put(src, dst)
                n += 1
    print(f'[aerium] {args.label} refreshed: {n}')


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest='cmd', required=True)
    s = sub.add_parser('save')
    s.add_argument('--src', required=True)
    s.add_argument('--cache', required=True)
    s.add_argument('patches', nargs='+')
    r = sub.add_parser('refresh')
    r.add_argument('--src', required=True)
    r.add_argument('--cache', required=True)
    r.add_argument('--version', default='')
    r.add_argument('--base', action='append')
    r.add_argument('--skip', action='append')
    r.add_argument('patches', nargs='+')
    u = sub.add_parser('upstream')
    u.add_argument('--src', required=True)
    u.add_argument('--cache', required=True)
    u.add_argument('--version', required=True)
    u.add_argument('--source', action='append', required=True)
    u.add_argument('--patches', action='append')
    c = sub.add_parser('copy')
    c.add_argument('--label', default='files')
    c.add_argument('from_dir')
    c.add_argument('to_dir')
    args = ap.parse_args()
    {'save': save, 'refresh': refresh, 'copy': copy, 'upstream': upstream}[args.cmd](args)


if __name__ == '__main__':
    main()
