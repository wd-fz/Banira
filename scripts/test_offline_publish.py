import unittest

from offline_publish import plan, required


class Promotion(unittest.TestCase):
    def setUp(self):
        self.assets = {"package": (10, "sha256:a"), "index": (4, "sha256:b")}
        self.remote = [dict(id=i, name=name, size=size, digest=digest, state="uploaded")
                       for i, (name, (size, digest)) in enumerate(self.assets.items())]

    def test_required(self):
        names = required("v0.5.1")
        self.assertEqual(len(names), 41)
        self.assertEqual(sum(n.startswith("banira-offline-") and n.endswith(".tar.gz") for n in names), 4)

    def test_resume_after_interruption(self):
        self.assertEqual(plan(self.assets, self.remote[:1], True), ([], ["index"]))
        for change in (dict(state="starter"), dict(size=1), dict(digest="sha256:x")):
            remote = [self.remote[0], dict(self.remote[1], **change)]
            self.assertEqual(plan(self.assets, remote, True), ([1], ["index"]))
            with self.assertRaises(ValueError):
                plan(self.assets, remote, False)

    def test_duplicate_partial_or_unexpected_is_never_promoted(self):
        for remote in (self.remote[:1], self.remote * 2, self.remote + [dict(name="other")]):
            with self.assertRaises(ValueError):
                plan(self.assets, remote, False)

    def test_published_is_read_only(self):
        self.assertEqual(plan(self.assets, self.remote, False), ([], []))
        self.assets["package"] = (10, "sha256:x")
        with self.assertRaises(ValueError):
            plan(self.assets, self.remote, False)


if __name__ == "__main__":
    unittest.main()
