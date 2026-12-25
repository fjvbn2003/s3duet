"""A disposable RustFS pair with conditional writes and paginated S3 listings."""

import hashlib
import http.client
import json
import runpy
import secrets
import time
from contextlib import ExitStack
from datetime import datetime, timezone
from urllib.parse import quote

from runtime import TOOL, command, instance, report

BUCKET = "/test-archive"
sign = runpy.run_path(str(TOOL))["sign"]


def settings(seed, side):
    opts = ["--tmpfs", "/data:rw,mode=1777,size=256m"]
    env = dict(
        RUSTFS_ACCESS_KEY="test" + seed[:8] + side,
        RUSTFS_SECRET_KEY=seed + side,
        RUSTFS_CONSOLE_ENABLE="false",
        RUSTFS_VOLUMES="/data",
    )
    return opts, [], env


def service(host, access, secret):
    def call(method, key=None, body=b"", headers=None, expected=200):
        if method == "GET" and key is None:
            path = "/"
        else:
            path = BUCKET if key is None else BUCKET + "/" + quote(key, safe="/")
        now = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        signed = sign(
            method,
            path,
            {"Host": host, **(headers or {})},
            hashlib.sha256(body).hexdigest(),
            (access, secret, None, "us-east-1"),
            now,
        )
        conn = http.client.HTTPConnection(host, timeout=10)
        try:
            conn.request(method, path, body if method == "PUT" else None, signed)
            with conn.getresponse() as response:
                data = response.read()
                if path == "/" and response.status == 503:
                    raise ConnectionError("object store starting")
                if response.status != expected:
                    raise RuntimeError(
                        "expected HTTP %d for %s, got %d" % (expected, method, response.status)
                    )
                return data, response.getheader("x-amz-meta-label")
        finally:
            conn.close()

    return call


def exercise(a, b, seed, *, stop_source=None):
    env = {}
    clients = []
    for side, host in (("a", a), ("b", b)):
        params = settings(seed, side)[2]
        access, secret = params["RUSTFS_ACCESS_KEY"], params["RUSTFS_SECRET_KEY"]
        prefix = "S3DUET_" + side.upper() + "_"
        env.update({prefix + "ACCESS_KEY_ID": access, prefix + "SECRET_ACCESS_KEY": secret})
        client = service(host, access, secret)
        clients.append(client)
        for _ in range(120):
            try:
                client("GET")
                break
            except (OSError, http.client.HTTPException):
                time.sleep(0.25)
        else:
            raise RuntimeError("object store did not start")
        client("PUT")
    src, dst = clients
    test_key = "outside/conditional"
    dst("PUT", test_key, b"existing")
    dst("PUT", test_key, b"racing", {"If-None-Match": "*"}, expected=412)
    assert dst("GET", test_key)[0] == b"existing"
    dst("GET", test_key, headers={"If-Match": '"00000000000000000000000000000000"'}, expected=412)
    values = {
        "data/space name": b"alpha",
        "data/space+name": b"beta",
        "data/percent%2Fname": b"literal",
        "data/배송 + label/No.\u202f1 #&.bin": bytes(range(256)) * 5000,
        "data/zero": b"",
    }
    selected = {"x-amz-meta-label": "trial", "Content-Type": "application/octet-stream"}
    for key, value in values.items():
        src("PUT", key, value, selected)
    args = [
        "http://" + a + BUCKET,
        "http://" + b + BUCKET,
        "--prefix",
        "data/",
        "--page-size",
        "2",
        "--allow-http",
    ]

    def plan(status=0):
        return report("plan", *args, env=env, status=status)

    def apply(p, status=0):
        command(
            "apply", *args, "--conditional-writes", "--approve", p["approval"], env=env, status=status
        )

    first = plan()
    assert first["metrics"]["pending_objects"] == len(values)
    # Someone created a matching object between review and apply.
    key = next(iter(values))
    dst("PUT", key, values[key], selected)
    apply(first, 1)
    dst("GET", "data/zero", expected=404)
    pending = plan()
    assert pending["metrics"]["pending_objects"] == len(values) - 1
    apply(pending)
    for key, data in values.items():
        assert dst("GET", key) == (data, "trial")
    assert dst("GET", test_key)[0] == b"existing"
    command("verify", *args, env=env)
    verified = report("check", *args, env=env)
    assert verified["healthy"] and plan()["changes"] == []
    src("DELETE", "data/zero", expected=204)
    keep = plan()
    assert keep["metrics"]["retained_objects"] == 1
    apply(keep)
    assert dst("GET", "data/zero")[0] == b""
    src("PUT", "data/space name", b"other", selected)
    src("PUT", "data/would-copy", b"stop")
    rejected = plan(1)
    assert rejected["blocked"] and rejected["metrics"]["conflicting_objects"] == 1
    apply(keep, 1)
    assert dst("GET", "data/space name")[0] == b"alpha"
    dst("GET", "data/would-copy", expected=404)
    final = report("check", *args, env=env, status=1)
    assert set(final["reasons"]) == {"conflicting_objects", "pending_objects", "retained_objects"}
    assert "standby_sha256" not in rejected
    assert first["standby_sha256"] == pending["standby_sha256"] == keep["standby_sha256"]
    if stop_source:
        stop_source()
    standby = {k: v for k, v in env.items() if k.startswith("S3DUET_B_")}

    def audit(status=0):
        return report(
            "audit", *args[1:], "--expect-sha256", pending["standby_sha256"], env=standby, status=status
        )

    receipt = audit()
    assert receipt["verified"] and receipt["metrics"]["objects"] == len(values)
    dst("PUT", "data/space name", b"alpha", {**selected, "x-amz-meta-label": "changed"})
    assert not audit(1)["verified"]
    dst("PUT", "data/space name", b"alpha", selected)
    assert audit()["verified"]
    dst("DELETE", "data/zero", expected=204)
    assert not audit(1)["verified"]
    return dict(
        audit_without_source=receipt,
        source_stopped=bool(stop_source),
        changed_metadata_rejected=True,
        lost_empty_object_rejected=True,
        verified=verified,
        conflicted=final,
        conditional_put_rejected=412,
        etag_mismatch_rejected=412,
        stale_plan_no_writes=True,
        retained_deleted_source_object=True,
        unrelated_create_blocked=True,
        verified_keys=len(values),
        page_size=2,
        checked_custom_metadata=True,
        checked_non_ascii_and_literal_escapes=True,
    )


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("do not run with optimized Python")
    seed = secrets.token_hex(24)
    with instance(*settings(seed, "b")) as b, ExitStack() as source:
        a = source.enter_context(instance(*settings(seed, "a")))
        print(json.dumps(exercise(a, b, seed, stop_source=source.close), sort_keys=True))
