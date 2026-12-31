"""Offline composition smoke tests for the staged status bridge.

Exercise producer JSON and its real local receipt format together with the
reader-side identity/metadata and receipt checks. All provider responses,
systemctl responses, object IDs and config values are synthetic. No server
or cloud connection, authentication, subprocess collector, or real upload.
"""
import argparse
import contextlib
import datetime as dt
import hashlib
import io
import json
import os
from pathlib import Path
import pwd
import socket
import tempfile
import unittest
import uuid
from unittest.mock import patch

import status_bridge as producer
import status_readiness as readiness
import onedrive_read_candidate as reader


class TestComposition(unittest.TestCase):
    def exercise_role(self, role):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            config = root / "rclone.conf"
            config.write_text(
                "[bid-status-onedrive]\n"
                "type=onedrive\n"
                "access_scopes=Files.ReadWrite.AppFolder offline_access\n"
                "drive_id=fixture-drive\n"
                "root_folder_id=fixture-app\n"
                "drive_type=personal\n"
                "token=fixture\n"
                "client_id=fixture-client\n",
                encoding="utf-8",
            )
            config.chmod(0o600)
            args = argparse.Namespace(
                role=role, remote=producer.REMOTE, config=str(config),
                expected_hostname=socket.gethostname(),
                expected_user=pwd.getpwuid(os.geteuid()).pw_name,
                approved_drive_id="fixture-drive",
                approved_app_root_id="fixture-app",
                approved_client_id="fixture-client",
            )
            unit = "main_send.timer" if role == "A" else "bid-b-road-lifecycle.timer"

            def systemctl_fixture(command, timeout=15, env=None):
                if "list-unit-files" in command:
                    return 0, unit + " enabled\n"
                if "show" in command and unit in command:
                    return 0, ("LoadState=loaded\nActiveState=active\n"
                               "SubState=waiting\nUnitFileState=enabled\n")
                raise AssertionError("unexpected systemctl command")

            with patch.object(producer, "run", systemctl_fixture), \
                 patch.object(producer, "notice", return_value={
                     "status": "ok", "no_send": True, "recent_7d_covered": True
                 }):
                payload = (json.dumps(producer.collect(role), ensure_ascii=False,
                                      indent=2) + "\n").encode("utf-8")
            destination = root / "status.json"
            producer.atomic_bytes(destination, payload)
            expected_remote = f"{producer.REMOTE}:BidServerStatus-{role}/status.json"
            cloud = {}

            def rclone_fixture(command, timeout=15, env=None):
                if "listremotes" in command:
                    return 0, b"bid-status-onedrive: onedrive\n"
                self.assertIn(expected_remote, command)
                if "copyto" in command:
                    cloud["bytes"] = destination.read_bytes()
                    return 0, b""
                if "cat" in command:
                    return 0, cloud["bytes"]
                raise AssertionError("unexpected rclone command")

            with patch.object(producer, "BASE", root), \
                 patch.object(producer, "run_bytes", rclone_fixture), \
                 contextlib.redirect_stdout(io.StringIO()):
                rc = producer.publish(args, destination, payload, uuid.uuid4().hex)
            self.assertEqual(rc, 0)
            receipt = (root / "publication.json").read_bytes()
            self.assertEqual(json.loads(receipt)["sha256"],
                             hashlib.sha256(cloud["bytes"]).hexdigest())

            now = dt.datetime.now(dt.timezone.utc)
            binding = reader.Binding(role, "fixture-drive", "fixture-app",
                                     "fixture-folder-" + role, "fixture-file-" + role)
            base = "/drives/fixture-drive/items/"
            folder = {
                "id": binding.parent_id, "name": "BidServerStatus-" + role,
                "folder": {}, "eTag": "folder-tag",
                "parentReference": {"id": binding.app_root_id, "driveId": binding.drive_id},
            }
            item = {
                "id": binding.file_id, "name": "status.json",
                "file": {}, "eTag": "file-tag", "size": len(payload),
                "lastModifiedDateTime": now.isoformat(),
                "parentReference": {"id": binding.parent_id, "driveId": binding.drive_id},
            }

            def graph_fixture(path, *, timeout, max_bytes):
                if path == base + binding.parent_id + reader.SELECT:
                    return json.dumps(folder).encode()
                if path == base + binding.file_id + reader.SELECT:
                    return json.dumps(item).encode()
                if path == base + binding.file_id + "/content":
                    return cloud["bytes"]
                raise AssertionError("unexpected Graph GET")

            assessment = reader.bound_read(binding, graph_fixture)
            self.assertEqual(assessment.state, "FRESH", assessment.reason)
            observation = readiness.Observation(binding.file_id, binding.parent_id,
                                                "status.json", now, dt.datetime.now(dt.timezone.utc),
                                                cloud["bytes"])
            matched = readiness.match_publication(
                observation, receipt, role=role, file_id=binding.file_id,
                parent_id=binding.parent_id, now=observation.read_at)
            self.assertEqual(matched.state, "MATCHED", matched.reason)

            # A JSON-equivalent body changed by one or more whitespace bytes
            # is still not the original publisher output.
            altered = readiness.Observation(binding.file_id, binding.parent_id,
                                            "status.json", now, observation.read_at,
                                            cloud["bytes"].rstrip())
            mismatch = readiness.match_publication(
                altered, receipt, role=role, file_id=binding.file_id,
                parent_id=binding.parent_id, now=observation.read_at)
            self.assertEqual(mismatch.state, "UNVERIFIED")
            self.assertEqual(mismatch.reason, "receipt_hash_mismatch")

            # The same payload must not be accepted as the other server.
            other = "B" if role == "A" else "A"
            wrong_role = readiness.match_publication(
                observation, receipt, role=other, file_id=binding.file_id,
                parent_id=binding.parent_id, now=observation.read_at)
            self.assertEqual(wrong_role.state, "UNVERIFIED")

    def test_role_a(self):
        self.exercise_role("A")

    def test_role_b(self):
        self.exercise_role("B")


if __name__ == "__main__":
    unittest.main()
