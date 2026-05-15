from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from typing import Any


def env_flag(name: str) -> bool:
    return os.getenv(name, "").strip().lower() in {"1", "true", "yes", "on"}


def llm_enabled() -> bool:
    return not env_flag("LLM_DISABLED") and bool(os.getenv("OPENAI_API_KEY"))


def repair_enabled() -> bool:
    return not env_flag("REPAIR_DISABLED") and llm_enabled()


def strip_markdown_fences(content: str) -> str:
    text = content.strip()
    match = re.fullmatch(r"```(?:python|py)?\s*(.*?)\s*```", text, flags=re.DOTALL | re.IGNORECASE)
    return match.group(1).strip() if match else text


def classify_page_with_llm(url: str, page_text: str) -> dict[str, Any]:
    if not llm_enabled():
        return {"skipped": True, "reason": "OPENAI_API_KEY missing or LLM_DISABLED=true"}

    prompt = (
        "Classify this Safco rendered page as exactly one of: category_page, "
        "product_page, unknown_page, blocked_or_error_page. Return compact JSON "
        "with page_type, confidence, and reason.\n\n"
        f"URL: {url}\n\n"
        f"Cleaned page text snippet:\n{page_text[:4000]}"
    )
    response = _responses_api_call(prompt)
    if response.get("skipped") or response.get("error"):
        return response
    try:
        return json.loads(response["text"])
    except json.JSONDecodeError:
        return {"skipped": True, "reason": "LLM classification response was not JSON"}


def extract_fallback_with_llm(url: str, page_text: str) -> dict[str, Any]:
    if not llm_enabled():
        return {"skipped": True, "reason": "OPENAI_API_KEY missing or LLM_DISABLED=true"}

    prompt = (
        "Extract a partial product payload from this Safco product page text. "
        "Return compact JSON only with keys that are visible and reliable.\n\n"
        f"URL: {url}\n\n"
        f"Cleaned page text snippet:\n{page_text[:4000]}"
    )
    response = _responses_api_call(prompt)
    if response.get("skipped") or response.get("error"):
        return response
    try:
        return json.loads(response["text"])
    except json.JSONDecodeError:
        return {"skipped": True, "reason": "LLM extraction response was not JSON"}


def generate_repaired_script(
    *,
    agent_name: str,
    failed_url: str | None,
    traceback_text: str,
    current_script_content: str,
    page_snippet: str | None,
    expected_behavior: str,
) -> dict[str, Any]:
    if not repair_enabled():
        return {"skipped": True, "reason": "OPENAI_API_KEY missing, LLM_DISABLED=true, or REPAIR_DISABLED=true"}

    prompt = (
        "You are repairing a Python agent script for a product scraping POC. "
        "The script failed during scraping or extraction, likely due to selector drift "
        "or webpage structure changes. Return a complete corrected Python script only. "
        "Do not include markdown fences, explanations, or partial diffs.\n\n"
        f"Agent name: {agent_name}\n"
        f"Failed URL: {failed_url or 'N/A'}\n"
        f"Expected behavior: {expected_behavior}\n\n"
        f"Traceback:\n{traceback_text[:6000]}\n\n"
        f"Page text or HTML snippet:\n{(page_snippet or '')[:4000]}\n\n"
        f"Current script content:\n{current_script_content}"
    )
    response = _responses_api_call(prompt)
    if response.get("skipped") or response.get("error"):
        return response
    return {"skipped": False, "script": strip_markdown_fences(response["text"])}


def _responses_api_call(prompt: str) -> dict[str, Any]:
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        return {"skipped": True, "reason": "OPENAI_API_KEY missing"}

    payload = {
        "model": os.getenv("OPENAI_MODEL", "gpt-4.1-mini"),
        "input": prompt,
    }
    request = urllib.request.Request(
        "https://api.openai.com/v1/responses",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            body = json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        return {"error": str(exc)}

    text = _extract_response_text(body)
    if not text:
        return {"error": "LLM response did not include text"}
    return {"skipped": False, "text": text}


def _extract_response_text(body: dict[str, Any]) -> str | None:
    if isinstance(body.get("output_text"), str):
        return body["output_text"]
    for item in body.get("output", []):
        for content in item.get("content", []):
            if content.get("type") in {"output_text", "text"} and content.get("text"):
                return content["text"]
    return None
