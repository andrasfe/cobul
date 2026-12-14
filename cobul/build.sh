#!/bin/sh
# Build the cobul fork into ./_inst (compiler: _inst/bin/cobc).
#
#   cobul/build.sh            configure if needed, then build and install
#   cobul/build.sh --clean    remove the build and install trees first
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
build="$top/build"
prefix="$top/_inst"
jobs=$( (sysctl -n hw.ncpu || nproc) 2>/dev/null || echo 4)

if [ "$1" = "--clean" ]; then
    rm -rf "$build" "$prefix"
fi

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
    CPPFLAGS="$cppflags" LDFLAGS="$ldflags" CFLAGS="-O2 -pipe" \
    JSON_C_CFLAGS="$json_cflags" JSON_C_LIBS="$json_libs" \
    "$top/configure" --prefix="$prefix" --with-db --with-json=json-c \
        --with-xml2 --with-curses=ncurses --disable-nls > configure.log 2>&1 \
        || { tail -30 configure.log; exit 1; }
fi

cd "$build"
# Only the parts that make up the compiler and runtime; the manual and
# the GnuCOBOL test suite are left alone.
for d in lib libcob bin cobc config copy; do
    make -C "$d" -j"$jobs" > "make_$d.log" 2>&1 \
        || { tail -40 "make_$d.log"; echo "build failed in $d"; exit 1; }
    make -C "$d" install > "install_$d.log" 2>&1 \
        || { tail -40 "install_$d.log"; echo "install failed in $d"; exit 1; }
done
make install-includeHEADERS > install_top.log 2>&1 \
    || { tail -20 install_top.log; exit 1; }

echo "built: $prefix/bin/cobc"
"$prefix/bin/cobc" --version | head -1
