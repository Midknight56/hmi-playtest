#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# Boot the judge's raw quick start disk in a temporary snapshot, with no window.
set -eu
IMG=${1:?usage: run-qemu.sh <quick start output folder> [extra qemu args]}; shift
exec "${QEMU:-qemu-system-x86_64}" -smp 2 -m 2G -enable-kvm -cpu host -snapshot \
  -drive "file=$IMG/disk-qemu,if=ide,format=raw" \
  -netdev user,id=net0,hostfwd=tcp:127.0.0.1:2222-:22,hostfwd=tcp:127.0.0.1:8000-:8000 \
  -device virtio-net-pci,netdev=net0 -kernel "$IMG/ifs.bin" \
  -serial mon:stdio -vga none -device virtio-vga -display none \
  -object rng-random,filename=/dev/urandom,id=rng0 -device virtio-rng-pci,rng=rng0 "$@"
