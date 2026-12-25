# Medievia IV MUD server
#
# Build:  docker build -t medievia .
# Run:    docker run -d -p 4000:4000 --name medievia medievia
# Play:   telnet <host> 4000
#
# The game tree must live at /home/medievia (the server is started from
# src/ because all data paths are relative to it: ../lib, ../save, ...).

FROM debian:bookworm-slim

RUN apt-get update && \
    apt-get install -y --no-install-recommends \
        gcc make libc6-dev libcrypt-dev && \
    rm -rf /var/lib/apt/lists/*

WORKDIR /home/medievia
COPY . /home/medievia/

# Old K&R sources: keep gnu89 semantics, common symbols and no strict
# aliasing so the code builds with a modern gcc.
RUN make -C /home/medievia/src medievia \
        O_FLAGS="-O2 -std=gnu89 -fcommon -fno-strict-aliasing -w" && \
    find /home/medievia/src -maxdepth 1 -name '*.o' -delete && \
    mkdir -p /home/medievia/save/{a,b,c,d,e,f,g,h,i,j,k,l,m,n,o,p,q,r,s,t,u,v,w,x,y,z} && \
    useradd --system --home-dir /home/medievia medievia && \
    chown -R medievia:medievia /home/medievia

USER medievia
WORKDIR /home/medievia/src

ENV PORT=4000
# The listener binds to loopback by default; a published port needs the
# container's bridge address instead.
ENV MEDIEVIA_BIND=0.0.0.0
EXPOSE 4000

CMD ["sh", "-c", "exec ./medievia_online \"$PORT\""]
