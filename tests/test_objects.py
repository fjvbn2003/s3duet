"""Exercise the API contract, including changes between review and PUT."""

import base64
import hashlib
import json
import os
import runpy
import signal
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlsplit
from xml.sax.saxutils import escape

from runtime import TOOL, command, report

CREDS = {
    "S3DUET_" + n + "_" + k: v + n
    for n in "AB"
    for k, v in (
        ("ACCESS_KEY_ID", "identity-"),
        ("SECRET_ACCESS_KEY", "secret-for-"),
        ("SESSION_TOKEN", "session-of-"),
    )
}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def etag(data):
    return '"' + sha(data)[:32] + '-2"'


class Signing(unittest.TestCase):
    def test_botocore_reference_vectors(self):
        # Independently produced with botocore.auth.S3SigV4Auth 1.42.97 and synthetic credentials.
        sign = runpy.run_path(str(TOOL))["sign"]
        creds = ("example-id", "example-signing-key", "example-temporary-token", "ap-northeast-2")
        host = {"Host": "storage.example.org:9443"}
        stamp = "20250203T040506Z"
        get = sign(
            "GET",
            "/test-archive?encoding-type=url&list-type=2&max-keys=100&prefix=a%2Bb%2F",
            host,
            sha(b""),
            creds,
            stamp,
        )
        self.assertEqual(
            get["authorization"].split("Signature=")[1],
            "c22e7642a27b60c1e45c51553f2831e7563c2a51ce77adbbc6c110cab15a256a",
        )
        headers = {**host, "If-None-Match": "*", "Content-Type": "text/plain", "X-Amz-Meta-Sample": "a b"}
        put = sign("PUT", "/test-archive/foo/%ED%95%9C%20x%2B%2520", headers, sha(b"body"), creds, stamp)
        self.assertEqual(
            put["authorization"].split("Signature=")[1],
            "de2e3ada2518ae38a9de9d9833ecb7773b640ddc51580b25e2abc69a9bdfaa0d",
        )


class S3(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, code, data=b"", headers=None):
        self.send_response(code)
        self.send_header("Content-Length", str(len(data)))
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        if data and data == self.server.hold:
            self.wfile.write(data[:1])
            self.server.holding.set()
            self.server.release.wait(30)
            return
        self.wfile.write(data)

    def listing(self, query):
        s = self.server
        s.pages += 1
        if s.xml is not None:
            return self.reply(200, s.xml)
        prefix = query.get("prefix", [""])[0]
        keys = sorted(k for k in s.objects if k.startswith(prefix))
        offset = int(query.get("continuation-token", ["0"])[0].split(":")[0])
        rows = keys[offset : offset + int(query["max-keys"][0])]
        last = offset + len(rows)
        more = last < len(keys)
        body = (
            '<ListBucketResult xmlns="http://s3.amazonaws.com/doc/2006-03-01/"><Name>test-archive</Name>'
        )
        body += (
            "<Prefix>"
            + quote(prefix)
            + "</Prefix><EncodingType>url</EncodingType><KeyCount>"
            + str(len(rows))
            + "</KeyCount>"
        )
        for k in rows:
            data = s.objects[k]
            body += (
                "<Contents><Key>"
                + quote(k)
                + "</Key><Size>%d</Size><ETag>%s</ETag></Contents>" % (len(data), escape(etag(data)))
            )
        body += "<IsTruncated>" + str(more).lower() + "</IsTruncated>"
        if more:
            body += "<NextContinuationToken>" + str(last) + ":token+/=</NextContinuationToken>"
        self.reply(200, (body + "</ListBucketResult>").encode())

    def do_GET(self):
        s = self.server
        s.auth.append(self.headers.get("Authorization", ""))
        u = urlsplit(self.path)
        if u.path in ("/test-archive", "/test-archive/"):
            return self.listing(parse_qs(u.query))
        key = unquote(u.path[len("/test-archive/") :])
        s.reads.append(key)
        if s.redirect:
            return self.reply(307, headers={"Location": s.redirect})
        if key not in s.objects:
            return self.reply(404)
        body = s.objects[key]
        if self.headers.get("If-Match") != etag(body) or s.condition_fail:
            return self.reply(412)
        headers = {"ETag": etag(body), "Content-Type": "text/plain", "x-amz-meta-sample": s.metadata}
        if key in s.labels:
            headers["x-amz-meta-label"] = s.labels[key]
        headers.update(s.extra_headers)
        if s.checksum:
            headers["x-amz-checksum-sha256"] = base64.b64encode(bytes(32)).decode()
        self.reply(200, body[:-1] if s.short else body, headers)
        if s.changing:
            s.objects["new"] = b"new"

    def do_PUT(self):
        s = self.server
        key = unquote(urlsplit(self.path).path[len("/test-archive/") :])
        body = self.rfile.read(int(self.headers["Content-Length"]))
        s.writes.append(key)
        if s.race:
            s.objects[key] = b"intervening"
        if self.headers.get("If-None-Match") != "*" or key in s.objects:
            return self.reply(412)
        if self.headers.get("x-amz-content-sha256") != sha(body):
            return self.reply(400)
        if self.headers.get("x-amz-meta-sample") != s.metadata:
            return self.reply(400)
        if self.headers.get("x-amz-meta-label") is not None:
            s.labels[key] = self.headers["x-amz-meta-label"]
        s.objects[key] = b"corrupt" if s.corrupt else body
        self.reply(200, headers={"ETag": etag(body)})


