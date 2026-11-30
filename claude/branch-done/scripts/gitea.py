"""Gitea 저장소의 PR 조회·생성·병합과, 인증 오류 재시도가 붙은 git 명령 실행을 맡습니다.

사용법:
  python gitea.py check <원격 URL>                              Gitea 저장소인지와 접근 권한 확인
  python gitea.py find  <원격 URL> <브랜치>                      브랜치의 PR을 JSON으로 출력(없으면 출력 없음)
  python gitea.py pr    <원격 URL> <기본 브랜치> <브랜치> <파일>  열린 PR이 있으면 갱신, 없으면 생성
  python gitea.py merge <원격 URL> <PR 번호>                     merge commit으로 병합하고 결과 확인
  python gitea.py git   <git 인자...>                            git 명령 실행

인증: GITEA_TOKEN 환경변수가 있으면 토큰으로, 없으면 `git credential fill`로 얻은 계정으로 Basic 인증합니다.
인증 오류(HTTP 401·403, git 인증 실패 문구)가 나면 0~2초 무작위로 기다렸다가 최대 3회 재시도합니다.
PR 파일의 첫 줄(`# ` 제외)은 제목, 둘째 줄부터는 본문입니다.
"""
import base64
import json
import os
import random
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

RETRIES = 3
AUTH_ERROR = re.compile(
    r"authentication failed|invalid username or password|could not read username"
    r"|terminal prompts disabled|unauthorized|\b40[13]\b", re.I)
# 입력 창을 띄우면 응답 없이 멈추므로 막습니다. 빈 GIT_ASKPASS는 core.askpass·SSH_ASKPASS로도 넘어가지 않게 합니다.
NO_PROMPT = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_ASKPASS": "", "GCM_INTERACTIVE": "never"}


class ApiError(Exception):
    def __init__(self, code, body):
        super().__init__(f"HTTP {code}: {body}")
        self.code = code


def wait():
    time.sleep(random.uniform(0, 2))


def parse_remote(url):
    """원격 URL에서 (웹 주소 후보 목록, owner/repo)를 구합니다."""
    if url.startswith(("http://", "https://")):
        u = urllib.parse.urlsplit(url)
        parts = u.path.strip("/").removesuffix(".git").split("/")
        netloc = u.netloc.rsplit("@", 1)[-1]
        bases = [f"{u.scheme}://{netloc}" + "".join("/" + p for p in parts[:-2])]
    else:  # ssh://git@host:port/owner/repo.git, git@host:owner/repo.git
        m = re.match(r"^(?:ssh://)?(?:[^@/]+@)?([^:/]+)(?::\d+)?[:/](.+)$", url)
        if not m:
            sys.exit(f"원격 URL을 해석할 수 없습니다: {url}")
        parts = m.group(2).strip("/").removesuffix(".git").split("/")
        bases = [f"https://{m.group(1)}", f"http://{m.group(1)}"]
    if len(parts) < 2:
        sys.exit(f"원격 URL에서 owner/repo를 찾을 수 없습니다: {url}")
    return bases, "/".join(parts[-2:])


class Gitea:
    def __init__(self, remote):
        self.bases, self.repo = parse_remote(remote)
        self.base = self.bases[0]
        self._auth = None

    def auth(self):
        if self._auth is None:
            token = os.environ.get("GITEA_TOKEN")
            if token:
                self._auth = "token " + token
            else:
                u = urllib.parse.urlsplit(self.base)
                out = subprocess.run(["git", "credential", "fill"], input=f"protocol={u.scheme}\nhost={u.netloc}\n\n",
                                     capture_output=True, text=True, encoding="utf-8", env=NO_PROMPT).stdout
                cred = dict(line.split("=", 1) for line in out.splitlines() if "=" in line)
                if not cred.get("username") or not cred.get("password"):
                    sys.exit("Gitea 인증 정보를 찾지 못했습니다. GITEA_TOKEN 환경변수를 설정하거나 git 자격 증명을 저장하세요.")
                pair = f"{cred['username']}:{cred['password']}".encode()
                self._auth = "Basic " + base64.b64encode(pair).decode()
        return self._auth

    def call(self, method, path, data=None, auth=True):
        body = None if data is None else json.dumps(data).encode()
        for attempt in range(RETRIES + 1):
            req = urllib.request.Request(self.base + "/api/v1" + path, data=body, method=method)
            req.add_header("Accept", "application/json")
            if body is not None:
                req.add_header("Content-Type", "application/json")
            if auth:
                req.add_header("Authorization", self.auth())
            try:
                with urllib.request.urlopen(req, timeout=30) as r:
                    text = r.read().decode("utf-8")
                    return json.loads(text) if text.strip() else None
            except urllib.error.HTTPError as e:
                if auth and e.code in (401, 403) and attempt < RETRIES:
                    print(f"인증 오류(HTTP {e.code})로 재시도합니다 ({attempt + 1}/{RETRIES})", file=sys.stderr)
                    wait()
                    continue
                raise ApiError(e.code, e.read().decode("utf-8", "replace")) from None

    def resolve(self):
        """Gitea API 주소를 찾고 저장소 접근을 확인합니다. Gitea 버전을 돌려줍니다."""
        reason = "Gitea API 응답이 없습니다"
        for base in self.bases:
            self.base = base
            try:
                try:
                    info = self.call("GET", "/version", auth=False)
                except ApiError as e:
                    if e.code not in (401, 403):
                        raise
                    info = self.call("GET", "/version")
                if not isinstance(info, dict) or "version" not in info:
                    continue
                self.call("GET", f"/repos/{self.repo}")
                return info["version"]
            except (ApiError, OSError, ValueError) as e:
                reason = f"{base}: {e}"
        sys.exit(f"Gitea 저장소가 아니거나 접근할 수 없습니다 ({reason})")


