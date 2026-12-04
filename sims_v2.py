"""Prototype Version 2 entry point. Extends SIMS without overwriting its core files."""
import hmac
import secrets
from urllib.parse import urlparse
from http.server import ThreadingHTTPServer
import sims_server as core
from dashboard_patterns import Dashboard, DashboardFactory
from internship_models import Student, Employer, Coordinator
from placement_models import Supervisor, V2AccountFactory, PlacementService, placement_notifications

escape = core.escape
csrf_field = core.csrf_field
ACTORS = {'student': Student, 'employer': Employer, 'coordinator': Coordinator, 'supervisor': Supervisor}


def form(session, action, fields, button):
    return f'<form method="post" action="{action}">'+csrf_field(session)+fields+f'<button>{escape(button)}</button></form>'


def hidden(name, value):
    return f'<input type="hidden" name="{name}" value="{escape(value)}">'


def field(name,label,value='',max_length=120,required=True):
    return f'<label>{escape(label)}<input name="{name}" value="{escape(value)}" maxlength="{max_length}" {"required" if required else ""}></label>'


def textarea(name,label,value='',required=True,max_length=10000):
    return f'<label>{escape(label)}<textarea name="{name}" rows="4" maxlength="{max_length}" {"required" if required else ""}>{escape(value)}</textarea></label>'


def table(headers,rows):
    if not rows: return '<p class="muted">No records yet.</p>'
    return '<table><thead><tr>'+''.join(f'<th>{escape(h)}</th>' for h in headers)+'</tr></thead><tbody>'+''.join('<tr>'+''.join(f'<td>{escape(v)}</td>' for v in row)+'</tr>' for row in rows)+'</tbody></table>'


class SupervisorDashboard(Dashboard):
    def render(self,user,query):
        items=PlacementService(query).placements('supervisor',user['id'])
        return 'Supervisor dashboard',f'<div class="card"><h2>Assigned placements</h2><p>{len(items)} assigned placement(s).</p><a class="action" href="/v2/placements">View assigned students and evaluations</a></div>'


class V2DashboardFactory(DashboardFactory):
    @classmethod
    def createDashboard(cls,role):
        return SupervisorDashboard() if role=='supervisor' else super().createDashboard(role)


