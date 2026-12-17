# 2026-12-17 API 실패 주소 전달 보완

## 문제와 원인

18:04, 18:31, 19:02 실행에서 실제 실패 요청은 `BidPublicInfoService02/getBidPblancIncntvRgnListInfo02`였지만, 최종 `API collection incomplete`에는 최초 상위 호출인 `BidPublicInfoService/getBidPblancListInfoCnstwkPPSSrch`가 표시됐다.

`g2b_api02.install()`이 기존 공사 조회를 02 API로 변경하고 보조 API를 조회한다. 보조 요청에서 올라온 예외를 `fetch_pages()`가 처리하면서 자기 인수 `url`과 반복문의 `page`로 오류를 다시 작성해 실제 실패 주소와 페이지가 사라졌다. 사용자 제공 로그에서는 세 실패 구간 모두 다음 예약 실행의 BACKFILL/COMPLETE와 RET=0으로 재수집 완료됐고, 이후 20:32까지 정상 종료가 이어졌다.

## 변경 동작

- API02 어댑터에 전달한 실제 요청 함수를 감싸 실패한 주소와 페이지를 원래 예외에 보존한다.
- 예외 객체와 종류를 바꾸지 않고 그대로 재발생시켜 기존 재시도·자동 복구 판단을 유지한다.
- `fetch_pages()`의 `[API][ERR]`와 최종 RuntimeError가 같은 상세 정보를 사용한다.
- `url`/`page`는 실제 실패 요청이며, 상위 호출이 다르면 `caller_url`/`caller_page`에 별도로 기록한다.
- HTTP 상태가 있으면 표시하고 응답을 받지 못한 시간 초과는 `status=-`로 표시한다.
- 주소의 쿼리·fragment·사용자명·비밀번호와 예외 원문을 출력하지 않는다. serviceKey 등 요청 매개변수는 상세 정보에 포함하지 않는다.
- API 조회·필터·발송·재시도 횟수·대기 시간·수집 범위·캐시 정책은 변경하지 않는다.

적용 후 운영 코드의 보조 API ReadTimeout 모의 시험에서 확인한 최종 메시지:

```text
API collection incomplete: page=1 url=https://apis.data.go.kr/1230000/ad/BidPublicInfoService02/getBidPblancIncntvRgnListInfo02 error=ReadTimeout status=- caller_url=https://apis.data.go.kr/1230000/ad/BidPublicInfoService/getBidPblancListInfoCnstwkPPSSrch caller_page=1
```

## 운영 적용과 검증

2026-12-17 20:54:48 한국시간, 운영 Raspberry Pi의 Python 3.7.3에서 적용했다.

1. 운영 최신 main_send.py와 g2b_api02.py를 기준으로 모의 검사 8개 통과.
2. 기존 코드 구조를 AST/tokenize로 확인하고 변경 전 백업을 모두 생성한 다음 파일별 atomic replace 수행.
3. 운영 코드 3개 문법 검사 통과.
4. 운영 `fetch_pages()`만 AST로 분리해 실제 API02 어댑터와 연결하고 요청 함수를 대체한 모의 실패 시험 통과. main_send 전체 import와 실제 API 요청은 수행하지 않았다.
5. 보조 API 실제 주소/페이지가 `[API][ERR]`와 최종 오류에 동일하게 남고 비밀 시험 문자열이 노출되지 않는 것을 확인.
6. 설치된 helper 파일이 검증한 패키지와 일치하고 main_send.timer가 active임을 확인.

적용 중 수집을 강제 실행하거나 실제 문자·알림톡·Calendar 호출을 하지 않았고 서비스도 재시작하지 않았다. 자연 발생하는 다음 API 장애의 운영 로그는 별도 확인 대상이다.

백업:

```text
/home/pi/n_data/main_send.py.bak_api_context_20261217_205448_589167
/home/pi/n_data/g2b_api02.py.bak_api_context_20261217_205448_589167
```

배포 파일은 `n_data/g2b_error_context.py`, API02 초기화 부분과 main_send 예외 처리의 변경은 `n_data/patches/20261217_api_failure_context.patch`에 기록했다. 공개 operations 소스는 검토용 사본이므로 전체를 운영에 덮어쓰지 않는다.

## 다시 적용하는 방법

이 저장소를 받은 폴더에서 다음을 실행한다. 설치 도구는 현재 원본을 읽어 필요한 부분만 변경하며, 알 수 없는 구조이면 변경 전에 중단한다. 재실행해도 중복 삽입하지 않는다.

```bash
python3 n_data/tools/apply_api_failure_context.py --base /home/pi/n_data
```

적용 도구는 같은 저장소의 `n_data/g2b_error_context.py`를 사용한다. 파일이 수정된 경우 새 백업 이름을 출력한다. 변경할 두 원본과 새 helper의 문법을 검사한 뒤 helper, API02 어댑터, main_send 순으로 교체한다. 중간 실패 시 변경한 파일을 원복한다. 운영 main_send를 import하지 않는다.

검사:

```bash
python3 -m unittest discover -s n_data/tools -p test_api_failure_context.py
```

운영 최신 main_send를 대상으로 확인하려면 아래 환경변수를 사용한다. 검사 중 설치 시험은 임시 폴더에서만 수행한다.

```bash
N_DATA_TEST_MAIN=/home/pi/n_data/main_send.py python3 -m unittest discover -s n_data/tools -p test_api_failure_context.py
```

## 원복

문제가 생기면 진행 중 작업이 끝난 시점에 위 두 `.bak_api_context_...` 원본을 각각 원래 파일명으로 복사하고 문법을 검사한다. 새 `g2b_error_context.py`는 그대로 남겨도 원복한 코드에서 사용하지 않는다. 백업 파일의 정확한 이름과 파일 소유자·권한을 유지한다. 새 프로그램을 실행하거나 모든 timer를 일괄 활성화하지 않는다. 원복도 GitHub에 기록한다.
