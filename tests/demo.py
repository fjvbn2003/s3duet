"""Test a same-size conflict and a scoped copy with two loopback S3 fixtures."""

import argparse
from contextlib import ExitStack

from runtime import command, report
from test_objects import CREDS, start_peer


def exercise():
    with ExitStack() as stack:
        a, b = start_peer(stack.callback), start_peer(stack.callback)
        endpoints = a.url, b.url
        conflict, fresh = "2025/order", "2026/order"
        a.objects = {conflict: b"paid", fresh: b"sent"}
        b.objects = {conflict: b"void"}
        plan = report("plan", *endpoints, env=CREDS, status=1)
        if not plan["blocked"] or "approval" in plan or b.writes or fresh in b.objects:
            raise RuntimeError("The conflicting key must block the full plan")
        held = len(b.writes)

        # A separate, scoped decision. The 2025 dispute stays open.
        scope = (*endpoints, "--prefix", "2026/")
        reviewed = report("plan", *scope, env=CREDS)
        if reviewed["blocked"] or len(reviewed["changes"]) != 1:
            raise RuntimeError("Expected a single missing key in 2026/")
        command("apply", *scope, "--conditional-writes", "--approve", reviewed["approval"], env=CREDS)
        command("verify", *scope, env=CREDS)
        still_blocked = report("plan", *endpoints, env=CREDS, status=1)
        if a.writes or b.writes != [fresh] or not still_blocked["blocked"]:
            raise RuntimeError("The old conflict must remain visible outside the selected prefix")
        if b.objects != {conflict: b"void", fresh: b"sent"}:
            raise RuntimeError("Expected the original object on B and the new object from A")
        return held, b.writes[0], b.objects[conflict].decode("ascii")


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--lang", choices=("en", "ko"), default="en")
    args = parser.parse_args()
    writes, key, previous = exercise()
    if args.lang == "ko":
        print(f"로컬 S3 모의 서버에서 같은 크기의 객체가 충돌했습니다. 전체 계획 거부, 쓰기 {writes}건.")
        print(f"2026/ 범위만 새로 검토했습니다. 복사 후 검증한 키는 {key}입니다.")
        print(f"B의 2025/order 값은 {previous}입니다. 전체 계획은 여전히 거부됩니다.")
    else:
        print(f"Local S3 fixtures. Same-size conflict blocked the full plan, {writes} writes.")
        print(f"Reviewed only 2026/ in a new plan. Copied and verified {key}.")
        print(f"B kept 2025/order as {previous}. The full plan is still blocked.")


if __name__ == "__main__":
    main()
