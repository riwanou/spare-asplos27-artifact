FROM ubuntu:18.04

RUN apt-get update && apt-get install -y \
    build-essential \
    libncurses-dev \
    flex bison bc \
    libssl-dev \
    libelf-dev \
    libnuma-dev \
    openssl \
    libncurses5-dev \
    pandoc \
    libevent-dev \
    libreadline-dev \
    bc

WORKDIR /kernel
