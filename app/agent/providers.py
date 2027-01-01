"""Offline LLM provider strategies (Ollama + deterministic local fallback)."""

from abc import ABC, abstractmethod
import json
import os
import re
from typing import Any

import httpx

VALID_DECISIONS = {"approve", "reject"}
VALID_STATUSES = {"present", "absent", "late", "excused"}

DEFAULT_OLLAMA_URL = "http://127.0.0.1:11434"
DEFAULT_OLLAMA_MODEL = "qwen2.5:3b"


class LLMProvider(ABC):
    """Strategy interface for local AI inference providers."""

    mode: str
    display_label: str
    model_name: str

    @abstractmethod
    def is_available(self) -> bool:
        """Return True if this provider can currently serve requests."""

    @abstractmethod
    def triage_review(self, context: dict[str, Any]) -> dict[str, Any]:
        """Return structured triage recommendation without mutating database state."""

    @abstractmethod
    def format_chat_reply(
        self,
        *,
        message: str,
        role: str,
        user_name: str,
        facts_text: str,
    ) -> str:
        """Produce a concise plain-English response grounded strictly in facts_text."""

    @abstractmethod
    def summarize_at_risk(self, *, role: str, items: list[dict[str, Any]]) -> str:
        """Summarize verified analytics items into plain-English guidance."""


def _sanitize_triage_result(raw: dict[str, Any], fallback_status: str) -> dict[str, Any]:
    decision = str(raw.get("recommended_decision", "reject")).strip().lower()
    if decision not in VALID_DECISIONS:
        decision = "reject"

    rec_status = str(raw.get("recommended_status", fallback_status)).strip().lower()
    if rec_status not in VALID_STATUSES:
        rec_status = fallback_status if fallback_status in VALID_STATUSES else "absent"

    try:
        confidence = float(raw.get("confidence", 0.7))
    except (TypeError, ValueError):
        confidence = 0.7
    confidence = round(max(0.0, min(1.0, confidence)), 2)

    reasoning = str(raw.get("reasoning", "")).strip() or (
        "Recommendation based on the student's message and verified course attendance history."
    )
    draft_response = str(raw.get("draft_response", "")).strip() or (
        "Thank you for submitting this review request. Please follow up with your instructor if needed."
    )

    return {
        "recommended_decision": decision,
        "recommended_status": rec_status,
        "confidence": confidence,
        "reasoning": reasoning,
        "draft_response": draft_response,
    }


def _extract_json_object(text: str) -> dict[str, Any] | None:
    text = text.strip()
    try:
        parsed = json.loads(text)
        return parsed if isinstance(parsed, dict) else None
    except json.JSONDecodeError:
        pass

    match = re.search(r"\{[\s\S]*\}", text)
    if not match:
        return None
    try:
        parsed = json.loads(match.group(0))
        return parsed if isinstance(parsed, dict) else None
    except json.JSONDecodeError:
        return None


