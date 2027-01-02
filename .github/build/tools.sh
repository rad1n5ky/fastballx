#!/usr/bin/env bash
# The build tools that GitHub's Windows machines don't have, where docs/building.md looks for them: tools.sh winlibs ninja
set -euo pipefail
cd "$(dirname "$0")/../.."
mkdir -p work toolchain

get() {   # file, address, SHA-256
    curl -sSfL --retry 4 --retry-delay 5 --retry-all-errors -o "work/$1" "$2"
    echo "$3  work/$1" | sha256sum -c -
}

for tool in "$@"; do
    case "$tool" in
        winlibs)   # GCC 15.2.0 r7, as AnyPS5's own build takes it
            get winlibs.zip https://github.com/brechtsanders/winlibs_mingw/releases/download/15.2.0posix-14.0.0-ucrt-r7/winlibs-x86_64-posix-seh-gcc-15.2.0-mingw-w64ucrt-14.0.0-r7.zip \
                cb2fbad6162540cdf5e1facdce08d4dac359e8cf64f7f696a99274291763b815
            7z x work/winlibs.zip -otoolchain > /dev/null
            rm work/winlibs.zip
            toolchain/mingw64/bin/g++.exe --version | head -n 1
            ;;
        ninja)
            get ninja.zip https://github.com/ninja-build/ninja/releases/download/v1.13.2/ninja-win.zip \
                07fc8261b42b20e71d1720b39068c2e14ffcee6396b76fb7a795fb460b78dc65
            7z x work/ninja.zip -otoolchain/ninja > /dev/null
            toolchain/ninja/ninja.exe --version
            ;;
        *) echo "tools.sh: winlibs or ninja, not $tool" >&2; exit 1 ;;
    esac
done
