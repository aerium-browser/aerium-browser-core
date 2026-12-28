#!/bin/bash
# Copyright 2026 Aerium Browser
# SPDX-License-Identifier: GPL-3.0-only

set -e
source lib.sh

MODE_CI=0
[ "$1" = "--ci" ] && MODE_CI=1

# Time budget for this stage, expressed as "job timeout minus what the
# checkpoint round-trip needs", and measured from when the STAGE started - not
# from when this script started.
#
# The distinction matters: restoring the saved tree happens in the workflow
# before build.sh is even invoked, and the checkpoint is currently ~20 GB
# compressed, so download+unpack can easily eat 30-45 min. Budgeting 250 min
# from build.sh's own start therefore allowed restore + 250 + pack + upload to
# exceed the 350-min job timeout, at which point GitHub kills the runner
# mid-step: the job shows a step stuck "in_progress", the log upload never
# happens (HTTP 404 when you go looking for it), and the stage's progress is
# lost. That is the failure signature on runs 42/43/45.
#
# The stage action exports STAGE_START_TS before the restore step, so the
# elapsed calculation below covers restore too and self-corrects as the
# checkpoint grows.
JOB_TIMEOUT_MIN=${JOB_TIMEOUT_MIN:-350}
CHECKPOINT_RESERVE_MIN=${CHECKPOINT_RESERVE_MIN:-60}
TOTAL_BUDGET_MIN=${TOTAL_BUDGET_MIN:-$((JOB_TIMEOUT_MIN - CHECKPOINT_RESERVE_MIN))}
START_TS=${STAGE_START_TS:-$(date +%s)}

export VERSION=$(tr -d '[:space:]' < chromium.pin)

# --- target architecture ------------------------------------------------------
# arm64 unless the workflow says otherwise. Everything that varies with the
# architecture is derived here, in one place, so a second workflow only has to
# set AERIUM_TARGET_CPU and nothing downstream needs a second opinion:
#
#   target_cpu    what args.gn is rewritten to say
#   ABI           what Android calls the same thing, and what goes in the APK
#                 filename - it is the name people match against their device,
#                 not the GN spelling
#
# x86 (32-bit) is deliberately absent. Android dropped it for new devices years
# ago and the only things left running it are old emulator images; adding a
# third build to the queue for those is not a trade worth making.
export AERIUM_TARGET_CPU="${AERIUM_TARGET_CPU:-arm64}"
case "$AERIUM_TARGET_CPU" in
    arm64) export AERIUM_ABI=arm64-v8a ;;
    x64)   export AERIUM_ABI=x86_64 ;;
    *)
        echo "[aerium] FATAL: AERIUM_TARGET_CPU=$AERIUM_TARGET_CPU is not one of arm64, x64" >&2
        exit 1
        ;;
esac
echo "[aerium] target cpu: $AERIUM_TARGET_CPU  abi: $AERIUM_ABI"
export CHROMIUM_SOURCE=https://chromium.googlesource.com/chromium/src.git
export DEBIAN_FRONTEND=noninteractive
echo "[aerium] chromium version: $VERSION  ci: $MODE_CI"
if [ "${AERIUM_KIND:-}" = bundle ]; then
    AERIUM_TARGET=chrome_public_bundle
    AERIUM_PACKAGE=aab
else
    AERIUM_TARGET=chrome_public_apk
    AERIUM_PACKAGE=apk
fi
echo "[aerium] package: $AERIUM_PACKAGE"

# --- stage diagnostics --------------------------------------------------------
# The CI job log can only be read from its tail (~400 KB, i.e. the last couple
# of minutes of a five-hour job), so anything printed near the START of a stage
# is unreadable in practice. Everything worth knowing is therefore appended to
# this file as it happens and dumped by a step at the very END of the job.
# The stage action seeds the same path before the build starts.
STAGE_DIAG="${STAGE_DIAG:-$SCRIPT_DIR/stage-diag.txt}"
# Full build output, kept so the end-of-job dump can show its FIRST lines -
# that is where the backend says whether it loaded the restored incremental
# state. Deliberately named without "siso" in it: the straggler kill below
# matches processes on that string and must not shoot this file's writer.
BUILD_LOG="${BUILD_LOG:-$SCRIPT_DIR/chromium/build_stdout.log}"

# Keep the big tool caches on the large build mount (chromium/) instead of the
# small root filesystem: vpython venvs alone are multiple GB and overflow the
# CI runner's root disk otherwise. Not part of the stage artifact; they are
# recreated cheaply on each stage.
mkdir -p chromium/.vpython-root chromium/.cipd-cache chromium/.tmp chromium/.cache
export VPYTHON_VIRTUALENV_ROOT="$SCRIPT_DIR/chromium/.vpython-root"
export CIPD_CACHE_DIR="$SCRIPT_DIR/chromium/.cipd-cache"
export TMPDIR="$SCRIPT_DIR/chromium/.tmp"
export XDG_CACHE_HOME="$SCRIPT_DIR/chromium/.cache"

