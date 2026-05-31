from flask import Flask, request, jsonify, session, send_from_directory, make_response
from flask_cors import CORS
import mysql.connector
from mysql.connector import Error
import bcrypt
import os
import secrets
import string
from datetime import datetime
from config import Config


app = Flask(__name__)
app.config.from_object(Config)
app.secret_key = Config.SECRET_KEY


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
        def wrapped(*args, **kwargs):
            if 'user_id' not in session:
                return jsonify({'error': 'يجب تسجيل الدخول'}), 401
            if session['role'] not in allowed_roles:
                return jsonify({'error': 'غير مصرح'}), 403
            return f(*args, **kwargs)
        wrapped.__name__ = f.__name__
        return wrapped
    return decorator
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
    
    @app.route('/api/admin/approve/<int:request_id>', methods=['POST'])
    @require_role(['admin'])
    def approve_student(request_id):
        connection = get_db_connection()
    if not connection:
        return jsonify({'error': 'خطأ في الخادم'}), 500
    
    cursor = connection.cursor()
    
    try:
        cursor.execute("SELECT * FROM registration_requests WHERE id = %s", (request_id,))
        request_data = cursor.fetchone()
        
        if not request_data:
            cursor.close()
            connection.close()
            return jsonify({'error': 'الطلب غير موجود'}), 404
        
        # توليد رقم جامعي
        cursor.execute("SELECT MAX(student_number) as max_num FROM users WHERE student_number LIKE '1000%'")
        result = cursor.fetchone()
        max_num = result[0] if result[0] else 10000
        new_number = max_num + 1
        
        # الحصول على program_id من program_name
        program_name = request_data[7]  # program_name
        cursor.execute("SELECT id FROM programs WHERE name = %s", (program_name,))
        program_result = cursor.fetchone()
        program_id = program_result[0] if program_result else 1
        
        password_hash = bcrypt.hashpw(request_data[2].encode('utf-8'), bcrypt.gensalt()).decode('utf-8')
        
        cursor.execute(
            """INSERT INTO users (name, email, password_hash, role, student_number, program_id, program_name, 
               first_name, father_name, mother_name, age, phone, education, grade) 
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
            (
                request_data[1],  # name
                request_data[2],  # email
                password_hash,
                'student',
                str(new_number),
                program_id,
                program_name,
                request_data[8] or None,  # first_name
                request_data[9] or None,  # father_name
                request_data[10] or None,  # mother_name
                request_data[11] or None,  # age
                request_data[12] or None,  # phone
                request_data[13] or None,  # education
                request_data[14] or None   # grade
            )
        )
        
        cursor.execute(
            "UPDATE registration_requests SET status = 'accepted', student_number = %s WHERE id = %s",
            (str(new_number), request_id)
        )
        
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
    cursor.execute("UPDATE students SET status='rejected' WHERE id=%s", (student_id,))
    connection.commit()
    cursor.close()
    connection.close()
    
    return jsonify({'message': 'تم رفض الطالب'}), 200


@app.route('/api/admin/requests', methods=['GET'])
@require_role(['admin'])
def get_all_requests():
    connection = get_db_connection()
    if not connection:
        return jsonify({'error': 'خطأ في الخادم'}), 500
    
    cursor = connection.cursor(dictionary=True)
    cursor.execute("""
        SELECT s.*, p.name as program_name
        FROM students s
        LEFT JOIN programs p ON s.program_id = p.id
        ORDER BY s.created_at DESC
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

@app.route('/api/student/enrollments', methods=['GET'])
@require_role(['student'])
def get_student_enrollments():
    connection = get_db_connection()
    if not connection:
        return jsonify({'error': 'خطأ في الخادم'}), 500
    
    user_id = session.get('user_id')
    
    cursor = connection.cursor(dictionary=True)
    
    query = """
        SELECT e.id, e.grade, e.exam_score, e.enrolled_at,
               c.id as course_id, c.code, c.name as course_name, c.program_id
        FROM enrollments e
        JOIN courses c ON e.course_id = c.id
        WHERE e.student_id = %s
        ORDER BY e.enrolled_at DESC
    """
    
    cursor.execute(query, (user_id,))
    enrollments = cursor.fetchall()
    cursor.close()
    connection.close()
    
    return jsonify(enrollments), 200


@app.route('/api/student/courses', methods=['GET'])
@require_role(['student'])
def get_available_courses():
    connection = get_db_connection()
    if not connection:
        return jsonify({'error': 'خطأ في الخادم'}), 500
    
    user_id = session.get('user_id')
    
    cursor = connection.cursor(dictionary=True)
    
    # الحصول على برنامج الطالب
    cursor.execute("SELECT program_id FROM users WHERE id = %s", (user_id,))
    user = cursor.fetchone()
    
    if not user or not user['program_id']:
        cursor.close()
        connection.close()
        return jsonify({'error': 'لم يتم تحديد برنامج للطالب'}), 400
    
    program_id = user['program_id']
    
    # المواد المتاحة (التي لم يسجل فيها الطالب بعد)
    query = """
        SELECT c.id, c.code, c.name, c.program_id, p.name as program_name
        FROM courses c
        LEFT JOIN programs p ON c.program_id = p.program_id
        WHERE c.program_id = %s
        AND c.id NOT IN (
            SELECT course_id FROM enrollments WHERE student_id = %s
        )
        ORDER BY c.name
    """
    
    cursor.execute(query, (program_id, user_id))
    courses = cursor.fetchall()
    cursor.close()
    connection.close()
    
    return jsonify(courses), 200


@app.route('/api/student/enroll', methods=['POST'])
@require_role(['student'])
def enroll_course():
    data = request.json
    connection = get_db_connection()
    if not connection:
        return jsonify({'error': 'خطأ في الخادم'}), 500
    
    user_id = session.get('user_id')
    course_id = data.get('course_id')
    
    if not course_id:
        return jsonify({'error': 'معرّف المادة مطلوب'}), 400
    
    cursor = connection.cursor()
    
    try:
        cursor.execute(
            "INSERT INTO enrollments (student_id, course_id) VALUES (%s, %s)",
            (user_id, course_id)
        )
        connection.commit()
        cursor.close()
        connection.close()
        
        return jsonify({'message': 'تم التسجيل في المادة بنجاح'}), 201
    except Error as e:
        connection.rollback()
        cursor.close()
        connection.close()
        if 'Duplicate' in str(e):
            return jsonify({'error': 'مسجل بالفعل في هذه المادة'}), 400
        return jsonify({'error': str(e)}), 500


# ==================== INSTRUCTOR APIS ====================

@app.route('/api/instructor/courses', methods=['GET'])
@require_role(['instructor'])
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
        WHERE c.instructor_id = %s
        GROUP BY c.id
        ORDER BY c.name
    """
    
    cursor.execute(query, (user_id,))
    courses = cursor.fetchall()
    cursor.close()
    connection.close()
    
    return jsonify(courses), 200


@app.route('/api/instructor/courses/<int:course_id>/students', methods=['GET'])
@require_role(['instructor'])
def get_course_students(course_id):
    connection = get_db_connection()
    if not connection:
        return jsonify({'error': 'خطأ في الخادم'}), 500
    
    user_id = session.get('user_id')
    
    cursor = connection.cursor(dictionary=True)
    
    # التحقق أن المادة للمدرس
    cursor.execute("SELECT id FROM courses WHERE id = %s AND instructor_id = %s", (course_id, user_id))
    if not cursor.fetchone():
        cursor.close()
        connection.close()
        return jsonify({'error': 'غير مصرح'}), 403
    
    query = """
        SELECT e.id, e.grade, e.exam_score, e.enrolled_at,
               u.id as student_id, u.name, u.email, u.student_number
        FROM enrollments e
        JOIN users u ON e.student_id = u.id
        WHERE e.course_id = %s
        ORDER BY u.name
    """
    
    cursor.execute(query, (course_id,))
    students = cursor.fetchall()
    cursor.close()
    connection.close()
    
    return jsonify(students), 200

@app.route('/api/student/profile', methods=['GET'])
@require_role(['student'])
def get_student_profile():
    connection = get_db_connection()
    if not connection:
        return jsonify({'error': 'خطأ في الخادم'}), 500
    
    user_id = session.get('user_id')
    
    cursor = connection.cursor(dictionary=True)
    
    cursor.execute("""
        SELECT id, name, email, role, student_number, program_id,
               first_name, father_name, mother_name, age, phone,
               education, grade, program_name
        FROM users
        WHERE id = %s
    """, (user_id,))
    
    user = cursor.fetchone()
    cursor.close()
    connection.close()
    
    if user:
        return jsonify(user), 200
    else:
        return jsonify({'error': 'طالب غير موجود'}), 404
@app.route('/api/admin/courses', methods=['GET'])
@require_role(['admin'])
def get_courses():
    connection = get_db_connection()
    if not connection:
        return jsonify({'error': 'خطأ في الخادم'}), 500
    
    program_id = request.args.get('program_id', type=int)
    
    cursor = connection.cursor(dictionary=True)
    
    query = """
        SELECT c.id, c.code, c.name, c.program_id, c.instructor_id, c.created_at,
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
    data = request.json
    connection = get_db_connection()
    if not connection:
        return jsonify({'error': 'خطأ في الخادم'}), 500
    
    code = data.get('code')
    name = data.get('name')
    program_id = data.get('program_id')
    instructor_id = data.get('instructor_id')  # اختياري
    
    if not all([code, name, program_id]):
        return jsonify({'error': 'جميع الحقول المطلوبة مطلوبة (code, name, program_id)'}), 400
    
    cursor = connection.cursor()
    
    try:
        # إذا instructor_id غير موجود، نضع NULL
        if instructor_id is None or instructor_id == '':
            instructor_id = None
        
        cursor.execute(
            """INSERT INTO courses (code, name, program_id, instructor_id) 
               VALUES (%s, %s, %s, %s)""",
            (code, name, program_id, instructor_id)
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


@app.route('/api/admin/instructors', methods=['GET'])
@require_role(['admin'])
def get_instructors():
    connection = get_db_connection()
    if not connection:
        return jsonify({'error': 'خطأ في الخادم'}), 500
    
    cursor = connection.cursor(dictionary=True)
    
    query = """
        SELECT u.id, u.name, u.email, u.role,
               GROUP_CONCAT(c.code SEPARATOR ', ') as courses
        FROM users u
        LEFT JOIN courses c ON u.id = c.instructor_id
        WHERE u.role = 'instructor'
        GROUP BY u.id
        ORDER BY u.name
    """
    
    try:
        cursor.execute(query)
        instructors = cursor.fetchall()
        cursor.close()
        connection.close()
        return jsonify(instructors), 200
    except Error as e:
        cursor.close()
        connection.close()
        print(f"Instructors Error: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/admin/instructors/add', methods=['POST'])
@require_role(['admin'])
def add_instructor():
    data = request.json
    connection = get_db_connection()
    if not connection:
        return jsonify({'error': 'خطأ في الخادم'}), 500
    
    name = data.get('name')
    email = data.get('email')
    password = data.get('password')
    course_ids = data.get('course_ids', [])
    
    if not all([name, email, password]):
        return jsonify({'error': 'الاسم والبريد وكلمة المرور مطلوبة'}), 400
    
    import bcrypt
    
    password_hash = bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')
    
    cursor = connection.cursor()
    
    try:
        cursor.execute(
            "INSERT INTO users (name, email, password_hash, role) VALUES (%s, %s, %s, %s)",
            (name, email, password_hash, 'instructor')
        )
        user_id = cursor.lastrowid
        
        if course_ids:
            for course_id in course_ids:
                cursor.execute(
                    "UPDATE courses SET instructor_id = %s WHERE id = %s",
                    (user_id, course_id)
                )
        
        connection.commit()
        cursor.close()
        connection.close()
        
        return jsonify({
            'message': 'تم إنشاء حساب المدرس بنجاح',
            'instructor_id': user_id
        }), 201
    except Error as e:
        connection.rollback()
        cursor.close()
        connection.close()
        print(f"Add Instructor Error: {e}")
        return jsonify({'error': str(e)}), 500


if __name__ == '__main__':
    app.run(debug=True, port=5000)