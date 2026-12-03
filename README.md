# Nexus Traffic Monitoring (NTM)
Monitor Cisco Nexus 9000 Switches

# Use Cases
Originally developed for RoCEv2 traffic monitoring on Cisco Nexus 9000 Switches.

Switch health
<img width="1710" alt="image" src="https://github.com/user-attachments/assets/3896e2ee-861e-4f6d-b222-66a3c2637371">

Interface inventory
<img width="1711" alt="image" src="https://github.com/user-attachments/assets/0428466a-02e4-4998-bec8-34a248c08b15">

Interface states, modes, peer types, etc. in the entire install base including many fabrics and DCs.
<img width="1709" alt="image" src="https://github.com/user-attachments/assets/be047536-2b55-4b0d-9f03-f2e48d45fcce">

Switches acorss many fabrics and DCs.
<img width="1705" alt="image" src="https://github.com/user-attachments/assets/b8ac5e63-3c4d-4ed5-8bd4-efb07d5ecfe1">

Interfaces acorss many fabrics and DCs.
<img width="1705" alt="image" src="https://github.com/user-attachments/assets/61d2a86a-83c1-4bc3-8b7a-ba61f30a224c">

Top utilized switch interfaces for % and absolute (Gbps). These are the hot spots to drill-down.
<img width="1703" alt="image" src="https://github.com/user-attachments/assets/641f83b9-7619-4422-a286-d6033a9cbfc0">

Errors like CRC, Stomped CRC
<img width="1708" alt="image" src="https://github.com/user-attachments/assets/ca6dd4bd-90b7-4601-9a66-02d24278e051">

Drops and Random Drops from switch interface queues
<img width="1708" alt="image" src="https://github.com/user-attachments/assets/26b2a54f-77da-4f33-99a6-846fc971a9e2">

Pause frame monitoring to detect congestion in lossless Ethernet networks used for RoCEv2 traffic
<img width="1706" alt="image" src="https://github.com/user-attachments/assets/d8e833aa-bb69-46a6-aa37-a2552cdaf075">

ECN counters used by TCP as well as RoCEv2 Congestion Management (RCM)
<img width="1707" alt="image" src="https://github.com/user-attachments/assets/ddadeca3-bfd5-44fb-956b-17d2c9a7c4e2">

Time-series views to detect the exact timne of spikes and dips
<img width="1708" alt="image" src="https://github.com/user-attachments/assets/b24b989e-8c3b-49b1-9a7e-ae4c70897d53">
<img width="1709" alt="image" src="https://github.com/user-attachments/assets/080b4bef-ac33-46b4-a8b9-a5845ff89466">
<img width="1710" alt="image" src="https://github.com/user-attachments/assets/8bb8610a-d291-4ffb-b740-866f23fd8967">

Switch buffer peak usage
<img width="1716" alt="image" src="https://github.com/user-attachments/assets/c1860315-21a6-422e-b1d0-602f4d454998">

Detailed interface absolute and % utilization at 20-second and (optional) 1-second granularity
<img width="1711" alt="image" src="https://github.com/user-attachments/assets/c00134d7-b8f8-4ff0-8373-18ac5d52efb1">

Detailed packet-size distribution, drops, and errors
<img width="1707" alt="image" src="https://github.com/user-attachments/assets/6735fe69-2cd7-4d17-9f28-2186e3fb43ab">

Queue depth monitoring
<img width="1711" alt="image" src="https://github.com/user-attachments/assets/6bcda045-de49-4df3-ba8f-ce2d4e1320cf">

Burst detection
<img width="1708" alt="image" src="https://github.com/user-attachments/assets/4b139166-1ddc-41fc-ae0e-be55881e8ec5">

Pause frames compared againts traffic in the reverse directions - Used for lossless Ethernet while transporting RoCEv2 traffic
<img width="1714" alt="image" src="https://github.com/user-attachments/assets/2623f91c-bb66-47a2-9eef-b9208d9fc1f4">

## Architecture
The NTM collector (nexus_traffic_monitor_*.py) pulls stats from Cisco Nexus 9000 switches using NX-API (HTTP) and SSH. The stats are normalized and correlated before writing to a time-series database, either InfluxDB (line protocol) or Prometheus (text exposition format, remote-written to Grafana Cloud or any Prometheus-compatible backend). Finally, Grafana provides the visualization and use-cases.

