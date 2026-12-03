---
name: branch-done
description: 현재 브랜치 작업을 끝냅니다. 변경을 순차적으로 커밋하고 PR 메시지를 작성해 push한 뒤, GitHub(gh)·GitLab(glab)·Gitea(API) 저장소이면 PR(MR) 생성, 병합, 브랜치 정리까지 합니다. 작업 내역, 채팅 기록, 압축한 대화록, 압축한 세션 transcript(Claude, 있으면 Qwen)를 지정한 폴더에 저장하고, 브랜치명이 레드마인 일감 번호이면 RDE MCP로 일감을 완료 처리합니다.
argument-hint: <저장할 폴더>
disable-model-invocation: true
---

현재 브랜치의 작업을 마무리하고, 결과 문서를 지정한 폴더에 정리합니다. 아래 단계를 순서대로 수행합니다.

## 사전 점검

폴더, 브랜치, 원격 저장소 확인(아래 첫 세 항목)에 실패하면 아무 작업도 하지 않고 이유를 보고한 뒤 멈춥니다. 호스팅·도구 조건은 해당 단계(PR, 압축, 일감 완료)만 건너뛰게 할 뿐 멈추지 않습니다.

- 인자가 없으면 저장할 폴더를 요청합니다. 폴더가 없으면 추측해서 만들지 말고 사용자에게 확인합니다.
- `git branch --show-current`로 브랜치명(`<브랜치>`)을 구합니다. 비어 있거나(detached HEAD) 기본 브랜치이면 멈춥니다. 파일명에는 브랜치명의 `/`를 `-`로 바꿔 씁니다.
- 기본 브랜치(`<기본>`)는 `git symbolic-ref --short refs/remotes/origin/HEAD`에서 `origin/`을 뗀 값으로 정하고, 구할 수 없으면 `main`을 씁니다. `origin` 원격이 없으면 멈춥니다.
- `git remote get-url origin`(`<원격 URL>`)의 호스트로 호스팅 종류(`<호스팅>`)와 PR 단계 수행 여부(`<PR 진행>`)를 정합니다. 아래 순서로 판별하며, 해당 호스팅의 조건이 맞지 않으면 그 이유를 기록해 두고 PR 단계(6·7단계)만 건너뜁니다.
  - GitHub: 호스트가 `github.com`입니다. `gh`가 설치되어 있고 `gh auth status`로 로그인이 확인되어야 합니다. `gh`가 PATH에 없으면 `C:/Program Files/GitHub CLI/gh.exe`를 쓰며, 이후 단계의 `gh` 명령도 모두 이 경로로 실행합니다. 둘 다 없으면 설치되지 않은 것으로 봅니다.
  - GitLab: 호스트가 `gitlab.com`이거나, `glab auth status --hostname <호스트>`로 로그인이 확인되는 호스트입니다. `glab`이 설치되어 있고 로그인되어 있어야 합니다.
  - Gitea: 위에 해당하지 않으면 `python "${CLAUDE_SKILL_DIR}/scripts/gitea.py" check "<원격 URL>"`을 실행합니다. 성공하면 Gitea이고 API 인증과 저장소 접근까지 확인된 것입니다. 실패하면 출력된 이유를 기록합니다. 인증은 `GITEA_TOKEN` 환경변수가 있으면 토큰으로, 없으면 git에 저장된 자격 증명으로 합니다.
  - 그 밖의 호스트: PR 단계를 건너뜁니다.
- `<PR 진행>`이면 이 브랜치에 이미 열린 PR이 있는지 확인합니다(GitLab은 MR이지만 이하 PR로 통칭).
  - GitHub: `gh pr view --json number,state,url`
  - GitLab: `glab mr list --source-branch <브랜치> --all -F json`
  - Gitea: `python "${CLAUDE_SKILL_DIR}/scripts/gitea.py" find "<원격 URL>" <브랜치>` (없으면 아무것도 출력하지 않습니다)

  열린 PR이 있으면 새로 만들지 않고 그 PR을 갱신·병합 대상으로 씁니다. 이미 병합되었거나 닫힌 PR만 있으면 사용자에게 확인합니다.
