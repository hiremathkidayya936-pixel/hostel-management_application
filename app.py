import os
import csv
import io
from functools import wraps
from datetime import datetime, date, timedelta
from dotenv import load_dotenv
from flask import Flask, render_template, request, redirect, flash, session, Response, make_response
from werkzeug.security import generate_password_hash, check_password_hash
import mysql.connector

load_dotenv()
app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "hostel_secret_key_2026")


def get_db():
    return mysql.connector.connect(
        host=os.getenv("DB_HOST", "localhost"), user=os.getenv("DB_USER", "root"),
        password=os.getenv("DB_PASSWORD", ""), database=os.getenv("DB_NAME", "hostel"))


def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if 'user_id' not in session:
            flash('Please login to access this page.', 'error')
            return redirect('/login')
        return f(*args, **kwargs)
    return decorated


def role_required(*roles):
    def decorator(f):
        @wraps(f)
        def decorated(*args, **kwargs):
            if 'user_id' not in session:
                flash('Please login.', 'error')
                return redirect('/login')
            if session.get('user_role') not in roles:
                flash('Access denied.', 'error')
                return redirect('/dashboard')
            return f(*args, **kwargs)
        return decorated
    return decorator


def log_action(action, details="", target_type="", target_id=0):
    """Log an admin/warden action for audit trail."""
    try:
        db = get_db(); cursor = db.cursor()
        cursor.execute(
            "INSERT INTO audit_log (user_id, user_name, user_role, action, details, target_type, target_id) VALUES (%s,%s,%s,%s,%s,%s,%s)",
            (session.get('user_id'), session.get('user_name', ''), session.get('user_role', ''),
             action, details, target_type, target_id))
        db.commit(); cursor.close(); db.close()
    except Exception:
        pass  # Don't let audit logging break the app


# ==================== AUTH ====================

@app.route('/login', methods=['GET', 'POST'])
def login():
    if 'user_id' in session:
        return redirect('/dashboard')
    if request.method == 'POST':
        email = request.form['email']
        password = request.form['password']
        db = get_db()
        cursor = db.cursor()
        cursor.execute("SELECT id, name, password, role FROM users WHERE email=%s", (email,))
        user = cursor.fetchone()
        cursor.close(); db.close()
        if user:
            # Support both hashed and plain-text passwords (migration period)
            pw_ok = False
            if user[2].startswith('pbkdf2:') or user[2].startswith('scrypt:'):
                pw_ok = check_password_hash(user[2], password)
            else:
                pw_ok = (user[2] == password)
            if pw_ok:
                session['user_id'] = user[0]
                session['user_name'] = user[1]
                session['user_role'] = user[3] or 'student'
                log_action('login', f'User logged in from {request.remote_addr}')
                flash(f'Welcome back, {user[1]}!', 'success')
                return redirect('/dashboard')
        flash('Invalid email or password.', 'error')
    return render_template('login.html')


@app.route('/register', methods=['GET', 'POST'])
def register():
    if 'user_id' in session:
        return redirect('/dashboard')
    if request.method == 'POST':
        try:
            db = get_db(); cursor = db.cursor()
            cursor.execute("SELECT id FROM users WHERE email=%s", (request.form['email'],))
            if cursor.fetchone():
                flash('Email already registered.', 'error')
                cursor.close(); db.close()
                return redirect('/register')
            hashed_pw = generate_password_hash(request.form['password'])
            cursor.execute("INSERT INTO users (name, email, password, role) VALUES (%s,%s,%s,'student')",
                           (request.form['name'], request.form['email'], hashed_pw))
            db.commit(); cursor.close(); db.close()
            flash('Account created! Please login.', 'success')
            return redirect('/login')
        except Exception as e:
            flash(f'Error: {str(e)}', 'error')
    return render_template('register.html')


@app.route('/logout')
def logout():
    if 'user_id' in session:
        log_action('logout', 'User logged out')
    session.clear()
    flash('Logged out successfully.', 'success')
    return redirect('/login')


@app.route('/')
def home():
    return redirect('/dashboard' if 'user_id' in session else '/login')


# ==================== DASHBOARD ====================