class V2Handler(core.SIMSHandler):
    def _error(self, exc):
        if isinstance(exc, PermissionError): return self._send('Access denied',f'<p>{escape(exc)}</p><p><a href="/dashboard">Back to dashboard</a></p>',403)
        if isinstance(exc, ValueError): return self._send('Invalid request',f'<p>{escape(exc)}</p><p><a href="/dashboard">Back to dashboard</a></p>',400)
        self.log_error('SIMS V2 error: %s',exc)
        return self._send('Application error','<p>Check MySQL and import prototype_v2.sql. See PROTOTYPE_V2_README.md.</p>',500)

    def do_GET(self):
        path=urlparse(self.path).path
        if path not in ('/register','/dashboard') and not path.startswith('/v2/'):
            return super().do_GET()
        session=self._session(); service=PlacementService(core.query)
        try:
            if path=='/register':
                options=''.join(f'<option value="{r}">{r.title()}</option>' for r in ACTORS)
                fields=core.form_field('name','Full name / company name')+core.form_field('email','Email','email')+core.form_field('password','Password','password',extra='minlength="8"')+f'<label>Role<select name="role">{options}</select></label>'
                return self._send('Register', '<p>Choose your role for this classroom prototype.</p>'+form(session,path,fields,'Create account'))
            if path=='/dashboard':
                user=self._require()
                if not user: return
                title,body=V2DashboardFactory.createDashboard(user['role']).render(user,core.query)
                if user['role']=='student':
                    notices=[n for p in service.placements('student',user['id']) for n in placement_notifications(p)]
                    body+='<div class="card"><h2>Placement and profile</h2><p><a class="action" href="/v2/profile">My profile</a> <a class="action" href="/v2/placements">My placements</a></p><h3>Placement notifications</h3>'+(''.join(f'<p>{escape(n)}</p>' for n in notices) or '<p>No approved placements yet.</p>')+'</div>'
                elif user['role']=='coordinator':
                    body+='<div class="card"><h2>Placement management</h2><p><a class="action" href="/v2/placements">Approve placements / assign supervisors</a> <a class="action" href="/v2/reports">Administrative reports</a></p></div>'
                return self._send(title,body)
            if path=='/v2/profile':
                user=self._require('student')
                if not user: return
                p=service.profile(user['id'])
                fields=field('programme','Programme / course',p['programme'])+field('phone','Phone (optional)',p['phone'],40,False)+textarea('skills','Skills / interests',p['skills'],False,4000)
                return self._send('My profile',f'<p>{escape(p["name"])} · {escape(p["email"])}</p>'+form(session,path,fields,'Save profile')+'<p><a href="/dashboard">Back to dashboard</a></p>')
            if path=='/v2/placements':
                user=self._require('student','coordinator','supervisor')
                if not user: return
                role=user['role']; items=service.placements(role,user['id']); body='<p><a href="/dashboard">Back to dashboard</a></p>'
                if role=='coordinator':
                    body+='<h2>Accepted applications awaiting placement approval</h2>'
                    candidates=service.accepted_applications()
                    if not candidates: body+='<p>No accepted applications awaiting approval.</p>'
                    for a in candidates:
                        body+=f'<div class="card"><h3>{escape(a["student_name"])} — {escape(a["title"])}</h3>'+form(session,'/v2/approve',hidden('application_id',a['id']),'Approve placement')+'</div>'
                body+='<h2>Approved placements</h2>'
                if not items: body+='<p>No approved placements yet.</p>'
                for p in items:
                    pid=p['id']; reports=service.reports(pid,role,user['id'])
                    body+=f'<div class="card"><h3>{escape(p["title"])}</h3><p>Student: {escape(p["student_name"])}<br>Placement: Approved<br>Supervisor: {escape(p["supervisor_name"] or "Not assigned")}<br>Approved: {escape(p["approved_at"])}</p>'
                    if role=='coordinator' and p['rating'] is None:
                        supervisors=service.supervisors()
                        if supervisors:
                            options=''.join(f'<option value="{v["id"]}" {"selected" if v["id"]==p["supervisor_id"] else ""}>{escape(v["name"])} ({escape(v["email"])})</option>' for v in supervisors)
                            body+=form(session,'/v2/assign',hidden('placement_id',pid)+f'<label>Supervisor<select name="supervisor_id" required>{options}</select></label>','Assign supervisor')
                        else: body+='<p>Register a supervisor account before assigning.</p>'
                    body+='<h3>Progress reports</h3>'+table(('Submitted','Report'),[(r['submitted_at'],r['report_text']) for r in reports])
                    if role=='student': body+=form(session,'/v2/progress',hidden('placement_id',pid)+textarea('report_text','Progress report'),'Submit progress report')
                    body+='<h3>Evaluation</h3>'
                    if p['rating'] is not None: body+=f'<p>Rating: {escape(p["rating"])}/5</p><p class="description">{escape(p["feedback"])}</p><p>Evaluated: {escape(p["evaluated_at"])}</p>'
                    elif role=='supervisor': body+=form(session,'/v2/evaluate',hidden('placement_id',pid)+'<label>Rating<select name="rating">'+''.join(f'<option value="{i}">{i}/5</option>' for i in range(1,6))+'</select></label>'+textarea('feedback','Evaluation feedback'),'Submit evaluation')
                    else: body+='<p>Not evaluated yet.</p>'
                    body+='</div>'
                return self._send('Placement management' if role=='coordinator' else ('My placements' if role=='student' else 'Assigned students'),body)
            if path=='/v2/reports':
                user=self._require('coordinator')
                if not user: return
                totals=service.totals(); items=service.placements('coordinator',user['id'])
                body='<p><a href="/dashboard">Back to dashboard</a></p><div class="metrics">'+''.join(f'<div class="metric"><span>{escape(k)}</span><strong>{escape(v)}</strong></div>' for k,v in totals.items())+'</div>'
                body+='<h2>Placement summary</h2>'+table(('Student','Internship','Supervisor','Progress reports','Evaluation'),[(p['student_name'],p['title'],p['supervisor_name'] or 'Not assigned',len(service.reports(p['id'],'coordinator',user['id'])),str(p['rating'])+'/5' if p['rating'] is not None else 'Pending') for p in items])
                body+='<p><a class="action" href="/v2/placements">View detailed records</a></p>'
                return self._send('Administrative reports',body)
            return self._send('Not found','<p>Page not found.</p>',404)
        except Exception as exc: return self._error(exc)

    def do_POST(self):
        path=urlparse(self.path).path
        if path not in ('/register','/login','/applications/decision') and not path.startswith('/v2/'):
            return super().do_POST()
        session=self._session(); service=PlacementService(core.query)
        try:
            data=self._get_form()
            if not hmac.compare_digest(data.get('csrf',''),session['csrf']): return self._send('Invalid request','<p>Refresh the form and try again.</p>',403)
            if path=='/register':
                name,email,password,role=data.get('name',''),data.get('email','').lower(),data.get('password',''),data.get('role','')
                if not name or len(name)>100 or '@' not in email or len(email)>160 or len(password)<8 or role not in ACTORS: raise ValueError('Enter a name, valid email, password of at least 8 characters and role.')
                factory=V2AccountFactory(core.query)
                if any(a.find_by_email(email) for a in factory.all_adapters()): return self._send('Register','<p>Email is already registered.</p>',409)
                ACTORS[role].register(factory,name,email,core.pw_hash(password)); return self._redirect('/login')
            if path=='/login':
                factory=V2AccountFactory(core.query); user=None
                for actor in ACTORS.values():
                    user=actor.login(factory,data.get('email','').lower())
                    if user: break
                if not user or not core.pw_verify(data.get('password',''),user['password_hash']): return self._send('Log in','<p>Invalid email or password.</p><a href="/login">Try again</a>',401)
                # Rotate the session identifier on login.
                old_sid=self.sid; self.sid=secrets.token_urlsafe(32)
                core.SESSIONS[self.sid]={'user':{'id':user['id'],'name':user['display_name'],'email':user['email'],'role':user['role']},'csrf':secrets.token_urlsafe(24)}
                core.SESSIONS.pop(old_sid,None)
                return self._redirect('/dashboard')
            if path=='/applications/decision':
                user=self._require('employer')
                if not user: return
                aid=int(data.get('application_id','0')); decision=data.get('decision','')
                job=core.query('SELECT a.internship_id FROM applications a JOIN internships i ON i.id=a.internship_id WHERE a.id=%s AND i.employer_id=%s',(aid,user['id']))
                if not job: raise PermissionError('Only the posting employer may review this application.')
                if decision!='accepted' and core.query('SELECT id FROM placements WHERE application_id=%s',(aid,)): raise ValueError('An approved placement cannot be declined.')
                Employer(user['id'],user['name'],user.get('email',''),core.query).updateApplicationDecision(aid,decision)
                return self._redirect(f'/applicants?internship_id={job["internship_id"]}')
            if path=='/v2/profile':
                user=self._require('student')
                if not user: return
                service.update_profile(user['id'],data.get('programme',''),data.get('phone',''),data.get('skills',''))
                return self._redirect('/v2/profile')
            if path=='/v2/approve':
                user=self._require('coordinator')
                if not user: return
                service.approve_placement(int(data.get('application_id','0')),user['id'])
            elif path=='/v2/assign':
                user=self._require('coordinator')
                if not user: return
                service.assign_supervisor(int(data.get('placement_id','0')),int(data.get('supervisor_id','0')))
            elif path=='/v2/progress':
                user=self._require('student')
                if not user: return
                service.submit_report(int(data.get('placement_id','0')),user['id'],data.get('report_text',''))
            elif path=='/v2/evaluate':
                user=self._require('supervisor')
                if not user: return
                service.evaluate(int(data.get('placement_id','0')),user['id'],int(data.get('rating','0')),data.get('feedback',''))
            else: return self._send('Not found','<p>Unknown action.</p>',404)
            return self._redirect('/v2/placements')
        except Exception as exc: return self._error(exc)


if __name__=='__main__':
    print(f'SIMS Prototype Version 2: http://{core.HOST}:{core.PORT}')
    ThreadingHTTPServer((core.HOST,core.PORT),V2Handler).serve_forever()
