/* Student Dashboard Controller */

document.addEventListener("DOMContentLoaded", () => {
  const courseFilter = document.getElementById("student-course-filter");

  async function loadAll() {
    await Promise.all([loadDashboard(), loadAdvisor(), loadHistory(), loadReviews()]);
  }

  async function loadAdvisor() {
    const summaryEl = document.getElementById("student-advisor-summary");
    const gridEl = document.getElementById("student-advisor-grid");
    if (!summaryEl || !gridEl) return;

    try {
      const data = await SAMS.api("/api/agent/at-risk");
      const items = Array.isArray(data.items) ? data.items : [];
      const hasRisk = items.some((i) => i.is_at_risk);
      summaryEl.textContent = data.summary || "No recovery advice available yet.";
      summaryEl.classList.toggle("has-risk", hasRisk);

      if (!items.length) {
        gridEl.innerHTML = `<div class="empty-state">No enrolled courses to analyze yet.</div>`;
        return;
      }

      gridEl.innerHTML = items.map((item) => {
        const rateLabel = SAMS.formatRate(item.attendance_rate);
        let headline = "No countable records";
        let detail = "Wait for attendance to be recorded.";
        if (item.countable_records > 0) {
          if (item.below_threshold) {
            headline = `Attend next ${item.classes_needed}`;
            detail = `Consecutive class(es) needed to reach 75% (current: ${rateLabel}).`;
          } else {
            headline = `Safe buffer: ${item.safe_to_miss}`;
            detail = `Class(es) you could miss while staying >= 75% (current: ${rateLabel}).`;
          }
        }
        const streakNote = item.consecutive_absences >= 3
          ? `<div class="mt-1"><span class="pill pill-danger">${item.consecutive_absences} consecutive absences</span></div>`
          : "";

        return `
          <div class="advisor-card ${item.is_at_risk ? "advisor-risk" : ""}">
            <div class="course-code-row">
              <span class="course-code">${SAMS.escapeHtml(item.course_code)}</span>
              ${item.below_threshold ? `<span class="pill pill-danger">Needs Recovery</span>` : (item.attendance_rate === null ? `<span class="pill pill-neutral">N/A</span>` : `<span class="pill pill-present">On Track</span>`)}
            </div>
            <div class="advisor-stat">${SAMS.escapeHtml(headline)}</div>
            <div class="form-hint">${SAMS.escapeHtml(detail)}</div>
            ${streakNote}
          </div>
        `;
      }).join("");
    } catch (err) {
      summaryEl.textContent = `Unable to load recovery advisor: ${err.message}`;
    }
  }

  async function loadDashboard() {
    try {
      const data = await SAMS.api("/api/student/dashboard");
      const overallRate = data.overall.attendance_rate;
      const overallLabel = SAMS.formatRate(overallRate);
      const overallWarn = data.overall.below_threshold === true;

      document.getElementById("student-stats").innerHTML = `
        <div class="stat-card ${overallWarn ? "stat-warn" : ""}">
          <div class="stat-label">Overall Attendance</div>
          <div class="stat-value">${SAMS.escapeHtml(overallLabel)}</div>
          <div class="stat-meta">${overallRate === null ? "No countable records yet" : (overallWarn ? "Below 75% threshold" : "Meeting 75% threshold")}</div>
        </div>
        <div class="stat-card">
          <div class="stat-label">Enrolled Courses</div>
          <div class="stat-value">${data.enrolled_courses_count}</div>
          <div class="stat-meta">${data.overall.total_records} total recorded sessions</div>
        </div>
        <div class="stat-card ${data.courses_below_threshold > 0 ? "stat-warn" : ""}">
          <div class="stat-label">Courses Below 75%</div>
          <div class="stat-value">${data.courses_below_threshold}</div>
          <div class="stat-meta">${data.courses_below_threshold > 0 ? "Needs attention" : "All courses healthy"}</div>
        </div>
        <div class="stat-card">
          <div class="stat-label">Pending Reviews</div>
          <div class="stat-value">${data.pending_reviews_count}</div>
          <div class="stat-meta">Awaiting admin review</div>
        </div>
      `;

      const prevFilter = courseFilter.value;
      courseFilter.innerHTML = `<option value="">All Enrolled Courses</option>` +
        data.courses.map((c) => `<option value="${c.course_id}">${SAMS.escapeHtml(c.code)} — ${SAMS.escapeHtml(c.title)}</option>`).join("");
      courseFilter.value = prevFilter;

      const grid = document.getElementById("student-courses-grid");
      if (!data.courses.length) {
        grid.innerHTML = `<div class="empty-state">You are not enrolled in any courses yet.</div>`;
        return;
      }

      grid.innerHTML = data.courses.map((c) => {
        const rateLabel = SAMS.formatRate(c.attendance_rate);
        const pctWidth = c.attendance_rate === null ? 0 : Math.min(100, Math.max(0, c.attendance_rate));
        const fillClass = c.attendance_rate === null ? "na" : (c.below_threshold ? "warn" : "");
        const badge = c.attendance_rate === null
          ? `<span class="pill pill-neutral">N/A</span>`
          : c.below_threshold
            ? `<span class="pill pill-danger">Below 75%</span>`
            : `<span class="pill pill-present">On Track</span>`;

        return `
          <article class="course-card ${c.below_threshold ? "course-warning" : ""}">
            <div class="course-code-row">
              <span class="course-code">${SAMS.escapeHtml(c.code)}</span>
              ${badge}
            </div>
            <h3 class="course-title">${SAMS.escapeHtml(c.title)}</h3>
            <div class="course-meta">Instructor: ${SAMS.escapeHtml(c.staff_name)}</div>
            <div class="progress-row">
              <span>Attendance Rate</span>
              <span class="${c.below_threshold ? "text-danger" : ""}">${SAMS.escapeHtml(rateLabel)}</span>
            </div>
            <div class="progress-track">
              <div class="progress-fill ${fillClass}" style="width: ${pctWidth}%;"></div>
            </div>
            <div class="mini-counts">
              <span>Present: <strong>${c.present_count}</strong></span>
              <span>Absent: <strong>${c.absent_count}</strong></span>
              <span>Late: <strong>${c.late_count}</strong></span>
              <span>Excused: <strong>${c.excused_count}</strong></span>
            </div>
          </article>
        `;
      }).join("");
    } catch (err) {
      SAMS.toast(err.message, "error");
    }
  }

  async function loadHistory() {
    try {
      const courseId = courseFilter.value;
      const url = courseId
        ? `/api/student/attendance?course_id=${encodeURIComponent(courseId)}`
        : "/api/student/attendance";
      const records = await SAMS.api(url);

      const tbody = document.getElementById("student-history-body");
      if (!records.length) {
        tbody.innerHTML = `<tr><td colspan="5" class="empty-state">No attendance records found.</td></tr>`;
        return;
      }

      tbody.innerHTML = records.map((r) => `
        <tr>
          <td><strong>${SAMS.escapeHtml(r.date)}</strong></td>
          <td><strong>${SAMS.escapeHtml(r.course_code)}</strong> &mdash; ${SAMS.escapeHtml(r.course_title)}</td>
          <td>${SAMS.statusPill(r.status)}</td>
          <td class="text-muted">${SAMS.escapeHtml(r.marked_by_name)}</td>
          <td>
            ${r.has_pending_review
              ? `<span class="pill pill-pending">Pending Review</span>`
              : `<button type="button" class="btn btn-secondary btn-sm" data-review-record="${r.id}">Request Review</button>`
            }
          </td>
        </tr>
      `).join("");

      tbody.querySelectorAll("[data-review-record]").forEach((btn) => {
        btn.addEventListener("click", () => {
          const rec = records.find((x) => x.id === Number(btn.dataset.reviewRecord));
          if (!rec) return;
          openReviewModal(rec);
        });
      });
    } catch (err) {
      SAMS.toast(err.message, "error");
    }
  }

  function openReviewModal(rec) {
    SAMS.openModal({
      title: "Request Attendance Review",
      submitLabel: "Submit Request",
      bodyHtml: `
        <div class="form-error modal-error hidden"></div>
        <p style="margin-top:0;">
          <strong>${SAMS.escapeHtml(rec.course_code)}</strong> &mdash; ${SAMS.escapeHtml(rec.date)}
          (currently ${SAMS.statusPill(rec.status)})
        </p>
        <div class="form-group">
          <label for="m-review-message">Explain the discrepancy</label>
          <textarea id="m-review-message" class="textarea" placeholder="Provide details so the Admin can review and update this record..."></textarea>
          <span class="form-hint">Minimum 5 characters. Only one pending request is allowed per attendance record.</span>
        </div>
      `,
      onSubmit: async (bodyEl) => {
        const message = bodyEl.querySelector("#m-review-message").value.trim();
        if (message.length < 5) {
          throw new Error("Please enter at least 5 characters explaining the discrepancy.");
        }
        await SAMS.api("/api/student/reviews", {
          method: "POST",
          body: { attendance_id: rec.id, message },
        });
        SAMS.toast("Review request submitted.");
        await loadAll();
      },
    });
  }

  async function loadReviews() {
    try {
      const reviews = await SAMS.api("/api/student/reviews");
      const list = document.getElementById("student-reviews-list");
      if (!reviews.length) {
        list.innerHTML = `<div class="empty-state">You have not submitted any review requests yet.</div>`;
        return;
      }

      list.innerHTML = reviews.map((r) => `
        <article class="review-item review-${SAMS.escapeHtml(r.status)}">
          <div class="review-head">
            <div>
              <span class="course-code">${SAMS.escapeHtml(r.course_code)}</span>
              <strong>${SAMS.escapeHtml(r.course_title)}</strong>
              <div class="review-meta">
                <span>Date: <strong>${SAMS.escapeHtml(r.attendance_date)}</strong></span>
                <span>&middot; Current status: ${SAMS.statusPill(r.current_attendance_status)}</span>
                <span>&middot; Submitted: ${SAMS.escapeHtml(SAMS.formatDateTime(r.created_at))}</span>
              </div>
            </div>
            <div>${SAMS.statusPill(r.status)}</div>
          </div>
          <div class="review-body">${SAMS.escapeHtml(r.message)}</div>
          ${r.admin_response ? `
            <div class="review-response">
              <strong>Admin reply${r.reviewed_by_name ? ` (${SAMS.escapeHtml(r.reviewed_by_name)})` : ""}:</strong>
              ${SAMS.escapeHtml(r.admin_response)}
              ${r.resolved_at ? `<span class="form-hint"> &middot; ${SAMS.escapeHtml(SAMS.formatDateTime(r.resolved_at))}</span>` : ""}
            </div>
          ` : `<p class="form-hint mt-1" style="margin-bottom:0;">Waiting for Admin response.</p>`}
        </article>
      `).join("");
    } catch (err) {
      SAMS.toast(err.message, "error");
    }
  }

  document.querySelectorAll("[data-advisor-ask]").forEach((btn) => {
    btn.addEventListener("click", () => {
      if (window.SAMSAgent) {
        window.SAMSAgent.ask(btn.dataset.advisorAsk);
      }
    });
  });

  courseFilter.addEventListener("change", loadHistory);
  loadAll();
});