@app.route('/dashboard')
@login_required
def dashboard():
    db = get_db(); cursor = db.cursor()
    role = session.get('user_role', 'student')
    stats = {}

    if role in ('admin', 'warden'):
        cursor.execute("SELECT COUNT(*) FROM students"); stats['total_students'] = cursor.fetchone()[0]
        cursor.execute("SELECT COALESCE(SUM(amount),0) FROM payments WHERE status='Paid'"); stats['total_collected'] = cursor.fetchone()[0]
        cursor.execute("SELECT COALESCE(SUM(amount),0) FROM payments WHERE status='Pending'"); stats['total_pending'] = cursor.fetchone()[0]
        cursor.execute("SELECT COUNT(*) FROM rooms"); stats['total_rooms'] = cursor.fetchone()[0]
        cursor.execute("SELECT COUNT(*) FROM rooms WHERE status='available'"); stats['available_rooms'] = cursor.fetchone()[0]
        cursor.execute("SELECT COUNT(*) FROM complaints WHERE status='open'"); stats['open_complaints'] = cursor.fetchone()[0]
        cursor.execute("""SELECT s.id, s.name, s.room_no, COALESCE(f.total,0), COALESCE(p.status,'N/A')
            FROM students s LEFT JOIN fees f ON s.id=f.student_id LEFT JOIN payments p ON s.id=p.student_id
            ORDER BY s.id DESC LIMIT 5""")
        stats['recent_students'] = cursor.fetchall()
        cursor.execute("""SELECT c.id, c.subject, c.status, c.created_at, u.name
            FROM complaints c JOIN users u ON c.user_id=u.id ORDER BY c.created_at DESC LIMIT 5""")
        stats['recent_complaints'] = cursor.fetchall()
    else:
        cursor.execute("SELECT id, subject, status, created_at FROM complaints WHERE user_id=%s ORDER BY created_at DESC LIMIT 5",
                       (session['user_id'],))
        stats['my_complaints'] = cursor.fetchall()

    cursor.execute("""SELECT n.id, n.title, n.created_at, u.name FROM notices n
        JOIN users u ON n.posted_by=u.id ORDER BY n.created_at DESC LIMIT 5""")
    stats['recent_notices'] = cursor.fetchall()
    cursor.close(); db.close()
    return render_template('dashboard.html', stats=stats, role=role)


# ==================== ADMIN PORTAL ====================

@app.route('/admin-portal')
@role_required('admin', 'warden')
def admin_portal():
    """Main admin control center with all management features."""
    db = get_db(); cursor = db.cursor()
    stats = {}
    
    # Get all stats needed for admin portal
    cursor.execute("SELECT COUNT(*) FROM students")
    stats['total_students'] = cursor.fetchone()[0]
    
    cursor.execute("SELECT COALESCE(SUM(amount),0) FROM payments WHERE status='Paid'")
    stats['total_collected'] = cursor.fetchone()[0]
    
    cursor.execute("SELECT COALESCE(SUM(amount),0) FROM payments WHERE status='Pending'")
    stats['total_pending'] = cursor.fetchone()[0]
    
    cursor.execute("SELECT COUNT(*) FROM rooms")
    stats['total_rooms'] = cursor.fetchone()[0]
    
    cursor.execute("SELECT COUNT(*) FROM rooms WHERE status='available'")
    stats['available_rooms'] = cursor.fetchone()[0]
    
    cursor.execute("SELECT COUNT(*) FROM complaints WHERE status='open'")
    stats['open_complaints'] = cursor.fetchone()[0]
    
    # Count defaulters
    cursor.execute("""SELECT COUNT(*) FROM students s 
        JOIN fees f ON s.id=f.student_id JOIN payments p ON s.id=p.student_id
        WHERE p.status='Pending' AND f.due_date < CURDATE()""")
    stats['defaulters'] = cursor.fetchone()[0]
    
    # Collection rate
    total_revenue = stats['total_collected'] + stats['total_pending']
    stats['collection_rate'] = round((stats['total_collected'] / total_revenue * 100), 1) if total_revenue > 0 else 0
    
    cursor.close(); db.close()
    log_action('access_admin_portal', 'Accessed admin portal', 'admin_portal', 0)
    
    return render_template('admin_portal.html', stats=stats, 
                          user_name=session.get('user_name', 'Admin'), 
                          role=session.get('user_role', 'admin'))


# ==================== STUDENTS ====================

@app.route('/students')
@role_required('admin', 'warden')
def students_list():
    search = request.args.get('search', '')
    db = get_db(); cursor = db.cursor()
    q = """SELECT s.id, s.name, s.phone, s.room_no, COALESCE(f.total,0), COALESCE(p.status,'N/A'), f.due_date
        FROM students s LEFT JOIN fees f ON s.id=f.student_id LEFT JOIN payments p ON s.id=p.student_id"""
    if search:
        cursor.execute(q + " WHERE s.name LIKE %s OR s.room_no LIKE %s", (f'%{search}%', f'%{search}%'))
    else:
        cursor.execute(q)
    data = cursor.fetchall()
    cursor.close(); db.close()
    return render_template('students.html', data=data, search=search)


