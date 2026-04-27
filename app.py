import os
import sqlite3
from datetime import datetime
from functools import wraps
from flask import Flask, g, render_template, request, redirect, url_for, session, flash
from werkzeug.security import generate_password_hash, check_password_hash

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, 'data')
DB_PATH = os.path.join(DATA_DIR, 'voting.db')

app = Flask(__name__)
app.secret_key = 'change_this_secret_key_to_a_strong_value'


def get_db():
    db = getattr(g, '_database', None)
    if db is None:
        db = g._database = sqlite3.connect(DB_PATH)
        db.row_factory = sqlite3.Row
    return db


def query_db(query, args=(), one=False):
    cur = get_db().execute(query, args)
    rv = cur.fetchall()
    cur.close()
    return (rv[0] if rv else None) if one else rv


def execute_db(query, args=()):
    db = get_db()
    cur = db.execute(query, args)
    db.commit()
    return cur


def create_default_admin():
    hashed = generate_password_hash('admin123')
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute('PRAGMA foreign_keys = ON;')
        try:
            conn.execute(
                'INSERT INTO users (username, password, role) VALUES (?, ?, ?)',
                ('admin', hashed, 'admin')
            )
            print('Default admin created: username=admin password=admin123')
        except sqlite3.IntegrityError:
            pass


def ensure_user_table_columns(conn):
    cur = conn.execute('PRAGMA table_info(users)')
    existing = {row[1] for row in cur.fetchall()}
    cur.close()
    columns = [
        ('full_name', 'TEXT'),
        ('voter_type', 'TEXT'),
        ('college_name', 'TEXT'),
        ('branch', 'TEXT'),
        ('year', 'TEXT'),
        ('section', 'TEXT'),
        ('school_name', 'TEXT'),
        ('class_name', 'TEXT'),
        ('roll_number', 'TEXT')
    ]
    for name, definition in columns:
        if name not in existing:
            conn.execute(f'ALTER TABLE users ADD COLUMN {name} {definition}')


def ensure_election_table_columns(conn):
    cur = conn.execute('PRAGMA table_info(elections)')
    existing = {row[1] for row in cur.fetchall()}
    cur.close()
    columns = [
        ('election_type', 'TEXT'),
        ('institution_name', 'TEXT')
    ]
    for name, definition in columns:
        if name not in existing:
            conn.execute(f'ALTER TABLE elections ADD COLUMN {name} {definition}')


def init_db():
    if not os.path.isdir(DATA_DIR):
        os.makedirs(DATA_DIR, exist_ok=True)

    if not os.path.exists(DB_PATH):
        with sqlite3.connect(DB_PATH) as conn:
            conn.execute('PRAGMA foreign_keys = ON;')
            conn.executescript('''
            CREATE TABLE users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE,
                password TEXT NOT NULL,
                role TEXT NOT NULL CHECK(role IN ('admin','voter')),
                full_name TEXT,
                voter_type TEXT CHECK(voter_type IN ('college','school')),
                college_name TEXT,
                branch TEXT,
                year TEXT,
                section TEXT,
                school_name TEXT,
                class_name TEXT,
                roll_number TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE elections (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                description TEXT,
                election_type TEXT CHECK(election_type IN ('college','school')),
                institution_name TEXT,
                start_date TEXT NOT NULL,
                end_date TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE candidates (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                election_id INTEGER NOT NULL,
                name TEXT NOT NULL,
                party TEXT,
                description TEXT,
                FOREIGN KEY (election_id) REFERENCES elections(id) ON DELETE CASCADE
            );
            CREATE TABLE votes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                election_id INTEGER NOT NULL,
                candidate_id INTEGER NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(user_id, election_id),
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
                FOREIGN KEY (election_id) REFERENCES elections(id) ON DELETE CASCADE,
                FOREIGN KEY (candidate_id) REFERENCES candidates(id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS candidate_requests (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                election_id INTEGER,
                statement TEXT,
                status TEXT NOT NULL DEFAULT 'pending',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
                FOREIGN KEY (election_id) REFERENCES elections(id) ON DELETE CASCADE
            );
            ''')
    else:
        with sqlite3.connect(DB_PATH) as conn:
            conn.execute('PRAGMA foreign_keys = ON;')
            ensure_user_table_columns(conn)
            ensure_election_table_columns(conn)
            conn.executescript('''
            CREATE TABLE IF NOT EXISTS candidate_requests (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                election_id INTEGER,
                statement TEXT,
                status TEXT NOT NULL DEFAULT 'pending',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
                FOREIGN KEY (election_id) REFERENCES elections(id) ON DELETE CASCADE
            );
            ''')
    create_default_admin()

