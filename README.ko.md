# s3duet

[English](README.md) · [그림으로 보기](#키-하나의-충돌로-보류된-복사) · [로컬 실습](#충돌한-객체가-그대로-있는지-확인하기) · [실패·복구 데모](https://fjvbn2003.github.io/duet-lab/tools.html?tool=s3duet&lang=ko) · [Wiki](https://github.com/fjvbn2003/s3duet/wiki) · [기여 방법](CONTRIBUTING.ko.md) · [보안 제보](SECURITY.md) · [CI](https://github.com/fjvbn2003/s3duet/actions/workflows/ci.yml)

**두 번째 S3 보관소에서 누락된 객체만 채우고 이미 존재하는 키는 보존합니다.**

날짜별 내보내기, 고정된 배포 파일처럼 한 번 쓴 키를 변경하지 않는 용도에 적합합니다.
두 서비스에서 지정한 접두사의 실제 내용을 읽어 대조하고, 검토한 계획으로 누락분만 추가합니다.
A에서 지워도 B의 사본은 남습니다. Linux와 macOS에서 Python 3.9 이상과
[실행 파일 하나](bin/s3duet)로 사용할 수 있습니다.

## 충돌한 객체가 그대로 있는지 확인하기

이 저장소의 `main`에서 **Code → Download ZIP**을 선택하세요. 압축을 풀고 `s3duet-main` 폴더에서 실행합니다. 이미 복제했다면 같은 브랜치의 최상위 폴더를 사용하세요.

가상 인증 정보로 로컬 S3 모의 서버 두 대에 실제 클라이언트를 연결합니다. 두 서버에 있는 주문 값은 4바이트로 길이가 같고 내용이 다릅니다. 컨테이너나 실제 계정은 필요 없습니다.

```sh
python3 -B tests/demo.py --lang ko
```

예상 출력

```text
로컬 S3 모의 서버에서 같은 크기의 객체가 충돌했습니다. 전체 계획 거부, 쓰기 0건.
2026/ 범위만 새로 검토했습니다. 복사 후 검증한 키는 2026/order입니다.
B의 2025/order 값은 void입니다. 전체 계획은 여전히 거부됩니다.
```

접두사를 지정하면 검토 범위도 그만큼 좁아집니다. 두 연도를 함께 옮겨야 하는 업무라면 충돌이 보일 때 중단하고 양쪽 값을 보존하세요.

[실험 결과와 다른 방식 비교](https://fjvbn2003.github.io/duet-lab/cases/ko/s3duet.html) · [두 VM 실측](tests/two-guest.json)

### 키 하나의 충돌로 보류된 복사

[![A에 새 키 하나가 있습니다. 다른 키가 충돌해 검토 대상이 보류됐고 B에는 새 키가 없습니다.](docs/recovery.ko.svg)](https://fjvbn2003.github.io/duet-lab/flow.html?tool=s3duet&lang=ko&step=1)

로컬 예제에서는 범위를 `2026/`으로 좁힙니다. 아래 실험에서 `rclone copy --immutable`은 충돌한 객체를 남겨 두고 새 키를 복사했습니다. s3duet는 두 작업을 모두 보류했습니다. 오류가 나면 B에서 승인한 접두사 아래의 키를 전부 확인하세요.

[직접 조작하기](https://fjvbn2003.github.io/duet-lab/flow.html?tool=s3duet&lang=ko&step=1) · [짧은 GIF 보기](https://fjvbn2003.github.io/duet-lab/animations/s3duet.ko.gif) · [복구 전 확인 순서](https://github.com/fjvbn2003/duet-lab/wiki/Recovery-decisions-KO)

## rclone과 어떤 차이가 있나요?

격리된 RustFS 두 대에 방식별로 새 접두사를 만들었습니다. A에는 새 객체가,
B에는 보관 중인 객체가 하나씩 있고, 양쪽에 있는 키는 내용과 크기가 다릅니다.

| 명령 | 기존 객체 교체 | B 전용 객체 보존 | 새 객체 추가 | 결과 |
| --- | --- | --- | --- | --- |
| [rclone copy](https://rclone.org/commands/rclone_copy/) | 예 | 예 | 예 | 완료 |
| [rclone sync](https://rclone.org/commands/rclone_sync/) | 예 | 아니요 | 예 | 완료 |
| [rclone copy --immutable](https://rclone.org/docs/#immutable) | 아니요 | 예 | 예 | 충돌 보고 |
| s3duet에서 이전 승인값 사용 | 아니요 | 예 | 아니요 | 전송 전 차단 |

대용량이나 자주 바뀌는 파일에는 rclone부터 검토하세요. 기존 키를 보호하며
다른 복사를 진행할 수도 있습니다. 반대로 한 건이라도 충돌하면 검토한 범위
전체를 멈춰야 할 때는 s3duet을 고려하세요. 충돌을 정리하고 새로 승인하자
누락된 키만 복사됐습니다. 업로드 도중 중단되면 일부만 반영될 수 있습니다.

[실측값과 버전](tests/rclone.json) · [재현 코드](tests/compare_rclone.py).
Docker 또는 Podman과 rclone이 있으면 `make compare`로 재현할 수 있습니다.
테스트 전용 로컬 주소와 새 인증 정보만 사용합니다. 이 시험은 지정한 버전과
입력에 한정되며, 처리량이나 원자적 적용을 보장하지 않습니다.

## 체험하기

```sh
make lint test
make integration
```

첫 명령은 로컬 HTTP 서버와 AWS Signature Version 4 기준값을 사용합니다.
두 번째 명령은 Docker 또는 `RUNTIME=podman`으로 루프백에 RustFS 두 대를 띄웁니다.
여러 페이지의 목록, 한글, 공백, 더하기 기호, 퍼센트 문자, 빈 객체, 메타데이터,
검토 후 변경과 동시 쓰기를 시험합니다. [VM 두 대에서 재현한 결과](tests/two-guest.json)도 확인하세요.

## 접두사 하나를 복사하기

`S3DUET_A_ACCESS_KEY_ID`와 `S3DUET_A_SECRET_ACCESS_KEY`를 환경으로 주입합니다.
임시 자격 증명에는 `S3DUET_A_SESSION_TOKEN`을 추가하고 `S3DUET_A_REGION`으로
리전을 설정합니다. 기본 리전은 `us-east-1`입니다. B에는 `S3DUET_B_`로 시작하는
별도 값을 설정하세요. 공용 AWS 프로필을 읽지 않습니다. 양쪽에는 지정한 접두사에 한해
목록과 읽기 권한을 주고, 승인된 반영 시점에만 B에 쓰기 권한을 부여합니다.

```sh
src=https://store-a.example.org/daily-export
dst=https://store-b.example.org/safe-copy
bin/s3duet plan "$src" "$dst" --prefix '2026/12/' --json
```

양쪽 주소, 키 이름, 바이트 수, SHA-256과 접두사를 검토합니다. 접두사를 생략하면 전체 버킷이
대상입니다. 계획에는 키와 해시가 들어 있으므로 접근을 제한하세요.

| 표시 | 동작 |
| --- | --- |
| `create` | `If-None-Match: *` 조건으로 누락된 키만 추가 |
| `retain` | B에만 있는 키를 그대로 두고 차이 보고 |
| `conflict` | 내용이나 비교 대상 헤더가 다르면 전체 전송 차단 |
| 표시 없음 | 양쪽이 같아 복사가 필요 없음 |

B의 임시 버킷에서 [조건부 쓰기](https://docs.aws.amazon.com/AmazonS3/latest/userguide/conditional-writes.html)를
먼저 검증하세요. 기존 키에 대한 조건부 PUT이 실패하고 원래 본문이 남아야 합니다.
가능하면 버킷 정책으로 조건을 강제하세요. `--conditional-writes`는 이 동작을 확인했다는 표시입니다.
서버가 조건을 무시하면 동시에 쓴 객체를 덮어쓸 수 있습니다. 다른 쓰기를 중지한 뒤
검토한 승인값을 `REVIEWED_PLAN`에 지정합니다.

```sh
bin/s3duet apply "$src" "$dst" --prefix '2026/12/' --conditional-writes --approve "$REVIEWED_PLAN"
bin/s3duet verify "$src" "$dst" --prefix '2026/12/'
bin/s3duet check "$src" "$dst" --prefix '2026/12/' --prometheus
```

승인값은 두 목록과 내용 해시를 반영합니다. 적용 시 계획을 다시 만들고 누락된 본문을
비공개 임시 디렉터리에 저장합니다. 목록을 다시 확인하고 전송한 뒤 대상에서 읽어 대조합니다.
목록 변경, 조건 실패 또는 응답 유실이 생기면 중지합니다. 앞서 복사한 객체는 남을 수 있으므로
계획을 다시 검토하세요. 승인값은 다시 계산할 수 있으므로 쓰기 권한을 별도로 관리하세요.

`timeout`이나 `systemctl stop`이 보내는 `SIGTERM`, 그리고 `SIGHUP`을 받으면 `apply`는 임시로 저장한
본문을 지우고 그 신호로 종료합니다. `SIGKILL`을 받거나 전원이 꺼지면 `TMPDIR` 안의 디렉터리에 남습니다.
복사하려던 객체를 읽을 수 있는 상태일 수 있으니 확인한 뒤 직접 지우세요.

## A가 사라졌을 때 B만 검사하기

양쪽에서 같은 파일이 지워지면 두 버킷을 비교해도 일치로 나옵니다.
장애 전에 독립적인 검증값을 남겨 두세요. 0.2부터 충돌 없는 계획에 두 값이
표시됩니다. `approval`은 검토한 복사를 승인할 때 사용합니다. `standby_sha256`은
시각, B 주소, 접두사, 마지막 성공 기록과 함께 접근을 제한한 별도 장소에 보관합니다.
기존 기록을 유지하고, 복사 후 검사를 통과한 값만 새 복구 기준으로 확정하세요.
0.1에서 만든 계획은 다시 검토해야 합니다.

A가 중단돼도 B의 읽기 전용 인증 정보와 보관한 값으로 확인할 수 있습니다.

```sh
bin/s3duet audit "$dst" --prefix '2026/12/' \
  --expect-sha256 "$SAVED_STANDBY_SHA256" --json
```

읽기 전용 검사는 대상 목록을 읽고 각 본문의 길이와 SHA-256을 확인한 뒤
목록을 다시 봅니다. 검증값에는 정규화한 B 주소, 접두사, B에만 남긴 객체까지
포함한 키 이름, 내용과 선택한 헤더가 들어갑니다. 페이지 크기는 바꿔도 됩니다.
다른 접두사와 스토리지별 ETag는 해시에 포함하지 않습니다. 검사 동안 쓰기를 멈추세요.

일치하면 종료 코드 0, 불일치하면 1과 JSON의 `verified: false`가 나옵니다.
읽기 실패는 JSON 없이 1로 끝날 수 있습니다. 잘못된 사용은 2입니다.
성공 코드와 검증 결과를 모두 확인하세요. 의심되는 사본에서 기대값을 다시
만들지 마세요. 검사 이후의 쓰기, A의 격리, 트래픽 재개 승인은 별도 확인이 필요합니다.

[두 호스트 실험](tests/two-guest.json)에서는 A의 RustFS를 정지한 뒤 B 인증
정보만으로 WireGuard를 통해 객체 5개, 1,280,016바이트를 확인했습니다.
메타데이터만 바꾸면 실패했고 원복하면 통과했습니다. 이어서 0바이트 객체
한 개를 지웠을 때도 불일치를 감지했습니다.

[Ubuntu에서 얻은 기록](tests/ubuntu/two-guest.json)을 보면 양쪽에 객체가 다섯 개씩 있어도
한 키는 충돌했고, 하나는 아직 복사되지 않았고, 하나는 B에만 남았습니다.
기존 키에 `If-None-Match: *`를 붙여 PUT을 보내거나 잘못된 ETag를 지정해 GET을 보내면
두 경우 모두 HTTP 412가 돌아왔습니다.

### 두 곳 모두 28바이트입니다. 다시 열어도 될까요?

43번 청구서는 7번 매장 건입니다. 영업이 끝나면 빈 파일 하나를 더 올려
마감을 표시합니다. 처음 복사한 결과를 검증하고 B의 체크포인트를 따로
보관했습니다. 아래 다섯 단계에서 **한쪽당 본문 합계는 늘 28바이트**였습니다.

| 바꾼 내용 | A와 B를 비교한 `verify` | B와 보관한 기록을 비교한 `audit` |
| --- | --- | --- |
| 청구서와 마감 파일 복사 | 일치 | 일치 |
| B만 9번 매장으로 변경 | 다름 | 다름 |
| 양쪽 모두 9번 매장으로 변경 | 일치 | 다름 |
| 양쪽 모두 7번 매장으로 복구 | 일치 | 일치 |
| 양쪽에서 마감 파일 삭제 | 일치 | 다름 |

A를 중단한 뒤 B만 읽어도 청구서는 남아 있었습니다. `audit`은 사본이
불완전하다고 판단했습니다. 처음 보관한 기록을 유지하고, 매장 담당자와
마감 내역을 확인할 때까지 읽기 경로를 바꾸지 마세요.

[Ubuntu 두 대의 실험 기록](tests/ubuntu/invoice.json) · [이전 객체 대조 기록](tests/ubuntu/2026-12-30-two-guest.json).
클라우드 계정 없이 로컬 HTTP 서버 두 개로 다섯 단계를 재현할 수 있습니다.

```sh
python3 -B -m unittest discover -s tests -p test_objects.py -k same_28_bytes
```

## 본문이 같은데 왜 메타데이터 검사에서 멈췄나요?

청구서에 붙은 고객 번호가 달라져도 파일 내용은 같을 수 있습니다.
[GetObject](https://docs.aws.amazon.com/AmazonS3/latest/API/API_GetObject.html) 응답의
`x-amz-missing-meta: 1`은 메타데이터 한 항목을 받지 못했다는 뜻입니다.
어떤 항목이 빠졌는지 알 수 없으므로 양쪽의 바이트가 같아도 검사를 중단합니다.

| 누락을 발견한 시점 | 다음 조치 |
| --- | --- |
| 복사 전 첫 대조 | 아직 올린 객체가 없습니다. `source_invalid`이면 A, `target_invalid`이면 B에서 원래 메타데이터를 확인하세요. |
| 올린 뒤 다시 읽을 때 | B에 새 객체가 남았을 수 있습니다. 삭제하지 마세요. 쓰기를 막고 양쪽을 대조한 뒤 새 계획을 검토하세요. |
| `audit` 실행 중 | 종료 코드 1로 끝나고 검증 결과를 출력하지 않습니다. 기존 체크포인트를 보관하고 트래픽 전환을 보류하세요. |

헤더가 없거나 `0` 한 개만 있으면 이 검사를 통과합니다. 0이 아닌 값이나
중복 또는 잘못된 형식은 거부합니다. 이 헤더 자체는 복사하지 않습니다.
신뢰할 수 있는 기록과 대조해 빠진 값을 복구한 뒤 새 복사를 승인하세요.
[로컬 시험](tests/test_objects.py)은 가상의 응답을 사용합니다.

```sh
python3 -B -m unittest discover -s tests -p test_objects.py -k missing_metadata -k incomplete_retained
```

## 검증 범위와 한도

- 경로 방식 HTTPS와 [ListObjectsV2](https://docs.aws.amazon.com/AmazonS3/latest/API/API_ListObjectsV2.html)를
  사용합니다. GET 조건에는 ETag를, 본문 비교에는 전체 SHA-256을 사용합니다.
  리디렉션은 거부합니다. 제어 문자, 역슬래시, 점 경로가 든 키가 하나라도 있으면
  명령을 멈추고 오류에 그 키를 표시합니다. 줄바꿈 없는 공백이나 결합 이모지를 포함한
  나머지 UTF-8 키는 복사합니다. 계획과 오류에서는 ASCII가 아닌 문자를 `\u` 형식으로
  표시합니다. 두 서버가 이름을 정확히 보존해야 합니다.
- 콘텐츠 유형·인코딩·언어·표시 방식, 캐시 정책과 만료, 지원하는 ASCII `x-amz-meta-*`를 비교합니다.
  태그, ACL, 객체 잠금 설정, 과거 버전과 삭제 표시는 복사하지 않습니다. 삭제 표시 뒤에는 과거 버전이
  숨겨져 있을 수 있습니다. 암호화, 보존 정책, 스토리지 클래스와 접근 권한은 B에 별도로 구성하세요.
- `check`도 양쪽 본문 전체를 읽습니다. `--json`, `--prometheus`에는 키 이름이나 인증 정보를
  출력하지 않습니다. B에만 남은 객체가 있으면 반영 성공 후에도 `verify`와 `check`는 차이를 보고합니다.
  종료 코드 0은 성공, 1은 차이 또는 실행 오류, 2는 인자나 설정 오류입니다.
- 기본 한도는 한쪽당 객체 1,000개, 1 GiB, 페이지당 100개, 명령당 300초입니다.
  `--max-objects`, `--max-bytes`, `--page-size`, `--timeout`으로 조정합니다.
  객체 하나당 최대 5 GiB의 단일 PUT을 사용합니다. 누락된 객체를 저장할 공간과 반복 읽기 비용을 고려하세요.
- 사설 인증서는 `--ca-file`로 지정합니다. 루프백 IP 이외의 평문 HTTP는 격리 시험용
  `--allow-http`가 필요합니다.

실제 시험은 RustFS 1.0.7에서 수행했습니다. 사용 중인 서비스에서 호환성을 먼저 검증하세요.
여러 시점의 관측을 합치므로 일관된 복구 시점이 필요하면 쓰기를 멈추세요.
별도 백업과 신뢰할 수 있는 업무 해시를 보관하고 원래 쓰기 경로를 차단한 뒤 B를 검증합니다.
자동 승격이나 삭제, 트래픽 전환은 없습니다.

위 실습은 `main` 기준입니다. [오프라인 묶음 v0.1.0-rc.2](https://github.com/fjvbn2003/duet-lab/releases/tag/v0.1.0-rc.2)에는 이전 버전의 `s3duet`이 들어 있습니다. 그 묶음에서는 동봉한 안내를 따르세요.

같은 시리즈의 두 노드 도구: [pgduet](https://github.com/fjvbn2003/pgduet/blob/main/README.ko.md) (PostgreSQL) · [mariaduet](https://github.com/fjvbn2003/mariaduet/blob/main/README.ko.md) (MariaDB) · [valkeyduet](https://github.com/fjvbn2003/valkeyduet/blob/main/README.ko.md) (Valkey) · [clickduet](https://github.com/fjvbn2003/clickduet/blob/main/README.ko.md) (ClickHouse) · [etcdduet](https://github.com/fjvbn2003/etcdduet/blob/main/README.ko.md) (etcd) · [weedduet](https://github.com/fjvbn2003/weedduet/blob/main/README.ko.md) (SeaweedFS) · [sqliteduet](https://github.com/fjvbn2003/sqliteduet/blob/main/README.ko.md) (SQLite) · [couchduet](https://github.com/fjvbn2003/couchduet/blob/main/README.ko.md) (CouchDB) · [natsduet](https://github.com/fjvbn2003/natsduet/blob/main/README.ko.md) (NATS JetStream) · [ociduet](https://github.com/fjvbn2003/ociduet/blob/main/README.ko.md) (OCI 이미지) · [gitduet](https://github.com/fjvbn2003/gitduet/blob/main/README.ko.md) (Git). [Duet Lab](https://github.com/fjvbn2003/duet-lab/blob/main/README.ko.md)에서 전체 도구를 비교하고 오프라인 묶음을 받을 수 있습니다.

[설치와 롤백](https://github.com/fjvbn2003/duet-lab/blob/main/docs/deployment.ko.md) · [문제 제보와 시험 결과 공유](https://github.com/fjvbn2003/s3duet/issues/new/choose) · [브랜치 정책](BRANCHING.md) · [변경 기록](CHANGELOG.md) · [보안](SECURITY.md)