@app.route('/add_student', methods=['GET', 'POST'])
@role_required('admin', 'warden')
def add_student():
    if request.method == 'POST':
        try:
            name = request.form['name']; phone = request.form['phone']; room = request.form['room']
            room_fee = int(request.form['room_fee']); mess_fee = int(request.form['mess_fee'])
            gym_fee = int(request.form['gym_fee'])
            donation = int(request.form['donation']) if request.form['donation'] else 0
            due_date = request.form['due_date']
            total = room_fee + mess_fee + gym_fee + donation
            db = get_db(); cursor = db.cursor()
            cursor.execute("INSERT INTO students (name, phone, room_no) VALUES (%s,%s,%s)", (name, phone, room))
            db.commit(); sid = cursor.lastrowid
            cursor.execute("INSERT INTO fees (student_id, room_fee, mess_fee, gym_fee, donation, total, due_date) VALUES (%s,%s,%s,%s,%s,%s,%s)",
                           (sid, room_fee, mess_fee, gym_fee, donation, total, due_date))
            db.commit()
            cursor.execute("INSERT INTO payments (student_id, amount, status) VALUES (%s,%s,'Pending')", (sid, total))
            db.commit(); cursor.close(); db.close()
            log_action('add_student', f'Added student: {name} (Room {room}, Fee ₹{total:,})', 'student', sid)
            flash(f"Student '{name}' added successfully!", "success")
            return redirect('/students')
        except Exception as e:
            flash(f"Error: {str(e)}", "error")
    return render_template('add_student.html')


@app.route('/student/<int:id>')
@login_required
def student_detail(id):
    db = get_db(); cursor = db.cursor()
    cursor.execute("""SELECT s.name, s.phone, s.room_no, f.room_fee, f.mess_fee, f.gym_fee,
        f.donation, f.total, f.due_date, p.status
        FROM students s JOIN fees f ON s.id=f.student_id JOIN payments p ON s.id=p.student_id WHERE s.id=%s""", (id,))
    data = cursor.fetchone()
    cursor.close(); db.close()
    if not data:
        flash("Student not found!", "error"); return redirect('/students')
    return render_template('student_detail.html', data=data, id=id)


@app.route('/student/<int:id>/edit', methods=['GET', 'POST'])
@role_required('admin', 'warden')
def edit_student(id):
    db = get_db(); cursor = db.cursor()
    if request.method == 'POST':
        try:
            name = request.form['name']; phone = request.form['phone']; room = request.form['room']
            room_fee = int(request.form['room_fee']); mess_fee = int(request.form['mess_fee'])
            gym_fee = int(request.form['gym_fee'])
            donation = int(request.form['donation']) if request.form.get('donation') else 0
            due_date = request.form['due_date']
            total = room_fee + mess_fee + gym_fee + donation

            cursor.execute("UPDATE students SET name=%s, phone=%s, room_no=%s WHERE id=%s", (name, phone, room, id))
            cursor.execute("UPDATE fees SET room_fee=%s, mess_fee=%s, gym_fee=%s, donation=%s, total=%s, due_date=%s WHERE student_id=%s",
                           (room_fee, mess_fee, gym_fee, donation, total, due_date, id))
            cursor.execute("UPDATE payments SET amount=%s WHERE student_id=%s AND status='Pending'", (total, id))
            db.commit(); cursor.close(); db.close()
            log_action('edit_student', f'Edited student: {name} (Room {room})', 'student', id)
            flash(f"Student '{name}' updated successfully!", "success")
            return redirect(f'/student/{id}')
        except Exception as e:
            flash(f"Error: {str(e)}", "error")

    cursor.execute("""SELECT s.name, s.phone, s.room_no, f.room_fee, f.mess_fee, f.gym_fee,
        f.donation, f.total, f.due_date
        FROM students s JOIN fees f ON s.id=f.student_id WHERE s.id=%s""", (id,))
    data = cursor.fetchone()
    cursor.close(); db.close()
    if not data:
        flash("Student not found!", "error"); return redirect('/students')
    return render_template('edit_student.html', data=data, id=id)


@app.route('/pay/<int:id>')
@role_required('admin', 'warden')
def pay(id):
    db = get_db(); cursor = db.cursor()
    cursor.execute("UPDATE payments SET status='Paid' WHERE student_id=%s", (id,))
    db.commit(); cursor.close(); db.close()
    log_action('quick_pay', f'Marked payment as paid for student #{id}', 'payment', id)
    flash("Payment marked as Paid!", "success")
    return redirect('/students')


@app.route('/delete/<int:id>')
@role_required('admin', 'warden')
def delete(id):
    db = get_db(); cursor = db.cursor()
    cursor.execute("SELECT name FROM students WHERE id=%s", (id,))
    student = cursor.fetchone()
    student_name = student[0] if student else f'#{id}'
    cursor.execute("DELETE FROM installments WHERE student_id=%s", (id,))
    cursor.execute("DELETE FROM scholarships WHERE student_id=%s", (id,))
    cursor.execute("DELETE FROM reminders WHERE student_id=%s", (id,))
    cursor.execute("DELETE FROM payment_history WHERE student_id=%s", (id,))
    cursor.execute("DELETE FROM payments WHERE student_id=%s", (id,))
    cursor.execute("DELETE FROM fees WHERE student_id=%s", (id,))
    cursor.execute("DELETE FROM students WHERE id=%s", (id,))
    db.commit(); cursor.close(); db.close()
    log_action('delete_student', f'Deleted student: {student_name}', 'student', id)
    flash("Student deleted.", "success")
    return redirect('/students')


# ==================== ROOMS ====================

