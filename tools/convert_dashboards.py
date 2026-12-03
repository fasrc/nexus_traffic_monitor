#!/usr/bin/env python3
"""Convert the NTM InfluxDB dashboards to Prometheus.

Usage:
    python3 tools/convert_dashboards.py grafana/dashboards/influxdb \\
                                        grafana/dashboards/prometheus

Each Influx query is replaced by a hand-written PromQL equivalent defined in
locations(), interfaces() and switches(). The metric names come from the
prometheus output of telegraf/nexus_traffic_monitor_high_frequency.py. Panel
layout, colors and overrides are copied from the source dashboards. Table
column mappings are in BESPOKE_TABLES and patch_old_transformations().
"""
import json, copy, sys, os, re

SRC = sys.argv[1]
DST = sys.argv[2]
os.makedirs(DST, exist_ok=True)
R = '$__rate_interval'
DS = {"type": "prometheus", "uid": "${data_source}"}


def sel(*parts):
    return '{' + ','.join(p for p in parts if p) + '}'


def M(name, *parts):
    return 'ntm_' + name + sel(*parts)


def rate(name, *parts):
    return 'rate(%s[%s])' % (M(name, *parts), R)


def inc(name, *parts, win=R):
    return 'increase(%s[%s])' % (M(name, *parts), win)


def count_intf(inner):
    """Number of distinct interfaces in an instant vector"""
    return 'count(max by (switch, intf) (%s))' % inner


def down_state(extra, *parts):
    """Interfaces in a non-up state, restricted via ntm_interface_up so that
    series left over from a previous state (no staleness markers with remote
    write) are not counted"""
    return ('count(max by (switch, intf) (%s) and on (switch, intf) '
            'max by (switch, intf) (%s == 0))') % (
        M('interface_info', extra, *parts), M('interface_up', *parts))


def util(direction, *parts):
    return '%s * 8 / (%s * 1e9)' % (
        rate('interface_%s_bytes_total' % direction, *parts),
        M('interface_speed_gbps', *parts))


def peak_util(direction, by, *parts):
    """Maximum utilization (0-1) over the dashboard time range"""
    return 'max by (%s) (max_over_time((%s)[$__range:$__interval]))' % (
        by, util(direction, *parts))


def peak_gbps(direction, by, *parts):
    return ('max by (%s) (max_over_time((%s * 8 / 1e9)[$__range:$__interval]))'
            % (by, rate('interface_%s_bytes_total' % direction, *parts)))


PEER = 'intf, switchname, peer_type, peer_name, peer_intf'
LBL_PEER = '{{intf}} <-- {{peer_name}} {{peer_intf}}'
LBL_PEER_TX = '{{intf}} --> {{peer_name}} {{peer_intf}}'


def T(expr, legend='', kind='ts', interval=True):
    return dict(expr=expr, legend=legend, kind=kind, interval=interval)