def start_peer(on_cleanup):
    r = ThreadingHTTPServer(("127.0.0.1", 0), S3)
    r.writes = []
    r.reads = []
    r.auth = []
    r.pages = 0
    r.xml = r.redirect = r.hold = None
    r.race = r.changing = r.corrupt = r.short = r.condition_fail = r.checksum = False
    r.labels = {}
    r.extra_headers = {}
    r.metadata = "private-metadata"
    r.objects = {}
    r.url = "http://127.0.0.1:%d/test-archive" % r.server_port
    on_cleanup(r.server_close)
    threading.Thread(target=r.serve_forever, args=(0.01,), daemon=True).start()
    on_cleanup(r.shutdown)
    return r


class Objects(unittest.TestCase):
    def setUp(self):
        self.a, self.b = start_peer(self.addCleanup), start_peer(self.addCleanup)
        self.key = "logs/한 글 +%2F?#"
        self.a.objects[self.key] = b"first"
        self.args = [self.a.url, self.b.url]

    def plan(self, *opts, status=0):
        return report("plan", *self.args, *opts, env=CREDS, status=status)

    def apply(self, approved, *opts, status=0):
        command(
            "apply",
            *self.args,
            *opts,
            "--conditional-writes",
            "--approve",
            approved,
            env=CREDS,
            status=status,
        )

    def test_copy_and_verify_the_bytes_then_repeat(self):
        p = self.plan()
        self.assertEqual(p["changes"][0]["key"], self.key)
        self.assertEqual(p["changes"][0]["sha256"], sha(b"first"))
        self.assertEqual(self.a.writes + self.b.writes, [])
        self.apply(p["approval"])
        self.assertEqual(self.a.objects, self.b.objects)
        self.assertEqual(self.plan()["changes"], [])
        self.apply(self.plan()["approval"])
        self.assertEqual(self.b.writes, [self.key])
        command("verify", *self.args, env=CREDS)
        self.assertTrue(report("check", *self.args, env=CREDS)["healthy"])

    def test_zero_bytes_unicode_pagination_and_prefix_scope(self):
        self.a.objects.update(
            {"outside": b"no", "logs/a+b": b"", "logs/a b": b"same", "logs/a%2Fb": b"slash"}
        )
        p = self.plan("--page-size", 1, "--prefix", "logs/")
        self.assertEqual(len(p["changes"]), 4)
        self.assertEqual(p["approval"], self.plan("--prefix", "logs/")["approval"])
        self.apply(p["approval"], "--prefix", "logs/")
        self.assertNotIn("outside", self.b.objects)
        self.assertEqual(self.b.objects["logs/a+b"], b"")
        self.assertGreaterEqual(self.a.pages, 4)

    def test_target_only_objects_are_preserved_and_reported(self):
        self.b.objects["old"] = b"keep me"
        p = self.plan()
        self.apply(p["approval"])
        self.assertEqual(self.b.objects["old"], b"keep me")
        self.assertEqual(
            report("check", *self.args, env=CREDS, status=1)["reasons"], ["retained_objects"]
        )

    def test_conflict_blocks_whole_batch_even_for_a_same_length_change(self):
        self.b.objects[self.key] = b"other"
        self.a.objects["extra"] = b"extra"
        p = self.plan(status=1)
        self.assertTrue(p["blocked"])
        self.assertNotIn("approval", p)
        self.apply("0" * 64, status=1)
        self.assertEqual(self.b.writes, [])

    def test_different_metadata_requires_a_decision(self):
        self.b.objects = self.a.objects.copy()
        self.b.metadata = "changed"
        self.assertTrue(self.plan(status=1)["blocked"])

    def test_missing_metadata_blocks_the_entire_copy_before_any_put(self):
        self.a.objects["logs/new"] = b"another body"
        p = self.plan()
        self.a.extra_headers = {"X-Amz-Missing-Meta": "1"}
        self.assertEqual(command("plan", *self.args, "--json", env=CREDS, status=1), "")
        self.apply(p["approval"], status=1)
        self.assertEqual(self.b.writes, [])
        self.assertEqual(self.b.objects, {})

    def test_incomplete_retained_object_stops_a_pending_copy(self):
        self.b.objects["logs/retained"] = b"keep"
        p = self.plan()
        self.assertEqual(p["metrics"]["pending_objects"], 1)
        self.assertEqual(p["metrics"]["retained_objects"], 1)
        self.b.extra_headers = {"x-amz-missing-meta": "1"}
        self.apply(p["approval"], status=1)
        self.assertEqual(self.b.writes, [])
        self.assertEqual(self.b.objects, {"logs/retained": b"keep"})

    def test_missing_metadata_is_not_a_verified_standby(self):
        self.b.objects.update(self.a.objects)
        p = self.plan()
        self.b.extra_headers = {"x-amz-missing-meta": "2"}
        command("verify", *self.args, env=CREDS, status=1)
        offline = {k: v for k, v in CREDS.items() if k.startswith("S3DUET_B_")}
        before = list(self.a.reads)
        result = command(
            "audit", self.b.url, "--expect-sha256", p["standby_sha256"], "--json", env=offline, status=1
        )
        self.assertEqual(result, "")
        self.assertEqual(self.a.reads, before)
        self.assertEqual(self.b.writes, [])

    def test_missing_metadata_on_readback_refuses_success_after_put(self):
        p = self.plan()
        self.b.extra_headers = {"x-amz-missing-meta": "1"}
        self.apply(p["approval"], status=1)
        self.assertEqual(self.b.writes, [self.key])
        self.assertEqual(self.b.objects, self.a.objects)
        self.b.extra_headers.clear()
        self.assertEqual(self.plan()["changes"], [])

    def test_missing_metadata_reason_is_bounded_and_identifies_the_side(self):
        self.b.objects.update(self.a.objects)
        for peer, reason in ((self.a, "source_invalid"), (self.b, "target_invalid")):
            for fields in (
                {"X-AmZ-MiSsInG-MeTa": "1"},
                {"x-amz-missing-meta": "-1"},
                {"x-amz-missing-meta": "private-value"},
                {"x-amz-missing-meta": ""},
                {"x-amz-missing-meta": "0, 0"},
                {"x-amz-missing-meta": "0", "X-Amz-Missing-Meta": "0"},
            ):
                with self.subTest(reason=reason, fields=fields):
                    peer.extra_headers = fields
                    row = report("check", *self.args, env=CREDS, status=1)
                    self.assertFalse(row["healthy"])
                    self.assertEqual(row["reasons"], [reason])
                    self.assertNotIn("private-value", json.dumps(row))
                    self.assertNotIn("logs/", json.dumps(row))
            peer.extra_headers = {"x-amz-missing-meta": "1"}
            output = command("check", *self.args, "--prometheus", env=CREDS, status=1)
            self.assertIn("s3duet_healthy 0", output)
            self.assertIn('s3duet_fault{reason="%s"} 1' % reason, output)
            peer.extra_headers.clear()

    def test_zero_missing_metadata_preserves_approvals_and_checkpoints(self):
        p = self.plan()
        self.a.extra_headers = {"X-Amz-Missing-Meta": "0"}
        self.assertEqual(self.plan(), p)
        self.apply(p["approval"])
        self.b.extra_headers = {"x-amz-missing-meta": "0"}
        self.assertEqual(self.plan()["standby_sha256"], p["standby_sha256"])
        command("verify", *self.args, env=CREDS)
        self.assertTrue(report("check", *self.args, env=CREDS)["healthy"])

    def test_stale_source_target_or_prefix_is_rejected(self):
        plan = self.plan()
        self.apply(plan["approval"], "--prefix", "logs/", status=1)
        self.a.objects[self.key] = b"moved"
        self.apply(plan["approval"], status=1)
        current = self.plan()
        self.b.objects["new"] = b"new"
        self.apply(current["approval"], status=1)
        self.assertEqual(self.b.writes, [])

    def test_concurrent_writer_wins_and_is_never_overwritten(self):
        self.b.race = True
        self.apply(self.plan()["approval"], status=1)
        self.assertEqual(self.b.objects[self.key], b"intervening")
        self.assertEqual(self.b.writes, [self.key])

    def test_successful_put_is_checked_by_reading_it_back(self):
        self.b.corrupt = True
        self.apply(self.plan()["approval"], status=1)
        self.assertEqual(self.b.writes, [self.key])
        self.assertIn(self.key, self.b.reads)

    def test_oversized_plan_refused_before_downloading_any_body(self):
        self.a.objects["x"] = b"x"
        for opts in (["--max-objects", "1"], ["--max-bytes", "5"]):
            command("plan", *self.args, *opts, env=CREDS, status=1)
        self.assertEqual(self.a.reads + self.b.reads, [])

    def test_missing_context_and_short_reads_are_never_treated_as_success(self):
        for option in ("short", "condition_fail", "checksum", "changing"):
            setattr(self.a, option, True)
            with self.subTest(option=option):
                command("plan", *self.args, env=CREDS, status=1)
            setattr(self.a, option, False)
        self.assertEqual(self.b.writes, [])

    def test_redirects_and_embedded_credentials_rejected(self):
        self.a.redirect = self.b.url + "/leak"
        command("plan", *self.args, env=CREDS, status=1)
        self.assertNotIn("leak", self.b.reads)
        self.assertTrue(all("identity-A" in v for v in self.a.auth))
        self.assertTrue(all("identity-B" in v for v in self.b.auth))
        command("plan", "https://user:fake@example.invalid/data", self.b.url, env=CREDS, status=2)

    def test_ambiguous_or_out_of_scope_keys_are_refused(self):
        for key in [
            "../elsewhere",
            "logs/./name",
            "logs/back\\slash",
            "logs/\x00bad",
            "logs/line\nbreak",
            "logs/\x1b[31m",
            "logs/\x7f",
            "logs/\x85",
        ]:
            self.a.objects = {"logs/fine": b"ok", key: b"bad"}
            with self.subTest(key=key):
                # Name the key, escaped, so that an operator can find it.
                with self.assertRaises(RuntimeError) as failure:
                    command("plan", *self.args, env=CREDS)
                self.assertIn(json.dumps(key), str(failure.exception))
        self.assertEqual(self.a.reads, [])
        command("plan", *self.args, "--prefix", "logs/\x1b", env=CREDS, status=2)
        broken = b"\xff".decode("utf-8", "surrogateescape")
        command("plan", *self.args, "--prefix", broken, env=CREDS, status=2)

    def test_unicode_spaces_joined_emoji_and_format_characters_are_copied(self):
        names = [
            "Screenshot 9.41\u202fAM.png",
            "a\u00a0b",
            "\u65e5\u3000\u672c.txt",
            "\U0001f468\u200d\U0001f4bb.txt",
            "\u202eright-to-left",
            "line\u2028separator",
            "unassigned \U0001fbff",
        ]
        self.a.objects = {"logs/" + name: name.encode() for name in names}
        p = self.plan("--page-size", 2, "--prefix", "logs/")
        self.assertEqual(sorted(x["key"] for x in p["changes"]), sorted(self.a.objects))
        self.apply(p["approval"], "--prefix", "logs/")
        self.assertEqual(self.a.objects, self.b.objects)
        command("verify", *self.args, env=CREDS)
        audit = ["audit", self.b.url, "--prefix", "logs/", "--expect-sha256", p["standby_sha256"]]
        self.assertTrue(report(*audit, env=CREDS)["verified"])
        # Terminal output stays escaped.
        self.b.objects.clear()
        self.assertTrue(command("plan", *self.args, env=CREDS).isascii())

    def test_xml_requires_complete_unambiguous_pages(self):
        base = b"<ListBucketResult><Name>test-archive</Name><EncodingType>url</EncodingType><KeyCount>0</KeyCount><IsTruncated>false</IsTruncated></ListBucketResult>"
        for data in (
            b"<ListBucketResult/>",
            base.replace(b"false", b"true"),
            base.replace(b"0<", b"1<"),
            b"<!DOCTYPE ListBucketResult>" + base,
            base.replace(b"true", b"false").replace(b">url<", b">none<"),
            base.replace(b"test-archive", b"wrong"),
        ):
            self.a.xml = data
            with self.subTest(data=data):
                command("plan", *self.args, env=CREDS, status=1)

    def test_bounded_monitoring_and_no_secrets_in_plan(self):
        r = report("check", *self.args, status=1, env=CREDS)
        self.assertEqual(r["reasons"], ["pending_objects"])
        output = command("check", *self.args, "--prometheus", status=1, env=CREDS)
        self.assertIn("s3duet_healthy 0", output)
        self.assertNotIn("logs/", output + json.dumps(r))
        for secret in ["private-metadata", "first", "identity-", "secret-for-", "session-of-"]:
            self.assertNotIn(secret, json.dumps(self.plan()) + output)

    def test_authentication_and_explicit_conditional_write_support_are_required(self):
        command("plan", *self.args, status=2)
        command("plan", *self.args, env=dict(CREDS, S3DUET_A_REGION="bad region"), status=2)
        command("apply", *self.args, "--approve", "a" * 64, env=CREDS, status=2)
        command("plan", self.a.url, self.a.url, env=CREDS, status=2)
        command("plan", self.a.url, "http://example.invalid/bucket", env=CREDS, status=2)
        self.assertEqual(self.a.reads + self.b.writes, [])

    def test_standby_audit_needs_no_source_and_includes_retained_objects(self):
        self.b.objects["logs/keep"] = b"keep"
        self.b.objects["outside"] = b"ignore"
        p = self.plan("--prefix", "logs/", "--page-size", "1")
        self.assertNotEqual(p["standby_sha256"], p["approval"])
        self.apply(p["approval"], "--prefix", "logs/")
        self.assertEqual(self.plan("--prefix", "logs/")["standby_sha256"], p["standby_sha256"])
        offline = {k: v for k, v in CREDS.items() if k.startswith("S3DUET_B_")}

        def inspect(status=0, prefix="logs/"):
            return report(
                "audit",
                self.b.url,
                "--expect-sha256",
                p["standby_sha256"],
                "--prefix",
                prefix,
                env=offline,
                status=status,
            )

        before = (self.a.pages, len(self.a.reads), len(self.b.writes))
        receipt = inspect()
        self.assertTrue(receipt["verified"])
        self.assertEqual(receipt["metrics"], {"objects": 2, "bytes": 9})
        self.assertNotIn("keep", str(receipt))
        self.assertNotIn("private-metadata", str(receipt))
        self.b.objects.pop("outside")
        self.assertTrue(inspect()["verified"])
        self.assertFalse(inspect(1, prefix="")["verified"])
        self.b.metadata = "replaced"
        self.assertFalse(inspect(1)["verified"])
        self.b.metadata = "private-metadata"
        self.b.objects[self.key] = b"other"
        self.assertFalse(inspect(1)["verified"])
        self.b.objects[self.key] = b"first"
        self.b.objects["logs/extra"] = b"more"
        self.assertFalse(inspect(1)["verified"])
        self.b.objects.pop("logs/extra")
        self.b.objects.pop("logs/keep")
        self.assertFalse(inspect(1)["verified"])
        self.assertEqual(before, (self.a.pages, len(self.a.reads), len(self.b.writes)))

    def test_compare_the_same_28_bytes_with_the_reviewed_checkpoint(self):
        """Replay the five states from the independent two-guest trial on loopback."""
        trial = json.loads((Path(__file__).parent / "ubuntu" / "invoice.json").read_bytes())
        self.assertEqual((trial["guests"], trial["observer"], trial["transport"]), (2, "b", "WireGuard"))
        result = trial["result"]
        key, marker = "daily/invoice-43.json", "daily/closed"
        self.assertEqual((result["key"], result["marker"]), (key, marker))
        body = b'{"invoice":43,"amount":700}\n'
        self.assertEqual(len(body), 28)
        self.a.objects = {key: body, marker: b""}
        self.a.labels[key] = "store-7"
        options = ["--prefix", "daily/", "--page-size", "1"]
        p = self.plan(*options)
        self.apply(p["approval"], *options)
        self.assertEqual(self.b.labels, {key: "store-7"})
        saved = ["audit", self.b.url, *options, "--expect-sha256", p["standby_sha256"]]
        offline = {k: v for k, v in CREDS.items() if k.startswith("S3DUET_B_")}
        stages = []

        def inspect(name, equal, matches):
            command("verify", *self.args, *options, env=CREDS, status=0 if equal else 1)
            before = len(self.a.reads)
            receipt = report(*saved, env=offline, status=0 if matches else 1)
            self.assertEqual(len(self.a.reads), before)
            self.assertIs(receipt["verified"], matches)
            self.assertEqual(self.a.objects, self.b.objects)
            self.assertEqual(self.b.objects[key], body)
            stages.append(
                dict(
                    stage=name,
                    source=self.a.labels[key],
                    standby=self.b.labels[key],
                    close_marker=marker in self.b.objects,
                    equal=equal,
                    saved_match=matches,
                    **receipt["metrics"],
                )
            )

        inspect("reviewed", True, True)
        self.b.labels[key] = "store-9"
        inspect("standby_changed", False, False)
        self.a.labels[key] = "store-9"
        inspect("both_changed", True, False)
        self.a.labels[key] = self.b.labels[key] = "store-7"
        inspect("restored", True, True)
        for peer in (self.a, self.b):
            del peer.objects[marker]
        inspect("empty_marker_lost", True, False)
        self.assertEqual(stages, result["stages"])

    def test_audit_detects_equal_loss_and_refuses_invalid_evidence(self):
        p = self.plan()
        self.apply(p["approval"])
        digest = p["standby_sha256"]
        self.a.objects.clear()
        self.b.objects.clear()
        command("verify", *self.args, env=CREDS)
        self.assertFalse(
            report("audit", self.b.url, "--expect-sha256", digest, env=CREDS, status=1)["verified"]
        )
        other = start_peer(self.addCleanup)
        other.objects[self.key] = b"first"
        self.assertFalse(
            report("audit", other.url, "--expect-sha256", digest, env=CREDS, status=1)["verified"]
        )
        other.short = True
        self.assertFalse(command("audit", other.url, "--expect-sha256", digest, env=CREDS, status=1))
        for value in ("", "x" * 64, "a" * 63, "f" * 65):
            command("audit", self.b.url, "--expect-sha256", value, env=CREDS, status=2)
        command("audit", self.b.url, env=CREDS, status=2)

    def test_a_conflict_yields_no_standby_digest(self):
        self.b.objects[self.key] = b"conflict"
        self.assertNotIn("standby_sha256", self.plan(status=1))

    def stop(self, peer, key, place, args, signum, reader=True):
        """Send a signal while the command holds a private copy and waits for the rest of one body."""
        peer.hold, peer.holding, peer.release = key, threading.Event(), threading.Event()
        self.addCleanup(peer.release.set)
        with subprocess.Popen(
            [sys.executable, str(TOOL), *map(str, args)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=dict(os.environ, TMPDIR=str(place), **CREDS),
        ) as p:
            self.assertTrue(peer.holding.wait(15), "the transfer did not start")
            self.assertEqual(len(list(place.iterdir())), 1)
            if not reader:
                p.stderr.close()
            p.send_signal(signum)
            p.send_signal(signal.SIGTERM)  # a second signal must not interrupt the cleanup
            self.assertIn(p.wait(timeout=10), (-signum, -signal.SIGTERM))
            errors = p.stderr.read() if reader else None
        peer.hold = None
        peer.release.set()
        if reader:
            self.assertIn(b"stopped by a signal", errors)
            self.assertNotIn(b"Traceback", errors)
        self.assertEqual(list(place.iterdir()), [])

    def test_stop_signals_remove_the_private_copy(self):
        self.a.objects["logs/z"] = b"last one"
        apply = ["apply", *self.args, "--conditional-writes", "--approve", self.plan()["approval"]]
        with tempfile.TemporaryDirectory() as directory:
            for signum in (signal.SIGTERM, signal.SIGHUP):
                with self.subTest(signal=signum):
                    self.stop(self.a, b"last one", Path(directory), apply, signum)
            # The terminal is gone after SIGHUP, so the message cannot be written.
            self.stop(self.a, b"last one", Path(directory), apply, signal.SIGHUP, False)
        self.assertEqual(self.b.writes, [])
        self.apply(self.plan()["approval"])

    def test_a_signal_ignored_by_the_caller_stays_ignored(self):
        code = (
            "import os, runpy, signal, sys\n"
            "m = runpy.run_path(sys.argv[1])\n"
            "g = m['main'].__globals__\n"
            "g['perform'] = lambda *args: [os.kill(os.getpid(), x) for x in m['STOP_SIGNALS']] and 0\n"
            "sys.argv = sys.argv[1:]\n"
            "sys.exit(m['main']())\n"
        )

        def ignore():
            for name in (signal.SIGTERM, signal.SIGHUP):
                signal.signal(name, signal.SIG_IGN)

        call = [sys.executable, "-c", code, str(TOOL), "apply", *self.args, "--approve", "a" * 64, "--conditional-writes"]
        p = subprocess.run(call, capture_output=True, preexec_fn=ignore, timeout=8, env=dict(os.environ, **CREDS))
        self.assertEqual((p.returncode, p.stderr), (0, b""))
