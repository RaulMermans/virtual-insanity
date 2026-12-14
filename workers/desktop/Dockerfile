FROM debian:bookworm-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        xvfb \
        openbox \
        xdotool \
        scrot \
        python3 \
        python3-tk \
        mousepad \
        galculator \
        fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 1000 --shell /usr/sbin/nologin viworker

COPY apps /opt/vi
COPY entrypoint.sh /opt/vi/entrypoint.sh
RUN chmod 0755 /opt/vi/entrypoint.sh /opt/vi/*.py \
    && chown -R viworker:viworker /opt/vi

USER 1000:1000
WORKDIR /home/viworker
ENV DISPLAY=:99 HOME=/home/viworker
ENTRYPOINT ["/opt/vi/entrypoint.sh"]