# ---------------------------------------------------------------------------
# Specs: dashboard -> panel id -> refId -> target
# ---------------------------------------------------------------------------
def locations():
    L = 'location=~"$location"'
    s = {}
    s[146] = {'A': T('count(count by (location) (ntm_switch_info))', '# Locations')}
    s[145] = {'A': T('count(%s)' % M('switch_info', L), '# Switches')}
    s[98] = {'A': T(count_intf(M('interface_rx_bytes_total', L)), '# Interfaces')}
    s[161] = {'A': T('count(count by (peer_name) (%s))' %
                     M('interface_info', L, 'peer_type="host"'), '# Hosts')}
    s[155] = {
        'A': T(count_intf(M('interface_rx_bytes_total', L, 'peer_type="switch"')), 'Switch'),
        'C': T(count_intf(M('interface_rx_bytes_total', L, 'peer_type="host"')), 'Host')}
    s[93] = {r: T('count(max by (switch, intf) (%s) == %d)' %
                  (M('interface_speed_gbps', L), n), '%dG' % n)
             for r, n in (('D', 400), ('A', 100), ('F', 25), ('B', 10), ('C', 1))}
    s[97] = {'A': T(count_intf(M('interface_info', L, 'oper_mode="access"')), 'access'),
             'C': T(count_intf(M('interface_info', L, 'oper_mode="trunk"')), 'trunk')}
    s[94] = {'A': T('count(max by (switch, intf) (%s == 1))' % M('interface_up', L), 'Up'),
             'B': T(down_state('oper_state="down"', L), 'Down'),
             'C': T(down_state('oper_state="None"', L), 'None'),
             'D': T(down_state('oper_state=""', L), 'Unknown')}
    s[152] = {'B': T(down_state('down_reason="admin-down"', L), 'Admin Down'),
              'A': T(down_state('down_reason="xcvr-absent"', L), 'XCVR Absent'),
              'C': T(down_state('down_reason="link-failure"', L), 'Link Failure')}
    s[148] = {
        'A': T('max by (switch, switchname, location, model, sys_ver) (%s)' %
               M('switch_info', L), kind='tbl'),
        'B': T('max by (switch) (%s)' % M('switch_kernel_uptime_seconds', L), kind='tbl'),
        'C': T('max by (switch) (%s)' % M('switch_cpu_kernel_percent', L), kind='tbl'),
        'D': T('max by (switch) (%s)' % M('switch_cpu_user_percent', L), kind='tbl'),
        'E': T('max by (switch) (%s / %s * 100)' % (
            M('switch_memory_used', L), M('switch_memory_total', L)), kind='tbl'),
        'F': T('max by (switch) (%s)' % M('switch_response_time_seconds', L), kind='tbl')}
    s[100] = {'A': T('%s * on (switch, intf) group_left () max by (switch, intf) (%s)' % (
        M('interface_info', L), M('interface_speed_gbps', L)), kind='tbl')}
    s[108] = {'B': T('sum(%s * 8)' % rate('interface_rx_bytes_total', L), 'Total RX Traffic')}
    s[151] = {'B': T('sum(%s * 8)' % rate('interface_tx_bytes_total', L), 'Total TX Traffic'),
              'A': T('sum(%s * 8 / 1e9)' % rate('interface_tx_bytes_total', L), 'Total TX Traffic')}
    for pid, d, kind in ((162, 'rx', 'pct'), (163, 'tx', 'pct'),
                         (164, 'rx', 'abs'), (166, 'tx', 'abs')):
        if kind == 'pct':
            e = 'topk(10, %s * 100)' % peak_util(d, PEER, L)
        else:
            e = 'topk(10, %s)' % peak_gbps(d, PEER, L)
        s[pid] = {'A': T(e, kind='tbl')}
    s[120] = {'B': T('sum(%s)' % inc('interface_rx_crc_errors_total', L, win='$__range'), 'CRC', 'inst')}
    s[153] = {'B': T('sum(%s)' % inc('interface_rx_stomped_crc_errors_total', L, win='$__range'), 'Stomped CRC', 'inst')}
    s[167] = {'B': T('topk(10, sum by (%s) (%s))' % (PEER, inc('interface_rx_crc_errors_total', L, win='$__range')), kind='tbl')}
    s[168] = {'B': T('topk(10, sum by (%s) (%s))' % (PEER, inc('interface_rx_stomped_crc_errors_total', L, win='$__range')), kind='tbl')}
    s[169] = {'B': T('sum(%s)' % inc('queue_random_drop_packets_total', L, win='$__range'), 'Total Random Dropped Packets', 'inst')}
    s[170] = {'B': T('sum(%s)' % inc('queue_drop_packets_total', L, win='$__range'), 'Total Dropped Packets', 'inst')}
    s[171] = {'B': T('topk(10, sum by (%s) (%s))' % (PEER, inc('queue_random_drop_packets_total', L, win='$__range')), kind='tbl')}
    s[172] = {'B': T('topk(10, sum by (%s) (%s))' % (PEER, inc('queue_drop_packets_total', L, win='$__range')), kind='tbl')}
    return s


