from flask import Flask, request, jsonify, session, send_from_directory, make_response
from flask_cors import CORS
import mysql.connector
from mysql.connector import Error
import bcrypt
import json
import os
import secrets
import string
from datetime import datetime
from config import Config
from functools import wraps
from flask import session, jsonify


app = Flask(__name__)
app.config.from_object(Config)
app.secret_key = Config.SECRET_KEY

app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'
app.config['SESSION_COOKIE_SECURE'] = True



CORS(app, supports_credentials=True, resources={r"/api/*": {"origins": "http://127.0.0.1:5000"}})

def get_db_connection():
    try:
        connection = mysql.connector.connect(
            host=app.config['MYSQL_HOST'],
            port=app.config.get('MYSQL_PORT', 3306),
            user=app.config['MYSQL_USER'],
            password=app.config['MYSQL_PASSWORD'],
            database=app.config['MYSQL_DATABASE']
        )
        return connection
    except Error as e:
        print(f"DB Error: {e}")
        return None


def generate_student_number(connection):
    """توليد رقم طالب فريد تلقائياً"""
    while True:
        # توليد رقم: سنة + 4 أرقام عشوائية
        year = datetime.now().year
        random_part = ''.join(secrets.choice(string.digits) for _ in range(4))
        student_number = f"{year}{random_part}"
        
        # التحقق من أنه غير موجود
        cursor = connection.cursor()
        cursor.execute("SELECT id FROM students WHERE student_number = %s", (student_number,))
        result = cursor.fetchone()
        cursor.close()
        
        if not result:
            return student_number


@app.route('/')
def serve_index():
    return send_from_directory('../frontend', 'index.html')

@app.route('/api/debug/session', methods=['GET'])
def debug_session():
    return jsonify({
        'session': dict(session)
    }), 200

@app.route('/<path:path>')
def serve_static(path):
    if os.path.exists('../frontend/' + path):
        return send_from_directory('../frontend', path)
    return jsonify({'error': 'Not Found'}), 404


