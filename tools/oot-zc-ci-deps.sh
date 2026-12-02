#!/bin/sh
# ROM-free CI only. Build the archive Debian does not ship, from the
# authenticated Debian source version matching the installed ARMHF headers.
set -eu
: "${RGDS_DEPS:?Private dependency output prefix}"
: "${OUT:?Private CI output}"
mkdir -p "$RGDS_DEPS/include" "$RGDS_DEPS/lib" "$OUT/reports"
cp -a /usr/include/libdrm /usr/include/xf86drm.h /usr/include/xf86drmMode.h /usr/include/alsa "$RGDS_DEPS/include/"
cp -a /usr/lib/arm-linux-gnueabihf/libdrm.a "$RGDS_DEPS/lib/"
version=$(dpkg-query -W -f='${source:Version}' libasound2-dev:armhf)
test -n "$version"
printf 'alsa_source_version=%s\n' "$version" > "$OUT/reports/armhf-deps.txt"
if [ -s /usr/lib/arm-linux-gnueabihf/libasound.a ]; then
    cp -a /usr/lib/arm-linux-gnueabihf/libasound.a "$RGDS_DEPS/lib/"
    echo 'alsa_archive=distribution' >> "$OUT/reports/armhf-deps.txt"
else
    work=$(mktemp -d "${RUNNER_TEMP:-/tmp}/oot-zc-alsa.XXXXXX")
    trap 'rm -rf "$work"' EXIT
    (
        cd "$work"
        apt-get source --only-source "alsa-lib=$version"
        set -- alsa-lib-*/configure.ac
        [ "$#" -eq 1 ] && [ -f "$1" ]
        cd "$(dirname "$1")"
        if [ ! -x configure ]; then autoreconf -fi; fi
        CC=arm-linux-gnueabihf-gcc AR=arm-linux-gnueabihf-ar \
          RANLIB=arm-linux-gnueabihf-ranlib \
          ./configure --build="$(dpkg-architecture -qDEB_BUILD_GNU_TYPE)" \
            --host=arm-linux-gnueabihf --prefix=/usr \
            --enable-static --disable-shared --without-versioned --disable-python \
            --with-configdir=/usr/share/alsa \
            --with-plugindir=/usr/lib/arm-linux-gnueabihf/alsa-lib
        make -C include -j2
        make -C src -j"$(nproc)"
        test -s src/.libs/libasound.a
        cp src/.libs/libasound.a "$RGDS_DEPS/lib/"
    ) > "$OUT/reports/alsa-static-build.log" 2>&1 || {
        tail -n 100 "$OUT/reports/alsa-static-build.log" >&2
        exit 1
    }
    echo 'alsa_archive=source-cross-build' >> "$OUT/reports/armhf-deps.txt"
fi
# Check both archives, including every ELF member. An amd64 .a or a
# shared-library linker script is not a valid substitute.
for lib in libasound.a libdrm.a; do
    path="$RGDS_DEPS/lib/$lib"
    test -s "$path"
    arm-linux-gnueabihf-ar t "$path" > "$OUT/reports/$lib.members.txt"
    test -s "$OUT/reports/$lib.members.txt"
    arm-linux-gnueabihf-readelf -h "$path" > "$OUT/reports/$lib.elf.txt"
    awk '/Machine:/{n++; if ($NF!="ARM") bad=1} END{exit (!n||bad)}' "$OUT/reports/$lib.elf.txt"
    sha256sum "$path" >> "$OUT/reports/armhf-deps.txt"
done
cat "$OUT/reports/armhf-deps.txt"