def interfaces():
    S = 'switchname=~"$switchname"'
    I = 'intf=~"$intf"'
    s = {}
    s[40] = {'A': T('%s * on (switch, intf) group_left () max by (switch, intf) (%s)' % (
        M('interface_info', S, I), M('interface_speed_gbps', S, I)), kind='tbl')}
    s[55] = {
        'A': T('%s * 8' % rate('interface_rx_bytes_total', S, I), 'RX Traffic ' + LBL_PEER),
        'B': T('%s * 8' % rate('interface_tx_bytes_total', S, I), 'TX Traffic ' + LBL_PEER_TX),
        'C': T('%s * 1e9' % M('interface_speed_gbps', S, I), 'Max {{intf}}')}
    s[60] = {
        'A': T('rate(oc_int_counters_out_octets{source="$switch",name=~"$intf"}[%s]) * 8' % R, 'TX Traffic {{name}}', interval='1s'),
        'B': T('rate(oc_int_counters_in_octets{source="$switch",name=~"$intf"}[%s]) * 8' % R, 'RX Traffic {{name}}', interval='1s'),
        'C': T('%s * 1e9' % M('interface_speed_gbps', S, I), 'Max {{intf}} <--> {{peer_name}} {{peer_intf}}')}
    s[8] = {'A': T(inc('interface_rx_crc_errors_total', S, I), 'RX CRC ' + LBL_PEER),
            'C': T(inc('interface_rx_stomped_crc_errors_total', S, I), 'RX CRC Stomped ' + LBL_PEER)}
    s[5] = {'C': T(util('rx', S, I), 'RX Traffic ' + LBL_PEER),
            'D': T(util('tx', S, I), 'TX Traffic ' + LBL_PEER_TX)}
    sizes = (('C', '64', '<64 bytes'), ('A', '65-127', '65 - 127 bytes'),
             ('B', '128-255', '128 - 255 bytes'), ('D', '256-511', '256 - 511 bytes'),
             ('E', '512-1023', '512 - 1023 bytes'), ('F', '1024-1518', '1024 - 1518 bytes'),
             ('G', 'jumbo', 'Jumbo'))
    for pid, d in ((56, 'rx'), (57, 'tx')):
        s[pid] = {r: T(inc('interface_%s_size_packets_total' % d, S, I, 'size="%s"' % z),
                       '%s %s {{intf}}' % (d.upper(), n)) for r, z, n in sizes}
    s[62] = {'A': T(inc('queue_drop_packets_total', S, I), 'Dropped Packets {{intf}} {{q}}')}
    q_lbl = '{{intf}} {{q}} --> {{peer}} {{peer_intf}}'
    s[51] = {'B': T(inc('queue_random_drop_packets_total', S, I), 'Random Drops ' + q_lbl),
             'A': T(inc('queue_drop_packets_total', S, I), 'TX Drops ' + q_lbl)}
    s[48] = {'A': T(inc('queue_tx_pause_total', S, I), 'TX Pause ' + q_lbl),
             'B': T('%s * 8' % rate('interface_rx_bytes_total', S, I), 'RX Traffic {{intf}}')}
    s[58] = {'A': T(inc('queue_rx_pause_total', S, I), 'RX Pause ' + q_lbl),
             'B': T('%s * 8' % rate('interface_tx_bytes_total', S, I), 'TX Traffic {{intf}}')}
    s[50] = {'B': T(inc('queue_ecn_marked_packets_total', S, I), 'ECN Marked Pkts ' + q_lbl)}
    s[49] = {'A': T('max_over_time(%s[$__interval])' % M('queue_depth', S, I), 'Q Depth ' + q_lbl)}
    s[63] = {'A': T(M('burst_peak', S, I), 'Peak {{intf}} {{q}}'),
             'B': T(M('burst_start_depth', S, I), 'Start {{intf}} {{q}}'),
             'C': T(M('burst_end_depth', S, I), 'End {{intf}} {{q}}'),
             'D': T(M('burst_duration_microseconds', S, I), 'Duration {{intf}} {{q}}')}
    s[53] = {'A': T('%s * 8' % rate('queue_tx_bytes_total', S, I), 'TX Traffic {{intf}} {{q}}')}
    return s


