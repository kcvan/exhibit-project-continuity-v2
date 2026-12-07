# Grade C2 — Isolated Container Cold-Receiver Image (honestly UNRESOLVED unless executed under Docker/OCI)
# Contains ONLY Python 3, Git >= 2.38 (sha256 bundle support), and Rust compiler — ZERO producer mounts, ZERO network during replay.
FROM rust:1.96.1-slim-bookworm

RUN apt-get update \
    && apt-get install -y --no-install-recommends git python3 ca-certificates \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /receiver_app
COPY continuity /receiver_app/continuity

ENV PYTHONDONTWRITEBYTECODE=1
ENV HOME=/nonexistent
ENV CARGO_NET_OFFLINE=true
ENV NO_PROXY=*

ENTRYPOINT ["python3", "-B", "-m", "continuity.cli"]
