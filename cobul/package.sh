#!/bin/sh
# Make a downloadable build of cobul for this machine's system:
#
#   cobul/package.sh [VERSION]      writes dist/cobul-VERSION-SYSTEM.tar.gz
#
# The archive unpacks anywhere and runs from there: the compiler in it is
# started by a small script that tells it where it is.  It holds the
# compiler and runtime, the tools (cobul/*.py), the documentation and
# CardDemo's programs to try it on.  It does not hold what the build
# links to (GMP, Berkeley DB, json-c, libxml2, curses), a C compiler, or
# the Z3 solver: BUILD-INFO.txt in the archive says what to install.
#
# The build is made for the neutral place /opt/cobul, in a build tree of
# its own, so that nothing of this machine's directories is in it.  It is
# made from the files as they are committed: commit first.
set -e

top=$(cd "$(dirname "$0")/.." && pwd)
cd "$top"
version=${1:-$(git describe --tags --always)}
version=${version#v}
# (to try the script itself before committing: COBUL_PACKAGE_DIRTY=1
# COBUL_PACKAGE_REF=\$(git stash create))
if [ -n "$(git status --porcelain)" ] && [ -z "$COBUL_PACKAGE_DIRTY" ]; then
    echo "package.sh: there are changes that are not committed" >&2
    exit 1
fi

case "$(uname -s)" in
Darwin) os=macos ;;
Linux)
    os=linux
    if [ -r /etc/os-release ]; then
        os=linux-$(. /etc/os-release; echo "$ID$VERSION_ID")
    fi ;;
*) os=$(uname -s | tr 'A-Z' 'a-z') ;;
esac
case "$(uname -m)" in
arm64|aarch64) arch=arm64 ;;
x86_64|amd64) arch=x86_64 ;;
*) arch=$(uname -m) ;;
esac
name="cobul-$version-$os-$arch"

work=${COBUL_PACKAGE_WORK:-$top/dist/work}
made_for=/opt/cobul/_inst
rm -rf "$work"
mkdir -p "$work/src" "$work/stage" "$top/dist"

# the committed files, and nothing else
git archive "${COBUL_PACKAGE_REF:-HEAD}" | tar -x -C "$work/src"
# macOS: a program says which system version it needs at least, and that
# would be the one of this machine.  Ask for less.  (Tested only on the
# version it was built on.)
if [ "$os" = macos ]; then
    MACOSX_DEPLOYMENT_TARGET=${MACOSX_DEPLOYMENT_TARGET:-13.0}
    export MACOSX_DEPLOYMENT_TARGET
fi

# The compiler's messages about its own errors name its source files:
# configured by a relative path they do so as ../src/cobc/cobc.c, not
# with this machine's directory.
COBUL_BUILD="$work/build" COBUL_PREFIX="$made_for" \
COBUL_DESTDIR="$work/stage" COBUL_CONFIGURE=../src/configure \
    "$work/src/cobul/build.sh" --no-z3

pkg="$work/$name"
mkdir -p "$pkg"
mv "$work/stage$made_for" "$pkg/_inst"
inst="$pkg/_inst"

# ---- the compiler finds itself: the real programs go to libexec, and
# ---- scripts of the same names say where everything is
real_cflags=$(sh "$inst/bin/cob-config" --cflags)
real_ldflags=$(strings "$inst/bin/cobc" | grep -E '^(-L|-Wl,)' | grep -v -- '-lcob' | head -1 || true)
mkdir -p "$inst/libexec"
mv "$inst/bin/cobc" "$inst/bin/cobcrun" "$inst/libexec/"
if [ "$os" = macos ]; then
    libvar=DYLD_LIBRARY_PATH
    # a compiled program names the library it was linked with: by the
    # run path the linker is given below, not by the place it was made for
    lib=$(basename "$(readlink "$inst/lib/libcob.dylib" || echo libcob.4.dylib)")
    install_name_tool -id "@rpath/libcob.4.dylib" "$inst/lib/$lib"
    codesign -f -s - "$inst/lib/$lib" 2>/dev/null
else
    libvar=LD_LIBRARY_PATH
fi
# the flags as they were made, with the place left open.  (cobc takes
# no value from the environment that begins with a space: the run path
# comes first in COB_LDFLAGS below for that reason.)
cflags=$(printf '%s' "$real_cflags" | sed "s|$made_for|@HERE@|g")
ldflags=$(printf '%s' "$real_ldflags" | sed "s|-Wl,-rpath,$made_for/lib||; s|$made_for|@HERE@|g")
for tool in cobc cobcrun; do
    cat > "$inst/bin/$tool" <<SCRIPT
