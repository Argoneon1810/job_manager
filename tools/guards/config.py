"""로컬 고위험 설정(.job-manager.risk.json) 로드 및 엄격 fail-safe 검증."""
from __future__ import annotations

import json
from pathlib import Path

from .contracts import RISK_CONFIG_FILENAME, SCHEMA_VERSION, RiskConfig

_KNOWN_KEYS = frozenset(
    {
        "schema_version",
        "disable_session_privacy_gate",
        "allow_agent_hook_edit",
    }
)


def _parse_strict_bool(
    data: dict[str, object],
    key: str,
    warnings: list[str],
) -> tuple[bool, bool]:
    """키가 생략되면 경고 없이 False, 존재하면 엄격 bool(int/str 거부)만 허용한다."""
    if key not in data:
        return False, False
    value = data[key]
    if type(value) is bool:  # noqa: E721 — bool은 int 하위 타입이므로 엄격 비교 필수
        return value, False
    warnings.append(
        f"[주의] {RISK_CONFIG_FILENAME}의 '{key}' 값이 JSON 불리언(true/false)이 "
        f"아니어서 안전 기본값(false)으로 적용합니다."
    )
    return False, True


def load_risk_config(repo_root: Path) -> RiskConfig:
    """저장소(워크트리) 루트의 .job-manager.risk.json을 fail-safe로 로드한다."""
    cfg_path = repo_root / RISK_CONFIG_FILENAME
    if not cfg_path.exists():
        return RiskConfig()

    try:
        raw_text = cfg_path.read_text(encoding="utf-8")
    except OSError as exc:
        return RiskConfig(
            warnings=(
                f"[주의] {RISK_CONFIG_FILENAME}을 읽지 못해 모든 보호 기본값(false)으로 "
                f"적용합니다({exc.__class__.__name__}).",
            ),
            has_error=True,
        )

    try:
        parsed = json.loads(raw_text)
    except json.JSONDecodeError:
        return RiskConfig(
            warnings=(
                f"[주의] {RISK_CONFIG_FILENAME} JSON 문법 오류로 모든 토글을 안전 "
                f"기본값(false)으로 적용합니다.",
            ),
            has_error=True,
        )

    if not isinstance(parsed, dict):
        return RiskConfig(
            warnings=(
                f"[주의] {RISK_CONFIG_FILENAME} 최상위가 JSON 객체가 아니어서 모든 "
                f"토글을 안전 기본값(false)으로 적용합니다.",
            ),
            has_error=True,
        )

    schema_ver = parsed.get("schema_version")
    if type(schema_ver) is not int or schema_ver != SCHEMA_VERSION:  # noqa: E721
        return RiskConfig(
            warnings=(
                f"[주의] {RISK_CONFIG_FILENAME}의 schema_version이 {SCHEMA_VERSION}이 "
                f"아니어서 모든 토글을 안전 기본값(false)으로 적용합니다.",
            ),
            has_error=True,
        )

    warnings: list[str] = []
    unknown = sorted(str(k) for k in parsed.keys() if k not in _KNOWN_KEYS)
    if unknown:
        warnings.append(
            f"[주의] {RISK_CONFIG_FILENAME}에 알 수 없는 키({', '.join(unknown)})가 "
            f"있어 무시합니다(오타 여부를 확인하세요)."
        )

    disable_gate, err_disable = _parse_strict_bool(
        parsed, "disable_session_privacy_gate", warnings
    )
    allow_edit, err_edit = _parse_strict_bool(
        parsed, "allow_agent_hook_edit", warnings
    )

    return RiskConfig(
        disable_session_privacy_gate=disable_gate,
        allow_agent_hook_edit=allow_edit,
        warnings=tuple(warnings),
        has_error=err_disable or err_edit,
    )
