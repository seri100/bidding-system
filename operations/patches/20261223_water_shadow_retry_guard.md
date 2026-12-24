# K-water shadow-review retry guard

A NO_SEND shadow-validation helper could reprocess unchanged, known-stale handoff files on every timer tick. The guard now:

- keys decisions to input, source, policy, and reader SHA-256 fingerprints;
- quarantines only the deterministic stale-source condition while those fingerprints remain unchanged;
- automatically reviews again when any fingerprint changes;
- applies bounded exponential backoff to other failures (60 seconds initially, capped at 6 hours);
- preserves the existing process lock, five-item cycle limit, atomic state writes, and NO_SEND guarantees.

Verification completed after backup and syntax checks. Existing stale entries were migrated only after exact fingerprint and exact-error matching. Two later scheduled cycles completed successfully with zero repeated inputs and an unchanged state hash. The production collector, send path, calendar path, and cutover state were not changed.

## 공고 차수가 확인되지 않았을 때

공식 상세 화면과 상세 응답에서 차수의 직접 근거가 없으면 NO_SEND 목록과 대상의 차수를 미확인으로 기록한다. 수집기가 만든 기본값은 확인용 참고 항목에만 남긴다. 공식 첨부 검증 결과와 자동 인계의 발송 금지 상태는 그대로 적용한다.

실제 수집 보고서 재현에서 미확인 표기, 원본 보존, 타 기관 분기에 대한 영향이 없는 것을 확인했다. 변경 후 정규 실행의 보고서와 동기화는 확인 대기 중이다. 운영본과 인계 입력의 코드 지문이 다르면 자동 인계는 보류한다.
