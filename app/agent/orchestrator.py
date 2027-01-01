"""Unified AttendanceAgent orchestrator coordinating triage, chat, HITL writes, and analytics."""

from datetime import date, timedelta
import re

from sqlalchemy.orm import Session

from app.agent import tools
from app.agent.pending_actions import PendingActionStore, pending_action_store
from app.agent.providers import LLMProvider, get_provider
from app.models.attendance import AttendanceStatus
from app.models.review_request import ReviewStatus
from app.models.user import User, UserRole
from app.repositories import course_repo, enrollment_repo, user_repo
from app.schemas.attendance import AttendanceBulkItem, AttendanceBulkSave
from app.services import analytics_service, attendance_service, review_service
from app.services.exceptions import ForbiddenError, NotFoundError, ValidationError

COURSE_CODE_RE = re.compile(r"\b([A-Za-z]{2,6}\d{2,4})\b")
ISO_DATE_RE = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")
STATUS_WORDS = ("present", "absent", "late", "excused")

ROLE_CAPABILITIES = {
    UserRole.ADMIN: [
        "Triage pending review requests with structured recommendations",
        "Query attendance across all courses and students",
        "Inspect system-wide at-risk student alerts",
        "Propose attendance updates with confirmation preview",
    ],
    UserRole.STAFF: [
        "Query attendance for your assigned courses",
        "Inspect at-risk students in your courses",
        "Propose single or bulk attendance updates with confirmation preview",
    ],
    UserRole.STUDENT: [
        "View your own attendance summary and history",
        "Calculate exact classes needed to reach or stay above 75%",
        "Check the status of your review requests (read-only)",
    ],
}


def _extract_date(text: str) -> str:
    iso_match = ISO_DATE_RE.search(text)
    if iso_match:
        return iso_match.group(1)
    lower = text.lower()
    if "yesterday" in lower:
        return (date.today() - timedelta(days=1)).isoformat()
    return date.today().isoformat()


def _extract_course_code(db: Session, text: str) -> str | None:
    known_codes = {c.code.upper() for c in course_repo.list_all(db)}
    for match in COURSE_CODE_RE.finditer(text):
        candidate = match.group(1).upper()
        if candidate in known_codes:
            return candidate
    # Return first course-like token if explicitly referencing an unknown course code
    return None


def _extract_target_status(text: str) -> str | None:
    lower = text.lower()
    for st in STATUS_WORDS:
        if re.search(rf"\b{st}\b", lower):
            return st
    return None


def _is_write_intent(text: str) -> bool:
    lower = text.lower()
    write_verbs = ("mark ", "set ", "update ", "change ", "record ", "switch ")
    return any(verb in lower for verb in write_verbs) and _extract_target_status(lower) is not None


def _mentions_other_student(db: Session, *, current_user: User, message: str) -> bool:
    """Silently check if a student message references another student's name or email."""
    lower = message.lower()
    generic_cross = (
        "other student", "another student", "classmate", "everyone", "all students",
        "whole class", "entire class", "someone else",
    )
    if any(phrase in lower for phrase in generic_cross):
        return True

    all_students = user_repo.list_all(db, role=UserRole.STUDENT)
    for student in all_students:
        if student.id == current_user.id:
            continue
        full_lower = student.full_name.lower()
        first_lower = full_lower.split()[0]
        email_lower = student.email.lower()
        if email_lower in lower or full_lower in lower:
            return True
        if len(first_lower) >= 3 and re.search(rf"\b{re.escape(first_lower)}\b", lower):
            return True
    return False


def _match_student_names_in_text(students: list[User], text: str) -> list[User]:
    lower = text.lower()
    matched: list[User] = []
    seen: set[int] = set()
    for student in students:
        full_lower = student.full_name.lower()
        first_lower = full_lower.split()[0]
        email_lower = student.email.lower()
        if (
            email_lower in lower
            or full_lower in lower
            or (len(first_lower) >= 2 and re.search(rf"\b{re.escape(first_lower)}\b", lower))
        ):
            if student.id not in seen:
                matched.append(student)
                seen.add(student.id)
    return matched


