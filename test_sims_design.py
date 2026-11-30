
import contextlib
import http.cookiejar
import html
import re
import sqlite3
import threading
import urllib.error
import urllib.parse
import urllib.request
from http.server import ThreadingHTTPServer

import sims_server as app
from dashboard_patterns import (
    DashboardFactory,
    Dashboard,
    StudentDashboard,
    EmployerDashboard,
    CoordinatorDashboard
)
from notification_patterns import (
    NotificationAdapter,
    NotificationInterface
)


def plain_text(page):
    text = re.sub(r"<[^>]+>", " ", page)
    text = html.unescape(text)
    return " ".join(text.split())


def check_core_design_patterns():
    assert isinstance(
        DashboardFactory.createDashboard('student'),
        StudentDashboard
    )

    assert isinstance(
        DashboardFactory.createDashboard('employer'),
        EmployerDashboard
    )

    assert isinstance(
        DashboardFactory.createDashboard('coordinator'),
        CoordinatorDashboard
    )

    assert all(
        isinstance(DashboardFactory.createDashboard(r), Dashboard)
        for r in ('student', 'employer', 'coordinator')
    )

    assert isinstance(
        NotificationAdapter(),
        NotificationInterface
    )

    assert 'accepted' in NotificationAdapter().sendStatusUpdate(
        'Internship A', 'accepted'
    )

    try:
        DashboardFactory.createDashboard('administrator')
        raise AssertionError('Unrecognized actor should be rejected')
    except ValueError:
        pass


