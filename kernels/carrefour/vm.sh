#!/bin/bash
# On the host: boot Carrefour's kernel in a VM and run a command in it, from
# the root of this repository, which the VM shares. Without a command: a shell.
#   vm.sh bench_pgtable madvise 4
# The VM has the NUMA nodes of the host, each vcpu pinned to one cpu
# (NODES=n: emulated nodes, on a machine that has fewer).
set -euo pipefail
cd "$(dirname "$0")/build"
echo "$*" > cmd

sys=/sys/devices/system/node
nodes=${NODES:-$(ls -d $sys/node[0-9]* | wc -l)}
cpus=$(($(nproc --all) / nodes))
mem=${MEM:-$((5 * nodes + 8))} # GB per node, Carrefour never frees the replicas

numa=()
pin=() # vcpu -> cpu
for ((n = 0; n < nodes; n++)); do
    if [ -z "${NODES:-}" ]; then
        bind=",host-nodes=$n,policy=bind"
        pin+=($(ls -d $sys/node$n/cpu[0-9]* | sed 's/.*cpu//' | sort -n))
    else
        bind=""
        pin+=($(seq $((n * cpus)) $((n * cpus + cpus - 1))))
    fi
    numa+=(-object "memory-backend-ram,id=mem$n,size=${mem}G$bind"
        -numa "node,nodeid=$n,memdev=mem$n,cpus=$((n * cpus))-$((n * cpus + cpus - 1))")
done

# in the background, until exec turns this shell into qemu
vcpus() { grep -H '^CPU [0-9]*/KVM$' /proc/$$/task/*/comm 2>/dev/null || true; }
{
    until [ "$(vcpus | wc -l)" = ${#pin[@]} ]; do kill -0 $$; sleep 0.05; done
    vcpus | sed 's#.*/task/\([0-9]*\)/comm:CPU \([0-9]*\)/KVM#\1 \2#' |
        while read -r tid vcpu; do taskset -pc "${pin[$vcpu]}" "$tid"; done > /dev/null
} &

[ -n "$*" ] && exec < /dev/null
exec qemu-system-x86_64 -enable-kvm -cpu host,-kvm-asyncpf \
    -name carrefour,debug-threads=on \
    -smp $((nodes * cpus)),sockets=$nodes,cores=$cpus,threads=1 \
    -m $((nodes * mem))G "${numa[@]}" \
    -kernel arch/x86/boot/bzImage -initrd initramfs.gz \
    -append "console=ttyS0 quiet panic=-1" -nographic -no-reboot -nic none \
    -virtfs "local,path=$(realpath ../../..),mount_tag=repo,security_model=none"