def switches():
    S = 'switchname=~"$switchname"'
    s = {}
    s[155] = {'A': T('max by (location) (%s)' % M('switch_info', S), kind='tbl')}
    for pid in (156, 157, 158, 159):
        s[pid] = {'A': T(M('switch_info', S), kind='tbl')}
    s[160] = {'A': T('count(count by (switch, intf) (%s))' % M('interface_rx_bytes_total', S), '# Interfaces')}
    s[166] = {'A': T('max(%s)' % M('switch_kernel_uptime_seconds', S), 'Uptime')}
    s[164] = {'A': T('avg(%s)' % M('switch_cpu_user_percent', S), 'CPU User'),
              'B': T('avg(%s)' % M('switch_cpu_kernel_percent', S), 'CPU Kernel')}
    s[161] = {'A': T('avg(%s)' % M('switch_cpu_kernel_percent', S), 'Kernel - % CPU')}
    s[162] = {'A': T('avg(%s)' % M('switch_cpu_user_percent', S), 'User - % CPU')}
    s[93] = {r: T('count(max by (switch, intf) (%s) == %d)' %
                  (M('interface_speed_gbps', S), n), '%dG' % n)
             for r, n in (('A', 400), ('D', 100), ('F', 25), ('B', 10), ('C', 1))}
    s[97] = {'A': T(count_intf(M('interface_info', S, 'oper_mode="access"')), 'access'),
             'C': T(count_intf(M('interface_info', S, 'oper_mode="trunk"')), 'trunk')}
    s[213] = {'A': T(count_intf(M('interface_rx_bytes_total', S, 'peer_type="switch"')), 'Switch'),
              'C': T(count_intf(M('interface_rx_bytes_total', S, 'peer_type="host"')), 'Host')}
    s[165] = {'A': T('avg(%s) / avg(%s)' % (M('switch_memory_used', S), M('switch_memory_total', S)), 'Mem Used %')}
    s[163] = {'A': T('avg(%s) / avg(%s) * 100' % (M('switch_memory_used', S), M('switch_memory_total', S)), 'Memory Utilization')}
    s[94] = {'A': T('count(max by (switch, intf) (%s == 1))' % M('interface_up', S), 'Up'),
             'B': T(down_state('oper_state="down"', S), 'Down'),
             'C': T(down_state('oper_state="None"', S), 'None'),
             'D': T(down_state('oper_state=""', S), 'Unknown')}
    s[152] = {'B': T(down_state('down_reason="admin-down"', S), 'Admin Down'),
              'A': T(down_state('down_reason="xcvr-absent"', S), 'XCVR Absent'),
              'C': T(down_state('down_reason="link-failure"', S), 'Link Failure')}
    s[167] = {'A': T('avg(%s)' % M('switch_response_time_seconds', S), 'Response Time')}
    s[100] = {'A': T('%s * on (switch, intf) group_left () max by (switch, intf) (%s)' % (
        M('interface_info', S), M('interface_speed_gbps', S)), kind='tbl')}
    s[108] = {'A': T('sum(%s * 8)' % rate('interface_rx_bytes_total', S), 'RX')}
    s[151] = {'B': T('sum(%s * 8)' % rate('interface_tx_bytes_total', S), 'TX')}
    s[120] = {'A': T('sum(%s)' % inc('interface_rx_crc_errors_total', S, win='$__range'), 'CRC', 'inst')}
    s[191] = {'B': T('sum(%s)' % inc('interface_rx_stomped_crc_errors_total', S, win='$__range'), 'Stomped CRC', 'inst')}
    s[153] = {'B': T('sum(%s)' % inc('queue_random_drop_packets_total', S, win='$__range'), 'Total Random Dropped Packets', 'inst')}
    s[285] = {'B': T('sum(%s)' % inc('queue_drop_packets_total', S, win='$__range'), 'Total Dropped Packets', 'inst')}
    s[105] = {'B': T(peak_util('rx', 'intf, switchname', S), kind='tbl')}
    s[106] = {'A': T(peak_util('tx', 'intf, switchname', S), kind='tbl')}
    s[121] = {'A': T('topk(10, sum by (switch, intf) (%s))' % inc('interface_rx_crc_errors_total', S, win='$__range'), kind='tbl')}
    s[154] = {'B': T('topk(10, sum by (switch, intf) (%s))' % inc('interface_rx_stomped_crc_errors_total', S, win='$__range'), kind='tbl')}
    s[273] = {'A': T('topk(10, sum by (intf) (%s))' % inc('queue_random_drop_packets_total', S, win='$__range'), kind='tbl')}
    s[284] = {'A': T('topk(10, sum by (intf, q) (%s))' % inc('queue_drop_packets_total', S, win='$__range'), kind='tbl')}
    by = 'intf, q, peer_name, peer, peer_intf, peer_type'
    for pid, metric, pt in ((272, 'rx_pause', 'switch'), (277, 'rx_pause', 'host'),
                            (274, 'tx_pause', 'switch'), (278, 'tx_pause', 'host')):
        s[pid] = {'A': T('max by (%s) (%s)' % (by, inc('queue_%s_total' % metric, S, 'peer_type="%s"' % pt, win='$__range')), kind='tbl')}
    for pid, pt in ((276, 'switch'), (275, 'host')):
        s[pid] = {'A': T('topk(10, max by (%s) (%s))' % (by, inc('queue_ecn_marked_packets_total', S, 'peer_type="%s"' % pt, win='$__range')), kind='tbl')}
    qs = '{{intf}} {{q}}'
    for pid, rx, pt in ((233, 'rx', 'switch'), (270, 'rx', 'host')):
        s[pid] = {'C': T(inc('queue_rx_pause_total', S, 'peer_type="%s"' % pt), 'RX Pause {{intf}} {{q}} <-- {{peer_name}} {{peer_intf}}')}
    for pid, pt in ((234, 'switch'), (271, 'host')):
        s[pid] = {'C': T(inc('queue_tx_pause_total', S, 'peer_type="%s"' % pt), 'TX Pause {{intf}} {{q}} --> {{peer_name}} {{peer_intf}}')}
    s[297] = {'C': T('sum by (intf, qosgrp) (%s)' % inc('pfcwd_shutdown_total', S), 'Shutdown {{intf}} Grp-{{qosgrp}}'),
              'A': T('sum by (intf, qosgrp) (%s)' % inc('pfcwd_restored_total', S), 'Restored {{intf}} Grp-{{qosgrp}}')}
    s[298] = {'C': T('sum by (intf, qosgrp) (%s)' % inc('pfcwd_drained_packets_total', S), 'Drained {{intf}} Grp-{{qosgrp}}'),
              'A': T('sum by (intf, qosgrp) (%s)' % inc('pfcwd_dropped_packets_total', S), 'Dropped {{intf}} Grp-{{qosgrp}}')}
    for pid, pt in ((286, 'switch'), (287, 'host')):
        s[pid] = {'C': T(inc('queue_drop_packets_total', S, 'peer_type="%s"' % pt), 'Drops {{intf}} {{q}} --> {{peer_name}} {{peer_intf}}')}
    for pid, d, pt in ((170, 'rx', 'switch'), (268, 'rx', 'host')):
        s[pid] = {'A': T('%s * 8' % rate('interface_rx_bytes_total', S, 'peer_type="%s"' % pt), 'RX Traffic ' + LBL_PEER)}
    for pid, pt in ((192, 'switch'), (269, 'host')):
        s[pid] = {'C': T('%s * 8' % rate('interface_tx_bytes_total', S, 'peer_type="%s"' % pt), 'TX Traffic ' + LBL_PEER_TX)}
    for pid, pt in ((264, 'switch'), (266, 'host')):
        s[pid] = {'C': T(util('rx', S, 'peer_type="%s"' % pt), 'RX Traffic ' + LBL_PEER)}
    s[267] = {'C': T(util('tx', S, 'peer_type="switch"'), 'TX Traffic ' + LBL_PEER_TX)}
    s[236] = {'D': T(util('tx', S, 'peer_type="host"'), 'TX Traffic ' + LBL_PEER_TX)}
    for pid, pt in ((262, 'switch'), (263, 'host')):
        s[pid] = {'B': T(inc('queue_ecn_marked_packets_total', S, 'peer_type="%s"' % pt),
                         'ECN Marked Pkts {{intf}} {{q}} --> {{peer}} {{peer_intf}}')}
    s[295] = {'A': T(M('burst_peak', S), 'Peak {{intf}} {{q}}'),
              'B': T(M('burst_peak'), 'Peak {{switchname}} {{intf}} {{q}}')}
    s[296] = {'B': T(M('burst_duration_microseconds', S), 'Duration {{intf}} {{q}}'),
              'A': T(M('burst_duration_microseconds'), 'Duration {{switchname}} {{intf}} {{q}}')}
    s[299] = {'A': T(M('burst_peak', S), 'Peak {{intf}} {{q}}'),
              'D': T(M('burst_duration_microseconds', S), 'Duration {{intf}} {{q}}')}
    s[171] = {'C': T('%s * 8' % rate('interface_rx_bytes_total', S, 'peer_name=~"$peer_switch_name"'),
                     'RX Traffic {{intf}} <-- {{peer_name}}')}
    s[301] = {'A': T(M('switch_buffer_peak_cells_no_drop', S), 'Peak usage no-drop Instance {{asic_instance}}'),
              'B': T('max(%s)' % M('switch_buffer_cells_no_drop', S), 'Max allowed cells no-drop Instance')}
    s[309] = {'A': T(M('switch_buffer_peak_cells_drop', S), 'Peak usage drop Instance {{asic_instance}}'),
              'B': T('max(%s)' % M('switch_buffer_cells_drop', S), 'Max allowed cells drop Instance')}
    return s


