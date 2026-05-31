import os

class Config:
    MYSQL_HOST = '127.0.0.1'
    MYSQL_PORT = 8889  # Port MAMP الافتراضي
    MYSQL_USER = 'root'
    MYSQL_PASSWORD = 'root'
    MYSQL_DATABASE = 'university_system'
    SECRET_KEY = os.urandom(24).hex()
    JWT_SECRET_KEY = os.urandom(24).hex()