@app.route('/rooms')
@login_required
def rooms():
    db = get_db(); cursor = db.cursor()
    cursor.execute("SELECT id, room_no, room_type, capacity, occupied, floor, status FROM rooms ORDER BY room_no")
    data = cursor.fetchall()
    cursor.close(); db.close()
    return render_template('rooms.html', rooms=data)


@app.route('/rooms/add', methods=['POST'])
@role_required('admin')
def rooms_add():
    try:
        db = get_db(); cursor = db.cursor()
        cursor.execute("INSERT INTO rooms (room_no, room_type, capacity, floor) VALUES (%s,%s,%s,%s)",
                       (request.form['room_no'], request.form['room_type'], int(request.form['capacity']), int(request.form['floor'])))
        db.commit(); cursor.close(); db.close()
        log_action('add_room', f'Added room {request.form["room_no"]}', 'room', 0)
        flash("Room added successfully!", "success")
    except Exception as e:
        flash(f"Error: {str(e)}", "error")
    return redirect('/rooms')


@app.route('/rooms/update/<int:id>', methods=['POST'])
@role_required('admin', 'warden')
def rooms_update(id):
    db = get_db(); cursor = db.cursor()
    cursor.execute("UPDATE rooms SET status=%s WHERE id=%s", (request.form['status'], id))
    db.commit(); cursor.close(); db.close()
    log_action('update_room', f'Updated room #{id} → {request.form["status"]}', 'room', id)
    flash("Room updated!", "success")
    return redirect('/rooms')


@app.route('/rooms/delete/<int:id>')
@role_required('admin')
def rooms_delete(id):
    db = get_db(); cursor = db.cursor()
    cursor.execute("DELETE FROM rooms WHERE id=%s", (id,))
    db.commit(); cursor.close(); db.close()
    log_action('delete_room', f'Deleted room #{id}', 'room', id)
    flash("Room deleted.", "success")
    return redirect('/rooms')


# ==================== COMPLAINTS ====================

@app.route('/complaints')
@login_required
def complaints():
    db = get_db(); cursor = db.cursor()
    role = session.get('user_role', 'student')
    if role in ('admin', 'warden'):
        cursor.execute("""SELECT c.id, c.subject, c.description, c.status, c.created_at, u.name
            FROM complaints c JOIN users u ON c.user_id=u.id ORDER BY c.created_at DESC""")
    else:
        cursor.execute("SELECT id, subject, description, status, created_at, %s FROM complaints WHERE user_id=%s ORDER BY created_at DESC",
                       (session['user_name'], session['user_id']))
    data = cursor.fetchall()
    cursor.close(); db.close()
    return render_template('complaints.html', complaints=data, role=role)


@app.route('/complaints/new', methods=['GET', 'POST'])
@login_required
def complaints_new():
    if request.method == 'POST':
        db = get_db(); cursor = db.cursor()
        cursor.execute("INSERT INTO complaints (user_id, subject, description) VALUES (%s,%s,%s)",
                       (session['user_id'], request.form['subject'], request.form['description']))
        db.commit(); cursor.close(); db.close()
        log_action('new_complaint', f'Filed complaint: {request.form["subject"]}', 'complaint', 0)
        flash("Complaint submitted!", "success")
        return redirect('/complaints')
    return render_template('complaint_form.html')


@app.route('/complaints/update/<int:id>', methods=['POST'])
@role_required('admin', 'warden')
def complaints_update(id):
    status = request.form['status']
    db = get_db(); cursor = db.cursor()
    if status == 'resolved':
        cursor.execute("UPDATE complaints SET status=%s, resolved_at=NOW() WHERE id=%s", (status, id))
    else:
        cursor.execute("UPDATE complaints SET status=%s WHERE id=%s", (status, id))
    db.commit(); cursor.close(); db.close()
    log_action('update_complaint', f'Updated complaint #{id} → {status}', 'complaint', id)
    flash("Complaint updated!", "success")
    return redirect('/complaints')


# ==================== NOTICES ====================

@app.route('/notices')
@login_required
def notices():
    db = get_db(); cursor = db.cursor()
    cursor.execute("""SELECT n.id, n.title, n.content, n.created_at, u.name
        FROM notices n JOIN users u ON n.posted_by=u.id ORDER BY n.created_at DESC""")
    data = cursor.fetchall()
    cursor.close(); db.close()
    return render_template('notices.html', notices=data)


@app.route('/notices/new', methods=['GET', 'POST'])
@role_required('admin', 'warden')
def notices_new():
    if request.method == 'POST':
        db = get_db(); cursor = db.cursor()
        cursor.execute("INSERT INTO notices (title, content, posted_by) VALUES (%s,%s,%s)",
                       (request.form['title'], request.form['content'], session['user_id']))
        db.commit(); cursor.close(); db.close()
        log_action('post_notice', f'Posted notice: {request.form["title"]}', 'notice', 0)
        flash("Notice posted!", "success")
        return redirect('/notices')
    return render_template('notice_form.html')