- `<호스팅>`이 Gitea이면 원격에 접속하는 git 명령(push, pull, ls-remote)은 모두 `python "${CLAUDE_SKILL_DIR}/scripts/gitea.py" git <git 인자...>` 형태로 실행합니다. 인증 오류가 나면 0~2초 무작위로 기다렸다가 최대 3회 재시도하며, 입력 창은 띄우지 않습니다. `gitea.py`의 API 호출도 인증 오류(HTTP 401·403)에 같은 방식으로 재시도합니다.
- 레드마인 일감 완료(13단계) 수행 여부(`<일감 진행>`)를 정합니다. 브랜치명이 숫자로만 이루어져 있고(이 값이 일감 번호입니다) RDE MCP의 `mcp__rde__complete_issue` 도구를 쓸 수 있어야 합니다. 조건이 맞지 않으면 그 이유를 기록해 두고 13단계만 건너뜁니다.
- 7z 실행 파일(`<7z>`)은 PATH의 `7z`를 쓰고, 없으면 `C:/Program Files/7-Zip/7z.exe`를 씁니다. 둘 다 없으면 11단계의 압축과 12단계를 건너뜁니다.
- 시작 시각을 `<yyyymmdd>_<hhnn>`(로컬 시간, 예: `20261125_1034`)으로 한 번만 구해 모든 단계에서 같은 값을 씁니다.
- 11·12단계에서 만들 파일이 이미 있으면 덮어써도 되는지 미리 한 번에 확인합니다. 2·8단계 문서는 덮어쓰지 않고 갱신하며, 10단계는 스크립트가 항상 새로 씁니다.

korean-review와 chat-history 스킬은 호출하지 않습니다. 이 스킬에 포함된 사본(`references/korean-review.md`, `scripts/chat_history.py`)으로 같은 작업을 직접 수행하므로 두 스킬이 설치되어 있지 않아도 동작합니다.

## 산출물

| 단계 | 파일 |
|---|---|
| 2, 3 | `<폴더>/<브랜치>-pr.md` |
| 8, 9 | `<폴더>/<브랜치>.md` |
| 10 | `<폴더>/<브랜치>-chat.md` |
| 11 | `<폴더>/<브랜치>-claude-<yyyymmdd>_<hhnn>.7z` (압축 후 원본 `.txt`는 지움) |
| 12 | `<폴더>/<브랜치>-<세션 UUID>.jsonl.7z`, `<폴더>/<브랜치>-qwen-<세션 UUID>.jsonl.7z`(Qwen 세션이 있을 때) |

## 절차

### A. 커밋과 push

1. 순차 커밋
   - `git status`와 `git diff`로 커밋되지 않은 변경을 확인합니다. 없으면 이 단계를 건너뜁니다.
   - 변경을 논리 단위(기능, 수정, 문서 등)로 나누고, 의존 관계 순서대로(예: 라이브러리·스크립트 → 이를 쓰는 코드·설정 → 문서) 커밋 계획을 세웁니다. 단위가 하나뿐이면 한 번에 커밋합니다.
   - 저장 폴더가 저장소 안에 있으면 그 폴더의 산출물은 커밋 대상에서 뺍니다.
   - 비밀번호, 접속 키, `.env`, 인증서처럼 민감해 보이는 파일이 있으면 커밋 대상에서 빼고 알립니다.
   - 커밋 메시지는 저장소의 기존 형식(예: `feat(scope): ...`)을 따르고, 대화 중 안내받은 커밋 서명 문구가 있으면 끝에 붙입니다.
   - **확인 1:** 커밋 순서별로 파일 목록과 커밋 메시지를 보여 주고 승인을 받은 뒤, 파일을 지정해 `git add <파일>`과 `git commit`을 순서대로 실행합니다. `git add -A`나 `git add .`은 쓰지 않습니다.
2. PR 메시지 작성 — `<브랜치>-pr.md`
   - `git log <기본>..HEAD`, `git diff --stat <기본>...HEAD`로 변경 내용을 확인합니다.
   - 첫 줄은 `# <PR 제목>`으로 쓰고, 제목은 저장소의 기존 커밋·PR 제목 형식을 따릅니다.
   - 본문에는 요약, 주요 변경 사항, 테스트·검증 방법을 적습니다. 대화 중 안내받은 PR 서명 문구가 있으면 본문 끝에 붙입니다.
   - 파일이 이미 있으면 기존 내용을 유지한 채 갱신합니다.
3. PR 메시지 교정 — `${CLAUDE_SKILL_DIR}/references/korean-review.md`를 읽고 그 규칙과 절차에 따라 `<브랜치>-pr.md`를 교정합니다. 그 문서의 '교정 대상' 절에 들어갈 값은 이 단계의 대상 파일입니다.
4. **확인 2:** 아래 내용을 한 번에 보여 주고 승인을 받습니다. 승인하지 않으면 여기서 멈추고, 이미 만든 커밋과 `-pr.md`는 그대로 둡니다.
   - push할 원격 저장소와 브랜치, 커밋 목록
   - `<PR 진행>`이면 호스팅 종류, PR 제목과 본문(`-pr.md` 내용), 대상 브랜치(`<기본>`), 병합 방식(merge commit), 병합 후 삭제할 로컬·원격 브랜치
   - `<PR 진행>`이 아니면 PR 단계를 건너뛰는 이유
   - `<일감 진행>`이면 완료 처리할 일감 번호, 아니면 13단계를 건너뛰는 이유