# --- system dependencies: needed on every (fresh) CI runner -----------------
aerium_apt_ok=0
for attempt in 1 2 3 4 5; do
    if sudo apt-get update && sudo apt-get install -y sudo lsb-release file nano git curl python3 python3-pillow imagemagick librsvg2-bin zstd; then
        aerium_apt_ok=1
        break
    fi
    echo "[aerium] apt-get failed (attempt $attempt), retrying in $((attempt * 30))s"
    sleep $((attempt * 30))
done
if [ "$aerium_apt_ok" != 1 ]; then
    for tool in git curl python3 zstd file convert rsvg-convert; do
        command -v "$tool" >/dev/null 2>&1 || { echo "[aerium] FATAL: apt-get kept failing and $tool is missing" >&2; exit 1; }
    done
    echo "[aerium] apt-get kept failing, but every tool the build needs is already installed"
fi
# Every stage runs on a fresh runner, so this install repeats each time and
# each time it leaves the downloaded .debs and package lists on the ROOT
# filesystem - which maximize-build-space has already shrunk to a ~10 GB
# reserve, minus the 6 GB swap file carved out of it. Root filling up kills the
# runner agent itself, which is why the dead stages have no log at all. Clean
# up immediately instead of only at the end of first-stage setup.
sudo apt-get clean
sudo rm -rf /var/lib/apt/lists/*

# depot_tools must live on the big build mount, not next to the checkout: it
# plus its bootstrapped python3/cipd payload is well over a GB, and
# $SCRIPT_DIR is on the root filesystem. It is deliberately outside
# chromium/src so the checkpoint tar never picks it up; each stage re-clones
# it, which is cheap.
DEPOT_TOOLS_DIR="$SCRIPT_DIR/chromium/depot_tools"
if [ ! -d "$DEPOT_TOOLS_DIR" ]; then
    git clone --depth 1 https://chromium.googlesource.com/chromium/tools/depot_tools.git \
        "$DEPOT_TOOLS_DIR"
fi
export PATH="$DEPOT_TOOLS_DIR:$PATH"

# depot_tools normally self-bootstraps (fetches its pinned python3/cipd
# tooling) the first time gclient/gn runs. On resumed stages the entire
# fresh-setup block below - the only place that calls gclient/gn - is
# skipped, so a freshly cloned depot_tools here never gets bootstrapped and
# autoninja fails with "python3_bin_reldir.txt not found". Run the
# dedicated bootstrap-only script unconditionally so every stage has a
# working depot_tools regardless of whether source setup runs.
"$DEPOT_TOOLS_DIR/ensure_bootstrap"

# git am needs a committer identity on fresh CI runners
git config --global user.name  >/dev/null 2>&1 || git config --global user.name 'github-actions[bot]'
git config --global user.email >/dev/null 2>&1 || git config --global user.email 'github-actions[bot]@users.noreply.github.com'

# --- source setup: only on the first stage ----------------------------------
if [ ! -f chromium/src/BUILD.gn ]; then
    mkdir -p chromium/src/out/Default
    cd chromium
    gclient root
    cd src
    git init
    git remote add origin $CHROMIUM_SOURCE
    for attempt in 1 2 3 4 5; do
        git fetch --depth 1 $CHROMIUM_SOURCE +refs/tags/$VERSION:chromium_$VERSION && break
        [ "$attempt" = 5 ] && exit 1
        echo "[aerium] chromium fetch failed (attempt $attempt), retrying in $((attempt * 30))s"
        sleep $((attempt * 30))
    done
    git checkout $VERSION
    export COMMIT=$(git show-ref -s $VERSION | head -n1)
    cat > ../.gclient <<EOF
solutions = [
  {
    "name": "src",
    "url": "$CHROMIUM_SOURCE@$COMMIT",
    "deps_file": "DEPS",
    "managed": False,
    "custom_vars": {
      "checkout_android_prebuilts_build_tools": True,
      # chrome_pgo_phase=2 (args.gn) consumes real profile data - it needs
      # this checked out, or gn gen fails outright looking for a .profdata
      # file that was never downloaded.
      "checkout_pgo_profiles": True,
      "checkout_telemetry_dependencies": False,
      "codesearch": "Debug",
    },
  },
]
target_os = ["android"]
EOF
    git submodule foreach git config -f ./.git/config submodule.$name.ignore all
    git config --add remote.origin.fetch '+refs/tags/*:refs/tags/*'

    gclient sync -D --no-history --nohooks
    gclient runhooks
    rm -rf third_party/angle/third_party/VK-GL-CTS/

    ./build/install-build-deps.sh --no-prompt --unsupported
    sudo apt-get clean
    sudo rm -rf /var/lib/apt/lists/*

    python3 "$SCRIPT_DIR/refresh.py" save --src . --cache out/aerium-pristine \
        "$SCRIPT_DIR/patches" ${AERIUM_UI_DIR:+"$AERIUM_UI_DIR/engine/patches"}
    source $SCRIPT_DIR/apply.sh
    if [ -n "${AERIUM_UI_DIR:-}" ]; then
        source "$AERIUM_UI_DIR/engine/apply.sh"
    fi
    python3 "$SCRIPT_DIR/tools/google_scan.py" --src . \
        --known "$SCRIPT_DIR/tools/google_known.txt" \
        ${AERIUM_UI_DIR:+--known "$AERIUM_UI_DIR/engine/google_known.txt"} || true

    find . -name '*.grd.gritdeps' -not -path './out/*' | while read -r deps; do
        grd="${deps%.gritdeps}"
        [ -f "$grd" ] || continue
        if python3 tools/grit/grit_info.py --all-inputs "$grd" > "$deps.new" 2>/dev/null; then
            if ! cmp -s "$deps" "$deps.new"; then
                echo "[aerium] regenerated $deps"
            fi
            mv "$deps.new" "$deps"
        else
            echo "[aerium] warning: could not regenerate $deps; keeping original"
            rm -f "$deps.new"
        fi
    done

    cp $SCRIPT_DIR/args.gn out/Default/args.gn
    # The checked-in args.gn names arm64. Rewritten rather than kept in two
    # files so that every other argument - and there are thirty of them - stays
    # in one place and cannot drift between architectures.
    sed -i "s|^target_cpu = .*|target_cpu = \"$AERIUM_TARGET_CPU\"|" out/Default/args.gn
    grep -q "^target_cpu = \"$AERIUM_TARGET_CPU\"$" out/Default/args.gn || {
        echo "[aerium] FATAL: target_cpu was not set in out/Default/args.gn" >&2
        exit 1
    }
    if [ -n "${AERIUM_UI_DIR:-}" ] && [ -f "$AERIUM_UI_DIR/engine/args.gn" ]; then
        while IFS= read -r aerium_arg; do
            case "$aerium_arg" in ''|'#'*) continue ;; esac
            sed -i "/^${aerium_arg%% =*} = /d" out/Default/args.gn
            echo "$aerium_arg" >> out/Default/args.gn
        done < "$AERIUM_UI_DIR/engine/args.gn"
    fi
    if [ -n "${AERIUM_EXTRA_ARGS:-}" ]; then
        while IFS= read -r extra_arg; do
            [ -z "$extra_arg" ] && continue
            sed -i "/^${extra_arg%% =*} = /d" out/Default/args.gn
            echo "$extra_arg" >> out/Default/args.gn
        done <<< "$AERIUM_EXTRA_ARGS"
    fi
    if [ -n "${AERIUM_UI_DIR:-}" ]; then
        gn gen out/Default > "$SCRIPT_DIR/gn_gen.log" 2>&1 || {
            echo "[aerium] FATAL: gn gen failed, the log is in the encrypted failure marker" >&2
            exit 1
        }
        echo "[aerium] gn gen done"
    else
        gn gen out/Default
    fi

    # Nothing past this point runs git against chromium/src (no later stage
    # calls gclient/git - only ninja), so its history is dead weight. This
    # is a modest, low-risk reclaim; it does not touch out/Default or any
    # third_party checkout the build actually depends on.
    rm -rf .git

    cd $SCRIPT_DIR
    AERIUM_FRESH=1
fi

cd chromium/src

if [ -z "${AERIUM_FRESH:-}" ]; then
    python3 "$SCRIPT_DIR/refresh.py" upstream --src . --cache out/aerium-pristine --version "$VERSION" \
        --source "$CHROMIUM_SOURCE" --source https://github.com/chromium/chromium \
        --patches "$SCRIPT_DIR/patches" ${AERIUM_UI_DIR:+--patches "$AERIUM_UI_DIR/engine/patches"}
    for part in api bridge defaults; do
        if [ -d "$SCRIPT_DIR/$part" ]; then
            python3 "$SCRIPT_DIR/refresh.py" copy --label "core $part" "$SCRIPT_DIR/$part" "aerium/$part"
        fi
    done
    if [ -n "${AERIUM_UI_DIR:-}" ]; then
        source "$AERIUM_UI_DIR/engine/refresh.sh"
    else
        python3 "$SCRIPT_DIR/refresh.py" refresh --src . --cache out/aerium-pristine \
            --base "$SCRIPT_DIR/patches" "$SCRIPT_DIR/patches"
    fi
fi

python3 "$SCRIPT_DIR/tools/crlset.py" --version "$VERSION" --out aerium/defaults/aerium_crl_set.inc

aerium_version_arg=""
if [ -n "${GITHUB_RUN_NUMBER:-}" ]; then
    aerium_build_number=$(echo "$VERSION" | cut -d. -f3)
    aerium_base_code=$(python3 build/util/android_chrome_version.py --version-name "$VERSION" \
        --arch "$AERIUM_TARGET_CPU" | sed -n 's/^CHROME_VERSION_CODE=//p')
    [ -n "$aerium_build_number" ] && [ -n "$aerium_base_code" ] || {
        echo "[aerium] FATAL: no version code for $VERSION" >&2
        exit 1
    }
    [ "$GITHUB_RUN_NUMBER" -lt 10000 ] || {
        echo "[aerium] FATAL: run number $GITHUB_RUN_NUMBER does not fit the version code" >&2
        exit 1
    }
    aerium_version_arg="android_override_version_code = \"$((aerium_build_number * 100000 + GITHUB_RUN_NUMBER * 10 + aerium_base_code % 10))\""
fi
aerium_args_changed=""
declare -A aerium_args_wanted=()
aerium_args_order=()
while IFS= read -r aerium_arg; do
    case "$aerium_arg" in ''|'#'*) continue ;; esac
    aerium_key=${aerium_arg%% =*}
    [ "$aerium_key" = target_cpu ] && continue
    [ -n "${aerium_args_wanted[$aerium_key]+set}" ] || aerium_args_order+=("$aerium_key")
    aerium_args_wanted[$aerium_key]=$aerium_arg
done < <(
    cat "$SCRIPT_DIR/args.gn"
    if [ -n "${AERIUM_UI_DIR:-}" ] && [ -f "$AERIUM_UI_DIR/engine/args.gn" ]; then
        cat "$AERIUM_UI_DIR/engine/args.gn"
    fi
    if [ -n "${AERIUM_EXTRA_ARGS:-}" ]; then
        printf '%s\n' "$AERIUM_EXTRA_ARGS"
    fi
)
for aerium_key in "${aerium_args_order[@]}"; do
    aerium_arg=${aerium_args_wanted[$aerium_key]}
    if [ "$(grep -c "^${aerium_key} = " out/Default/args.gn)" = 1 ] \
        && grep -qxF -- "$aerium_arg" out/Default/args.gn; then
        continue
    fi
    sed -i "/^${aerium_key} = /d" out/Default/args.gn
    echo "$aerium_arg" >> out/Default/args.gn
    aerium_args_changed=1
done
mapfile -t aerium_args_present < <(sed -n 's/^\([A-Za-z_][A-Za-z0-9_]*\) = .*/\1/p' out/Default/args.gn)
for aerium_key in "${aerium_args_present[@]}"; do
    case "$aerium_key" in target_cpu|android_override_version_code) continue ;; esac
    [ -n "${aerium_args_wanted[$aerium_key]+set}" ] && continue
    sed -i "/^${aerium_key} = /d" out/Default/args.gn
    aerium_args_changed=1
