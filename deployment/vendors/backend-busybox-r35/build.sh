#!/bin/sh
set -eu
export SOURCE_DATE_EPOCH=1796118844 TZ=UTC LC_ALL=C
cd /recipe
mkdir -p /work/source /work/build /out/metadata /out/corresponding-source
# Alpine r35 includes the latest upstream wget and ash fixes. Verify all patches against that revision.
cp r35/*.patch alpine-patches/
cp r35/patch-order.txt patch-order.txt
verify_upstream() {
    expected=$(awk -v name="$2" 'length($1) == 128 && $NF == name { print $1 }' r35/APKBUILD)
    printf '%s  %s\n' "$expected" "$1" | sha512sum -c -
}
verify_upstream busybox-1.37.0.tar.bz2 busybox-1.37.0.tar.bz2
verify_upstream busybox.config busyboxconfig
verify_upstream r35/httpd.confd httpd.confd
verify_upstream r35/httpd.initd httpd.initd
tar -xjf busybox-1.37.0.tar.bz2 -C /work/source --strip-components=1
while read -r name; do
    verify_upstream "alpine-patches/$name" "$name"
    patch -d /work/source -p1 < "alpine-patches/$name"
done < patch-order.txt
patch -d /work/source --fuzz=0 -p1 < wget-http-request-boundary.patch
cp busybox.config /work/build/.config
make -C /work/source O=/work/build silentoldconfig
flags=$(pkg-config --cflags --static libutmps)
make -j4 -C /work/source O=/work/build CONFIG_EXTRA_CFLAGS="$flags" CONFIG_EXTRA_LDLIBS='-Wl,-Bstatic -lutmps -lskarnet -Wl,-Bdynamic'
install -m755 /work/build/busybox /out/busybox
grep -Fx '# CONFIG_HTTPD is not set' /work/build/.config
/out/busybox --list > /out/metadata/applets.txt
readelf -d /out/busybox > /out/metadata/elf-dynamic.txt
apk info -v | sort > /out/metadata/build-packages.txt
cp /work/build/.config /out/metadata/busybox.config
cp -R r35 alpine-patches /out/corresponding-source/
cp busybox-1.37.0.tar.bz2 skalibs-2.15.0.0.tar.gz utmps-0.1.3.3.tar.gz \
    busybox.config patch-order.txt wget-http-request-boundary.patch utmps-APKBUILD skalibs-APKBUILD /out/corresponding-source/