5. 브랜치 push — `git push -u origin <브랜치>`(Gitea는 `gitea.py git`으로 실행). 강제 push(`--force`)는 하지 않습니다. 거부되면 멈추고 보고합니다.
   - push 직후 8단계에서 쓸 정보(`git log <기본>..HEAD`, `git diff --stat <기본>...HEAD`)를 확보해 둡니다.

### B. PR (`<PR 진행>`일 때만)

`<PR 진행>`이 아니면 6·7단계를 건너뛰고 8단계로 갑니다. 브랜치는 그대로 두고, 보고에 PR을 직접 만들어야 한다고 적습니다.

6. PR 생성 — `-pr.md`의 첫 줄(`# ` 제외)을 제목으로, 둘째 줄부터를 본문으로 씁니다. 끝나면 PR 번호와 URL을 확보해 둡니다.
   - GitHub:

     ```bash
     tail -n +2 "<폴더>/<브랜치>-pr.md" | gh pr create --base <기본> --head <브랜치> --title "<PR 제목>" --body-file -
     ```

     이미 열린 PR이 있으면 `gh pr edit <번호> --title "<PR 제목>" --body-file -`로 제목과 본문을 갱신합니다.
   - GitLab:

     ```bash
     glab mr create --source-branch <브랜치> --target-branch <기본> --title "<PR 제목>" --description "$(tail -n +2 "<폴더>/<브랜치>-pr.md")" --yes
     ```

     이미 열린 MR이 있으면 `glab mr update <번호> --title "<PR 제목>" --description "$(tail -n +2 "<폴더>/<브랜치>-pr.md")"`로 갱신합니다.
   - Gitea: 열린 PR이 있으면 갱신하고 없으면 만듭니다. 출력 JSON의 `number`, `url`을 씁니다.

     ```bash
     python "${CLAUDE_SKILL_DIR}/scripts/gitea.py" pr "<원격 URL>" <기본> <브랜치> "<폴더>/<브랜치>-pr.md"
     ```
7. 병합과 정리
   - merge commit 방식으로 병합합니다. CI 실패, 리뷰 필요, 충돌 때문에 병합할 수 없으면 `--admin` 등으로 우회하지 말고 이 단계를 멈춘 뒤 8단계로 갑니다.
     - GitHub: `gh pr merge <번호> --merge`
     - GitLab: `glab mr merge <번호> --yes` 실행 후 `glab mr view <번호> -F json`의 `state`가 `merged`인지 확인합니다. 파이프라인 대기로 자동 병합만 예약되었거나 병합되지 않았으면 병합하지 못한 것으로 보고 멈춥니다.
     - Gitea: `python "${CLAUDE_SKILL_DIR}/scripts/gitea.py" merge "<원격 URL>" <번호>`. 스크립트가 병합 완료까지 확인하며, 실패하면 이유를 출력하고 0이 아닌 값으로 끝납니다.
   - `git switch <기본>` 후 `git pull --ff-only`로 최신화합니다.
   - `git branch -d <브랜치>`로 로컬 브랜치를 지웁니다. 병합되지 않았다고 거부되면 `-D`로 강제하지 말고 보고합니다.
   - `git ls-remote --exit-code --heads origin <브랜치>`로 원격 브랜치가 남아 있는지 확인하고, 남아 있으면 `git push origin --delete <브랜치>`로 지웁니다. 저장소 설정으로 이미 지워졌으면 건너뜁니다.
   - Gitea이면 위 git 명령 중 원격에 접속하는 것(pull, ls-remote, push)을 `gitea.py git`으로 실행합니다.

### C. 기록

8. 작업 내역 문서 갱신 — `<브랜치>.md`
   - 5단계에서 확보한 커밋·변경 파일 정보와, 현재 세션에서 논의·결정한 내용(배경, 결정 사항과 이유, 검증 결과, 남은 과제)을 함께 정리합니다.
   - PR 번호·URL과 병합 결과를 적습니다. PR 단계를 건너뛰었거나 병합하지 못했으면 그 이유를 적습니다.
   - 파일이 이미 있으면 기존 내용과 구조를 유지한 채 새 내용만 반영합니다. 없으면 새로 작성합니다.
