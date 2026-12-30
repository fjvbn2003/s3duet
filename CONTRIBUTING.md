# Contributing to s3duet

[한국어](CONTRIBUTING.ko.md) · [Branches and releases](BRANCHING.md) · [Security](SECURITY.md)

The same key holds `first` on A and `other` on B. Both objects are five
bytes long. Can a new key called `extra` be copied on its own?

## Two ways a write can be refused

Run the [object tests](tests/test_objects.py) with Python 3.9+ on Linux
or macOS. No cloud account or access key is needed.

```sh
python3 -B -m unittest discover -s tests -p test_objects.py -k test_conflict_blocks -k test_concurrent_writer
```

- If the contents already differ at review time, the plan has no approval.
  B should receive zero writes, including writes to `extra`.
- If another writer arrives after review, one request reaches B. The
  conditional write must fail and the object should still read `intervening`.

## Read the 412 responses from RustFS

The [test pair](tests/runtime.py) uses two RustFS containers with temporary
loopback ports and credentials generated for the run. Use a local Docker
engine or replace `docker` with `podman` for local Podman.

```sh
RUNTIME=docker make integration
```

In the [integration result](tests/integration.py), check that both
`conditional_put_rejected` and `etag_mismatch_rejected` are 412.
The first refused a write to an existing key. The second refused a read
with a mismatched ETag. The test requires both refusals.

Compare `conflicted.metrics` with [the five-key example](https://fjvbn2003.github.io/duet-lab/cases/s3duet.html#ubuntu).
Each side lists five keys. One is present only on A, one only on B and
one has different contents.

## Start with a small reproduction

1. Check the [issues](https://github.com/fjvbn2003/s3duet/issues) for related work.
   Include the command, versions, expected behavior and the smallest
   synthetic fixture that demonstrates the problem.
2. Fork the project and create a short-lived branch from current `main`.
3. For a bug, show the failing case before the fix and run the full checks
   after the change.
4. Open a focused pull request against `main`. Describe the risk to existing
   data, test output, compatibility and how an operator can roll back.
   Drafts are welcome for early feedback.

### Other local tests

```sh
make lint test
```

`tests/test_demo.py` runs the local example with an empty home directory and
checks what readers see in [English](README.md) and [Korean](README.ko.md).
If behavior changes, run `python3 -B tests/demo.py` and `python3 -B tests/demo.py --lang ko`.
Explain the new result in both guides. Keep real addresses and credentials out of examples.

## Safety and review

Keep exactly two service endpoints. A third host may observe a test.
A failed probe must never promote, replace, redirect or delete a writer.
Show both refused and successful operations when changing recovery behavior.
Cover a retry after interruption and preserve both originals on uncertainty.
Redact identifiers, secrets, local paths and private network details from
public output. Use [private reporting](SECURITY.md) for vulnerabilities.
