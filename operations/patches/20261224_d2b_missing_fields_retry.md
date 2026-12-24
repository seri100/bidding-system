# D2B 필수값 누락과 재시도

활성 공고의 참가가능지역 또는 추정가격이 비어 있으면 NO_SEND 검증은 실패로 종료한다. 수집 자체가 불완전하거나 오류가 있으면 기존 오류 처리와 재시도 정책을 적용한다. 검증 자료가 완전한 경우에만 다음 분기를 검사한다.

- 자료의 NO_SEND 모드와 운영 전환 가능 레코드 0건을 먼저 확인한다.
- 필수값 누락이면 발송 이력과 캘린더 검증 단계에 들어가기 전에 종료코드 3을 반환한다. 기존 systemd 재시작 제외 정책이 이 값을 처리하며, 다음 정규 예약에서 다시 자료를 확인한다.
- 실패 기록과 무결성 미확인 상태를 유지한다. 누락된 지역이나 가격을 추정해서 채우지 않는다.

```python
if validation.get("active_missing_region") or validation.get("active_missing_estimated_price"):
    print("[PROVIDER_HISTORY_BLOCKED] active required fields incomplete", flush=True)
    raise SystemExit(3)
```

소스 저장소와 분리된 스테이징에서 지역 누락과 가격 누락은 각각 코드 3을 반환했고, 일반 오류 네 가지는 오류로 유지됐다. 완전한 입력은 기존 읽기 전용 검증 분기로 진입했다. 실제 예약에서 종료코드, 직후 자동 재시도 여부, 다음 예약 상태와 증거 동기화를 확인한다.
