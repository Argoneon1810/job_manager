"""선택 외부 CLI 어댑터: photocraft-cli (.psd)."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

from .contracts import (
    ExtractResult,
    ToolStatus,
    run_cli_subprocess,
)


class CliPsdExtractor:
    name = "cli_psd"
    extensions = (".psd",)

    def check_available(self, mode: str, locator: Any) -> tuple[bool, list[ToolStatus]]:
        st = locator.find("photocraft-cli")
        return st.available, [st]

    def inspect(self, input_path: Path, locator: Any, repo_root: Path | None = None) -> dict[str, Any]:
        avail, statuses = self.check_available("auto", locator)
        return {
            "input_path": str(input_path),
            "format": ".psd",
            "supported": True,
            "adapter": self.name,
            "available": avail,
            "missing_tools": [] if avail else [s.name for s in statuses],
            "entries": [],
            "total_size": 0,
            "ext_summary": {},
            "warnings": [],
        }

    def extract(
        self,
        input_path: Path,
        out_dir: Path,
        mode: str,
        locator: Any,
        entries: list[str] | None = None,
        exts: set[str] | None = None,
        repo_root: Path | None = None,
    ) -> ExtractResult:
        avail, statuses = self.check_available(mode, locator)
        tool = statuses[0]
        if not avail or not tool.path:
            return ExtractResult(
                status="missing_tool",
                input_path=str(input_path),
                format=".psd",
                adapter=self.name,
                summary="PSD 처리용 외부 CLI(photocraft-cli)가 설치되어 있지 않습니다.",
                missing_tools=[tool.name],
                install_hints=[f"{tool.name}: {tool.install_hint}"],
                manual_alternatives=[tool.manual_alternative],
            )

        want_info = mode in ("auto", "both", "text")
        want_png = mode in ("auto", "both", "visual")
        artifacts: list[dict[str, str]] = []
        warnings: list[str] = []

        if want_info:
            cmd = [tool.path, "info", str(input_path), "--detail", "--compact"]
            try:
                proc = run_cli_subprocess(cmd)
            except subprocess.TimeoutExpired:
                return ExtractResult(
                    status="error",
                    input_path=str(input_path),
                    format=".psd",
                    adapter=f"{self.name}:{tool.name}",
                    tool_path=tool.path,
                    summary="photocraft-cli info 타임아웃(60초 초과)",
                    manual_alternatives=[tool.manual_alternative],
                )
            if proc.returncode != 0:
                stderr = (proc.stderr or proc.stdout or "").strip()[:300]
                return ExtractResult(
                    status="error",
                    input_path=str(input_path),
                    format=".psd",
                    adapter=f"{self.name}:{tool.name}",
                    tool_path=tool.path,
                    summary=f"photocraft-cli info 실패(코드 {proc.returncode}): {stderr}",
                    manual_alternatives=[tool.manual_alternative],
                )
            try:
                parsed = json.loads(proc.stdout)
            except json.JSONDecodeError as exc:
                return ExtractResult(
                    status="error",
                    input_path=str(input_path),
                    format=".psd",
                    adapter=f"{self.name}:{tool.name}",
                    tool_path=tool.path,
                    summary=f"photocraft-cli info JSON 파싱 실패: {exc}",
                    manual_alternatives=[tool.manual_alternative],
                )
            meta_file = out_dir / "metadata.json"
            meta_file.write_text(
                json.dumps(parsed, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
                newline="\n",
            )
            artifacts.append({"kind": "json", "path": str(meta_file)})

        if want_png:
            png_file = out_dir / "preview.png"
            cmd = [tool.path, "convert", str(input_path), str(png_file)]
            try:
                proc = run_cli_subprocess(cmd)
            except subprocess.TimeoutExpired:
                return ExtractResult(
                    status="error",
                    input_path=str(input_path),
                    format=".psd",
                    adapter=f"{self.name}:{tool.name}",
                    tool_path=tool.path,
                    summary="photocraft-cli convert 타임아웃(60초 초과)",
                    manual_alternatives=[tool.manual_alternative],
                )
            if proc.returncode != 0 or not png_file.is_file():
                stderr = (proc.stderr or proc.stdout or "").strip()[:300]
                return ExtractResult(
                    status="error",
                    input_path=str(input_path),
                    format=".psd",
                    adapter=f"{self.name}:{tool.name}",
                    tool_path=tool.path,
                    summary=f"photocraft-cli convert 실패(코드 {proc.returncode}): {stderr}",
                    manual_alternatives=[tool.manual_alternative],
                )
            artifacts.append({"kind": "image", "path": str(png_file)})

        return ExtractResult(
            status="ok",
            input_path=str(input_path),
            format=".psd",
            adapter=f"{self.name}:{tool.name}",
            tool_path=tool.path,
            out_dir=str(out_dir),
            artifacts=artifacts,
            summary=f"PSD 산출물 {len(artifacts)}건 생성 완료",
            warnings=warnings,
        )
