"""Compare three rclone policies with an approved s3duet copy on scratch stores."""

import http.client
import json
import os
import re
import secrets
import shutil
import subprocess
import tempfile
import time

from integration import BUCKET, service, settings
from runtime import IMAGE, command, instance, report


def local_env(home, hosts, seed):
    if len(hosts) != 2 or len(set(hosts)) != 2:
        raise ValueError("expected separate test endpoints")
    clean = {"HOME": home, "TMPDIR": home}
    for name, side, host in zip(("LEFT", "RIGHT"), ("a", "b"), hosts):
        if not re.fullmatch(r"127\.0\.0\.1:[1-9][0-9]{0,4}", host) or int(host.split(":")[1]) > 65535:
            raise ValueError("expected a loopback test port")
        fresh = settings(seed, side)[2]
        fields = dict(
            TYPE="s3",
            PROVIDER="Other",
            REGION="us-east-1",
            FORCE_PATH_STYLE="true",
            ENDPOINT="http://" + host,
            ACCESS_KEY_ID=fresh["RUSTFS_ACCESS_KEY"],
            SECRET_ACCESS_KEY=fresh["RUSTFS_SECRET_KEY"],
        )
        clean.update({"RCLONE_CONFIG_" + name + "_" + k: v for k, v in fields.items()})
    return clean


def check_outcome(mode, status, message):
    if mode == "immutable" and status > 0 and "immutable file modified" in message.lower():
        return
    if mode in ("copy", "sync") and status == 0:
        return
    raise RuntimeError(f"unexpected rclone result in {mode} (exit {status})")


def run_pair(binary, home, a, b, seed):
    env = local_env(home, [a, b], seed)
    creds = {}
    stores = []
    for name, side, host in (("LEFT", "A", a), ("RIGHT", "B", b)):
        access, secret = [
            env["RCLONE_CONFIG_" + name + "_" + field] for field in ("ACCESS_KEY_ID", "SECRET_ACCESS_KEY")
        ]
        creds[f"S3DUET_{side}_ACCESS_KEY_ID"] = access
        creds[f"S3DUET_{side}_SECRET_ACCESS_KEY"] = secret
        client = service(host, access, secret)
        for _ in range(120):
            try:
                client("GET")
                break
            except (OSError, http.client.HTTPException):
                time.sleep(0.25)
        else:
            raise RuntimeError("object store did not start")
        client("PUT")
        stores.append(client)
    src, dst = stores

    def rclone(*args):
        return subprocess.run(
            [binary, "--config", os.devnull, "--retries", "1", *args],
            cwd=home,
            env=env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=60,
        )

    version = rclone("version")
    if version.returncode or not version.stdout.startswith("rclone v"):
        raise RuntimeError("cannot identify rclone")
    results = {}
    for mode in ("copy", "sync", "immutable", "duet"):
        prefix = mode + "/"
        new, target_only, shared = [prefix + key for key in ("addition", "retained", "existing")]
        src("PUT", new, b"new")
        dst("PUT", target_only, b"keep")
        dst("PUT", shared, b"old")
        args = ["http://" + a + BUCKET, "http://" + b + BUCKET, "--prefix", prefix, "--allow-http"]
        if mode == "duet":
            # Preserve an originally valid approval. A collision appears before use.
            old = report("plan", *args, env=creds)
            assert not old["blocked"] and old["metrics"]["pending_objects"] == 1
        src("PUT", shared, b"new data")
        if mode == "duet":
            conflict = report("plan", *args, env=creds, status=1)
            assert conflict["blocked"] and "approval" not in conflict
            for counter in ("conflicting_objects", "pending_objects", "retained_objects"):
                assert conflict["metrics"][counter] == 1
            command(
                "apply", *args, "--conditional-writes", "--approve", old["approval"], env=creds, status=1
            )
        else:
            # Only generated remotes. No command line arguments or user profiles
            # can supply a destination to the destructive sync in this fixture.
            folder = BUCKET.lstrip("/") + "/" + prefix
            operation = ["copy", "--immutable"] if mode == "immutable" else [mode]
            proc = rclone(*operation, "left:" + folder, "right:" + folder)
            check_outcome(mode, proc.returncode, proc.stderr)
        expected = b"new data" if mode in ("copy", "sync") else b"old"
        assert dst("GET", shared)[0] == expected
        if mode == "sync":
            dst("GET", target_only, expected=404)
        else:
            assert dst("GET", target_only)[0] == b"keep"
        if mode == "duet":
            dst("GET", new, expected=404)
        else:
            assert dst("GET", new)[0] == b"new"
        results[mode] = dict(
            existing_replaced=expected == b"new data",
            retained_extra=mode != "sync",
            added_missing=mode != "duet",
            success=mode in ("copy", "sync"),
        )
    # The operator reconciles A. A fresh approval may now add only the missing object.
    src("PUT", shared, b"old")
    allowed = report("plan", *args, env=creds)
    assert not allowed["blocked"] and allowed["metrics"]["pending_objects"] == 1
    command("apply", *args, "--conditional-writes", "--approve", allowed["approval"], env=creds)
    assert dst("GET", new)[0] == b"new"
    assert dst("GET", shared)[0] == b"old"
    assert dst("GET", target_only)[0] == b"keep"
    return dict(
        schema=1, image=IMAGE, rclone=version.stdout.splitlines()[0], results=results, approved_retry=True
    )


if __name__ == "__main__":
    executable = shutil.which("rclone")
    if not executable or not __debug__:
        raise SystemExit("Use rclone and run Python without -O.")
    seed = secrets.token_hex(24)
    with (
        tempfile.TemporaryDirectory() as tmp,
        instance(*settings(seed, "a")) as a,
        instance(*settings(seed, "b")) as b,
    ):
        print(
            json.dumps(run_pair(os.path.abspath(executable), tmp, a, b, seed), indent=2, sort_keys=True)
        )
