# s3duet 기여 안내

[English](CONTRIBUTING.md) · [브랜치와 릴리스](BRANCHING.md) · [비공개 제보](SECURITY.md)

A의 `first`와 B의 `other`는 둘 다 5바이트입니다. 두 객체의 키까지 같을 때
`extra`라는 새 키 하나만 먼저 복사해도 될까요?

## 두 가지 거절을 구분하기

Linux나 macOS에서 Python 3.9 이상으로 [객체 시험](tests/test_objects.py)을 실행하세요.
클라우드 계정이나 S3 키는 필요 없습니다.

```sh
python3 -B -m unittest discover -s tests -p test_objects.py -k test_conflict_blocks -k test_concurrent_writer
```

- 처음부터 내용이 다르면 계획을 승인할 수 없습니다. `extra`까지 포함해
  B에 보낸 쓰기 요청은 0건입니다.
- 승인한 뒤 다른 쓰기가 먼저 도착할 수도 있습니다. 이번에는 요청이 한 번
  전달되지만 덮어쓰기가 거절됩니다. B에는 `intervening`이 남아야 합니다.

## RustFS에서 412 응답 읽기

[시험용 RustFS](tests/runtime.py) 두 개를 로컬 Docker의 임시 루프백 포트에
띄웁니다. 로컬 Podman을 쓰면 `docker`를 `podman`으로 바꾸세요.
시험용 자격 증명은 실행할 때 만듭니다.

```sh
RUNTIME=docker make integration
```

[통합 시험](tests/integration.py)의 `conditional_put_rejected`와 `etag_mismatch_rejected`가
모두 412인지 보세요. 첫 번째는 기존 키에 쓰기를 거절했고, 두 번째는 ETag가
맞지 않아 읽기를 거절했습니다. 둘 다 여기서는 기대한 응답입니다.

[양쪽 모두 키가 5개였던 장면](https://fjvbn2003.github.io/duet-lab/cases/ko/s3duet.html#ubuntu)을
재현했다면 `conflicted.metrics`를 열어 보세요. A에만 있는 키, B에만 있는 키,
내용이 다른 키가 하나씩 있습니다.

## 시작하기

1. [이슈 목록](https://github.com/fjvbn2003/s3duet/issues)에서 같은 작업을 확인하세요.
   사용한 버전, 명령, 예상 결과와 실제 결과를 합성 데이터로 적어 주세요.
2. 포크의 최신 `main`에서 작은 작업 브랜치를 만드세요.
3. 아래 오프라인 검사를 실행하세요. 버그가 있다면 먼저 시험으로 재현한 뒤 고치세요.
4. 시험 데이터로 변경 동작을 확인하고 원본의 `main`으로 PR을 보내세요.
   데이터에 미치는 영향, 테스트 결과, 이전 버전 호환성과 되돌리는 절차를 적어 주세요.
   초안 PR로 일찍 피드백을 받아도 좋습니다.

## 오프라인 검사

```sh
make lint test
```

`tests/test_demo.py`에서 빈 홈 디렉터리로 실습을 실행하고 [한국어](README.ko.md)와 [영어](README.md) 안내의 출력과 대조합니다. 동작이 달라졌다면 `python3 -B tests/demo.py`와 `python3 -B tests/demo.py --lang ko`를 각각 실행하고 결과와 이유를 두 문서에 함께 반영하세요. 실제 주소나 인증 정보는 예제에 넣지 마세요.

## 안전 기준

서비스 노드는 두 개로 유지합니다. 별도 관찰자는 테스트 결과만 수집합니다.
상태 이상을 감지해도 자동으로 쓰기 노드를 승격하거나 교체하거나 지우지 않습니다.
복구 변경에는 거부되는 경우, 성공하는 경우, 중단 후 재시도를 포함하세요.
판단할 수 없을 때에는 양쪽 원본을 보존하세요. 공개 자료에서 식별자, 인증 정보,
내부 주소와 로컬 경로를 제거하세요. 취약점은 [비공개 절차](SECURITY.md)로 알려 주세요.