init_db()


def close_connection(exception=None):
    db = getattr(g, '_database', None)
    if db is not None:
        db.close()


def login_required(view):
    @wraps(view)
    def wrapped_view(**kwargs):
        if 'user_id' not in session:
            return redirect(url_for('login'))
        return view(**kwargs)
    return wrapped_view


def admin_required(view):
    @wraps(view)
    def wrapped_view(**kwargs):
        if 'user_id' not in session:
            return redirect(url_for('login'))
        if session.get('role') != 'admin':
            flash('Admin access required.', 'warning')
            return redirect(url_for('dashboard'))
        return view(**kwargs)
    return wrapped_view


def election_status(election):
    now = datetime.now()
    start = datetime.fromisoformat(election['start_date'])
    end = datetime.fromisoformat(election['end_date'])
    if now < start:
        return 'upcoming'
    if start <= now <= end:
        return 'active'
    return 'closed'


def get_election_by_id(election_id):
    return query_db('SELECT * FROM elections WHERE id = ?', (election_id,), one=True)


def get_candidates(election_id):
    return query_db('SELECT * FROM candidates WHERE election_id = ? ORDER BY name', (election_id,))


def get_vote(user_id, election_id):
    return query_db('SELECT * FROM votes WHERE user_id = ? AND election_id = ?', (user_id, election_id), one=True)


def get_results(election_id):
    rows = query_db('''
        SELECT c.id, c.name, c.party, c.description, COUNT(v.id) AS vote_count
        FROM candidates c
        LEFT JOIN votes v ON v.candidate_id = c.id
        WHERE c.election_id = ?
        GROUP BY c.id
        ORDER BY vote_count DESC, c.name
    ''', (election_id,))
    return rows


def get_user_by_id(user_id):
    return query_db('SELECT * FROM users WHERE id = ?', (user_id,), one=True)


def is_election_accessible(election, user):
    if not election or not user:
        return False
    if not election['election_type'] or not election['institution_name']:
        return False
    if user['voter_type'] != election['election_type']:
        return False
    if user['voter_type'] == 'college':
        return (user['college_name'] or '').strip() == (election['institution_name'] or '').strip()
    if user['voter_type'] == 'school':
        return (user['school_name'] or '').strip() == (election['institution_name'] or '').strip()
    return False


def get_user_requests(user_id):
    return query_db('''
        SELECT r.*, e.title AS election_title
        FROM candidate_requests r
        LEFT JOIN elections e ON e.id = r.election_id
        WHERE r.user_id = ?
        ORDER BY r.created_at DESC
    ''', (user_id,))


def get_admin_requests():
    return query_db('''
        SELECT r.*, u.username, u.full_name, e.title AS election_title
        FROM candidate_requests r
        JOIN users u ON u.id = r.user_id
        LEFT JOIN elections e ON e.id = r.election_id
        ORDER BY r.created_at DESC
    ''')


@app.teardown_appcontext
def teardown_appcontext(exception):
    close_connection(exception)