class DeterministicFallbackProvider(LLMProvider):
    """Zero-dependency offline rule engine ensuring 100% reliability without Ollama."""

    mode = "fallback"
    display_label = "Offline Rule Engine"
    model_name = "deterministic-rules-v1"

    def is_available(self) -> bool:
        return True

    def triage_review(self, context: dict[str, Any]) -> dict[str, Any]:
        review = context["review"]
        metrics = context["student_metrics"]
        msg_lower = str(review["message"]).lower()
        current_status = str(review["current_attendance_status"]).lower()
        student_name = review["student_name"]
        course_code = review["course_code"]
        date_str = review["attendance_date"]

        rate = metrics.get("attendance_rate")
        rate_str = f"{rate:.1f}%" if rate is not None else "N/A"
        streak = int(metrics.get("consecutive_absences", 0))
        present = int(metrics.get("present_count", 0))
        countable = int(metrics.get("countable_records", 0))

        medical_terms = (
            "clinic", "doctor", "medical", "sick", "illness", "hospital",
            "fever", "health", "emergency", "appointment", "note",
        )
        present_terms = (
            "present", "attended", "sign-in", "sign in", "paper sheet",
            "worksheet", "submitted", "front row", "in person", "was there",
            "lab session", "marked wrong", "roll sheet", "mistake",
        )
        late_terms = (
            "late", "traffic", "bus", "delayed", "arrived after", "tardy", "few minutes",
        )

        has_medical = any(term in msg_lower for term in medical_terms)
        has_present = any(term in msg_lower for term in present_terms)
        has_late = any(term in msg_lower for term in late_terms)

        if has_medical and current_status != "excused":
            decision = "approve"
            rec_status = "excused"
            confidence = 0.86 if (rate is None or rate >= 70.0) else 0.78
            reasoning = (
                f"{student_name} cites a medical/clinic reason for {course_code} on {date_str}. "
                f"Course history shows {present}/{countable} countable sessions attended "
                f"(rate: {rate_str}, recent absent streak: {streak}). "
                f"Recommend approving as 'excused' once any supporting note is verified."
            )
            draft_response = (
                f"Approved as excused for {course_code} on {date_str}. "
                f"Please keep your supporting documentation on file for course records."
            )
        elif has_present and current_status != "present":
            decision = "approve"
            rec_status = "present"
            confidence = 0.82 if (rate is not None and rate >= 80.0) else 0.74
            reasoning = (
                f"{student_name} reports attending {course_code} on {date_str} and references "
                f"verifiable participation evidence. Current rate is {rate_str} "
                f"({present}/{countable} attended, recent absent streak: {streak}). "
                f"Recommend approving as 'present' after confirming with the session roster."
            )
            draft_response = (
                f"Approved. Your attendance for {course_code} on {date_str} has been updated "
                f"to present based on your review request."
            )
        elif has_late and current_status != "late":
            decision = "approve"
            rec_status = "late"
            confidence = 0.76
            reasoning = (
                f"{student_name} indicates a delayed arrival for {course_code} on {date_str}. "
                f"Current rate is {rate_str} with {streak} consecutive recent absence(s). "
                f"Recommend updating status to 'late' to reflect partial attendance."
            )
            draft_response = (
                f"Approved. Your attendance for {course_code} on {date_str} has been updated to late."
            )
        else:
            decision = "reject"
            rec_status = current_status if current_status in VALID_STATUSES else "absent"
            confidence = 0.68
            reasoning = (
                f"The message does not provide specific verifiable evidence (such as a medical "
                f"note, submitted work, or arrival confirmation) to overturn '{current_status}' "
                f"for {course_code} on {date_str}. Student rate is {rate_str} "
                f"(recent absent streak: {streak})."
            )
            draft_response = (
                f"Unable to approve this change for {course_code} on {date_str} without "
                f"supporting details or instructor confirmation. Please provide documentation "
                f"or speak with your instructor."
            )

        return _sanitize_triage_result(
            {
                "recommended_decision": decision,
                "recommended_status": rec_status,
                "confidence": confidence,
                "reasoning": reasoning,
                "draft_response": draft_response,
            },
            fallback_status=current_status,
        )

    def format_chat_reply(
        self,
        *,
        message: str,
        role: str,
        user_name: str,
        facts_text: str,
    ) -> str:
        return facts_text

    def summarize_at_risk(self, *, role: str, items: list[dict[str, Any]]) -> str:
        if not items:
            if role == "student":
                return "You are currently on track in all courses with no consecutive absence warnings."
            return "No students are currently flagged as at-risk in this scope."

        if role == "student":
            at_risk_courses = [item for item in items if item.get("is_at_risk")]
            if not at_risk_courses:
                return (
                    f"Great work! You are meeting the 75% threshold in all {len(items)} enrolled "
                    f"course(s) with no 3+ absence streak."
                )
            lines = []
            for item in at_risk_courses:
                rate = item["attendance_rate"]
                rate_txt = f"{rate:.1f}%" if rate is not None else "N/A"
                lines.append(
                    f"{item['course_code']} needs {item['classes_needed']} consecutive attended "
                    f"class(es) to reach 75% (current: {rate_txt})"
                )
            return "Priority recovery focus: " + "; ".join(lines) + "."

        below_count = sum(1 for item in items if item.get("below_threshold"))
        streak_count = sum(1 for item in items if item.get("consecutive_absences", 0) >= 3)
        return (
            f"{len(items)} at-risk student-course enrollment(s) detected: "
            f"{below_count} below 75% attendance and {streak_count} with 3+ consecutive absences."
        )