@app.route('/notices/delete/<int:id>')
@role_required('admin')
def notices_delete(id):
    db = get_db(); cursor = db.cursor()
    cursor.execute("DELETE FROM notices WHERE id=%s", (id,))
    db.commit(); cursor.close(); db.close()
    log_action('delete_notice', f'Deleted notice #{id}', 'notice', id)
    flash("Notice deleted.", "success")
    return redirect('/notices')


# ==================== ANALYTICS (SIH) ====================

@app.route('/analytics')
@role_required('admin', 'warden')
def analytics():
    db = get_db(); cursor = db.cursor()
    cursor.execute("SELECT COALESCE(SUM(amount),0) FROM payments WHERE status='Paid'")
    total_paid = cursor.fetchone()[0]
    cursor.execute("SELECT COALESCE(SUM(amount),0) FROM payments WHERE status='Pending'")
    total_pending = cursor.fetchone()[0]
    total_revenue = total_paid + total_pending
    efficiency = round((total_paid / total_revenue * 100), 1) if total_revenue > 0 else 0

    cursor.execute("""SELECT s.id, s.name, s.room_no, f.total, f.due_date, s.phone
        FROM students s JOIN fees f ON s.id=f.student_id JOIN payments p ON s.id=p.student_id
        WHERE p.status='Pending' AND f.due_date < CURDATE() ORDER BY f.due_date ASC""")
    defaulters = cursor.fetchall()

    cursor.execute("SELECT method, COUNT(*), SUM(amount) FROM payment_history GROUP BY method")
    methods = cursor.fetchall()

    cursor.execute("""SELECT ph.id, s.name, ph.amount, ph.method, ph.transaction_id, ph.created_at
        FROM payment_history ph JOIN students s ON ph.student_id=s.id ORDER BY ph.created_at DESC LIMIT 10""")
    recent_txns = cursor.fetchall()

    cursor.execute("""SELECT DATE_FORMAT(created_at, '%%Y-%%m') as month, SUM(amount)
        FROM payment_history GROUP BY month ORDER BY month DESC LIMIT 6""")
    monthly = cursor.fetchall()

    cursor.execute("SELECT COALESCE(SUM(room_fee),0), COALESCE(SUM(mess_fee),0), COALESCE(SUM(gym_fee),0), COALESCE(SUM(donation),0) FROM fees")
    fee_breakdown = cursor.fetchone()

    cursor.close(); db.close()
    return render_template('analytics.html',
        total_paid=total_paid, total_pending=total_pending, total_revenue=total_revenue,
        efficiency=efficiency, defaulters=defaulters, methods=methods,
        recent_txns=recent_txns, monthly=monthly, fee_breakdown=fee_breakdown)


# ==================== PAYMENT GATEWAY (SIH) ====================

@app.route('/pay/<int:id>/process', methods=['GET', 'POST'])
@role_required('admin', 'warden')
def payment_process(id):
    db = get_db(); cursor = db.cursor()
    if request.method == 'POST':
        method = request.form['method']
        import random, string
        txn_id = 'TXN' + ''.join(random.choices(string.ascii_uppercase + string.digits, k=10))
        cursor.execute("SELECT amount FROM payments WHERE student_id=%s", (id,))
        amt = cursor.fetchone()
        if amt:
            cursor.execute("UPDATE payments SET status='Paid' WHERE student_id=%s", (id,))
            cursor.execute("INSERT INTO payment_history (student_id, amount, method, transaction_id) VALUES (%s,%s,%s,%s)",
                           (id, amt[0], method, txn_id))
            db.commit()
        cursor.close(); db.close()
        log_action('process_payment', f'Payment ₹{amt[0]:,} via {method} (TXN: {txn_id})', 'payment', id)
        flash(f"Payment successful! Transaction: {txn_id}", "success")
        return redirect(f'/receipt/{id}')

    cursor.execute("""SELECT s.name, s.phone, s.room_no, f.room_fee, f.mess_fee, f.gym_fee, f.donation, f.total, p.status
        FROM students s JOIN fees f ON s.id=f.student_id JOIN payments p ON s.id=p.student_id WHERE s.id=%s""", (id,))
    data = cursor.fetchone()
    cursor.close(); db.close()
    if not data:
        flash("Student not found!", "error"); return redirect('/students')
    if data[8] == 'Paid':
        flash("Already paid.", "success"); return redirect(f'/student/{id}')
    return render_template('payment_process.html', data=data, id=id)


# ==================== DEFAULTERS (SIH) ====================