- **Data source**: [Cisco Nexus 9000 Switches)]([https://developer.cisco.com/docs/mds-9000-nx-api-reference/](https://github.com/paregupt/nexus_traffic_monitor/blob/main/telegraf/nexus_traffic_monitor_high_frequency.py)), read-only account is enough
- **Data storage**: [InfluxDB](https://github.com/influxdata/influxdb) or a Prometheus-compatible backend such as Grafana Cloud Metrics
- **Visualization**: [Grafana](https://github.com/grafana/grafana)

## Installation
- Tested OS: Ubuntu 22.04. Should work on other OS also.
- Python version: Version 3 only.
- Tested Nexus Switches: Nexus 9332D-GX2B and 9364D-GX2A running 10.(4).x and 10.(5).x have worked awesomely well for 18+ months. Added support for Nexus 9364E-SG2 switches as well. Other models that have been working well for months: Nexus 93108TC-FX3, 9364C-H1, and 93600CD-GX.

Start with a Ubuntu machine with 8 GB memory, 4 or 8 CPUs, 100 GB disk. Add more if planning to monitor many switches or you can add the resources later after starting fresh. My Ubuntu VM has 32 GB memory (usage remains under 16 GB), 16 CPUs, 1 TB disk monitoring 20 switches with 1800 interfaces. Monitoring and RnD for six months increased disk usage by 400 GB. I recommend SSD for faster write and read performance, especially for 1-second granular data and faster loading of the Grafana panels over longer duration.

## Telegraf
Used version: 1.29.5. But any other telegraf version should work.

### Install Telegraf
```
wget https://dl.influxdata.com/telegraf/releases/telegraf_1.29.5-1_amd64.deb 
sudo dpkg -i telegraf_1.29.5-1_amd64.deb
```

### Setup Telegraf
Telegraf by default runs as a service by the telegraf user. But I prefer running telegraf under a different user with access to sudo commands. So edit /lib/systemd/system/telegraf.service and change User=telegraf to something else, for example User=paresh.

To allow running sudo command by the user, paresh, without asking for password, I add a new file, name 91-paresh at /etc/sudoers.d/ with the following line:
```
ciscouser ALL=(ALL) NOPASSWD:ALL
```
Change this content to allow only specific sudo commands.

Change ownership of /var/log/telegraf to ciscouser to allow this user to write logs
```
sudo chown -R paresh:sudo /var/log/telegraf
```

Restart telegraf service
```
sudo systemctl daemon-reload
sudo systemctl start telegraf
```
### Configure Telegraf for NTM collection
This is the high-level design. The exec input plugin in Telegraf runs the NTM collector (nexus_traffic_monitor_high_frequency.py) every 20-seconds or similar interval. The NTM collector reads the switch credentials from an input file, pulls metrics from the switchec, cleans them, correlates them, and prints the output in InfluxDB Line Protocol format. Telegraf uses this output to write the metrics to InfluxDB. 

Following are the steps.
Create /usr/local/telegraf directory and copy the NTM collector, nexus_traffic_monitor_high_frequency.py, and switch1.txt file inside it.
```
cd
git clone https://github.com/paregupt/nexus_traffic_monitor.git
sudo mkdir /usr/local/telegraf
sudo chown paresh:sudo /usr/local/telegraf
cp nexus_traffic_monitor/telegraf/* /usr/local/telegraf/
```

Run NTM collector to learn about its options
```
python3 /usr/local/telegraf/nexus_traffic_monitor_high_frequency.py -h
```

Edit the switch1.txt file to add switch credentials. [Read more details here](https://github.com/paregupt/nexus_traffic_monitor/blob/main/telegraf/switch1.txt).
You should also change the filename to a more meaningful name, such as the switchname. The NTM collector requires one such input file per switch. For 100 switches, there would be 100 such files. So name them accordingly.

Edit /etc/telegraf/telegraf.conf with the following:

```
[agent]
  precision = "1ms"
  logfile = "/var/log/telegraf/telegraf.log"
  logfile_rotation_max_size = "10MB"
  logfile_rotation_max_archives = 5

[[inputs.exec]]
   interval = "20000ms"
   commands = [
       "python3 /usr/local/telegraf/nexus_traffic_monitor_high_frequency.py /usr/local/telegraf/nexus_cisco-sw.txt influxdb-lp -vv",
   ]
   timeout = "19000ms"
   data_format = "influx"

[[inputs.exec]]
   interval = "20000ms"
   commands = [
       "python3 /usr/local/telegraf/nexus_traffic_monitor_high_frequency.py /usr/local/telegraf/nexus_N9364C-H1-1.txt influxdb-lp -vv --utcoh 7",
   ]
   timeout = "19000ms"
   data_format = "influx"

 [[outputs.influxdb]]
```

The seven lines following and including [[inputs.exec]] needs to be repeated as many times as the number of monitored switches with different input files.

Nexus switches must be enabled for NX-API. The command is feature nxapi.

The following options require password-less SSH from the Ubuntu machine running NTN collector to the switch: -burst, -pfcwd, and -bufferstats.

Setup password-less SSH from Ubuntu machine to Nexus switch by configuring following on NX-OS

```
username <user> sshkey <public_key_from_Ubuntu returned by cat ~/.ssh/id_rsa.pub>
```

### Prometheus / Grafana Cloud (alternative to InfluxDB)
The collector can also print metrics in the Prometheus text exposition format. Use `prometheus` instead of `influxdb-lp` as the output format and have Telegraf push the metrics with Prometheus remote write.

A complete example is in [telegraf/telegraf-grafana-cloud.conf.example](telegraf/telegraf-grafana-cloud.conf.example). The key parts are:
```
[[inputs.exec]]
   interval = "20s"
   timeout = "19s"
   commands = ["python3 /usr/local/telegraf/nexus_traffic_monitor_high_frequency.py /usr/local/telegraf/nexus_cisco-sw.txt prometheus -vv"]
   data_format = "prometheus"
   prometheus_metric_version = 2

[[outputs.http]]
   url = "${GRAFANA_CLOUD_PROM_URL}"
   data_format = "prometheusremotewrite"
   username = "${GRAFANA_CLOUD_PROM_USER}"
   password = "${GRAFANA_CLOUD_API_KEY}"
   [outputs.http.headers]
      Content-Type = "application/x-protobuf"
      Content-Encoding = "snappy"
      X-Prometheus-Remote-Write-Version = "0.1.0"
```
`prometheus_metric_version = 2` is required. Without it Telegraf renames the metrics.

Metrics are prefixed with `ntm_`:

| Metric | Type | Labels |
|--------|------|--------|
| `ntm_switch_info` | gauge (always 1) | switch, switchname, location, type, model, sys_ver |
| `ntm_switch_cpu_{user,kernel}_percent`, `ntm_switch_memory_{used,total}`, `ntm_switch_kernel_uptime_seconds`, `ntm_switch_response_time_seconds` | gauge | switch labels |
| `ntm_switch_buffer_*` (with `-bufferstats`) | gauge | switch labels, asic_instance |
| `ntm_interface_info` | gauge (always 1) | switch labels, intf, peer labels, oper_state, oper_mode, admin_state, description, down_reason |
| `ntm_interface_up`, `ntm_interface_speed_gbps` | gauge | switch labels, intf, peer labels |
| `ntm_interface_{rx,tx}_bytes_total`, `*_packets_total`, `*_crc_errors_total`, `ntm_interface_{rx,tx}_size_packets_total` | counter | switch labels, intf, peer labels (and `size`) |
| `ntm_queue_*` | counter, `ntm_queue_depth` is a gauge | interface labels, q |
| `ntm_pfcwd_*` (with `-pfcwd`) | counter | switch labels, intf, qosgrp |
| `ntm_burst_*` (with `-burst`) | gauge | switch labels, intf, q |

Peer labels are `peer`, `peer_name`, `peer_intf` and `peer_type`. Attributes that change often, such as `oper_state`, are kept off the counters so that `rate()` is not interrupted when a link flaps.

Differences from the InfluxDB output:
- Samples are stamped with the collection time. The switch-reported `modTs` is not used.
- Only the most recent burst per interface and queue is exposed as gauges, together with `ntm_burst_peak_timestamp_seconds`. Prometheus cannot store individual burst events with their own timestamps.
- Remote write has no staleness markers. After a label value changes (for example the LLDP peer), the old series stays visible in instant queries for up to 5 minutes.
- The `oper_state != 'down'` filters on the total-traffic and top-N panels are dropped. Down ports carry no traffic, so the results are the same.
- The Top-10 utilization tables have no Speed column.
- The "None" interface-state series only matches a literal `None` label, which the collector never emits. Interfaces without a state show up as "Unknown".
- The pause and ECN tables on the switch dashboard have an added Queue column.
- The 1-second gNMI panel filters on the selected switch address. The InfluxDB version had a hardcoded IP.

The Prometheus dashboards are generated from the InfluxDB ones by [tools/convert_dashboards.py](tools/convert_dashboards.py). To change a query, edit the script and rerun it:
```
python3 tools/convert_dashboards.py grafana/dashboards/influxdb grafana/dashboards/prometheus
```

### Running the collector in a container
The [Dockerfile](Dockerfile) packages Telegraf and the collector. It is meant for the Prometheus / Grafana Cloud pipeline and works on plain ECS, ECS Anywhere, Docker or Kubernetes. GitLab CI ([.gitlab-ci.yml](.gitlab-ci.yml)) builds and publishes a multi-arch (amd64 and arm64) image to the project's container registry.

At start, the entrypoint reads the switch inventory, generates a Telegraf configuration with one `inputs.exec` block per switch, and starts Telegraf.

**One container covers many switches.** You do not need a container per switch. Every switch gets its own collector process, and the processes run in parallel inside the container, the same way as multiple `inputs.exec` blocks on a VM. The entrypoint splits the inventory so that every switch has its own input file, even if you provide several switches in one file.

Add containers only when:
- One task runs out of CPU. Split the switches into groups and give each group its own task. Watch `ntm_switch_response_time_seconds`. A poll that approaches the polling interval minus one second is cut off by Telegraf.
- No single place can reach all of the switches, for example separate sites or networks.
- You want a problem with one group of switches to stay away from the others.

**Poll each switch from exactly one container.** With `-bufferstats` the collector clears the switch's buffer counters after each read, so two collectors polling the same switch corrupt the peak values. Run the service with a desired count of 1. On ECS, set `minimumHealthyPercent=0` and `maximumPercent=100` so that a deployment stops the old task before it starts the new one. Expect a few missing samples during a deployment. Do not put the container behind an auto-scaling policy.

**Network.** The container only makes outbound connections: NX-API (TCP 443 by default) and, for `-burst`, `-pfcwd` and `-bufferstats`, SSH (TCP 22) to the switches, plus HTTPS to the remote write endpoint. No ports are exposed. On ECS, use Fargate if the VPC can already reach the switch management network (VPN or Direct Connect), or ECS Anywhere on a host near the switches.

Configuration is through environment variables:

| Variable | Default | Description |
|----------|---------|-------------|
| `GRAFANA_CLOUD_PROM_URL` | required | Remote write URL, for example `https://prometheus-prod-XX-prod-REGION.grafana.net/api/prom/push` |
| `GRAFANA_CLOUD_PROM_USER` | | Remote write username (Grafana Cloud: the numeric Prometheus instance ID) |
| `GRAFANA_CLOUD_API_KEY` | | Remote write password (Grafana Cloud: an access policy token with `metrics:write`) |
| `NTM_SWITCHES` | | Switch inventory text in the [switch file format](telegraf/switch1.txt). Use this for an ECS secret |
| `NTM_SWITCH_DIR` | `/etc/ntm/switches` | Directory with `*.txt` inventory files. Used in addition to `NTM_SWITCHES` |
| `NTM_COLLECTOR_ARGS` | `-v` | Collector options, for example `-v -burst -pfcwd -bufferstats` |
| `NTM_INTERVAL_SECONDS` | `20` | Polling interval. Do not go below 20 for real switches. Telegraf stops a poll after interval minus 1 second |
| `NTM_LOG_TO_FILES` | `0` | `1` writes collector logs to files in the container instead of the container log |
| `NTM_SSH_KEY` | | Private key for the SSH-based options. The matching public key must be configured on the switches. Host keys are accepted on first use |
| `NTM_DRY_RUN` | `0` | `1` prints metrics to stdout instead of remote writing |
| `NTM_PRINT_CONFIG` | `0` | `1` prints the generated Telegraf configuration and exits |

The inventory contains switch passwords. Keep it in a secret store (on ECS, Secrets Manager or SSM Parameter Store exposed through the task definition `secrets` field as `NTM_SWITCHES`) and do not bake it into the image.

Example:
```
docker run --rm \
  -e GRAFANA_CLOUD_PROM_URL=... -e GRAFANA_CLOUD_PROM_USER=... -e GRAFANA_CLOUD_API_KEY=... \
  -v $PWD/switches:/etc/ntm/switches:ro \
  registry.example.com/group/nexus_traffic_monitor:latest
```
Use `-e NTM_DRY_RUN=1` first to check that the switches answer and the metrics look right.

**Logging.** In the container, the collector logs to stderr (`--log-stderr`) and Telegraf forwards every line to the container log, so `docker logs` and the ECS `awslogs` driver show it. Each line has the Telegraf level prefix (`E!`, `W!`, `I!`, `D!`) and the switch input file name, for example `[10_1_1_1]`, to tell the switches apart. The entrypoint sets `debug = true` in the Telegraf agent section. Without it, Telegraf keeps only the first line (at most 512 bytes) of a command's stderr. The collector's own verbosity is still set by `NTM_COLLECTOR_ARGS`. The default `-v` logs warnings and errors. `-vv` logs every API call, which is a lot of output with many switches. Set `NTM_LOG_TO_FILES=1` to get the old behavior of rotating files under `/var/log/telegraf/` instead (10 MB, 10 backups per switch).

On a VM, the collector still writes to files unless you pass `--log-stderr` and set `log_stderr = true` on the Telegraf `inputs.exec` block. This needs Telegraf 1.38 or newer, and the container image uses it.

The 1-second gNMI interface counters (`inputs.gnmi`) are not part of the generated configuration. Add them to a separate Telegraf configuration if you need them.

### Low-granularity Interface Utilization
(Optional)
NTM collector uses NX-API and SSH to collect metrics from the switches. Do not run it lower than 20-seconds. This also means that the interface utilization in bits/second is at least 20-second average.
For interface utilization at as low as 1-second, use telegraf GNMI plugin.

Configure the following on NX-OS
```
feature grpc
feature openconfig
grpc port 50050
```

Configure the following in telegraf.conf
```
[[inputs.gnmi]]
 addresses = ["<switch_ip>:<grpc_port_configured_on_the_switch>"]
 username = "switchuser"
 password = "switchuserpassword"
 enable_tls = true
 insecure_skip_verify = true
 [[inputs.gnmi.subscription]]
  origin = "openconfig"
  path = "/interfaces/interface/state/counters"
  name = "oc_int_counters"
  subscription_mode = "sample"
  sample_interval = "1s"
```

This configuration creates a new measurement name, oc_int_counters, in InfluxDB. This measurement name is used by one (only one) panel in the Grafana interface dashboard.

[See here for more details on GNMI](https://github.com/dsx1123/telemetry_collector/blob/master/etc/telegraf/telegraf.conf.example).

## InfluxDB
This project uses InfluxDB 1.8.10 or the latest 1.x. No Influx 2.0. No Influx 3.0 yet.
```
wget https://download.influxdata.com/influxdb/releases/influxdb_1.8.10_amd64.deb
sudo dpkg -i influxdb_1.8.10_amd64.deb
```
## Grafana
Used Grafana versions: 10.x and 11.2

```
sudo apt-get install -y adduser libfontconfig1 musl
wget https://dl.grafana.com/oss/release/grafana_11.2.2_amd64.deb
sudo dpkg -i grafana_11.2.2_amd64.deb
```
For the InfluxDB dashboards, add new datasource of InfluxDB if this is the first time. [See here how-to](https://www.since2k7.com/blog/2020/02/29/cisco-ucs-monitoring-using-grafana-influxdb-telegraf-utm-installation/#Verify_Grafana_and_InfluxDB_connection) or refer to Grafana docs.
Import the dashboards in Grafana:
- InfluxDB: [grafana/dashboards/influxdb](grafana/dashboards/influxdb)
- Prometheus (including Grafana Cloud): [grafana/dashboards/prometheus](grafana/dashboards/prometheus). Pick your Prometheus data source in the **Data Source** drop-down at the top of each dashboard.

Both sets of dashboards use the same UIDs, so import only one set into a given Grafana instance.

The Prometheus dashboards assume a 20-second collection interval. If you use another interval, edit the hidden `min_interval` dashboard variable (Dashboard settings > Variables, enable "Show hidden variables"). It sets the minimum step and the `rate()` window.


# Notes
1. This NTM (Nexus Traffic Monitor) project is in continuation of the UTM ([UCS Traffic Monitoring](https://github.com/paregupt/ucs_traffic_monitor)) and MTM ([MDS Traffic Monitor]https://github.com/paregupt/mds_traffic_monitor) projects. Collectively, these projects can work together to provide end-to-end visibility acorss all Cisco data center products.
2. The design of NTM is similar to MTM, which was similar to UTM, with minor changes. The installation steps for UTM are described at https://www.since2k7.com/blog/2020/02/29/cisco-ucs-monitoring-using-grafana-influxdb-telegraf-utm-installation/ in detail. I also created a CentOS-based OVA for UTM, but for NTM for now, DIY installation is the only option.
3. I have used this project for many months to monitor Cisco Nexus Nexus 9332D-GX2B,  9364D-GX2A, and other fixed switches running 10.4.x and 10.5.x.
4. I developed NTM primarily to monitor RoCEv2 traffic for inter-GPU communication, but it can be used in any typical data center network.
5. Be aware that this project is not supported by Cisco or by me. If it crashes your switches, the responsibility lies with you. This applies to all open-source and free software.
6. I am open to feedback about enhancements or bugs. Please feel free to raise a new issue.
7. Special thanks to Shangxin Du for his help in developing this project.
