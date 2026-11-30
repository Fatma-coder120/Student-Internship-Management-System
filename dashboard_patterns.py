from abc import ABC, abstractmethod
from internship_models import Student, Employer, Coordinator
from notification_patterns import NotificationAdapter


def _esc(value):
    from html import escape
    return escape(str(value if value is not None else ""), quote=True)


def _badge(value):
    key = str(value).lower()
    style = key if key in ("open", "closed", "submitted", "accepted", "declined") else "neutral"
    return f'<span class="status status-{style}">{_esc(str(value).title())}</span>'


def _metrics(values):
    return '<div class="metrics">' + ''.join(f'<div class="metric"><span>{_esc(label)}</span><strong>{_esc(value)}</strong></div>' for label, value in values) + '</div>'


class Dashboard(ABC):
    @abstractmethod
    def render(self, user, query):
        """Render a role-specific dashboard through one common interface."""


class StudentDashboard(Dashboard):
    def render(self, user, query):
        student = Student(user["id"], user["name"], user.get("email", ""), query)
        items = student.trackStatus()
        adapter = NotificationAdapter()
        rows = "".join(
            f'<tr><td>{_esc(a["title"])}</td><td>{_badge(a["status"])}</td>'
            f'<td>{_esc(a["applied_at"])}</td><td>{_esc(adapter.sendStatusUpdate(a["title"],a["status"]))}</td></tr>'
            for a in items
        )
        if not rows:
            return "Student dashboard", '<div class="card"><h2>No applications yet</h2><p>Explore available opportunities to get started.</p><a class="action" href="/internships">Browse internships</a></div>'
        return "Student dashboard", _metrics([("Applications", len(items)), ("Submitted", sum(a["status"] == "submitted" for a in items)), ("Accepted", sum(a["status"] == "accepted" for a in items)), ("Declined", sum(a["status"] == "declined" for a in items))]) + (
            '<h2>Your applications and status notifications</h2>'
            '<table><thead><tr><th>Internship</th><th>Status</th><th>Applied</th><th>Notification</th></tr>'
            '</thead><tbody>' + rows + '</tbody></table>'
        )


class EmployerDashboard(Dashboard):
    def render(self, user, query):
        employer = Employer(user["id"], user["name"], user.get("email", ""), query)
        jobs = employer.myPostings()
        rows = "".join(
            f'<li class="card posting"><h3>{_esc(j["title"])}</h3>{_badge(j["status"])}<div class="posting-actions">'
            f'<a href="/applicants?internship_id={j["id"]}" class="action">View applicants</a> '
            f'<a href="/internships/{j["id"]}/edit">Edit posting</a></div></li>' for j in jobs
        )
        return "Employer dashboard", (
            '<p><a class="action" href="/internships/new">Post a new internship</a></p>'
            '<h2>Your postings</h2><ul class="posting-list">' + (rows or '<li>No postings yet.</li>') + '</ul>'
        )


class CoordinatorDashboard(Dashboard):
    def render(self, user, query):
        coordinator = Coordinator(user["id"], user["name"], user.get("email", ""), query)
        counts = coordinator.monitorParticipation()
        values = _metrics([(label.title(), value) for label,value in counts.items()])
        return "Coordinator dashboard", (
            '<h2>Internship participation</h2>' + values +
            '<p><a class="action" href="/coordinator/activities">View internship activities</a></p>'
        )


class DashboardFactory:
    """Simple Factory matching the Phase 2 diagram: createDashboard(role)."""
    _TYPES = {
        "student": StudentDashboard,
        "employer": EmployerDashboard,
        "coordinator": CoordinatorDashboard,
    }

    @classmethod
    def createDashboard(cls, role):
        concrete_class = cls._TYPES.get(role)
        if concrete_class is None:
            raise ValueError("Unsupported SIMS dashboard role")
        return concrete_class()