# ---------------------------------------------------------------------------
# Table / stat overrides. Source column -> display name
# ---------------------------------------------------------------------------
INFO_COLS = [  # (source field, display name) in column order
    ('intf', 'Interface'), ('description', 'Description'),
    ('oper_state', 'Operational State'), ('down_reason', 'Down Reason'),
    ('Value', 'Speed'), ('oper_mode', 'Oper Mode'), ('peer_type', 'Peer Type'),
    ('peer', 'Peer Device'), ('peer_name', 'Peer Device Name'),
    ('peer_intf', 'Peer Interface')]

BESPOKE_TABLES = {
    'NTM - Locations.json': {
        148: [('switchname', 'Switch Name'), ('location', 'Location'),
              ('switch', 'Switch Address'), ('model', 'Switch Model'),
              ('sys_ver', 'NX-OS Version'), ('Value #B', 'Kernel Uptime'),
              ('Value #C', 'CPU Util - Kernel'), ('Value #D', 'CPU Util - User'),
              ('Value #E', 'Memory Util'), ('Value #F', 'Response Time')],
        100: [('switchname', 'Switch Name'), ('location', 'Location'),
              ('switch', 'Switch Address')] + INFO_COLS,
    },
    'NTM - Nexus Interfaces.json': {
        40: [('intf', 'Interface'), ('location', 'Location'),
             ('switch', 'Switch Address'), ('Value', 'Speed'),
             ('switchname', 'Switch Name'), ('description', 'Description'),
             ('oper_state', 'Operational State'), ('oper_mode', 'Oper Mode'),
             ('peer', 'Peer'), ('peer_intf', 'Peer Interface'),
             ('peer_type', 'Peer Type'), ('peer_name', 'Peer Name')],
    },
    'NTM - Nexus Switch Monitoring.json': {
        100: [('intf', 'Interface')] + INFO_COLS[1:],
    },
}

