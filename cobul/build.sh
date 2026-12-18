#!/bin/sh
# Build the cobul fork into ./_inst (compiler: _inst/bin/cobc).
#
#   cobul/build.sh            configure if needed, then build and install
#   cobul/build.sh --clean    remove the build and install trees first
#   cobul/build.sh --no-z3    do not fetch the Z3 solver (see the end)
#
# For cobul/package.sh, which makes the downloadable builds, three
# variables change where things go: COBUL_BUILD (the build tree),
# COBUL_PREFIX (the place the compiler is made for) and COBUL_DESTDIR (a
# directory to install under instead of installing at that place); and
# COBUL_CONFIGURE names the configure script as seen from the build tree
# (../src/configure), so that the compiler's messages about its own
# errors name its source files without this machine's directories.
#
# The source tree carries GnuCOBOL's generated files (configure,
# Makefile.in, the parser, man pages), so no autotools, bison or help2man
# are needed.  A git checkout does not keep file times, so the generated
# files are touched first: otherwise make would try to regenerate them.
#
# Dependencies (Homebrew names): gmp berkeley-db json-c; libxml2 and
# ncurses come with macOS.  On Linux, install the -dev packages and the
# script picks them up from the default paths.
set -e

top=$(cd "$(dirname "$0")/.." && pwd)
build="${COBUL_BUILD:-$top/build}"
prefix="${COBUL_PREFIX:-$top/_inst}"
destdir="${COBUL_DESTDIR:-}"
jobs=$( (sysctl -n hw.ncpu || nproc) 2>/dev/null || echo 4)

z3=yes
for arg in "$@"; do
    case "$arg" in
    --clean) rm -rf "$build" "$destdir$prefix" ;;
    --no-z3) z3=no ;;
    *) echo "usage: cobul/build.sh [--clean] [--no-z3]" >&2; exit 2 ;;
    esac
done

# Generated files must look newer than what they are generated from.
cd "$top"
if [ ! -f "$build/Makefile" ]; then
    touch aclocal.m4
    touch configure
    touch config.h.in
    find . -name Makefile.in -not -path './build/*' -not -path './_inst/*' \
        -exec touch {} +
    touch cobc/parser.c cobc/parser.h cobc/scanner.c cobc/pplex.c \
          cobc/ppparse.c cobc/ppparse.h 2>/dev/null || true
fi
# The man pages depend on the compiler sources and need help2man.
touch cobc/cobc.1 bin/cobcrun.1 bin/cob-config.1 2>/dev/null || true

if [ ! -f "$build/Makefile" ]; then
    mkdir -p "$build"
    cd "$build"
    cppflags=""
    ldflags=""
    json_cflags=""
    json_libs=""
    if command -v brew >/dev/null 2>&1; then
        for pkg in berkeley-db gmp; do
            p=$(brew --prefix "$pkg" 2>/dev/null) || continue
            cppflags="$cppflags -I$p/include"
            ldflags="$ldflags -L$p/lib"
        done
        p=$(brew --prefix json-c 2>/dev/null) && {
            json_cflags="-I$p/include/json-c -I$p/include"
            json_libs="-L$p/lib -ljson-c"
        }
    fi
    # Linux: json-c's headers are in a directory of their own, which
    # configure finds only with pkg-config.  Name it, so that pkg-config
    # is not needed.
    if [ -z "$json_cflags" ]; then
        for d in /usr/include/json-c /usr/local/include/json-c; do
            if [ -f "$d/json.h" ]; then
                json_cflags="-I$d"
                json_libs="-ljson-c"
                break
            fi
        done
    fi
    # Linux: a compiled program finds libcob through the path the linker
    # writes into it.  (On macOS the library's own name is its path.)
    # Without this, a stock GnuCOBOL on the machine would be loaded instead.
    [ "$(uname)" = Darwin ] || ldflags="$ldflags -Wl,-rpath,$prefix/lib"
    # Linux: the curses headers declare the wide-character functions,
    # and those are in libncursesw only.
    curses=ncurses
    [ -d /usr/include/ncursesw ] && curses=ncursesw
    CPPFLAGS="$cppflags" LDFLAGS="$ldflags" CFLAGS="-O2 -pipe" \
    JSON_C_CFLAGS="$json_cflags" JSON_C_LIBS="$json_libs" \
    "${COBUL_CONFIGURE:-$top/configure}" --prefix="$prefix" --with-db \
        --with-json=json-c \
        --with-xml2 --with-curses=$curses --disable-nls > configure.log 2>&1 \
        || { tail -30 configure.log; exit 1; }
fi

cd "$build"
# Only the parts that make up the compiler and runtime; the manual and
# the GnuCOBOL test suite are left alone.
for d in lib libcob bin cobc config copy; do
    make -C "$d" -j"$jobs" > "make_$d.log" 2>&1 \
        || { tail -40 "make_$d.log"; echo "build failed in $d"; exit 1; }
    make -C "$d" install DESTDIR="$destdir" > "install_$d.log" 2>&1 \
        || { tail -40 "install_$d.log"; echo "install failed in $d"; exit 1; }
done
make install-includeHEADERS DESTDIR="$destdir" > install_top.log 2>&1 \
    || { tail -20 install_top.log; exit 1; }

if [ -n "$destdir" ]; then
    # installed under another directory than it was made for: it cannot
    # be run from there as it is (cobul/package.sh sees to that)
    echo "installed under: $destdir$prefix"
    exit 0
fi

echo "built: $prefix/bin/cobc"
"$prefix/bin/cobc" --version | head -1

# Z3, for witgen.py: with it the inputs for a branch are worked out from
# the code (solve.py); without it they are only searched for.  It is a
# Python module from PyPI, put into _inst/python and nowhere else.
if [ "$z3" = yes ] && ! PYTHONPATH="$prefix/python" python3 -c 'import z3' \
        > /dev/null 2>&1; then
    if python3 -m pip install --quiet --target "$prefix/python" z3-solver \
            > "$build/install_z3.log" 2>&1; then
        echo "installed: $prefix/python/z3"
    else
        echo "Z3 could not be installed (see $build/install_z3.log);" \
             "witgen.py works without it, but finds less"
    fi
fi