#!/bin/sh
# cobul: starts $tool from wherever this directory was unpacked.
here=\$(cd "\$(dirname "\$0")/.." && pwd)
case "\$here" in *" "*)
    echo "cobul: the directory it is unpacked in must have no spaces in its name: \$here" >&2
    exit 1 ;;
esac
subst() { printf '%s' "\$1" | sed "s|@HERE@|\$here|g"; }
: "\${COB_CONFIG_DIR:=\$here/share/gnucobol/config}"
: "\${COB_COPY_DIR:=\$here/share/gnucobol/copy}"
: "\${COB_CFLAGS:=\$(subst '$cflags')}"
: "\${COB_LDFLAGS:=-Wl,-rpath,\$here/lib \$(subst '$ldflags')}"
: "\${COB_LIBS:=-L\$here/lib -lcob}"
$libvar="\$here/lib\${$libvar:+:\$$libvar}"
export COB_CONFIG_DIR COB_COPY_DIR COB_CFLAGS COB_LDFLAGS COB_LIBS $libvar
exec "\$here/libexec/$tool" "\$@"
SCRIPT
    chmod 755 "$inst/bin/$tool"
done
# cob-config answers for where it is, too
sed "s|^prefix=.*|prefix=\$(cd \"\$(dirname \"\$0\")/..\" \&\& pwd)|" \
    "$inst/bin/cob-config" > "$inst/bin/cob-config.new"
mv "$inst/bin/cob-config.new" "$inst/bin/cob-config"
chmod 755 "$inst/bin/cob-config"
rm -f "$inst/lib/"*.la

# ---- the tools, the documentation, programs to try it on
mkdir -p "$pkg/cobul/tests/corpus"
cp "$work/src/cobul/"*.py "$work/src/cobul/"*.md "$pkg/cobul/"
cp -R "$work/src/cobul/cics" "$pkg/cobul/cics"
cp -R "$work/src/cobul/tests/corpus/carddemo" "$pkg/cobul/tests/corpus/carddemo"
cp "$work/src/README.md" "$work/src/SPEC.md" "$work/src/COPYING" \
   "$work/src/COPYING.LESSER" "$work/src/AUTHORS" "$work/src/THANKS" "$pkg/"
find "$pkg" -name __pycache__ -prune -exec rm -rf {} +

cc_version=$( (cc --version 2>/dev/null || gcc --version) | head -1)
if [ "$os" = macos ]; then
    needs="  macOS $MACOSX_DEPLOYMENT_TARGET or later, on Apple silicon (tested on $(sw_vers -productVersion))
  xcode-select --install
  brew install gmp berkeley-db json-c python"
    links=$(otool -L "$inst/lib/libcob.dylib" | sed -n '3,$p' | awk '{print "  " $1}')
else
    needs="  $( (. /etc/os-release; echo "$PRETTY_NAME") 2>/dev/null), $arch
  sudo apt-get install gcc libc6-dev libgmp-dev libdb5.3 libjson-c5 libxml2 libncursesw6 python3 python3-pip ca-certificates"
    links=$(ldd "$inst/lib/libcob.so" | awk '{print "  " $1}')
fi
cat > "$pkg/BUILD-INFO.txt" <<INFO
cobul $version, built for $os $arch
commit   $(git rev-parse HEAD)
built    with $cc_version

Unpack it anywhere (no spaces in the path) and run it from there:

  cobul/witgen.py --source PROGRAM.cbl -I COPYBOOKS --out WITNESSES --logs LOGS

README.md says the rest.

What must be on the machine:

$needs

and, once, the Z3 solver (without it witgen.py still works but finds less):

  python3 -m pip install --target _inst/python z3-solver

The runtime library in this build links to:

$links

This is GnuCOBOL 3.2.0 with cobul's changes.  The compiler is under the
GNU General Public License, the runtime library under the GNU Lesser
General Public License (COPYING, COPYING.LESSER).  The source of exactly
this build is commit $(git rev-parse --short HEAD) of
https://github.com/andrasfe/cobul
INFO

# nothing of this machine may be in what is given out: not the build
# tree, not the source tree, not the home directory
leaks=$(grep -r -l -a -F -e "$work" -e "$top" -e "$HOME" "$pkg" || true)
if [ -n "$leaks" ]; then
    echo "package.sh: these files name a directory of this machine:" >&2
    echo "$leaks" >&2
    exit 1
fi

tar -czf "$top/dist/$name.tar.gz" -C "$work" "$name"
echo "made: dist/$name.tar.gz ($(du -h "$top/dist/$name.tar.gz" | cut -f1))"