def run():
    check_core_design_patterns()

    conn = sqlite3.connect(':memory:', check_same_thread=False)
    conn.row_factory = sqlite3.Row
    lock = threading.Lock()

    conn.executescript('''
        CREATE TABLE students(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT,
            email TEXT,
            password_hash TEXT
        );

        CREATE TABLE employers(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            company_name TEXT,
            email TEXT,
            password_hash TEXT
        );

        CREATE TABLE coordinators(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT,
            email TEXT,
            password_hash TEXT
        );

        CREATE TABLE internships(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            employer_id INT,
            title TEXT,
            description TEXT,
            status TEXT DEFAULT 'open',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE applications(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            internship_id INT,
            student_id INT,
            status TEXT DEFAULT 'submitted',
            applied_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
    ''')

    def test_query(sql, params=(), many=False, write=False):
        with lock:
            cursor = conn.execute(sql.replace('%s', '?'), params)

            if write:
                conn.commit()
                return cursor.lastrowid

            return cursor.fetchall() if many else cursor.fetchone()

    original_query = app.query
    app.query = test_query
    app.SESSIONS.clear()

    server = ThreadingHTTPServer(
        ('127.0.0.1', 0),
        app.SIMSHandler
    )

    t = threading.Thread(
        target=server.serve_forever,
        daemon=True
    )

    t.start()

    url = f'http://127.0.0.1:{server.server_port}'

    def client():
        return urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(
                http.cookiejar.CookieJar()
            )
        )

    def get(opener, path):
        try:
            with opener.open(url + path) as response:
                return response.status, response.read().decode('utf8')

        except urllib.error.HTTPError as exc:
            return exc.code, exc.read().decode('utf8')

    def post(opener, endpoint, form_endpoint, values):
        _, form_page = get(opener, form_endpoint)

        token = re.search(
            r'name="csrf" value="([^"]+)"',
            form_page
        )

        assert token is not None, (
            f'No CSRF found for {form_endpoint}'
        )

        fields = {
            **values,
            'csrf': token.group(1)
        }

        request = urllib.request.Request(
            url + endpoint,
            data=urllib.parse.urlencode(fields).encode('utf8'),
            method='POST'
        )

        try:
            with opener.open(request) as response:
                return response.status, response.read().decode('utf8')

        except urllib.error.HTTPError as exc:
            return exc.code, exc.read().decode('utf8')

    def logout(opener):
        status, _ = post(
            opener, '/logout', '/dashboard', {}
        )
        assert status == 200

    def register_login(opener, name, email, role):
        status, _ = post(
            opener,
            '/register',
            '/register',
            {
                'name': name,
                'email': email,
                'password': 'StrongPassword123',
                'role': role
            }
        )

        assert status == 200

        status, page = post(
            opener,
            '/login',
            '/login',
            {
                'email': email,
                'password': 'StrongPassword123'
            }
        )

        assert status == 200
        assert f'{role.title()} dashboard' in page

    employer = client()
    student = client()
    another_employer = client()
    coordinator = client()

    try:
        # UC01, UC02, UC06:
        # Registration, login and internship publication.

        register_login(
            employer,
            'Acme Limited',
            'acme@demo.test',
            'employer'
        )

        assert post(
            employer,
            '/internships/new',
            '/internships/new',
            {
                'title': 'Junior Software Internship',
                'description': 'Build a class project'
            }
        )[0] == 200

        assert 'Junior Software Internship' in get(
            employer, '/dashboard'
        )[1]

        print('PASS: Employer registration, login and posting')

        # UC07: Edit internship.

        edit_path = '/internships/1/edit'

        assert 'Junior Software Internship' in get(
            employer, edit_path
        )[1]

        status, page = post(
            employer,
            edit_path,
            edit_path,
            {
                'title': 'Software Developer Internship',
                'description': 'Build applications',
                'status': 'open'
            }
        )

        assert status == 200
        assert 'Software Developer Internship' in page

        print('PASS: Internship editing')

        # UC03, UC04, UC05:
        # Browse, apply and track status.

        register_login(
            student,
            'Example Student',
            'student@demo.test',
            'student'
        )

        assert 'Software Developer Internship' in get(
            student, '/internships'
        )[1]

        assert post(
            student,
            '/apply/1',
            '/internships/1',
            {}
        )[0] == 200

        page = get(student, '/dashboard')[1]
        text = plain_text(page).lower()

        assert 'software developer internship' in text
        assert 'submitted' in text
        assert 'awaiting review' in text

        assert post(
            student,
            '/apply/1',
            '/internships/1',
            {}
        )[0] == 409

        print('PASS: Student browsing, application and tracking')
        print('PASS: Duplicate application prevention')

        # Permission and ownership checks.

        assert get(student, edit_path)[0] == 403

        assert get(
            student,
            '/applicants?internship_id=1'
        )[0] == 403

        register_login(
            another_employer,
            'Other Employer',
            'other@demo.test',
            'employer'
        )

        assert get(another_employer, edit_path)[0] == 403

        assert get(
            another_employer,
            '/applicants?internship_id=1'
        )[0] == 403

        print('PASS: Role permissions and ownership checks')

        # UC08: Employer reviews applicants.

        applicants_url = '/applicants?internship_id=1'

        assert 'Example Student' in get(
            employer, applicants_url
        )[1]

        assert post(
            another_employer,
            '/applications/decision',
            '/dashboard',
            {
                'application_id': '1',
                'decision': 'accepted'
            }
        )[0] == 403

        assert post(
            employer,
            '/applications/decision',
            applicants_url,
            {
                'application_id': '1',
                'decision': 'accepted'
            }
        )[0] == 200

        page = get(student, '/dashboard')[1]
        text = plain_text(page).lower()

        assert 'accepted' in text
        assert (
            'application for software developer internship: accepted'
            in text
        )

        print('PASS: Employer application decision')
        print('PASS: Student status notification')

        # UC09, UC10:
        # Updated coordinator dashboard and activities.

        register_login(
            coordinator,
            'Internship Coordinator',
            'coordinator@demo.test',
            'coordinator'
        )

        status, dashboard = get(coordinator, '/dashboard')

        assert status == 200

        # Supports both the original text layout
        # and the redesigned dashboard cards.

        plain = plain_text(dashboard)

        expected_counts = {
            'Students': 1,
            'Employers': 2,
            'Internships': 1,
            'Applications': 1
        }

        for label, expected in expected_counts.items():
            pattern = (
                rf"\b{re.escape(label)}\s*:?\s*{expected}\b"
            )

            assert re.search(
                pattern, plain, re.IGNORECASE
            ), f'Incorrect dashboard count: {label} = {expected}'

        print('PASS: Coordinator dashboard statistics')

        status, activities = get(
            coordinator,
            '/coordinator/activities'
        )

        assert status == 200

        activity_text = plain_text(activities).lower()

        assert 'example student' in activity_text
        assert 'accepted' in activity_text

        assert get(
            student,
            '/coordinator/activities'
        )[0] == 403

        print('PASS: Coordinator activity monitoring')

        # Database verification.

        saved = conn.execute(
            'SELECT status FROM applications WHERE id=1'
        ).fetchone()['status']

        assert saved == 'accepted'

        assert conn.execute(
            'SELECT COUNT(*) AS n FROM internships'
        ).fetchone()['n'] == 1

        assert conn.execute(
            'SELECT COUNT(*) AS n FROM applications'
        ).fetchone()['n'] == 1

        print('PASS: Database integrity checks')

        print('\n' + '=' * 60)
        print('ALL SIMS DESIGN AND WORKFLOW TESTS PASSED')
        print('=' * 60)
        print('PASS: 10 documented core SIMS use cases (UC01-UC10)')
        print('PASS: Dashboard Factory')
        print('PASS: Dashboard Polymorphism')
        print('PASS: Notification Adapter')
        print('PASS: Ownership and permission checks')
        print('PASS: Employer application decisions')
        print('PASS: Redesigned coordinator dashboard')
        print('=' * 60)

    finally:
        server.shutdown()
        server.server_close()
        conn.close()
        app.query = original_query
        app.SESSIONS.clear()


if __name__ == '__main__':
    run()
