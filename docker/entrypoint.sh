#!/bin/sh
# Generate a Telegraf configuration with one exec input per switch, then start
# Telegraf.
#
# Switch inventory (one of or both):
#   /etc/ntm/switches/*.txt   files in the NTM input format, mounted or baked in
#   NTM_SWITCHES              the same content in an environment variable, for
#                             example an ECS secret
# Inventory entries are split so that every switch gets its own file and its
# own collector process, whatever the layout of the source files.
#
# Environment:
#   GRAFANA_CLOUD_PROM_URL    remote write URL (required unless NTM_DRY_RUN=1)
#   GRAFANA_CLOUD_PROM_USER   remote write username
#   GRAFANA_CLOUD_API_KEY     remote write password / token
#   NTM_COLLECTOR_ARGS        extra collector options. Default: -v
#                             Example: "-v -burst -pfcwd -bufferstats"
#                             -vv logs every API call and is very chatty
#   NTM_LOG_TO_FILES=1        write collector logs to /var/log/telegraf instead
#                             of to the container log
#   NTM_INTERVAL_SECONDS      polling interval. Default: 20
#   NTM_SWITCH_DIR            inventory directory. Default: /etc/ntm/switches
#   NTM_SSH_KEY               private key for the SSH based options (optional)
#   NTM_DRY_RUN=1             print metrics to stdout instead of remote write
#   NTM_PRINT_CONFIG=1        print the generated config and exit
set -eu

SWITCH_DIR="${NTM_SWITCH_DIR:-/etc/ntm/switches}"
INTERVAL="${NTM_INTERVAL_SECONDS:-20}"
COLLECTOR_ARGS="${NTM_COLLECTOR_ARGS:--v}"
if [ "${NTM_LOG_TO_FILES:-0}" != "1" ]; then
    # Logs go to stderr and Telegraf forwards them to the container log
    COLLECTOR_ARGS="$COLLECTOR_ARGS --log-stderr"
    LOG_STDERR="true"
else
    LOG_STDERR="false"
fi
WORK=/tmp/ntm
SPLIT="$WORK/switches"
CONF="$WORK/telegraf.conf"

case "$INTERVAL" in
    ''|*[!0-9]*) echo "NTM_INTERVAL_SECONDS must be an integer" >&2; exit 1 ;;
esac
if [ "$INTERVAL" -lt 5 ]; then
    echo "NTM_INTERVAL_SECONDS must be at least 5" >&2
    exit 1
fi
TIMEOUT=$((INTERVAL - 1))

rm -rf "$WORK"
mkdir -p "$SPLIT"
chmod 0700 "$WORK" "$SPLIT"

# Split the inventory into one file per switch. The file name is derived from
# the IP address with dots replaced, because the collector builds its log file
# name from the part of the file name before the first dot.
split_inventory() {
    awk -v dir="$SPLIT" '
        /^[[:space:]]*#/ || /^[[:space:]]*$/ { next }
        /^[[:space:]]*\[/ { loc = $0; gsub(/^[[:space:]]+|[[:space:]]+$/, "", loc); next }
        {
            if (loc == "") { print "ignoring entry without location" > "/dev/stderr"; next }
            split($0, f, ",")
            name = f[1]
            gsub(/[^A-Za-z0-9]/, "_", name)
            file = dir "/" name ".txt"
            print loc > file
            print $0 >> file
            close(file)
        }'
}

found=0
for f in "$SWITCH_DIR"/*.txt; do
    [ -e "$f" ] || continue
    split_inventory < "$f"
    found=1
done
if [ -n "${NTM_SWITCHES:-}" ]; then
    printf '%s\n' "$NTM_SWITCHES" | split_inventory
    found=1
fi
if [ "$found" -eq 0 ] || ! ls "$SPLIT"/*.txt >/dev/null 2>&1; then
    echo "No switches found in $SWITCH_DIR/*.txt or NTM_SWITCHES" >&2
    exit 1
fi

# SSH is only used by -burst, -pfcwd and -bufferstats. The collector calls
# plain "ssh -l user host cmd", so the key and host key policy are set here.
if [ -n "${NTM_SSH_KEY:-}" ]; then
    mkdir -p "$HOME/.ssh"
    chmod 0700 "$HOME/.ssh"
    printf '%s\n' "$NTM_SSH_KEY" > "$HOME/.ssh/id_rsa"
    chmod 0600 "$HOME/.ssh/id_rsa"
    cat > "$HOME/.ssh/config" <<SSHCFG
Host *
    BatchMode yes
    StrictHostKeyChecking accept-new
    UserKnownHostsFile $WORK/known_hosts
    ConnectTimeout 5
SSHCFG
fi

{
    cat <<AGENT
[agent]
  interval = "${INTERVAL}s"
  flush_interval = "${INTERVAL}s"
  precision = "1ms"
  omit_hostname = true
  # Without debug, Telegraf cuts the exec input's stderr to the first line
  # (512 bytes at most), which loses most of the collector's log. The collector
  # decides what it logs through NTM_COLLECTOR_ARGS
  debug = ${LOG_STDERR}

AGENT
    for f in "$SPLIT"/*.txt; do
        cat <<EXEC
[[inputs.exec]]
  interval = "${INTERVAL}s"
  timeout = "${TIMEOUT}s"
  commands = ["python3 /usr/local/telegraf/nexus_traffic_monitor_high_frequency.py $f prometheus $COLLECTOR_ARGS"]
  data_format = "prometheus"
  prometheus_metric_version = 2
  log_stderr = ${LOG_STDERR}

EXEC
    done
    if [ "${NTM_DRY_RUN:-0}" = "1" ]; then
        cat <<OUT
[[outputs.file]]
  files = ["stdout"]
  data_format = "prometheus"
OUT
    else
        : "${GRAFANA_CLOUD_PROM_URL:?GRAFANA_CLOUD_PROM_URL is required}"
        cat <<OUT
[[outputs.http]]
  url = "\${GRAFANA_CLOUD_PROM_URL}"
  data_format = "prometheusremotewrite"
  username = "\${GRAFANA_CLOUD_PROM_USER}"
  password = "\${GRAFANA_CLOUD_API_KEY}"
  [outputs.http.headers]
    Content-Type = "application/x-protobuf"
    Content-Encoding = "snappy"
    X-Prometheus-Remote-Write-Version = "0.1.0"
OUT
    fi
} > "$CONF"

if [ "${NTM_PRINT_CONFIG:-0}" = "1" ]; then
    cat "$CONF"
    exit 0
fi

exec telegraf --config "$CONF"
