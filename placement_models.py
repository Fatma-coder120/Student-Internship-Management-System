"""Elaboration 3: small domain service for placements, profiles and evaluations.

All database calls use the same parameterized query function as the core SIMS.
The HTTP controller supplies the authenticated user ID, never a submitted user ID.
"""
from internship_models import Actor
from user_account_patterns import AccountAdapter, AccountAdapterFactory


class Supervisor(Actor):
    role = 'supervisor'


class SupervisorAccountAdapter(AccountAdapter):
    role = 'supervisor'

    def find_by_email(self, email):
        return self._normalized(self._query(
            'SELECT id,name AS display_name,email,password_hash FROM supervisors WHERE email=%s', (email,)))

    def register(self, name, email, password_hash):
        return self._query('INSERT INTO supervisors (name,email,password_hash) VALUES (%s,%s,%s)',
                           (name,email,password_hash), write=True)


class V2AccountFactory(AccountAdapterFactory):
    _ADAPTER_TYPES = {**AccountAdapterFactory._ADAPTER_TYPES, 'supervisor': SupervisorAccountAdapter}


class PlacementService:
    def __init__(self, query):
        self.query = query

    def profile(self, student_id):
        return self.query('SELECT s.name,s.email,p.programme,p.phone,p.skills FROM students s LEFT JOIN student_profiles p ON p.student_id=s.id WHERE s.id=%s', (student_id,))

    def update_profile(self, student_id, programme, phone, skills):
        if not programme or len(programme)>120 or len(phone)>40 or len(skills)>4000:
            raise ValueError('Enter a programme (up to 120 characters), phone (up to 40) and skills (up to 4000).')
        if self.query('SELECT student_id FROM student_profiles WHERE student_id=%s',(student_id,)):
            return self.query('UPDATE student_profiles SET programme=%s,phone=%s,skills=%s WHERE student_id=%s',(programme,phone,skills,student_id),write=True)
        return self.query('INSERT INTO student_profiles (student_id,programme,phone,skills) VALUES (%s,%s,%s,%s)',(student_id,programme,phone,skills),write=True)

    def accepted_applications(self):
        return self.query("SELECT a.id,s.name AS student_name,i.title FROM applications a JOIN students s ON s.id=a.student_id JOIN internships i ON i.id=a.internship_id LEFT JOIN placements p ON p.application_id=a.id WHERE a.status='accepted' AND p.id IS NULL ORDER BY a.id",many=True)

    def approve_placement(self, application_id, coordinator_id):
        if not self.query("SELECT id FROM applications WHERE id=%s AND status='accepted'",(application_id,)):
            raise ValueError('Only accepted applications can become placements.')
        if self.query('SELECT id FROM placements WHERE application_id=%s',(application_id,)):
            raise ValueError('This application already has an approved placement.')
        return self.query('INSERT INTO placements (application_id,coordinator_id) VALUES (%s,%s)',(application_id,coordinator_id),write=True)

    def supervisors(self):
        return self.query('SELECT id,name,email FROM supervisors ORDER BY name,id',many=True)

    def assign_supervisor(self, placement_id, supervisor_id):
        if not self.query('SELECT id FROM placements WHERE id=%s',(placement_id,)):
            raise ValueError('Placement does not exist.')
        if not self.query('SELECT id FROM supervisors WHERE id=%s',(supervisor_id,)):
            raise ValueError('Choose an existing supervisor.')
        if self.query('SELECT id FROM evaluations WHERE placement_id=%s',(placement_id,)):
            raise ValueError('An evaluated placement cannot be reassigned.')
        return self.query('UPDATE placements SET supervisor_id=%s WHERE id=%s',(supervisor_id,placement_id),write=True)

    def placements(self, role, user_id):
        sql = ('SELECT p.id,p.application_id,p.supervisor_id,p.approved_at,s.name AS student_name,i.title,'
               'v.name AS supervisor_name,c.name AS coordinator_name,e.rating,e.feedback,e.evaluated_at '
               'FROM placements p JOIN applications a ON a.id=p.application_id '
               'JOIN students s ON s.id=a.student_id JOIN internships i ON i.id=a.internship_id '
               'JOIN coordinators c ON c.id=p.coordinator_id LEFT JOIN supervisors v ON v.id=p.supervisor_id '
               'LEFT JOIN evaluations e ON e.placement_id=p.id')
        if role=='student': return self.query(sql+' WHERE a.student_id=%s ORDER BY p.id DESC',(user_id,),many=True)
        if role=='supervisor': return self.query(sql+' WHERE p.supervisor_id=%s ORDER BY p.id DESC',(user_id,),many=True)
        if role=='coordinator': return self.query(sql+' ORDER BY p.id DESC',many=True)
        raise PermissionError('Your role cannot view placement records.')

    def reports(self, placement_id, role, user_id):
        if not any(p['id']==placement_id for p in self.placements(role,user_id)):
            raise PermissionError('You cannot access this placement.')
        return self.query('SELECT id,report_text,submitted_at FROM progress_reports WHERE placement_id=%s ORDER BY id DESC',(placement_id,),many=True)

    def submit_report(self, placement_id, student_id, report_text):
        if not self.query('SELECT p.id FROM placements p JOIN applications a ON a.id=p.application_id WHERE p.id=%s AND a.student_id=%s',(placement_id,student_id)):
            raise PermissionError('You can only report on your own approved placement.')
        if not report_text or len(report_text)>10000:
            raise ValueError('Enter a progress report of up to 10000 characters.')
        return self.query('INSERT INTO progress_reports (placement_id,report_text) VALUES (%s,%s)',(placement_id,report_text),write=True)

    def evaluate(self, placement_id, supervisor_id, rating, feedback):
        if not self.query('SELECT id FROM placements WHERE id=%s AND supervisor_id=%s',(placement_id,supervisor_id)):
            raise PermissionError('Only the assigned supervisor can evaluate this placement.')
        if rating not in range(1,6) or not feedback or len(feedback)>10000:
            raise ValueError('Choose a rating from 1 to 5 and enter feedback (up to 10000 characters).')
        if self.query('SELECT id FROM evaluations WHERE placement_id=%s',(placement_id,)):
            raise ValueError('An evaluation has already been submitted.')
        return self.query('INSERT INTO evaluations (placement_id,supervisor_id,rating,feedback) VALUES (%s,%s,%s,%s)',(placement_id,supervisor_id,rating,feedback),write=True)

    def totals(self):
        return {label:self.query('SELECT COUNT(*) AS total FROM '+table)['total'] for label,table in (
            ('Approved placements','placements'),('Supervisors','supervisors'),('Progress reports','progress_reports'),('Evaluations','evaluations'))}


def placement_notifications(placement):
    """In-app notices derived from stored placement and evaluation records."""
    messages = ['Placement approved: '+placement['title']+'.']
    if placement['supervisor_name']:
        messages.append('Supervisor assigned: '+placement['supervisor_name']+'.')
    else:
        messages.append('Awaiting supervisor assignment.')
    if placement['rating'] is not None:
        messages.append('Evaluation available: '+str(placement['rating'])+'/5.')
    return messages