class OllamaProvider(LLMProvider):
    """Calls a local Ollama instance with clean timeouts and safe fallback on failure."""

    mode = "ollama"
    display_label = "Local LLM (Ollama)"

    def __init__(
        self,
        *,
        base_url: str | None = None,
        model_name: str | None = None,
        fallback: DeterministicFallbackProvider | None = None,
    ) -> None:
        self.base_url = (base_url or os.getenv("SAMS_OLLAMA_URL") or DEFAULT_OLLAMA_URL).rstrip("/")
        self.model_name = (model_name or os.getenv("SAMS_OLLAMA_MODEL") or DEFAULT_OLLAMA_MODEL).strip()
        self._fallback = fallback or DeterministicFallbackProvider()

    def is_available(self) -> bool:
        try:
            with httpx.Client(timeout=1.5) as client:
                resp = client.get(f"{self.base_url}/api/tags")
                return resp.status_code == 200
        except httpx.HTTPError:
            return False

    def _chat_completion(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        json_mode: bool = False,
    ) -> str | None:
        payload: dict[str, Any] = {
            "model": self.model_name,
            "stream": False,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "options": {"temperature": 0.2},
        }
        if json_mode:
            payload["format"] = "json"

        try:
            with httpx.Client(timeout=25.0) as client:
                resp = client.post(f"{self.base_url}/api/chat", json=payload)
                if resp.status_code != 200:
                    return None
                data = resp.json()
                content = data.get("message", {}).get("content", "")
                return str(content).strip() if content else None
        except (httpx.HTTPError, ValueError, KeyError):
            return None

    def triage_review(self, context: dict[str, Any]) -> dict[str, Any]:
        review = context["review"]
        current_status = str(review["current_attendance_status"]).lower()

        system_prompt = (
            "You are an attendance review triage assistant for a university admin. "
            "Never approve or modify data yourself; only recommend a decision. "
            "Respond strictly as a JSON object with keys: "
            "recommended_decision ('approve' or 'reject'), "
            "recommended_status ('present', 'absent', 'late', or 'excused'), "
            "confidence (number between 0 and 1), "
            "reasoning (concise explanation citing the exact verified numbers), "
            "draft_response (polite 1-2 sentence reply to the student)."
        )
        user_prompt = json.dumps(context, default=str)
        raw_text = self._chat_completion(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            json_mode=True,
        )
        if not raw_text:
            return self._fallback.triage_review(context)

        parsed = _extract_json_object(raw_text)
        if parsed is None:
            return self._fallback.triage_review(context)

        return _sanitize_triage_result(parsed, fallback_status=current_status)

    def format_chat_reply(
        self,
        *,
        message: str,
        role: str,
        user_name: str,
        facts_text: str,
    ) -> str:
        system_prompt = (
            f"You are the offline SAMS attendance assistant speaking to {user_name} (role: {role}). "
            "Answer concisely in 2-5 sentences using ONLY the verified facts provided below. "
            "Do NOT invent numbers, names, dates, or claim you modified the database unless stated."
        )
        user_prompt = f"User question: {message}\n\nVerified facts:\n{facts_text}"
        reply = self._chat_completion(system_prompt=system_prompt, user_prompt=user_prompt)
        return reply or facts_text

    def summarize_at_risk(self, *, role: str, items: list[dict[str, Any]]) -> str:
        if not items:
            return self._fallback.summarize_at_risk(role=role, items=items)

        system_prompt = (
            f"You are summarizing verified attendance analytics for a {role}. "
            "Write 1-2 crisp sentences using ONLY the exact numbers provided. Do not invent math."
        )
        user_prompt = json.dumps(
            [
                {
                    "course_code": i["course_code"],
                    "student_name": i["student_name"],
                    "attendance_rate": i["attendance_rate"],
                    "consecutive_absences": i["consecutive_absences"],
                    "classes_needed": i["classes_needed"],
                    "is_at_risk": i["is_at_risk"],
                }
                for i in items
            ],
            default=str,
        )
        reply = self._chat_completion(system_prompt=system_prompt, user_prompt=user_prompt)
        return reply or self._fallback.summarize_at_risk(role=role, items=items)


def get_provider() -> LLMProvider:
    """Resolve active offline provider based on SAMS_AGENT_PROVIDER env var."""
    setting = (os.getenv("SAMS_AGENT_PROVIDER") or "auto").strip().lower()
    fallback = DeterministicFallbackProvider()

    if setting == "fallback":
        return fallback

    ollama = OllamaProvider(fallback=fallback)
    if setting == "ollama":
        return ollama

    # Default 'auto': use Ollama if running locally, else transparently fall back
    if ollama.is_available():
        return ollama
    return fallback