done
[ -n "$aerium_args_changed" ] && echo "[aerium] build settings refreshed"
unset aerium_args_wanted aerium_args_order aerium_args_present aerium_key aerium_arg
if [ -n "$aerium_args_changed" ] \
    || [ "$(grep '^android_override_version_code = ' out/Default/args.gn || true)" != "$aerium_version_arg" ]; then
    sed -i '/^android_override_version_code = /d' out/Default/args.gn
    if [ -n "$aerium_version_arg" ]; then
        echo "$aerium_version_arg" >> out/Default/args.gn
    fi
    if [ -n "${AERIUM_UI_DIR:-}" ]; then
        gn gen out/Default > "$SCRIPT_DIR/gn_gen.log" 2>&1 || {
            echo "[aerium] FATAL: gn gen failed, the log is in the encrypted failure marker" >&2
            exit 1
        }
    else
        gn gen out/Default
    fi
fi
if [ -n "$aerium_version_arg" ]; then
    echo "[aerium] version code: ${aerium_version_arg##* = }"
fi

# compile prerequisites must exist on every fresh runner
./build/install-build-deps.sh --no-prompt --unsupported || true
# ...and its .debs must not be left sitting on the small root filesystem.
sudo apt-get clean || true
sudo rm -rf /var/lib/apt/lists/* || true
df -h / "$SCRIPT_DIR/chromium" || true

# --- build (time-boxed in CI mode) -------------------------------------------
if [ $MODE_CI = 1 ]; then
    ELAPSED_MIN=$(( ($(date +%s) - START_TS) / 60 ))
    REMAINING_MIN=$(( TOTAL_BUDGET_MIN - ELAPSED_MIN ))
    if [ $REMAINING_MIN -lt 15 ]; then
        echo "[aerium] no time left for compiling this stage; resuming next stage"
        exit 0
    fi
    echo "[aerium] compiling for at most $REMAINING_MIN minutes"
    # -j 2: the free runners have 4 vCPUs but only 16 GB RAM; even -j 3 got
    # the compiler OOM-killed (exit 137) on heavy TU clusters. Two jobs peak
    # at ~14 GB worst case, which fits without relying on swap.
    #
    # NOTE on the timeout invocation: do NOT pass --foreground here. Per GNU
    # coreutils docs, --foreground means "children of command will not be
    # timed out" - i.e. the SIGINT would only reach the `autoninja` wrapper,
    # not ninja's actual compiler subprocesses, which could then keep
    # compiling (and writing object files) for the full -k grace period
    # regardless of the intended cutoff. Every previous timed-out stage
    # failed with exit 137 at almost exactly the REMAINING_MIN mark - the
    # signature of the -k grace period's SIGKILL, not a graceful stop.
    # Without --foreground, timeout puts autoninja/ninja in their own
    # process group and signals the whole group, so SIGINT reaches the
    # in-flight compiler jobs directly. -k is a backstop for any single
    # translation unit that's slow to unwind; it was 10m, which together
    # with the graceful wait below could push the stage past its 350-min
    # job timeout, and 5m is already far more than an interrupted compile
    # needs.
    # The `|| true` is not decoration: this runs under `set -e`, and a
    # pipeline's status is tee's, so an unwritable diagnostics file would
    # otherwise abort the stage before it compiled anything.
    { set +e
      echo "=== [$(date -u '+%H:%M:%SZ')] PRE-BUILD incremental state ==="
      ls -la out/Default/.siso_fs_state out/Default/.siso_fs_state.journal 2>&1
      if [ -f out/Default/.aerium_low_disk ]; then
          echo "=== LOW DISK REPORT CARRIED OVER FROM THE PREVIOUS STAGE ==="
          cat out/Default/.aerium_low_disk
          echo "=== end carried-over report ==="
          rm -f out/Default/.aerium_low_disk
      fi
    } 2>&1 | tee -a "$STAGE_DIAG" || true

    # If the log is not creatable, send it to /dev/null rather than leaving
    # tee to die on its first write: tee holds the read end of autoninja's
    # stdout pipe, so a dead tee means SIGPIPE straight into the compiler.
    : > "$BUILD_LOG" 2>/dev/null || BUILD_LOG=/dev/null

    AERIUM_BUILD_SHELL_PID=$$

    aerium_root_avail_mb() {
        _v=$(df -BM --output=avail / 2>/dev/null | tail -1 | tr -d ' ')
        _v=${_v%M}
        case "$_v" in
            ''|*[!0-9]*) echo -1 ;;
            *) echo "$_v" ;;
        esac
    }

    aerium_reclaim_root() {
        sudo apt-get clean >/dev/null 2>&1 || true
        sudo rm -rf /var/cache/apt/archives/*.deb >/dev/null 2>&1 || true
        sudo journalctl --vacuum-size=10M >/dev/null 2>&1 || true
        sudo rm -rf /opt/hostedtoolcache >/dev/null 2>&1 || true
    }

    aerium_sample_resources() {
        _reclaimed=0
        _stopped=0
        while :; do
            _root_m=$(aerium_root_avail_mb)
            _root_avail="${_root_m}M"

            if [ "$_root_m" -ge 0 ] && [ "$_root_m" -lt 4096 ] \
               && [ "$_reclaimed" = 0 ]; then
                _reclaimed=1
                printf '[aerium] root down to %s - reclaiming\n' "$_root_avail" || true
                aerium_reclaim_root
                _root_m=$(aerium_root_avail_mb)
                _root_avail="${_root_m}M"
                printf '[aerium] root after reclaim: %s\n' "$_root_avail" || true
            fi

            if [ "$_root_m" -ge 0 ] && [ "$_root_m" -lt 2048 ] \
               && [ "$_stopped" = 0 ]; then
                _stopped=1
                mkdir -p out/Default >/dev/null 2>&1 || true
                {
                    printf 'The previous stage stopped itself early.\n'
                    printf 'Root filesystem was down to %s at %s.\n' \
                        "$_root_avail" "$(date -u '+%Y-%m-%dT%H:%M:%SZ')"
                    printf 'The runner agent is killed when root reaches zero, and\n'
                    printf 'a killed runner uploads no log, so the build was\n'
                    printf 'interrupted to force a checkpoint while that was still\n'
                    printf 'possible. Largest consumers of / at that moment:\n'
                    du -xhd1 / 2>/dev/null | sort -rh | head -12
                } > out/Default/.aerium_low_disk 2>/dev/null || true
                printf '[aerium] WARNING root at %s - interrupting the build so this stage checkpoints instead of being killed\n' \
                    "$_root_avail" || true
                pkill -INT -P "$AERIUM_BUILD_SHELL_PID" -x timeout >/dev/null 2>&1 || true
            fi

            if [ -n "${AERIUM_UI_DIR:-}" ]; then
                printf '[aerium] progress %s\n' \
                    "$(tail -c 8192 "$BUILD_LOG" 2>/dev/null | grep -aoE '\[[0-9]+/[0-9]+\]' | tail -n 1)" || true
            fi
            printf '[aerium] res %s root_avail=%s build_avail=%s mem_avail=%s swap_free=%s\n' \
                "$(date -u +%H:%M:%S)" \
                "$_root_avail" \
                "$(df -BM --output=avail "$SCRIPT_DIR/chromium" 2>/dev/null | tail -1 | tr -d ' ')" \
                "$(awk '/^MemAvailable:/{printf "%dM", $2/1024}' /proc/meminfo)" \
                "$(awk '/^SwapFree:/{printf "%dM", $2/1024}' /proc/meminfo)"
            sleep 120
        done
    }
    aerium_sample_resources &
    AERIUM_RES_PID=$!

    set +e
    # Output goes through a process substitution rather than a plain `|
    # tee` on purpose: a pipe would make the shell block until every
    # process holding the write end has exited, which is unbounded if the
    # backend hangs. With >(...) the exit status below is still timeout's
    # own and the wait stays bounded by the loop that follows.
    if [ -n "${AERIUM_UI_DIR:-}" ]; then
        timeout -s INT -k 5m ${REMAINING_MIN}m \
            autoninja -j "${NINJA_JOBS:-2}" -k "${NINJA_KEEP_GOING:-0}" \
            -C out/Default "$AERIUM_TARGET" \
            >> "$BUILD_LOG" 2>&1
        RET=$?
    else
        timeout -s INT -k 5m ${REMAINING_MIN}m \
            autoninja -j "${NINJA_JOBS:-2}" -k "${NINJA_KEEP_GOING:-0}" \
            -C out/Default "$AERIUM_TARGET" \
            > >(tee -a "$BUILD_LOG") 2>&1
        RET=$?
    fi
    set -e
    kill "$AERIUM_RES_PID" 2>/dev/null || true
    wait "$AERIUM_RES_PID" 2>/dev/null || true

    # Let the build backend finish its own shutdown before force-killing
    # anything.
    #
    # `timeout` returns as soon as its DIRECT child exits - verified: with a
    # child that dies on SIGINT while a grandchild lives on, timeout returns
    # 124 immediately and the grandchild keeps running. Here the direct child
    # is the autoninja wrapper and the grandchild is siso, so the old
    # `pkill -9 -f siso` on the very next line could be landing while siso is
    # still unwinding.
    #
    # That matters because the tail end of that unwind is where siso writes
    # out/Default/.siso_fs_state - the record of which command produced which
    # output, and therefore the ONLY thing that lets the next stage skip work
    # it has already done. The object files themselves carry no such marker,
    # which is why every stage has been rewriting the same ~28,300 objects
    # byte-identically. Whether the SIGKILL really was landing mid-write is
    # what the end-of-job diagnostics settle: a checkpoint carrying a large
    # .siso_fs_state and no journal means siso now shuts down cleanly.
    #
    # Bounded at 4 minutes: writing the state takes seconds, and the stage
    # still has to pack and upload ~20 GB inside the job timeout.
    #
    # Matched on the process NAME, not on `pgrep -f siso`: -f tests the whole
    # command line, which also matches any shell whose arguments merely
    # mention siso, and a false positive here burns the full four minutes of
    # a stage's budget waiting for a process that was never the build.
    siso_alive() {
        pgrep -x siso >/dev/null 2>&1 || pgrep -f '(^|/)siso ninja' >/dev/null 2>&1
    }
    for _ in $(seq 1 120); do
        siso_alive || break
        sleep 2
    done
    # Anything still alive after that is a straggler that would keep writing
    # to the tree while the stage action packs it into the resume artifact.
    pkill -9 -f 'siso' 2>/dev/null || true
    sleep 3

    { set +e
      echo "=== [$(date -u '+%H:%M:%SZ')] POST-BUILD incremental state (autoninja rc=$RET) ==="
      ls -la out/Default/.siso_fs_state out/Default/.siso_fs_state.journal 2>&1
      echo "--- every siso/ninja entry in out/Default ---"
      ls -la out/Default 2>/dev/null | grep -i 'siso\|ninja'
    } 2>&1 | tee -a "$STAGE_DIAG" || true
    if [ $RET = 124 ]; then
        echo "[aerium] time budget reached; build will resume on the next stage"
        exit 0
    elif [ $RET != 0 ]; then
        echo "[aerium] build failed with exit code $RET"
        # siso (the build backend modern Chromium uses in place of
        # plain ninja) does not echo a failing command's own output to
        # stdout - it only prints "see ./out/Default/siso_output for full
        # command line and output" and leaves it at that. Without this dump,
        # every CI failure was a black box that could only be diagnosed by
        # downloading the multi-GB resume artifact and looking inside it.
        if [ -f out/Default/siso_output ]; then
            echo "[aerium] --- tail of out/Default/siso_output (last 200 lines) ---"
            if [ -n "${AERIUM_UI_DIR:-}" ]; then
                echo "[aerium] $(grep -cE ': (fatal )?error:' out/Default/siso_output) compile errors, the details are in the encrypted failure marker"
            else
                tail -n 200 out/Default/siso_output || true
            fi
            echo "[aerium] --- end of siso_output tail ---"
        fi
        exit $RET
    fi
else
    autoninja -j "${NINJA_JOBS:-2}" -k "${NINJA_KEEP_GOING:-1}" -C out/Default "$AERIUM_TARGET"
fi

# --- sign & finish ------------------------------------------------------------
export PATH=$PWD/third_party/jdk/current/bin/:$PATH
export ANDROID_HOME=$PWD/third_party/android_sdk/public

mkdir -p $SCRIPT_DIR/release
set_keys
UNSIGNED_APK=out/Default/apks/ChromePublic.$AERIUM_PACKAGE
[ -f "$UNSIGNED_APK" ] || { echo "[aerium] FATAL: $UNSIGNED_APK was not built" >&2; exit 1; }
APK_BASE=${AERIUM_APK_BASE:-aerium-core}
FINAL_NAME=$APK_BASE-$VERSION-$AERIUM_ABI.$AERIUM_PACKAGE
if [ "$AERIUM_PACKAGE" = aab ]; then
    sign_bundle "$UNSIGNED_APK" "$SCRIPT_DIR/release/$FINAL_NAME"
else
    sign_apk "$UNSIGNED_APK" "$SCRIPT_DIR/release/$FINAL_NAME"
fi
rm -rf $SCRIPT_DIR/keys
if [ -n "$aerium_version_arg" ]; then
    aerium_expected_code=$(tr -d '"' <<<"${aerium_version_arg##* = }")
    if [ "$AERIUM_PACKAGE" = aab ]; then
        aerium_built_code=$(java -jar third_party/android_build_tools/bundletool/cipd/bundletool.jar \
            dump manifest --bundle "$SCRIPT_DIR/release/$FINAL_NAME" \
            --xpath /manifest/@android:versionCode 2>/dev/null | tr -d '[:space:]' || true)
    else
        aerium_aapt2=$(ls -d "$ANDROID_HOME"/build-tools/*/aapt2 2>/dev/null | sort -V | tail -n1 || true)
        aerium_built_code=$("$aerium_aapt2" dump badging "$SCRIPT_DIR/release/$FINAL_NAME" 2>/dev/null \
            | sed -n "s/^package: .* versionCode='\([0-9]*\)'.*/\1/p" || true)
    fi
    [ "$aerium_built_code" = "$aerium_expected_code" ] || {
        echo "[aerium] FATAL: the build has version code ${aerium_built_code:-unknown}, expected $aerium_expected_code" >&2
        exit 1
    }
    echo "[aerium] version code check: $aerium_built_code"
