const API_BASE = 'http://127.0.0.1:5000';
const API_URL = API_BASE + '/api';

console.log('Main.js loaded! API_URL:', API_URL);

function showTab(tab) {
    document.querySelectorAll('.tab-btn').forEach(btn => btn.classList.remove('active'));
    document.querySelectorAll('.tab-content').forEach(content => content.classList.remove('active'));
    
    if (tab === 'login') {
        document.querySelector('.tab-btn:first-child').classList.add('active');
        document.getElementById('login-tab').classList.add('active');
    } else {
        document.querySelector('.tab-btn:last-child').classList.add('active');
        document.getElementById('register-tab').classList.add('active');
    }
}

// تسجيل الدخول
const loginForm = document.getElementById('login-form');
if (loginForm) {
    loginForm.addEventListener('submit', async (e) => {
        e.preventDefault();
        const errorDiv = document.getElementById('login-error');
        errorDiv.textContent = 'جاري المعالجة...';
        
        const email = document.getElementById('login-email').value;
        const password = document.getElementById('login-password').value;
        
        try {
            const response = await fetch(API_URL + '/login', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                credentials: 'include',
                body: JSON.stringify({ email, password })
            });
            
            const data = await response.json();
            
            if (response.ok) {
                localStorage.setItem('user', JSON.stringify(data.user));
                errorDiv.className = 'success';
                errorDiv.textContent = 'تم تسجيل الدخول بنجاح! جاري التحويل...';
                
                setTimeout(() => {
                    if (data.user.role === 'student') {
                        window.location.href = API_BASE + '/student/request.html';
                    } else if (data.user.role === 'admin') {
                        window.location.href = API_BASE + '/admin/dashboard.html';
                    } else if (data.user.role === 'instructor') {
                        window.location.href = API_BASE + '/instructor/dashboard.html';
                    }
                }, 1000);
            } else {
                errorDiv.className = 'error';
                errorDiv.textContent = data.error || 'خطأ في تسجيل الدخول';
            }
        } catch (error) {
            errorDiv.className = 'error';
            errorDiv.textContent = 'خطأ في الاتصال: ' + error.message;
        }
    });
}

// إنشاء حساب
const registerForm = document.getElementById('register-form');
if (registerForm) {
    registerForm.addEventListener('submit', async (e) => {
        e.preventDefault();
        const errorDiv = document.getElementById('register-error');
        errorDiv.textContent = 'جاري المعالجة...';
        
        const name = document.getElementById('register-name').value;
        const email = document.getElementById('register-email').value;
        const password = document.getElementById('register-password').value;
        const confirm = document.getElementById('register-confirm').value;
        
        if (password !== confirm) {
            errorDiv.textContent = 'كلمات المرور غير متطابقة';
            return;
        }
        
        try {
            const response = await fetch(API_URL + '/register', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ name, email, password, role: 'student' })
            });
            
            const data = await response.json();
            
            if (response.ok) {
                errorDiv.className = 'success';
                errorDiv.textContent = '✅ تم إنشاء الحساب بنجاح! جاري التحويل...';
                setTimeout(() => {
                    window.location.href = API_BASE + '/student/request.html';
                }, 2000);
            } else {
                errorDiv.className = 'error';
                errorDiv.textContent = data.error || 'خطأ في إنشاء الحساب';
            }
        } catch (error) {
            errorDiv.className = 'error';
            errorDiv.textContent = 'خطأ في الاتصال: ' + error.message;
        }
    });
}