9. 작업 내역 문서 교정 — 3단계와 같은 방법으로 `<브랜치>.md`를 교정합니다.
10. 채팅 기록 저장 — `<브랜치>-chat.md`. `python`이 없으면 `python3`을 사용합니다.

    ```bash
    python "${CLAUDE_SKILL_DIR}/scripts/chat_history.py" "<폴더>/<브랜치>-chat.md" "${CLAUDE_SESSION_ID}"
    ```

    프롬프트에 비밀번호, 접속 키, 개인정보처럼 보이는 내용이 있으면 내용을 인용하지 말고 종류만 알린 뒤 마스킹 여부를 묻습니다.
11. 대화록 저장 — 내장 `/export` 명령은 스킬에서 실행할 수 없으므로 스크립트로 대신 저장합니다.

    ```bash
    python "${CLAUDE_SKILL_DIR}/scripts/export_session.py" "<폴더>/<브랜치>-claude-<yyyymmdd>_<hhnn>" "${CLAUDE_SESSION_ID}"
    ```

    스크립트 출력의 마지막 줄이 현재 세션의 transcript 경로입니다. 12단계에서 이 경로를 씁니다.

    만든 `.txt`를 최고 압축률로 압축하고 원본은 지웁니다(`-sdel`은 압축에 성공한 뒤에만 원본을 지웁니다). `<7z>`가 없으면 `.txt`를 그대로 둡니다.

    ```bash
    <7z> a -t7z -mx=9 -sdel "<폴더>/<브랜치>-claude-<yyyymmdd>_<hhnn>.7z" "<폴더>/<브랜치>-claude-<yyyymmdd>_<hhnn>.txt"
    ```
12. transcript 압축 — 최고 압축률로 압축합니다. 11·12단계에서 대상 압축 파일이 이미 있고 덮어쓰기 승인을 받았으면 먼저 지운 뒤 압축합니다. 그대로 두면 7z가 기존 압축 파일에 내용을 추가합니다.
    - Claude 세션: `<브랜치>-<세션 UUID>.jsonl.7z`

      ```bash
      <7z> a -t7z -mx=9 "<폴더>/<브랜치>-<세션 UUID>.jsonl.7z" "<transcript 경로>"
      ```
    - Qwen 세션: `~/.qwen/projects/*/chats/<세션 UUID>.jsonl`이 있으면 `<브랜치>-qwen-<세션 UUID>.jsonl.7z`로 압축합니다. 없으면 건너뜁니다.

      ```bash
      <7z> a -t7z -mx=9 "<폴더>/<브랜치>-qwen-<세션 UUID>.jsonl.7z" "<Qwen 세션 경로>"
      ```

    transcript에는 이 단계까지의 기록만 담깁니다.

### D. 일감 완료 (`<일감 진행>`일 때만)

`<일감 진행>`이 아니면 13단계를 건너뛰고, 보고에 일감을 직접 완료 처리해야 한다고 적습니다.

13. 레드마인 일감 완료 — `mcp__rde__complete_issue`로 `<브랜치>.md`를 일감 댓글로 올리고 나머지 산출물을 첨부한 뒤 일감을 완료 처리합니다.
    - 첨부 대상은 이번 실행에서 만든 `<브랜치>-chat.md`, `<브랜치>-pr.md`, `<브랜치>-*.7z`(11·12단계)입니다. 만들지 못한 파일은 빼고, 이전 실행에서 남은 7z 파일은 넣지 않습니다. 11단계 압축을 건너뛰었으면 `.txt`를 대신 첨부합니다.
    - 경로는 모두 절대 경로로 넘깁니다. 도구는 이름이 정확히 `<일감 번호>.md`인 파일을 댓글 본문으로 쓰므로 `<브랜치>.md`를 반드시 포함합니다.
    - **확인 3:** 내용이 레드마인 서버로 나가므로 일감 번호, 댓글로 올릴 `<브랜치>.md` 내용, 첨부 파일 목록을 보여 주고 승인을 받습니다. 첨부 파일에 대외비나 개인정보가 없는지 확인하도록 안내합니다. 승인하지 않으면 호출하지 않습니다.

      ```text
      complete_issue(issue_id=<브랜치>, files=["<폴더>/<브랜치>.md", "<폴더>/<브랜치>-chat.md", "<폴더>/<브랜치>-pr.md", "<폴더>/<브랜치>-....7z", ...])
      ```
    - 실패하면 재시도하지 않고 오류를 보고합니다.

## 보고 형식

단계마다 한 줄로 결과(완료/건너뜀/중단과 이유)를 적고, 마지막에 PR URL(있으면)과 만든 파일 목록을 덧붙입니다. 교정 단계는 korean-review 보고 형식의 첫 줄만 옮깁니다.

## 저장할 폴더
$ARGUMENTS
