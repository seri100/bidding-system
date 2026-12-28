# 수자원공사 검증의 이전 게시 공고 추적

수집한 게시일 범위에서 공고가 0건이어도 이전 게시 공고의 입찰마감과 진행상태는 추적 대상으로 남긴다. 실행 상태의 현재 공고 목록과 `pending_notice_followups`를 각각 확인한다. 이 목록은 마지막 공식 관측과 후속 조회가 필요한 공고를 기록하며, 발송과 캘린더 작업을 실행하지 않는다.

- 공식 목록과 상세 보고서를 연결할 때 목록의 SHA-256, 게시일 범위, 공고번호, 진행상태를 대조한다.
- 새 실행의 공식 조회 범위 밖이면 해당 게시일을 좁혀 다음 확인을 진행한다. 새 목록이 불완전하면 범위 판정은 미확인으로 둔다.
- 마지막으로 확인한 입찰마감이 지났어도 공식 연장·변경·취소 증거가 확인되기 전에는 후속 확인 항목을 보존한다.
- 예약 실행 뒤 원본·인계·상태 파일의 NAS 사본과 읽기 전용 검토를 대조한다. 추적 기록이나 수집 종료코드만으로 무결성 통과를 판단하지 않는다.

## 첨부 검증 실패 시 확인 절차

- 다운로드 미완료, 공식 파일명 불일치, 공식 표시 바이트 수 불일치를 구분해 기록한다. 크기 불일치에는 첨부 순번, 전체 첨부 개수, 목록 바이트 수, 받은 바이트 수를 기록한다.
- 첨부 검증은 전체 파일의 공식 목록, 파일명, 바이트 수, SHA-256이 확인될 때 완료한다. 검증 실패 지점 뒤의 첨부는 미확인으로 남긴다. 파일 형식이 정상이고 내용을 읽을 수 있어도 크기 차이가 남으면 근거는 참고용이다.
- 반복 수집을 피한다. 먼저 정규 실행의 기존 산출물과 NAS 사본을 대조한다. 원인 재현에 필요한 경우에만 기존 기관 잠금 아래 공고 한 건을 임시 경로에서 조회한다. 검증 차이가 남으면 다음 정규 실행으로 넘기고 읽기 전용 인계를 보류 상태로 유지한다.
- 첫 파일의 실패가 이미 확인됐으면 기존 검증 기록에 연결하고, 필요한 경우 다음 파일부터 같은 공식 목록에서 한 번씩 내려받아 파일명·바이트 수·SHA-256을 각각 기록한다. 조회 전후 목록이 같아야 하며, 다운로드가 시간 초과되면 겹치는 다운로드를 피하기 위해 나머지는 다음 확인으로 넘긴다. 이 후속 증거와 NAS 사본을 대조한다. 공고 단위 보류와 발송 금지 설정은 유지한다.

## 금액 필드와 발송 이력 대조

- 공식 상세의 발주금액, 기초금액, 추정가격, 순공사원가를 각각 확인한다. 공고 본문의 순공사원가 문구가 다른 금액 필드에 들어갔다면 명시적인 공식 값으로 다시 파싱하고, 같은 원문으로 두 파서를 비교한다. 파일 무결성이나 공식 차수가 확인되지 않은 상태에서는 운영 연계를 보류한다.
- 처리 이력에 공고 키가 있으면 알림대상 표시와 수신자 유무를 함께 확인한다. 비대상 행에도 처리 키가 남을 수 있다. 실제 발송 여부는 발송 경로와 접수 결과로 따로 확인한다. 내부 기본 차수는 공식 차수 증거로 사용하지 않는다.
- 과거 영향을 확인할 때 보관한 원본에서 공식 발주금액이 명시된 행을 찾아 순공사원가 문구가 들어간 금액 필드와 대조한다. 여러 회차에 나온 공고는 공고번호로 묶고 회차 수와 공고 수를 각각 기록한다. 현재 읽기 전용 파서에 같은 원문을 입력해 재추출 값을 확인한다. 금액이 분류 기준을 넘나들면 업종·참가조건·수신 규칙과 실제 처리 이력을 함께 확인한 뒤 발송 영향 여부를 판단한다.