fi
if [ -n "${AERIUM_UI_DIR:-}" ] && [ "$AERIUM_PACKAGE" = aab ]; then
    bundletool=third_party/android_build_tools/bundletool/cipd/bundletool.jar
    bundle_package=$(java -jar "$bundletool" dump manifest --bundle "$SCRIPT_DIR/release/$FINAL_NAME" \
        --xpath /manifest/@package 2>/dev/null | tr -d '[:space:]')
    [ "$bundle_package" = com.aeriumbrowser.android ] \
        || { echo "[aerium] FATAL: the bundle is not com.aeriumbrowser.android" >&2; exit 1; }
    if grep -q '^com.aeriumbrowser.android.ui.AeriumUiProvider ->' "$UNSIGNED_APK.mapping" 2>/dev/null; then
        echo "[aerium] bundle check: package and UI layer present"
    else
        echo "[aerium] WARNING: the UI layer was not found in the R8 mapping"
    fi
elif [ -n "${AERIUM_UI_DIR:-}" ]; then
    aapt2=$(ls -d "$ANDROID_HOME"/build-tools/*/aapt2 2>/dev/null | sort -V | tail -n1)
    badging=$("$aapt2" dump badging "$SCRIPT_DIR/release/$FINAL_NAME" 2>/dev/null || true)
    grep -q "^package: name='com.aeriumbrowser.android'" <<<"$badging" \
        || { echo "[aerium] FATAL: the apk is not com.aeriumbrowser.android" >&2; exit 1; }
    grep -q "^application-label:'Aerium'" <<<"$badging" \
        || { echo "[aerium] FATAL: the apk is not labelled Aerium" >&2; exit 1; }
    if grep -q '^com.aeriumbrowser.android.ui.AeriumUiProvider ->' "$UNSIGNED_APK.mapping" 2>/dev/null; then
        echo "[aerium] apk check: Aerium label, package and UI layer present"
    else
        echo "[aerium] WARNING: the UI layer was not found in the R8 mapping"
    fi
fi

# --- Archive what a native crash report needs to symbolise (issue #11).
#
# Every native crash report this project has received so far is offsets with
# no names: args.gn sets symbol_level = 0, and R8 renames every Java class and
# method in a release build. That cost real diagnosis time on issue #11 - the
# first report was readable only because its poison-byte fault address
# happened to spell out the bug by itself, and the second report is a stack of
# single- and double-letter class names (fo6.onAnimationEnd, co6.d, yn6.a...)
# that nothing here can currently map back to source.
#
# Neither artifact goes in the public release. They ride along in the
# existing aerium-android-<arch> workflow artifact instead (30-day retention,
# set in the stage action) - the mapping is only useful with a matching crash
# report anyway, and the unstripped library would roughly double the size of
# what most people are here to download.
#
# The mapping file's name comes from GN's own rule
# (proguard_mapping_path = "$_final_apk_path.mapping" in
# build/config/android/rules.gni), so it always sits next to the unsigned
# apk under whatever name upstream gave it - it is not renamed by sign_apk,
# which only ever writes its signed copy elsewhere.
if [ -f "$UNSIGNED_APK.mapping" ]; then
    cp "$UNSIGNED_APK.mapping" "$SCRIPT_DIR/release/$FINAL_NAME.mapping"
    echo "[aerium] archived R8 mapping: release/$FINAL_NAME.mapping"
else
    echo "[aerium] no R8 mapping next to $UNSIGNED_APK - crash reports for this build will stay unsymbolised"
fi

# lib.unstripped/ is where GN's shared_library template keeps the pre-strip
# copy (build/config/android/rules.gni), named the same as the stripped one
# that ends up inside the APK. Compressed because an unstripped libchrome.so
# keeps its full ELF symbol table and is multiple hundred MB uncompressed;
# -9 rather than the checkpoint tar's -3 because this runs once per finished
# build rather than once per stage, so there is time to spend on it.
UNSTRIPPED_LIB=out/Default/lib.unstripped/libchrome.so
if [ -f "$UNSTRIPPED_LIB" ]; then
    zstd -T0 -9 -q -f -o "$SCRIPT_DIR/release/$APK_BASE-$VERSION-$AERIUM_ABI-libchrome.so.zst" "$UNSTRIPPED_LIB"
    echo "[aerium] archived unstripped libchrome.so: release/$APK_BASE-$VERSION-$AERIUM_ABI-libchrome.so.zst"
else
    echo "[aerium] no unstripped libchrome.so found at $UNSTRIPPED_LIB"
fi

if [ "$AERIUM_PACKAGE" = aab ]; then
    SYMBOLS_ZIP="$SCRIPT_DIR/release/$APK_BASE-$VERSION-$AERIUM_ABI-native-debug-symbols.zip"
    SYMBOL_COUNT=$(python3 - "$UNSIGNED_APK" out/Default/lib.unstripped "$SYMBOLS_ZIP" <<'PY'
import os
import re
import sys
import zipfile

bundle, unstripped, out = sys.argv[1:4]
libs = set()
with zipfile.ZipFile(bundle) as archive:
    for name in archive.namelist():
        match = re.match(r'^[^/]+/lib/([^/]+)/([^/]+\.so)$', name)
        if match:
            libs.add((match.group(1), match.group(2)))
count = 0
with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
    for abi, lib in sorted(libs):
        path = os.path.join(unstripped, lib)
        if os.path.isfile(path):
            archive.write(path, abi + '/' + lib)
            count += 1
if count == 0:
    os.remove(out)
print(count)
PY
    ) || SYMBOL_COUNT=0
    if [ "$SYMBOL_COUNT" -gt 0 ] 2>/dev/null; then
        echo "[aerium] native debug symbols for $SYMBOL_COUNT libraries: release/$(basename "$SYMBOLS_ZIP")"
    else
        rm -f "$SYMBOLS_ZIP"
        echo "[aerium] no native debug symbols for the bundle"
    fi
fi

echo "$VERSION" > $SCRIPT_DIR/release/version.txt
touch $SCRIPT_DIR/release/finished.marker
echo "[aerium] build finished: release/$FINAL_NAME"