@app.route('/')
def home():
    if 'user_id' in session:
        return redirect(url_for('dashboard'))
    return render_template('home.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    role = request.args.get('role', '')
    if request.method == 'POST':
        role = request.form.get('role', '')
        username = request.form['username'].strip()
        password = request.form['password'].strip()
        user = query_db('SELECT * FROM users WHERE username = ?', (username,), one=True)
        if user and check_password_hash(user['password'], password):
            session.clear()
            session['user_id'] = user['id']
            session['username'] = user['username']
            session['role'] = user['role']
            flash('Signed in successfully.', 'success')
            return redirect(url_for('dashboard'))
        flash('Invalid username or password.', 'danger')
    return render_template('login.html', role=role)

@app.route('/logout')
def logout():
    session.clear()
    flash('Signed out successfully.', 'info')
    return redirect(url_for('login'))

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username = request.form['username'].strip()
        full_name = request.form['full_name'].strip()
        voter_type = request.form.get('voter_type', 'college')
        college_name = request.form.get('college_name', '').strip()
        branch = request.form.get('branch', '').strip()
        year = request.form.get('year', '').strip()
        section = request.form.get('section', '').strip()
        school_name = request.form.get('school_name', '').strip()
        class_name = request.form.get('class_name', '').strip()
        college_roll_number = request.form.get('college_roll_number', '').strip()
        school_roll_number = request.form.get('school_roll_number', '').strip()
        password = request.form['password'].strip()
        confirm_password = request.form['confirm_password'].strip()

        if not username or not password or not full_name:
            flash('Username, full name, and password are required.', 'warning')
        elif password != confirm_password:
            flash('Passwords do not match.', 'warning')
        elif voter_type == 'college' and (not college_name or not branch or not year or not section or not college_roll_number):
            flash('College voters must provide college name, branch, year, section, and roll number.', 'warning')
        elif voter_type == 'school' and (not school_name or not class_name or not school_roll_number):
            flash('School voters must provide school name, class, and roll number.', 'warning')
        else:
            roll_number = college_roll_number if voter_type == 'college' else school_roll_number
            hashed = generate_password_hash(password)
            try:
                execute_db(
                    'INSERT INTO users (username, password, role, full_name, voter_type, college_name, branch, year, section, school_name, class_name, roll_number) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
                    (username, hashed, 'voter', full_name, voter_type, college_name, branch, year, section, school_name, class_name, roll_number)
                )
                flash('Registration successful. Please login.', 'success')
                return redirect(url_for('login'))
            except sqlite3.IntegrityError:
                flash('Username already exists.', 'danger')
    return render_template('register.html')

@app.route('/profile', methods=['GET', 'POST'])
@login_required
def profile():
    user = get_user_by_id(session['user_id'])
    if request.method == 'POST':
        full_name = request.form['full_name'].strip()
        voter_type = request.form.get('voter_type', 'college')
        college_name = request.form.get('college_name', '').strip()
        branch = request.form.get('branch', '').strip()
        year = request.form.get('year', '').strip()
        section = request.form.get('section', '').strip()
        school_name = request.form.get('school_name', '').strip()
        class_name = request.form.get('class_name', '').strip()
        college_roll_number = request.form.get('college_roll_number', '').strip()
        school_roll_number = request.form.get('school_roll_number', '').strip()
        password = request.form.get('password', '').strip()

        if not full_name:
            flash('Full name is required.', 'warning')
        elif voter_type == 'college' and (not college_name or not branch or not year or not section or not college_roll_number):
            flash('College voters must provide college name, branch, year, section, and roll number.', 'warning')
        elif voter_type == 'school' and (not school_name or not class_name or not school_roll_number):
            flash('School voters must provide school name, class, and roll number.', 'warning')
        else:
            roll_number = college_roll_number if voter_type == 'college' else school_roll_number
            if password:
                hashed = generate_password_hash(password)
                execute_db(
                    'UPDATE users SET full_name = ?, voter_type = ?, college_name = ?, branch = ?, year = ?, section = ?, school_name = ?, class_name = ?, roll_number = ?, password = ? WHERE id = ?',
                    (full_name, voter_type, college_name, branch, year, section, school_name, class_name, roll_number, hashed, session['user_id'])
                )
            else:
                execute_db(
                    'UPDATE users SET full_name = ?, voter_type = ?, college_name = ?, branch = ?, year = ?, section = ?, school_name = ?, class_name = ?, roll_number = ? WHERE id = ?',
                    (full_name, voter_type, college_name, branch, year, section, school_name, class_name, roll_number, session['user_id'])
                )
            flash('Profile updated successfully.', 'success')
            return redirect(url_for('profile'))
        user = get_user_by_id(session['user_id'])
    return render_template('profile.html', user=user)

@app.route('/request_candidate', methods=['GET', 'POST'])
@login_required
def request_candidate():
    elections = query_db('SELECT * FROM elections ORDER BY start_date DESC')
    if request.method == 'POST':
        election_id = request.form.get('election_id')
        statement = request.form.get('statement', '').strip()
        if not statement:
            flash('Please explain why you want to contest as a candidate.', 'warning')
        else:
            election_id = int(election_id) if election_id else None
            execute_db('INSERT INTO candidate_requests (user_id, election_id, statement) VALUES (?, ?, ?)',
                       (session['user_id'], election_id, statement))
            flash('Your request has been sent to the admin.', 'success')
            return redirect(url_for('history'))
    return render_template('request_candidate.html', elections=elections)

@app.route('/history')
@login_required
def history():
    votes = query_db('''
        SELECT v.created_at, e.title AS election_title, c.name AS candidate_name
        FROM votes v
        JOIN elections e ON e.id = v.election_id
        JOIN candidates c ON c.id = v.candidate_id
        WHERE v.user_id = ?
        ORDER BY v.created_at DESC
    ''', (session['user_id'],))
    requests = get_user_requests(session['user_id'])
    return render_template('history.html', votes=votes, requests=requests)

@app.route('/dashboard')
@login_required
def dashboard():
    if session.get('role') == 'admin':
        return redirect(url_for('admin_dashboard'))
    user = get_user_by_id(session['user_id'])
    institution = user['college_name'] if user['voter_type'] == 'college' else user['school_name']
    elections = query_db('''
        SELECT * FROM elections
        WHERE election_type = ? AND institution_name = ?
        ORDER BY start_date DESC
    ''', (user['voter_type'], institution))
    election_list = []
    for election in elections:
        status = election_status(election)
        election_list.append({'data': election, 'status': status, 'vote': get_vote(session['user_id'], election['id'])})
    return render_template('dashboard.html', elections=election_list)

@app.route('/admin')
@admin_required
def admin_dashboard():
    elections = query_db('SELECT * FROM elections ORDER BY start_date DESC')
    enhanced = []
    for election in elections:
        status = election_status(election)
        enhanced.append({'data': election, 'status': status, 'candidates': len(get_candidates(election['id']))})
    voters = query_db("SELECT * FROM users WHERE role = 'voter' ORDER BY created_at DESC")
    return render_template('admin_dashboard.html', elections=enhanced, voters=voters)

@app.route('/admin/elections/create', methods=['GET', 'POST'])
@admin_required
def create_election():
    if request.method == 'POST':
        title = request.form['title'].strip()
        description = request.form['description'].strip()
        election_type = request.form.get('election_type', '').strip()
        institution_name = request.form.get('institution_name', '').strip()
        start_date = request.form['start_date'].strip()
        end_date = request.form['end_date'].strip()
        if not title or not start_date or not end_date or not election_type or not institution_name:
            flash('Title, election type, institution, start date, and end date are required.', 'warning')
        else:
            execute_db('INSERT INTO elections (title, description, election_type, institution_name, start_date, end_date) VALUES (?, ?, ?, ?, ?, ?)',
                       (title, description, election_type, institution_name, start_date, end_date))
            flash('Election created successfully.', 'success')
            return redirect(url_for('admin_dashboard'))
    return render_template('create_election.html')

@app.route('/admin/elections/<int:election_id>/candidates', methods=['GET', 'POST'])
@admin_required
def manage_candidates(election_id):
    election = get_election_by_id(election_id)
    if not election:
        flash('Election not found.', 'danger')
        return redirect(url_for('admin_dashboard'))
    if request.method == 'POST':
        name = request.form['name'].strip()
        party = request.form['party'].strip()
        description = request.form['description'].strip()
        if not name:
            flash('Candidate name is required.', 'warning')
        else:
            execute_db('INSERT INTO candidates (election_id, name, party, description) VALUES (?, ?, ?, ?)',
                       (election_id, name, party, description))
            flash('Candidate added.', 'success')
            return redirect(url_for('manage_candidates', election_id=election_id))
    candidates = get_candidates(election_id)
    return render_template('manage_candidates.html', election=election, candidates=candidates)

@app.route('/admin/requests')
@admin_required
def admin_requests():
    requests = get_admin_requests()
    return render_template('admin_requests.html', requests=requests)

@app.route('/admin/requests/<int:request_id>/update', methods=['POST'])
@admin_required
def admin_request_update(request_id):
    status = request.form.get('status')
    if status not in ('approved', 'rejected'):
        flash('Invalid request status.', 'warning')
        return redirect(url_for('admin_requests'))
    execute_db('UPDATE candidate_requests SET status = ? WHERE id = ?', (status, request_id))
    flash('Request status updated.', 'success')
    return redirect(url_for('admin_requests'))

@app.route('/admin/elections/<int:election_id>/delete', methods=['POST'])
@admin_required
def delete_election(election_id):
    election = get_election_by_id(election_id)
    if not election:
        flash('Election not found.', 'danger')
        return redirect(url_for('admin_dashboard'))
    if election_status(election) != 'closed':
        flash('Only closed elections may be deleted.', 'warning')
        return redirect(url_for('admin_dashboard'))
    execute_db('DELETE FROM elections WHERE id = ?', (election_id,))
    flash('Election deleted successfully.', 'success')
    return redirect(url_for('admin_dashboard'))

@app.route('/admin/results/<int:election_id>')
@admin_required
def admin_results(election_id):
    election = get_election_by_id(election_id)
    if not election:
        flash('Election not found.', 'danger')
        return redirect(url_for('admin_dashboard'))
    results = get_results(election_id)
    return render_template('results.html', election=election, results=results, admin_view=True)

@app.route('/elections/<int:election_id>')
@login_required
def election_details(election_id):
    election = get_election_by_id(election_id)
    if not election:
        flash('Election not found.', 'danger')
        return redirect(url_for('dashboard'))
    user = get_user_by_id(session['user_id'])
    if not is_election_accessible(election, user):
        flash('This election is not available for your institution.', 'warning')
        return redirect(url_for('dashboard'))
    status = election_status(election)
    candidates = get_candidates(election_id)
    vote = get_vote(session['user_id'], election_id)
    return render_template('election_details.html', election=election, status=status, candidates=candidates, vote=vote)

@app.route('/vote/<int:election_id>', methods=['POST'])
@login_required
def vote(election_id):
    election = get_election_by_id(election_id)
    if not election:
        flash('Election not found.', 'danger')
        return redirect(url_for('dashboard'))
    user = get_user_by_id(session['user_id'])
    if not is_election_accessible(election, user):
        flash('This election is not available for your institution.', 'warning')
        return redirect(url_for('dashboard'))
    status = election_status(election)
    if status != 'active':
        flash('Voting is not open for this election.', 'warning')
        return redirect(url_for('election_details', election_id=election_id))
    candidate_id = int(request.form.get('candidate_id', 0))
    if not candidate_id:
        flash('Please select a candidate.', 'warning')
        return redirect(url_for('election_details', election_id=election_id))
    candidate = query_db('SELECT * FROM candidates WHERE id = ? AND election_id = ?', (candidate_id, election_id), one=True)
    if not candidate:
        flash('Selected candidate is not valid for this election.', 'danger')
        return redirect(url_for('election_details', election_id=election_id))
    if get_vote(session['user_id'], election_id):
        flash('You have already cast your vote for this election.', 'info')
        return redirect(url_for('election_details', election_id=election_id))
    execute_db('INSERT INTO votes (user_id, election_id, candidate_id) VALUES (?, ?, ?)',
               (session['user_id'], election_id, candidate_id))
    flash('Your vote has been recorded. Thank you!', 'success')
    return redirect(url_for('election_details', election_id=election_id))

@app.route('/results/<int:election_id>')
@login_required
def election_results(election_id):
    election = get_election_by_id(election_id)
    if not election:
        flash('Election not found.', 'danger')
        return redirect(url_for('dashboard'))
    status = election_status(election)
    if status != 'closed' and session.get('role') != 'admin':
        flash('Results are available after the election closes.', 'warning')
        return redirect(url_for('election_details', election_id=election_id))
    results = get_results(election_id)
    return render_template('results.html', election=election, results=results, admin_view=False)

if __name__ == '__main__':
    init_db()
    app.run(debug=True)
