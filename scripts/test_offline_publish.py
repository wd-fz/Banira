import unittest
from unittest.mock import call, patch

from offline_publish import ensure_release, plan, required


@patch("offline_publish.time.sleep")
@patch("offline_publish.gh")
@patch("offline_publish.releases")
class DraftVisibility(unittest.TestCase):
    tag = "v0.5.1"
    draft = {"tag_name": tag, "draft": True, "id": 1}

    def test_delayed_visibility_creates_only_once(self, releases, gh, sleep):
        releases.side_effect = [[], [], [{"tag_name": "v0.5.0"}], [self.draft]]
        self.assertEqual(ensure_release(self.tag), self.draft)
        gh.assert_called_once()
        self.assertEqual(gh.call_args.args[:3], ("release", "create", self.tag))
        self.assertIn("--draft", gh.call_args.args)
        self.assertEqual(sleep.call_args_list, [call(1), call(2)])

    def test_timeout_stops_before_upload(self, releases, gh, sleep):
        releases.return_value = []
        with self.assertRaisesRegex(RuntimeError, "Retry the publish job"):
            ensure_release(self.tag)
        self.assertEqual(releases.call_count, 7)
        self.assertEqual(sum(c.args[0] for c in sleep.call_args_list), 30)
        gh.assert_called_once()

    def test_existing_release_needs_no_create_or_delay(self, releases, gh, sleep):
        for draft in (True, False):
            existing = dict(self.draft, draft=draft)
            releases.return_value = [existing]
            self.assertEqual(ensure_release(self.tag), existing)
        gh.assert_not_called()
        sleep.assert_not_called()

    def test_ambiguous_response_fails_immediately(self, releases, gh, sleep):
        releases.side_effect = [[], [self.draft, dict(self.draft, id=2)]]
        with self.assertRaisesRegex(ValueError, "Multiple releases"):
            ensure_release(self.tag)
        gh.assert_called_once()
        sleep.assert_not_called()


class Promotion(unittest.TestCase):
    def setUp(self):
        self.assets = {"package": (10, "sha256:a"), "index": (4, "sha256:b")}
        self.remote = [dict(id=i, name=name, size=size, digest=digest, state="uploaded")
                       for i, (name, (size, digest)) in enumerate(self.assets.items())]

    def test_required(self):
        tag = "v0.7.0"
        names = required(tag)
        self.assertEqual(len(names), 43)
        self.assertTrue({"compatibility.json", "storage-index.json"} <= names)
        for arch in ("amd64", "arm64"):
            for kind in ("offline", "cas", "delta-v0.5.1-to"):
                package = f"banira-{kind}-{tag}-{arch}.tar.gz"
                self.assertTrue({package, package + ".sha256"} <= names)
        self.assertEqual(sum(n.startswith("banira-offline-") and n.endswith(".tar.gz") for n in names), 2)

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
