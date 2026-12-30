# uniqure-press-release-alert

## 유니큐어 미니갤 ㅎㅇ 새 글 알림

[실행 기록](https://github.com/PJS-creator/uniqure-press-release-alert/actions/workflows/watch_dcinside_ha.yml)에서 목록 조회 여부와 새 글 수를 볼 수 있습니다.

- cron-job.org가 매시 정각에 `main`의 `watch_dcinside_ha.yml`을 호출합니다. GitHub 예약 실행은 매시 27분에 최근 55분 이내의 정규 호출에서 실제 목록을 읽었는지 확인합니다. 호출이 누락되거나 RSS만 확인한 경우에는 목록을 다시 조회합니다.
- GitHub 실행 서버의 임시 Chrome 세션에서 공개 목록을 읽습니다. 이 기능은 허가된 개인 용도로만 사용하세요. 로그인 정보나 기존 브라우저 쿠키를 사용하지 않습니다.
- Google 알리미 RSS 주소는 Actions 비밀값 `DC_GOOGLE_ALERTS_FEED`에 저장합니다. 유니큐어 미니갤 글 주소와 작성자·시간 표시가 일치하는 항목만 보조 알림에 사용합니다. 검색 결과에는 지연이나 누락이 있을 수 있습니다.
- 공개 이슈에는 제목과 원문 링크를 남기고 저장소 소유자를 지정합니다. 본문은 복제하지 않습니다.
- `state_dcinside_ha.json`의 `scanned_through`는 연속으로 확인한 목록의 마지막 번호입니다. RSS만 읽은 경우에는 이 번호를 유지하고 이슈 번호를 따로 기록합니다. 두 경로가 모두 실패하면 작업을 실패로 표시합니다.

### 테스트

Actions에서 **Watch DCInside (uniqure, ㅎㅇ)** 를 선택하고 **Run workflow**의 `dry_run`을 체크하면 이슈와 저장 기록을 변경하지 않고 목록, RSS, 이슈 조회 권한, 담당자 지정 가능 여부를 확인합니다.

오프라인 테스트는 Python에 `requests`와 `beautifulsoup4`를 설치한 뒤 `python -m unittest -v test_dcinside_ha`로 실행합니다. 테스트에서는 이슈 생성과 응답을 모의 처리합니다.