def find_pr(g, branch):
    found, page = [], 1
    while items := g.call("GET", f"/repos/{g.repo}/pulls?state=all&limit=50&page={page}"):
        found += [p for p in items if p["head"]["ref"] == branch
                  and ((p["head"].get("repo") or {}).get("full_name") or "").lower() == g.repo.lower()]
        page += 1
    found.sort(key=lambda p: p["state"] != "open")
    if not found:
        return None
    p = found[0]
    return {"number": p["number"], "state": "merged" if p.get("merged") else p["state"], "url": p["html_url"]}


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    cmd, args = (sys.argv[1], sys.argv[2:]) if len(sys.argv) > 1 else ("", [])

    if cmd == "git":
        for attempt in range(RETRIES + 1):
            r = subprocess.run(["git", *args], capture_output=True, text=True, encoding="utf-8", errors="replace",
                               env=NO_PROMPT)
            sys.stdout.write(r.stdout)
            sys.stderr.write(r.stderr)
            if r.returncode == 0 or attempt == RETRIES or not AUTH_ERROR.search(r.stderr):
                sys.exit(r.returncode)
            print(f"인증 오류로 재시도합니다 ({attempt + 1}/{RETRIES})", file=sys.stderr)
            wait()

    usage = {"check": 1, "find": 2, "pr": 4, "merge": 2}
    if usage.get(cmd) != len(args):
        sys.exit(__doc__)
    g = Gitea(args[0])
    version = g.resolve()

    if cmd == "check":
        print(f"gitea {version} {g.base} {g.repo}")
    elif cmd == "find":
        pr = find_pr(g, args[1])
        if pr:
            print(json.dumps(pr, ensure_ascii=False))
    elif cmd == "pr":
        base_branch, branch, path = args[1:]
        with open(path, encoding="utf-8") as f:
            lines = f.read().splitlines()
        data = {"title": lines[0].lstrip("#").strip(), "body": "\n".join(lines[1:]).strip() + "\n"}
        cur = find_pr(g, branch)
        if cur and cur["state"] == "open":
            p = g.call("PATCH", f"/repos/{g.repo}/pulls/{cur['number']}", data)
        else:
            p = g.call("POST", f"/repos/{g.repo}/pulls", {**data, "base": base_branch, "head": branch})
        print(json.dumps({"number": p["number"], "url": p["html_url"]}, ensure_ascii=False))
    elif cmd == "merge":
        path = f"/repos/{g.repo}/pulls/{args[1]}"
        for _ in range(10):  # PR을 만든 직후에는 Gitea가 충돌 검사를 마칠 때까지 mergeable이 false입니다.
            if g.call("GET", path).get("mergeable"):
                break
            time.sleep(1)
        try:
            g.call("POST", path + "/merge", {"Do": "merge"})
        except ApiError as e:
            sys.exit(f"병합하지 못했습니다 ({e})")
        p = g.call("GET", path)
        if not p.get("merged"):
            sys.exit("병합 요청 후에도 PR이 병합되지 않았습니다.")
        print(json.dumps({"number": p["number"], "merged": True, "url": p["html_url"],
                          "merge_commit": p.get("merge_commit_sha")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
