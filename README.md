# repo-sync

홈 폴더 안의 git 저장소를 한 화면에서 관리하는 데스크톱 프로그램입니다. Windows 와 macOS 에서 같은 화면으로 동작합니다.

![주 화면](docs/screenshots/01-main-changes.png)

시스템의 어두운 모드와 밝은 모드를 그대로 따릅니다.

![밝은 모드](docs/screenshots/12-light-mode.png)

## 준비물

- `git`: 프로그램이 시스템의 `git` 명령을 그대로 부릅니다.
- `gh` (GitHub CLI): GitHub 저장소 만들기와 Pages 설정에 씁니다. `gh auth login` 으로 로그인해 둔 상태를 그대로 이용하며, 프로그램은 토큰을 저장하지 않습니다.
- `gh` 가 없거나 로그인되어 있지 않으면 GitHub 기능만 꺼지고 안내 문구가 보입니다. 나머지 기능은 그대로 쓸 수 있습니다.

## 설치와 실행

### 실행 파일로 쓰기

[릴리스](https://github.com/leekh4232/repo-sync/releases)에서 내려받습니다.

- macOS (Apple Silicon): `repo-sync-macos-arm64.zip` 을 풀어 `repo-sync.app` 을 실행합니다.
- Windows: `repo-sync-windows-x64.exe` 를 실행합니다.
- 서명하지 않은 프로그램이라 처음 열 때 경고가 뜹니다. macOS 는 앱을 오른쪽 클릭해 「열기」를 고르고, 그래도 열리지 않으면 터미널에서 `xattr -cr repo-sync.app` 을 실행합니다. Windows 는 「추가 정보 → 실행」을 누릅니다.

### 소스로 실행하기

Python 3.11 이상이 필요합니다.

```sh
git clone https://github.com/leekh4232/repo-sync.git
cd repo-sync
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e .
python -m repo_sync
```

처음 실행하면 홈 폴더를 묻습니다. 기본값은 `~/workspace` 이고, 위쪽의 「홈 폴더 변경」으로 언제든 바꿀 수 있습니다.

## 기능

### 저장소 목록과 파일 탐색

- 왼쪽에 홈 폴더 안의 git 저장소가 모두 보입니다. 하위 폴더 안에 있는 저장소도 찾습니다.
- 저장소마다 상태가 표시됩니다: `변경 n`, `↑n`(앞섬), `↓n`(뒤처짐), `충돌 n`, `추적 없음`, `분리된 HEAD`, `최신`.
- 항목을 펼치거나 두 번 누르면 파일 탐색기처럼 안으로 들어갑니다. 「← 뒤로」, 「↑ 위로」, 「저장소 목록」으로 이동합니다.
- 파일을 고르면 오른쪽 「파일」 탭에 내용이 보입니다.
- 앞섬·뒤처짐은 마지막으로 원격을 확인한 시점 기준입니다. 「원격 확인」을 누르면 모든 저장소를 fetch 해 새로 계산합니다.

### 일괄 작업

모든 저장소 또는 체크한 저장소에 한 번에 작업합니다. 작업 종류는 다섯 가지 중에서 고릅니다.

- 동기화: pull → 커밋 → push
- Pull 만: 원격 변경만 받습니다. 커밋하지 않은 변경은 건드리지 않습니다.
- 커밋만: 변경을 모두 커밋합니다. 추적 브랜치가 없는 저장소도 커밋합니다.
- Push 만: 이미 만든 커밋만 올립니다.
- 커밋 + Push: 변경을 모두 커밋한 뒤 올립니다. pull 은 하지 않으므로 원격이 앞서 있으면 push 가 실패로 표시됩니다.

![일괄 작업 결과](docs/screenshots/05-sync-result.png)

- 실행할 때마다 홈 폴더를 다시 훑습니다. 새로 생긴 저장소도 그 자리에서 대상이 됩니다.
- 커밋 메시지 기본값은 `auto commit <날짜 시각> (<컴퓨터 이름>)` 이며 실행 전에 고칠 수 있습니다.
- 저장소마다 결과가 성공·건너뜀·실패·충돌 중 하나로, 이유와 함께 목록에 남습니다.
- 건너뛰는 경우: 병합·리베이스 진행 중, 분리된 HEAD, 추적 브랜치 없음.
- `.env`, `credentials.json`, `token.json`, `*.pem` 같은 비밀 파일로 보이는 새 파일이 있으면 그 저장소는 자동 커밋하지 않고 건너뜁니다. `.gitignore` 에 넣거나 「변경 사항」 탭에서 직접 커밋한 뒤 다시 실행하세요.
- pull 은 병합(merge) 방식입니다. 저장소의 `pull.rebase` 설정과 상관없이 병합으로 받습니다.
- 커밋하지 않은 변경이 원격 변경과 같은 파일을 건드려 pull 이 거부되면, 그 변경을 먼저 커밋한 뒤 병합합니다. 이때 충돌이 나면 아래 충돌 화면으로 이어집니다.
- 기록된 커밋보다 뒤처진 서브모듈 폴더는 자동 커밋에서 뺍니다. 서브모듈 포인터가 과거로 되돌아가는 커밋을 막기 위해서입니다.

### 충돌 처리

충돌은 자동으로 풀지 않습니다. 충돌이 난 저장소는 그 상태로 멈추고, 결과 목록에서 그 저장소를 고르면 충돌 화면이 열립니다.

![충돌 해결](docs/screenshots/06-conflict.png)

- 충돌 파일마다 내 것 / 원격 것 / 결과를 나란히 보여 줍니다.
- 파일마다 「내 것 사용」, 「원격 것 사용」, 「직접 편집한 결과로 저장」 중 하나를 고릅니다. 고른 뒤에도 다시 바꿀 수 있습니다.
- 모두 고르고 「해결 완료」를 누르면 이어서 커밋·push 합니다.
- 「취소(되돌리기)」는 병합을 취소하고 pull 전 상태로 돌아갑니다. 프로그램을 껐다 켠 뒤에도 되돌릴 수 있습니다.
- 「나중에 하기」로 닫아 둔 충돌은 저장소를 고른 뒤 「충돌 해결…」 버튼으로 다시 엽니다.

### 저장소 관리

왼쪽에서 저장소를 고르면 오른쪽에서 다룹니다.

- 변경 사항: 변경된 파일과 diff 보기, 스테이지·언스테이지, 커밋, 커밋 + Push
- 히스토리: 커밋 목록(그래프 표시), 커밋을 고르면 바뀐 파일과 diff
- 브랜치: 로컬·원격 브랜치 보기, 전환, 새 브랜치 만들기
- Pull / Push: 위쪽 버튼. 추적 브랜치가 없는 브랜치를 Push 하면 `origin` 에 같은 이름으로 올리고 추적을 겁니다

### 새 저장소

홈 폴더에 새 폴더를 만들고 `git init` 합니다. README 와 .gitignore 를 만들지 고를 수 있습니다.

- 「GitHub 저장소도 함께 만들기」를 켜면 이름·설명·공개 범위를 정해 GitHub 저장소를 만들고, `origin` 으로 연결한 뒤 첫 push 까지 합니다.
- README 와 .gitignore 를 모두 끄면 커밋이 없어 올릴 것이 없으므로, 원격 연결까지만 합니다.

### GitHub Pages

고른 저장소의 「GitHub Pages」 탭에서 설정합니다.

![GitHub Pages](docs/screenshots/10-pages.png)

- 현재 상태와 사이트 주소를 보여 줍니다.
- 켜기·끄기, 소스 선택(브랜치와 폴더 `/` 또는 `/docs`, 또는 GitHub Actions)을 할 수 있습니다.
- `origin` 이 GitHub 저장소일 때만 쓸 수 있습니다.

## 개발

```sh
pip install -e ".[dev]"
python -m pytest
```

- git 로직은 `repo_sync/core` 에, 화면은 `repo_sync/ui` 에 있습니다. `core` 는 PySide6 를 쓰지 않습니다.
- 테스트는 임시 폴더에 저장소를 만들어 돌립니다. GitHub 기능은 `gh` 호출을 흉내 내어 확인하므로 실제 GitHub 에는 닿지 않습니다.

## 빌드와 배포

```sh
pyinstaller --noconfirm repo-sync.spec
```

- macOS 에서는 `dist/repo-sync.app`, Windows 에서는 `dist/repo-sync.exe` 가 만들어집니다. 각 OS 의 실행 파일은 그 OS 에서만 만들 수 있습니다.
- 경로에 대괄호(`[`, `]`)가 들어 있는 폴더에서 빌드하면 실행할 때 `No module named '_pyi_rth_utils'` 오류가 납니다. 대괄호가 없는 경로로 복사해 빌드하세요.
- GitHub Actions 의 `build` 워크플로가 두 OS 에서 테스트와 빌드를 돌립니다. Actions 화면에서 수동으로 실행할 수 있습니다.
- `v` 로 시작하는 태그를 push 하면 빌드 결과가 릴리스에 첨부됩니다.

```sh
git tag v0.1.0
git push origin v0.1.0
```
