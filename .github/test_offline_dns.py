"""Regression checks for the two iptables -nvxL formats seen in CI."""

import subprocess
import unittest
from pathlib import Path


class OfflineDNS(unittest.TestCase):
    def check_counts(self, rows, *, probe=False, valid=True):
        script = Path(__file__).resolve().parents[1] / "scripts/offline_dns.sh"
        result = subprocess.run(
            ["bash", "-euc", 'source "$1"; offline_dns_counts fixture iptables "$2"',
             "test", str(script), str(int(probe))],
            input=rows, text=True, capture_output=True,
        )
        self.assertEqual(result.returncode, 0 if valid else 1, result.stderr)
        if not valid:
            self.assertIn("Offline DNS failure at fixture", result.stderr)

    def test_numeric_and_named_protocols(self):
        for tcp, udp in (("6", "17"), ("tcp", "udp")):
            with self.subTest(tcp=tcp, udp=udp):
                tcp_rule = f"DROP {tcp} -- * * 0.0.0.0/0 0.0.0.0/0 tcp dpt:53\n"
                udp_rule = f"DROP {udp} -- * * 0.0.0.0/0 0.0.0.0/0 udp dpt:53\n"
                clean = f"0 0 {tcp_rule}0 0 {udp_rule}"
                self.check_counts(clean)
                self.check_counts(clean, probe=True, valid=False)
                self.check_counts(f"1 60 {tcp_rule}1 69 {udp_rule}", probe=True)
                self.check_counts(f"1 60 {tcp_rule}0 0 {udp_rule}", probe=True, valid=False)
                self.check_counts(f"1 60 {tcp_rule}0 0 {udp_rule}", valid=False)
                self.check_counts(f"0 0 {tcp_rule}8 552 {udp_rule}", valid=False)
                self.check_counts(f"0 0 {tcp_rule}0 0 {tcp_rule}", valid=False)
                self.check_counts(f"0 0 {tcp_rule}", valid=False)