STAT_STRING_FIELDS = {155: '/^location$/', 156: '/^switchname$/',
                      157: '/^switch$/', 158: '/^model$/', 159: '/^sys_ver$/'}


def organize_for(cols):
    return [
        {"id": "joinByField", "options": {"byField": "switch", "mode": "outer"}}
        if any(c[0].startswith('Value #') for c in cols) else None,
        {"id": "filterFieldsByName",
         "options": {"include": {"names": [c[0] for c in cols]}}},
        {"id": "organize", "options": {
            "excludeByName": {}, "includeByName": {},
            "indexByName": {c[0]: i for i, c in enumerate(cols)},
            "renameByName": {c[0]: c[1] for c in cols}}},
    ]


def patch_old_transformations(panel, alias):
    """Reuse the existing filter/organize configuration, pointing the value
    column at the Prometheus 'Value' field"""
    out = []
    for t in panel.get('transformations', []):
        t = copy.deepcopy(t)
        o = t['options']
        if t['id'] == 'filterFieldsByName':
            names = o['include']['names']
            names = ['Value' if n == alias else n for n in names]
            if 'q' not in names and panel['_has_q']:
                names.append('q')
            o['include']['names'] = names
        if t['id'] == 'organize':
            o['renameByName']['Value'] = alias
            if panel['_has_q']:
                o['renameByName']['q'] = 'Queue'
            idx = o.get('indexByName', {})
            for k in (alias,):
                if k in idx:
                    idx['Value'] = idx.pop(k)
        out.append(t)
    return out