@app.route('/defaulters')
@role_required('admin', 'warden')
def defaulters():
    db = get_db(); cursor = db.cursor()
    cursor.execute("""SELECT s.id, s.name, s.phone, s.room_no, f.total, f.due_date, p.status,
        DATEDIFF(CURDATE(), f.due_date) as days_overdue
        FROM students s JOIN fees f ON s.id=f.student_id JOIN payments p ON s.id=p.student_id
        WHERE p.status='Pending' AND f.due_date < CURDATE() ORDER BY days_overdue DESC""")
    data = cursor.fetchall()
    cursor.execute("SELECT COALESCE(SUM(f.total),0) FROM students s JOIN fees f ON s.id=f.student_id JOIN payments p ON s.id=p.student_id WHERE p.status='Pending' AND f.due_date < CURDATE()")
    total_overdue = cursor.fetchone()[0]
    cursor.close(); db.close()
    return render_template('defaulters.html', data=data, total_overdue=total_overdue)


# ==================== RECEIPT (SIH) ====================

@app.route('/receipt/<int:id>')
@login_required
def receipt(id):
    db = get_db(); cursor = db.cursor()
    cursor.execute("""SELECT s.name, s.phone, s.room_no, f.room_fee, f.mess_fee, f.gym_fee, f.donation, f.total, f.due_date
        FROM students s JOIN fees f ON s.id=f.student_id WHERE s.id=%s""", (id,))
    student = cursor.fetchone()
    cursor.execute("""SELECT transaction_id, amount, method, created_at FROM payment_history
        WHERE student_id=%s ORDER BY created_at DESC LIMIT 1""", (id,))
    txn = cursor.fetchone()
    cursor.close(); db.close()
    if not student:
        flash("Not found!", "error"); return redirect('/students')
    return render_template('receipt.html', student=student, txn=txn, id=id)


# ==================== INSTALLMENT PLANS (SIH) ====================

@app.route('/installments/<int:id>', methods=['GET', 'POST'])
@role_required('admin', 'warden')
def installments(id):
    db = get_db(); cursor = db.cursor()
    if request.method == 'POST':
        action = request.form.get('action')
        if action == 'create':
            total = int(request.form['total'])
            parts = int(request.form['parts'])
            base_date = datetime.strptime(request.form['start_date'], '%Y-%m-%d')
            per_part = total // parts
            remainder = total - (per_part * parts)
            cursor.execute("DELETE FROM installments WHERE student_id=%s", (id,))
            for i in range(parts):
                amt = per_part + (remainder if i == parts - 1 else 0)
                due = base_date + timedelta(days=30 * i)
                cursor.execute("INSERT INTO installments (student_id, installment_no, amount, due_date) VALUES (%s,%s,%s,%s)",
                               (id, i + 1, amt, due.strftime('%Y-%m-%d')))
            db.commit()
            log_action('create_installment', f'{parts}-part plan for student #{id}, ₹{total:,}', 'installment', id)
            flash(f"{parts}-part installment plan created!", "success")
        elif action == 'pay':
            inst_id = int(request.form['inst_id'])
            cursor.execute("UPDATE installments SET status='Paid', paid_date=%s WHERE id=%s", (date.today(), inst_id))
            db.commit()
            log_action('pay_installment', f'Paid installment #{inst_id}', 'installment', inst_id)
            flash("Installment marked as paid!", "success")
        cursor.close(); db.close()
        return redirect(f'/installments/{id}')

    cursor.execute("SELECT name, phone, room_no FROM students WHERE id=%s", (id,))
    student = cursor.fetchone()
    cursor.execute("SELECT total FROM fees WHERE student_id=%s", (id,))
    fee = cursor.fetchone()
    cursor.execute("SELECT id, installment_no, amount, due_date, status, paid_date FROM installments WHERE student_id=%s ORDER BY installment_no", (id,))
    plans = cursor.fetchall()
    cursor.close(); db.close()
    if not student:
        flash("Student not found!", "error"); return redirect('/students')
    return render_template('installments.html', student=student, fee=fee, plans=plans, id=id)


# ==================== SCHOLARSHIPS (SIH) ====================

@app.route('/scholarships', methods=['GET', 'POST'])
@role_required('admin', 'warden')
def scholarships():
    db = get_db(); cursor = db.cursor()
    if request.method == 'POST':
        sid = int(request.form['student_id'])
        stype = request.form['scholarship_type']
        amount = int(request.form['amount'])
        cursor.execute("INSERT INTO scholarships (student_id, scholarship_type, amount, applied_by) VALUES (%s,%s,%s,%s)",
                       (sid, stype, amount, session.get('user_id')))
        cursor.execute("UPDATE fees SET total = total - %s WHERE student_id=%s", (amount, sid))
        cursor.execute("UPDATE payments SET amount = amount - %s WHERE student_id=%s", (amount, sid))
        db.commit()
        log_action('apply_scholarship', f'{stype} of ₹{amount:,} for student #{sid}', 'scholarship', sid)
        flash(f"{stype} of ₹{amount:,} applied!", "success")
        cursor.close(); db.close()
        return redirect('/scholarships')

    cursor.execute("""SELECT sc.id, s.name, s.room_no, sc.scholarship_type, sc.amount, sc.created_at
        FROM scholarships sc JOIN students s ON sc.student_id=s.id ORDER BY sc.created_at DESC""")
    records = cursor.fetchall()
    cursor.execute("SELECT id, name FROM students")
    students = cursor.fetchall()
    cursor.execute("SELECT COALESCE(SUM(amount),0) FROM scholarships")
    total_disbursed = cursor.fetchone()[0]
    cursor.close(); db.close()
    return render_template('scholarships.html', records=records, students=students, total_disbursed=total_disbursed)