## 체크포인트의 중복 오류 정리

상세 검토의 공고별 실패와 오류 요약이 같은 공고 및 같은 사유를 가리키면 사유와 차수를 공고별 실패 기록에 한 번만 저장한다. 다른 오류, 과거 마감 행과 기존 후속 확인 항목은 보존한다. 검증 전체 판정과 운영 발송 권한은 별도로 유지한다. 적용 전 실행 기록기를 백업하고, 보관 원본을 격리 경로에서 재현한 다음 다음 정규 회차의 상태 파일과 NAS 사본을 확인한다.

```diff
--- a/record_execution.py
+++ b/record_execution.py
@@ -193,13 +193,21 @@
         }
     else:
         review = data.get("official_document_review") or {}
+        captured_errors = set()
         for row in review.get("notices") or []:
-            notices.append({
-                "notice_id": str(row.get("bid") or row.get("공고번호") or ""),
+            notice = str(row.get("bid") or row.get("공고번호") or "")
+            status = row.get("status")
+            item = {
+                "notice_id": notice,
                 "revision": str(row.get("official_revision") or row.get("차수") or ""),
-                "checkpoint_result": "UNVERIFIED",
-                "review_status": row.get("status"),
-            })
+                "checkpoint_result": "FAIL" if status == "REVIEW_FAILED" else "UNVERIFIED",
+                "review_status": status,
+            }
+            if status == "REVIEW_FAILED" and isinstance(row.get("error"), str):
+                item["reason"] = row["error"]
+                if notice and item["reason"]:
+                    captured_errors.add((notice, item["reason"]))
+            notices.append(item)
         for row in data.get("historical_expired_targets") or []:
             notices.append({
                 "notice_id": str(row.get("bid") or row.get("공고번호") or ""),
@@ -209,11 +217,15 @@
                 "deadline": row.get("입찰마감일시"),
             })
         for row in review.get("errors") or []:
+            notice = str(row.get("bid") or "")
+            reason = row.get("error")
+            if isinstance(reason, str) and (notice, reason) in captured_errors:
+                continue
             notices.append({
-                "notice_id": str(row.get("bid") or ""),
+                "notice_id": notice,
                 "revision": "",
                 "checkpoint_result": "FAIL",
-                "reason": row.get("error"),
+                "reason": reason,
             })
         summary = {
             "active_matched": data.get("active_matched"),
```

## 첨부 검토가 보류된 공고의 후속 추적

공식 총건수와 고유 공고 수가 일치한 조회에서 공식 진행상태가 확인되고 상세 검토가 보류된 공고는 게시일·마감·상태를 후속 목록에 보존한다. 첨부 검증 및 차수는 미확인으로 유지한다. 당일 목록이 비거나 후속 공고의 게시일이 조회 범위를 벗어나도 기존 항목을 유지한다. 공식 진행상태가 없거나 목록이 불완전하거나 발송 허용으로 표시된 원본은 새 후속 증거로 채택하지 않는다.

```diff
--- a/water_notice_followup.py
+++ b/water_notice_followup.py
@@ -138,17 +138,24 @@
                 row.get("notice_id"): row.get("displayed_status")
                 for row in proof.get("official_progress", [])
             }
-            verified = []
-            for target in report.get("verified_targets", []):
+            review = report.get("official_document_review") or {}
+            pending = set(review.get("pending_candidates") or [])
+            targets = list(report.get("verified_targets") or [])
+            targets.extend(
+                row for row in report.get("listing") or []
+                if row.get("공고번호") in pending and statuses.get(row.get("공고번호"))
+            )
+            observations = []
+            for target in targets:
                 notice_id = target.get("공고번호") or ""
                 publication = parse_date(target.get("게시일"))
                 deadline = parse_time(target.get("입찰마감일시"))
                 if NOTICE.fullmatch(notice_id) and publication and window[0] <= publication <= window[1]:
-                    verified.append(observation(
+                    observations.append(observation(
                         notice_id, publication, deadline, observed,
                         statuses.get(notice_id), path.name, digest,
                     ))
-            retain(verified)
+            retain(observations)
 
     followups = []
     for row in sorted(current.values(), key=lambda item: item["notice_id"]):
```
