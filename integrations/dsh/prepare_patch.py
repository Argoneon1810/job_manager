#!/usr/bin/env python3
"""DeepSeek Harness(dsh) 로컬 패치 생성 · 환경 진단 도우미 (Python 3 표준 라이브러리 전용).

권한 및 안전 경계:
- 전역 ~/.dsh/ 설정, .githooks/, 패키지 설치, 프로세스 자동 실행을 일절 수행하지 않는다.
- 저장소 밖 지정 폴더(기본: ~/.config/job-manager/dsh/)에만 격리 DSH_HOME, 빈 empty-agents/,
  로컬 패치 YAML 1개를 생성하고, 사용자가 복사해 실행할 1줄 명령과 삭제(원복) 명령만 출력한다.
- 입력한 baseURL이 루프백(127.0.0.1/localhost/::1) 또는 사설망(RFC1918)이 아닌 외부 인터넷 주소면
  --allow-remote-llm 명시 동의 없이는 패치 생성을 거부한다.
"""
from __future__ import annotations

import argparse
import ipaddress
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

sys.dont_write_bytecode = True

VERIFIED_DSH_VERSION = "0.2.3-alpha.4"
MIN_RECOMMENDED_CONTEXT = 131072
HARD_MIN_CONTEXT = 65536
SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent.parent
BASE_TEMPLATE = SCRIPT_DIR / "local-web.base.patch.yml"
PUBLIC_SEARCH_PLUGIN = SCRIPT_DIR / "local-public-search.mjs"


