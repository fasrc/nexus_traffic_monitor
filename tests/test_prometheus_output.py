"""Unit tests for the Prometheus output of the NTM collector.

Run with: python3 -m unittest discover -s tests -v
prometheus_client is optional. If installed, the output is also parsed with
the reference text format parser.
"""
import contextlib
import importlib.util
import io
import logging
import os
import subprocess
import sys
import tempfile
import unittest

COLLECTOR = os.path.join(os.path.dirname(__file__), '..', 'telegraf',
                         'nexus_traffic_monitor_high_frequency.py')


def load_collector():
    spec = importlib.util.spec_from_file_location('ntm', COLLECTOR)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def switch_stats(name='sw1'):
    return {
        'location': 'dc1', 'switchname': name, 'type': 'nexus',
        'model': 'N9K-C9364D-GX2A', 'sys_ver': '10.5(1)',
        'cpu_user': 3, 'cpu_kernel': 1.5, 'mem_total': 100, 'mem_used': 50,
        'kernel_uptime': 5, 'response_time': 1.2,
        'buffer_usage': {'0': {'peak_cell_drop_pg': '12',
                               'cell_count_no_drop_pg': 'N/A'}},
        'intf': {'eth1/1': {
            'meta': {'oper_state': 'up', 'oper_mode': 'trunk',
                     'peer_type': 'switch', 'peer_name': 'sw2',
                     'peer_intf': 'Eth1/2', 'peer': '1.1.1.1',
                     'modTs': 'ignored'},
            'data': {'description': 'to "sw2"\nline2', 'oper_speed': 400,
                     'rx_bytes': '100', 'tx_bytes': 5, 'rx_crc': 0,
                     'rxPkts64Octets': 3, 'rx_jumbo': None,
                     'down_reason': 'admin-down'},
            'out_queue': {'c-out-8q-q3': {'tx_bytes': '1', 'q_depth': '7',
                                          'drop_pkts': None}},
            'pfcwd': {'3': {'shutdown': '0', 'pkt-dropped': '4',
                            'unknown-key': '1'}},
            'burst': [
                {'q': '3', 'peak': '10', 'duration': '20',
                 'peak-time': '2024/04/30 09:05:33:777848'},
                {'q': '3', 'peak': '11', 'duration': '21',
                 'peak-time': '2024/04/30 09:06:33:777848'}]}}}


class PrometheusOutputTest(unittest.TestCase):

    def setUp(self):
        self.ntm = load_collector()
        self.ntm.collect_output_in_prometheus('10.0.0.1', switch_stats('sw1'))
        self.ntm.collect_output_in_prometheus('10.0.0.2', switch_stats('sw2'))
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.ntm.print_output_in_prometheus()
        self.text = buf.getvalue()
        self.lines = self.text.splitlines()

    def samples(self, name):
        return [line for line in self.lines
                if line.startswith(name + '{') or line.startswith(name + ' ')]

    def test_each_family_has_one_header_and_is_grouped(self):
        types = [line.split()[2] for line in self.lines
                 if line.startswith('# TYPE')]
        self.assertEqual(len(types), len(set(types)))
        seen, current = set(), None
        for line in self.lines:
            if line.startswith('#'):
                continue
            name = line.split('{')[0].split(' ')[0]
            if name != current:
                self.assertNotIn(name, seen, 'family is not contiguous')
                seen.add(name)
                current = name

    def test_all_switches_in_one_family(self):
        self.assertEqual(len(self.samples('ntm_switch_info')), 2)

    def test_counter_types(self):
        self.assertIn('# TYPE ntm_interface_rx_bytes_total counter', self.lines)
        self.assertIn('# TYPE ntm_queue_depth gauge', self.lines)

    def test_strings_are_labels_of_info_metrics(self):
        sample = self.samples('ntm_switch_info')[0]
        self.assertIn('model="N9K-C9364D-GX2A"', sample)
        self.assertIn('sys_ver="10.5(1)"', sample)
        info = self.samples('ntm_interface_info')[0]
        self.assertIn('down_reason="admin-down"', info)
        self.assertIn('oper_state="up"', info)

    def test_label_escaping(self):
        info = self.samples('ntm_interface_info')[0]
        self.assertIn(r'description="to \"sw2\"\nline2"', info)

    def test_counters_do_not_carry_volatile_labels(self):
        counter = self.samples('ntm_interface_rx_bytes_total')[0]
        for label in ('oper_state', 'oper_mode', 'description', 'down_reason'):
            self.assertNotIn(label + '=', counter)
        self.assertIn('peer_name="sw2"', counter)

    def test_non_numeric_and_none_values_are_skipped(self):
        self.assertEqual(self.samples('ntm_switch_buffer_cells_no_drop'), [])
        self.assertFalse(any('size="jumbo"' in line for line in self.lines))
        self.assertEqual(self.samples('ntm_queue_drop_packets_total'), [])

    def test_instance_label_is_not_used(self):
        self.assertNotIn(',instance=', self.text)
        self.assertIn('asic_instance="0"',
                      self.samples('ntm_switch_buffer_peak_cells_drop')[0])

    def test_only_latest_burst_is_exposed(self):
        peaks = self.samples('ntm_burst_peak')
        self.assertEqual(len(peaks), 2)
        self.assertTrue(all(line.endswith(' 11') for line in peaks))

    def test_unknown_pfcwd_keys_are_skipped(self):
        self.assertEqual(len(self.samples('ntm_pfcwd_dropped_packets_total')), 2)
        self.assertNotIn('unknown', self.text)

    def test_no_sample_timestamps(self):
        for line in self.lines:
            if not line.startswith('#'):
                self.assertEqual(len(line.rsplit('} ', 1)[1].split()), 1, line)

    def test_parses_with_reference_parser(self):
        try:
            from prometheus_client.parser import \
                text_string_to_metric_families as parse
        except ImportError:
            self.skipTest('prometheus_client not installed')
        families = list(parse(self.text))
        self.assertGreater(len(families), 10)


class StderrLoggingTest(unittest.TestCase):

    def test_formatter_prefixes_every_line(self):
        ntm = load_collector()
        ntm.INPUT_FILE_PREFIX = '10_1_1_1'
        fmt = ntm.TelegrafStderrFormatter('%(message)s')
        rec = logging.LogRecord('NTM', logging.WARNING, 'f', 1,
                                'first\nsecond', None, None)
        self.assertEqual(fmt.format(rec),
                         'W! [10_1_1_1] first\nW! [10_1_1_1] second')
        rec.levelno = logging.ERROR
        self.assertTrue(fmt.format(rec).startswith('E! [10_1_1_1] '))

    def test_collector_keeps_stdout_clean_and_logs_to_stderr(self):
        with tempfile.TemporaryDirectory() as tmp:
            inventory = os.path.join(tmp, '127_0_0_1.txt')
            with open(inventory, 'w') as f:
                # Nothing listens on port 1, so the poll fails quickly
                f.write('[test]\n127.0.0.1,u,p,https,1,False,1,test\n')
            proc = subprocess.run(
                [sys.executable, COLLECTOR, inventory, 'prometheus', '-vv',
                 '--log-stderr'],
                capture_output=True, text=True, timeout=60, cwd=tmp)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        for line in proc.stdout.splitlines():
            self.assertTrue(line.startswith(('# ', 'ntm_')), line)
        err_lines = [line for line in proc.stderr.splitlines() if line]
        self.assertTrue(err_lines)
        for line in err_lines:
            self.assertRegex(line, r'^[EWID]! \[127_0_0_1\] ')
        self.assertTrue(any('START' in line for line in err_lines))


if __name__ == '__main__':
    unittest.main()