# ==================== REMINDERS (SIH) ====================

@app.route('/send-reminder/<int:id>', methods=['POST'])
@role_required('admin', 'warden')
def send_reminder(id):
    db = get_db(); cursor = db.cursor()
    cursor.execute("SELECT s.name, s.phone, f.total, f.due_date FROM students s JOIN fees f ON s.id=f.student_id WHERE s.id=%s", (id,))
    data = cursor.fetchone()
    if data:
        msg = f"Dear {data[0]}, your hostel fee of Rs.{data[2]:,} is due on {data[3]}. Please pay at the earliest to avoid late fines. — Hostel Management"
        cursor.execute("INSERT INTO reminders (student_id, reminder_type, message) VALUES (%s,'email',%s)", (id, msg))
        db.commit()
        log_action('send_reminder', f'Reminder sent to {data[0]}', 'reminder', id)
        flash(f"Reminder sent to {data[0]}!", "success")
    else:
        flash("Student not found!", "error")
    cursor.close(); db.close()
    return redirect(request.referrer or '/defaulters')


@app.route('/send-bulk-reminders', methods=['POST'])
@role_required('admin', 'warden')
def send_bulk_reminders():
    db = get_db(); cursor = db.cursor()
    cursor.execute("""SELECT s.id, s.name, s.phone, f.total, f.due_date
        FROM students s JOIN fees f ON s.id=f.student_id JOIN payments p ON s.id=p.student_id
        WHERE p.status='Pending' AND f.due_date < CURDATE()""")
    defaulters_list = cursor.fetchall()
    count = 0
    for d in defaulters_list:
        msg = f"Dear {d[1]}, your hostel fee of Rs.{d[3]:,} was due on {d[4]}. Please pay immediately to avoid further penalties. — Hostel Management"
        cursor.execute("INSERT INTO reminders (student_id, reminder_type, message) VALUES (%s,'email',%s)", (d[0], msg))
        count += 1
    db.commit(); cursor.close(); db.close()
    log_action('bulk_reminders', f'Sent {count} bulk reminders to defaulters', 'reminder', 0)
    flash(f"Sent {count} reminders to all defaulters!", "success")
    return redirect('/defaulters')


@app.route('/reminders')
@role_required('admin', 'warden')
def reminders():
    db = get_db(); cursor = db.cursor()
    cursor.execute("""SELECT r.id, s.name, s.phone, r.reminder_type, r.message, r.sent_at
        FROM reminders r JOIN students s ON r.student_id=s.id ORDER BY r.sent_at DESC""")
    data = cursor.fetchall()
    cursor.close(); db.close()
    return render_template('reminders.html', data=data)


# ==================== PAYMENT HISTORY (SIH) ====================

@app.route('/payment-history')
@role_required('admin', 'warden')
def payment_history():
    db = get_db(); cursor = db.cursor()
    cursor.execute("""SELECT ph.id, s.name, s.room_no, ph.amount, ph.method, ph.transaction_id, ph.created_at
        FROM payment_history ph JOIN students s ON ph.student_id=s.id ORDER BY ph.created_at DESC""")
    data = cursor.fetchall()
    cursor.execute("SELECT COALESCE(SUM(amount),0), COUNT(*) FROM payment_history")
    summary = cursor.fetchone()
    cursor.close(); db.close()
    return render_template('payment_history.html', data=data, summary=summary)


# ==================== AUDIT LOG (SIH) ====================

@app.route('/audit-log')
@role_required('admin')
def audit_log():
    db = get_db(); cursor = db.cursor()
    cursor.execute("""SELECT id, user_name, user_role, action, details, target_type, target_id, created_at
        FROM audit_log ORDER BY created_at DESC LIMIT 100""")
    logs = cursor.fetchall()
    cursor.close(); db.close()
    return render_template('audit_log.html', logs=logs)


# ==================== USER PROFILE ====================

