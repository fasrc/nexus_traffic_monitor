# NTM collector + Telegraf. Telegraf runs the collector once per switch every
# NTM_INTERVAL_SECONDS and remote-writes the metrics to a Prometheus-compatible
# endpoint such as Grafana Cloud.
# 1.38 or newer is required for log_stderr in inputs.exec
ARG TELEGRAF_VERSION=1.38
FROM telegraf:${TELEGRAF_VERSION}-alpine

USER root
# openssh-client is needed for -burst, -pfcwd and -bufferstats
RUN apk add --no-cache python3 py3-requests openssh-client \
 && mkdir -p /usr/local/telegraf /var/log/telegraf /etc/ntm/switches \
 && chown telegraf /var/log/telegraf

COPY telegraf/nexus_traffic_monitor_high_frequency.py /usr/local/telegraf/
COPY docker/entrypoint.sh /usr/local/bin/ntm-entrypoint.sh
RUN chmod 0755 /usr/local/bin/ntm-entrypoint.sh

USER telegraf
ENV HOME=/home/telegraf
ENTRYPOINT ["/usr/local/bin/ntm-entrypoint.sh"]
