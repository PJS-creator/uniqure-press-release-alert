# uniqure-press-release-alert

## 유니큐어 미니갤 ㅎㅇ 새 글 알림

[GitHub 실행 기록](https://github.com/PJS-creator/uniqure-press-release-alert/actions/workflows/watch_dcinside_ha.yml)에서 목록 확인 여부와 새 글 수를 확인할 수 있습니다.

- cron-job.org가 10분 간격으로 `main`의 `watch_dcinside_ha.yml`을 호출합니다. GitHub의 매시 27분 보조 실행은 최근 15분 내 정규 호출에서 목록을 확인하지 못했을 때만 실행합니다.
- 허가받은 개인 용도에 한해 임시 Chrome 세션에서 공개 목록을 확인합니다. 기존 브라우저 쿠키를 사용하지 않습니다. 접근이 제한되면 검색 반영이 늦거나 누락될 수 있는 Google 알리미 RSS를 확인합니다.
- 새 글을 찾으면 공개 이슈에 글 번호와 원문 링크를 남기고 저장소 소유자를 지정합니다. 제목과 본문은 이슈, 공개 저장 파일, 작업 요약에 포함하지 않습니다.
- 원문 페이지의 글 번호와 작성자를 다시 확인한 후 비공개 보관함의 `posts/글번호.txt`에 제목, 작성 시각, 원문 주소, 저장 시각, 본문 텍스트를 보관합니다. 이미지와 외부 자료는 링크만 기록합니다. 처음 저장한 문서는 덮어쓰지 않습니다.
- 본문을 읽지 못해도 새 글 알림은 발송합니다. 저장하지 못한 번호는 `pending_archive`에 남겨 목록을 읽을 수 있을 때 재시도합니다. 실패가 반복되면 해당 글의 재시도 간격을 최대 하루까지 늘립니다. 저장 전에 삭제된 글은 복원할 수 없습니다.
- `state_dcinside_ha.json`의 `scanned_through`는 연속으로 확인한 목록의 마지막 번호입니다. RSS만 읽은 경우에는 이 번호를 유지합니다. 두 경로가 모두 실패하면 작업이 실패로 표시됩니다.

## 운영과 테스트

Actions 비밀값 `DC_GOOGLE_ALERTS_FEED`는 피드 조회에만, `DC_HA_ARCHIVE_KEY`는 전용 비공개 저장소에 쓰고 검증할 때만 사용합니다. 보관함을 공개로 전환하지 마세요. 공개 여부 확인에 문제가 생기면 새 본문 저장을 보류합니다.

- **dry_run**을 체크하면 실제 목록과 피드, 과거 글 추출 및 이슈 조회 권한을 점검합니다. 알림과 저장 기록은 변경하지 않습니다.
- **archive_test**를 체크하면 합성 문서로 비공개 임시 브랜치 쓰기와 재조회만 확인합니다. 검증 후 테스트 브랜치를 제거합니다.
- 오프라인 테스트는 Python에 `requests`와 `beautifulsoup4`를 설치한 뒤 `python -m unittest -v test_dcinside_ha`로 실행합니다.
