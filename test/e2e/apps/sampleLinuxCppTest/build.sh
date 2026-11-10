#!/bin/sh
# Builds sampleLinuxCppTest (cell P3) against the kyart-restored published
# vendor slice. Committed default target: linux-x64. The same portable source
# is host-smoke-verified on a macOS box against the published darwin slice:
#
#   LIBDIR="$PWD/../../vendor/kylinmask/lib/darwin-x64" CXX=clang++ ./build.sh
#
# The mac build is a host-smoke of the code, never the matrix cell itself.
set -eu
cd "$(dirname "$0")"

case "$(uname -s)" in
    Darwin)
        case "$(uname -m)" in
            arm64) plat=darwin-arm64 ;;
            *)     plat=darwin-x64 ;;
        esac
        origin='@loader_path'
        ;;
    *)
        plat=linux-x64
        origin='$ORIGIN'
        ;;
esac

LIBDIR=${LIBDIR:-../../vendor/kylinmask/lib/$plat}
if [ "${LIBDIR+set}" = set ]; then
    RPATH=$LIBDIR
else
    RPATH="$origin/../../vendor/kylinmask/lib/$plat"
fi

CXX=${CXX:-g++}
"$CXX" -std=c++17 -O2 -I ../../vendor/kylinmask/include main.cpp -o sample \
    -L "$LIBDIR" -lkylinmask -Wl,-rpath,"$RPATH"

# macOS host-smoke: the published dylib carries the CI build machine's
# absolute install name; rewrite the client's load command to @rpath so the
# vendor dir (the rpath above) resolves, then re-sign ad hoc.
if [ "$(uname -s)" = Darwin ]; then
    old_id=$(otool -L sample | awk '/libkylinmask\.dylib/ {print $1; exit}')
    [ -n "$old_id" ] && install_name_tool -change "$old_id" @rpath/libkylinmask.dylib sample
    codesign --force --sign - sample
fi
