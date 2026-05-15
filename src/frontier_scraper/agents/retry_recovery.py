from __future__ import annotations

import inspect
import traceback
from datetime import datetime
from pathlib import Path
from typing import Any, Awaitable, Callable

from frontier_scraper.llm_client import generate_repaired_script, repair_enabled, strip_markdown_fences

RerunCallback = Callable[[], Any | Awaitable[Any]]


class RetryRecoveryAgent:
    """Capture agent failures and optionally perform simple LLM-assisted script repair."""

    def __init__(self, project_root: Path | None = None) -> None:
        self.project_root = project_root or Path.cwd()

    async def handle_failure(
        self,
        *,
        failed_agent_name: str,
        failed_script_path: str | Path,
        error: BaseException,
        failed_url: str | None = None,
        page_snippet: str | None = None,
        instruction_markdown_path: str | Path | None = None,
        expected_behavior: str = "Preserve the existing scraper behavior and fix the failing agent.",
        rerun_callback: RerunCallback | None = None,
    ) -> dict[str, Any]:
        script_path = self._resolve_path(failed_script_path)
        instruction_path = self._resolve_path(
            instruction_markdown_path or self.instruction_path_for_agent(failed_agent_name)
        )
        traceback_text = "".join(traceback.format_exception(type(error), error, error.__traceback__))
        current_script = script_path.read_text(encoding="utf-8") if script_path.exists() else ""

        result: dict[str, Any] = {
            "failed_agent_name": failed_agent_name,
            "failed_script_path": str(script_path),
            "failed_url": failed_url,
            "traceback": traceback_text,
            "current_script_content": current_script,
            "page_snippet": page_snippet,
            "instruction_markdown_path": str(instruction_path),
            "repair_attempted": False,
            "repair_skipped": False,
            "rerun_status": "Repair skipped",
            "backup_path": None,
            "backup_restored": False,
        }

        if not script_path.exists():
            result["repair_skipped"] = True
            result["skip_reason"] = "failed_script_path does not exist"
            self.append_repair_history(
                instruction_path=instruction_path,
                timestamp=datetime.now().isoformat(timespec="seconds"),
                failed_agent_name=failed_agent_name,
                failed_url=failed_url,
                error_summary=self._error_summary(error),
                repair_action="Repair skipped because the script path does not exist",
                backup_path=None,
                validation="Repair skipped",
                notes=f"Missing script path: {script_path}",
            )
            return result

        if not repair_enabled():
            result["repair_skipped"] = True
            result["skip_reason"] = "OPENAI_API_KEY missing, LLM_DISABLED=true, or REPAIR_DISABLED=true"
            self.append_repair_history(
                instruction_path=instruction_path,
                timestamp=datetime.now().isoformat(timespec="seconds"),
                failed_agent_name=failed_agent_name,
                failed_url=failed_url,
                error_summary=self._error_summary(error),
                repair_action="Repair skipped because LLM repair is disabled or unavailable",
                backup_path=None,
                validation="Repair skipped",
                notes=result["skip_reason"],
            )
            return result

        result["repair_attempted"] = True
        repair = generate_repaired_script(
            agent_name=failed_agent_name,
            failed_url=failed_url,
            traceback_text=traceback_text,
            current_script_content=current_script,
            page_snippet=page_snippet,
            expected_behavior=expected_behavior,
        )
        if repair.get("skipped") or repair.get("error") or not repair.get("script"):
            result["repair_skipped"] = True
            result["skip_reason"] = repair.get("reason") or repair.get("error") or "LLM did not return a script"
            self.append_repair_history(
                instruction_path=instruction_path,
                timestamp=datetime.now().isoformat(timespec="seconds"),
                failed_agent_name=failed_agent_name,
                failed_url=failed_url,
                error_summary=self._error_summary(error),
                repair_action="Repair skipped because no usable repaired script was returned",
                backup_path=None,
                validation="Repair skipped",
                notes=result["skip_reason"],
            )
            return result

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_path = script_path.with_name(f"{script_path.name}.old_{timestamp}")
        script_path.rename(backup_path)
        script_path.write_text(strip_markdown_fences(repair["script"]), encoding="utf-8")
        result["backup_path"] = str(backup_path)

        validation = "Rerun failed"
        notes = "Script replaced with LLM-generated repaired script."
        if rerun_callback is None:
            validation = "Rerun skipped"
            notes = "Script replaced; no simple rerun callback was provided."
        else:
            try:
                rerun_result = rerun_callback()
                if inspect.isawaitable(rerun_result):
                    await rerun_result
                validation = "Rerun passed"
            except Exception as rerun_error:  # noqa: BLE001 - recovery should record and continue
                result["rerun_error"] = str(rerun_error)
                notes = f"Rerun failed: {self._error_summary(rerun_error)}"
                validation = "Rerun failed; backup restored"
                try:
                    script_path.unlink(missing_ok=True)
                    backup_path.rename(script_path)
                    result["backup_restored"] = True
                except Exception as restore_error:  # noqa: BLE001 - recovery should record and continue
                    result["backup_restored"] = False
                    result["restore_error"] = str(restore_error)
                    validation = "Rerun failed"
                    notes = f"{notes}; backup restore failed: {self._error_summary(restore_error)}"

        result["rerun_status"] = validation
        self.append_repair_history(
            instruction_path=instruction_path,
            timestamp=datetime.now().isoformat(timespec="seconds"),
            failed_agent_name=failed_agent_name,
            failed_url=failed_url,
            error_summary=self._error_summary(error),
            repair_action="Old script renamed as backup and replaced with LLM-generated repaired script",
            backup_path=backup_path,
            validation=validation,
            notes=notes,
        )
        return result

    def instruction_path_for_agent(self, agent_name: str) -> Path:
        normalized = agent_name.replace("Agent", "").replace("/", "_").replace(" ", "_")
        normalized = "_".join(part for part in normalized.split("_") if part).lower()
        mapping = {
            "navigator": "navigator_agent.md",
            "pageclassifier": "page_classifier_agent.md",
            "page_classifier": "page_classifier_agent.md",
            "extractor": "extractor_agent.md",
            "validatordeduplicator": "validator_agent.md",
            "validator": "validator_agent.md",
            "retryrecovery": "retry_recovery_agent.md",
            "retry_recovery": "retry_recovery_agent.md",
        }
        return Path("agents") / "instructions" / mapping.get(normalized, f"{normalized}_agent.md")

    def append_repair_history(
        self,
        *,
        instruction_path: str | Path,
        timestamp: str,
        failed_agent_name: str,
        failed_url: str | None,
        error_summary: str,
        repair_action: str,
        backup_path: str | Path | None,
        validation: str,
        notes: str,
    ) -> None:
        path = self._resolve_path(instruction_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        existing = path.read_text(encoding="utf-8") if path.exists() else ""
        header = "" if "## Repair History" in existing else "\n## Repair History\n"
        entry = (
            f"{header}\n"
            f"### {timestamp}\n"
            f"- Agent: {failed_agent_name}\n"
            f"- Failed URL: {failed_url or 'N/A'}\n"
            f"- Error: {error_summary}\n"
            f"- Repair action: {repair_action}\n"
            f"- Backup file: {backup_path or 'N/A'}\n"
            f"- Validation: {validation}\n"
            f"- Notes: {notes}\n"
        )
        path.write_text(f"{existing.rstrip()}\n{entry}".lstrip(), encoding="utf-8")

    @staticmethod
    def strip_markdown_fences(content: str) -> str:
        return strip_markdown_fences(content)

    def _resolve_path(self, path: str | Path) -> Path:
        resolved = Path(path)
        return resolved if resolved.is_absolute() else self.project_root / resolved

    def _error_summary(self, error: BaseException) -> str:
        return " ".join(str(error).split())[:240] or error.__class__.__name__
