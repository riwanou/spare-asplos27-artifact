#!/bin/bash
set -e

export DEBIAN_FRONTEND=noninteractive

echo "Installing dependencies"
apt-get update
DEBIAN_FRONTEND=noninteractive apt-get install -y \
  git curl build-essential pcm libomp-dev libnuma-dev numactl time sysstat \
  cmake flex bison bc libncurses-dev libelf-dev libssl-dev kexec-tools \
  tmux libgflags-dev libzstd-dev psmisc rsync sudo linux-perf autoconf \
  libtool clang llvm lld qemu-system-x86 wget gnupg dwarves
command -v docker || apt-get install -y docker.io

echo "Installing tools"
# uv (python)
curl -LsSf https://astral.sh/uv/install.sh | sh
# rust
curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh -s -- -y
. "$HOME/.cargo/env"
cargo install just

echo "✅ Finished setting up dependencies and tools."
