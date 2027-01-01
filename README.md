# s3duet

[한국어](README.ko.md) · [Illustrated drill](#one-conflict-held-the-entire-copy) · [Try locally](#keep-a-conflict-visible) · [Interactive drill](https://fjvbn2003.github.io/duet-lab/tools.html?tool=s3duet) · [Wiki](https://github.com/fjvbn2003/s3duet/wiki) · [Contribute](CONTRIBUTING.md) · [Security](SECURITY.md) · [CI](https://github.com/fjvbn2003/s3duet/actions/workflows/ci.yml)

**Fill gaps in a second S3 archive without overwriting existing keys.**

A good fit for dated exports, immutable release files and other objects
that should never change in place. Compare a prefix on two independent
services, detect conflicts by reading the payloads and add only missing
objects after review. A deletion on A leaves the copy on B intact.

[bin/s3duet](bin/s3duet) is a single Python 3.9+ file for Linux and macOS.
No daemon, SDK or cloud credentials on the command line.

## Keep a conflict visible

On `main`, choose **Code → Download ZIP** and open the extracted `s3duet-main` directory. From a clone, use the root of the same branch.

Run the real client against two temporary loopback S3 fixtures with synthetic credentials. Both sides have a different four-byte order. No container or account is needed.

```sh
python3 -B tests/demo.py
```

Expected output

```text
Local S3 fixtures. Same-size conflict blocked the full plan, 0 writes.
Reviewed only 2026/ in a new plan. Copied and verified 2026/order.
B kept 2025/order as void. The full plan is still blocked.
```

A prefix limits what you reviewed. If both years must move together, stop at the conflict and preserve both values.

[See the experiment and alternatives](https://fjvbn2003.github.io/duet-lab/cases/s3duet.html) · [Two-VM drill](tests/two-guest.json)

### One conflict held the entire copy

[![A has a new key. B received none of it because another key conflicted in the reviewed batch.](docs/recovery.svg)](https://fjvbn2003.github.io/duet-lab/flow.html?tool=s3duet&lang=en&step=1)

The local demo narrows the prefix to `2026/`. Here `rclone copy --immutable` refused an overwrite but added a new key. s3duet held the entire batch. After an error, check every key under the approved prefix on B.

[Interactive walkthrough](https://fjvbn2003.github.io/duet-lab/flow.html?tool=s3duet&lang=en&step=1) · [Watch the GIF](https://fjvbn2003.github.io/duet-lab/animations/s3duet.gif) · [Recovery checklist](https://github.com/fjvbn2003/duet-lab/wiki/Recovery-decisions)

## Which copy policy do you need?

We ran the same three-key fixture against two disposable RustFS stores.
A has a new object. B has an extra object. The shared key has different
bytes and lengths on the two sides. Each mode started with a fresh prefix.

| Operation | Replaced existing | Kept B-only | Added new key | Result |
| --- | --- | --- | --- | --- |
| [rclone copy](https://rclone.org/commands/rclone_copy/) | Yes | Yes | Yes | Completed |
| [rclone sync](https://rclone.org/commands/rclone_sync/) | Yes | No | Yes | Completed |
| [rclone copy --immutable](https://rclone.org/docs/#immutable) | No | Yes | Yes | Reported conflict |
| s3duet with the earlier approval | No | Yes | No | Blocked before transfer |

For large or mutable transfers, start with rclone. Its immutable mode can
protect existing keys while other work proceeds. Choose s3duet when a
known conflict anywhere in the reviewed prefix must stop the whole batch
before it starts. An interruption **during** an upload can still leave a
partial copy. After reconciling the conflict and approving a fresh plan,
only the missing key was added.

[Observed results and versions](tests/rclone.json) · [Reproducible fixture](tests/compare_rclone.py).
Run `make compare` with Docker or Podman and rclone. The fixture supplies
only generated loopback endpoints and credentials. It never reads an
existing rclone configuration. The observations apply to these versions
and inputs. They are not a performance or atomicity guarantee.

## Try it offline or with two real stores

```sh
make lint test
make integration
```

The first command uses local HTTP fixtures and AWS Signature Version 4
test vectors. The second starts two pinned RustFS instances on loopback
with Docker or `RUNTIME=podman`. The drill covers paginated listings,
UTF-8, spaces, plus signs, literal percent escapes, a zero-length object,
metadata, a stale plan and a conflicting writer. [Independent VM results](tests/two-guest.json).

## Copy one prefix

Provide separate credentials through the process environment. Use
`S3DUET_A_ACCESS_KEY_ID`, `S3DUET_A_SECRET_ACCESS_KEY`, optional
`S3DUET_A_SESSION_TOKEN` and `S3DUET_A_REGION`. Repeat for B using
`S3DUET_B_`. Regions default to `us-east-1`. The CLI uses only these
settings and never reads a shared AWS profile. Grant list and read access
to the selected prefix on each side. Grant B write access only when applying.

```sh
src=https://store-a.example.org/daily-export
dst=https://store-b.example.org/safe-copy
bin/s3duet plan "$src" "$dst" --prefix '2026/12/' --json
```

Review the paths, byte counts, SHA-256 values, endpoints and exact prefix.
Omitting the prefix selects the entire bucket. Store plans securely because
they include key names and hashes.

| Plan action | Effect |
| --- | --- |
| `create` | Add this missing key using `If-None-Match: *` |
| `retain` | Leave the B-only key alone and report drift |
| `conflict` | Block the whole batch when bytes or selected headers differ |
| No entry | Matching keys require no write |

Confirm on a disposable bucket that the target enforces [conditional writes](https://docs.aws.amazon.com/AmazonS3/latest/userguide/conditional-writes.html).
A duplicate conditional PUT must fail and the original body must survive.
Use a bucket policy that requires this condition where available.
`--conditional-writes` is your confirmation of this requirement. A server
that ignores it can overwrite a concurrent writer. Avoid competing writes
and copy the full approval from the reviewed plan into `REVIEWED_PLAN`.

```sh
bin/s3duet apply "$src" "$dst" --prefix '2026/12/' --conditional-writes --approve "$REVIEWED_PLAN"
bin/s3duet verify "$src" "$dst" --prefix '2026/12/'
bin/s3duet check "$src" "$dst" --prefix '2026/12/' --prometheus
```

The approval binds both inventories and content digests. The apply command
rebuilds the plan, stages missing bodies privately, rechecks both listings,
then writes and reads back. A changed inventory, a failed conditional PUT
or a lost response stops the operation. Completed objects can remain.
Review a fresh plan before resuming. Protect the write credentials
independently of this reproducible approval value.

On `SIGTERM` or `SIGHUP`, for example from `timeout` or `systemctl stop`, `apply`
removes the staged bodies and ends with that signal. `SIGKILL` and power loss
leave them in a directory in `TMPDIR`. It can hold readable copies of the missing
objects. Inspect and remove it.

## Can you check B after losing A?

Two empty archives can agree after a shared deletion. Capture an independent
checkpoint **before** a failure. In version 0.2 every unblocked plan includes
two distinct values. `approval` authorizes the reviewed copy. Save
`standby_sha256` with the time, B URL, prefix and last acknowledged export
in a separate, access-controlled record. Keep previous checkpoints. Run
the audit after applying the plan before accepting a new checkpoint.
Regenerate plans made with 0.1 before applying them.

If A is offline, use just B's read-only credentials and that saved hash.

```sh
bin/s3duet audit "$dst" --prefix '2026/12/' \
  --expect-sha256 "$SAVED_STANDBY_SHA256" --json
```

The read-only audit lists the prefix, reads each body, checks its exact
length and SHA-256 and reviews the listing again. The checkpoint covers
the normalized destination URL, prefix, all expected key names, bytes
and selected headers, including objects retained only on B. A different
page size is fine. Unrelated prefixes and vendor-specific ETags are
outside the hash. Pause writes for the entire audit.

Exit 0 means the selected data matched. A comparison mismatch exits 1
with `verified: false` in JSON. A read failure can exit 1 without JSON.
Exit 2 means invalid usage. Require a successful exit and a positive
result. Never generate a replacement hash from the suspect copy.
A matching checkpoint cannot establish the fate of later writes, fence A
or authorize traffic.

In the [two-host drill](tests/two-guest.json) we stopped A's RustFS service.
With only B's credentials, the tool checked five objects totaling 1,280,016
bytes over WireGuard. It detected a metadata-only replacement, accepted
the restored metadata, then detected deletion of a zero-byte object.

The [Ubuntu run](tests/ubuntu/two-guest.json) returned HTTP 412 for a
conditional PUT and a GET with the wrong ETag. Even when both sides listed five
objects, the check found one conflict, one pending key and one key only on B.

### Both stores still have 28 bytes. Can we reopen?

Invoice 43 belongs to store 7. A second, empty object marks the close of
business. We saved B’s checkpoint after verifying the copy, then changed
the store label without changing the invoice. Every row below has 28
bytes of object data **on each side**.

| Change | A and B agree (`verify`) | B matches the saved record (`audit`) |
| --- | --- | --- |
| Invoice and closing marker copied | Yes | Yes |
| Only B says store 9 | No | No |
| Both say store 9 | Yes | No |
| Both labels restored to store 7 | Yes | Yes |
| Both closing markers deleted | Yes | No |

With A stopped, B still held the invoice. The audit rejected it as an
incomplete archive. Keep the original checkpoint and check the closing
record with the business owner before switching readers.

[Two Ubuntu hosts](tests/ubuntu/invoice.json) · [Previous object drill](tests/ubuntu/2026-12-30-two-guest.json).
Replay all five rows using two local HTTP fixtures and no cloud account.

```sh
python3 -B -m unittest discover -s tests -p test_objects.py -k same_28_bytes
```

## The body matched. Why did the metadata check stop?

An invoice can still contain the same bytes after a change to its customer
label. [GetObject](https://docs.aws.amazon.com/AmazonS3/latest/API/API_GetObject.html)
can report `x-amz-missing-meta: 1` when one entry could not be returned.
The client cannot tell which label is missing. It stops even if both
endpoints return the same bytes.

| When the response arrives | What to do |
| --- | --- |
| During the initial scan | No upload has started. Check the original metadata on the side reporting `source_invalid` or `target_invalid`. |
| While reading back an upload | A new key may already exist on B. Keep it. Pause writes, compare both sides and review a fresh plan. |
| During `audit` | Exit 1 with no verification receipt. Keep the previous checkpoint. Do not switch traffic. |

An absent header or a single `0` passes this check. A nonzero, repeated
or malformed value stops it. The header itself is never copied. Use a
trusted record to recover missing labels before approving another copy.
[Try the regression tests](tests/test_objects.py) with synthetic responses.

```sh
python3 -B -m unittest discover -s tests -p test_objects.py -k missing_metadata -k incomplete_retained
```

## What verification covers

- The API uses path-style HTTPS, [ListObjectsV2](https://docs.aws.amazon.com/AmazonS3/latest/API/API_ListObjectsV2.html),
  opaque ETags as GET preconditions and SHA-256 over complete object bodies.
  It rejects redirects. One key with a control character, a backslash or a
  dot path component stops the command, and the error names that key. Other
  UTF-8 keys are copied, including no-break spaces and joined emoji. Plans and
  errors show non-ASCII characters as `\u` escapes.
  Both endpoints need to serve keys with their exact encoding.
- The selected headers are `Content-Type`, `Content-Encoding`,
  `Content-Language`, `Content-Disposition`, `Cache-Control`, `Expires`
  and supported ASCII `x-amz-meta-*` values. Configure retention,
  encryption, storage classes and access controls independently on B.
  Tags, ACLs, object lock settings, past versions and delete markers are
  outside the copy. A delete marker may hide a previous version.
- `check` reads every selected object on both sides. Use `--json` or
  `--prometheus` for counts without names or credentials. A retained
  object leaves `verify` and `check` degraded even after a successful
  copy. Exit 0 means success, 1 drift or an operational failure, 2 invalid use.
- Defaults are 1,000 objects and 1 GiB per side, 100 objects per page and
  300 seconds per command. Tune `--max-objects`, `--max-bytes`, `--page-size`
  and `--timeout`. Single-part PUTs only, up to 5 GiB per object. Reserve
  local space for missing objects and budget for repeated reads and egress.
- Supply `--ca-file` for a custom PEM trust bundle. HTTP outside literal
  loopback requires `--allow-http` and is for isolated tests only.

The live drill used RustFS 1.0.7. Check API compatibility on your specific
service before using real data. A full scan is a sequence of observations.
Quiesce writers for a consistent recovery point, retain an independent
backup and compare with trusted application checksums. An operator must
isolate the original writer and verify B before redirecting traffic.
There is no automatic promotion, delete or traffic switch.

Use `main` for the local example. The [v0.1.0-rc.2 offline kit](https://github.com/fjvbn2003/duet-lab/releases/tag/v0.1.0-rc.2) contains an earlier build of `s3duet`. Use the instructions inside that kit.

Two-node tools in the same series: [pgduet](https://github.com/fjvbn2003/pgduet) (PostgreSQL) · [mariaduet](https://github.com/fjvbn2003/mariaduet) (MariaDB) · [valkeyduet](https://github.com/fjvbn2003/valkeyduet) (Valkey) · [clickduet](https://github.com/fjvbn2003/clickduet) (ClickHouse) · [etcdduet](https://github.com/fjvbn2003/etcdduet) (etcd) · [weedduet](https://github.com/fjvbn2003/weedduet) (SeaweedFS) · [sqliteduet](https://github.com/fjvbn2003/sqliteduet) (SQLite) · [couchduet](https://github.com/fjvbn2003/couchduet) (CouchDB) · [natsduet](https://github.com/fjvbn2003/natsduet) (NATS JetStream) · [ociduet](https://github.com/fjvbn2003/ociduet) (OCI images) · [gitduet](https://github.com/fjvbn2003/gitduet) (Git). [Duet Lab](https://github.com/fjvbn2003/duet-lab) compares them and ships the offline kit.

[Install and roll back](https://github.com/fjvbn2003/duet-lab/blob/main/docs/deployment.md) · [Report a problem or share a trial](https://github.com/fjvbn2003/s3duet/issues/new/choose) · [Branches](BRANCHING.md) · [Changelog](CHANGELOG.md) · [Security](SECURITY.md)