@app.route('/api/register', methods=['POST', 'OPTIONS'])
def register():
    print("=== REGISTER REQUEST RECEIVED ===")
    
    if request.method == 'OPTIONS':
        return make_response('', 200)
    
    data = request.json
    print(f"Register data: {data}")
    
    name = data.get('name')
    email = data.get('email')
    password = data.get('password')
    role = data.get('role', 'student')
    
    if not all([name, email, password]):
        return jsonify({'error': 'جميع الحقول مطلوبة'}), 400
    
    connection = get_db_connection()
    if not connection:
        return jsonify({'error': 'خطأ في الخادم'}), 500
    
    cursor = connection.cursor()
    
    # التحقق من البريد الإلكتروني
    cursor.execute("SELECT id FROM users WHERE email = %s", (email,))
    if cursor.fetchone():
        cursor.close()
        connection.close()
        return jsonify({'error': 'البريد موجود مسبقًا'}), 409
    
    password_hash = bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')
    
    try:
        # إنشاء المستخدم
        cursor.execute(
            "INSERT INTO users (name, email, password_hash, role) VALUES (%s, %s, %s, %s)",
            (name, email, password_hash, role)
        )
        user_id = cursor.lastrowid
        
        if role == 'student':
            # توليد رقم طالب فريد
            student_number = generate_student_number(connection)
            
            # إنشاء سجل الطالب
            cursor.execute(
                """INSERT INTO students 
                   (user_id, program_id, student_number, email, first_name, father_name, mother_name, age, phone, certificate, grade, status) 
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                (user_id, 1, student_number, email, '', '', '', None, '', '', None, 'pending')
            )
            print(f"Student created with number: {student_number}")
        
        connection.commit()
        print(f"User created: {user_id}")
        cursor.close()
        connection.close()
        
        return jsonify({
            'message': 'تم إنشاء الحساب بنجاح', 
            'user_id': user_id,
            'role': role
        }), 201
        
    except Error as e:
        connection.rollback()
        cursor.close()
        connection.close()
        print(f"Error: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/login', methods=['POST'])
def login():
    data = request.json
    connection = get_db_connection()
    if not connection:
        return jsonify({'error': 'خطأ في الخادم'}), 500
    
    cursor = connection.cursor(dictionary=True)
    cursor.execute("SELECT * FROM users WHERE email = %s", (data.get('email'),))
    user = cursor.fetchone()
    
    if not user or not bcrypt.checkpw(data.get('password').encode('utf-8'), user['password_hash'].encode('utf-8')):
        cursor.close()
        connection.close()
        return jsonify({'error': 'البريد أو كلمة المرور غير صحيحة'}), 401
    
    session['user_id'] = user['id']
    session['role'] = user['role']
    
    # جلب رقم الطالب إذا كان طالب
    student_number = None
    if user['role'] == 'student':
        cursor.execute("SELECT student_number FROM students WHERE user_id = %s", (user['id'],))
        student = cursor.fetchone()
        if student:
            student_number = student['student_number']
    
    cursor.close()
    connection.close()
    
    response_data = {
        'message': 'تم تسجيل الدخول',
        'user': {
            'id': user['id'],
            'name': user['name'],
            'email': user['email'],
            'role': user['role']
        }
    }
    
    if student_number:
        response_data['user']['student_number'] = student_number
    
    return jsonify(response_data), 200
@app.route('/api/me', methods=['GET'])
def get_current_user():
    if 'user_id' not in session:
        return jsonify({'error': 'غير مسجل الدخول'}), 401
    
    connection = get_db_connection()
    if not connection:
        return jsonify({'error': 'خطأ في الخادم'}), 500
    
    cursor = connection.cursor(dictionary=True)
    cursor.execute(
        "SELECT id, name, email, role FROM users WHERE id = %s",
        (session['user_id'],)
    )
    user = cursor.fetchone()
    cursor.close()
    connection.close()
    
    if not user:
        return jsonify({'error': 'المستخدم غير موجود'}), 404
    
    return jsonify({'user': user}), 200
def require_role(allowed_roles):
    def decorator(f):
        @wraps(f)
        def wrapped(*args, **kwargs):
            if 'user_id' not in session:
                return jsonify({'error': 'يجب تسجيل الدخول'}), 401

            role = session.get('role')
            if role not in allowed_roles:
                return jsonify({'error': 'غير مصرح'}), 403

            return f(*args, **kwargs)
        return wrapped
    return decorator
@app.route('/api/admin/stats', methods=['GET'])
@require_role(['admin'])
def admin_stats():
    connection = get_db_connection()
    if not connection:
        return jsonify({'error': 'خطأ في الخادم'}), 500

    cursor = connection.cursor(dictionary=True)
    try:
        cursor.execute("SELECT COUNT(*) AS total_students FROM students")
        total_students = cursor.fetchone()['total_students']

        cursor.execute("SELECT COUNT(*) AS total_courses FROM courses")
        total_courses = cursor.fetchone()['total_courses']

        cursor.execute("SELECT COUNT(*) AS total_admins FROM users WHERE role = 'admin'")
        total_admins = cursor.fetchone()['total_admins']

        return jsonify({
            'total_students': total_students,
            'total_courses': total_courses,
            'total_admins': total_admins
        }), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500
    finally:
        cursor.close()
        connection.close()
@app.route('/api/student/data', methods=['GET'])
@require_role(['student'])
def get_student_data():
    connection = get_db_connection()
    if not connection:
        return jsonify({'error': 'خطأ في الخادم'}), 500
    
    user_id = session.get('user_id')
    
    cursor = connection.cursor(dictionary=True)
    
    # البحث في جدول students
    cursor.execute("""
        SELECT s.user_id, s.student_number, s.email, s.first_name, s.father_name, 
               s.mother_name, s.age, s.phone, s.certificate, s.grade, 
               s.program_id, s.status, p.name as program_name
        FROM students s
        LEFT JOIN programs p ON s.program_id = p.id
        WHERE s.user_id = %s
    """, (user_id,))
    
    student = cursor.fetchone()
    
    if student:
        result = {
            'has_data': True,
            'email': student['email'],
            'first_name': student['first_name'] or '',
            'father_name': student['father_name'] or '',
            'mother_name': student['mother_name'] or '',
            'age': student['age'],
            'phone': student['phone'] or '',
            'certificate': student['certificate'] or '',
            'grade': student['grade'],
            'program_id': student['program_id'],
            'program_name': student['program_name'] or '',
            'status': student['status'] or 'pending',
            'student_number': student['student_number']
        }
    else:
        result = {
            'has_data': False,
            'email': session.get('email', '')
        }
    
    cursor.close()
    connection.close()
    
    return jsonify(result), 200
@app.route('/api/student/request', methods=['POST'])
@require_role(['student'])
def submit_request():
    data = request.json
    connection = get_db_connection()
    if not connection:
        return jsonify({'error': 'خطأ في الخادم'}), 500
    
    user_id = session.get('user_id')
    
    first_name = data.get('first_name')
    father_name = data.get('father_name')
    mother_name = data.get('mother_name')
    age = data.get('age')
    phone = data.get('phone')
    certificate = data.get('certificate')
    grade = data.get('grade')
    program_id = data.get('program_id')
    
    # الحصول على بريد الطالب
    cursor = connection.cursor(dictionary=True)
    cursor.execute("SELECT email FROM users WHERE id = %s", (user_id,))
    user = cursor.fetchone()
    email = user['email']
    
    # الحصول على اسم البرنامج
    cursor.execute("SELECT name FROM programs WHERE id = %s", (program_id,))
    program = cursor.fetchone()
    program_name = program['name'] if program else ''
    
    cursor.close()
    
    try:
        cursor = connection.cursor()
        
        # التحقق من وجود سجل طالب
        cursor.execute("SELECT id FROM students WHERE user_id = %s", (user_id,))
        existing = cursor.fetchone()
        
        if existing:
            # تحديث السجل
            cursor.execute("""
                UPDATE students SET
                    first_name = %s, father_name = %s, mother_name = %s,
                    age = %s, phone = %s, certificate = %s, grade = %s,
                    program_id = %s, program_name = %s, status = 'pending'
                WHERE user_id = %s
            """, (first_name, father_name, mother_name, age, phone, certificate, grade, program_id, program_name, user_id))
        else:
            # إنشاء سجل جديد
            cursor.execute("""
                INSERT INTO students 
                (user_id, email, first_name, father_name, mother_name, age, phone, 
                 certificate, grade, program_id, program_name, status, student_number)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'pending', NULL)
            """, (user_id, email, first_name, father_name, mother_name, age, phone, certificate, grade, program_id, program_name))
        
        connection.commit()
        cursor.close()
        connection.close()
        
        return jsonify({'message': 'تم إرسال طلب القبول بنجاح'}), 200
    except Error as e:
        connection.rollback()
        cursor.close()
        connection.close()
        return jsonify({'error': str(e)}), 500
@app.route('/api/admin/approve/<int:student_id>', methods=['POST'])
@require_role(['admin'])
def approve_student(student_id):
    connection = get_db_connection()
    if not connection:
        return jsonify({'error': 'خطأ في الخادم'}), 500
    
    cursor = connection.cursor()
    try:
        cursor.execute("UPDATE students SET status = 'accepted' WHERE id = %s", (student_id,))
        connection.commit()
        cursor.close()
        connection.close()
        return jsonify({'message': 'تم قبول الطالب بنجاح'}), 200
    except Error as e:
        connection.rollback()
        cursor.close()
        connection.close()
        return jsonify({'error': str(e)}), 500
@app.route('/api/admin/reject/<int:student_id>', methods=['POST'])
@require_role(['admin'])
def reject_student(student_id):
    connection = get_db_connection()
    if not connection:
        return jsonify({'error': 'خطأ في الخادم'}), 500

    cursor = connection.cursor()

    try:
        # حذف الطلب/الحساب من قاعدة البيانات نهائيًا
        cursor.execute("DELETE FROM students WHERE id = %s", (student_id,))
        connection.commit()

        if cursor.rowcount == 0:
            return jsonify({'error': 'الطالب غير موجود'}), 404

        return jsonify({'message': 'تم رفض الطالب وحذف الحساب بنجاح'}), 200

    except Exception:
        connection.rollback()
        return jsonify({'error': 'حدث خطأ أثناء رفض الطالب وحذف الحساب'}), 500

    finally:
        cursor.close()
        connection.close()
@app.route('/api/admin/requests', methods=['GET'])
@require_role(['admin'])
def get_all_requests():
    connection = get_db_connection()
    if not connection:
        return jsonify({'error': 'خطأ في الخادم'}), 500
    
    cursor = connection.cursor(dictionary=True)
    cursor.execute("""
        SELECT s.id, s.user_id, s.email, s.first_name, s.father_name, s.mother_name, 
               s.age, s.phone, s.certificate, s.grade, s.program_id, s.status
        FROM students s WHERE s.status = 'pending' ORDER BY s.created_at DESC
    """)
    
    requests = cursor.fetchall()
    cursor.close()
    connection.close()
    return jsonify(requests), 200

@app.route('/api/student/data', methods=['GET'])
@require_role(['student'])
def get_student_data1():
    connection = get_db_connection()
    if not connection:
        return jsonify({'error': 'خطأ في الخادم'}), 500
    
    user_id = session.get('user_id')
    
    cursor = connection.cursor(dictionary=True)
    
    # البحث في جدول students (بدون program_name)
    cursor.execute("""
        SELECT s.user_id, s.student_number, s.email, s.first_name, s.father_name, 
               s.mother_name, s.age, s.phone, s.certificate, s.grade, 
               s.program_id, s.status
        FROM students s
        WHERE s.user_id = %s
    """, (user_id,))
    
    student = cursor.fetchone()
    
    if student and (student['first_name'] or student['status'] == 'pending'):
        result = {
            'has_data': True,
            'email': student['email'],
            'first_name': student['first_name'] or '',
            'father_name': student['father_name'] or '',
            'mother_name': student['mother_name'] or '',
            'age': student['age'],
            'phone': student['phone'] or '',
            'certificate': student['certificate'] or '',
            'grade': student['grade'],
            'program_id': student['program_id'],
            'program_name': '',  # program_name غير موجود
            'status': student['status'] or 'pending',
            'student_number': student['student_number']
        }
    else:
        result = {
            'has_data': False,
            'email': session.get('email', '')
        }
    
    cursor.close()
    connection.close()
    
    return jsonify(result), 200

@app.route('/api/admin/payments', methods=['GET'])
@require_role(['admin'])
def get_admin_payments():
    connection = get_db_connection()
    if not connection:
        return jsonify({'error': 'خطأ في الخادم'}), 500

    cursor = connection.cursor(dictionary=True)
    try:
        cursor.execute("""
            SELECT
                pr.id,
                pr.student_id,
                pr.total_amount,
                pr.payment_method,
                pr.status,
                pr.notes,
                pr.created_at,
                pr.reviewed_at,
                u.name AS student_name,
                u.email AS student_email
            FROM payment_requests pr
            JOIN users u ON pr.student_id = u.id
            ORDER BY pr.created_at DESC
        """)
        payments = cursor.fetchall()

        for payment in payments:
            cursor.execute("""
                SELECT course_id, course_name, course_price, exam_fee, line_total
                FROM payment_request_items
                WHERE payment_request_id = %s
            """, (payment['id'],))
            payment['items'] = cursor.fetchall()

        return jsonify(payments), 200

    except Exception as e:
        return jsonify({'error': str(e)}), 500

    finally:
        cursor.close()
        connection.close()

@app.route('/api/admin/payments/reject', methods=['POST'])
@require_role(['admin'])
def reject_payment():
    data = request.get_json(silent=True) or {}
    payment_request_id = data.get('payment_request_id')
    notes = data.get('notes', '')

    if not payment_request_id:
        return jsonify({'error': 'payment_request_id مطلوب'}), 400

    connection = get_db_connection()
    if not connection:
        return jsonify({'error': 'خطأ في الخادم'}), 500

    cursor = connection.cursor(dictionary=True)
    try:
        cursor.execute("""
            SELECT *
            FROM payment_requests
            WHERE id = %s
        """, (payment_request_id,))
        payment = cursor.fetchone()

        if not payment:
            return jsonify({'error': 'طلب الدفع غير موجود'}), 404

        if payment['status'] != 'pending':
            return jsonify({'error': 'تمت معالجة الطلب مسبقًا'}), 400

        cursor.execute("""
            UPDATE payment_requests
            SET status = 'rejected', notes = %s, reviewed_at = NOW(), reviewed_by = %s
            WHERE id = %s
        """, (notes, session['user_id'], payment_request_id))

        cursor.execute("""
            UPDATE enrollments
            SET payment_status = 'rejected',
                enrollment_status = 'rejected'
            WHERE payment_request_id = %s
        """, (payment_request_id,))

        connection.commit()
        return jsonify({'message': 'تم رفض الطلب'}), 200

    except Exception as e:
        connection.rollback()
        return jsonify({'error': str(e)}), 500

    finally:
        cursor.close()
        connection.close()

@app.route('/api/admin/payments/approve', methods=['POST'])
@require_role(['admin'])
def approve_payment():
    data = request.get_json(silent=True) or {}
    payment_request_id = data.get('payment_request_id')

    if not payment_request_id:
        return jsonify({'error': 'payment_request_id مطلوب'}), 400

    connection = get_db_connection()
    if not connection:
        return jsonify({'error': 'خطأ في الخادم'}), 500

    cursor = connection.cursor(dictionary=True)
    try:
        cursor.execute("""
            SELECT *
            FROM payment_requests
            WHERE id = %s
        """, (payment_request_id,))
        payment = cursor.fetchone()

        if not payment:
            return jsonify({'error': 'طلب الدفع غير موجود'}), 404

        if payment['status'] != 'pending':
            return jsonify({'error': 'تمت معالجة الطلب مسبقًا'}), 400

        cursor.execute("""
            UPDATE payment_requests
            SET status = 'approved', reviewed_at = NOW(), reviewed_by = %s
            WHERE id = %s
        """, (session['user_id'], payment_request_id))

        cursor.execute("""
            UPDATE enrollments
            SET payment_status = 'approved',
                enrollment_status = 'active'
            WHERE payment_request_id = %s
        """, (payment_request_id,))

        connection.commit()
        return jsonify({'message': 'تم قبول الطلب وتفعيل التسجيل'}), 200

    except Exception as e:
        connection.rollback()
        return jsonify({'error': str(e)}), 500

    finally:
        cursor.close()
        connection.close()


@app.route('/api/admin/students/<int:student_id>', methods=['DELETE'])
@require_role(['admin'])
def delete_student(student_id):
    connection = get_db_connection()
    if not connection:
        return jsonify({'error': 'خطأ في الخادم'}), 500
    
    cursor = connection.cursor()
    cursor.execute("DELETE FROM students WHERE id=%s", (student_id,))
    connection.commit()
    cursor.close()
    connection.close()
    
    return jsonify({'message': 'تم حذف الطالب بنجاح'}), 200


@app.route('/api/test', methods=['GET'])
def test():
    return jsonify({'message': 'Backend works!', 'status': 'ok'}), 200
@app.route('/api/admin/accepted-students', methods=['GET'])
@require_role(['admin'])
def get_accepted_students():
    connection = get_db_connection()
    if not connection:
        return jsonify({'error': 'خطأ في الخادم'}), 500
    
    program_id = request.args.get('program_id', type=int)
    search = request.args.get('search', '')
    
    cursor = connection.cursor(dictionary=True)
    
    query = """
        SELECT s.*, p.name as program_name
        FROM students s
        LEFT JOIN programs p ON s.program_id = p.id
        WHERE s.status = 'accepted'
    """
    params = []
    
    if program_id:
        query += " AND s.program_id = %s"
        params.append(program_id)
    
    if search:
        query += " AND (s.first_name LIKE %s OR s.father_name LIKE %s OR s.student_number LIKE %s)"
        search_param = f"%{search}%"
        params.extend([search_param, search_param, search_param])
    
    query += " ORDER BY s.created_at DESC"
    
    cursor.execute(query, tuple(params) if params else ())
    students = cursor.fetchall()
    cursor.close()
    connection.close()
    
    return jsonify(students), 200
# ==================== ENROLLMENT APIS ====================

# ==================== INSTRUCTOR APIS ====================

@app.route('/api/instructor/courses', methods=['GET'])
@require_role(['teacher'])
def get_instructor_courses():
    connection = get_db_connection()
    if not connection:
        return jsonify({'error': 'خطأ في الخادم'}), 500
    
    user_id = session.get('user_id')
    
    cursor = connection.cursor(dictionary=True)
    
    query = """
        SELECT c.id, c.code, c.name, c.program_id, p.name as program_name,
               COUNT(e.id) as students_count
        FROM courses c
        LEFT JOIN programs p ON c.program_id = p.program_id
        LEFT JOIN enrollments e ON c.id = e.course_id
        WHERE c.teacher_id = %s
        GROUP BY c.id
        ORDER BY c.name
    """
    
    cursor.execute(query, (user_id,))
    courses = cursor.fetchall()
    cursor.close()
    connection.close()
    
    return jsonify(courses), 200
@app.route('/api/course/<int:course_id>/students', methods=['GET'])
@require_role(['teacher'])
def get_course_students(course_id):
    connection = get_db_connection()
    if not connection:
        return jsonify({'error': 'خطأ في الخادم'}), 500

    user_id = session.get('user_id')
    if not user_id:
        connection.close()
        return jsonify({'error': 'غير مسجل دخول'}), 401

    cursor = connection.cursor(dictionary=True)

    try:
        cursor.execute(
            "SELECT id FROM courses WHERE id = %s AND teacher_id = %s",
            (course_id, user_id)
        )
        course = cursor.fetchone()

        if not course:
            return jsonify({'error': 'غير مصرح، هذا الكورس لا يخصك'}), 403

        query = """
            SELECT
                e.id,
                e.grade,
                e.exam_score,
                e.enrolled_at,
                u.id AS student_id,
                u.name,
                u.email,
                s.student_number,
                p.name AS program_name,
                c.program_id
            FROM enrollments e
            JOIN users u ON e.student_id = u.id
            LEFT JOIN students s ON u.id = s.user_id
            JOIN courses c ON e.course_id = c.id
            LEFT JOIN programs p ON c.program_id = p.id
            WHERE e.course_id = %s
            ORDER BY u.name
        """

        cursor.execute(query, (course_id,))
        students = cursor.fetchall()

        return jsonify(students), 200

    except Exception as e:
        return jsonify({'error': 'حدث خطأ أثناء جلب الطلاب', 'details': str(e)}), 500

    finally:
        cursor.close()
        connection.close()
@app.route('/api/student/profile', methods=['GET'])
@require_role(['student'])
def get_student_profile():
    connection = get_db_connection()
    if not connection:
        return jsonify({'error': 'خطأ في الخادم'}), 500

    user_id = session.get('user_id')
    cursor = connection.cursor(dictionary=True)

    try:
        cursor.execute("""
            SELECT 
                u.id, u.name, u.email, u.role,
                s.student_number, s.program_id, s.status,
                s.first_name, s.father_name, s.mother_name,
                s.age, s.phone, s.certificate, s.grade,
                p.name AS program_name
            FROM users u
            LEFT JOIN students s ON u.id = s.user_id
            LEFT JOIN programs p ON s.program_id = p.id
            WHERE u.id = %s
        """, (user_id,))

        user = cursor.fetchone()
        cursor.close()
        connection.close()

        if user:
            return jsonify(user), 200
        else:
            return jsonify({'error': 'طالب غير موجود'}), 404
    except Exception as e:
        cursor.close()
        connection.close()
        return jsonify({'error': str(e)}), 500
@app.route('/api/student/courses', methods=['GET'])
@require_role(['student'])
def get_available_courses():
    connection = get_db_connection()
    if not connection:
        return jsonify({'error': 'خطأ في الخادم'}), 500

    user_id = session.get('user_id')
    cursor = connection.cursor(dictionary=True)

    try:
        cursor.execute("""
            SELECT program_id
            FROM students
            WHERE user_id = %s
            LIMIT 1
        """, (user_id,))
        student = cursor.fetchone()

        if not student or not student.get('program_id'):
            return jsonify({'error': 'لم يتم تحديد برنامج للطالب'}), 400

        program_id = student['program_id']

        cursor.execute("""
            SELECT c.id, c.code, c.name, c.program_id, c.price, p.name as program_name
            FROM courses c
            LEFT JOIN programs p ON c.program_id = p.id
            WHERE c.program_id = %s
            AND c.id NOT IN (
                SELECT course_id FROM enrollments WHERE student_id = %s
            )
            ORDER BY c.name
        """, (program_id, user_id))

        courses = cursor.fetchall()
        return jsonify(courses), 200

    except Exception as e:
        return jsonify({'error': str(e)}), 500

    finally:
        cursor.close()
        connection.close()
@app.route('/api/student/enroll', methods=['POST'])
@require_role(['student'])
def enroll_course():
    data = request.get_json(silent=True) or {}
    connection = get_db_connection()
    if not connection:
        return jsonify({'error': 'خطأ في الخادم'}), 500

    user_id = session.get('user_id')
    course_id = data.get('course_id')

    if not course_id:
        return jsonify({'error': 'معرّف المادة مطلوب'}), 400

    cursor = connection.cursor(dictionary=True)

    try:
        cursor.execute("""
            SELECT c.id, c.name, c.price
            FROM courses c
            WHERE c.id = %s
        """, (course_id,))
        course = cursor.fetchone()

        if not course:
            return jsonify({'error': 'المادة غير موجودة'}), 404

        cursor.execute("""
            SELECT id
            FROM enrollments
            WHERE student_id = %s AND course_id = %s
        """, (user_id, course_id))
        if cursor.fetchone():
            return jsonify({'error': 'مسجل بالفعل في هذه المادة'}), 400

        exam_fee = 50
        course_price = float(course['price'] or 0)
        line_total = course_price + exam_fee

        cursor.execute("""
            INSERT INTO payment_requests (student_id, total_amount, payment_method, status)
            VALUES (%s, %s, %s, 'pending')
        """, (user_id, line_total, 'sham_cash'))
        payment_request_id = cursor.lastrowid

        cursor.execute("""
            INSERT INTO payment_request_items
            (payment_request_id, course_id, course_name, course_price, exam_fee, line_total)
            VALUES (%s, %s, %s, %s, %s, %s)
        """, (payment_request_id, course['id'], course['name'], course_price, exam_fee, line_total))

        cursor.execute("""
            INSERT INTO enrollments
            (student_id, course_id, payment_request_id, payment_status, enrollment_status)
            VALUES (%s, %s, %s, 'pending', 'pending')
        """, (user_id, course_id, payment_request_id))

        connection.commit()

        return jsonify({
            'message': 'تم إنشاء طلب الدفع بنجاح',
            'payment_request_id': payment_request_id,
            'course_name': course['name'],
            'total_amount': line_total
        }), 201

    except Error as e:
        connection.rollback()
        return jsonify({'error': str(e)}), 500

    finally:
        cursor.close()
        connection.close()
@app.route('/api/student/payment-request', methods=['POST'])
@require_role(['student'])
def create_payment_request():
    data = request.get_json(silent=True) or {}
    course_ids = data.get('course_ids', [])

    if not course_ids or not isinstance(course_ids, list):
        return jsonify({'error': 'يجب إرسال قائمة مواد'}), 400

@app.route('/api/student/payments', methods=['GET'])
@require_role(['student'])
def get_student_payments():
    connection = get_db_connection()
    if not connection:
        return jsonify({'error': 'خطأ في الخادم'}), 500

    cursor = connection.cursor(dictionary=True)
    try:
        user_id = session.get('user_id')

        cursor.execute("""
            SELECT id, total_amount, payment_method, status, created_at
            FROM payment_requests
            WHERE student_id = %s
            ORDER BY created_at DESC
        """, (user_id,))
        payments = cursor.fetchall()

        for payment in payments:
            cursor.execute("""
                SELECT course_id, course_name, course_price, exam_fee, line_total
                FROM payment_request_items
                WHERE payment_request_id = %s
            """, (payment['id'],))
            payment['items'] = cursor.fetchall()

        return jsonify(payments), 200

    except Exception as e:
        return jsonify({'error': str(e)}), 500

    finally:
        cursor.close()
        connection.close()

@app.route('/api/student/enrollments', methods=['GET'])
@require_role(['student'])
def get_student_enrollments():
    connection = get_db_connection()
    if not connection:
        return jsonify({'error': 'خطأ في الخادم'}), 500

    cursor = connection.cursor(dictionary=True)

    try:
        user_id = session.get('user_id')

        cursor.execute("""
            SELECT
                e.id,
                e.student_id,
                e.course_id,
                e.grade,
                e.exam_score,
                e.enrolled_at,
                c.code,
                c.name AS course_name,
                c.program_id,
                CASE WHEN ex.id IS NULL THEN 0 ELSE 1 END AS has_exam,
                CASE
                    WHEN EXISTS (
                        SELECT 1
                        FROM exam_results er
                        WHERE er.exam_id = ex.id
                          AND er.student_id = e.student_id
                    ) THEN 1
                    ELSE 0
                END AS already_submitted
            FROM enrollments e
            JOIN courses c ON e.course_id = c.id
            LEFT JOIN exams ex
                ON ex.course_id = c.id
               AND ex.is_published = 1
            WHERE e.student_id = %s
            ORDER BY e.enrolled_at DESC
        """, (user_id,))

        enrollments = cursor.fetchall()
        cursor.close()
        connection.close()
        return jsonify(enrollments), 200

    except Exception as e:
        cursor.close()
        connection.close()
        return jsonify({'error': str(e)}), 500
    
@app.route('/api/student/exam-status/<int:course_id>', methods=['GET'])
@require_role(['student'])
def get_exam_status(course_id):
    connection = get_db_connection()
    if not connection:
        return jsonify({'error': 'خطأ في الخادم'}), 500

    cursor = connection.cursor(dictionary=True)

    try:
        cursor.execute("""
            SELECT id
            FROM students
            WHERE user_id = %s
        """, (session['user_id'],))
        student = cursor.fetchone()

        if not student:
            cursor.close()
            connection.close()
            return jsonify({'error': 'لا يوجد سجل طالب'}), 400

        student_id = student['id']

        cursor.execute("""
            SELECT e.id
            FROM exams e
            WHERE e.course_id = %s AND e.is_published = 1
            ORDER BY e.id DESC
            LIMIT 1
        """, (course_id,))
        exam = cursor.fetchone()

        if not exam:
            cursor.close()
            connection.close()
            return jsonify({
                'has_exam': False,
                'already_submitted': False
            }), 200

        cursor.execute("""
            SELECT id
            FROM exam_results
            WHERE exam_id = %s AND student_id = %s
        """, (exam['id'], student_id))
        submitted = cursor.fetchone()

        cursor.close()
        connection.close()

        return jsonify({
            'has_exam': True,
            'already_submitted': submitted is not None,
            'exam_id': exam['id']
        }), 200

    except Exception as e:
        cursor.close()
        connection.close()
        return jsonify({'error': str(e)}), 500
@app.route('/api/admin/courses', methods=['GET'])
@require_role(['admin'])
def get_courses():
    connection = get_db_connection()
    if not connection:
        return jsonify({'error': 'خطأ في الخادم'}), 500

    program_id = request.args.get('program_id', type=int)
    cursor = connection.cursor(dictionary=True)

    query = """
        SELECT c.id, c.code, c.name, c.program_id, c.price, c.teacher_id, c.created_at,
               p.name as program_name
        FROM courses c
        LEFT JOIN programs p ON c.program_id = p.id
    """
    params = []

    if program_id:
        query += " WHERE c.program_id = %s"
        params.append(program_id)

    query += " ORDER BY c.id DESC"

    try:
        cursor.execute(query, tuple(params) if params else ())
        courses = cursor.fetchall()
        cursor.close()
        connection.close()
        return jsonify(courses), 200
    except Error as e:
        cursor.close()
        connection.close()
        print(f"Courses Error: {e}")
        return jsonify({'error': str(e)}), 500
@app.route('/api/admin/courses/add', methods=['POST'])
@require_role(['admin'])
def add_course():
    data = request.get_json() or {}
    connection = get_db_connection()
    if not connection:
        return jsonify({'error': 'خطأ في الخادم'}), 500

    code = data.get('code')
    name = data.get('name')
    program_id = data.get('program_id')
    price = data.get('price', 0)
    teacher_id = data.get('teacher_id')  # اختياري

    if not all([code, name, program_id]):
        return jsonify({'error': 'جميع الحقول المطلوبة مطلوبة (code, name, program_id)'}), 400

    cursor = connection.cursor()

    try:
        if teacher_id is None or teacher_id == '':
            teacher_id = None

        cursor.execute(
            """INSERT INTO courses (code, name, program_id, price, teacher_id)
            VALUES (%s, %s, %s, %s, %s)""",
            (code, name, program_id, price, teacher_id)
        )
        connection.commit()
        course_id = cursor.lastrowid
        cursor.close()
        connection.close()

        return jsonify({
            'message': 'تم إنشاء المادة بنجاح',
            'course_id': course_id
        }), 201

    except Error as e:
        connection.rollback()
        cursor.close()
        connection.close()
        print(f"Add Course Error: {e}")
        return jsonify({'error': str(e)}), 500
@app.route('/api/admin/courses/<int:course_id>', methods=['DELETE'])
@require_role(['admin'])
def delete_course(course_id):
    connection = get_db_connection()
    if not connection:
        return jsonify({'error': 'خطأ في الخادم'}), 500
    
    cursor = connection.cursor()
    
    try:
        cursor.execute("DELETE FROM enrollments WHERE course_id = %s", (course_id,))
        cursor.execute("DELETE FROM courses WHERE id = %s", (course_id,))
        connection.commit()
        cursor.close()
        connection.close()
        
        return jsonify({'message': 'تم حذف المادة بنجاح'}), 200
    except Error as e:
        connection.rollback()
        cursor.close()
        connection.close()
        return jsonify({'error': str(e)}), 500
@app.route('/api/admin/instructors/add', methods=['POST'])
@require_role(['admin'])
def add_instructor():
    data = request.get_json(silent=True) or {}
    connection = get_db_connection()
    if not connection:
        return jsonify({'error': 'خطأ في الخادم'}), 500

    name = data.get('name')
    email = data.get('email')
    password = data.get('password')
    course_ids = data.get('course_ids', [])

    if not all([name, email, password]):
        return jsonify({'error': 'الاسم والبريد وكلمة المرور مطلوبة'}), 400

    password_hash = bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')
    cursor = connection.cursor()
    try:
        cursor.execute(
            "INSERT INTO users (name, email, password_hash, role) VALUES (%s, %s, %s, %s)",
            (name, email, password_hash, 'teacher')
        )
        user_id = cursor.lastrowid

        for course_id in course_ids:
            cursor.execute(
                "UPDATE courses SET teacher_id = %s WHERE id = %s",
                (user_id, course_id)
            )

        connection.commit()
        return jsonify({'message': 'تم إنشاء حساب المدرس بنجاح', 'teacher_id': user_id}), 201
    except Exception as e:
        connection.rollback()
        return jsonify({'error': str(e)}), 500
    finally:
        cursor.close()
        connection.close()
@app.route('/api/admin/instructors', methods=['GET'])
@require_role(['admin'])
def get_instructors():
    connection = get_db_connection()
    if not connection:
        return jsonify({'error': 'خطأ في الخادم'}), 500

    cursor = connection.cursor(dictionary=True)
    try:
        cursor.execute("""
            SELECT u.id, u.name, u.email, u.role,
                   GROUP_CONCAT(c.code SEPARATOR ', ') AS courses
            FROM users u
            LEFT JOIN courses c ON u.id = c.teacher_id
            WHERE u.role = 'teacher'
            GROUP BY u.id, u.name, u.email, u.role
            ORDER BY u.name
        """)
        return jsonify(cursor.fetchall()), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500
    finally:
        cursor.close()
        connection.close()

@app.route('/api/teacher/exams', methods=['GET'])
@require_role(['teacher'])
def get_teacher_exams():
    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)
    
    cursor.execute("""
        SELECT e.*, c.name as course_name, c.code as course_code
        FROM exams e
        JOIN courses c ON e.course_id = c.id
        WHERE e.teacher_id = %s
        ORDER BY e.created_at DESC
    """, (session['user_id'],))
    
    exams = cursor.fetchall()
    cursor.close()
    connection.close()
    return jsonify(exams), 200

@app.route('/api/teacher/exam/<int:exam_id>', methods=['GET'])
@require_role(['teacher'])
def get_exam_details(exam_id):
    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)
    
    # Get exam
    cursor.execute("""
        SELECT * FROM exams WHERE id = %s AND teacher_id = %s
    """, (exam_id, session['user_id']))
    
    exam = cursor.fetchone()
    if not exam:
        return jsonify({'error': 'Exam not found'}), 404
    
    # Get questions
    cursor.execute("""
        SELECT * FROM exam_questions WHERE exam_id = %s ORDER BY order_num
    """, (exam_id,))
    
    questions = cursor.fetchall()
    
    # Convert options JSON to list
    for q in questions:
        if q['options']:
            q['options'] = json.loads(q['options'])
    
    exam['questions'] = questions
    
    cursor.close()
    connection.close()
    return jsonify(exam), 200
@app.route('/api/teacher/exam', methods=['POST'])
@require_role(['teacher'])
def create_exam():
    data = request.json
    course_id = data.get('course_id')
    title = data.get('title')
    duration = data.get('duration_minutes', 60)
    total_marks = data.get('total_marks', 100)

    connection = get_db_connection()
    cursor = connection.cursor()

    try:
        cursor.execute("DELETE FROM exam_questions WHERE exam_id IN (SELECT id FROM exams WHERE course_id = %s)", (course_id,))
        cursor.execute("DELETE FROM exams WHERE course_id = %s", (course_id,))

        cursor.execute("""
            INSERT INTO exams (course_id, teacher_id, title, duration_minutes, total_marks)
            VALUES (%s, %s, %s, %s, %s)
        """, (course_id, session['user_id'], title, duration, total_marks))

        exam_id = cursor.lastrowid

        questions = data.get('questions', [])
        for i, q in enumerate(questions):
            options_json = json.dumps(q['options']) if q.get('options') else None
            cursor.execute("""
                INSERT INTO exam_questions (exam_id, question_text, question_type, options, correct_answer, marks, order_num)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
            """, (exam_id, q['text'], q['type'], options_json, q['correct'], q.get('marks', 1), i))

        connection.commit()
        cursor.close()
        connection.close()

        return jsonify({'message': 'تم إنشاء الامتحان بنجاح', 'exam_id': exam_id}), 201

    except Exception as e:
        connection.rollback()
        cursor.close()
        connection.close()
        return jsonify({'error': str(e)}), 500
    
@app.route('/api/teacher/exam/<int:exam_id>/publish', methods=['POST'])
@require_role(['teacher'])
def publish_exam(exam_id):
    connection = get_db_connection()
    cursor = connection.cursor()
    
    try:
        cursor.execute("""
            UPDATE exams SET is_published = TRUE, published_at = NOW()
            WHERE id = %s AND teacher_id = %s
        """, (exam_id, session['user_id']))
        
        connection.commit()
        cursor.close()
        connection.close()
        
        return jsonify({'message': 'تم نشر الامتحان بنجاح'}), 200
    except Exception as e:
        connection.rollback()
        cursor.close()
        connection.close()
        return jsonify({'error': str(e)}), 500

@app.route('/api/teacher/exam/<int:exam_id>/results', methods=['GET'])
@require_role(['teacher'])
def get_exam_results(exam_id):
    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)
    
    cursor.execute("""
        SELECT er.*, u.name as student_name, u.email as student_email
        FROM exam_results er
        JOIN users u ON er.student_id = u.id
        WHERE er.exam_id = %s
        ORDER BY er.submitted_at DESC
    """, (exam_id,))
    
    results = cursor.fetchall()
    cursor.close()
    connection.close()
    return jsonify(results), 200
@app.route('/api/student/enrolled-courses', methods=['GET'])
@require_role(['student'])
def get_student_enrolled_courses():
    connection = get_db_connection()
    if not connection:
        return jsonify({'error': 'خطأ في الخادم'}), 500

    cursor = connection.cursor(dictionary=True)
    try:
        cursor.execute("""
            SELECT c.*, u.name as teacher_name
            FROM courses c
            JOIN enrollments e ON c.id = e.course_id
            LEFT JOIN users u ON c.teacher_id = u.id
            WHERE e.student_id = %s AND e.enrollment_status = 'active'
        """, (session['user_id'],))

        courses = cursor.fetchall()
        return jsonify(courses), 200

    except Exception as e:
        return jsonify({'error': str(e)}), 500

    finally:
        cursor.close()
        connection.close()
@app.route('/api/course/<int:course_id>/exam', methods=['GET'])
@require_role(['student'])
def get_course_exam(course_id):
    connection = get_db_connection()
    if not connection:
        return jsonify({'error': 'خطأ في الخادم'}), 500

    cursor = connection.cursor(dictionary=True)

    try:
        cursor.execute("""
            SELECT id, course_id, title, duration_minutes, total_marks
            FROM exams
            WHERE course_id = %s AND is_published = 1
            ORDER BY id DESC
            LIMIT 1
        """, (course_id,))
        exam = cursor.fetchone()

        if not exam:
            cursor.close()
            connection.close()
            return jsonify({'error': 'لا يوجد امتحان متاح حالياً'}), 404

        cursor.execute("""
            SELECT id, question_text, question_type, options, marks, order_num
            FROM exam_questions
            WHERE exam_id = %s
            ORDER BY order_num ASC
        """, (exam['id'],))
        questions = cursor.fetchall()

        for q in questions:
            if q.get('options') and isinstance(q['options'], str):
                try:
                    q['options'] = json.loads(q['options'])
                except:
                    pass

        exam['questions'] = questions

        cursor.close()
        connection.close()
        return jsonify(exam), 200

    except Exception as e:
        cursor.close()
        connection.close()
        return jsonify({'error': str(e)}), 500    @app.route('/api/debug/exam-results-count', methods=['GET'])
@require_role(['student'])
def debug_exam_results_count():
    connection = get_db_connection()
    if not connection:
        return jsonify({'error': 'خطأ في الخادم'}), 500

    cursor = connection.cursor(dictionary=True)

    try:
        cursor.execute("SELECT COUNT(*) AS total_results FROM exam_results")
        total_results = cursor.fetchone()

        cursor.execute("""
            SELECT COUNT(*) AS student_results
            FROM exam_results
            WHERE student_id = (
                SELECT id FROM students WHERE user_id = %s
            )
        """, (session.get('user_id'),))
        student_results = cursor.fetchone()

        cursor.execute("""
            SELECT er.id, er.exam_id, er.student_id, er.score, er.submitted_at
            FROM exam_results er
            ORDER BY er.submitted_at DESC
            LIMIT 10
        """)
        sample_results = cursor.fetchall()

        cursor.close()
        connection.close()

        return jsonify({
            'total_results': total_results['total_results'],
            'student_results': student_results['student_results'],
            'sample_results': sample_results
        }), 200

    except Exception as e:
        cursor.close()
        connection.close()
        return jsonify({'error': str(e)}), 500
@app.route('/api/student/exam-results', methods=['GET'])
@require_role(['student'])
def get_student_exam_results():
    connection = get_db_connection()
    if not connection:
        return jsonify({'error': 'خطأ في الخادم'}), 500

    cursor = connection.cursor(dictionary=True)

    try:
        user_id = session.get('user_id')

        cursor.execute("""
            SELECT id
            FROM students
            WHERE user_id = %s
        """, (user_id,))
        student = cursor.fetchone()

        if not student:
            cursor.close()
            connection.close()
            return jsonify({'error': 'لا يوجد سجل طالب'}), 400

        student_id = student['id']

        cursor.execute("""
            SELECT
                er.id,
                er.exam_id,
                er.student_id,
                er.score,
                er.submitted_at,
                ex.title AS exam_title,
                ex.total_marks,
                c.id AS course_id,
                c.code,
                c.name AS course_name
            FROM exam_results er
            JOIN exams ex ON er.exam_id = ex.id
            JOIN courses c ON ex.course_id = c.id
            WHERE er.student_id = %s
            ORDER BY er.submitted_at DESC
        """, (student_id,))

        results = cursor.fetchall()

        cursor.close()
        connection.close()
        return jsonify(results), 200

    except Exception as e:
        cursor.close()
        connection.close()
        return jsonify({'error': str(e)}), 500
@app.route('/api/exam/<int:exam_id>/submit', methods=['POST'])
@require_role(['student'])
def submit_exam(exam_id):
    data = request.json or {}
    answers = data.get('answers', [])
    question_times = data.get('question_times', {})
    proctoring = data.get('proctoring', {})

    connection = get_db_connection()
    if not connection:
        return jsonify({'error': 'خطأ في الخادم'}), 500

    cursor = connection.cursor(dictionary=True)

    try:
        cursor.execute("""
            SELECT id, course_id, total_marks
            FROM exams
            WHERE id = %s
        """, (exam_id,))
        exam = cursor.fetchone()

        if not exam:
            cursor.close()
            connection.close()
            return jsonify({'error': 'الامتحان غير موجود'}), 404

        cursor.execute("""
            SELECT id
            FROM students
            WHERE user_id = %s
        """, (session['user_id'],))
        student_row = cursor.fetchone()

        if not student_row:
            cursor.close()
            connection.close()
            return jsonify({'error': 'لا يوجد سجل طالب مرتبط بهذا المستخدم'}), 400

        student_id = student_row['id']

        cursor.execute("""
            SELECT id
            FROM exam_results
            WHERE exam_id = %s AND student_id = %s
        """, (exam_id, student_id))
        if cursor.fetchone():
            cursor.close()
            connection.close()
            return jsonify({'error': 'لقد قدمت هذا الامتحان مسبقًا'}), 400

        cursor.execute("""
            SELECT id, correct_answer, marks
            FROM exam_questions
            WHERE exam_id = %s
            ORDER BY order_num
        """, (exam_id,))
        questions = cursor.fetchall()
        question_map = {q['id']: q for q in questions}

        score = 0
        total_answer_time_seconds = 0

        for a in answers:
            try:
                qid = int(a.get('question_id'))
            except:
                continue

            student_answer = str(a.get('answer', '')).strip()
            q = question_map.get(qid)
            if not q:
                continue

            correct_answer = str(q.get('correct_answer', '')).strip()
            q_marks = q.get('marks') or 1
            is_correct = student_answer == correct_answer

            if is_correct:
                score += q_marks

            cursor.execute("""
                INSERT INTO exam_answers (
                    exam_id, student_id, question_id, student_answer, is_correct
                )
                VALUES (%s, %s, %s, %s, %s)
            """, (exam_id, student_id, qid, student_answer, is_correct))

        for v in question_times.values():
            try:
                total_answer_time_seconds += int(v)
            except:
                pass

        total_marks = exam.get('total_marks') or sum((q.get('marks') or 1) for q in questions) or 100
        percentage = (score / total_marks) * 100 if total_marks else 0

        copy_count = int(proctoring.get('copy_count', 0) or 0)
        paste_count = int(proctoring.get('paste_count', 0) or 0)
        cut_count = int(proctoring.get('cut_count', 0) or 0)
        tab_switch_count = int(proctoring.get('tab_switch_count', 0) or 0)
        window_blur_count = int(proctoring.get('window_blur_count', 0) or 0)
        fullscreen_exit_count = int(proctoring.get('fullscreen_exit_count', 0) or 0)

        total_violations = (
            copy_count + paste_count + cut_count +
            tab_switch_count + window_blur_count + fullscreen_exit_count
        )

        if total_violations > 30:
            warning_level = 3
            status = 'flagged'
        elif total_violations > 15:
            warning_level = 2
            status = 'flagged'
        elif total_violations >= 5:
            warning_level = 1
            status = 'submitted'
        else:
            warning_level = 0
            status = 'submitted'

        cursor.execute("""
            INSERT INTO exam_results (exam_id, student_id, score)
            VALUES (%s, %s, %s)
        """, (exam_id, student_id, score))

        cursor.execute("""
            UPDATE enrollments
            SET exam_score = %s
            WHERE student_id = %s AND course_id = %s
        """, (score, student_id, exam['course_id']))

        cursor.execute("""
            SELECT id
            FROM exam_proctoring_sessions
            WHERE exam_id = %s AND student_id = %s
            ORDER BY id DESC
            LIMIT 1
        """, (exam_id, student_id))
        session_row = cursor.fetchone()

        if session_row:
            session_id = session_row['id']

            cursor.execute("""
                UPDATE exam_proctoring_sessions
                SET submitted_at = NOW(3),
                    copy_count = %s,
                    paste_count = %s,
                    cut_count = %s,
                    tab_switch_count = %s,
                    window_blur_count = %s,
                    fullscreen_exit_count = %s,
                    warning_level = %s,
                    total_answer_time_seconds = %s,
                    status = %s
                WHERE id = %s
            """, (
                copy_count, paste_count, cut_count, tab_switch_count,
                window_blur_count, fullscreen_exit_count, warning_level,
                total_answer_time_seconds, status, session_id
            ))

            cursor.execute("""
                INSERT INTO exam_proctoring_events (
                    session_id, exam_id, student_id, event_type, question_id, event_value
                )
                VALUES (%s, %s, %s, 'exam_submitted', NULL, %s)
            """, (session_id, exam_id, student_id, str(total_answer_time_seconds)))

        connection.commit()
        cursor.close()
        connection.close()

        return jsonify({
            'message': 'تم تسليم الامتحان بنجاح',
            'score': score,
            'total_marks': total_marks,
            'percentage': percentage
        }), 200

    except Exception as e:
        connection.rollback()
        cursor.close()
        connection.close()
        return jsonify({'error': str(e)}), 500

@app.route('/api/admin/proctoring/reports', methods=['GET'], strict_slashes=False)
@require_role(['admin'])
def get_proctoring_reports():
    exam_id = request.args.get('exam_id')
    warning_level = request.args.get('warning_level')

    connection = get_db_connection()
    if not connection:
        return jsonify({'error': 'خطأ في الخادم'}), 500

    cursor = connection.cursor(dictionary=True)

    try:
        query = """
            SELECT
                s.id AS session_id,
                s.exam_id,
                s.student_id,
                s.copy_count,
                s.paste_count,
                s.cut_count,
                s.tab_switch_count,
                s.window_blur_count,
                s.fullscreen_exit_count,
                s.warning_level,
                s.total_answer_time_seconds,
                s.last_violation_at,
                e.title AS exam_title,
                c.name AS course_name,
                u.name AS student_name
            FROM exam_proctoring_sessions s
            JOIN exams e ON s.exam_id = e.id
            JOIN courses c ON e.course_id = c.id
            JOIN students st ON s.student_id = st.id
            JOIN users u ON st.user_id = u.id
            WHERE 1=1
        """
        params = []

        if exam_id:
            query += " AND s.exam_id = %s"
            params.append(exam_id)

        if warning_level is not None and warning_level != '':
            query += " AND s.warning_level = %s"
            params.append(warning_level)

        query += " ORDER BY s.id DESC"

        cursor.execute(query, tuple(params))
        reports = cursor.fetchall()

        total_sessions = len(reports)
        flagged_sessions = len([r for r in reports if int(r.get('warning_level') or 0) >= 2])
        total_violations = sum(
            int(r.get('copy_count') or 0) +
            int(r.get('paste_count') or 0) +
            int(r.get('cut_count') or 0) +
            int(r.get('tab_switch_count') or 0) +
            int(r.get('window_blur_count') or 0) +
            int(r.get('fullscreen_exit_count') or 0)
            for r in reports
        )
        avg_answer_time = int(sum(int(r.get('total_answer_time_seconds') or 0) for r in reports) / len(reports)) if reports else 0

        cursor.close()
        connection.close()

        return jsonify({
            'summary': {
                'total_sessions': total_sessions,
                'flagged_sessions': flagged_sessions,
                'total_violations': total_violations,
                'avg_answer_time': avg_answer_time
            },
            'reports': reports
        }), 200

    except Exception as e:
        connection.rollback()
        cursor.close()
        connection.close()
        return jsonify({'error': str(e)}), 500
    
@app.route('/api/teacher/exam/<int:exam_id>', methods=['DELETE'])
@require_role(['teacher'])
def delete_exam(exam_id):
    connection = get_db_connection()
    if not connection:
        return jsonify({'error': 'خطأ في الخادم'}), 500

    cursor = connection.cursor(dictionary=True)

    try:
        cursor.execute("""
            SELECT id, course_id
            FROM exams
            WHERE id = %s
        """, (exam_id,))
        exam = cursor.fetchone()

        if not exam:
            cursor.close()
            connection.close()
            return jsonify({'error': 'الامتحان غير موجود'}), 404

        cursor.execute("DELETE FROM exam_proctoring_events WHERE exam_id = %s", (exam_id,))
        cursor.execute("DELETE FROM exam_proctoring_sessions WHERE exam_id = %s", (exam_id,))
        cursor.execute("DELETE FROM exam_answers WHERE exam_id = %s", (exam_id,))
        cursor.execute("DELETE FROM exam_results WHERE exam_id = %s", (exam_id,))
        cursor.execute("DELETE FROM exam_questions WHERE exam_id = %s", (exam_id,))
        cursor.execute("DELETE FROM exams WHERE id = %s", (exam_id,))

        connection.commit()
        cursor.close()
        connection.close()

        return jsonify({'message': 'تم حذف الامتحان بنجاح'}), 200

    except Exception as e:
        connection.rollback()
        cursor.close()
        connection.close()
        return jsonify({'error': str(e)}), 500   
 
@app.route('/api/exam/proctoring/start', methods=['POST'])
@require_role(['student'])
def start_exam_proctoring_session():
    data = request.json or {}
    exam_id = data.get('exam_id')

    if not exam_id:
        return jsonify({'error': 'exam_id مطلوب'}), 400

    connection = get_db_connection()
    if not connection:
        return jsonify({'error': 'خطأ في الخادم'}), 500

    cursor = connection.cursor(dictionary=True)

    try:
        cursor.execute("""
            SELECT id
            FROM students
            WHERE user_id = %s
        """, (session['user_id'],))
        student = cursor.fetchone()

        if not student:
            cursor.close()
            connection.close()
            return jsonify({'error': 'لا يوجد سجل طالب'}), 400

        student_id = student['id']

        cursor.execute("""
            SELECT id
            FROM exam_proctoring_sessions
            WHERE exam_id = %s AND student_id = %s AND status = 'active'
            ORDER BY id DESC
            LIMIT 1
        """, (exam_id, student_id))
        existing = cursor.fetchone()

        if existing:
            cursor.close()
            connection.close()
            return jsonify({
                'message': 'جلسة مراقبة موجودة مسبقًا',
                'session_id': existing['id']
            }), 200

        cursor.execute("""
            INSERT INTO exam_proctoring_sessions (
                exam_id, student_id, started_at, status, warning_level
            )
            VALUES (%s, %s, NOW(3), 'active', 0)
        """, (exam_id, student_id))

        session_id = cursor.lastrowid

        cursor.execute("""
            INSERT INTO exam_proctoring_events (
                session_id, exam_id, student_id, event_type, event_value
            )
            VALUES (%s, %s, %s, 'exam_started', 'session_started')
        """, (session_id, exam_id, student_id))

        connection.commit()
        cursor.close()
        connection.close()

        return jsonify({
            'message': 'تم بدء جلسة المراقبة',
            'session_id': session_id
        }), 200

    except Exception as e:
        connection.rollback()
        cursor.close()
        connection.close()
        return jsonify({'error': str(e)}), 500
    
@app.route('/api/exam/proctoring/event', methods=['POST'])
@require_role(['student'])
def add_exam_proctoring_event():
    data = request.json or {}

    session_id = data.get('session_id')
    exam_id = data.get('exam_id')
    event_type = data.get('event_type')
    question_id = data.get('question_id')
    event_value = data.get('event_value')

    if not session_id or not exam_id or not event_type:
        return jsonify({'error': 'بيانات ناقصة'}), 400

    allowed_events = [
        'copy',
        'paste',
        'cut',
        'tab_hidden',
        'tab_visible',
        'window_blur',
        'window_focus',
        'fullscreen_exit',
        'answer_selected',
        'exam_started',
        'exam_submitted'
    ]

    if event_type not in allowed_events:
        return jsonify({'error': 'event_type غير صالح'}), 400

    connection = get_db_connection()
    if not connection:
        return jsonify({'error': 'خطأ في الخادم'}), 500

    cursor = connection.cursor(dictionary=True)

    try:
        cursor.execute("""
            SELECT id
            FROM students
            WHERE user_id = %s
        """, (session['user_id'],))
        student = cursor.fetchone()

        if not student:
            cursor.close()
            connection.close()
            return jsonify({'error': 'لا يوجد سجل طالب'}), 400

        student_id = student['id']

        cursor.execute("""
            SELECT id, copy_count, paste_count, cut_count,
                   tab_switch_count, window_blur_count, fullscreen_exit_count,
                   warning_level
            FROM exam_proctoring_sessions
            WHERE id = %s AND exam_id = %s AND student_id = %s
            LIMIT 1
        """, (session_id, exam_id, student_id))
        proctor = cursor.fetchone()

        if not proctor:
            cursor.close()
            connection.close()
            return jsonify({'error': 'جلسة المراقبة غير موجودة'}), 404

        cursor.execute("""
            INSERT INTO exam_proctoring_events (
                session_id, exam_id, student_id, event_type, question_id, event_value, created_at
            )
            VALUES (%s, %s, %s, %s, %s, %s, NOW(3))
        """, (session_id, exam_id, student_id, event_type, question_id, event_value))

        updates = {
            'copy': 'copy_count',
            'paste': 'paste_count',
            'cut': 'cut_count',
            'tab_hidden': 'tab_switch_count',
            'window_blur': 'window_blur_count',
            'fullscreen_exit': 'fullscreen_exit_count'
        }

        if event_type in updates:
            column = updates[event_type]
            cursor.execute(f"""
                UPDATE exam_proctoring_sessions
                SET {column} = {column} + 1,
                    last_event_at = NOW(3)
                WHERE id = %s
            """, (session_id,))

            cursor.execute("""
                SELECT
                    copy_count, paste_count, cut_count,
                    tab_switch_count, window_blur_count, fullscreen_exit_count
                FROM exam_proctoring_sessions
                WHERE id = %s
            """, (session_id,))
            row = cursor.fetchone()

            total_violations = (
                row['copy_count'] +
                row['paste_count'] +
                row['cut_count'] +
                row['tab_switch_count'] +
                row['window_blur_count'] +
                row['fullscreen_exit_count']
            )

            if total_violations >= 5:
                warning_level = 3
            elif total_violations >= 3:
                warning_level = 2
            elif total_violations >= 1:
                warning_level = 1
            else:
                warning_level = 0

            cursor.execute("""
                UPDATE exam_proctoring_sessions
                SET warning_level = %s,
                    last_violation_at = NOW(3),
                    first_violation_at = COALESCE(first_violation_at, NOW(3))
                WHERE id = %s
            """, (warning_level, session_id))

        else:
            cursor.execute("""
                UPDATE exam_proctoring_sessions
                SET last_event_at = NOW(3)
                WHERE id = %s
            """, (session_id,))

        connection.commit()
        cursor.close()
        connection.close()

        return jsonify({'message': 'تم تسجيل الحدث'}), 200

    except Exception as e:
        connection.rollback()
        cursor.close()
        connection.close()
        return jsonify({'error': str(e)}), 500



@app.route('/api/teacher/courses', methods=['GET'])
@require_role(['teacher'])
def get_teacher_courses():
    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)
    
    cursor.execute("""
        SELECT c.*, 
               (SELECT COUNT(*) FROM enrollments WHERE course_id = c.id) as enrolled_count
        FROM courses c
        WHERE c.teacher_id = %s
        ORDER BY c.name
    """, (session['user_id'],))
    
    courses = cursor.fetchall()
    cursor.close()
    connection.close()
    return jsonify(courses), 200

@app.route('/api/course/<int:course_id>/exam/results', methods=['GET'])
@require_role(['teacher'])
def get_course_exam_results(course_id):
    connection = get_db_connection()
    if not connection:
        return jsonify({'error': 'خطأ في الخادم'}), 500

    cursor = connection.cursor(dictionary=True)

    try:
        cursor.execute(
            "SELECT id FROM courses WHERE id = %s AND teacher_id = %s",
            (course_id, session['user_id'])
        )
        if not cursor.fetchone():
            return jsonify({'error': 'Unauthorized'}), 403

        cursor.execute("""
            SELECT id
            FROM exams
            WHERE course_id = %s AND teacher_id = %s
            ORDER BY published_at DESC
            LIMIT 1
        """, (course_id, session['user_id']))
        exam = cursor.fetchone()

        if not exam:
            return jsonify({'error': 'No exam found'}), 404

        cursor.execute("""
            SELECT
                er.id,
                er.exam_id,
                er.student_id,
                er.score,
                er.submitted_at,
                s.id AS student_row_id,
                s.user_id AS student_user_id,
                s.first_name,
                s.father_name,
                s.email AS student_email,
                u.name AS user_name,
                u.email AS user_email
            FROM exam_results er
            JOIN students s ON er.student_id = s.user_id
            JOIN users u ON s.user_id = u.id
            WHERE er.exam_id = %s
            ORDER BY er.submitted_at DESC
        """, (exam['id'],))

        results = cursor.fetchall()

        formatted = []
        for r in results:
            full_name = r.get('user_name') or r.get('first_name') or 'غير محدد'
            formatted.append({
                'student_id': r['student_id'],
                'student_name': full_name,
                'student_email': r.get('student_email') or r.get('user_email') or '-',
                'score': float(r['score']) if r['score'] is not None else None,
                'total_marks': 100,
                'percentage': float(r['score']) if r['score'] is not None else None,
                'submitted_at': r['submitted_at']
            })

        return jsonify(formatted), 200

    except Exception as e:
        return jsonify({'error': str(e)}), 500

    finally:
        cursor.close()
        connection.close()
@app.route('/api/course/<int:course_id>/exam/results/simple', methods=['GET'])
@require_role(['teacher'])
def get_course_exam_results_simple(course_id):
    connection = get_db_connection()
    if not connection:
        return jsonify({'error': 'خطأ في الخادم'}), 500

    cursor = connection.cursor(dictionary=True)

    try:
        cursor.execute("""
            SELECT
                er.id,
                er.exam_id,
                er.student_id,
                er.score,
                er.submitted_at,
                u.name AS student_name,
                u.email AS student_email
            FROM exam_results er
            JOIN users u ON er.student_id = u.id
            WHERE er.exam_id IN (
                SELECT id
                FROM exams
                WHERE course_id = %s AND teacher_id = %s
            )
            ORDER BY er.submitted_at DESC
        """, (course_id, session['user_id']))

        results = cursor.fetchall()
        return jsonify(results), 200

    except Exception as e:
        return jsonify({'error': str(e)}), 500

    finally:
        cursor.close()
        connection.close()        

if __name__ == '__main__':
    app.run(debug=True, port=5000)