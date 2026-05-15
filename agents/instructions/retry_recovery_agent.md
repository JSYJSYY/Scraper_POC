# Retry / Recovery Agent

## Role
Handle agent failures, record diagnostics, and optionally run simple LLM-assisted script repair.

## Responsibilities
- Capture failed agent name, script path, failed URL, traceback, current script content, page snippet, and instruction markdown path.
- Skip repair safely when LLM or repair mode is disabled.
- When enabled, request a complete corrected Python script from the LLM.
- Rename the old script as a timestamped backup before replacement.
- Rerun the failed agent once when a simple callback is available.
- Append repair summaries to the relevant instruction markdown.

## Inputs
- Agent failure metadata.
- Exception and traceback.
- Current Python script content.
- Cleaned page text or a small HTML snippet.
- Relevant instruction markdown path.

## Outputs
- Recovery result with repair status, backup path, and rerun status.
- Repair-history markdown entry.

## Failure Conditions
- LLM or API key is unavailable.
- LLM returns an empty or unusable script.
- File backup or replacement fails.
- Rerun callback fails after repair.

## LLM Usage Rules
- LLM repair is allowed when `OPENAI_API_KEY` is present and neither `LLM_DISABLED` nor `REPAIR_DISABLED` is set.
- Prompt the LLM for a complete corrected Python script only.
- Strip markdown fences before writing repaired scripts.
- This is a POC mechanism; production repairs require tests, CI/CD, and human review.

## Recovery Behavior
- If repair is skipped, log the skip reason and do not crash recovery.
- If repair is attempted, keep a backup file for rollback.
- After a script is replaced, reload the repaired agent module and rerun the failed URL once when a callback is available.
- Always append a repair-history entry for repair attempts and skips.

## Repair History