def is_local_or_private_url(base_url: str) -> tuple[bool, str]:
    parsed = urllib.parse.urlparse(base_url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return False, "유효한 http:// 또는 https:// 주소가 아닙니다."
    host = parsed.hostname.strip().lower()
    if host in ("localhost", "127.0.0.1", "::1") or host.endswith(".local"):
        return True, f"로컬 호스트({host})"
    try:
        ip = ipaddress.ip_address(host)
        if ip.is_loopback or ip.is_private or ip.is_link_local:
            return True, f"사설망 IP({host})"
        return False, f"공인 IP({host})"
    except ValueError:
        return False, f"외부 도메인({host})"


def is_inside_repo(target: Path, repo_root: Path) -> bool:
    try:
        target.resolve().relative_to(repo_root.resolve())
        return True
    except ValueError:
        return False


def probe_models_endpoint(base_url: str, timeout: float = 3.0) -> dict[str, object]:
    """로컬 OpenAI 호환 엔드포인트의 /models를 읽기 전용으로 조회한다."""
    trimmed = base_url.rstrip("/")
    candidates = [f"{trimmed}/models"]
    if not trimmed.endswith("/v1"):
        candidates.append(f"{trimmed}/v1/models")

    last_err = ""
    for url in candidates:
        req = urllib.request.Request(url, headers={"User-Agent": "job-manager-dsh-probe/1.0"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read(262144).decode("utf-8", errors="replace")
                payload = json.loads(raw)
                items = payload.get("data") if isinstance(payload, dict) else None
                models = []
                if isinstance(items, list):
                    for item in items[:10]:
                        if isinstance(item, dict) and item.get("id"):
                            ctx_len = (
                                item.get("context_length")
                                or item.get("max_model_len")
                                or (item.get("limit", {}).get("context") if isinstance(item.get("limit"), dict) else None)
                            )
                            models.append({"id": str(item["id"]), "context_length": ctx_len})
                return {"ok": True, "url": url, "models": models}
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError) as exc:
            last_err = f"{url}: {exc}"
    return {"ok": False, "error": last_err}


def check_git_state(repo_root: Path) -> list[str]:
    notes: list[str] = []
    if not shutil.which("git"):
        notes.append("[경고] git이 PATH에 없습니다.")
        return notes

    def _git(*args: str) -> tuple[int, str]:
        proc = subprocess.run(
            ["git", "-C", str(repo_root), *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=5,
        )
        return proc.returncode, (proc.stdout or "").strip()

    rc, hooks = _git("config", "--get", "core.hooksPath")
    if rc != 0 or hooks != ".githooks":
        notes.append("[경고] git 유출 방지 훅이 꺼져 있습니다 → `git config core.hooksPath .githooks` 실행 필요")
    else:
        notes.append("[정상] core.hooksPath = .githooks")

    _, uname = _git("config", "--get", "user.name")
    _, uemail = _git("config", "--get", "user.email")
    if not uname or not uemail:
        notes.append("[경고] git user.name 또는 user.email이 비어 있어 커밋이 실패할 수 있습니다.")
    else:
        notes.append(f"[정상] git 작성자 설정됨 ({uname})")

    _, branch = _git("branch", "--show-current")
    if branch:
        if branch.startswith("personal/"):
            notes.append(f"[정상] 현재 브랜치: {branch}")
        else:
            notes.append(f"[안내] 현재 브랜치: {branch} (첫 개인 기록 전 personal/<이름> 브랜치 생성 필요)")
    return notes


def detect_dsh_version(dsh_cmd: str) -> str | None:
    parts = [dsh_cmd] if os.path.isfile(dsh_cmd) else dsh_cmd.split()
    try:
        proc = subprocess.run(
            [*parts, "--version"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=8,
        )
        out = ((proc.stdout or "") + " " + (proc.stderr or "")).strip()
        m = re.search(r"\d+\.\d+\.\d+(?:-[A-Za-z0-9.]+)?", out)
        return m.group(0) if m else (out[:80] if proc.returncode == 0 else None)
    except (OSError, subprocess.SubprocessError):
        return None


def yaml_quote(value: str) -> str:
    escaped = value.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def render_patch(
    *,
    base_url: str,
    model_id: str,
    context_window: int,
    max_tokens: int,
    agents_home: Path,
    enable_public_search: bool,
) -> str:
    tpl = BASE_TEMPLATE.read_text(encoding="utf-8")
    if enable_public_search:
        search_block = (
            "- id: web\n"
            "  config:\n"
            "    searchProvider: local-public-search\n"
            "    fetchProvider: http\n\n"
            "- insert:\n"
            "    - id: local-public-search\n"
            f"      name: {yaml_quote(str(PUBLIC_SEARCH_PLUGIN.resolve()))}"
        )
        enable_search_yaml = "true"
    else:
        search_block = "# Public search plugin is OFF (default offline mode; tool-web.search: false)"
        enable_search_yaml = "false"

    replacements = {
        "__LOCAL_BASE_URL__": yaml_quote(base_url),
        "__LOCAL_MODEL_ID__": yaml_quote(model_id),
        "__LOCAL_DISPLAY_NAME__": yaml_quote(f"Local LLM ({model_id})"),
        "__CONTEXT_WINDOW__": str(context_window),
        "__MAX_TOKENS__": str(max_tokens),
        "__AGENTS_HOME__": yaml_quote(str(agents_home.resolve())),
        "__ENABLE_WEB_SEARCH__": enable_search_yaml,
        "# __OPTIONAL_PUBLIC_SEARCH_BLOCK__": search_block,
    }
    rendered = tpl
    for key, val in replacements.items():
        rendered = rendered.replace(key, val)
    return rendered


def parse_args(argv: list[str]) -> argparse.Namespace:
    default_out = Path.home() / ".config" / "job-manager" / "dsh"
    parser = argparse.ArgumentParser(
        description="job_manager용 DeepSeek Harness(dsh) 격리 로컬 패치 생성 및 환경 진단 도우미"
    )
    parser.add_argument("--base-url", help="로컬 OpenAI 호환 서버 주소 (예: http://127.0.0.1:8080/v1)")
    parser.add_argument("--model", help="로컬 모델 ID (예: qwen3.8-flash-next-iq3_xxs)")
    parser.add_argument("--context-window", type=int, default=131072, help="컨텍스트 크기 (권장 최소 131072)")
    parser.add_argument("--max-tokens", type=int, default=16384, help="응답 최대 토큰 (기본 16384)")
    parser.add_argument(
        "--enable-public-search",
        action="store_true",
        help="선택 Opt-In: 무계정 공개 검색 플러그인(네이버 웹·구글 뉴스 RSS·Bing RSS, 소규모 1~3곳용) 활성화",
    )
    parser.add_argument(
        "--allow-remote-llm",
        action="store_true",
        help="외부 인터넷 LLM 주소 허용 명시 동의 (dsh에는 자동 개인정보 가드 훅이 없음을 인지한 경우에만)",
    )
    parser.add_argument(
        "--force-small-context",
        action="store_true",
        help="64K 미만 컨텍스트 차단 해제 (권장하지 않음 — 1턴 압축 루프 위험)",
    )
    parser.add_argument("--out-dir", default=str(default_out), help=f"격리 패치·DSH_HOME 저장 경로 (기본: {default_out})")
    parser.add_argument("--dsh-cmd", default="dsh", help="dsh 실행 명령 (기본: dsh, 또는 'node /path/to/apps/cli/lib/bin.js')")
    parser.add_argument("--port", type=int, default=3880, help="dsh web 로컬 포트 (기본: 3880)")
    parser.add_argument("--skip-probe", action="store_true", help="로컬 /models 엔드포인트 연결 확인 생략")
    parser.add_argument("--non-interactive", action="store_true", help="대화형 입력 없이 인자만으로 실행")
    parser.add_argument("--check-only", action="store_true", help="파일을 쓰지 않고 환경 진단만 수행")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)

    print("=== job_manager × DeepSeek Harness(dsh) 로컬 환경 진단 ===")
    print(f"- 검증 완료 기준: DeepSeek Harness {VERIFIED_DSH_VERSION} + Qwen 3.8 Flash Next 120B (IQ3-XXS, 128K, Windows)")
    print("- 타 오픈웨이트 모델·양자화·설정에서는 동일 동작을 장담할 수 없으며, dsh 업데이트로 깨질 수 있습니다.")

    dsh_ver = detect_dsh_version(args.dsh_cmd)
    if dsh_ver is None:
        print(f"[안내] `{args.dsh_cmd} --version`을 찾지 못했습니다(별도 경로에 빌드했다면 --dsh-cmd로 지정 가능).")
    elif dsh_ver != VERIFIED_DSH_VERSION:
        print(f"[경고] 감지된 dsh 버전({dsh_ver})이 검증 기준({VERIFIED_DSH_VERSION})과 다릅니다. 패치·플러그인이 동작하지 않을 수 있습니다.")
    else:
        print(f"[정상] dsh 버전 일치: {dsh_ver}")

    for note in check_git_state(REPO_ROOT):
        print(note)

    if args.check_only:
        return 0

    out_dir = Path(args.out_dir).expanduser()
    if is_inside_repo(out_dir, REPO_ROOT):
        print(
            f"[차단] 출력 경로({out_dir})가 저장소 내부입니다. 개인 설정·대화 이력 커밋 유출을 막기 위해 "
            "저장소 밖 경로(예: ~/.config/job-manager/dsh)를 지정하세요.",
            file=sys.stderr,
        )
        return 2

    base_url = (args.base_url or "").strip()
    model_id = (args.model or "").strip()
    context_window = args.context_window
    enable_search = args.enable_public_search

    if not args.non_interactive:
        if not base_url:
            base_url = input("\n1) 로컬 모델 OpenAI 호환 주소 (예: http://127.0.0.1:8080/v1): ").strip()
        if not base_url:
            print("[중단] 모델 주소가 비어 있습니다.", file=sys.stderr)
            return 2

    ok_local, host_desc = is_local_or_private_url(base_url)
    if not ok_local:
        print(f"\n[경고] 입력한 주소는 로컬/사설망이 아닌 {host_desc}입니다: {base_url}", file=sys.stderr)
        print(
            "dsh에는 Claude Code·Antigravity 같은 세션 시작 개인정보 차단 가드 훅이 없습니다.\n"
            "이 주소를 쓰면 이력서·대화 내용이 외부 서버로 바로 전송됩니다.",
            file=sys.stderr,
        )
        if not args.allow_remote_llm:
            print("[차단] 로컬 전용 안전을 위해 패치 생성을 중단했습니다. 정말 의도한 경우 --allow-remote-llm을 명시하세요.", file=sys.stderr)
            return 3
    else:
        print(f"[정상] 로컬/사설망 주소 확인: {host_desc}")

    probed_models: list[dict[str, object]] = []
    if not args.skip_probe:
        probe = probe_models_endpoint(base_url)
        if probe.get("ok"):
            probed_models = list(probe.get("models") or [])  # type: ignore[arg-type]
            print(f"[정상] 엔드포인트 응답 확인: {probe['url']}")
            if probed_models:
                print("  감지된 모델:", ", ".join(str(m["id"]) for m in probed_models))
                if str(probe["url"]).endswith("/v1/models") and not base_url.rstrip("/").endswith("/v1"):
                    print("[안내] 서버가 /v1/models에서 응답했습니다. baseURL 끝에 /v1을 붙이는 것이 안전합니다.")
        else:
            print(f"[안내] 현재 엔드포인트에 연결되지 않았습니다(서버를 나중에 켤 예정이면 계속 진행 가능): {probe.get('error')}")

    if not args.non_interactive:
        if not model_id:
            default_model = str(probed_models[0]["id"]) if probed_models else ""
            prompt_hint = f" [기본: {default_model}]" if default_model else ""
            entered = input(f"2) 사용할 로컬 모델 ID{prompt_hint}: ").strip()
            model_id = entered or default_model
        if not enable_search:
            ans = input(
                "3) 선택 Opt-In — 무계정 공개 검색 플러그인(네이버 웹·구글 뉴스 RSS·Bing RSS, 소규모 1~3곳용)을 켤까요? "
                "(기본 N = 완전 오프라인) [y/N]: "
            ).strip().lower()
            enable_search = ans in ("y", "yes")

    if not model_id:
        print("[중단] 모델 ID가 비어 있습니다.", file=sys.stderr)
        return 2

    for pm in probed_models:
        if pm.get("id") == model_id and isinstance(pm.get("context_length"), int):
            if pm["context_length"] < MIN_RECOMMENDED_CONTEXT:
                print(
                    f"[경고] 서버가 보고한 모델 컨텍스트({pm['context_length']})가 권장 하한({MIN_RECOMMENDED_CONTEXT})보다 작습니다."
                )

    if context_window < HARD_MIN_CONTEXT and not args.force_small_context:
        print(
            f"[차단] context_window={context_window}는 job_manager 첫 턴 기본 점유(~25K 토큰)와 압축 여유를 감당하지 못해 "
            f"1턴 무한 압축 루프에 빠집니다(최소 {HARD_MIN_CONTEXT}, 권장 {MIN_RECOMMENDED_CONTEXT} 이상). "
            "강제 진행이 필요하면 --force-small-context를 명시하세요.",
            file=sys.stderr,
        )
        return 4
    if context_window < MIN_RECOMMENDED_CONTEXT:
        print(
            f"[경고] context_window={context_window}는 권장 128K({MIN_RECOMMENDED_CONTEXT}) 미만입니다. "
            "긴 이력서 적재 시 컨텍스트 압축이 잦아질 수 있습니다."
        )

    dsh_home = out_dir / "home"
    empty_agents = dsh_home / "empty-agents"
    patch_file = out_dir / "local-web.patch.yml"

    empty_agents.mkdir(parents=True, exist_ok=True)
    rendered = render_patch(
        base_url=base_url,
        model_id=model_id,
        context_window=context_window,
        max_tokens=args.max_tokens,
        agents_home=empty_agents,
        enable_public_search=enable_search,
    )
    patch_file.write_text(rendered, encoding="utf-8", newline="\n")

    print("\n=== 로컬 패치 생성 완료 (전역 ~/.dsh/ 무수정 · 자동 실행 없음) ===")
    print(f"- 격리 DSH_HOME : {dsh_home}")
    print(f"- 빈 agentsHome : {empty_agents} (전역 ~/.agents/skills 혼입 차단)")
    print(f"- 생성된 패치   : {patch_file}")
    print(f"- 공개 웹 검색  : {'켜짐 (Opt-In · 소규모 1~3곳, 분당 6회/세션당 15회 상한)' if enable_search else '꺼짐 (기본 오프라인 안전 모드)'}")

    print("\n[1] 패치 호환 자가 점검 (Windows PowerShell)")
    print(
        f'$env:DSH_HOME="{dsh_home}"; $env:DSH_TELEMETRY_DISABLED="1"; $env:LOCAL_LLM_API_KEY="local-dummy"; '
        f'{args.dsh_cmd} --profile web --patch "{patch_file}" --dump-config > $null; Write-Output "EXIT=$LASTEXITCODE"'
    )
    print("\n[2] dsh web 실행 (저장소 폴더에서 실행, 브라우저 GUI 열림)")
    print(
        f'Set-Location "{REPO_ROOT}"; $env:DSH_HOME="{dsh_home}"; $env:DSH_TELEMETRY_DISABLED="1"; '
        f'$env:LOCAL_LLM_API_KEY="local-dummy"; {args.dsh_cmd} --profile web --patch "{patch_file}" --port {args.port}'
    )
    print("\n[3] POSIX (macOS / Linux) 실행 예시")
    print(
        f'cd "{REPO_ROOT}" && DSH_HOME="{dsh_home}" DSH_TELEMETRY_DISABLED=1 LOCAL_LLM_API_KEY=local-dummy '
        f'{args.dsh_cmd} --profile web --patch "{patch_file}" --port {args.port}'
    )
    print("\n[4] 완전 삭제 · 원복 (career/ 기록은 영향 없음)")
    print(f'Windows PowerShell : Remove-Item -Recurse -Force "{out_dir}"')
    print(f'macOS / Linux      : rm -rf "{out_dir}"')
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
