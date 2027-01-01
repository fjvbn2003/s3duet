# Changelog

All notable changes to s3duet are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the version
numbers follow [Semantic Versioning](https://semver.org/spec/v2.0.0.html).
While the version is 0.x, any release may change commands, options or output.

## [Unreleased]

- Stop if `GetObject` reports missing metadata, including during standby
  audits and upload verification. An incomplete response can no longer
  produce a verified checkpoint. Existing complete approvals keep the same
  format. If a read-back fails, preserve the uploaded keys and reassess
  the copy before retrying.

- Remove the staged bodies when `apply` gets `SIGTERM` or `SIGHUP`. A job stopped
  by `timeout` or `systemctl stop` left up to all missing objects in `TMPDIR` each
  time. The exit status is unchanged. A signal that the caller ignores, for
  example with `nohup`, stays ignored. `SIGKILL` and power loss still leave them.
- Copy keys that contain a no-break space, an ideographic space, a joined emoji
  or another Unicode format character. One such key used to block the whole
  bucket or prefix. Control characters are still refused.
- Name the refused key, JSON-escaped, in the error of `plan`, `apply`, `verify`
  and `audit`. `check` still reports only `source_invalid` or `target_invalid`.
  Protect logs of these commands like stored plans.
- Saved `standby_sha256` values and approvals are unchanged.
- `tests/demo.py` runs a short local example with synthetic data, in English
  or Korean. The offline tests check its command and output against both READMEs.
- `make compare` runs approved transfers beside `rclone copy`,
  `rclone copy --immutable` and `rclone sync`. The observations are in
  [tests/rclone.json](tests/rclone.json).

## 0.2.0 (2026-12-15)

- Add `audit`, which reads the standby alone and compares it with a saved
  checkpoint.
- `plan` reports that checkpoint as `standby_sha256`. It binds the target URL,
  the prefix, object digests and selected headers, including retained keys.

## 0.1.0 (2026-12-15)

- `plan`, `apply`, `verify` and `check` for adding missing objects to a second
  bucket with `If-None-Match: *`. The target server must enforce that condition.

Versions 0.1.0 and 0.2.0 were set in the source on these dates. Neither
has a Git tag. `s3duet --version` reports the version of a checkout.
