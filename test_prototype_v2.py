"""HTTP end-to-end test using a temporary SQLite database (no live MySQL required)."""
import http.cookiejar
import re
import sqlite3
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request
from http.server import ThreadingHTTPServer
import sims_server as core
from sims_v2 import V2Handler


class PrototypeTest(unittest.TestCase):
    def test_complete_workflow(self):
        con=sqlite3.connect(':memory:',check_same_thread=False)
        con.row_factory=sqlite3.Row
        lock=threading.Lock()
        con.executescript('''
        PRAGMA foreign_keys=ON;
        CREATE TABLE students(id INTEGER PRIMARY KEY,name TEXT,email TEXT UNIQUE,password_hash TEXT);
        CREATE TABLE employers(id INTEGER PRIMARY KEY,company_name TEXT,email TEXT UNIQUE,password_hash TEXT);
        CREATE TABLE coordinators(id INTEGER PRIMARY KEY,name TEXT,email TEXT UNIQUE,password_hash TEXT);
        CREATE TABLE supervisors(id INTEGER PRIMARY KEY,name TEXT,email TEXT UNIQUE,password_hash TEXT);
        CREATE TABLE internships(id INTEGER PRIMARY KEY,employer_id INT REFERENCES employers(id),title TEXT,description TEXT,status TEXT DEFAULT 'open',created_at TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE applications(id INTEGER PRIMARY KEY,internship_id INT REFERENCES internships(id),student_id INT REFERENCES students(id),status TEXT DEFAULT 'submitted',applied_at TEXT DEFAULT CURRENT_TIMESTAMP,UNIQUE(student_id,internship_id));
        CREATE TABLE student_profiles(student_id INTEGER PRIMARY KEY REFERENCES students(id),programme TEXT,phone TEXT,skills TEXT);
        CREATE TABLE placements(id INTEGER PRIMARY KEY,application_id INT UNIQUE REFERENCES applications(id),coordinator_id INT REFERENCES coordinators(id),supervisor_id INT REFERENCES supervisors(id),approved_at TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE progress_reports(id INTEGER PRIMARY KEY,placement_id INT REFERENCES placements(id),report_text TEXT,submitted_at TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE evaluations(id INTEGER PRIMARY KEY,placement_id INT UNIQUE REFERENCES placements(id),supervisor_id INT REFERENCES supervisors(id),rating INT,feedback TEXT,evaluated_at TEXT DEFAULT CURRENT_TIMESTAMP);
        ''')
        def fake_query(sql,params=(),many=False,write=False):
            with lock:
                cur=con.execute(sql.replace('%s','?'),params)
                if write: con.commit(); return cur.lastrowid
                return cur.fetchall() if many else cur.fetchone()
        original=core.query; core.query=fake_query; core.SESSIONS.clear()
        class QuietHandler(V2Handler):
            def log_message(self,*args): pass
            def log_error(self,*args): print('Server error:',args)
        srv=ThreadingHTTPServer(('127.0.0.1',0),QuietHandler)
        threading.Thread(target=srv.serve_forever,daemon=True).start()
        self.addCleanup(con.close); self.addCleanup(setattr,core,'query',original); self.addCleanup(srv.server_close); self.addCleanup(srv.shutdown)
        base=f'http://127.0.0.1:{srv.server_port}'
        def client(): return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        def get(c,path,status=200):
            try:
                with c.open(base+path,timeout=10) as r: self.assertEqual(r.status,status); return r.read().decode()
            except urllib.error.HTTPError as e:
                self.assertEqual(e.code,status); return e.read().decode()
        def post(c,path,data,page='/dashboard',status=200,csrf=True):
            doc=get(c,page); data=dict(data)
            if csrf: data['csrf']=re.search(r'name="csrf" value="([^"]+)"',doc).group(1)
            req=urllib.request.Request(base+path,data=urllib.parse.urlencode(data).encode())
            try:
                with c.open(req,timeout=10) as r: self.assertEqual(r.status,status); return r.read().decode()
            except urllib.error.HTTPError as e:
                self.assertEqual(e.code,status); return e.read().decode()
        def account(role,name,email):
            c=client(); pwd='StudentDemo123'
            self.assertIn('Log in',post(c,'/register',dict(name=name,email=email,password=pwd,role=role),'/register'))
            self.assertIn(role.title()+' dashboard',post(c,'/login',dict(email=email,password=pwd),'/login'))
            return c
        employer=account('employer','Demo Company','employer@example.test')
        student=account('student','Demo Student','student@example.test')
        coordinator=account('coordinator','Demo Coordinator','coordinator@example.test')
        supervisor=account('supervisor','Demo Supervisor','supervisor@example.test')
        other_student=account('student','Other Student','other@example.test')
        other_supervisor=account('supervisor','Other Supervisor','othersup@example.test')
        other_employer=account('employer','Other Company','otheremp@example.test')
        self.assertIn('Software Internship',post(employer,'/internships/new',{'title':'Software Internship','description':'Learn Python'},'/internships/new'))
        self.assertIn('Software Internship',get(student,'/internships?q=Python'))
        self.assertIn('Software Internship',get(student,'/internships/1'))
        self.assertIn('Submitted',post(student,'/apply/1',{},'/internships/1'))
        post(student,'/apply/1',{},'/internships/1',409)
        self.assertIn('Demo Student',get(employer,'/applicants?internship_id=1'))
        get(other_employer,'/applicants?internship_id=1',403)
        self.assertIn('Edit internship',get(employer,'/internships/1/edit'))
        post(employer,'/internships/1/edit',{'title':'Software Internship','description':'Learn Python and SQL','status':'open'},'/internships/1/edit')
        post(coordinator,'/v2/approve',{'application_id':1},status=400)
        post(employer,'/applications/decision',{'application_id':1,'decision':'accepted'},'/applicants?internship_id=1')
        self.assertIn('Accepted',get(student,'/dashboard'))
        self.assertIn('Demo Student',get(coordinator,'/coordinator/activities'))
        self.assertIn('Programme / course',get(student,'/v2/profile'))
        self.assertIn('Computer Science',post(student,'/v2/profile',{'programme':'Computer Science','phone':'555-0123','skills':'Python'},'/v2/profile'))
        self.assertIn('Computer Science',get(student,'/v2/profile'))
        post(student,'/v2/profile',{'programme':'Information Systems','phone':'','skills':'SQL'},'/v2/profile')
        self.assertIn('Information Systems',get(student,'/v2/profile'))
        post(other_student,'/v2/approve',{'application_id':1},status=403)
        self.assertIn('Placement: Approved',post(coordinator,'/v2/approve',{'application_id':1},'/v2/placements'))
        post(coordinator,'/v2/approve',{'application_id':1},status=400)
        self.assertIn('Placement approved',get(student,'/dashboard'))
        post(employer,'/applications/decision',{'application_id':1,'decision':'declined'},status=400)
        self.assertIn('Demo Supervisor',post(coordinator,'/v2/assign',{'placement_id':1,'supervisor_id':1},'/v2/placements'))
        self.assertIn('Supervisor assigned: Demo Supervisor',get(student,'/dashboard'))
        self.assertIn('Submitted',post(student,'/v2/progress',{'placement_id':1,'report_text':'Completed database design.'},'/v2/placements'))
        post(other_student,'/v2/progress',{'placement_id':1,'report_text':'Unauthorized'},status=403)
        self.assertNotIn('Demo Student',get(other_student,'/v2/placements'))
        self.assertIn('Completed database design.',get(supervisor,'/v2/placements'))
        self.assertNotIn('Demo Student',get(other_supervisor,'/v2/placements'))
        post(other_supervisor,'/v2/evaluate',{'placement_id':1,'rating':5,'feedback':'Unauthorized'},status=403)
        post(supervisor,'/v2/evaluate',{'placement_id':1,'rating':6,'feedback':'Invalid rating'},status=400)
        self.assertIn('Rating: 5/5',post(supervisor,'/v2/evaluate',{'placement_id':1,'rating':5,'feedback':'Excellent progress.'},'/v2/placements'))
        post(supervisor,'/v2/evaluate',{'placement_id':1,'rating':5,'feedback':'Duplicate'},status=400)
        self.assertIn('Evaluation available: 5/5',get(student,'/dashboard'))
        self.assertIn('Excellent progress.',get(student,'/v2/placements'))
        summary=get(coordinator,'/v2/reports'); self.assertIn('5/5',summary); self.assertIn('Progress reports',summary)
        get(student,'/v2/reports',403)
        post(student,'/v2/progress',{'placement_id':1,'report_text':'No CSRF'},status=403,csrf=False)
        self.assertEqual(fake_query('SELECT COUNT(*) AS total FROM placements')['total'],1)
        self.assertEqual(fake_query('SELECT COUNT(*) AS total FROM progress_reports')['total'],1)
        self.assertEqual(fake_query('SELECT COUNT(*) AS total FROM evaluations')['total'],1)
        post(employer,'/internships/1/edit',{'title':'Software Internship','description':'Learn Python','status':'closed'},'/internships/1/edit')
        self.assertNotIn('View opportunity',get(other_student,'/internships'))
        post(other_student,'/apply/1',{},status=400)
        self.assertIn('Log in',post(student,'/logout',{}))
        self.assertIn('Log in',get(student,'/v2/placements'))

if __name__=='__main__': unittest.main(verbosity=2)
