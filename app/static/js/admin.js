/* Admin Dashboard Controller */

document.addEventListener("DOMContentLoaded", () => {
  const state = {
    users: [],
    courses: [],
    enrollments: [],
    reviewFilter: "",
    activeTab: "overview",
  };

  function switchTab(tabName) {
    state.activeTab = tabName;
    document.querySelectorAll(".tab-btn").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.tab === tabName);
    });
    document.querySelectorAll(".tab-panel").forEach((panel) => {
      panel.classList.toggle("active", panel.id === `tab-${tabName}`);
    });
    if (tabName === "overview") loadOverview();
    if (tabName === "users") loadUsers();
    if (tabName === "courses") loadCoursesAndEnrollments();
    if (tabName === "attendance") loadAttendanceTab();
    if (tabName === "reviews") loadReviews();
  }

  document.querySelectorAll(".tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => switchTab(btn.dataset.tab));
  });

  document.getElementById("goto-reviews-btn").addEventListener("click", () => {
    switchTab("reviews");
  });

  function updatePendingBadge(count) {
    const badge = document.getElementById("nav-pending-count");
    if (count > 0) {
      badge.textContent = String(count);
      badge.classList.remove("hidden");
    } else {
      badge.classList.add("hidden");
    }
  }

  async function loadOverview() {
    try {
      const [stats, summaries, atRisk] = await Promise.all([
        SAMS.api("/api/admin/stats"),
        SAMS.api("/api/admin/course-summaries"),
        SAMS.api("/api/agent/at-risk"),
      ]);
      updatePendingBadge(stats.pending_review_requests);
      renderAdminAtRisk(atRisk);

      const rateText = SAMS.formatRate(stats.overall_attendance_rate);
      const isLow = stats.overall_attendance_rate !== null && stats.overall_attendance_rate < 75;
      document.getElementById("overview-stats").innerHTML = `
        <div class="stat-card">
          <div class="stat-label">Total Users</div>
          <div class="stat-value">${stats.total_users}</div>
          <div class="stat-meta">${stats.total_admins} admin &middot; ${stats.total_staff} staff &middot; ${stats.total_students} students</div>
        </div>
        <div class="stat-card">
          <div class="stat-label">Courses</div>
          <div class="stat-value">${stats.total_courses}</div>
          <div class="stat-meta">${stats.total_attendance_records} attendance records</div>
        </div>
        <div class="stat-card ${isLow ? "stat-warn" : ""}">
          <div class="stat-label">Overall Attendance</div>
          <div class="stat-value">${SAMS.escapeHtml(rateText)}</div>
          <div class="stat-meta">${stats.overall_attendance_rate === null ? "No countable records yet" : (isLow ? "Below 75% target" : "Meeting 75% target")}</div>
        </div>
        <div class="stat-card ${stats.pending_review_requests > 0 ? "stat-warn" : ""}">
          <div class="stat-label">Pending Reviews</div>
          <div class="stat-value">${stats.pending_review_requests}</div>
          <div class="stat-meta">${stats.pending_review_requests > 0 ? "Action required" : "All caught up"}</div>
        </div>
      `;

      const tbody = document.getElementById("overview-courses-body");
      if (!summaries.length) {
        tbody.innerHTML = `<tr><td colspan="6" class="empty-state">No courses configured yet.</td></tr>`;
        return;
      }

      tbody.innerHTML = summaries.map((c) => {
        const rateLabel = SAMS.formatRate(c.attendance_rate);
        const pctWidth = c.attendance_rate === null ? 0 : Math.min(100, Math.max(0, c.attendance_rate));
        const fillClass = c.attendance_rate === null ? "na" : (c.below_threshold ? "warn" : "");
        const statusBadge = c.attendance_rate === null
          ? `<span class="pill pill-neutral">No Records</span>`
          : c.below_threshold
            ? `<span class="pill pill-danger">Below 75%</span>`
            : `<span class="pill pill-present">On Track</span>`;

        return `
          <tr>
            <td><strong>${SAMS.escapeHtml(c.code)}</strong> &mdash; ${SAMS.escapeHtml(c.title)}</td>
            <td>${SAMS.escapeHtml(c.staff_name)}</td>
            <td>${c.enrolled_count}</td>
            <td class="text-muted">${c.present_count} / ${c.absent_count} / ${c.late_count} / ${c.excused_count}</td>
            <td style="min-width: 160px;">
              <div class="progress-row">
                <span>${SAMS.escapeHtml(rateLabel)}</span>
              </div>
              <div class="progress-track">
                <div class="progress-fill ${fillClass}" style="width: ${pctWidth}%;"></div>
              </div>
            </td>
            <td>${statusBadge}</td>
          </tr>
        `;
      }).join("");
    } catch (err) {
      SAMS.toast(err.message, "error");
    }
  }

  function renderAdminAtRisk(data) {
    const summaryEl = document.getElementById("admin-at-risk-summary");
    const tbody = document.getElementById("admin-at-risk-body");
    if (!summaryEl || !tbody) return;

    const items = (data && Array.isArray(data.items)) ? data.items : [];
    summaryEl.textContent = (data && data.summary) ? data.summary : "No at-risk data available.";
    summaryEl.classList.toggle("has-risk", items.length > 0);

    if (!items.length) {
      tbody.innerHTML = `<tr><td colspan="6" class="empty-state">No students are currently flagged as at-risk.</td></tr>`;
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
  }

  // --- Users ---
  async function loadUsers() {
    try {
      const role = document.getElementById("users-role-filter").value;
      const search = document.getElementById("users-search").value.trim();
      const params = new URLSearchParams();
      if (role) params.set("role", role);
      if (search) params.set("search", search);

      const url = `/api/admin/users${params.toString() ? `?${params.toString()}` : ""}`;
      const users = await SAMS.api(url);
      if (!role && !search) {
        state.users = users;
      }

      const tbody = document.getElementById("users-table-body");
      if (!users.length) {
        tbody.innerHTML = `<tr><td colspan="5" class="empty-state">No matching users found.</td></tr>`;
        return;
      }
      tbody.innerHTML = users.map((u) => `
        <tr>
          <td><strong>${SAMS.escapeHtml(u.full_name)}</strong></td>
          <td>${SAMS.escapeHtml(u.email)}</td>
          <td><span class="badge badge-${SAMS.escapeHtml(u.role)}">${SAMS.escapeHtml(u.role)}</span></td>
          <td class="text-muted">${SAMS.escapeHtml(SAMS.formatDateTime(u.created_at))}</td>
          <td>
            <div class="row-actions">
              <button type="button" class="btn btn-secondary btn-sm" data-edit-user="${u.id}">Edit</button>
              <button type="button" class="btn btn-outline-danger btn-sm" data-delete-user="${u.id}" data-user-name="${SAMS.escapeHtml(u.full_name)}">Delete</button>
            </div>
          </td>
        </tr>
      `).join("");

      tbody.querySelectorAll("[data-edit-user]").forEach((btn) => {
        btn.addEventListener("click", () => {
          const user = users.find((x) => x.id === Number(btn.dataset.editUser));
          if (user) openUserModal(user);
        });
      });

      tbody.querySelectorAll("[data-delete-user]").forEach((btn) => {
        btn.addEventListener("click", () => {
          const id = Number(btn.dataset.deleteUser);
          const name = btn.dataset.userName;
          SAMS.openModal({
            title: "Delete User",
            submitLabel: "Delete",
            submitClass: "btn-danger",
            bodyHtml: `
              <div class="form-error modal-error hidden"></div>
              <p>Are you sure you want to delete <strong>${SAMS.escapeHtml(name)}</strong>?</p>
              <p class="form-hint">Users referenced by courses, enrollments, attendance records, or review requests cannot be deleted.</p>
            `,
            onSubmit: async () => {
              await SAMS.api(`/api/admin/users/${id}`, { method: "DELETE" });
              SAMS.toast("User deleted successfully.");
              await refreshUsersAndStats();
            },
          });
        });
      });
    } catch (err) {
      SAMS.toast(err.message, "error");
    }
  }

  async function refreshUsersAndStats() {
    state.users = await SAMS.api("/api/admin/users");
    await loadUsers();
    const stats = await SAMS.api("/api/admin/stats");
    updatePendingBadge(stats.pending_review_requests);
  }

  function openUserModal(user = null) {
    const isEdit = Boolean(user);
    SAMS.openModal({
      title: isEdit ? "Edit User" : "Add New User",
      submitLabel: isEdit ? "Save Changes" : "Create User",
      bodyHtml: `
        <div class="form-error modal-error hidden"></div>
        <div class="form-group">
          <label for="m-user-name">Full Name</label>
          <input id="m-user-name" type="text" class="input" value="${SAMS.escapeHtml(user ? user.full_name : "")}" required />
        </div>
        <div class="form-group">
          <label for="m-user-email">Email</label>
          <input id="m-user-email" type="email" class="input" value="${SAMS.escapeHtml(user ? user.email : "")}" placeholder="name@sams.edu" required />
        </div>
        <div class="form-group">
          <label for="m-user-role">Role</label>
          <select id="m-user-role" class="select">
            <option value="student" ${user && user.role === "student" ? "selected" : ""}>Student</option>
            <option value="staff" ${user && user.role === "staff" ? "selected" : ""}>Staff</option>
            <option value="admin" ${user && user.role === "admin" ? "selected" : ""}>Admin</option>
          </select>
        </div>
        <div class="form-group">
          <label for="m-user-password">${isEdit ? "New Password (optional)" : "Password"}</label>
          <input id="m-user-password" type="password" class="input" placeholder="${isEdit ? "Leave blank to keep current password" : "Minimum 6 characters"}" />
        </div>
      `,
      onSubmit: async (bodyEl) => {
        const full_name = bodyEl.querySelector("#m-user-name").value.trim();
        const email = bodyEl.querySelector("#m-user-email").value.trim();
        const role = bodyEl.querySelector("#m-user-role").value;
        const password = bodyEl.querySelector("#m-user-password").value;

        if (isEdit) {
          const payload = { full_name, email, role };
          if (password) payload.password = password;
          await SAMS.api(`/api/admin/users/${user.id}`, { method: "PUT", body: payload });
          SAMS.toast("User updated successfully.");
        } else {
          await SAMS.api("/api/admin/users", {
            method: "POST",
            body: { full_name, email, role, password },
          });
          SAMS.toast("User created successfully.");
        }
        await refreshUsersAndStats();
      },
    });
  }

  document.getElementById("add-user-btn").addEventListener("click", () => openUserModal(null));
  document.getElementById("users-role-filter").addEventListener("change", loadUsers);
  document.getElementById("users-search").addEventListener("input", () => {
    window.clearTimeout(window._samsUserSearchTimer);
    window._samsUserSearchTimer = window.setTimeout(loadUsers, 200);
  });

  // --- Courses & Enrollments ---
  async function ensureBaseLists() {
    const [users, courses] = await Promise.all([
      SAMS.api("/api/admin/users"),
      SAMS.api("/api/admin/courses"),
    ]);
    state.users = users;
    state.courses = courses;
  }

  async function loadCoursesAndEnrollments() {
    try {
      await ensureBaseLists();
      const filterSelect = document.getElementById("enroll-course-filter");
      const currentFilter = filterSelect.value;
      filterSelect.innerHTML = `<option value="">All Courses</option>` +
        state.courses.map((c) => `<option value="${c.id}">${SAMS.escapeHtml(c.code)} — ${SAMS.escapeHtml(c.title)}</option>`).join("");
      filterSelect.value = currentFilter;

      const cBody = document.getElementById("courses-table-body");
      if (!state.courses.length) {
        cBody.innerHTML = `<tr><td colspan="5" class="empty-state">No courses created yet.</td></tr>`;
      } else {
        cBody.innerHTML = state.courses.map((c) => `
          <tr>
            <td><span class="course-code">${SAMS.escapeHtml(c.code)}</span></td>
            <td><strong>${SAMS.escapeHtml(c.title)}</strong></td>
            <td>${SAMS.escapeHtml(c.staff_name)}</td>
            <td>${c.enrolled_count}</td>
            <td>
              <div class="row-actions">
                <button type="button" class="btn btn-secondary btn-sm" data-edit-course="${c.id}">Edit</button>
                <button type="button" class="btn btn-outline-danger btn-sm" data-delete-course="${c.id}" data-course-code="${SAMS.escapeHtml(c.code)}">Delete</button>
              </div>
            </td>
          </tr>
        `).join("");

        cBody.querySelectorAll("[data-edit-course]").forEach((btn) => {
          btn.addEventListener("click", () => {
            const course = state.courses.find((x) => x.id === Number(btn.dataset.editCourse));
            if (course) openCourseModal(course);
          });
        });

        cBody.querySelectorAll("[data-delete-course]").forEach((btn) => {
          btn.addEventListener("click", () => {
            const id = Number(btn.dataset.deleteCourse);
            const code = btn.dataset.courseCode;
            SAMS.openModal({
              title: "Delete Course",
              submitLabel: "Delete Course",
              submitClass: "btn-danger",
              bodyHtml: `
                <div class="form-error modal-error hidden"></div>
                <p>Delete <strong>${SAMS.escapeHtml(code)}</strong>? All enrollments, attendance records, and review requests for this course will also be removed.</p>
              `,
              onSubmit: async () => {
                await SAMS.api(`/api/admin/courses/${id}`, { method: "DELETE" });
                SAMS.toast("Course deleted.");
                await loadCoursesAndEnrollments();
              },
            });
          });
        });
      }

      await loadEnrollments();
    } catch (err) {
      SAMS.toast(err.message, "error");
    }
  }

  async function loadEnrollments() {
    try {
      const courseId = document.getElementById("enroll-course-filter").value;
      const url = courseId ? `/api/admin/enrollments?course_id=${encodeURIComponent(courseId)}` : "/api/admin/enrollments";
      const enrollments = await SAMS.api(url);
      state.enrollments = enrollments;

      const eBody = document.getElementById("enrollments-table-body");
      if (!enrollments.length) {
        eBody.innerHTML = `<tr><td colspan="4" class="empty-state">No enrollments found.</td></tr>`;
        return;
      }

      eBody.innerHTML = enrollments.map((e) => `
        <tr>
          <td><strong>${SAMS.escapeHtml(e.course_code)}</strong> &mdash; ${SAMS.escapeHtml(e.course_title)}</td>
          <td>${SAMS.escapeHtml(e.student_name)}</td>
          <td class="text-muted">${SAMS.escapeHtml(e.student_email)}</td>
          <td>
            <button type="button" class="btn btn-outline-danger btn-sm" data-remove-enrollment="${e.id}">Remove</button>
          </td>
        </tr>
      `).join("");

      eBody.querySelectorAll("[data-remove-enrollment]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          try {
            await SAMS.api(`/api/admin/enrollments/${Number(btn.dataset.removeEnrollment)}`, { method: "DELETE" });
            SAMS.toast("Enrollment removed.");
            await loadCoursesAndEnrollments();
          } catch (err) {
            SAMS.toast(err.message, "error");
          }
        });
      });
    } catch (err) {
      SAMS.toast(err.message, "error");
    }
  }

  function openCourseModal(course = null) {
    const isEdit = Boolean(course);
    const staffUsers = state.users.filter((u) => u.role === "staff");
    if (!staffUsers.length) {
      SAMS.toast("Create a staff account before adding courses.", "error");
      return;
    }

    SAMS.openModal({
      title: isEdit ? "Edit Course" : "Add New Course",
      submitLabel: isEdit ? "Save Changes" : "Create Course",
      bodyHtml: `
        <div class="form-error modal-error hidden"></div>
        <div class="form-group">
          <label for="m-course-code">Course Code</label>
          <input id="m-course-code" type="text" class="input" value="${SAMS.escapeHtml(course ? course.code : "")}" placeholder="e.g. CS304" required />
        </div>
        <div class="form-group">
          <label for="m-course-title">Course Title</label>
          <input id="m-course-title" type="text" class="input" value="${SAMS.escapeHtml(course ? course.title : "")}" placeholder="e.g. Computer Networks" required />
        </div>
        <div class="form-group">
          <label for="m-course-staff">Assigned Staff Instructor</label>
          <select id="m-course-staff" class="select">
            ${staffUsers.map((s) => `<option value="${s.id}" ${course && course.staff_id === s.id ? "selected" : ""}>${SAMS.escapeHtml(s.full_name)} (${SAMS.escapeHtml(s.email)})</option>`).join("")}
          </select>
        </div>
      `,
      onSubmit: async (bodyEl) => {
        const payload = {
          code: bodyEl.querySelector("#m-course-code").value.trim(),
          title: bodyEl.querySelector("#m-course-title").value.trim(),
          staff_id: Number(bodyEl.querySelector("#m-course-staff").value),
        };
        if (isEdit) {
          await SAMS.api(`/api/admin/courses/${course.id}`, { method: "PUT", body: payload });
          SAMS.toast("Course updated successfully.");
        } else {
          await SAMS.api("/api/admin/courses", { method: "POST", body: payload });
          SAMS.toast("Course created successfully.");
        }
        await loadCoursesAndEnrollments();
      },
    });
  }

  function openEnrollmentModal() {
    const students = state.users.filter((u) => u.role === "student");
    if (!students.length || !state.courses.length) {
      SAMS.toast("Ensure at least one student and one course exist.", "error");
      return;
    }
    SAMS.openModal({
      title: "Enroll Student",
      submitLabel: "Enroll",
      bodyHtml: `
        <div class="form-error modal-error hidden"></div>
        <div class="form-group">
          <label for="m-enroll-course">Course</label>
          <select id="m-enroll-course" class="select">
            ${state.courses.map((c) => `<option value="${c.id}">${SAMS.escapeHtml(c.code)} — ${SAMS.escapeHtml(c.title)}</option>`).join("")}
          </select>
        </div>
        <div class="form-group">
          <label for="m-enroll-student">Student</label>
          <select id="m-enroll-student" class="select">
            ${students.map((s) => `<option value="${s.id}">${SAMS.escapeHtml(s.full_name)} (${SAMS.escapeHtml(s.email)})</option>`).join("")}
          </select>
        </div>
      `,
      onSubmit: async (bodyEl) => {
        await SAMS.api("/api/admin/enrollments", {
          method: "POST",
          body: {
            course_id: Number(bodyEl.querySelector("#m-enroll-course").value),
            student_id: Number(bodyEl.querySelector("#m-enroll-student").value),
          },
        });
        SAMS.toast("Student enrolled successfully.");
        await loadCoursesAndEnrollments();
      },
    });
  }

  document.getElementById("add-course-btn").addEventListener("click", () => openCourseModal(null));
  document.getElementById("add-enrollment-btn").addEventListener("click", openEnrollmentModal);
  document.getElementById("enroll-course-filter").addEventListener("change", loadEnrollments);

  // --- Attendance ---
  async function loadAttendanceTab() {
    try {
      await ensureBaseLists();
      const courseSel = document.getElementById("att-course-filter");
      const studentSel = document.getElementById("att-student-filter");
      const prevCourse = courseSel.value;
      const prevStudent = studentSel.value;

      courseSel.innerHTML = `<option value="">All Courses</option>` +
        state.courses.map((c) => `<option value="${c.id}">${SAMS.escapeHtml(c.code)} — ${SAMS.escapeHtml(c.title)}</option>`).join("");
      studentSel.innerHTML = `<option value="">All Students</option>` +
        state.users.filter((u) => u.role === "student").map((s) => `<option value="${s.id}">${SAMS.escapeHtml(s.full_name)}</option>`).join("");

      courseSel.value = prevCourse;
      studentSel.value = prevStudent;
      await loadAttendanceRecords();
    } catch (err) {
      SAMS.toast(err.message, "error");
    }
  }

  async function loadAttendanceRecords() {
    try {
      const courseId = document.getElementById("att-course-filter").value;
      const studentId = document.getElementById("att-student-filter").value;
      const dateVal = document.getElementById("att-date-filter").value;

      const params = new URLSearchParams();
      if (courseId) params.set("course_id", courseId);
      if (studentId) params.set("student_id", studentId);
      if (dateVal) params.set("date", dateVal);

      const records = await SAMS.api(`/api/admin/attendance${params.toString() ? `?${params.toString()}` : ""}`);
      const tbody = document.getElementById("attendance-table-body");
      if (!records.length) {
        tbody.innerHTML = `<tr><td colspan="7" class="empty-state">No attendance records match the current filters.</td></tr>`;
        return;
      }

      tbody.innerHTML = records.map((r) => `
        <tr>
          <td><strong>${SAMS.escapeHtml(r.date)}</strong></td>
          <td>${SAMS.escapeHtml(r.course_code)}</td>
          <td>${SAMS.escapeHtml(r.student_name)}</td>
          <td>${SAMS.statusPill(r.status)}</td>
          <td class="text-muted">${SAMS.escapeHtml(r.marked_by_name)}</td>
          <td>${r.latest_review_status ? SAMS.statusPill(r.latest_review_status) : `<span class="text-muted">&mdash;</span>`}</td>
          <td>
            <button type="button" class="btn btn-secondary btn-sm" data-edit-att="${r.id}">Edit</button>
          </td>
        </tr>
      `).join("");

      tbody.querySelectorAll("[data-edit-att]").forEach((btn) => {
        btn.addEventListener("click", () => {
          const rec = records.find((x) => x.id === Number(btn.dataset.editAtt));
          if (!rec) return;
          SAMS.openModal({
            title: "Edit Attendance Record",
            submitLabel: "Update Status",
            bodyHtml: `
              <div class="form-error modal-error hidden"></div>
              <p style="margin-top:0;">
                <strong>${SAMS.escapeHtml(rec.student_name)}</strong> &mdash;
                ${SAMS.escapeHtml(rec.course_code)} on <strong>${SAMS.escapeHtml(rec.date)}</strong>
              </p>
              <div class="form-group">
                <label for="m-att-status">Attendance Status</label>
                <select id="m-att-status" class="select">
                  ${["present", "absent", "late", "excused"].map((st) => `<option value="${st}" ${rec.status === st ? "selected" : ""}>${st.charAt(0).toUpperCase() + st.slice(1)}</option>`).join("")}
                </select>
              </div>
            `,
            onSubmit: async (bodyEl) => {
              const status = bodyEl.querySelector("#m-att-status").value;
              await SAMS.api(`/api/admin/attendance/${rec.id}`, {
                method: "PUT",
                body: { status },
              });
              SAMS.toast("Attendance record updated.");
              await loadAttendanceRecords();
            },
          });
        });
      });
    } catch (err) {
      SAMS.toast(err.message, "error");
    }
  }

  document.getElementById("att-course-filter").addEventListener("change", loadAttendanceRecords);
  document.getElementById("att-student-filter").addEventListener("change", loadAttendanceRecords);
  document.getElementById("att-date-filter").addEventListener("change", loadAttendanceRecords);
  document.getElementById("att-clear-btn").addEventListener("click", () => {
    document.getElementById("att-course-filter").value = "";
    document.getElementById("att-student-filter").value = "";
    document.getElementById("att-date-filter").value = "";
    loadAttendanceRecords();
  });

  // --- Review Requests ---
  async function loadReviews() {
    try {
      const url = state.reviewFilter
        ? `/api/admin/reviews?status=${encodeURIComponent(state.reviewFilter)}`
        : "/api/admin/reviews";
      const [reviews, stats] = await Promise.all([
        SAMS.api(url),
        SAMS.api("/api/admin/stats"),
      ]);
      updatePendingBadge(stats.pending_review_requests);

      const list = document.getElementById("admin-reviews-list");
      if (!reviews.length) {
        list.innerHTML = `<div class="empty-state">No review requests found for this filter.</div>`;
        return;
      }

      list.innerHTML = reviews.map((r) => `
        <article class="review-item review-${SAMS.escapeHtml(r.status)}">
          <div class="review-head">
            <div>
              <strong>${SAMS.escapeHtml(r.student_name)}</strong>
              <span class="text-muted">(${SAMS.escapeHtml(r.student_email)})</span>
              <div class="review-meta">
                <span class="course-code">${SAMS.escapeHtml(r.course_code)}</span>
                <span>${SAMS.escapeHtml(r.course_title)}</span>
                <span>&middot; Date: <strong>${SAMS.escapeHtml(r.attendance_date)}</strong></span>
                <span>&middot; Current status: ${SAMS.statusPill(r.current_attendance_status)}</span>
              </div>
            </div>
            <div>${SAMS.statusPill(r.status)}</div>
          </div>
          <div class="review-body">
            <div class="form-hint" style="margin-bottom:0.2rem;">Student message &middot; ${SAMS.escapeHtml(SAMS.formatDateTime(r.created_at))}</div>
            ${SAMS.escapeHtml(r.message)}
          </div>
          ${r.admin_response ? `
            <div class="review-response">
              <strong>Admin response${r.reviewed_by_name ? ` (${SAMS.escapeHtml(r.reviewed_by_name)})` : ""}:</strong>
              ${SAMS.escapeHtml(r.admin_response)}
              ${r.resolved_at ? `<span class="form-hint"> &middot; ${SAMS.escapeHtml(SAMS.formatDateTime(r.resolved_at))}</span>` : ""}
            </div>
          ` : ""}
          ${r.status === "pending" ? `
            <div class="review-actions">
              <button type="button" class="btn btn-primary btn-sm" data-triage-review="${r.id}">AI Triage</button>
              <button type="button" class="btn btn-success btn-sm" data-approve-review="${r.id}">Approve &amp; Update Attendance</button>
              <button type="button" class="btn btn-outline-danger btn-sm" data-reject-review="${r.id}">Reject</button>
            </div>
            <div id="triage-slot-${r.id}"></div>
          ` : ""}
        </article>
      `).join("");

      function openApproveModal(rev, prefill = null) {
        const defaultStatus = prefill ? prefill.recommended_status : "present";
        const defaultResp = prefill ? prefill.draft_response : "";
        SAMS.openModal({
          title: "Approve Review Request",
          submitLabel: "Approve & Update Record",
          submitClass: "btn-success",
          bodyHtml: `
            <div class="form-error modal-error hidden"></div>
            <p style="margin-top:0;">
              Approve request from <strong>${SAMS.escapeHtml(rev.student_name)}</strong> for
              <strong>${SAMS.escapeHtml(rev.course_code)}</strong> on <strong>${SAMS.escapeHtml(rev.attendance_date)}</strong>.
            </p>
            <div class="form-group">
              <label for="m-approve-status">Corrected Attendance Status</label>
              <select id="m-approve-status" class="select">
                ${["present", "excused", "late", "absent"].map((st) => `<option value="${st}" ${defaultStatus === st ? "selected" : ""}>${st.charAt(0).toUpperCase() + st.slice(1)}</option>`).join("")}
              </select>
            </div>
            <div class="form-group">
              <label for="m-approve-response">Admin Response Note</label>
              <textarea id="m-approve-response" class="textarea" placeholder="Explain the update shown to the student...">${SAMS.escapeHtml(defaultResp)}</textarea>
            </div>
          `,
          onSubmit: async (bodyEl) => {
            const corrected_status = bodyEl.querySelector("#m-approve-status").value;
            const admin_response = bodyEl.querySelector("#m-approve-response").value.trim();
            if (admin_response.length < 2) {
              throw new Error("Please enter a short admin response note.");
            }
            await SAMS.api(`/api/admin/reviews/${rev.id}/approve`, {
              method: "POST",
              body: { corrected_status, admin_response },
            });
            SAMS.toast("Review approved and attendance record updated.");
            await loadReviews();
          },
        });
      }

      function openRejectModal(rev, prefill = null) {
        const defaultResp = prefill ? prefill.draft_response : "";
        SAMS.openModal({
          title: "Reject Review Request",
          submitLabel: "Reject Request",
          submitClass: "btn-danger",
          bodyHtml: `
            <div class="form-error modal-error hidden"></div>
            <p style="margin-top:0;">
              Reject request from <strong>${SAMS.escapeHtml(rev.student_name)}</strong> for
              <strong>${SAMS.escapeHtml(rev.course_code)}</strong> on <strong>${SAMS.escapeHtml(rev.attendance_date)}</strong>.
              The attendance record will remain ${SAMS.statusPill(rev.current_attendance_status)}.
            </p>
            <div class="form-group">
              <label for="m-reject-response">Admin Response Note</label>
              <textarea id="m-reject-response" class="textarea" placeholder="Explain why the request was rejected...">${SAMS.escapeHtml(defaultResp)}</textarea>
            </div>
          `,
          onSubmit: async (bodyEl) => {
            const admin_response = bodyEl.querySelector("#m-reject-response").value.trim();
            if (admin_response.length < 2) {
              throw new Error("Please enter a short admin response note.");
            }
            await SAMS.api(`/api/admin/reviews/${rev.id}/reject`, {
              method: "POST",
              body: { admin_response },
            });
            SAMS.toast("Review request rejected.");
            await loadReviews();
          },
        });
      }

      list.querySelectorAll("[data-triage-review]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          const revId = Number(btn.dataset.triageReview);
          const rev = reviews.find((x) => x.id === revId);
          const slot = document.getElementById(`triage-slot-${revId}`);
          if (!rev || !slot) return;

          btn.disabled = true;
          const originalLabel = btn.textContent;
          btn.textContent = "Analyzing...";
          try {
            const triage = await SAMS.api(`/api/agent/triage/review/${revId}`, { method: "POST" });
            const pct = Math.round(Number(triage.confidence || 0) * 100);
            const decisionPill = triage.recommended_decision === "approve"
              ? `<span class="pill pill-approved">Recommend: Approve (${SAMS.escapeHtml(triage.recommended_status)})</span>`
              : `<span class="pill pill-rejected">Recommend: Reject</span>`;

            slot.innerHTML = `
              <div class="triage-box">
                <div class="triage-head">
                  <span class="triage-title">AI Triage Suggestion &middot; ${SAMS.escapeHtml(triage.provider_label || triage.provider)}</span>
                  <div class="toolbar" style="gap:0.35rem;">
                    ${decisionPill}
                    <span class="pill pill-neutral">${pct}% confidence</span>
                  </div>
                </div>
                <p class="triage-reasoning"><strong>Reasoning:</strong> ${SAMS.escapeHtml(triage.reasoning)}</p>
                <div class="triage-draft"><strong>Draft Reply:</strong> ${SAMS.escapeHtml(triage.draft_response)}</div>
                <div class="row-actions">
                  <button type="button" class="btn btn-primary btn-sm" data-apply-triage="${revId}">Apply to Form</button>
                  <button type="button" class="btn btn-secondary btn-sm" data-dismiss-triage="${revId}">Dismiss</button>
                </div>
              </div>
            `;
            slot.querySelector(`[data-apply-triage="${revId}"]`).addEventListener("click", () => {
              if (triage.recommended_decision === "approve") {
                openApproveModal(rev, triage);
              } else {
                openRejectModal(rev, triage);
              }
            });
            slot.querySelector(`[data-dismiss-triage="${revId}"]`).addEventListener("click", () => {
              slot.innerHTML = "";
            });
          } catch (err) {
            SAMS.toast(err.message || "AI triage failed.", "error");
          } finally {
            btn.disabled = false;
            btn.textContent = originalLabel;
          }
        });
      });

      list.querySelectorAll("[data-approve-review]").forEach((btn) => {
        btn.addEventListener("click", () => {
          const rev = reviews.find((x) => x.id === Number(btn.dataset.approveReview));
          if (rev) openApproveModal(rev);
        });
      });

      list.querySelectorAll("[data-reject-review]").forEach((btn) => {
        btn.addEventListener("click", () => {
          const rev = reviews.find((x) => x.id === Number(btn.dataset.rejectReview));
          if (rev) openRejectModal(rev);
        });
      });
    } catch (err) {
      SAMS.toast(err.message, "error");
    }
  }

  document.querySelectorAll("#review-status-filters .chip").forEach((chip) => {
    chip.addEventListener("click", () => {
      document.querySelectorAll("#review-status-filters .chip").forEach((c) => c.classList.remove("active"));
      chip.classList.add("active");
      state.reviewFilter = chip.dataset.status || "";
      loadReviews();
    });
  });

  // Refresh visible dashboard data after confirmed AI Assistant writes
  document.addEventListener("sams:data-updated", () => {
    if (state.activeTab === "overview") loadOverview();
    if (state.activeTab === "attendance") loadAttendanceRecords();
    if (state.activeTab === "reviews") loadReviews();
  });

  // Initial load
  loadOverview();
});
