import unittest

from gate import evaluate


class Policy(unittest.TestCase):
    def test_known_and_pending_records(self):
        report = {"SchemaVersion": 2, "Results": [{"Vulnerabilities": [
            {"Severity": severity, "PkgName": "sample", "InstalledVersion": "1",
             "FixedVersion": version, "VulnerabilityID": "fixture"}
            for severity in ("LOW", "MEDIUM", "UNKNOWN", "HIGH", "CRITICAL") for version in ("", "2")
        ]}]}
        counts, blocked = evaluate(report, False)
        self.assertEqual((sum(counts.values()), blocked), (10, 2))
        self.assertEqual(evaluate(report, True)[1], 4)
        with self.assertRaises(ValueError):
            evaluate(report, True, image=True)

    def test_missing_and_malformed_evidence(self):
        for value in ({}, {"SchemaVersion": 2, "Results": []},
                      {"SchemaVersion": 2, "Results": [{"Secrets": [{}]}]},
                      {"SchemaVersion": 2, "Results": [{"Vulnerabilities": [{"Severity": "NEW"}]}]}):
            with self.assertRaises(ValueError):
                evaluate(value, True)
