/* Staff Dashboard Controller */

document.addEventListener("DOMContentLoaded", () => {
  const state = {
    courses: [],
    selectedCourseId: null,
    roster: [],
    draftStatuses: {},
  };

  const dateInput = document.getElementById("staff-date-input");
  dateInput.value = SAMS.todayIso();

  async function loadCourses() {
    try {
      const courses = await SAMS.api("/api/staff/courses");
      state.courses = courses;

      const grid = document.getElementById("staff-courses-grid");
      if (!courses.length) {
        grid.innerHTML = `<div class="empty-state">No courses are currently assigned to your account.</div>`;
        document.getElementById("staff-workspace").classList.add("hidden");
        document.getElementById("staff-summary-card").classList.add("hidden");
        return;
      }

      if (!state.selectedCourseId || !courses.some((c) => c.course_id === state.selectedCourseId)) {
        state.selectedCourseId = courses[0].course_id;
      }

      grid.innerHTML = courses.map((c) => {
        const rateLabel = SAMS.formatRate(c.attendance_rate);
        const pctWidth = c.attendance_rate === null ? 0 : Math.min(100, Math.max(0, c.attendance_rate));
        const fillClass = c.attendance_rate === null ? "na" : (c.below_threshold ? "warn" : "");
        const isActive = c.course_id === state.selectedCourseId;

        return `
          <article class="course-card ${isActive ? "course-active" : ""} ${c.below_threshold ? "course-warning" : ""}" data-course-card="${c.course_id}">
            <div class="course-code-row">
              <span class="course-code">${SAMS.escapeHtml(c.code)}</span>
              ${c.below_threshold ? `<span class="pill pill-danger">Below 75%</span>` : (c.attendance_rate === null ? `<span class="pill pill-neutral">N/A</span>` : `<span class="pill pill-present">On Track</span>`)}
            </div>
            <h3 class="course-title">${SAMS.escapeHtml(c.title)}</h3>
            <div class="course-meta">${c.enrolled_count} enrolled students &middot; ${c.total_records} records</div>
            <div class="progress-row">
              <span>Attendance Rate</span>
              <span>${SAMS.escapeHtml(rateLabel)}</span>
            </div>
            <div class="progress-track">
              <div class="progress-fill ${fillClass}" style="width: ${pctWidth}%;"></div>
            </div>
            <div class="mini-counts">
              <span>P: <strong>${c.present_count}</strong></span>
              <span>A: <strong>${c.absent_count}</strong></span>
              <span>L: <strong>${c.late_count}</strong></span>
              <span>E: <strong>${c.excused_count}</strong></span>
            </div>
            <button type="button" class="btn ${isActive ? "btn-primary" : "btn-secondary"} btn-sm" data-select-course="${c.course_id}">
              ${isActive ? "Selected" : "Manage Attendance"}
            </button>
          </article>
        `;
      }).join("");

      grid.querySelectorAll("[data-select-course]").forEach((btn) => {
        btn.addEventListener("click", () => {
          state.selectedCourseId = Number(btn.dataset.selectCourse);
          loadCourses();
        });
      });

      document.getElementById("staff-workspace").classList.remove("hidden");
      document.getElementById("staff-summary-card").classList.remove("hidden");
      await Promise.all([loadRoster(), loadSummary(), loadAtRisk()]);
    } catch (err) {
      SAMS.toast(err.message, "error");
    }
  }

  async function loadAtRisk() {
    const summaryEl = document.getElementById("staff-at-risk-summary");
    const tbody = document.getElementById("staff-at-risk-body");
    if (!summaryEl || !tbody) return;

    try {
      const data = await SAMS.api("/api/agent/at-risk");
      const items = Array.isArray(data.items) ? data.items : [];
      summaryEl.textContent = data.summary || "No at-risk data available.";
      summaryEl.classList.toggle("has-risk", items.length > 0);

      if (!items.length) {
        tbody.innerHTML = `<tr><td colspan="6" class="empty-state">No students are currently flagged as at-risk in your assigned courses.</td></tr>`;
        return;
      }

      tbody.innerHTML = items.map((item) => {
        const rateLabel = SAMS.formatRate(item.attendance_rate);
        const reasonsHtml = (item.risk_reasons || [])
          .map((reason) => `<span class="pill pill-danger">${SAMS.escapeHtml(reason)}</span>`)
          .join(" ");
        return `
          <tr style="background:#fffafa;">
            <td><strong>${SAMS.escapeHtml(item.student_name)}</strong><br/><span class="form-hint">${SAMS.escapeHtml(item.student_email)}</span></td>
            <td><span class="course-code">${SAMS.escapeHtml(item.course_code)}</span></td>
            <td class="${item.below_threshold ? "text-danger" : ""}"><strong>${SAMS.escapeHtml(rateLabel)}</strong></td>
            <td>${item.consecutive_absences}</td>
            <td><div class="risk-reasons">${reasonsHtml}</div></td>
            <td><strong>${item.classes_needed}</strong></td>
          </tr>
        `;
      }).join("");
    } catch (err) {
      summaryEl.textContent = `Unable to load at-risk alerts: ${err.message}`;
    }
  }

  async function loadRoster() {
    if (!state.selectedCourseId) return;
    const course = state.courses.find((c) => c.course_id === state.selectedCourseId);
    const dateVal = dateInput.value;
    document.getElementById("selected-course-heading").textContent =
      course ? `Attendance Sheet — ${course.code}: ${course.title}` : "Attendance Sheet";
    document.getElementById("staff-roster-error").classList.add("hidden");

    try {
      const roster = await SAMS.api(
        `/api/staff/courses/${state.selectedCourseId}/roster?date=${encodeURIComponent(dateVal)}`
      );
      state.roster = roster;
      state.draftStatuses = {};
      roster.forEach((row) => {
        state.draftStatuses[row.student_id] = row.status || null;
      });
      renderRoster();
    } catch (err) {
      SAMS.toast(err.message, "error");
    }
  }

  function renderRoster() {
    const tbody = document.getElementById("staff-roster-body");
    if (!state.roster.length) {
      tbody.innerHTML = `<tr><td colspan="4" class="empty-state">No students are enrolled in this course yet.</td></tr>`;
      return;
    }

    tbody.innerHTML = state.roster.map((row) => {
      const draft = state.draftStatuses[row.student_id];
      const buttons = ["present", "absent", "late", "excused"].map((st) => {
        const label = st.charAt(0).toUpperCase() + st.slice(1);
        const activeClass = draft === st ? `active-${st}` : "";
        return `<button type="button" class="status-toggle ${activeClass}" data-sid="${row.student_id}" data-status="${st}">${label}</button>`;
      }).join("");

      return `
        <tr>
          <td><strong>${SAMS.escapeHtml(row.student_name)}</strong></td>
          <td class="text-muted">${SAMS.escapeHtml(row.student_email)}</td>
          <td>${row.status ? SAMS.statusPill(row.status) : `<span class="pill pill-neutral">Unmarked</span>`}</td>
          <td>
            <div class="status-toggle-group" role="group" aria-label="Attendance status for ${SAMS.escapeHtml(row.student_name)}">
              ${buttons}
            </div>
          </td>
        </tr>
      `;
    }).join("");

    tbody.querySelectorAll(".status-toggle").forEach((btn) => {
      btn.addEventListener("click", () => {
        const sid = Number(btn.dataset.sid);
        const status = btn.dataset.status;
        state.draftStatuses[sid] = status;
        document.getElementById("staff-roster-error").classList.add("hidden");
        renderRoster();
      });
    });
  }

  async function loadSummary() {
    if (!state.selectedCourseId) return;
    try {
      const data = await SAMS.api(`/api/staff/courses/${state.selectedCourseId}/summary`);
      document.getElementById("summary-course-heading").textContent =
        `Student Summary — ${data.course.code}: ${data.course.title}`;

      const tbody = document.getElementById("staff-summary-body");
      if (!data.students.length) {
        tbody.innerHTML = `<tr><td colspan="7" class="empty-state">No students enrolled in this course.</td></tr>`;
        return;
      }

      tbody.innerHTML = data.students.map((s) => {
        const rateLabel = SAMS.formatRate(s.attendance_rate);
        const badge = s.attendance_rate === null
          ? `<span class="pill pill-neutral">No Records</span>`
          : s.below_threshold
            ? `<span class="pill pill-danger">Below 75%</span>`
            : `<span class="pill pill-present">On Track</span>`;

        return `
          <tr ${s.below_threshold ? 'style="background:#fff5f5;"' : ""}>
            <td><strong>${SAMS.escapeHtml(s.student_name)}</strong><br/><span class="form-hint">${SAMS.escapeHtml(s.student_email)}</span></td>
            <td>${s.present_count}</td>
            <td>${s.absent_count}</td>
            <td>${s.late_count}</td>
            <td>${s.excused_count}</td>
            <td><strong>${SAMS.escapeHtml(rateLabel)}</strong></td>
            <td>${badge}</td>
          </tr>
        `;
      }).join("");
    } catch (err) {
      SAMS.toast(err.message, "error");
    }
  }

  dateInput.addEventListener("change", loadRoster);

  document.getElementById("mark-all-present-btn").addEventListener("click", () => {
    state.roster.forEach((row) => {
      state.draftStatuses[row.student_id] = "present";
    });
    document.getElementById("staff-roster-error").classList.add("hidden");
    renderRoster();
  });

  document.getElementById("save-bulk-btn").addEventListener("click", async () => {
    if (!state.selectedCourseId || !state.roster.length) return;
    const errBox = document.getElementById("staff-roster-error");
    errBox.classList.add("hidden");

    const entries = [];
    const unmarked = [];
    state.roster.forEach((row) => {
      const st = state.draftStatuses[row.student_id];
      if (!st) {
        unmarked.push(row.student_name);
      } else {
        entries.push({ student_id: row.student_id, status: st });
      }
    });

    if (unmarked.length > 0) {
      errBox.textContent = `Please select a status for all students before saving (missing: ${unmarked.join(", ")}).`;
      errBox.classList.remove("hidden");
      return;
    }

    const saveBtn = document.getElementById("save-bulk-btn");
    saveBtn.disabled = true;
    try {
      await SAMS.api("/api/staff/attendance/bulk", {
        method: "POST",
        body: {
          course_id: state.selectedCourseId,
          date: dateInput.value,
          entries,
        },
      });
      SAMS.toast(`Attendance saved for ${dateInput.value}.`);
      await loadCourses();
    } catch (err) {
      errBox.textContent = err.message;
      errBox.classList.remove("hidden");
    } finally {
      saveBtn.disabled = false;
    }
  });

  document.addEventListener("sams:data-updated", () => {
    loadCourses();
  });

  loadCourses();
});