def table_alias(old_panel):
    return old_panel['targets'][0].get('query', '')


def convert(fname):
    d = json.load(open(os.path.join(SRC, fname)))
    specs = {'NTM - Locations.json': locations,
             'NTM - Nexus Interfaces.json': interfaces,
             'NTM - Nexus Switch Monitoring.json': switches}[fname]()
    bespoke = BESPOKE_TABLES.get(fname, {})
    unmapped = []

    def conv_panel(p):
        if 'panels' in p:
            for c in p['panels']:
                conv_panel(c)
        if p['type'] in ('row', 'text'):
            p.pop('targets', None)
            if p['type'] == 'row':
                p.pop('datasource', None)
            else:
                p['datasource'] = DS
            return
        pid = p['id']
        old_targets = {t['refId']: t for t in p.get('targets', [])}
        spec = specs.get(pid)
        if spec is None:
            unmapped.append(pid)
            return
        for r in old_targets:
            if r not in spec:
                unmapped.append((pid, r))
        new_targets = []
        for ref, t in spec.items():
            old = old_targets.get(ref, {})
            nt = {"datasource": DS, "editorMode": "code", "expr": t['expr'],
                  "refId": ref}
            if t['kind'] == 'tbl':
                nt.update(format='table', instant=True, range=False)
            elif t['kind'] == 'inst':
                nt.update(format='time_series', instant=True, range=False,
                          legendFormat=t['legend'])
            else:
                nt.update(format='time_series', range=True, instant=False,
                          legendFormat=t['legend'])
                nt['interval'] = (t['interval'] if isinstance(t['interval'], str)
                                  else '${min_interval}s')
            if 'hide' in old:
                nt['hide'] = old['hide']
            new_targets.append(nt)
        old_panel = copy.deepcopy(p)
        p['targets'] = new_targets
        p['datasource'] = DS
        if 'interval' in p:
            p['interval'] = '${min_interval}s'
        if p['id'] == 60:
            p['interval'] = '1s'
        # --- per panel-type fixes
        if p['type'] == 'table':
            if pid in bespoke:
                cols = bespoke[pid]
                p['transformations'] = [t for t in organize_for(cols) if t]
            else:
                alias = None
                # value alias = AS "<alias>" in the old query, last occurrence
                q = old_panel['targets'][0].get('query', '')
                m = re.findall(r'as "([^"]+)"', q)
                alias = m[0] if m else None
                has_q = bool(re.search(r'by \([^)]*\bq\b', spec[list(spec)[0]]['expr']))
                p['transformations'] = patch_old_transformations(
                    dict(old_panel, _has_q=has_q), alias)
                p.setdefault('options', {})['sortBy'] = [
                    {"displayName": alias, "desc": True}]
            # table cell values need to be numbers where original were
        if p['type'] == 'stat' and pid in STAT_STRING_FIELDS and fname.endswith('Monitoring.json'):
            p['options']['reduceOptions']['fields'] = STAT_STRING_FIELDS[pid]
            p['options']['reduceOptions']['calcs'] = ['lastNotNull']
            p.pop('transformations', None) if pid != 155 else None
            if p['fieldConfig']['defaults'].get('unit') == 's':
                p['fieldConfig']['defaults']['unit'] = 'none'
        return

    for p in d['panels']:
        conv_panel(p)

    # panel-level datasource of the stat panels etc. handled above; fix refs
    # templating
    q = lambda e, **kw: dict({
        "current": {}, "datasource": DS, "definition": e, "hide": 0,
        "includeAll": False, "multi": False, "options": [],
        "query": {"qryType": 1, "query": e,
                  "refId": "PrometheusVariableQueryEditor-VariableQuery"},
        "refresh": 2, "regex": "", "skipUrlSync": False, "sort": 7,
        "type": "query"}, **kw)
    new_t = []
    for v in d['templating']['list']:
        n = v['name']
        if n in ('db', 'rp', 'min_interval_sum', 'peer_switches'):
            continue
        if n == 'data_source':
            v['query'] = 'prometheus'
            v['label'] = 'Data Source'
            new_t.append(v)
        elif n == 'min_interval':
            new_t.append({"hide": 2, "name": "min_interval", "label": "Collection interval (s)",
                          "query": "20", "skipUrlSync": False, "type": "constant",
                          "current": {"value": "20", "text": "20", "selected": False},
                          "options": [{"value": "20", "text": "20", "selected": False}]})
        elif n == 'location':
            new_t.append(q('label_values(ntm_switch_info, location)', label='Location',
                           includeAll=True, multi=True, name=n, allValue='.*'))
        elif n == 'switchname':
            e = 'label_values(ntm_switch_info, switchname)'
            new_t.append(q(e, label=v.get('label', 'Switch'), includeAll=v.get('includeAll', False),
                           multi=v.get('multi', False), name=n,
                           **({'allValue': '.*'} if v.get('includeAll') else {})))
        elif n == 'switch':
            e = 'label_values(ntm_switch_info{switchname=~"$switchname"}, switch)'
            new_t.append(q(e, hide=2, name=n, refresh=1, label=v.get('label', 'Switch Address')))
        elif n == 'intf':
            e = 'label_values(ntm_interface_info{switchname=~"$switchname"}, intf)'
            new_t.append(q(e, label=v.get('label', 'Interface'), includeAll=v.get('includeAll', False),
                           multi=v.get('multi', False), name=n,
                           **({'allValue': '.*'} if v.get('includeAll') else {})))
        elif n == 'peer_switch_name':
            e = 'label_values(ntm_interface_info{switchname=~"$switchname", peer_type="switch"}, peer_name)'
            new_t.append(q(e, label=v.get('label', 'Peer Switch'), includeAll=True, multi=True,
                           name=n, allValue='.*'))
        else:
            raise SystemExit('unhandled variable ' + n)
    d['templating']['list'] = new_t

    d['__inputs'] = []
    d['__requires'] = [r for r in d['__requires'] if r.get('id') != 'influxdb'] + [
        {"type": "datasource", "id": "prometheus", "name": "Prometheus", "version": "1.0.0"}]
    d['__requires'].sort(key=lambda r: (r['type'], r['id']))
    return d, unmapped


def main():
    for fname in sorted(os.listdir(SRC)):
        if not fname.endswith('.json'):
            continue
        d, unmapped = convert(fname)
        if unmapped:
            print('UNMAPPED', fname, unmapped)
        with open(os.path.join(DST, fname), 'w') as f:
            json.dump(d, f, indent=2)
            f.write('\n')


if __name__ == '__main__':
    main()
