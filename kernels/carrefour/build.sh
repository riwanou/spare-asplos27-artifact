#!/bin/bash
# In the Ubuntu 14.04 container: the kernel, every microbench/*.c, and the
# initramfs, which only holds busybox and init. All in build/.
set -eu
cd "$(dirname "$0")"
mkdir -p build/initramfs/{bin,dev,proc,sys,work}

if [ ! -f build/.config ]; then
    # their benchmark config, plus the shared directory of the VM
    cp linux/config-bench build/.config
    linux/scripts/config --file build/.config -e NET_9P -e NET_9P_VIRTIO -e 9P_FS
    yes "" | make -C linux O="$PWD/build" oldconfig > /dev/null
fi
make -C linux O="$PWD/build" -j"$(nproc)" bzImage

for src in ../../microbench/*.c; do
    gcc -std=gnu99 -O0 -static "$src" -o "build/$(basename "$src" .c)" -lnuma -pthread
done

cp /bin/busybox build/initramfs/bin/
install -m 755 init build/initramfs/init
(cd build/initramfs && find . | cpio -o -H newc) | gzip > build/initramfs.gz
