#!/usr/bin/env bash
# WSL: build one ABI serially into a new versioned candidate.
# PVZ_NATIVE_RUN_ID can group ABI builds; existing ABI outputs are never replaced.
set -euo pipefail
ABI=${1:-arm64-v8a}
JOBS=${2:-1}
[[ "$ABI" == arm64-v8a || "$ABI" == x86_64 ]] || { echo 'Unsupported ABI' >&2; exit 2; }
[[ "$JOBS" == 1 ]] || { echo 'This workspace requires a single compiler job' >&2; exit 2; }
SRC=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
python3 "$SRC/tools/pvp74_apply_hooks.py" --check
python3 "$SRC/tools/pvp741_apply_hooks.py" --check
python3 "$SRC/tools/pvp744_controls_hooks.py" --check
python3 "$SRC/tools/pvp744_testmode_hooks.py" --check
python3 "$SRC/tools/pvp744_feedback_sources.py" --check
python3 "$SRC/tools/pvp743_network_sources.py" --check
python3 "$SRC/tools/pvp77_ui_hooks.py" --check
python3 -I -B "$SRC/tools/pvp84_update/ui_hooks.py" --check
python3 -I -B "$SRC/tools/pvp84_ui_hooks.py" --check
NDK=${PVZ_ANDROID_NDK:-$HOME/pvz-android/sdk/ndk/25.1.8937393}
DIST=${PVZ_ANDROID_SDL_DIST:-$HOME/pvz-android/build/dists/pvzpvp}
WORK=${PVZ_ANDROID_WORK:-$HOME/pvz-native-android}
RUN=${PVZ_NATIVE_RUN_ID:-$(date +%Y%m%d-%H%M%S)}
[[ "$RUN" =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ ]] || { echo 'Invalid native run id' >&2; exit 2; }
CANDIDATE="$WORK/candidates/$RUN"
ABIROOT="$CANDIDATE/jniLibs/$ABI"
[[ ! -e "$ABIROOT" ]] || { echo "ABI candidate exists: $ABIROOT" >&2; exit 2; }
[[ -f "$NDK/build/cmake/android.toolchain.cmake" ]] || { echo 'Android NDK missing' >&2; exit 2; }
mkdir -p "$CANDIDATE/jniLibs" "$WORK/build-$ABI"
fingerprint() { (cd "$SRC"; find src android extract/data extract/schema extract/assets tools/pvp72_sources build/typed72-integrated-v44/source/src/sim/typed build/typed72-match-v1/match_probe.cpp build/typed72-match-v1/frame_layer.inc build/typed72-match-v1/snapshot_layer.inc tools/pvp741_hooks.json tools/pvp743_network_sources.py tools/pvp743_network_sources.json tools/pvp744_controls_hooks.py tools/pvp744_controls_sources.json tools/pvp744_testmode_hooks.py tools/pvp744_feedback_sources.py tools/pvp744_feedback_sources.json third_party/zlib-1.3.2-compress -type f ! -path '*/__pycache__/*' ! -path 'src/uitools/*' ! -path 'src/cpptests/*' ! -path 'src/tools/*' ! -path 'src/sim/pvp/shim_headless/*' -print0 | sort -z | xargs -0 sha256sum); }
fingerprint > "$CANDIDATE/source-$ABI.before.sha256"
mkdir "$ABIROOT"
cp "$DIST/libs/$ABI/"libSDL2*.so "$ABIROOT/"
cmake -S "$SRC/android" -B "$WORK/build-$ABI" -G Ninja \
  -DCMAKE_TOOLCHAIN_FILE="$NDK/build/cmake/android.toolchain.cmake" \
  -DANDROID_ABI="$ABI" -DANDROID_PLATFORM=android-23 -DANDROID_STL=c++_static \
  -DCMAKE_BUILD_TYPE=Release -DSDL_JNI="$DIST/jni" -DSDL_LIBDIR="$ABIROOT" \
  > "$CANDIDATE/cmake-$ABI.log" 2>&1
cmake --build "$WORK/build-$ABI" --parallel 1 > "$CANDIDATE/ninja-$ABI.log" 2>&1 || {
  rc=$?; tail -n 40 "$CANDIDATE/ninja-$ABI.log" >&2; exit "$rc";
}
fingerprint > "$CANDIDATE/source-$ABI.after.sha256"
cmp "$CANDIDATE/source-$ABI.before.sha256" "$CANDIDATE/source-$ABI.after.sha256"
"$NDK/toolchains/llvm/prebuilt/linux-x86_64/bin/llvm-strip" --strip-unneeded \
  -o "$ABIROOT/libmain.so" "$WORK/build-$ABI/libmain.so"
(cd "$ABIROOT"; sha256sum ./*.so > SHA256SUMS; sha256sum -c SHA256SUMS)
printf '%s\n' "Native candidate: $CANDIDATE" "PVZ_NATIVE_RUN_ID=$RUN"
