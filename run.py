"""PyInstaller 가 묶을 때 쓰는 시작 파일. 평소에는 `python -m repo_sync` 로 실행한다."""
from repo_sync.app import main

raise SystemExit(main())