class AttendanceAgent:
    """Unified role-aware AI agent coordinating analytics, triage, chat, and HITL writes."""

    def __init__(self, store: PendingActionStore | None = None) -> None:
        self._store = store or pending_action_store

    def _provider(self) -> LLMProvider:
        return get_provider()

    def get_status(self, user: User) -> dict:
        provider = self._provider()
        return {
            "mode": provider.mode,
            "display_label": provider.display_label,
            "model": provider.model_name,
            "available": provider.is_available(),
            "capabilities": ROLE_CAPABILITIES.get(user.role, []),
        }

    def triage_review(self, db: Session, *, admin_user: User, review_id: int) -> dict:
        if admin_user.role != UserRole.ADMIN:
            raise ForbiddenError("Only administrators can triage review requests.")

        context = tools.admin_get_review_context(db, current_user=admin_user, review_id=review_id)
        provider = self._provider()
        recommendation = provider.triage_review(context)
        return {
            "review_id": review_id,
            "provider": provider.mode,
            "provider_label": provider.display_label,
            **recommendation,
            "student_context": {
                "student_name": context["student_metrics"]["student_name"],
                "course_code": context["student_metrics"]["course_code"],
                "attendance_rate": context["student_metrics"]["attendance_rate"],
                "consecutive_absences": context["student_metrics"]["consecutive_absences"],
                "present_count": context["student_metrics"]["present_count"],
                "absent_count": context["student_metrics"]["absent_count"],
                "late_count": context["student_metrics"]["late_count"],
                "excused_count": context["student_metrics"]["excused_count"],
                "classes_needed": context["student_metrics"]["classes_needed"],
            },
        }

    def get_at_risk(self, db: Session, *, user: User) -> dict:
        provider = self._provider()
        if user.role == UserRole.ADMIN:
            items = tools.admin_get_at_risk_students(db, current_user=user)
            summary = provider.summarize_at_risk(role="admin", items=items)
            return {
                "role": user.role.value,
                "provider": provider.mode,
                "summary": summary,
                "items": items,
            }
        if user.role == UserRole.STAFF:
            items = tools.staff_get_course_at_risk_students(db, current_user=user)
            summary = provider.summarize_at_risk(role="staff", items=items)
            return {
                "role": user.role.value,
                "provider": provider.mode,
                "summary": summary,
                "items": items,
            }

        plans = tools.student_calculate_my_recovery_plan(db, current_user=user)
        summary = provider.summarize_at_risk(role="student", items=plans)
        return {
            "role": user.role.value,
            "provider": provider.mode,
            "summary": summary,
            "items": plans,
        }

    def chat(self, db: Session, *, user: User, message: str) -> dict:
        provider = self._provider()
        clean_msg = message.strip()
        if not clean_msg:
            raise ValidationError("Message cannot be empty.")

        if user.role == UserRole.STUDENT:
            return self._handle_student_chat(db, provider=provider, user=user, message=clean_msg)
        if user.role == UserRole.STAFF:
            return self._handle_staff_chat(db, provider=provider, user=user, message=clean_msg)
        return self._handle_admin_chat(db, provider=provider, user=user, message=clean_msg)

    # --- Student Chat (Strictly Read-Only, Locked to Self) ---

    def _handle_student_chat(
        self,
        db: Session,
        *,
        provider: LLMProvider,
        user: User,
        message: str,
    ) -> dict:
        lower = message.lower()

        # Block any write attempt immediately
        if _is_write_intent(message) or any(
            k in lower for k in ("approve my review", "delete ", "edit my attendance", "change my status")
        ):
            return {
                "reply": (
                    "I have read-only access for student accounts and cannot modify attendance "
                    "records or resolve review requests. To request a correction, use the "
                    "'Request Review' button on the relevant record in your Attendance History."
                ),
                "provider": provider.mode,
                "intent": "denied_write",
                "data": None,
                "pending_action": None,
            }

        # Block cross-student queries without leaking names or records
        if _mentions_other_student(db, current_user=user, message=message):
            return {
                "reply": (
                    "I can only access your own attendance records, recovery plan, and review "
                    "requests. I cannot view or discuss other students' data."
                ),
                "provider": provider.mode,
                "intent": "denied_cross_student",
                "data": None,
                "pending_action": None,
            }

        course_code = _extract_course_code(db, message)

        if any(k in lower for k in ("review", "request", "reply", "pending")):
            reviews = tools.student_get_my_review_requests(db, current_user=user)
            if not reviews:
                facts = "You have not submitted any attendance review requests yet."
            else:
                lines = []
                for r in reviews[:5]:
                    reply_part = f" Admin reply: \"{r['admin_response']}\"" if r["admin_response"] else ""
                    lines.append(
                        f"- {r['course_code']} on {r['attendance_date']}: {r['status'].upper()} "
                        f"(current status: {r['current_attendance_status']}).{reply_part}"
                    )
                facts = "Your recent review requests:\n" + "\n".join(lines)
            return {
                "reply": provider.format_chat_reply(
                    message=message, role="student", user_name=user.full_name, facts_text=facts
                ),
                "provider": provider.mode,
                "intent": "student_reviews",
                "data": {"reviews": reviews},
                "pending_action": None,
            }

        try:
            plans = tools.student_calculate_my_recovery_plan(
                db,
                current_user=user,
                course_code=course_code,
            )
        except ForbiddenError as exc:
            return {
                "reply": exc.message,
                "provider": provider.mode,
                "intent": "denied_course",
                "data": None,
                "pending_action": None,
            }

        if not plans:
            facts = "You are not currently enrolled in any courses."
        else:
            lines = []
            for p in plans:
                rate_txt = f"{p['attendance_rate']:.1f}%" if p["attendance_rate"] is not None else "N/A"
                if p["countable_records"] == 0:
                    advice = "No countable records yet."
                elif p["below_threshold"]:
                    advice = (
                        f"Needs {p['classes_needed']} consecutive attended class(es) to reach 75%."
                    )
                else:
                    advice = f"Safe buffer: you can miss up to {p['safe_to_miss']} class(es) and stay >= 75%."
                streak_txt = (
                    f" Warning: {p['consecutive_absences']} consecutive absences."
                    if p["consecutive_absences"] >= 3
                    else ""
                )
                lines.append(
                    f"- {p['course_code']} ({p['course_title']}): {rate_txt} "
                    f"(P:{p['present_count']} A:{p['absent_count']} L:{p['late_count']} E:{p['excused_count']}). "
                    f"{advice}{streak_txt}"
                )
            facts = "Your current attendance and recovery plan:\n" + "\n".join(lines)

        return {
            "reply": provider.format_chat_reply(
                message=message, role="student", user_name=user.full_name, facts_text=facts
            ),
            "provider": provider.mode,
            "intent": "student_recovery_plan",
            "data": {"courses": plans},
            "pending_action": None,
        }

    # --- Staff Chat (Assigned Courses Only + HITL Writes) ---

    def _handle_staff_chat(
        self,
        db: Session,
        *,
        provider: LLMProvider,
        user: User,
        message: str,
    ) -> dict:
        lower = message.lower()
        course_code = _extract_course_code(db, message)

        if any(k in lower for k in ("triage", "approve review", "reject review", "all users")):
            return {
                "reply": (
                    "Review request triage and resolution are restricted to Admin accounts. "
                    "I can help you check attendance, spot at-risk students, or propose updates "
                    "for your assigned courses."
                ),
                "provider": provider.mode,
                "intent": "denied_admin_action",
                "data": None,
                "pending_action": None,
            }

        if _is_write_intent(message):
            return self._handle_write_proposal(
                db, provider=provider, user=user, message=message, course_code=course_code
            )

        if any(k in lower for k in ("at risk", "at-risk", "below 75", "risk", "low", "streak", "warning")):
            try:
                items = tools.staff_get_course_at_risk_students(
                    db, current_user=user, course_code=course_code
                )
            except (ForbiddenError, NotFoundError) as exc:
                return {
                    "reply": exc.message,
                    "provider": provider.mode,
                    "intent": "denied_course",
                    "data": None,
                    "pending_action": None,
                }
            facts = self._format_at_risk_facts(items, scope=course_code or "your assigned courses")
            return {
                "reply": provider.format_chat_reply(
                    message=message, role="staff", user_name=user.full_name, facts_text=facts
                ),
                "provider": provider.mode,
                "intent": "staff_at_risk",
                "data": {"items": items},
                "pending_action": None,
            }

        # Default: query own course attendance
        assigned_courses = course_repo.list_by_staff(db, user.id)
        if course_code:
            try:
                target = course_repo.get_by_code(db, course_code)
                if target is None or target.staff_id != user.id:
                    raise ForbiddenError(f"You are not assigned to course {course_code}.")
                students_in_scope = enrollment_repo.list_students_in_course(db, target.id)
            except ForbiddenError as exc:
                return {
                    "reply": exc.message,
                    "provider": provider.mode,
                    "intent": "denied_course",
                    "data": None,
                    "pending_action": None,
                }
        else:
            students_in_scope = []
            seen_ids: set[int] = set()
            for c in assigned_courses:
                for s in enrollment_repo.list_students_in_course(db, c.id):
                    if s.id not in seen_ids:
                        students_in_scope.append(s)
                        seen_ids.add(s.id)

        matched_students = _match_student_names_in_text(students_in_scope, message)
        student_query = matched_students[0].full_name if matched_students else None
        date_filter = _extract_date(message) if (ISO_DATE_RE.search(message) or "today" in lower or "yesterday" in lower) else None

        try:
            records = tools.staff_query_own_course_attendance(
                db,
                current_user=user,
                course_code=course_code,
                student_name=student_query,
                date=date_filter,
            )
        except (ForbiddenError, NotFoundError) as exc:
            return {
                "reply": exc.message,
                "provider": provider.mode,
                "intent": "denied_course",
                "data": None,
                "pending_action": None,
            }

        facts = self._format_attendance_facts(records)
        return {
            "reply": provider.format_chat_reply(
                message=message, role="staff", user_name=user.full_name, facts_text=facts
            ),
            "provider": provider.mode,
            "intent": "staff_query_attendance",
            "data": {"records": records[:20]},
            "pending_action": None,
        }

    # --- Admin Chat (All Courses + HITL Writes) ---

    def _handle_admin_chat(
        self,
        db: Session,
        *,
        provider: LLMProvider,
        user: User,
        message: str,
    ) -> dict:
        lower = message.lower()
        course_code = _extract_course_code(db, message)

        if _is_write_intent(message):
            return self._handle_write_proposal(
                db, provider=provider, user=user, message=message, course_code=course_code
            )

        if any(k in lower for k in ("at risk", "at-risk", "below 75", "risk", "low", "streak", "warning")):
            items = tools.admin_get_at_risk_students(db, current_user=user, course_code=course_code)
            facts = self._format_at_risk_facts(items, scope=course_code or "all courses")
            return {
                "reply": provider.format_chat_reply(
                    message=message, role="admin", user_name=user.full_name, facts_text=facts
                ),
                "provider": provider.mode,
                "intent": "admin_at_risk",
                "data": {"items": items},
                "pending_action": None,
            }

        if any(k in lower for k in ("pending review", "review request", "reviews")):
            pending = review_service.list_admin_reviews(db, status=ReviewStatus.PENDING)
            if not pending:
                facts = "There are currently no pending review requests."
            else:
                lines = [
                    f"- #{r.id} {r.student_name} ({r.course_code}, {r.attendance_date}): "
                    f"currently {r.current_attendance_status.value}"
                    for r in pending[:8]
                ]
                facts = f"{len(pending)} pending review request(s):\n" + "\n".join(lines)
            return {
                "reply": provider.format_chat_reply(
                    message=message, role="admin", user_name=user.full_name, facts_text=facts
                ),
                "provider": provider.mode,
                "intent": "admin_pending_reviews",
                "data": {"pending_count": len(pending)},
                "pending_action": None,
            }

        all_students = user_repo.list_all(db, role=UserRole.STUDENT)
        matched_students = _match_student_names_in_text(all_students, message)
        student_query = matched_students[0].full_name if matched_students else None
        date_filter = _extract_date(message) if (ISO_DATE_RE.search(message) or "today" in lower or "yesterday" in lower) else None

        records = tools.admin_query_attendance(
            db,
            current_user=user,
            course_code=course_code,
            student_name=student_query,
            date=date_filter,
        )
        facts = self._format_attendance_facts(records)
        return {
            "reply": provider.format_chat_reply(
                message=message, role="admin", user_name=user.full_name, facts_text=facts
            ),
            "provider": provider.mode,
            "intent": "admin_query_attendance",
            "data": {"records": records[:20]},
            "pending_action": None,
        }

    # --- Shared Write Proposal Builder (HITL — No Direct DB Writes) ---

    def _handle_write_proposal(
        self,
        db: Session,
        *,
        provider: LLMProvider,
        user: User,
        message: str,
        course_code: str | None,
    ) -> dict:
        if not course_code:
            return {
                "reply": (
                    "Please specify the course code (for example: "
                    "'Mark everyone present in CS301 today except Bob')."
                ),
                "provider": provider.mode,
                "intent": "clarification_needed",
                "data": None,
                "pending_action": None,
            }

        course = course_repo.get_by_code(db, course_code)
        if course is None:
            return {
                "reply": f"Course '{course_code}' was not found.",
                "provider": provider.mode,
                "intent": "not_found",
                "data": None,
                "pending_action": None,
            }

        if user.role == UserRole.STAFF and course.staff_id != user.id:
            return {
                "reply": f"Access denied: course {course.code} is not assigned to you.",
                "provider": provider.mode,
                "intent": "denied_course",
                "data": None,
                "pending_action": None,
            }

        lower = message.lower()
        target_date = _extract_date(message)
        main_status = _extract_target_status(message)
        if not main_status:
            return {
                "reply": "Please specify a valid status (present, absent, late, or excused).",
                "provider": provider.mode,
                "intent": "clarification_needed",
                "data": None,
                "pending_action": None,
            }

        enrolled = enrollment_repo.list_students_in_course(db, course.id)
        if not enrolled:
            return {
                "reply": f"Course {course.code} has no enrolled students yet.",
                "provider": provider.mode,
                "intent": "empty_roster",
                "data": None,
                "pending_action": None,
            }

        is_bulk = any(word in lower for word in ("everyone", "all students", "everybody", "all "))
        updates: list[dict] = []

        if is_bulk:
            except_split = re.split(r"\bexcept\b", message, maxsplit=1, flags=re.IGNORECASE)
            except_part = except_split[1] if len(except_split) > 1 else ""
            excluded_students = _match_student_names_in_text(enrolled, except_part) if except_part else []
            excluded_ids = {s.id for s in excluded_students}
            exception_status = _extract_target_status(except_part) or (
                "absent" if main_status != "absent" else "present"
            )
            for student in enrolled:
                status_val = exception_status if student.id in excluded_ids else main_status
                updates.append({"student_id": student.id, "status": status_val})
        else:
            matched = _match_student_names_in_text(enrolled, message)
            if not matched:
                return {
                    "reply": (
                        f"I couldn't match an enrolled student name in {course.code}. "
                        f"Use a student's name (or say 'everyone') to propose an update."
                    ),
                    "provider": provider.mode,
                    "intent": "clarification_needed",
                    "data": None,
                    "pending_action": None,
                }
            for student in matched:
                updates.append({"student_id": student.id, "status": main_status})

        payload = tools.propose_attendance_update(
            db,
            current_user=user,
            course_code=course.code,
            date=target_date,
            updates=updates,
        )
        summary = (
            f"Update {len(payload['changes'])} attendance record(s) for "
            f"{course.code} on {target_date}"
        )
        action = self._store.create(
            user=user,
            action_type="bulk_attendance_update",
            summary=summary,
            payload=payload,
        )

        return {
            "reply": (
                f"Prepared a preview to {summary.lower()}. "
                f"No database changes have been made yet—please review and click Confirm to apply."
            ),
            "provider": provider.mode,
            "intent": "propose_attendance_update",
            "data": None,
            "pending_action": action.to_public_dict(),
        }

    # --- HITL Confirmation / Cancellation ---

    def confirm_action(self, db: Session, *, user: User, action_id: str) -> dict:
        action = self._store.claim_for_confirmation(action_id, user)
        if action.action_type != "bulk_attendance_update":
            raise ValidationError(f"Unsupported pending action type: {action.action_type}")

        payload = action.payload
        course_id = int(payload["course_id"])
        target_date = str(payload["date"])
        changes = payload["changes"]

        if user.role == UserRole.STAFF:
            bulk_payload = AttendanceBulkSave(
                course_id=course_id,
                date=target_date,
                entries=[
                    AttendanceBulkItem(
                        student_id=int(ch["student_id"]),
                        status=AttendanceStatus(ch["new_status"]),
                    )
                    for ch in changes
                ],
            )
            attendance_service.save_staff_bulk_attendance(
                db,
                staff_user=user,
                payload=bulk_payload,
            )
        elif user.role == UserRole.ADMIN:
            attendance_service.admin_bulk_upsert_attendance(
                db,
                admin_user=user,
                course_id=course_id,
                date=target_date,
                entries=[
                    (int(ch["student_id"]), AttendanceStatus(ch["new_status"]))
                    for ch in changes
                ],
            )
        else:
            raise ForbiddenError("Students cannot confirm attendance updates.")

        confirmed = self._store.mark_confirmed(action_id, user)
        return {
            "message": f"Confirmed: updated {len(changes)} record(s) for {payload['course_code']} on {target_date}.",
            "action": confirmed.to_public_dict(),
        }

    def cancel_action(self, *, user: User, action_id: str) -> dict:
        cancelled = self._store.mark_cancelled(action_id, user)
        return {
            "message": "Pending action cancelled. No database changes were made.",
            "action": cancelled.to_public_dict(),
        }

    # --- Fact Formatters ---

    def _format_at_risk_facts(self, items: list[dict], *, scope: str) -> str:
        if not items:
            return f"No students are currently flagged as at-risk in {scope}."
        lines = []
        for item in items:
            rate_txt = f"{item['attendance_rate']:.1f}%" if item["attendance_rate"] is not None else "N/A"
            reasons = ", ".join(item["risk_reasons"])
            lines.append(
                f"- {item['student_name']} ({item['course_code']}): {rate_txt} — {reasons}. "
                f"Needs {item['classes_needed']} consecutive class(es) to reach 75%."
            )
        return f"At-risk students in {scope} ({len(items)}):\n" + "\n".join(lines)

    def _format_attendance_facts(self, records: list[dict]) -> str:
        if not records:
            return "No matching attendance records were found."
        counts: dict[str, int] = {"present": 0, "absent": 0, "late": 0, "excused": 0}
        for rec in records:
            st = str(rec["status"]).lower()
            if st in counts:
                counts[st] += 1
        sample = records[:6]
        lines = [
            f"- {r['date']} | {r['course_code']} | {r['student_name']}: {r['status']}"
            for r in sample
        ]
        summary = (
            f"Found {len(records)} record(s) "
            f"(P:{counts['present']}, A:{counts['absent']}, L:{counts['late']}, E:{counts['excused']})."
        )
        if len(records) > len(sample):
            summary += f" Showing most recent {len(sample)}:"
        return summary + "\n" + "\n".join(lines)


agent = AttendanceAgent()
