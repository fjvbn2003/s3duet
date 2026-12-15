"""A comparison must never use an existing profile or report success on a CLI error."""

import os
import tempfile
import unittest
from unittest.mock import patch

from compare_rclone import check_outcome, local_env


class ControlTests(unittest.TestCase):
    def test_profile_is_ephemeral(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.dict(
                os.environ,
                {
                    "RCLONE_CONFIG": "/tmp/forbidden",
                    "RCLONE_CONFIG_ARCHIVE_TYPE": "local",
                    "RCLONE_SYNC": "yes",
                    "HTTP_PROXY": "http://192.0.2.1",
                    "AWS_PROFILE": "production",
                },
            ),
        ):
            env = local_env(tmp, ["127.0.0.1:30001", "127.0.0.1:30002"], "deadbeef" * 6)
            self.assertEqual(env["RCLONE_CONFIG_LEFT_ENDPOINT"], "http://127.0.0.1:30001")
            self.assertEqual(env["RCLONE_CONFIG_RIGHT_ENDPOINT"], "http://127.0.0.1:30002")
            self.assertEqual(env["RCLONE_CONFIG_RIGHT_TYPE"], "s3")
            self.assertEqual(env["HOME"], tmp)
            for key in (
                "RCLONE_CONFIG",
                "RCLONE_CONFIG_ARCHIVE_TYPE",
                "HTTP_PROXY",
                "RCLONE_SYNC",
                "AWS_PROFILE",
            ):
                self.assertNotIn(key, env)

    def test_only_two_distinct_loopback_ports(self):
        host = "127.0.0.1:30001"
        for wrong in (
            "localhost:8123",
            host,
            "127.0.0.1:65536",
            "127.0.0.1:0",
            "127.0.0.1:1/db",
            "127.0.0.1:0123",
            "127.0.0.1:22\n",
            "10.0.0.1:9000",
            "http://127.0.0.1:81",
        ):
            with self.subTest(wrong=wrong), self.assertRaises(ValueError):
                local_env("/tmp", [host, wrong], "a" * 48)

    def test_immutable_must_report_an_actual_collision(self):
        check_outcome("immutable", 1, "Source and destination not identical: immutable file modified")
        for mode, code, reason in [
            ("immutable", 0, ""),
            ("immutable", 1, "Failed to start"),
            ("copy", 1, "unreadable"),
            ("sync", -9, "Killed"),
            ("bogus", 0, ""),
        ]:
            with self.subTest(mode=mode), self.assertRaises(RuntimeError):
                check_outcome(mode, code, reason)
