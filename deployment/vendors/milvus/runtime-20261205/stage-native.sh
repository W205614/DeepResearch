#!/usr/bin/env bash
set -euo pipefail

system=/usr/lib/x86_64-linux-gnu
export LD_LIBRARY_PATH="/incoming-gcc:${LD_LIBRARY_PATH:-}"
unset LD_PRELOAD
for library in libgcc_s.so.1 libstdc++.so.6 libgomp.so.1 libatomic.so.1; do
    old=$(readlink -f "$system/$library")
    case "$old" in "$system"/*) ;; *) exit 1;; esac
    test -f "$old"
    rm -f "$system/$library" "$old"
    install -m 0755 "/incoming-gcc/$library" "$system/$library"
done

# Preserve the reviewed Go parser, patched librdkafka C library, and the OpenSSL
# provider aliases. Replace the C++ closure as a set, including its aliases.
mv /milvus/lib /previous-milvus-libs
mkdir /milvus/lib
find /incoming-native -maxdepth 1 \( -type f -o -type l \) -name '*.so*' \
    -exec cp -a -t /milvus/lib/ '{}' +
cp -a /previous-milvus-libs/libmilvus-planparser.so /milvus/lib/
cp -a /previous-milvus-libs/ossl-modules /milvus/lib/
rm -f /milvus/lib/librdkafka.so /milvus/lib/librdkafka.so.1
cp -a /previous-milvus-libs/librdkafka.so /previous-milvus-libs/librdkafka.so.1 /milvus/lib/
find /milvus/lib -maxdepth 1 \( -name 'libssl.so*' -o -name 'libcrypto.so*' \
    -o -name 'libatomic.so*' -o -name 'libzstd.so*' \) -delete
for library in libssl libcrypto; do
    ln -s "$system/$library.so.3" "/milvus/lib/$library.so.3"
    ln -s "$library.so.3" "/milvus/lib/$library.so"
done
ln -s "$system/libatomic.so.1" /milvus/lib/libatomic.so.1
ln -s "$system/libzstd.so.1" /milvus/lib/libzstd.so.1
rm -rf /incoming-native /incoming-gcc /previous-milvus-libs
ldconfig

export LD_LIBRARY_PATH=/opt/milvus-krb5/lib:/milvus/lib:/usr/lib
export LD_PRELOAD=/milvus/lib/libjemalloc.so
for library in libmilvus_core.so libmilvus-storage.so libknowhere.so librocksdb.so.6; do
    test -f "/milvus/lib/$library"
done
ldd -r /milvus/bin/milvus > /usr/share/deepresearch/milvus-native-loader.txt
ldd -r /milvus/lib/librocksdb.so.6 > /usr/share/deepresearch/milvus-rocksdb-loader.txt
if grep -E 'not found|undefined symbol' /usr/share/deepresearch/{milvus-native-loader,milvus-rocksdb-loader}.txt; then
    exit 1
fi
grep -F 'libzstd.so.1 =>' /usr/share/deepresearch/milvus-rocksdb-loader.txt
test "$(readlink -f /milvus/lib/libzstd.so.1)" = "$system/libzstd.so.1.6.0"
find /milvus/lib -maxdepth 1 -type f -name '*.so*' -print0 | sort -z \
    | xargs -0 sha256sum > /usr/share/deepresearch/milvus-native-payload.sha256
sha256sum "$system"/{libgcc_s.so.1,libstdc++.so.6,libgomp.so.1,libatomic.so.1} \
    > /usr/share/deepresearch/milvus-gcc-payload.sha256
