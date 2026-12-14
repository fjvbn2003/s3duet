# s3duet

[한국어](README.ko.md) · [CI](https://github.com/fjvbn2003/s3duet/actions/workflows/ci.yml) · [Two-VM drill](tests/two-guest.json) · [Contribute](CONTRIBUTING.md) · [Branches](BRANCHING.md) · [Security](SECURITY.md)

**Fill gaps in a second S3 archive without overwriting existing keys.**

A good fit for dated exports, immutable release files and other objects
that should never change in place. Compare a prefix on two independent
services, detect conflicts by reading the payloads and add only missing
objects after review. A deletion on A leaves the copy on B intact.

[bin/s3duet](bin/s3duet) is a single Python 3.9+ file for Linux and macOS.
No daemon, SDK or cloud credentials on the command line.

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

## What verification covers

- The API uses path-style HTTPS, [ListObjectsV2](https://docs.aws.amazon.com/AmazonS3/latest/API/API_ListObjectsV2.html),
  opaque ETags as GET preconditions and SHA-256 over complete object bodies.
  It rejects redirects and ambiguous keys such as dot path components.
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