@app.route('/profile', methods=['GET', 'POST'])
@login_required
def profile():
    db = get_db(); cursor = db.cursor()
    if request.method == 'POST':
        action = request.form.get('action')
        if action == 'update_profile':
            name = request.form['name']
            cursor.execute("UPDATE users SET name=%s WHERE id=%s", (name, session['user_id']))
            db.commit()
            session['user_name'] = name
            flash("Profile updated!", "success")
        elif action == 'change_password':
            current = request.form['current_password']
            new_pw = request.form['new_password']
            confirm_pw = request.form['confirm_password']
            cursor.execute("SELECT password FROM users WHERE id=%s", (session['user_id'],))
            stored = cursor.fetchone()[0]
            # Check current password
            pw_ok = False
            if stored.startswith('pbkdf2:') or stored.startswith('scrypt:'):
                pw_ok = check_password_hash(stored, current)
            else:
                pw_ok = (stored == current)
            if not pw_ok:
                flash("Current password is incorrect.", "error")
            elif new_pw != confirm_pw:
                flash("New passwords don't match.", "error")
            elif len(new_pw) < 6:
                flash("Password must be at least 6 characters.", "error")
            else:
                hashed = generate_password_hash(new_pw)
                cursor.execute("UPDATE users SET password=%s WHERE id=%s", (hashed, session['user_id']))
                db.commit()
                log_action('change_password', 'Password changed')
                flash("Password changed successfully!", "success")
        cursor.close(); db.close()
        return redirect('/profile')

    cursor.execute("SELECT name, email, role FROM users WHERE id=%s", (session['user_id'],))
    user = cursor.fetchone()
    cursor.close(); db.close()
    return render_template('profile.html', user=user)


# ==================== EXPORT (SIH) ====================

@app.route('/export/students')
@role_required('admin', 'warden')
def export_students():
    db = get_db(); cursor = db.cursor()
    cursor.execute("""SELECT s.id, s.name, s.phone, s.room_no, f.room_fee, f.mess_fee, f.gym_fee,
        f.donation, f.total, f.due_date, COALESCE(p.status,'N/A')
        FROM students s LEFT JOIN fees f ON s.id=f.student_id LEFT JOIN payments p ON s.id=p.student_id ORDER BY s.id""")
    data = cursor.fetchall()
    cursor.close(); db.close()

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(['ID', 'Name', 'Phone', 'Room', 'Room Fee', 'Mess Fee', 'Gym Fee', 'Donation', 'Total', 'Due Date', 'Status'])
    for row in data:
        writer.writerow(row)

    log_action('export_students', f'Exported {len(data)} student records as CSV')
    response = make_response(output.getvalue())
    response.headers['Content-Type'] = 'text/csv'
    response.headers['Content-Disposition'] = f'attachment; filename=students_export_{date.today()}.csv'
    return response


@app.route('/export/payments')
@role_required('admin', 'warden')
def export_payments():
    db = get_db(); cursor = db.cursor()
    cursor.execute("""SELECT ph.id, s.name, s.room_no, ph.amount, ph.method, ph.transaction_id, ph.created_at
        FROM payment_history ph JOIN students s ON ph.student_id=s.id ORDER BY ph.created_at DESC""")
    data = cursor.fetchall()
    cursor.close(); db.close()

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(['Txn ID', 'Student', 'Room', 'Amount', 'Method', 'Transaction Ref', 'Date'])
    for row in data:
        writer.writerow(row)

    log_action('export_payments', f'Exported {len(data)} payment records as CSV')
    response = make_response(output.getvalue())
    response.headers['Content-Type'] = 'text/csv'
    response.headers['Content-Disposition'] = f'attachment; filename=payments_export_{date.today()}.csv'
    return response


@app.route('/export/defaulters')
@role_required('admin', 'warden')
def export_defaulters():
    db = get_db(); cursor = db.cursor()
    cursor.execute("""SELECT s.id, s.name, s.phone, s.room_no, f.total, f.due_date,
        DATEDIFF(CURDATE(), f.due_date) as days_overdue
        FROM students s JOIN fees f ON s.id=f.student_id JOIN payments p ON s.id=p.student_id
        WHERE p.status='Pending' AND f.due_date < CURDATE() ORDER BY days_overdue DESC""")
    data = cursor.fetchall()
    cursor.close(); db.close()

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(['ID', 'Name', 'Phone', 'Room', 'Amount Due', 'Due Date', 'Days Overdue'])
    for row in data:
        writer.writerow(row)

    log_action('export_defaulters', f'Exported {len(data)} defaulter records as CSV')
    response = make_response(output.getvalue())
    response.headers['Content-Type'] = 'text/csv'
    response.headers['Content-Disposition'] = f'attachment; filename=defaulters_export_{date.today()}.csv'
    return response


# ==================== USER MANAGEMENT (Admin) ====================

@app.route('/users')
@role_required('admin')
def users_list():
    db = get_db(); cursor = db.cursor()
    cursor.execute("SELECT id, name, email, role FROM users ORDER BY id")
    users = cursor.fetchall()
    cursor.close(); db.close()
    return render_template('users.html', users=users)


@app.route('/users/update-role/<int:id>', methods=['POST'])
@role_required('admin')
def update_user_role(id):
    role = request.form['role']
    db = get_db(); cursor = db.cursor()
    cursor.execute("UPDATE users SET role=%s WHERE id=%s", (role, id))
    db.commit(); cursor.close(); db.close()
    log_action('update_role', f'Changed user #{id} role to {role}', 'user', id)
    flash(f"User role updated to {role}!", "success")
    return redirect('/users')


if __name__ == '__main__':
    app.run(debug=True)