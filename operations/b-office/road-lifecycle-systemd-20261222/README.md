# B서버 도로공사 lifecycle 예약의 systemd 이전

2026-12-22 KST, `bid-server-b`의 기존 읽기 전용 도로공사 lifecycle 예약을 systemd timer로 이전했다.

## 반영 상태
- 사용자가 B서버의 자기 터미널에서 관리자 비밀번호를 직접 입력해 service/timer를 설치하고 timer를 활성화했다. 비밀번호를 수집하거나 저장하지 않았다.
- `bid-b-road-lifecycle.timer`: enabled / active / waiting 확인.
- 기존 일정을 유지: 월~금 07~21시 매시 15분·45분.
- 다음 systemd 실행은 확인 당시 2026-12-22 14:15 KST. 문서 작성 시점에는 이 timer의 첫 실행이 아직 도래하지 않았다.
- 같은 실행기의 마지막 cron 실행은 13:45:01~13:45:56, exit=0을 확인했다. 이것을 systemd 실행 성공으로 혼동하지 않는다.
- 기존 lifecycle cron 한 줄만 주석 처리했다. 나머지 crontab이 바뀌지 않았음을 비교 확인했다.
- 변경 전 crontab은 서버의 접근 제한 백업으로 저장했다:
  `/home/bidadmin/bid-sync/backups/crontab_20261222_134841_431781_before_road_lifecycle_systemd.txt`
- 공통 도로공사 실행 잠금, 읽기 전용/NO_SEND, 기존 수집 코드 무결성 확인 및 출력 경로를 유지한다. 다른 도로공사 timer는 변경하지 않았다.

## 저장 파일
- `bid-b-road-lifecycle.service`: 기존 읽기 전용 실행기를 bidadmin 권한으로 실행.
- `bid-b-road-lifecycle.timer`: 기존 cron 일정과 같은 systemd 예약.
- `disable_road_lifecycle_cron.py`: 설치·활성 상태와 unit 일치를 검증한 뒤 정확히 해당 cron 한 줄만 비활성화하는 도구.
- 이 문서.

운영 crontab 원본, 인증 설정, 수집 자료 및 발송 이력은 포함하지 않는다.

## 재설치
기존 경로에 동일한 검토본을 준비한 후 B서버의 사용자 터미널에서 실행한다.

```bash
sudo bash -c 'install -m 0644 /home/bidadmin/bid-sync/recovery-v1/proposed/bid-b-road-lifecycle.service /home/bidadmin/bid-sync/recovery-v1/proposed/bid-b-road-lifecycle.timer /etc/systemd/system/ && systemctl daemon-reload && systemctl enable --now bid-b-road-lifecycle.timer'
python3 disable_road_lifecycle_cron.py
```

관리자 인증은 설치한 터미널에 적용될 수 있으므로 다른 원격 세션에서 인증이 공유된다고 가정하지 않는다. 비밀번호를 채팅이나 스크립트에 적지 않는다.

cron 비활성화 도구는 다른 예약을 건드리지 않는다. 예상과 다른 활성 lifecycle 항목, 변경된 unit, 검토 도중 변경된 crontab을 발견하면 중단한다. 이미 해당 cron이 비활성화된 경우에는 반복 변경하지 않는다.

## 검증
```bash
systemd-analyze verify /etc/systemd/system/bid-b-road-lifecycle.service /etc/systemd/system/bid-b-road-lifecycle.timer
systemd-analyze calendar 'Mon..Fri *-*-* 07..21:15,45:00'
systemctl is-enabled bid-b-road-lifecycle.timer
systemctl is-active bid-b-road-lifecycle.timer
systemctl list-timers bid-b-road-lifecycle.timer --no-pager
systemctl show bid-b-road-lifecycle.service -p Result -p ExecMainStatus -p ExecMainStartTimestamp
```

unit 검증, 달력 해석 및 설치본/준비본 바이트 일치 확인을 통과했다. cron 보완 도구의 구문 검사와 실제 적용 후 재읽기 비교를 통과했다. 첫 timer 실행 후에는 service 결과와 기존 `collector-logs/road_lifecycle_*.log`의 FINISH exit 값을 추가 확인한다.

## 복구
먼저 B서버 관리자 터미널에서 timer를 중지·비활성화한다.

```bash
sudo systemctl disable --now bid-b-road-lifecycle.timer
```

그 다음 bidadmin crontab에서 `DISABLED_BY_ROAD_SYSTEMD_20261222`로 표시한 lifecycle 한 줄만 기존 활성 줄로 되돌린다. 전체 과거 crontab을 덮어쓰면 그 이후 다른 예약 변경을 잃을 수 있으므로 현재 내용과 백업을 비교한다. 운영 자료·발송 이력·다른 timer는 복구 과정에서도 수정하지 않는다.
