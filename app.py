from flask import Flask, request, render_template, session, flash, redirect, url_for
import mariadb
import sys
from datetime import datetime, date, timedelta
import os
from werkzeug.utils import secure_filename
import json
from decimal import Decimal
from functools import wraps
import time

# ========== ФУНКЦИЯ ДЛЯ ОБНОВЛЕНИЯ ПРОСМОТРОВ ==========
def increment_views(content_id):
    """Увеличить счетчик просмотров для контента"""
    if content_id:
        try:
            query = "UPDATE Content_unit SET views_count = views_count + 1 WHERE ID_content = %s"
            execute_query(query, (content_id,), commit=True)
        except Exception as e:
            print(f"Ошибка при обновлении просмотров: {e}")
app = Flask(__name__, template_folder='templates')
app.secret_key = 'селочайка2025секретныйключ'
# ========== НАСТРОЙКИ ДЛЯ КОРРЕКТНОГО ОТОБРАЖЕНИЯ КИРИЛЛИЦЫ ==========
app.config['JSON_AS_ASCII'] = False
app.config['JSON_SORT_KEYS'] = False
app.config['JSONIFY_PRETTYPRINT_REGULAR'] = True
@app.after_request
def add_no_cache_headers(response):
    if request.path.startswith('/api/'):
        response.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
        response.headers['Pragma'] = 'no-cache'
        response.headers['Expires'] = '0'
    return response
# ========== КОНФИГУРАЦИЯ СЕССИЙ ==========
app.config['SESSION_COOKIE_NAME'] = 'selochayka_session'
app.config['SESSION_COOKIE_HTTPONLY'] = True
app.config['SESSION_COOKIE_SECURE'] = False  # True для HTTPS
app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'
app.config['PERMANENT_SESSION_LIFETIME'] = timedelta(hours=24)
# ========== ДЕКОРАТОРЫ ДЛЯ ПРОВЕРКИ ПРАВ ==========
def login_required(f):
    """Декоратор для проверки авторизации"""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            if request.is_json:
                return json_response({'error': 'Требуется авторизация'}, 401)
            flash('Требуется авторизация', 'error')
            return redirect(url_for('login_page'))
        return f(*args, **kwargs)
    return decorated_function
def admin_required(f):
    """Декоратор для проверки прав администратора"""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            if request.is_json:
                return json_response({'error': 'Требуется авторизация'}, 401)
            flash('Требуется авторизация', 'error')
            return redirect(url_for('login_page'))
        if not session.get('is_admin', False):
            if request.is_json:
                return json_response({'error': 'Требуются права администратора'}, 403)
            flash('Требуются права администратора', 'error')
            return redirect(url_for('index'))
        return f(*args, **kwargs)
    return decorated_function
def guest_allowed(f):
    """Декоратор, позволяющий доступ гостям и авторизованным пользователям"""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        return f(*args, **kwargs)
    return decorated_function
def user_required(f):
    """Декоратор для проверки, что пользователь авторизован (не гость)"""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            if request.is_json:
                return json_response({'error': 'Требуется авторизация'}, 401)
            flash('Требуется авторизация', 'error')
            return redirect(url_for('login_page'))
        return f(*args, **kwargs)
    return decorated_function
# ========== ФУНКЦИИ ДЛЯ ПРОВЕРКИ ПРАВ ДОСТУПА ==========
def is_admin():
    """Проверка, является ли пользователь администратором"""
    return session.get('is_admin', False)
def is_logged_in():
    """Проверка, авторизован ли пользователь"""
    return 'user_id' in session
def get_current_user_id():
    """Получить ID текущего пользователя"""
    return session.get('user_id')
def can_edit_content(content_id):
    """Проверка, может ли пользователь редактировать контент"""
    if not is_logged_in():
        return False
    if is_admin():
        return True
    # Для обычного пользователя проверяем, является ли он автором
    user_id = get_current_user_id()
    query = "SELECT FK_authore, Content_type FROM Content_unit WHERE ID_content = %s"
    content = execute_query(query, (content_id,), fetch_one=True)
    if content and content['FK_authore'] == user_id:
        # Обычные пользователи могут редактировать ТОЛЬКО свои объявления
        if content['Content_type'] == 'announcement':
            return True
    return False
def can_delete_content(content_id):
    """Проверка, может ли пользователь удалять контент"""
    return can_edit_content(content_id)
def can_edit_announcement(announcement_id):
    """Проверка, может ли пользователь редактировать объявление"""
    if not is_logged_in():
        return False
    if is_admin():
        return True
    # Для обычного пользователя проверяем, является ли он автором объявления
    user_id = get_current_user_id()
    query = """
    SELECT c.FK_authore 
    FROM Announcements a
    JOIN Content_unit c ON a.FK_content = c.ID_content
    WHERE a.ID_announcement = %s
    """
    announcement = execute_query(query, (announcement_id,), fetch_one=True)
    if announcement and announcement['FK_authore'] == user_id:
        return True
    return False
def can_delete_announcement(announcement_id):
    """Проверка, может ли пользователь удалять объявление"""
    return can_edit_announcement(announcement_id)
def can_edit_forum_post(post_id):
    """Проверка, может ли пользователь редактировать сообщение на форуме"""
    if not is_logged_in():
        return False
    if is_admin():
        return True
    return False
def can_delete_forum_post(post_id):
    """Проверка, может ли пользователь удалять сообщение на форуме"""
    return can_edit_forum_post(post_id)
# ========== НАСТРОЙКИ КЕША ==========
class ServerCache:
    def __init__(self, default_timeout=1200):
        self.cache = {}
        self.default_timeout = default_timeout
        self.hits = 0
        self.misses = 0
        self.evictions = 0

    def get(self, key):
        if key in self.cache:
            data, expiry = self.cache[key]
            if time.time() < expiry:
                self.hits += 1
                return data
            else:
                del self.cache[key]
                self.evictions += 1
        self.misses += 1
        return None

    def set(self, key, value, timeout=None):
        if timeout is None:
            timeout = self.default_timeout
        expiry = time.time() + timeout
        self.cache[key] = (value, expiry)

    def delete(self, key):
        if key in self.cache:
            del self.cache[key]
            return True
        return False

    def clear(self):
        self.cache.clear()
        print("🗑️ Весь кеш очищен")

    def _cleanup(self):
        current_time = time.time()
        keys_to_delete = []
        for key, (_, expiry) in self.cache.items():
            if current_time > expiry:
                keys_to_delete.append(key)
        for key in keys_to_delete:
            del self.cache[key]
            self.evictions += 1

    def get_stats(self):
        self._cleanup()
        return {
            'size': len(self.cache),
            'hits': self.hits,
            'misses': self.misses,
            'hit_rate': self.hits / max(1, (self.hits + self.misses)) * 100,
            'evictions': self.evictions,
            'default_timeout': self.default_timeout
        }

    def invalidate_pattern(self, pattern):
        """Инвалидировать ключи по паттерну"""
        keys_to_delete = [key for key in self.cache.keys() if pattern in key]
        for key in keys_to_delete:
            self.delete(key)
        if keys_to_delete:
            print(f"🗑️ Инвалидировано {len(keys_to_delete)} ключей по паттерну: {pattern}")
        return len(keys_to_delete)


# Создаем глобальный экземпляр кеша
cache = ServerCache(default_timeout=1200)


# Декоратор для кеширования
def cached(timeout=None, key_prefix=None):
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            if key_prefix:
                cache_key = key_prefix
            else:
                cache_key = f"{f.__module__}.{f.__name__}:{str(args)}:{str(kwargs)}"

            cached_result = cache.get(cache_key)
            if cached_result is not None:
                print(f"[CACHE HIT] {cache_key}")
                return cached_result

            print(f"[CACHE MISS] {cache_key}")
            result = f(*args, **kwargs)
            cache.set(cache_key, result, timeout)
            return result

        return decorated_function

    return decorator


# Декоратор для инвалидации кеша (УЛУЧШЕННЫЙ)
# Декоратор для инвалидации кеша (исправленный)
def invalidate_cache(*patterns):
    """Декоратор для инвалидации кеша после изменений (поддерживает несколько паттернов)"""
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            result = f(*args, **kwargs)
            for pattern in patterns:
                invalidated = cache.invalidate_pattern(pattern)
                print(f"[CACHE INVALIDATED] {invalidated} entries for pattern: {pattern}")
            return result
        return decorated_function
    return decorator
# ========== ФУНКЦИЯ ДЛЯ ПОЛУЧЕНИЯ СТАТИСТИКИ ==========
@cached(timeout=300)  # 5 минут для статистики
def get_stats_dict():
    """Получить статистику как словарь"""
    try:
        # Получаем количество новостей
        news_query = "SELECT COUNT(*) as total_news FROM News"
        news_result = execute_query(news_query, fetch_one=True)
        total_news = news_result['total_news'] if news_result else 0
        # Получаем количество предстоящих событий
        events_query = """
        SELECT COUNT(*) as upcoming_events 
        FROM Event_announcements 
        WHERE Event_datetime >= NOW()
        """
        events_result = execute_query(events_query, fetch_one=True)
        upcoming_events = events_result['upcoming_events'] if events_result else 0

        # Получаем количество активных объявлений
        announcements_query = """
        SELECT COUNT(*) as active_announcements 
        FROM Announcements 
        WHERE Event_date >= CURDATE()
        """
        announcements_result = execute_query(announcements_query, fetch_one=True)
        active_announcements = announcements_result['active_announcements'] if announcements_result else 0
        return {
            'total_news': total_news,
            'upcoming_events': upcoming_events,
            'active_announcements': active_announcements
        }
    except Exception as e:
        print(f"Ошибка получения статистики как словаря: {e}")
        return {
            'total_news': 0,
            'upcoming_events': 0,
            'active_announcements': 0
        }
class UniversalEncoder(json.JSONEncoder):
    """Кастомный JSON encoder для обработки всех специальных типов"""
    def default(self, obj):
        # Обработка Decimal
        if isinstance(obj, Decimal):
            return float(obj)
        # Обработка datetime
        if isinstance(obj, datetime):
            return obj.isoformat()
        # Обработка date
        if isinstance(obj, date):
            return obj.isoformat()
        # Обработка bytes (если есть бинарные данные)
        if isinstance(obj, bytes):
            return obj.decode('utf-8', errors='ignore')
        # Обработка set
        if isinstance(obj, set):
            return list(obj)
        return super().default(obj)
app.json_encoder = UniversalEncoder
# Конфигурация подключения к MariaDB с кодировкой
DB_CONFIG = {
    'host': '95.104.225.67',
    'port': 3306,
    'user': 'US_411_14',
    'password': '9JISn',
    'database': 'DB_411_14',
    'autocommit': True
}
# Настройки для загрузки файлов
UPLOAD_FOLDER = 'static/uploads'
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'pdf', 'mp4', 'mp3'}
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER
def get_db_connection():
    """Создает подключение к базе данных"""
    try:
        conn = mariadb.connect(
            host=DB_CONFIG['host'],
            port=DB_CONFIG['port'],
            user=DB_CONFIG['user'],
            password=DB_CONFIG['password'],
            database=DB_CONFIG['database'],
            autocommit=DB_CONFIG['autocommit']
        )
        # Устанавливаем кодировку после подключения
        cursor = conn.cursor()
        try:
            cursor.execute("SET NAMES 'utf8mb4'")
            cursor.execute("SET CHARACTER SET 'utf8mb4'")
            cursor.execute("SET character_set_connection = 'utf8mb4'")
        except:
            pass  # Игнорируем ошибки установки кодировки
        finally:
            cursor.close()
        return conn
    except mariadb.Error as e:
        print(f"Ошибка подключения к базе данных: {e}")
        return None
def execute_query(query, params=None, fetch_one=False, fetch_all=False, commit=True, return_lastrowid=False):
    """Выполняет SQL запрос и возвращает результат как словарь"""
    conn = get_db_connection()
    if not conn:
        print(" Не удалось подключиться к базе данных")
        return None
    cursor = conn.cursor()
    try:
        if params:
            # MariaDB использует ? вместо %s
            query = query.replace("%s", "?")

            print(f" Выполняем запрос с параметрами:")
            print(f"   Запрос: {query}")
            print(f"   Параметры: {params}")
            cursor.execute(query, params)
        else:
            print(f" Выполняем запрос: {query[:200]}...")
            cursor.execute(query)
        if fetch_one:
            row = cursor.fetchone()
            if row:
                column_names = [desc[0] for desc in cursor.description]
                result = dict(zip(column_names, row))
            else:
                result = None
        elif fetch_all:
            rows = cursor.fetchall()
            if rows:
                column_names = [desc[0] for desc in cursor.description]
                result = [dict(zip(column_names, row)) for row in rows]
            else:
                result = []
        elif return_lastrowid:
            result = cursor.lastrowid
            print(f" cursor.lastrowid = {result}")
            # Если lastrowid = 0, пробуем получить через LAST_INSERT_ID()
            if result == 0:
                try:
                    cursor.execute("SELECT LAST_INSERT_ID()")
                    last_id_result = cursor.fetchone()
                    if last_id_result and last_id_result[0]:
                        result = last_id_result[0]
                        print(f" Использован LAST_INSERT_ID() = {result}")
                except:
                    pass
        else:
            result = cursor.rowcount
        if commit:
            conn.commit()
        return result
    except mariadb.Error as e:
        print(f" Ошибка выполнения запроса: {e}")
        print(f" Запрос: {query}")
        print(f" Параметры: {params}")
        conn.rollback()
        return None
    finally:
        cursor.close()
        conn.close()
def allowed_file(filename):
    """Проверка разрешенных расширений файлов"""
    return '.' in filename and \
        filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS
def json_response(data, status=200):
    """Функция для возврата JSON с правильной кодировкой кириллицы"""
    try:
        response = app.response_class(
            response=json.dumps(data, ensure_ascii=False, indent=2, cls=UniversalEncoder),
            status=status,
            mimetype='application/json; charset=utf-8'
        )
        return response
    except Exception as e:
        print(f"Ошибка сериализации JSON: {e}")
        # Резервный вариант с default=str
        try:
            response = app.response_class(
                response=json.dumps(data, ensure_ascii=False, indent=2, default=str),
                status=status,
                mimetype='application/json; charset=utf-8'
            )
            return response
        except Exception as e2:
            print(f"Критическая ошибка сериализации: {e2}")
            return json_response({'error': 'JSON serialization error'}, 500)

# ========== АУТЕНТИФИКАЦИЯ И РЕГИСТРАЦИЯ ==========
@app.route('/api/register', methods=['POST'])
def register():
    """Регистрация нового пользователя"""
    try:
        data = request.get_json()

        required_fields = ['username', 'email', 'password']
        if not all(field in data for field in required_fields):
            return json_response({'error': 'Missing required fields'}, 400)

        # Проверяем, существует ли пользователь с таким именем или email
        check_query = "SELECT ID_users FROM Users WHERE Username = %s OR Email = %s"
        existing_user = execute_query(check_query, (data['username'], data['email']), fetch_one=True)
        if existing_user:
            return json_response({'error': 'Пользователь с таким именем или email уже существует'}, 409)

        hashed_password = data['password']
        # Создаем пользователя (по умолчанию не администратор)
        query = """
        INSERT INTO Users (Username, Password, Email, Is_administrator, Registration_date)
        VALUES (%s, %s, %s, 0, NOW())
        """
        user_id = execute_query(query, (
            data['username'],
            hashed_password,
            data['email']
        ), commit=True, return_lastrowid=True)

        if user_id:
            return json_response({
                'message': 'Пользователь успешно зарегистрирован',
                'user_id': user_id
            }), 201
        else:
            return json_response({'error': 'Ошибка при регистрации'}, 500)

    except Exception as e:
        print(f"Ошибка регистрации: {e}")
        return json_response({'error': str(e)}, 500)

@app.route('/api/login', methods=['POST'])
def login():
    """Вход пользователя"""
    try:
        data = request.get_json()

        required_fields = ['username', 'password']
        if not all(field in data for field in required_fields):
            return json_response({'error': 'Missing required fields'}, 400)
        # Ищем пользователя
        query = "SELECT ID_users, Password, Is_administrator FROM Users WHERE Username = %s"
        user = execute_query(query, (data['username'],), fetch_one=True)
        if not user:
            return json_response({'error': 'Неверное имя пользователя или пароль'}, 401)
        # Проверяем пароль
        hashed_password = data['password']
        if user['Password'] != hashed_password:
            return json_response({'error': 'Неверное имя пользователя или пароль'}, 401)
        # Создаем сессию
        session['user_id'] = user['ID_users']
        session['username'] = data['username']
        session['is_admin'] = bool(user['Is_administrator'])
        session.permanent = True
        return json_response({
            'message': 'Вход выполнен успешно',
            'user_id': user['ID_users'],
            'username': data['username'],
            'is_admin': bool(user['Is_administrator'])
        })
    except Exception as e:
        print(f"Ошибка входа: {e}")
        return json_response({'error': str(e)}, 500)

@app.route('/api/logout', methods=['POST'])
def logout():
    """Выход пользователя"""
    try:
        # Очищаем сессию
        session.clear()
        return json_response({'message': 'Выход выполнен успешно'})
    except Exception as e:
        return json_response({'error': str(e)}, 500)

@app.route('/api/current_user', methods=['GET'])
def get_current_user():
    """Получить информацию о текущем пользователе"""
    try:
        if 'user_id' not in session:
            return json_response({'authenticated': False})
        return json_response({
            'authenticated': True,
            'user_id': session['user_id'],
            'username': session.get('username'),
            'is_admin': session.get('is_admin', False)
        })
    except Exception as e:
        return json_response({'error': str(e)}, 500)

# ========== HTML СТРАНИЦЫ ДЛЯ АУТЕНТИФИКАЦИИ ==========
@app.route('/login')
def login_page():
    """Страница входа"""
    if is_logged_in():
        return redirect(url_for('index'))
    return render_template('login.html', year=datetime.now().year)

@app.route('/register')
def register_page():
    """Страница регистрации"""
    if is_logged_in():
        return redirect(url_for('index'))
    return render_template('register.html', year=datetime.now().year)

@app.route('/logout')
def logout_page():
    """Страница выхода"""
    session.clear()
    flash('Вы успешно вышли из системы', 'success')
    return redirect(url_for('index'))
# ========== API для получения информации о кеше ==========
@app.route('/api/cache/stats', methods=['GET'])
@admin_required
def get_cache_stats():
    """Получить статистику кеша"""
    try:
        stats = cache.get_stats()
        return json_response(stats)
    except Exception as e:
        return json_response({'error': str(e)}), 500

@app.route('/api/cache/clear', methods=['POST'])
@admin_required
def clear_cache():
    """Очистить весь кеш"""
    try:
        cache.clear()
        return json_response({'message': 'Cache cleared successfully'})
    except Exception as e:
        return json_response({'error': str(e)}), 500

# ========== API для новостей ==========
@app.route('/api/news', methods=['GET'])
@guest_allowed
@cached(timeout=1200, key_prefix='api:news:all')
def get_news():
    """Получить список новостей"""
    try:
        query = """
        SELECT 
            n.ID_news,
            n.News_type,
            n.Event_location,
            n.Information_source,
            c.ID_content, 
            c.views_count,          
            c.Title,
            c.Body,
            DATE_FORMAT(c.Publication_date, '%d.%m.%Y %H:%i') as Publication_date,
            m.file_path as photo_path,
            u.Username as author
        FROM News n
        JOIN Content_unit c ON n.FK_content = c.ID_content
        JOIN Users u ON c.FK_authore = u.ID_users
        LEFT JOIN Media_file m ON m.FK_content = c.ID_content AND m.File_type = 'image'
        WHERE c.Content_type = 'news'
        ORDER BY n.ID_news ASC
        """
        news = execute_query(query, fetch_all=True)

        # Увеличиваем просмотры для каждой новости
        if news:
            for item in news:
                if item.get('ID_content'):
                    increment_views(item['ID_content'])
                    print(
                        f"✅ Просмотр увеличен для новости ID={item.get('ID_news')}, content_id={item.get('ID_content')}")
                else:
                    print(f"⚠️ Нет ID_content для новости {item.get('ID_news')}")

        return json_response(news or [])
    except Exception as e:
        print(f"❌ Ошибка получения новостей: {e}")
        return json_response([]), 500
# ========== API для получения конкретной новости ==========
@app.route('/api/news/<int:news_id>', methods=['GET'])
@guest_allowed
@cached(timeout=1200, key_prefix='api:news:')
def get_news_by_id(news_id):
    """Получить конкретную новость по ID"""
    try:
        query = """
        SELECT 
            n.ID_news,
            c.ID_content,
            n.News_type,
            n.Event_location,
            n.Information_source,
            c.Title,
            c.Body,
            c.views_count,
            DATE_FORMAT(c.Publication_date, '%d.%m.%Y %H:%i') as Publication_date,
            m.file_path as photo_path,
            u.Username as author,
            u.ID_users as author_id
        FROM News n
        JOIN Content_unit c ON n.FK_content = c.ID_content
        JOIN Users u ON c.FK_authore = u.ID_users
        LEFT JOIN Media_file m ON m.FK_content = c.ID_content AND m.File_type = 'image'
        WHERE n.ID_news = %s
        """
        news = execute_query(query, (news_id,), fetch_one=True)
        if news:
            # Увеличиваем счетчик просмотров
            increment_views(news.get('ID_content'))
        return json_response(news)
    except Exception as e:
        print(f"Ошибка получения новости {news_id}: {e}")
        return json_response({'error': str(e)}), 500

# ========== API для объявлений ==========
@app.route('/api/announcements', methods=['GET'])
@guest_allowed
@cached(timeout=1200, key_prefix='api:announcements:all')
def get_announcements():
    """Получить список объявлений"""
    try:
        query = """
        SELECT 
            a.ID_announcement,
            DATE_FORMAT(a.Event_date, '%d.%m.%Y') as Event_date,
            a.Target_audience,
            c.ID_content,
            c.views_count,       
            c.Title,
            c.Body,
            DATE_FORMAT(c.Publication_date, '%d.%m.%Y %H:%i') as Publication_date,
            m.file_path as photo_path,
            u.Username as author
        FROM Announcements a
        JOIN Content_unit c ON a.FK_content = c.ID_content
        JOIN Users u ON c.FK_authore = u.ID_users
        LEFT JOIN Media_file m ON m.FK_content = c.ID_content AND m.File_type = 'image'
        WHERE c.Content_type = 'announcement'
        ORDER BY a.ID_announcement ASC
        """
        announcements = execute_query(query, fetch_all=True)

        # Увеличиваем просмотры для каждого объявления
        if announcements:
            for item in announcements:
                if item.get('ID_content'):
                    increment_views(item['ID_content'])

        return json_response(announcements or [])
    except Exception as e:
        print(f"Ошибка получения объявлений: {e}")
        return json_response([]), 500
@app.route('/api/announcements/<int:announcement_id>', methods=['GET'])
@guest_allowed
@cached(timeout=1200, key_prefix='api:announcement:')
def get_announcement_by_id(announcement_id):
    """Получить конкретное объявление по ID"""
    try:
        query = """
        SELECT 
            a.ID_announcement,
            c.ID_content,
            DATE_FORMAT(a.Event_date, '%d.%m.%Y') as Event_date,
            a.Target_audience,
            c.Title,
            c.Body,
            c.views_count,
            DATE_FORMAT(c.Publication_date, '%d.%m.%Y %H:%i') as Publication_date,
            m.file_path as photo_path,
            u.Username as author
        FROM Announcements a
        JOIN Content_unit c ON a.FK_content = c.ID_content
        JOIN Users u ON c.FK_authore = u.ID_users
        LEFT JOIN Media_file m ON m.FK_content = c.ID_content AND m.File_type = 'image'
        WHERE a.ID_announcement = %s
        """
        announcement = execute_query(query, (announcement_id,), fetch_one=True)
        if announcements:
            for item in announcements:
                if item.get('ID_content'):
                    increment_views(item['ID_content'])
        return json_response(announcement)
    except Exception as e:
        print(f"Ошибка получения объявления {announcement_id}: {e}")
        return json_response({'error': str(e)}), 500

# ========== API для событий ==========
@app.route('/api/events', methods=['GET'])
@guest_allowed
@cached(timeout=1200, key_prefix='api:events:all')
def get_events():
    """Получить список событий"""
    try:
        query = """
        SELECT 
            e.ID_event,
            DATE_FORMAT(e.Event_datetime, '%d.%m.%Y %H:%i') as Event_datetime,
            e.Event_location,
            e.Organizer,
            e.Registration_required,
            e.Contact_person,
            e.Participation_cost,
            c.ID_content,
            c.views_count,         
            c.Title,
            c.Body,
            DATE_FORMAT(c.Publication_date, '%d.%m.%Y %H:%i') as Publication_date,
            m.file_path as photo_path,
            u.Username as author
        FROM Event_announcements e
        JOIN Content_unit c ON e.FK_content = c.ID_content
        JOIN Users u ON c.FK_authore = u.ID_users
        LEFT JOIN Media_file m ON m.FK_content = c.ID_content AND m.File_type = 'image'
        WHERE c.Content_type = 'event'
        ORDER BY e.ID_event ASC
        """
        events = execute_query(query, fetch_all=True)

        # Увеличиваем просмотры для каждого события
        if events:
            for item in events:
                if item.get('ID_content'):
                    increment_views(item['ID_content'])

        return json_response(events or [])
    except Exception as e:
        print(f"Ошибка получения событий: {e}")
        return json_response([]), 500

# ========== API для получения конкретного события ==========
@app.route('/api/events/<int:event_id>', methods=['GET'])
@guest_allowed
@cached(timeout=1200, key_prefix='api:event:')
def get_event_by_id(event_id):
    """Получить конкретное событие по ID"""
    try:
        query = """
        SELECT 
            e.ID_event,
            c.ID_content,
            DATE_FORMAT(e.Event_datetime, '%d.%m.%Y %H:%i') as Event_datetime,
            e.Event_location,
            e.Organizer,
            e.Registration_required,
            e.Contact_person,
            e.Participation_cost,
            c.Title,
            c.Body,
            c.views_count,
            DATE_FORMAT(c.Publication_date, '%d.%m.%Y %H:%i') as Publication_date,
            m.file_path as photo_path,
            u.Username as author
        FROM Event_announcements e
        JOIN Content_unit c ON e.FK_content = c.ID_content
        JOIN Users u ON c.FK_authore = u.ID_users
        LEFT JOIN Media_file m ON m.FK_content = c.ID_content AND m.File_type = 'image'
        WHERE e.ID_event = %s
        """
        event = execute_query(query, (event_id,), fetch_one=True)
        if event:
            increment_views(event.get('ID_content'))
        return json_response(event)
    except Exception as e:
        print(f"Ошибка получения события {event_id}: {e}")
        return json_response({'error': str(e)}), 500

# ========== REST API для всех таблиц (CRUD операции) ==========
# ========== USERS ==========
@app.route('/api/users', methods=['GET'])
@admin_required
@cached(timeout=300, key_prefix='api:users:all')
def get_users():
    """Получить всех пользователей (только для администратора)"""
    try:
        query = """
        SELECT 
            ID_users,
            Username,
            Email,
            Is_administrator,
            DATE_FORMAT(Registration_date, '%Y-%m-%d %H:%i:%s') as Registration_date
        FROM Users 
        ORDER BY ID_users ASC
        """
        users = execute_query(query, fetch_all=True)
        return json_response(users or [])
    except Exception as e:
        print(f"Ошибка получения пользователей: {e}")
        return json_response({'error': str(e)}), 500

@app.route('/api/users/<int:user_id>', methods=['GET'])
@admin_required
@cached(timeout=300, key_prefix='api:user:')
def get_user(user_id):
    """Получить пользователя по ID (только для администратора)"""
    try:
        query = """
        SELECT 
            ID_users,
            Username,
            Email,
            Is_administrator,
            DATE_FORMAT(Registration_date, '%Y-%m-%d %H:%i:%s') as Registration_date
        FROM Users 
        WHERE ID_users = %s
        """
        user = execute_query(query, (user_id,), fetch_one=True)
        if user:
            return json_response(user)
        return json_response({'error': 'User not found'}), 404
    except Exception as e:
        print(f"Ошибка получения пользователя {user_id}: {e}")
        return json_response({'error': str(e)}), 500

@app.route('/api/users', methods=['POST'])
@admin_required
@invalidate_cache('api:users:')
def create_user():
    """Создать нового пользователя (только для администратора)"""
    try:
        data = request.get_json()
        required_fields = ['Username', 'Password', 'Email']

        if not all(field in data for field in required_fields):
            return json_response({'error': 'Missing required fields'}, 400)

        hashed_password = data['Password']

        query = """
        INSERT INTO Users (Username, Password, Email, Is_administrator, Registration_date)
        VALUES (%s, %s, %s, %s, NOW())
        """

        user_id = execute_query(query, (
            data['Username'],
            hashed_password,
            data['Email'],
            data.get('Is_administrator', 0)
        ), commit=True, return_lastrowid=True)

        if user_id:
            return json_response({
                'message': 'User created successfully',
                'user_id': user_id
            }), 201
        else:
            return json_response({'error': 'Failed to create user'}, 500)

    except Exception as e:
        print(f"Ошибка создания пользователя: {e}")
        return json_response({'error': str(e)}), 500

@app.route('/api/users/<int:user_id>', methods=['PUT'])
@admin_required
def update_user(user_id):
    """Обновить пользователя (только для администратора)"""
    try:
        data = request.get_json()
        print(f" Обновление пользователя ID={user_id}")
        print(f" Данные: {data}")

        # Сначала получим текущие данные пользователя
        check_query = "SELECT * FROM Users WHERE ID_users = %s"
        current_user = execute_query(check_query, (user_id,), fetch_one=True)

        if not current_user:
            # Получим список всех пользователей для отладки
            all_users = execute_query("SELECT ID_users, Username FROM Users", fetch_all=True) or []
            return json_response({
                'error': f'User with ID={user_id} not found',
                'available_users': [{'id': u['ID_users'], 'username': u['Username']} for u in all_users]
            }, 404)

        # Получаем данные для обновления (используем старые, если новые не указаны)
        username = data.get('Username', current_user.get('Username'))
        email = data.get('Email', current_user.get('Email'))
        is_admin = data.get('Is_administrator', current_user.get('Is_administrator', 0))

        # Если пароль есть в данных, обновляем его
        if 'Password' in data:
            hashed_password = data['Password']
            query = """
            UPDATE Users 
            SET Username = %s, Email = %s, Password = %s, Is_administrator = %s
            WHERE ID_users = %s
            """
            params = (username, email, hashed_password, is_admin, user_id)
        else:
            query = """
            UPDATE Users 
            SET Username = %s, Email = %s, Is_administrator = %s
            WHERE ID_users = %s
            """
            params = (username, email, is_admin, user_id)

        print(f" SQL запрос: {query}")
        print(f" Параметры: {params}")

        # Используем прямое подключение для лучшей отладки
        conn = get_db_connection()
        if not conn:
            return json_response({'error': 'Database connection failed'}, 500)

        cursor = conn.cursor()
        try:
            # MariaDB использует ? вместо %s
            query = query.replace("%s", "?")
            cursor.execute(query, params)
            conn.commit()

            rows_affected = cursor.rowcount

            if rows_affected > 0:
                # Инвалидируем кеш после успешного обновления
                cache.invalidate_pattern(f'api:user:{user_id}')
                cache.invalidate_pattern('api:users:all')

                result = {
                    'message': f'User {user_id} updated successfully',
                    'updated': True,
                    'user_id': user_id,
                    'rows_affected': rows_affected
                }
                print(f" {result['message']}")
                return json_response(result)
            else:
                result = {
                    'message': f'No changes made to user {user_id}',
                    'updated': False,
                    'user_id': user_id,
                    'rows_affected': rows_affected
                }
                print(f" {result['message']}")
                return json_response(result)

        except mariadb.Error as e:
            conn.rollback()
            print(f"Ошибка MariaDB: {e}")
            return json_response({
                'error': f'Database error: {str(e)}',
                'query': query,
                'params': params
            }, 500)
        finally:
            cursor.close()
            conn.close()

    except Exception as e:
        print(f"Общая ошибка обновления пользователя: {e}")
        import traceback
        traceback.print_exc()
        return json_response({'error': str(e)}), 500


@app.route('/api/users/<int:user_id>', methods=['DELETE'])
@admin_required
def delete_user(user_id):
    """Удалить пользователя (только для администратора)"""
    try:
        print(f" Удаление пользователя ID={user_id}")

        query = "DELETE FROM Users WHERE ID_users = %s"
        result = execute_query(query, (user_id,), commit=True)

        if result is not None:
            if result > 0:
                # Инвалидируем кеш после успешного удаления
                cache.invalidate_pattern(f'api:user:{user_id}')
                cache.invalidate_pattern('api:users:all')

                return json_response({
                    'message': f'User {user_id} deleted successfully',
                    'user_id': user_id,
                    'rows_affected': result
                })
            elif result == 0:
                return json_response({
                    'error': f'User with ID={user_id} not found'
                }, 404)
        else:
            return json_response({'error': 'Failed to delete user'}, 500)

    except Exception as e:
        print(f" Ошибка удаления пользователя: {e}")
        return json_response({'error': str(e)}), 500

# ========== CONTENT_UNIT ==========
@app.route('/api/content', methods=['GET'])
@admin_required
@cached(timeout=300, key_prefix='api:content:all')
def get_all_content():
    """Получить весь контент (только для администратора)"""
    try:
        query = """
         SELECT c.*, u.Username as author_name
        FROM Content_unit c
        JOIN Users u ON c.FK_authore = u.ID_users
        ORDER BY c.ID_content ASC
        """
        content = execute_query(query, fetch_all=True)
        return json_response(content or [])
    except Exception as e:
        return json_response({'error': str(e)}), 500

@app.route('/api/content/<int:content_id>', methods=['GET'])
@admin_required
@cached(timeout=300, key_prefix='api:content:')
def get_content(content_id):
    """Получить контент по ID (только для администратора)"""
    try:
        query = """
        SELECT c.*, u.Username as author_name
        FROM Content_unit c
        JOIN Users u ON c.FK_authore = u.ID_users
        WHERE c.ID_content = %s
        """
        content = execute_query(query, (content_id,), fetch_one=True)
        if content:
            return json_response(content)
        return json_response({'error': 'Content not found'}), 404
    except Exception as e:
        return json_response({'error': str(e)}), 500
@app.route('/api/content', methods=['POST'])
@user_required
@invalidate_cache('api:content:')
@invalidate_cache('api:news:')
@invalidate_cache('api:announcements:')
@invalidate_cache('api:events:')
def create_content():
    """Создать новый контент (доступно пользователям)"""
    try:
        data = request.get_json()
        print(f" Получены данные для создания контента: {data}")
        # Проверяем обязательные поля
        required_fields = ['title', 'body', 'content_type']
        missing_fields = [field for field in required_fields if field not in data]
        if missing_fields:
            return json_response({
                'error': f'Missing required fields: {missing_fields}',
                'received_data': data
            }), 400
        # Получаем ID текущего пользователя
        current_user_id = get_current_user_id()
        if not current_user_id:
            return json_response({'error': 'User not authenticated'}, 401)
        # ⚠️ ВАЖНО: Проверяем права на создание разных типов контента
        content_type = data['content_type']
        is_admin_user = session.get('is_admin', False)
        # Если пользователь не администратор, он может создавать ТОЛЬКО объявления
        if not is_admin_user:
            if content_type != 'announcement':
                return json_response({
                    'error': f'Только администраторы могут создавать контент типа "{content_type}". '
                             f'Пользователи могут создавать только объявления (announcement)'
                }, 403)
        print(f" Создаем контент с данными:")
        print(f"   Title: {data['title']}")
        print(f"   Body: {data['body'][:100]}...")
        print(f"   Content_type: {content_type}")
        print(f"   FK_authore (current user): {current_user_id}")
        print(f"   Is admin: {is_admin_user}")
        # Используем прямой SQL запрос
        def escape_sql(value):
            if value is None:
                return "NULL"
            escaped = str(value).replace("'", "''")
            return f"'{escaped}'"
        query = f"""
        INSERT INTO Content_unit (Title, Body, Publication_date, Content_type, FK_authore)
        VALUES (
            {escape_sql(data['title'])},
            {escape_sql(data['body'])},
            NOW(),
            {escape_sql(content_type)},
            {current_user_id}
        )
        """
        print(f" SQL запрос: {query[:200]}...")
        content_id = execute_query(query, commit=True, return_lastrowid=True)
        if content_id:
            print(f" Контент создан с ID: {content_id}")
            return json_response({
                'message': 'Content created successfully',
                'content_id': content_id,
                'details': {
                    'title': data['title'],
                    'content_type': content_type,
                    'author_id': current_user_id,
                    'created_by_admin': is_admin_user
                }
            }), 201
        else:
            print(f" Не удалось получить ID созданного контента")
            return json_response({
                'error': 'Failed to create content - no ID returned',
                'details': 'Check database connection and table structure'
            }), 500
    except Exception as e:
        print(f" Общая ошибка в create_content: {e}")
        import traceback
        traceback.print_exc()
        return json_response({
            'error': str(e),
            'type': type(e).__name__
        }), 500

@app.route('/api/content/<int:content_id>', methods=['PUT'])
@user_required
def update_content(content_id):
    """Обновить контент (только автор или администратор)"""
    try:
        # Проверяем права доступа
        if not can_edit_content(content_id):
            return json_response({'error': 'У вас нет прав для редактирования этого контента'}, 403)

        data = request.get_json()
        print(f" Обновление контента ID={content_id}")
        # Проверяем существование записи
        check_query = "SELECT ID_content, Content_type FROM Content_unit WHERE ID_content = %s"
        existing = execute_query(check_query, (content_id,), fetch_one=True)
        if not existing:
            return json_response({'error': f'Content with ID={content_id} not found'}), 404
        # Проверяем, не пытается ли пользователь изменить тип контента на запрещенный
        if not session.get('is_admin', False):
            # Обычный пользователь может редактировать только объявления
            if existing['Content_type'] != 'announcement':
                return json_response({
                    'error': 'Вы можете редактировать только свои объявления'
                }, 403)
            # Проверяем, не пытается ли изменить тип контента
            if 'content_type' in data and data['content_type'] != 'announcement':
                return json_response({
                    'error': 'Вы не можете изменять тип контента. Только администраторы могут это делать.'
                }, 403)
        # Получаем текущего пользователя
        current_user_id = get_current_user_id()
        # Подготавливаем запрос
        if 'content_type' in data:
            query = "UPDATE Content_unit SET Title = %s, Body = %s, Content_type = %s WHERE ID_content = %s"
            params = (data['title'], data['body'], data['content_type'], content_id)
        else:
            query = "UPDATE Content_unit SET Title = %s, Body = %s WHERE ID_content = %s"
            params = (data['title'], data['body'], content_id)
        result = execute_query(query, params, commit=True)
        if result is not None and result > 0:
            # Инвалидируем кеш после успешного обновления
            cache.invalidate_pattern(f'api:content:{content_id}')
            cache.invalidate_pattern('api:content:all')
            cache.invalidate_pattern('api:news:')
            cache.invalidate_pattern('api:announcements:')
            cache.invalidate_pattern('api:events:')
            return json_response({
                'message': 'Content updated successfully',
                'content_id': content_id,
                'rows_affected': result
            })
        elif result == 0:
            return json_response({
                'message': 'No changes made to content',
                'content_id': content_id
            })
        else:
            return json_response({'error': 'Failed to update content'}, 500)
    except Exception as e:
        print(f" Общая ошибка в update_content: {e}")
        return json_response({'error': str(e)}), 500

@app.route('/api/content/<int:content_id>', methods=['DELETE'])
@user_required
def delete_content(content_id):
    """Удалить контент (только автор или администратор)"""
    try:
        # Проверяем права доступа
        if not can_delete_content(content_id):
            return json_response({'error': 'У вас нет прав для удаления этого контента'}, 403)
        # Дополнительная проверка: обычные пользователи могут удалять только объявления
        if not session.get('is_admin', False):
            check_query = "SELECT Content_type FROM Content_unit WHERE ID_content = %s"
            content = execute_query(check_query, (content_id,), fetch_one=True)
            if content and content['Content_type'] != 'announcement':
                return json_response({
                    'error': 'Вы можете удалять только свои объявления'
                }, 403)
        query = "DELETE FROM Content_unit WHERE ID_content = %s"
        result = execute_query(query, (content_id,), commit=True)
        if result is not None:
            # Инвалидируем кеш после успешного удаления
            cache.invalidate_pattern(f'api:content:{content_id}')
            cache.invalidate_pattern('api:content:all')
            cache.invalidate_pattern('api:news:')
            cache.invalidate_pattern('api:announcements:')
            cache.invalidate_pattern('api:events:')
            return json_response({'message': 'Content deleted'})
        return json_response({'error': 'Content not found'}), 404
    except Exception as e:
        return json_response({'error': str(e)}), 500
# ========== NEWS ==========
@app.route('/api/news', methods=['POST'])
@admin_required
@invalidate_cache('api:news:')
def create_news():
    """Создать новость (только для администратора)"""
    try:
        data = request.get_json()
        print(f"📥 Получены данные для создания новости: {data}")

        required_fields = ['news_type', 'event_location', 'information_source', 'FK_content']
        if not all(field in data for field in required_fields):
            missing = [field for field in required_fields if field not in data]
            return json_response({
                'error': 'Missing required fields',
                'missing_fields': missing,
                'received_data': data
            }), 400
        # Проверяем существование контента и его тип
        content_check_query = """
        SELECT ID_content, Content_type 
        FROM Content_unit 
        WHERE ID_content = %s
        """
        content_exists = execute_query(content_check_query, (data['FK_content'],), fetch_one=True)
        if not content_exists:
            return json_response({
                'error': f'Content with ID={data["FK_content"]} does not exist',
                'available_content': execute_query(
                    "SELECT ID_content, Title, Content_type FROM Content_unit LIMIT 10",
                    fetch_all=True
                )
            }), 400
        # Проверяем, что контент правильного типа
        if content_exists['Content_type'] != 'news':
            return json_response({
                'error': f'Content with ID={data["FK_content"]} has wrong type. '
                         f'Expected: "news", got: "{content_exists["Content_type"]}"',
                'available_news_content': execute_query(
                    "SELECT ID_content, Title FROM Content_unit WHERE Content_type = 'news' LIMIT 10",
                    fetch_all=True
                )
            }), 400
        # Используем прямой SQL запрос для лучшей отладки
        def escape_sql(value):
            if value is None:
                return "NULL"
            escaped = str(value).replace("'", "''")
            return f"'{escaped}'"
        query = f"""
        INSERT INTO News (News_type, Event_location, Information_source, FK_content)
        VALUES (
            {escape_sql(data['news_type'])},
            {escape_sql(data['event_location'])},
            {escape_sql(data['information_source'])},
            {data['FK_content']}
        )
        """
        print(f" SQL запрос для создания новости: {query}")
        # Используем прямое подключение для лучшего контроля
        conn = get_db_connection()
        if not conn:
            return json_response({'error': 'Database connection failed'}), 500
        cursor = conn.cursor()
        try:
            cursor.execute(query)
            conn.commit()
            # Получаем ID созданной записи
            news_id = cursor.lastrowid
            # Если lastrowid = 0, пробуем другой способ
            if news_id == 0:
                cursor.execute("SELECT LAST_INSERT_ID()")
                last_id_result = cursor.fetchone()
                if last_id_result and last_id_result[0]:
                    news_id = last_id_result[0]
            # Если все еще 0, ищем максимальный ID
            if news_id == 0:
                cursor.execute("SELECT MAX(ID_news) FROM News")
                max_id_result = cursor.fetchone()
                if max_id_result and max_id_result[0]:
                    news_id = max_id_result[0]
            print(f" Новость создана с ID: {news_id}")
            return json_response({
                'message': 'News created successfully',
                'news_id': news_id,
                'details': {
                    'news_type': data['news_type'],
                    'event_location': data['event_location'],
                    'information_source': data['information_source'],
                    'FK_content': data['FK_content']
                }
            }), 201
        except mariadb.Error as e:
            conn.rollback()
            print(f"❌ Ошибка MariaDB при создании новости: {e}")
            return json_response({
                'error': f'Database error: {str(e)}',
                'query': query
            }), 500
        finally:
            cursor.close()
            conn.close()
    except Exception as e:
        print(f"❌ Общая ошибка в create_news: {e}")
        import traceback
        traceback.print_exc()
        return json_response({
            'error': str(e),
            'type': type(e).__name__
        }), 500

@app.route('/api/news/<int:news_id>', methods=['PUT'])
@admin_required
def update_news(news_id):
    """Обновить существующую новость (только для администратора)"""
    try:
        data = request.get_json()
        print(f" Обновление новости ID={news_id}")
        print(f" Данные: {data}")
        # Сначала проверим, существует ли вообще запись с таким ID
        check_query = "SELECT * FROM News WHERE ID_news = %s"
        existing = execute_query(check_query, (news_id,), fetch_one=True)
        if not existing:
            return json_response({
                'error': f'News with ID={news_id} not found'
            }, 404)
        # Проверяем FK_content если он есть в данных
        fk_content = existing['FK_content']
        if 'FK_content' in data:
            try:
                fk_content_value = int(data['FK_content'])
                # Проверяем существование контента
                check_content_query = "SELECT ID_content FROM Content_unit WHERE ID_content = %s"
                content_exists = execute_query(check_content_query, (fk_content_value,), fetch_one=True)
                if not content_exists:
                    return json_response({
                        'error': f'Content with ID={fk_content_value} does not exist'
                    }, 400)
                fk_content = fk_content_value
            except ValueError:
                return json_response({
                    'error': 'FK_content must быть целым числом'
                }, 400)
        # Подготавливаем значения
        news_type = data.get('news_type', existing['News_type'])
        event_location = data.get('event_location', existing['Event_location'])
        information_source = data.get('information_source', existing['Information_source'])
        # Экранируем специальные символы SQL
        def escape_sql(value):
            if value is None:
                return "NULL"
            # Экранируем кавычки
            escaped = str(value).replace("'", "''")
            return f"'{escaped}'"
        # Создаем SQL запрос с прямыми значениями
        query = f"""
        UPDATE News 
        SET News_type = {escape_sql(news_type)}, 
            Event_location = {escape_sql(event_location)}, 
            Information_source = {escape_sql(information_source)},
            FK_content = {fk_content}
        WHERE ID_news = {news_id}
        """
        print(f" SQL запрос: {query}")
        # Используем execute_query без параметров для прямого SQL
        result = execute_query(query, commit=True)
        if result is not None:
            if result > 0:
                # Инвалидируем кеш после успешного обновления
                cache.invalidate_pattern(f'api:news:{news_id}')
                cache.invalidate_pattern('api:news:all')

                return json_response({
                    'message': f'News {news_id} updated successfully',
                    'updated': True,
                    'news_id': news_id,
                    'rows_affected': result
                })
            elif result == 0:
                return json_response({
                    'message': f'No changes made to news {news_id}',
                    'updated': False,
                    'news_id': news_id
                })
        else:
            return json_response({
                'error': 'Failed to update news - database returned None',
                'news_id': news_id
            }, 500)
    except Exception as e:
        print(f" Общая ошибка обновления новости: {e}")
        import traceback
        traceback.print_exc()
        return json_response({
            'error': str(e),
            'news_id': news_id
        }, 500)

@app.route('/api/news/<int:news_id>', methods=['DELETE'])
@admin_required
def delete_news(news_id):
    """Удалить новость (только для администратора)"""
    try:
        query = "DELETE FROM News WHERE ID_news = %s"
        result = execute_query(query, (news_id,), commit=True)
        if result is not None:
            # Инвалидируем кеш после успешного удаления
            cache.invalidate_pattern(f'api:news:{news_id}')
            cache.invalidate_pattern('api:news:all')
            return json_response({'message': 'News deleted'})
        return json_response({'error': 'News not found'}), 404
    except Exception as e:
        return json_response({'error': str(e)}), 500

# ========== API ДЛЯ ДОКУМЕНТОВ (НПА, ОТЧЁТЫ) ==========

@app.route('/api/documents', methods=['GET'])
@guest_allowed
@cached(timeout=3600, key_prefix='api:documents:all')
def get_all_documents():
    """Получить все документы (НПА, отчёты, активности) с файлами"""
    try:
        query = """
        SELECT 
            n.ID_news,
            n.News_type,
            n.Event_location,
            n.Information_source,
            c.ID_content,
            c.Title,
            c.Body,
            c.views_count,
            DATE_FORMAT(c.Publication_date, '%d.%m.%Y %H:%i') as Publication_date,
            u.Username as author,
            u.ID_users as author_id,
            m.ID_file as file_id,
            m.File_name as file_name,
            m.file_path as file_path
        FROM News n
        JOIN Content_unit c ON n.FK_content = c.ID_content
        JOIN Users u ON c.FK_authore = u.ID_users
        LEFT JOIN Media_file m ON m.FK_content = c.ID_content AND m.File_type = 'document'
        WHERE c.Content_type = 'document'
        ORDER BY c.Publication_date DESC
        """
        documents = execute_query(query, fetch_all=True)

        if documents:
            for doc in documents:
                if doc.get('ID_content'):
                    increment_views(doc['ID_content'])

        return json_response(documents or [])
    except Exception as e:
        print(f"Ошибка получения документов: {e}")
        return json_response({'error': str(e)}), 500


@app.route('/api/documents/<doc_type>', methods=['GET'])
@guest_allowed
@cached(timeout=3600, key_prefix='api:documents:type:')
def get_documents_by_type(doc_type):
    """Получить документы по типу (npa, report, activity) с файлами"""
    if doc_type not in ['npa', 'report', 'activity']:
        return json_response({'error': 'Invalid type. Use: npa, report, activity'}, 400)

    try:
        query = """
        SELECT 
            n.ID_news,
            n.News_type,
            n.Event_location,
            n.Information_source,
            c.ID_content,
            c.Title,
            c.Body,
            c.views_count,
            DATE_FORMAT(c.Publication_date, '%d.%m.%Y %H:%i') as Publication_date,
            u.Username as author,
            u.ID_users as author_id,
            m.ID_file as file_id,
            m.File_name as file_name,
            m.file_path as file_path
        FROM News n
        JOIN Content_unit c ON n.FK_content = c.ID_content
        JOIN Users u ON c.FK_authore = u.ID_users
        LEFT JOIN Media_file m ON m.FK_content = c.ID_content AND m.File_type = 'document'
        WHERE c.Content_type = 'document' AND n.News_type = %s
        ORDER BY c.Publication_date DESC
        """
        documents = execute_query(query, (doc_type,), fetch_all=True)

        if documents:
            for doc in documents:
                if doc.get('ID_content'):
                    increment_views(doc['ID_content'])

        return json_response(documents or [])
    except Exception as e:
        print(f"Ошибка получения документов типа {doc_type}: {e}")
        return json_response({'error': str(e)}), 500

@app.route('/api/documents/create', methods=['POST'])
@admin_required
@invalidate_cache('api:documents:all', 'api:documents:type:npa', 'api:documents:type:report', 'api:documents:type:activity')
def create_document():
    """Создать новый документ (НПА, отчёт и т.д.)"""
    try:
        data = request.get_json()
        print(f"Получены данные для создания документа: {data}")

        required_fields = ['title', 'body', 'doc_type', 'event_location', 'information_source']
        missing = [f for f in required_fields if f not in data]
        if missing:
            return json_response({'error': f'Missing fields: {missing}'}, 400)

        if data['doc_type'] not in ['npa', 'report', 'activity']:
            return json_response({'error': 'Invalid doc_type. Use: npa, report, activity'}, 400)

        current_user_id = get_current_user_id()
        if not current_user_id:
            return json_response({'error': 'User not authenticated'}, 401)

        # 1. Создаём запись в Content_unit
        content_query = """
        INSERT INTO Content_unit (Title, Body, Publication_date, Content_type, FK_authore)
        VALUES (%s, %s, NOW(), 'document', %s)
        """
        content_id = execute_query(content_query, (
            data['title'],
            data['body'],
            current_user_id
        ), commit=True, return_lastrowid=True)

        if not content_id:
            return json_response({'error': 'Failed to create content'}, 500)

        # 2. Создаём запись в News
        news_query = """
        INSERT INTO News (News_type, Event_location, Information_source, FK_content)
        VALUES (%s, %s, %s, %s)
        """
        news_id = execute_query(news_query, (
            data['doc_type'],
            data['event_location'],
            data['information_source'],
            content_id
        ), commit=True, return_lastrowid=True)

        if news_id:
            return json_response({
                'message': 'Document created successfully',
                'document_id': news_id,
                'content_id': content_id
            }), 201
        else:
            # Откатываем создание контента
            execute_query("DELETE FROM Content_unit WHERE ID_content = %s", (content_id,), commit=True)
            return json_response({'error': 'Failed to create document'}, 500)

    except Exception as e:
        print(f"Ошибка создания документа: {e}")
        return json_response({'error': str(e)}), 500


@app.route('/api/documents/<int:doc_id>', methods=['PUT'])
@admin_required
def update_document(doc_id):
    """Обновить документ"""
    try:
        data = request.get_json()

        # Получаем FK_content
        get_query = "SELECT FK_content FROM News WHERE ID_news = %s"
        news = execute_query(get_query, (doc_id,), fetch_one=True)
        if not news:
            return json_response({'error': 'Document not found'}, 404)

        content_id = news['FK_content']

        # Обновляем Content_unit
        content_query = "UPDATE Content_unit SET Title = %s, Body = %s WHERE ID_content = %s"
        execute_query(content_query, (data['title'], data['body'], content_id), commit=True)

        # Обновляем News
        news_query = """
        UPDATE News 
        SET News_type = %s, Event_location = %s, Information_source = %s
        WHERE ID_news = %s
        """
        execute_query(news_query, (data['doc_type'], data['event_location'], data['information_source'], doc_id),
                      commit=True)

        cache.invalidate_pattern('api:documents:')
        return json_response({'message': f'Document {doc_id} updated successfully'})

    except Exception as e:
        print(f"Ошибка обновления документа: {e}")
        return json_response({'error': str(e)}), 500


@app.route('/api/documents/<int:doc_id>', methods=['DELETE'])
@admin_required
def delete_document(doc_id):
    """Удалить документ вместе с прикреплённым файлом"""
    try:
        # Получаем FK_content
        get_query = "SELECT FK_content FROM News WHERE ID_news = %s"
        news = execute_query(get_query, (doc_id,), fetch_one=True)

        if not news:
            return json_response({'error': 'Document not found'}, 404)

        content_id = news['FK_content']

        # Удаляем прикреплённый файл из Media_file (если есть)
        file_query = "SELECT ID_file, File_path FROM Media_file WHERE FK_content = %s AND File_type = 'document'"
        file_record = execute_query(file_query, (content_id,), fetch_one=True)

        if file_record:
            # Удаляем физический файл
            file_path = file_record['File_path'].lstrip('/')
            if os.path.exists(file_path):
                os.remove(file_path)
            # Удаляем запись из БД
            execute_query("DELETE FROM Media_file WHERE ID_file = %s", (file_record['ID_file'],), commit=True)

        # Удаляем запись из News
        execute_query("DELETE FROM News WHERE ID_news = %s", (doc_id,), commit=True)

        # Удаляем запись из Content_unit
        execute_query("DELETE FROM Content_unit WHERE ID_content = %s", (content_id,), commit=True)

        cache.invalidate_pattern('api:documents:')
        return json_response({'message': f'Document {doc_id} deleted successfully'})

    except Exception as e:
        print(f"Ошибка удаления документа: {e}")
        return json_response({'error': str(e)}), 500


# ========== ЗАГРУЗКА ФАЙЛОВ ДЛЯ ДОКУМЕНТОВ ==========

@app.route('/api/documents/<int:doc_id>/upload', methods=['POST'])
@admin_required
def upload_document_file(doc_id):
    """Загрузить PDF-файл для документа"""
    try:
        if 'file' not in request.files:
            return json_response({'error': 'No file part'}, 400)

        file = request.files['file']
        if file.filename == '':
            return json_response({'error': 'No selected file'}, 400)

        # Проверяем расширение
        if not file.filename.lower().endswith('.pdf'):
            return json_response({'error': 'Only PDF files are allowed'}, 400)

        # Получаем FK_content для документа
        get_query = """
        SELECT c.ID_content 
        FROM News n
        JOIN Content_unit c ON n.FK_content = c.ID_content
        WHERE n.ID_news = %s
        """
        doc_info = execute_query(get_query, (doc_id,), fetch_one=True)
        if not doc_info:
            return json_response({'error': 'Document not found'}, 404)

        content_id = doc_info['ID_content']

        # Сохраняем файл
        filename = secure_filename(file.filename)
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        filename = f"doc_{doc_id}_{timestamp}_{filename}"

        # Создаём папку для документов, если её нет
        doc_upload_folder = os.path.join(app.config['UPLOAD_FOLDER'], 'documents')
        if not os.path.exists(doc_upload_folder):
            os.makedirs(doc_upload_folder)

        filepath = os.path.join(doc_upload_folder, filename)
        file.save(filepath)

        # Относительный путь для доступа через веб
        web_path = f"/static/uploads/documents/{filename}"

        # Удаляем старый файл, если был (связанный с этим Content_unit)
        old_file_query = "SELECT ID_file, File_path FROM Media_file WHERE FK_content = %s AND File_type = 'document'"
        old_file = execute_query(old_file_query, (content_id,), fetch_one=True)
        if old_file:
            # Удаляем физический файл
            old_path = old_file['File_path'].lstrip('/')
            if os.path.exists(old_path):
                os.remove(old_path)
            # Удаляем запись из БД
            execute_query("DELETE FROM Media_file WHERE ID_file = %s", (old_file['ID_file'],), commit=True)

        # Сохраняем запись в Media_file (связываем через FK_content)
        insert_query = """
        INSERT INTO Media_file (File_name, file_path, File_type, FK_content)
        VALUES (%s, %s, 'document', %s)
        """
        execute_query(insert_query, (filename, web_path, content_id), commit=True)

        # Инвалидируем кеш документов
        cache.invalidate_pattern('api:documents:')

        return json_response({
            'message': 'File uploaded successfully',
            'file_path': web_path,
            'file_name': filename
        }), 200

    except Exception as e:
        print(f"Ошибка загрузки файла: {e}")
        return json_response({'error': str(e)}), 500


@app.route('/api/documents/<int:doc_id>/file', methods=['DELETE'])
@admin_required
def delete_document_file(doc_id):
    """Удалить прикреплённый файл документа"""
    try:
        # Получаем FK_content
        get_query = """
        SELECT c.ID_content 
        FROM News n
        JOIN Content_unit c ON n.FK_content = c.ID_content
        WHERE n.ID_news = %s
        """
        doc_info = execute_query(get_query, (doc_id,), fetch_one=True)
        if not doc_info:
            return json_response({'error': 'Document not found'}, 404)

        content_id = doc_info['ID_content']

        # Находим файл
        file_query = "SELECT ID_file, File_path FROM Media_file WHERE FK_content = %s AND File_type = 'document'"
        file_record = execute_query(file_query, (content_id,), fetch_one=True)

        if not file_record:
            return json_response({'error': 'No file attached to this document'}, 404)

        # Удаляем физический файл
        file_path = file_record['File_path'].lstrip('/')
        if os.path.exists(file_path):
            os.remove(file_path)

        # Удаляем запись из БД
        execute_query("DELETE FROM Media_file WHERE ID_file = %s", (file_record['ID_file'],), commit=True)

        # Инвалидируем кеш документов
        cache.invalidate_pattern('api:documents:')

        return json_response({'message': 'File deleted successfully'})

    except Exception as e:
        print(f"Ошибка удаления файла: {e}")
        return json_response({'error': str(e)}), 500

# ========== ANNOUNCEMENTS ==========
@app.route('/api/announcements', methods=['POST'])
@user_required
@invalidate_cache('api:announcements:')
def create_announcement():
    """Создать объявление (доступно пользователям)"""
    try:
        data = request.get_json()
        print(f"Получены данные для создания объявления: {data}")
        # ВАЖНО: Инициализируем current_user_id в самом начале
        current_user_id = get_current_user_id()
        if not current_user_id:
            return json_response({'error': 'User not authenticated'}, 401)
        if 'FK_content' in data:
            # Использовать существующий контент
            content_id = data['FK_content']
            # Проверить существование контента
            content_check = "SELECT ID_content, Content_type, FK_authore FROM Content_unit WHERE ID_content = %s"
            content_exists = execute_query(content_check, (content_id,), fetch_one=True)
            if not content_exists:
                return json_response({'error': f'Content with ID={content_id} not found'}, 400)
            if content_exists['Content_type'] != 'announcement':
                return json_response(
                    {'error': f'Content type must be "announcement", got "{content_exists["Content_type"]}"'}, 400)

            # ВАЖНО: Проверяем права доступа - пользователь может использовать только свой контент
            if not session.get('is_admin', False) and content_exists['FK_authore'] != current_user_id:
                return json_response({
                    'error': 'You can only use your own content',
                    'content_author_id': content_exists['FK_authore'],
                    'your_user_id': current_user_id
                }, 403)
        else:
            # Создать новый контент (существующая логика)
            required_fields = ['event_date', 'target_audience', 'title', 'body']
            if not all(field in data for field in required_fields):
                missing = [field for field in required_fields if field not in data]
                return json_response({'error': 'Missing required fields', 'missing_fields': missing}, 400)

            content_query = """
            INSERT INTO Content_unit (Title, Body, Publication_date, Content_type, FK_authore)
            VALUES (%s, %s, NOW(), 'announcement', %s)
            """
            content_id = execute_query(content_query, (data['title'], data['body'], current_user_id), commit=True,
                                       return_lastrowid=True)
            if not content_id:
                return json_response({'error': 'Failed to create content'}, 500)

        def escape_sql(value):
            if value is None:
                return "NULL"
            escaped = str(value).replace("'", "''")
            return f"'{escaped}'"
        query = f"""
        INSERT INTO Announcements (Event_date, Target_audience, FK_content)
        VALUES (
            {escape_sql(data['event_date'])},
            {escape_sql(data['target_audience'])},
            {content_id}
        )
        """
        print(f" SQL запрос для создания объявления: {query}")
        conn = get_db_connection()
        if not conn:
            return json_response({'error': 'Database connection failed'}), 500
        cursor = conn.cursor()
        try:
            cursor.execute(query)
            conn.commit()
            # Способ 1: cursor.lastrowid
            announcement_id = cursor.lastrowid
            # Способ 2: Если lastrowid = 0, используем LAST_INSERT_ID()
            if announcement_id == 0:
                cursor.execute("SELECT LAST_INSERT_ID()")
                last_id_result = cursor.fetchone()
                if last_id_result and last_id_result[0]:
                    announcement_id = last_id_result[0]
            # Способ 3: Ищем максимальный ID
            if announcement_id == 0:
                cursor.execute("SELECT MAX(ID_announcement) FROM Announcements")
                max_id_result = cursor.fetchone()
                if max_id_result and max_id_result[0]:
                    announcement_id = max_id_result[0]
            print(f" Объявление создано с ID: {announcement_id}")
            return json_response({
                'message': 'Announcement created successfully',
                'announcement_id': announcement_id,
                'content_id': content_id,
                'details': {
                    'event_date': data['event_date'],
                    'target_audience': data['target_audience'],
                    'author_id': current_user_id,
                    'used_existing_content': 'FK_content' in data
                }
            }), 201
        except Exception as e:
            conn.rollback()
            print(f" Ошибка при создании объявления: {e}")
            return json_response({'error': str(e)}), 500
        finally:
            cursor.close()
            conn.close()
    except Exception as e:
        print(f" Общая ошибка в create_announcement: {e}")
        import traceback
        traceback.print_exc()
        return json_response({'error': str(e)}), 500
@app.route('/api/announcements/<int:announcement_id>', methods=['PUT'])
@user_required
def update_announcement(announcement_id):
    """Обновить объявление (только автор или администратор)"""
    try:
        # Проверяем права доступа
        if not can_edit_announcement(announcement_id):
            return json_response({'error': 'У вас нет прав для редактирования этого объявления'}, 403)

        data = request.get_json()
        query = """
        UPDATE Announcements 
        SET Event_date = %s, Target_audience = %s
        WHERE ID_announcement = %s
        """
        result = execute_query(query, (
            data.get('event_date'),
            data.get('target_audience'),
            announcement_id
        ), commit=True)
        if result is not None:
            # Инвалидируем кеш после успешного обновления
            cache.invalidate_pattern(f'api:announcement:{announcement_id}')
            cache.invalidate_pattern('api:announcements:all')
            return json_response({'message': 'Announcement updated'})
        return json_response({'error': 'Announcement not found'}), 404
    except Exception as e:
        return json_response({'error': str(e)}), 500
@app.route('/api/announcements/<int:announcement_id>', methods=['DELETE'])
@user_required
def delete_announcement(announcement_id):
    """Удалить объявление (только автор или администратор)"""
    try:
        # Проверяем права доступа
        if not can_delete_announcement(announcement_id):
            return json_response({'error': 'У вас нет прав для удаления этого объявления'}, 403)
        # Сначала получаем FK_content
        query = "SELECT FK_content FROM Announcements WHERE ID_announcement = %s"
        announcement = execute_query(query, (announcement_id,), fetch_one=True)
        if not announcement:
            return json_response({'error': 'Announcement not found'}), 404
        # Удаляем объявление
        delete_announcement_query = "DELETE FROM Announcements WHERE ID_announcement = %s"
        execute_query(delete_announcement_query, (announcement_id,), commit=True)
        # Удаляем связанный контент
        delete_content_query = "DELETE FROM Content_unit WHERE ID_content = %s"
        execute_query(delete_content_query, (announcement['FK_content'],), commit=True)
        # Инвалидируем кеш после успешного удаления
        cache.invalidate_pattern(f'api:announcement:{announcement_id}')
        cache.invalidate_pattern('api:announcements:all')
        return json_response({'message': 'Announcement deleted'})
    except Exception as e:
        return json_response({'error': str(e)}), 500
# ========== EVENT_ANNOUNCEMENTS ==========
@app.route('/api/events', methods=['POST'])
@admin_required
@invalidate_cache('api:events:')
def create_event():
    """Создать событие (только для администратора)"""
    try:
        data = request.get_json()
        print(f" Получены данные для создания события: {data}")
        required_fields = ['event_datetime', 'event_location', 'organizer', 'FK_content']
        if not all(field in data for field in required_fields):
            missing = [field for field in required_fields if field not in data]
            return json_response({
                'error': 'Missing required fields',
                'missing_fields': missing
            }), 400
        # Проверяем существование контента
        content_check_query = "SELECT ID_content FROM Content_unit WHERE ID_content = %s"
        content_exists = execute_query(content_check_query, (data['FK_content'],), fetch_one=True)
        if not content_exists:
            return json_response({
                'error': f'Content with ID={data["FK_content"]} does not exist',
                'available_content': execute_query(
                    "SELECT ID_content, Title FROM Content_unit WHERE Content_type = 'event' LIMIT 10", fetch_all=True)
            }), 400
        # Получаем значения с дефолтами
        registration_required = data.get('registration_required', 0)
        contact_person = data.get('contact_person')
        participation_cost = data.get('participation_cost', 0.0)
        # Используем прямой SQL запрос как в других функциях
        def escape_sql(value):
            if value is None:
                return "NULL"
            escaped = str(value).replace("'", "''")
            return f"'{escaped}'"
        # Создаем SQL запрос с прямыми значениями
        query = f"""
        INSERT INTO Event_announcements 
        (Event_datetime, Event_location, Organizer, Registration_required, Contact_person, Participation_cost, FK_content)
        VALUES (
            {escape_sql(data['event_datetime'])},
            {escape_sql(data['event_location'])},
            {escape_sql(data['organizer'])},
            {registration_required},
            {escape_sql(contact_person)},
            {participation_cost},
            {data['FK_content']}
        )
        """
        print(f" SQL запрос для создания события: {query[:200]}...")
        # Пробуем выполнить запрос через прямое соединение
        conn = get_db_connection()
        if not conn:
            return json_response({'error': 'Database connection failed'}), 500
        cursor = conn.cursor()
        try:
            cursor.execute(query)
            conn.commit()
            # Получаем ID созданной записи
            event_id = cursor.lastrowid
            # Если lastrowid = 0, пробуем другой способ
            if event_id == 0:
                cursor.execute("SELECT LAST_INSERT_ID()")
                last_id_result = cursor.fetchone()
                if last_id_result and last_id_result[0]:
                    event_id = last_id_result[0]
            # Если все еще 0, ищем максимальный ID
            if event_id == 0:
                cursor.execute("SELECT MAX(ID_event) FROM Event_announcements")
                max_id_result = cursor.fetchone()
                if max_id_result and max_id_result[0]:
                    event_id = max_id_result[0]
            print(f" Событие создано с ID: {event_id}")
            return json_response({
                'message': 'Event created successfully',
                'event_id': event_id,
                'details': {
                    'event_datetime': data['event_datetime'],
                    'event_location': data['event_location'],
                    'organizer': data['organizer'],
                    'FK_content': data['FK_content']
                }
            }), 201
        except Exception as e:
            conn.rollback()
            print(f" Ошибка при создании события: {e}")
            return json_response({'error': str(e)}), 500
        finally:
            cursor.close()
            conn.close()
    except Exception as e:
        print(f" Общая ошибка в create_event: {e}")
        import traceback
        traceback.print_exc()
        return json_response({'error': str(e)}), 500
@app.route('/api/events/<int:event_id>', methods=['PUT'])
@admin_required
def update_event(event_id):
    """Обновить событие (только для администратора)"""
    try:
        data = request.get_json()
        print(f" Обновление события ID={event_id}")
        print(f" Данные: {data}")
        # Сначала проверим существование события
        check_query = "SELECT * FROM Event_announcements WHERE ID_event = %s"
        existing = execute_query(check_query, (event_id,), fetch_one=True)
        if not existing:
            # Получим список всех существующих событий
            all_events_query = "SELECT ID_event, Event_location, Organizer, FK_content FROM Event_announcements ORDER BY ID_event"
            all_events = execute_query(all_events_query, fetch_all=True) or []
            available_ids = [str(e['ID_event']) for e in all_events]
            return json_response({
                'error': f'Event with ID={event_id} not found',
                'available_event_ids': available_ids,
                'total_events': len(all_events)
            }), 404
        # Проверяем FK_content если он есть в данных
        fk_content = existing['FK_content']
        if 'FK_content' in data:
            try:
                fk_content_value = int(data['FK_content'])
                # Проверяем существование контента
                check_content_query = "SELECT ID_content FROM Content_unit WHERE ID_content = %s"
                content_exists = execute_query(check_content_query, (fk_content_value,), fetch_one=True)
                if not content_exists:
                    return json_response({
                        'error': f'Content with ID={fk_content_value} does not exist'
                    }), 400
                fk_content = fk_content_value
            except ValueError:
                return json_response({'error': 'FK_content must быть целым числом'}, 400)
        # Подготавливаем значения
        event_datetime = data.get('event_datetime', existing['Event_datetime'])
        event_location = data.get('event_location', existing['Event_location'])
        organizer = data.get('organizer', existing['Organizer'])
        registration_required = data.get('registration_required', existing['Registration_required'])
        contact_person = data.get('contact_person', existing['Contact_person'])
        participation_cost = data.get('participation_cost', existing['Participation_cost'])
        # Используем прямой SQL запрос
        def escape_sql(value):
            if value is None:
                return "NULL"
            escaped = str(value).replace("'", "''")
            return f"'{escaped}'"
        # Создаем SQL запрос с прямыми значениями
        query = f"""
        UPDATE Event_announcements 
        SET Event_datetime = {escape_sql(event_datetime)},
            Event_location = {escape_sql(event_location)},
            Organizer = {escape_sql(organizer)},
            Registration_required = {registration_required},
            Contact_person = {escape_sql(contact_person)},
            Participation_cost = {participation_cost},
            FK_content = {fk_content}
        WHERE ID_event = {event_id}
        """
        print(f" SQL запрос: {query[:200]}...")
        result = execute_query(query, commit=True)
        if result is not None:
            if result > 0:
                # Инвалидируем кеш после успешного обновления
                cache.invalidate_pattern(f'api:event:{event_id}')
                cache.invalidate_pattern('api:events:all')
                return json_response({
                    'message': f'Event {event_id} updated successfully',
                    'updated': True,
                    'event_id': event_id,
                    'rows_affected': result
                })
            elif result == 0:
                return json_response({
                    'message': f'No changes made to event {event_id}',
                    'updated': False,
                    'event_id': event_id
                })
        else:
            return json_response({
                'error': 'Failed to update event - database returned None'
            }, 500)
    except Exception as e:
        print(f" Общая ошибка обновления события: {e}")
        import traceback
        traceback.print_exc()
        return json_response({'error': str(e)}), 500
@app.route('/api/events/<int:event_id>', methods=['DELETE'])
@admin_required
def delete_event(event_id):
    """Удалить событие (только для администратора)"""
    try:
        query = "DELETE FROM Event_announcements WHERE ID_event = %s"
        result = execute_query(query, (event_id,), commit=True)
        if result is not None:
            # Инвалидируем кеш после успешного удаления
            cache.invalidate_pattern(f'api:event:{event_id}')
            cache.invalidate_pattern('api:events:all')
            return json_response({'message': 'Event deleted'})
        return json_response({'error': 'Event not found'}), 404
    except Exception as e:
        return json_response({'error': str(e)}), 500
# ========== FORUM_TOPIC ==========
@app.route('/api/forum/topics', methods=['GET'])
@guest_allowed
@cached(timeout=600, key_prefix='api:forum:topics:all')
def get_forum_topics():
    """Получить все темы форума"""
    try:
        query = """
        SELECT ft.*, c.Title, c.Body, c.Publication_date, u.Username as author_name
        FROM Forum_topic ft
        JOIN Content_unit c ON ft.FK_content = c.ID_content
        JOIN Users u ON c.FK_authore = u.ID_users
        ORDER BY ft.ID_topic ASC
        """
        topics = execute_query(query, fetch_all=True)
        if topics:
            for item in topics:
                if item.get('FK_content'):
                    increment_views(item['FK_content'])
        return json_response(topics or [])
    except Exception as e:
        return json_response({'error': str(e)}), 500

@app.route('/api/forum/topics/<int:topic_id>', methods=['GET'])
@guest_allowed
@cached(timeout=600, key_prefix='api:forum:topic:')
def get_forum_topic_by_id(topic_id):
    """Получить тему форума по ID"""
    try:
        query = """
        SELECT ft.*, c.Title, c.Body, c.Publication_date, c.views_count, u.Username as author_name, c.ID_content
        FROM Forum_topic ft
        JOIN Content_unit c ON ft.FK_content = c.ID_content
        JOIN Users u ON c.FK_authore = u.ID_users
        WHERE ft.ID_topic = %s
        """
        topic = execute_query(query, (topic_id,), fetch_one=True)
        if topic:
            # Увеличиваем счетчик просмотров темы
            increment_views(topic.get('ID_content'))
        return json_response(topic)
    except Exception as e:
        return json_response({'error': str(e)}), 500

@app.route('/api/forum/topics', methods=['POST'])
@admin_required
@invalidate_cache('api:forum:')
def create_forum_topic():
    """Создать тему форума (доступно пользователям)"""
    try:
        data = request.get_json()
        print(f" Данные для создания темы: {data}")
        # Получаем ID текущего пользователя
        current_user_id = get_current_user_id()
        if not current_user_id:
            return json_response({'error': 'User not authenticated'}, 401)
        # ВАРИАНТ 1: Если передаем title, body
        if 'title' in data and 'body' in data:
            # Создаем контент
            content_query = """
            INSERT INTO Content_unit (Title, Body, Publication_date, Content_type, FK_authore)
            VALUES (%s, %s, NOW(), 'topic', %s)
            """
            content_id = execute_query(content_query, (
                data['title'],
                data['body'],
                current_user_id
            ), commit=True, return_lastrowid=True)
            # Создаем тему
            topic_query = "INSERT INTO Forum_topic (FK_content) VALUES (%s)"
            topic_id = execute_query(topic_query, (content_id,), commit=True, return_lastrowid=True)
            return json_response({
                'message': 'Forum topic created with new content',
                'topic_id': topic_id,
                'content_id': content_id
            }), 201
        # ВАРИАНТ 2: Если передаем только FK_content (используем существующий контент)
        elif 'FK_content' in data:
            # Проверяем существование контента
            check_query = "SELECT ID_content FROM Content_unit WHERE ID_content = %s AND Content_type = 'topic'"
            content_exists = execute_query(check_query, (data['FK_content'],), fetch_one=True)
            if not content_exists:
                return json_response({
                    'error': f'Content with ID={data["FK_content"]} not found or not a topic'
                }), 400
            # Создаем тему
            topic_query = "INSERT INTO Forum_topic (FK_content) VALUES (%s)"
            topic_id = execute_query(topic_query, (data['FK_content'],), commit=True, return_lastrowid=True)

            return json_response({
                'message': 'Forum topic created with existing content',
                'topic_id': topic_id,
                'FK_content': data['FK_content']
            }), 201
        else:
            return json_response({
                'error': 'Missing required fields',
                'required_options': [
                    'Option 1: title, body (creates new content)',
                    'Option 2: FK_content only (uses existing content)'
                ]
            }), 400
    except Exception as e:
        print(f" Ошибка создания темы: {e}")
        return json_response({'error': str(e)}), 500

@app.route('/api/forum/topics/<int:topic_id>', methods=['PUT'])
@admin_required
def update_forum_topic(topic_id):
    """Обновить тему форума (только для администратора)"""
    try:
        data = request.get_json()
        print(f" Обновление темы ID={topic_id}")
        print(f" Данные: {data}")
        # Сначала проверим существование темы
        check_query = "SELECT * FROM Forum_topic WHERE ID_topic = %s"
        existing = execute_query(check_query, (topic_id,), fetch_one=True)
        if not existing:
            return json_response({'error': f'Topic with ID={topic_id} not found'}), 404
        # Обновить тему форума нельзя, нужно обновить связанный контент
        if 'FK_content' in data:
            # Проверяем существование нового контента
            content_check = "SELECT ID_content FROM Content_unit WHERE ID_content = %s"
            new_content = execute_query(content_check, (data['FK_content'],), fetch_one=True)
            if not new_content:
                return json_response({
                    'error': f'Content with ID={data["FK_content"]} does not exist'
                }), 400
            # Обновляем FK_content в теме
            query = "UPDATE Forum_topic SET FK_content = %s WHERE ID_topic = %s"
            result = execute_query(query, (data['FK_content'], topic_id), commit=True)
            if result is not None:
                # Инвалидируем кеш после успешного обновления
                cache.invalidate_pattern(f'api:forum:topic:{topic_id}')
                cache.invalidate_pattern('api:forum:topics:all')

            return json_response({
                'message': f'Topic {topic_id} updated (FK_content changed)',
                'old_FK_content': existing['FK_content'],
                'new_FK_content': data['FK_content']
            })
        else:
            return json_response({
                'error': 'Only FK_content can be updated for forum topics',
                'note': 'To update title or body, update the related Content_unit record'
            }), 400
    except Exception as e:
        print(f" Ошибка обновления темы: {e}")
        return json_response({'error': str(e)}), 500

@app.route('/api/forum/topics/<int:topic_id>', methods=['DELETE'])
@admin_required
def delete_forum_topic(topic_id):
    """Удалить тему форума (только для администратора)"""
    try:
        # Сначала получаем FK_content
        query = "SELECT FK_content FROM Forum_topic WHERE ID_topic = %s"
        topic = execute_query(query, (topic_id,), fetch_one=True)
        if not topic:
            return json_response({'error': 'Topic not found'}), 404
        # Удаляем тему
        delete_topic_query = "DELETE FROM Forum_topic WHERE ID_topic = %s"
        execute_query(delete_topic_query, (topic_id,), commit=True)
        # Удаляем связанный контент
        delete_content_query = "DELETE FROM Content_unit WHERE ID_content = %s"
        execute_query(delete_content_query, (topic['FK_content'],), commit=True)
        # Инвалидируем кеш после успешного удаления
        cache.invalidate_pattern(f'api:forum:topic:{topic_id}')
        cache.invalidate_pattern('api:forum:topics:all')
        return json_response({'message': 'Forum topic deleted'})
    except Exception as e:
        return json_response({'error': str(e)}), 500

# ========== FORUM_POST ==========
@app.route('/api/forum/posts', methods=['GET'])
@guest_allowed
@cached(timeout=300, key_prefix='api:forum:posts:all')
def get_forum_posts():
    """Получить все сообщения форума"""
    try:
        query = "SELECT * FROM Forum_post ORDER BY ID_post ASC"
        posts = execute_query(query, fetch_all=True)
        return json_response(posts or [])
    except Exception as e:
        return json_response({'error': str(e)}), 500

@app.route('/api/forum/posts/<int:post_id>', methods=['GET'])
@guest_allowed
@cached(timeout=300, key_prefix='api:forum:post:')
def get_forum_post_by_id(post_id):
    """Получить сообщение форума по ID"""
    try:
        query = """
        SELECT fp.*, ft.ID_topic as topic_id, 
               (SELECT Title FROM Content_unit WHERE ID_content = ft.FK_content) as topic_title
        FROM Forum_post fp
        JOIN Forum_topic ft ON fp.FK_topic = ft.ID_topic
        WHERE fp.ID_post = %s
        """
        post = execute_query(query, (post_id,), fetch_one=True)
        if post:
            return json_response(post)
        return json_response({'error': 'Forum post not found'}), 404
    except Exception as e:
        return json_response({'error': str(e)}), 500


@app.route('/api/forum/posts', methods=['POST'])
@user_required
@invalidate_cache('api:forum:posts:')
def create_forum_post():
    """Создать сообщение на форуме (пользователи создают в теме, админы могут отвечать)"""
    try:
        data = request.get_json()
        print(f"Создание сообщения форума: {data}")

        is_admin = session.get('is_admin', False)
        username = session.get('username')
        current_user_id = get_current_user_id()

        print(f"Пользователь: {username}, ID: {current_user_id}, Админ: {is_admin}")

        # Если администратор пытается ответить на сообщение
        if is_admin and 'FK_post' in data:
            # Администратор отвечает на существующее сообщение
            return create_admin_reply(data, current_user_id, username)

        # Обычное создание сообщения в теме (для всех пользователей)
        required_fields = ['FK_topic', 'Message']
        if not all(field in data for field in required_fields):
            missing = [field for field in required_fields if field not in data]
            return json_response({
                'error': 'Missing required fields',
                'missing_fields': missing,
                'note': 'FK_topic and Message are required for creating posts'
            }), 400

        # Проверяем существование темы
        topic_check_query = "SELECT ID_topic FROM Forum_topic WHERE ID_topic = %s"
        topic_exists = execute_query(topic_check_query, (data['FK_topic'],), fetch_one=True)

        if not topic_exists:
            return json_response({
                'error': f'Topic with ID={data["FK_topic"]} does not exist'
            }), 400

        # Создаем сообщение
        query = "INSERT INTO Forum_post (FK_topic, Message) VALUES (%s, %s)"
        post_id = execute_query(query, (data['FK_topic'], data['Message']),
                                commit=True, return_lastrowid=True)

        if post_id:
            cache.invalidate_pattern('api:forum:posts:all')

            return json_response({
                'message': 'Forum post created successfully',
                'post_id': post_id,
                'user_info': {
                    'username': username,
                    'is_admin': is_admin,
                    'user_id': current_user_id
                },
                'post_details': {
                    'FK_topic': data['FK_topic'],
                    'message_preview': data['Message'][:50] + ('...' if len(data['Message']) > 50 else '')
                }
            }), 201
        else:
            return json_response({'error': 'Failed to create post'}, 500)

    except Exception as e:
        print(f"Ошибка создания сообщения: {e}")
        return json_response({'error': str(e)}), 500


def create_admin_reply(data, current_user_id, username):
    """Создать ответ администратора на существующее сообщение"""
    try:
        required_fields = ['FK_post', 'Answer']
        if not all(field in data for field in required_fields):
            missing = [field for field in required_fields if field not in data]
            return json_response({
                'error': 'Missing required fields for admin reply',
                'missing_fields': missing,
                'note': 'FK_post and Answer are required for admin replies'
            }), 400

        # Проверяем существование сообщения
        post_check_query = """
        SELECT fp.ID_post, fp.Message, fp.FK_topic, ft.ID_topic
        FROM Forum_post fp
        JOIN Forum_topic ft ON fp.FK_topic = ft.ID_topic
        WHERE fp.ID_post = %s
        """
        original_post = execute_query(post_check_query, (data['FK_post'],), fetch_one=True)

        if not original_post:
            return json_response({
                'error': f'Post with ID={data["FK_post"]} does not exist'
            }), 404

        # Проверяем, не ответил ли уже администратор
        if original_post.get('Answer'):
            return json_response({
                'warning': f'Post {data["FK_post"]} already has an answer',
                'existing_answer': original_post['Answer'][:100],
                'action': 'Use PUT to update the answer instead'
            }), 400

        # Обновляем сообщение, добавляя ответ администратора
        def escape_sql(value):
            if value is None:
                return "NULL"
            escaped = str(value).replace("'", "''")
            return f"'{escaped}'"

        query = f"""
        UPDATE Forum_post 
        SET Answer = {escape_sql(data['Answer'])}
        WHERE ID_post = {data['FK_post']}
        """

        result = execute_query(query, commit=True)

        if result is not None and result > 0:
            cache.invalidate_pattern(f'api:forum:post:{data["FK_post"]}')
            cache.invalidate_pattern('api:forum:posts:all')

            return json_response({
                'message': 'Admin reply added successfully',
                'original_post_id': data['FK_post'],
                'reply_details': {
                    'original_message': original_post['Message'][:100],
                    'admin_answer': data['Answer'][:100],
                    'topic_id': original_post['FK_topic'],
                    'answered_by': username,
                    'admin_id': current_user_id
                },
                'note': 'Answer was added to the existing post, not created as new post'
            }), 201
        else:
            return json_response({'error': 'Failed to add admin reply'}, 500)

    except Exception as e:
        print(f"Ошибка создания ответа администратора: {e}")
        return json_response({'error': str(e)}), 500


@app.route('/api/forum/posts/<int:post_id>', methods=['PUT'])
@user_required
def update_forum_post(post_id):
    """Обновить сообщение форума (пользователи обновляют Message, админы обновляют Answer)"""
    try:
        data = request.get_json()
        print(f"Обновление сообщения {post_id}: {data}")

        is_admin = session.get('is_admin', False)
        username = session.get('username')
        current_user_id = get_current_user_id()

        # Проверяем существование сообщения
        check_query = "SELECT ID_post, Message, Answer FROM Forum_post WHERE ID_post = %s"
        existing = execute_query(check_query, (post_id,), fetch_one=True)

        if not existing:
            return json_response({'error': f'Post with ID={post_id} not found'}, 404)

        # Определяем, что можно обновлять в зависимости от роли
        changes = {}

        if is_admin:
            # Администраторы могут обновлять Answer и Message
            if 'Answer' in data:
                # Обновляем ответ администратора
                query = "UPDATE Forum_post SET Answer = %s WHERE ID_post = %s"
                result = execute_query(query, (data['Answer'], post_id), commit=True)

                if result is not None and result > 0:
                    changes['Answer'] = {
                        'old': existing['Answer'],
                        'new': data['Answer'][:50] if data['Answer'] else None
                    }

            if 'Message' in data:
                # Администраторы могут также обновлять сообщение
                query = "UPDATE Forum_post SET Message = %s WHERE ID_post = %s"
                result = execute_query(query, (data['Message'], post_id), commit=True)

                if result is not None and result > 0:
                    changes['Message'] = {
                        'old': existing['Message'],
                        'new': data['Message'][:50]
                    }

        else:
            # Обычные пользователи могут обновлять только Message
            if 'Answer' in data:
                return json_response({
                    'error': 'Only administrators can modify Answer field',
                    'user_is_admin': False,
                    'current_answer': existing['Answer'][:50] if existing['Answer'] else None
                }), 403

            if 'Message' in data:
                # Пользователи обновляют свое сообщение
                query = "UPDATE Forum_post SET Message = %s WHERE ID_post = %s"
                result = execute_query(query, (data['Message'], post_id), commit=True)

                if result is not None and result > 0:
                    changes['Message'] = {
                        'old': existing['Message'],
                        'new': data['Message'][:50]
                    }

        # Если были изменения, инвалидируем кеш и возвращаем ответ
        if changes:
            cache.invalidate_pattern(f'api:forum:post:{post_id}')
            cache.invalidate_pattern('api:forum:posts:all')

            return json_response({
                'message': f'Post {post_id} updated successfully',
                'updated': True,
                'post_id': post_id,
                'user_info': {
                    'username': username,
                    'is_admin': is_admin
                },
                'changes': changes,
                'updated_by': 'administrator' if is_admin else 'user'
            })
        else:
            # Нет изменений
            return json_response({
                'message': 'No changes made to post',
                'updated': False,
                'post_id': post_id,
                'note': 'Check if you provided valid fields to update'
            })
    except Exception as e:
        print(f"Ошибка обновления сообщения: {e}")
        return json_response({'error': str(e)}), 500
@app.route('/api/forum/posts/<int:post_id>', methods=['DELETE'])
@user_required
def delete_forum_post(post_id):
    """Удалить сообщение форума (все авторизованные пользователи)"""
    try:
        # Проверяем существование сообщения
        query_check = "SELECT ID_post FROM Forum_post WHERE ID_post = %s"
        post_exists = execute_query(query_check, (post_id,))
        if not post_exists or (isinstance(post_exists, list) and len(post_exists) == 0):
            return json_response({'error': 'Сообщение не найдено'}, 404)
        # Удаляем сообщение (все авторизованные могут удалять)
        query_delete = "DELETE FROM Forum_post WHERE ID_post = %s"
        result_delete = execute_query(query_delete, (post_id,), commit=True)
        if isinstance(result_delete, int) and result_delete > 0:
            cache.invalidate_pattern(f'api:forum:post:{post_id}')
            cache.invalidate_pattern('api:forum:posts:all')
            return json_response({'message': 'Сообщение удалено'})
        return json_response({'error': 'Сообщение не найдено'}, 404)
    except Exception as e:
        return json_response({'error': str(e)}), 500
# ========== HISTORICAL_CATALOG ==========
@app.route('/api/historical', methods=['GET'])
@guest_allowed
@cached(timeout=1200, key_prefix='api:historical:all')
def get_historical():
    """Получить всю историю с фотографиями"""
    try:
        query = """
        SELECT 
            h.*, 
            u.Username as author_name,
            m.file_path as photo_path
        FROM Historical_catalog h
        JOIN Users u ON h.FK_author = u.ID_users
        LEFT JOIN Media_file m ON m.FK_history = h.ID_history AND m.File_type = 'image'
        ORDER BY h.ID_history ASC
        """
        historical = execute_query(query, fetch_all=True)
        return json_response(historical or [])
    except Exception as e:
        return json_response({'error': str(e)}), 500

@app.route('/api/historical/<int:history_id>', methods=['GET'])
@guest_allowed
@cached(timeout=1200, key_prefix='api:historical:')
def get_historical_by_id(history_id):
    """Получить историческую запись по ID с фотографиями"""
    try:
        query = """
        SELECT 
            h.*, 
            u.Username as author_name,
            m.file_path as photo_path
        FROM Historical_catalog h
        JOIN Users u ON h.FK_author = u.ID_users
        LEFT JOIN Media_file m ON m.FK_history = h.ID_history AND m.File_type = 'image'
        WHERE h.ID_history = %s
        """
        historical = execute_query(query, (history_id,), fetch_one=True)
        if historical:
            return json_response(historical)
        return json_response({'error': 'Historical record not found'}), 404
    except Exception as e:
        return json_response({'error': str(e)}), 500

@app.route('/api/historical', methods=['POST'])
@admin_required
@invalidate_cache('api:historical:')
def create_historical():
    """Создать историческую запись (только для администратора)"""
    try:
        data = request.get_json()
        print(f" Получены данные для создания исторической записи: {data}")
        required_fields = ['Title', 'Body', 'Event_date']
        if not all(field in data for field in required_fields):
            missing = [field for field in required_fields if field not in data]
            return json_response({
                'error': 'Missing required fields',
                'missing_fields': missing
            }), 400
        # Получаем ID текущего пользователя (автора)
        current_user_id = get_current_user_id()
        if not current_user_id:
            return json_response({'error': 'User not authenticated'}, 401)
        # Используем прямой SQL запрос
        def escape_sql(value):
            if value is None:
                return "NULL"
            escaped = str(value).replace("'", "''")
            return f"'{escaped}'"
        # Создаем SQL запрос с прямыми значениями
        query = f"""
        INSERT INTO Historical_catalog (Title, Body, Event_date, FK_author)
        VALUES (
            {escape_sql(data['Title'])},
            {escape_sql(data['Body'])},
            {escape_sql(data['Event_date'])},
            {current_user_id}
        )
        """
        print(f" SQL запрос: {query[:200]}...")
        # Выполняем запрос через прямое соединение
        conn = get_db_connection()
        if not conn:
            return json_response({'error': 'Database connection failed'}), 500
        cursor = conn.cursor()
        try:
            cursor.execute(query)
            conn.commit()
            # Получаем ID созданной записи
            history_id = cursor.lastrowid
            # Если lastrowid = 0, пробуем другой способ
            if history_id == 0:
                cursor.execute("SELECT LAST_INSERT_ID()")
                last_id_result = cursor.fetchone()
                if last_id_result and last_id_result[0]:
                    history_id = last_id_result[0]
            # Если все еще 0, ищем максимальный ID
            if history_id == 0:
                cursor.execute("SELECT MAX(ID_history) FROM Historical_catalog")
                max_id_result = cursor.fetchone()
                if max_id_result and max_id_result[0]:
                    history_id = max_id_result[0]
            print(f" Историческая запись создана с ID: {history_id}")
            return json_response({
                'message': 'Historical record created successfully',
                'history_id': history_id,
                'details': {
                    'Title': data['Title'],
                    'Event_date': data['Event_date'],
                    'FK_author': current_user_id
                }
            }), 201
        except Exception as e:
            conn.rollback()
            print(f" Ошибка при создании исторической записи: {e}")
            return json_response({'error': str(e)}), 500
        finally:
            cursor.close()
            conn.close()
    except Exception as e:
        print(f" Общая ошибка в create_historical: {e}")
        import traceback
        traceback.print_exc()
        return json_response({'error': str(e)}), 500

@app.route('/api/historical/<int:history_id>', methods=['PUT'])
@admin_required
def update_historical(history_id):
    """Обновить историческую запись (только для администратора)"""
    try:
        data = request.get_json()
        print(f" Обновление исторической записи ID={history_id}")
        print(f" Данные: {data}")
        # Сначала проверим существование записи
        check_query = "SELECT * FROM Historical_catalog WHERE ID_history = %s"
        existing = execute_query(check_query, (history_id,), fetch_one=True)
        if not existing:
            return json_response({'error': f'Historical record with ID={history_id} not found'}), 404
        # Используем существующие значения по умолчанию
        title = data.get('Title', existing['Title'])
        body = data.get('Body', existing['Body'])
        event_date = data.get('Event_date', existing['Event_date'])
        fk_author = data.get('FK_author', existing['FK_author'])
        # Если передали FK_author, проверяем существование автора
        if 'FK_author' in data:
            author_check = "SELECT ID_users FROM Users WHERE ID_users = %s"
            author_exists = execute_query(author_check, (fk_author,), fetch_one=True)
            if not author_exists:
                return json_response({
                    'error': f'Author with ID={fk_author} does not exist'
                }), 400
        # Используем прямой SQL запрос как в других функциях
        def escape_sql(value):
            if value is None:
                return "NULL"
            escaped = str(value).replace("'", "''")
            return f"'{escaped}'"
        # Создаем SQL запрос с прямыми значениями
        query = f"""
        UPDATE Historical_catalog 
        SET Title = {escape_sql(title)},
            Body = {escape_sql(body)},
            Event_date = {escape_sql(event_date)},
            FK_author = {fk_author}
        WHERE ID_history = {history_id}
        """
        print(f" SQL запрос: {query[:200]}...")
        result = execute_query(query, commit=True)
        if result is not None:
            if result > 0:
                # Инвалидируем кеш после успешного обновления
                cache.invalidate_pattern(f'api:historical:{history_id}')
                cache.invalidate_pattern('api:historical:all')
                return json_response({
                    'message': f'Historical record {history_id} updated successfully',
                    'updated': True,
                    'history_id': history_id,
                    'rows_affected': result
                })
            elif result == 0:
                # Проверяем, совпадают ли значения
                values_match = (
                        title == existing['Title'] and
                        body == existing['Body'] and
                        event_date == existing['Event_date'] and
                        fk_author == existing['FK_author']
                )
                return json_response({
                    'message': f'No changes made to historical record {history_id}',
                    'updated': False,
                    'history_id': history_id,
                    'values_match': values_match
                })
        else:
            return json_response({
                'error': 'Failed to update historical record - database returned None'
            }, 500)
    except Exception as e:
        print(f" Общая ошибка обновления исторической записи: {e}")
        return json_response({'error': str(e)}), 500

@app.route('/api/historical/<int:history_id>', methods=['DELETE'])
@admin_required
def delete_historical(history_id):
    """Удалить историческую запись (только для администратора)"""
    try:
        query = "DELETE FROM Historical_catalog WHERE ID_history = %s"
        result = execute_query(query, (history_id,), commit=True)
        if result is not None:
            # Инвалидируем кеш после успешного удаления
            cache.invalidate_pattern(f'api:historical:{history_id}')
            cache.invalidate_pattern('api:historical:all')
            return json_response({'message': 'Historical record deleted'})
        return json_response({'error': 'Historical record not found'}), 404
    except Exception as e:
        return json_response({'error': str(e)}), 500

# ========== ATTRACTION ==========
@app.route('/api/attractions', methods=['GET'])
@guest_allowed
@cached(timeout=1200, key_prefix='api:attractions:all')
def get_attractions():
    """Получить все достопримечательности с фотографиями"""
    try:
        query = """
        SELECT 
            a.*, 
            h.Title as historical_title,
            DATE_FORMAT(h.Event_date, '%d.%m.%Y') as historical_date,
            m.file_path as photo_path
        FROM Attraction a
        LEFT JOIN Historical_catalog h ON a.FK_history = h.ID_history
        LEFT JOIN Media_file m ON m.FK_attraction = a.ID_attraction AND m.File_type = 'image'
        ORDER BY a.ID_attraction ASC
        """
        attractions = execute_query(query, fetch_all=True)
        return json_response(attractions or [])
    except Exception as e:
        return json_response({'error': str(e)}), 500

@app.route('/api/attractions/<int:attraction_id>', methods=['GET'])
@guest_allowed
@cached(timeout=1200, key_prefix='api:attraction:')
def get_attraction_by_id(attraction_id):
    """Получить достопримечательность по ID с фотографиями"""
    try:
        query = """
        SELECT 
            a.*, 
            h.Title as historical_title,
            DATE_FORMAT(h.Event_date, '%d.%m.%Y') as historical_date,
            m.file_path as photo_path
        FROM Attraction a
        LEFT JOIN Historical_catalog h ON a.FK_history = h.ID_history
        LEFT JOIN Media_file m ON m.FK_attraction = a.ID_attraction AND m.File_type = 'image'
        WHERE a.ID_attraction = %s
        """
        attraction = execute_query(query, (attraction_id,), fetch_one=True)
        if attraction:
            return json_response(attraction)
        return json_response({'error': 'Attraction not found'}), 404
    except Exception as e:
        return json_response({'error': str(e)}), 500

@app.route('/api/attractions', methods=['POST'])
@admin_required
@invalidate_cache('api:attractions:')
def create_attraction():
    """Создать достопримечательность (только для администратора)"""
    try:
        data = request.get_json()
        print(f"📥 Получены данные для создания достопримечательности: {data}")
        required_fields = ['Name', 'Description', 'Location_address']
        if not all(field in data for field in required_fields):
            missing = [field for field in required_fields if field not in data]
            return json_response({
                'error': 'Missing required fields',
                'missing_fields': missing
            }), 400
        # Проверяем FK_history если он есть
        fk_history = data.get('FK_history')
        if fk_history:
            history_check_query = "SELECT ID_history FROM Historical_catalog WHERE ID_history = %s"
            history_exists = execute_query(history_check_query, (fk_history,), fetch_one=True)
            if not history_exists:
                return json_response({
                    'error': f'Historical record with ID={fk_history} does not exist',
                    'available_history': execute_query("SELECT ID_history, Title FROM Historical_catalog LIMIT 10",
                                                       fetch_all=True)
                }), 400
        # Используем прямой SQL запрос
        def escape_sql(value):
            if value is None:
                return "NULL"
            escaped = str(value).replace("'", "''")
            return f"'{escaped}'"
        # Создаем SQL запрос
        query = f"""
        INSERT INTO Attraction (Name, Description, Location_address, FK_history)
        VALUES (
            {escape_sql(data['Name'])},
            {escape_sql(data['Description'])},
            {escape_sql(data['Location_address'])},
            {fk_history if fk_history else 'NULL'}
        )
        """
        print(f" SQL запрос: {query[:200]}...")
        # Выполняем запрос через прямое соединение
        conn = get_db_connection()
        if not conn:
            return json_response({'error': 'Database connection failed'}), 500
        cursor = conn.cursor()
        try:
            cursor.execute(query)
            conn.commit()
            # Получаем ID созданной записи
            attraction_id = cursor.lastrowid
            # Если lastrowid = 0, пробуем другой способ
            if attraction_id == 0:
                cursor.execute("SELECT LAST_INSERT_ID()")
                last_id_result = cursor.fetchone()
                if last_id_result and last_id_result[0]:
                    attraction_id = last_id_result[0]
            # Если все еще 0, ищем максимальный ID
            if attraction_id == 0:
                cursor.execute("SELECT MAX(ID_attraction) FROM Attraction")
                max_id_result = cursor.fetchone()
                if max_id_result and max_id_result[0]:
                    attraction_id = max_id_result[0]
            print(f" Достопримечательность создана с ID: {attraction_id}")
            return json_response({
                'message': 'Attraction created successfully',
                'attraction_id': attraction_id,
                'details': {
                    'Name': data['Name'],
                    'Description_length': len(data['Description']),
                    'Location_address': data['Location_address'],
                    'FK_history': fk_history
                }
            }), 201
        except Exception as e:
            conn.rollback()
            print(f" Ошибка при создании достопримечательности: {e}")
            return json_response({'error': str(e)}), 500
        finally:
            cursor.close()
            conn.close()
    except Exception as e:
        print(f" Общая ошибка в create_attraction: {e}")
        import traceback
        traceback.print_exc()
        return json_response({'error': str(e)}), 500

@app.route('/api/attractions/<int:attraction_id>', methods=['PUT'])
@admin_required
def update_attraction(attraction_id):
    """Обновить достопримечательность (только для администратора)"""
    try:
        data = request.get_json()
        print(f" Обновление достопримечательности ID={attraction_id}")
        print(f" Данные: {data}")
        # Сначала проверим существование
        check_query = "SELECT * FROM Attraction WHERE ID_attraction = %s"
        existing = execute_query(check_query, (attraction_id,), fetch_one=True)
        if not existing:
            return json_response({'error': f'Attraction with ID={attraction_id} not found'}), 404
        # Используем существующие значения по умолчанию
        name = data.get('Name', existing['Name'])
        description = data.get('Description', existing['Description'])
        location_address = data.get('Location_address', existing['Location_address'])
        fk_history = data.get('FK_history', existing['FK_history'])
        # Если передали FK_history, проверяем
        if 'FK_history' in data and data['FK_history'] is not None:
            history_check = "SELECT ID_history FROM Historical_catalog WHERE ID_history = %s"
            history_exists = execute_query(history_check, (data['FK_history'],), fetch_one=True)
            if not history_exists:
                return json_response({
                    'error': f'Historical record with ID={data["FK_history"]} does not exist'
                }), 400
        # Используем прямой SQL запрос
        def escape_sql(value):
            if value is None:
                return "NULL"
            escaped = str(value).replace("'", "''")
            return f"'{escaped}'"
        # Создаем SQL запрос
        query = f"""
        UPDATE Attraction 
        SET Name = {escape_sql(name)},
            Description = {escape_sql(description)},
            Location_address = {escape_sql(location_address)},
            FK_history = {fk_history if fk_history is not None else 'NULL'}
        WHERE ID_attraction = {attraction_id}
        """
        print(f" SQL запрос: {query[:200]}...")
        result = execute_query(query, commit=True)
        if result is not None:
            if result > 0:
                # Инвалидируем кеш после успешного обновления
                cache.invalidate_pattern(f'api:attraction:{attraction_id}')
                cache.invalidate_pattern('api:attractions:all')

                return json_response({
                    'message': f'Attraction {attraction_id} updated successfully',
                    'updated': True,
                    'attraction_id': attraction_id,
                    'rows_affected': result
                })
            elif result == 0:
                return json_response({
                    'message': f'No changes made to attraction {attraction_id}',
                    'updated': False,
                    'attraction_id': attraction_id
                })
        else:
            return json_response({
                'error': 'Failed to update attraction - database returned None'
            }, 500)
    except Exception as e:
        print(f" Общая ошибка обновления достопримечательности: {e}")
        return json_response({'error': str(e)}), 500

@app.route('/api/attractions/<int:attraction_id>', methods=['DELETE'])
@admin_required
def delete_attraction(attraction_id):
    """Удалить достопримечательность (только для администратора)"""
    try:
        query = "DELETE FROM Attraction WHERE ID_attraction = %s"
        result = execute_query(query, (attraction_id,), commit=True)
        if result is not None:
            # Инвалидируем кеш после успешного удаления
            cache.invalidate_pattern(f'api:attraction:{attraction_id}')
            cache.invalidate_pattern('api:attractions:all')
            return json_response({'message': 'Attraction deleted'})
        return json_response({'error': 'Attraction not found'}), 404
    except Exception as e:
        return json_response({'error': str(e)}), 500

# ========== HONOR_BOARD ==========
@app.route('/api/honor_board', methods=['GET'])
@guest_allowed
@cached(timeout=1200, key_prefix='api:honor_board:all')
def get_honor_board():
    """Получить все записи доски почета с фотографиями"""
    try:
        query = """
        SELECT 
            hb.*, 
            u.Username as author_name,
            m.file_path as photo_path
        FROM Honor_board hb
        JOIN Users u ON hb.FK_author = u.ID_users
        LEFT JOIN Media_file m ON m.ID_file = hb.FK_media AND m.File_type = 'image'
        ORDER BY hb.ID_honor ASC
        """
        honor_board = execute_query(query, fetch_all=True)
        return json_response(honor_board or [])
    except Exception as e:
        print(f"Ошибка получения доски почета: {e}")
        return json_response({'error': str(e)}, 500)

@app.route('/api/honor_board/<int:honor_id>', methods=['GET'])
@guest_allowed
@cached(timeout=1200, key_prefix='api:honor_board:')
def get_honor_by_id(honor_id):
    """Получить запись доски почета по ID с фотографиями"""
    try:
        query = """
        SELECT 
            hb.*, 
            u.Username as author_name,
            m.file_path as photo_path
        FROM Honor_board hb
        JOIN Users u ON hb.FK_author = u.ID_users
        LEFT JOIN Media_file m ON m.ID_file = hb.FK_media AND m.File_type = 'image'
        WHERE hb.ID_honor = %s
        """
        honor = execute_query(query, (honor_id,), fetch_one=True)
        if honor:
            return json_response(honor)
        return json_response({'error': 'Honor record not found'}), 404
    except Exception as e:
        print(f"Ошибка получения записи доски почета {honor_id}: {e}")
        return json_response({'error': str(e)}), 500

@app.route('/api/honor_board', methods=['POST'])
@admin_required
@invalidate_cache('api:honor_board:')
def create_honor_board():
    """Создать запись на доске почета (только для администратора)"""
    try:
        data = request.get_json()
        print(f" Получены данные для создания записи на доске почета: {data}")
        required_fields = ['Full_name', 'Achievements', 'Award_date']
        if not all(field in data for field in required_fields):
            missing = [field for field in required_fields if field not in data]
            return json_response({
                'error': 'Missing required fields',
                'missing_fields': missing
            }), 400
        # Получаем ID текущего пользователя (автора)
        current_user_id = get_current_user_id()
        if not current_user_id:
            return json_response({'error': 'User not authenticated'}, 401)
        # Проверяем FK_media если он есть
        fk_media = data.get('FK_media')
        if fk_media:
            media_check_query = "SELECT ID_file FROM Media_file WHERE ID_file = %s"
            media_exists = execute_query(media_check_query, (fk_media,), fetch_one=True)

            if not media_exists:
                return json_response({
                    'error': f'Media file with ID={fk_media} does not exist',
                    'note': 'First create a media file or leave FK_media empty'
                }), 400
        # Используем прямой SQL запрос
        def escape_sql(value):
            if value is None:
                return "NULL"
            escaped = str(value).replace("'", "''")
            return f"'{escaped}'"
        # Создаем SQL запрос
        query = f"""
        INSERT INTO Honor_board (Full_name, Achievements, Award_date, Biography, FK_media, FK_author)
        VALUES (
            {escape_sql(data['Full_name'])},
            {escape_sql(data['Achievements'])},
            {escape_sql(data['Award_date'])},
            {escape_sql(data.get('Biography'))},
            {fk_media if fk_media else 'NULL'},
            {current_user_id}
        )
        """
        print(f" SQL запрос: {query[:200]}...")
        # Выполняем запрос через прямое соединение
        conn = get_db_connection()
        if not conn:
            return json_response({'error': 'Database connection failed'}), 500
        cursor = conn.cursor()
        try:
            cursor.execute(query)
            conn.commit()
            # Получаем ID созданной записи
            honor_id = cursor.lastrowid
            # Если lastrowid = 0, пробуем другой способ
            if honor_id == 0:
                cursor.execute("SELECT LAST_INSERT_ID()")
                last_id_result = cursor.fetchone()
                if last_id_result and last_id_result[0]:
                    honor_id = last_id_result[0]
            # Если все еще 0, ищем максимальный ID
            if honor_id == 0:
                cursor.execute("SELECT MAX(ID_honor) FROM Honor_board")
                max_id_result = cursor.fetchone()
                if max_id_result and max_id_result[0]:
                    honor_id = max_id_result[0]
            print(f" Запись на доске почета создана с ID: {honor_id}")
            return json_response({
                'message': 'Honor board record created successfully',
                'honor_id': honor_id,
                'details': {
                    'Full_name': data['Full_name'],
                    'Achievements': data['Achievements'],
                    'Award_date': data['Award_date'],
                    'FK_author': current_user_id
                }
            }), 201
        except Exception as e:
            conn.rollback()
            print(f" Ошибка при создании записи на доске почета: {e}")
            return json_response({'error': str(e)}), 500
        finally:
            cursor.close()
            conn.close()
    except Exception as e:
        print(f" Общая ошибка в create_honor_board: {e}")
        import traceback
        traceback.print_exc()
        return json_response({'error': str(e)}), 500

@app.route('/api/honor_board/<int:honor_id>', methods=['PUT'])
@admin_required
def update_honor_board(honor_id):
    """Обновить запись на доске почета (только для администратора)"""
    try:
        data = request.get_json()
        print(f" Обновление записи на доске почета ID={honor_id}")
        print(f" Данные: {data}")
        # Сначала проверим существование
        check_query = "SELECT * FROM Honor_board WHERE ID_honor = %s"
        existing = execute_query(check_query, (honor_id,), fetch_one=True)
        if not existing:
            return json_response({'error': f'Honor board record with ID={honor_id} not found'}), 404
        # Используем существующие значения по умолчанию
        full_name = data.get('Full_name', existing['Full_name'])
        achievements = data.get('Achievements', existing['Achievements'])
        award_date = data.get('Award_date', existing['Award_date'])
        biography = data.get('Biography', existing['Biography'])
        fk_media = data.get('FK_media', existing['FK_media'])
        fk_author = data.get('FK_author', existing['FK_author'])
        # Проверяем FK_author если он передается
        if 'FK_author' in data:
            author_check = "SELECT ID_users FROM Users WHERE ID_users = %s"
            author_exists = execute_query(author_check, (fk_author,), fetch_one=True)
            if not author_exists:
                return json_response({
                    'error': f'Author with ID={fk_author} does not exist'
                }), 400
        # Проверяем FK_media если он передается
        if 'FK_media' in data and data['FK_media'] is not None:
            media_check = "SELECT ID_file FROM Media_file WHERE ID_file = %s"
            media_exists = execute_query(media_check, (data['FK_media'],), fetch_one=True)
            if not media_exists:
                return json_response({
                    'error': f'Media file with ID={data["FK_media"]} does not exist'
                }), 400
        # Используем прямой SQL запрос
        def escape_sql(value):
            if value is None:
                return "NULL"
            escaped = str(value).replace("'", "''")
            return f"'{escaped}'"
        # Создаем SQL запрос
        query = f"""
        UPDATE Honor_board 
        SET Full_name = {escape_sql(full_name)},
            Achievements = {escape_sql(achievements)},
            Award_date = {escape_sql(award_date)},
            Biography = {escape_sql(biography)},
            FK_media = {fk_media if fk_media is not None else 'NULL'},
            FK_author = {fk_author}
        WHERE ID_honor = {honor_id}
        """
        print(f" SQL запрос: {query[:200]}...")
        result = execute_query(query, commit=True)
        if result is not None:
            if result > 0:
                # Инвалидируем кеш после успешного обновления
                cache.invalidate_pattern(f'api:honor_board:{honor_id}')
                cache.invalidate_pattern('api:honor_board:all')
                return json_response({
                    'message': f'Honor board record {honor_id} updated successfully',
                    'updated': True,
                    'honor_id': honor_id,
                    'rows_affected': result
                })
            elif result == 0:
                return json_response({
                    'message': f'No changes made to honor board record {honor_id}',
                    'updated': False,
                    'honor_id': honor_id
                })
        else:
            return json_response({
                'error': 'Failed to update honor board record - database returned None'
            }, 500)
    except Exception as e:
        print(f" Общая ошибка обновления записи на доске почета: {e}")
        return json_response({'error': str(e)}), 500

@app.route('/api/honor_board/<int:honor_id>', methods=['DELETE'])
@admin_required
def delete_honor_board(honor_id):
    """Удалить запись с доски почета (только для администратора)"""
    try:
        query = "DELETE FROM Honor_board WHERE ID_honor = %s"
        result = execute_query(query, (honor_id,), commit=True)
        if result is not None:
            # Инвалидируем кеш после успешного удаления
            cache.invalidate_pattern(f'api:honor_board:{honor_id}')
            cache.invalidate_pattern('api:honor_board:all')
            return json_response({'message': 'Honor board record deleted'})
        return json_response({'error': 'Honor board record not found'}), 404
    except Exception as e:
        return json_response({'error': str(e)}), 500

# ========== MEDIA_FILE ==========
@app.route('/api/media', methods=['GET'])
@admin_required
@cached(timeout=300, key_prefix='api:media:all')
def get_media():
    """Получить все медиафайлы (только для администратора)"""
    try:
        query = "SELECT * FROM Media_file ORDER BY ID_file ASC"
        media = execute_query(query, fetch_all=True)
        return json_response(media or [])
    except Exception as e:
        return json_response({'error': str(e)}), 500

@app.route('/api/media/<int:media_id>', methods=['GET'])
@admin_required
@cached(timeout=300, key_prefix=lambda: f'api:media:{request.view_args.get("media_id")}')
def get_media_by_id(media_id):
    """Получить медиафайл по ID (только для администратора)"""
    try:
        query = "SELECT * FROM Media_file WHERE ID_file = %s"
        media = execute_query(query, (media_id,), fetch_one=True)
        if media:
            return json_response(media)
        return json_response({'error': 'Media file not found'}), 404
    except Exception as e:
        return json_response({'error': str(e)}), 500

@app.route('/api/media', methods=['POST'])
@admin_required
@invalidate_cache('api:media:')
def create_media():
    """Создать медиафайл (доступно только администраторам)"""
    try:
        data = request.get_json()
        print(f" Получены данные для создания медиафайла: {data}")
        required_fields = ['File_name', 'file_path', 'File_type']
        if not all(field in data for field in required_fields):
            missing = [field for field in required_fields if field not in data]
            return json_response({
                'error': 'Missing required fields',
                'missing_fields': missing
            }), 400
        # Проверяем FK_content если он есть
        fk_content = data.get('FK_content')
        if fk_content:
            content_check_query = "SELECT ID_content FROM Content_unit WHERE ID_content = %s"
            content_exists = execute_query(content_check_query, (fk_content,), fetch_one=True)
            if not content_exists:
                return json_response({
                    'error': f'Content with ID={fk_content} does not exist',
                    'available_content': execute_query("SELECT ID_content, Title FROM Content_unit LIMIT 10",
                                                       fetch_all=True)
                }), 400
        # Проверяем FK_history если он есть
        fk_history = data.get('FK_history')
        if fk_history:
            history_check_query = "SELECT ID_history FROM Historical_catalog WHERE ID_history = %s"
            history_exists = execute_query(history_check_query, (fk_history,), fetch_one=True)

            if not history_exists:
                return json_response({
                    'error': f'Historical record with ID={fk_history} does not exist'
                }), 400
        # Проверяем FK_attraction если он есть
        fk_attraction = data.get('FK_attraction')
        if fk_attraction:
            attraction_check_query = "SELECT ID_attraction FROM Attraction WHERE ID_attraction = %s"
            attraction_exists = execute_query(attraction_check_query, (fk_attraction,), fetch_one=True)
            if not attraction_exists:
                return json_response({
                    'error': f'Attraction with ID={fk_attraction} does not exist'
                }), 400
        # Используем прямой SQL запрос
        def escape_sql(value):
            if value is None:
                return "NULL"
            escaped = str(value).replace("'", "''")
            return f"'{escaped}'"
        # Создаем SQL запрос
        query = f"""
        INSERT INTO Media_file (File_name, file_path, File_type, FK_content, FK_history, FK_attraction)
        VALUES (
            {escape_sql(data['File_name'])},
            {escape_sql(data['file_path'])},
            {escape_sql(data['File_type'])},
            {fk_content if fk_content else 'NULL'},
            {fk_history if fk_history else 'NULL'},
            {fk_attraction if fk_attraction else 'NULL'}
        )
        """
        print(f" SQL запрос: {query[:200]}...")
        # Выполняем запрос через прямое соединение
        conn = get_db_connection()
        if not conn:
            return json_response({'error': 'Database connection failed'}), 500
        cursor = conn.cursor()
        try:
            cursor.execute(query)
            conn.commit()
            # Получаем ID созданной записи
            media_id = cursor.lastrowid
            # Если lastrowid = 0, пробуем другой способ
            if media_id == 0:
                cursor.execute("SELECT LAST_INSERT_ID()")
                last_id_result = cursor.fetchone()
                if last_id_result and last_id_result[0]:
                    media_id = last_id_result[0]
            # Если все еще 0, ищем максимальный ID
            if media_id == 0:
                cursor.execute("SELECT MAX(ID_file) FROM Media_file")
                max_id_result = cursor.fetchone()
                if max_id_result and max_id_result[0]:
                    media_id = max_id_result[0]
            print(f" Медиафайл создан с ID: {media_id}")
            return json_response({
                'message': 'Media file created successfully',
                'media_id': media_id,
                'details': {
                    'File_name': data['File_name'],
                    'File_type': data['File_type'],
                    'FK_content': fk_content,
                    'FK_history': fk_history,
                    'FK_attraction': fk_attraction
                }
            }), 201
        except Exception as e:
            conn.rollback()
            print(f"❌ Ошибка при создании медиафайла: {e}")
            return json_response({'error': str(e)}), 500
        finally:
            cursor.close()
            conn.close()
    except Exception as e:
        print(f" Общая ошибка в create_media: {e}")
        import traceback
        traceback.print_exc()
        return json_response({'error': str(e)}), 500
@app.route('/api/media/<int:media_id>', methods=['PUT'])
@admin_required
def update_media(media_id):
    """Обновить медиафайл (только администратор)"""
    try:
        # Пока разрешаем редактирование только администраторам
        if not is_admin():
            return json_response({'error': 'У вас нет прав для редактирования медиафайлов'}, 403)
        data = request.get_json()
        print(f" Обновление медиафайла ID={media_id}")
        print(f" Данные: {data}")
        # Сначала проверим существование медиафайла
        check_query = "SELECT * FROM Media_file WHERE ID_file = %s"
        existing = execute_query(check_query, (media_id,), fetch_one=True)
        if not existing:
            return json_response({'error': f'Media file with ID={media_id} not found'}), 404
        # Используем существующие значения по умолчанию
        file_name = data.get('File_name', existing['File_name'])
        file_path = data.get('file_path', existing['file_path'])
        file_type = data.get('File_type', existing['File_type'])
        fk_content = data.get('FK_content', existing['FK_content'])
        fk_history = data.get('FK_history', existing['FK_history'])
        fk_attraction = data.get('FK_attraction', existing['FK_attraction'])
        # Проверяем FK_content если он передается
        if 'FK_content' in data and data['FK_content'] is not None:
            content_check = "SELECT ID_content FROM Content_unit WHERE ID_content = %s"
            content_exists = execute_query(content_check, (data['FK_content'],), fetch_one=True)
            if not content_exists:
                return json_response({
                    'error': f'Content with ID={data["FK_content"]} does not exist'
                }), 400
        # Проверяем FK_history если он передается
        if 'FK_history' in data and data['FK_history'] is not None:
            history_check = "SELECT ID_history FROM Historical_catalog WHERE ID_history = %s"
            history_exists = execute_query(history_check, (data['FK_history'],), fetch_one=True)
            if not history_exists:
                return json_response({
                    'error': f'Historical record with ID={data["FK_history"]} does not exist'
                }), 400
        # Проверяем FK_attraction если он передается
        if 'FK_attraction' in data and data['FK_attraction'] is not None:
            attraction_check = "SELECT ID_attraction FROM Attraction WHERE ID_attraction = %s"
            attraction_exists = execute_query(attraction_check, (data['FK_attraction'],), fetch_one=True)
            if not attraction_exists:
                return json_response({
                    'error': f'Attraction with ID={data["FK_attraction"]} does not exist'
                }), 400
        # Используем прямой SQL запрос
        def escape_sql(value):
            if value is None:
                return "NULL"
            escaped = str(value).replace("'", "''")
            return f"'{escaped}'"
        # Создаем SQL запрос с прямыми значениями
        query = f"""
        UPDATE Media_file 
        SET File_name = {escape_sql(file_name)},
            file_path = {escape_sql(file_path)},
            File_type = {escape_sql(file_type)},
            FK_content = {fk_content if fk_content is not None else 'NULL'},
            FK_history = {fk_history if fk_history is not None else 'NULL'},
            FK_attraction = {fk_attraction if fk_attraction is not None else 'NULL'}
        WHERE ID_file = {media_id}
        """
        print(f" SQL запрос: {query[:200]}...")
        result = execute_query(query, commit=True)
        if result is not None:
            if result > 0:
                # Инвалидируем кеш после успешного обновления
                cache.invalidate_pattern(f'api:media:{media_id}')
                cache.invalidate_pattern('api:media:all')

                return json_response({
                    'message': f'Media file {media_id} updated successfully',
                    'updated': True,
                    'media_id': media_id,
                    'rows_affected': result
                })
            elif result == 0:
                return json_response({
                    'message': f'No changes made to media file {media_id}',
                    'updated': False,
                    'media_id': media_id
                })
        else:
            return json_response({
                'error': 'Failed to update media file - database returned None'
            }, 500)
    except Exception as e:
        print(f" Общая ошибка обновления медиафайла: {e}")
        return json_response({'error': str(e)}), 500

@app.route('/api/media/<int:media_id>', methods=['DELETE'])
@admin_required
def delete_media(media_id):
    """Удалить медиафайл (только администратор)"""
    try:
        # Пока разрешаем удаление только администраторам
        if not is_admin():
            return json_response({'error': 'У вас нет прав для удаления медиафайлов'}, 403)
        query = "DELETE FROM Media_file WHERE ID_file = %s"
        result = execute_query(query, (media_id,), commit=True)
        if result is not None:
            # Инвалидируем кеш после успешного удаления
            cache.invalidate_pattern(f'api:media:{media_id}')
            cache.invalidate_pattern('api:media:all')
            return json_response({'message': 'Media file deleted'})
        return json_response({'error': 'Media file not found'}), 404
    except Exception as e:
        return json_response({'error': str(e)}), 500

# ========== CONTACT_REGISTRY ==========
@app.route('/api/contacts', methods=['GET'])
@guest_allowed
@cached(timeout=600, key_prefix='api:contacts:all')
def get_contacts():
    """Получить все контакты"""
    try:
        query = """
        SELECT cr.*, cc.Category_name, u.Username as author_name
        FROM Contact_registry cr
        JOIN Contact_category cc ON cr.FK_category = cc.ID_category
        JOIN Users u ON cc.FK_author = u.ID_users
        ORDER BY cr.ID_contact ASC
        """
        contacts = execute_query(query, fetch_all=True)
        return json_response(contacts or [])
    except Exception as e:
        return json_response({'error': str(e)}), 500

@app.route('/api/contacts/<int:contact_id>', methods=['GET'])
@guest_allowed
@cached(timeout=600, key_prefix='api:contact:')
def get_contact_by_id(contact_id):
    """Получить контакт по ID"""
    try:
        query = """
        SELECT cr.*, cc.Category_name, u.Username as author_name
        FROM Contact_registry cr
        JOIN Contact_category cc ON cr.FK_category = cc.ID_category
        JOIN Users u ON cc.FK_author = u.ID_users
        WHERE cr.ID_contact = %s
        """
        contact = execute_query(query, (contact_id,), fetch_one=True)
        if contact:
            return json_response(contact)
        return json_response({'error': 'Contact not found'}), 404
    except Exception as e:
        return json_response({'error': str(e)}), 500

@app.route('/api/contacts', methods=['POST'])
@admin_required
@invalidate_cache('api:contacts:')
def create_contact():
    """Создать контакт (только для администратор)"""
    try:
        data = request.get_json()
        print(f" Получены данные для создания контакта: {data}")
        required_fields = ['Position_title', 'Full_name', 'Phone_number', 'Email', 'FK_category']
        if not all(field in data for field in required_fields):
            missing = [field for field in required_fields if field not in data]
            return json_response({
                'error': 'Missing required fields',
                'missing_fields': missing
            }), 400
        # Проверяем существование категории
        category_check_query = "SELECT ID_category FROM Contact_category WHERE ID_category = %s"
        category_exists = execute_query(category_check_query, (data['FK_category'],), fetch_one=True)

        if not category_exists:
            return json_response({
                'error': f'Category with ID={data["FK_category"]} does not exist',
                'available_categories': execute_query("SELECT ID_category, Category_name FROM Contact_category",
                                                      fetch_all=True)
            }), 400
        # Используем прямой SQL запрос
        def escape_sql(value):
            if value is None:
                return "NULL"
            escaped = str(value).replace("'", "''")
            return f"'{escaped}'"
        # Создаем SQL запрос
        query = f"""
        INSERT INTO Contact_registry (Position_title, Full_name, Phone_number, Email, FK_category)
        VALUES (
            {escape_sql(data['Position_title'])},
            {escape_sql(data['Full_name'])},
            {escape_sql(data['Phone_number'])},
            {escape_sql(data['Email'])},
            {data['FK_category']}
        )
        """
        print(f" SQL запрос: {query[:200]}...")
        # Выполняем запрос через прямое соединение
        conn = get_db_connection()
        if not conn:
            return json_response({'error': 'Database connection failed'}), 500
        cursor = conn.cursor()
        try:
            cursor.execute(query)
            conn.commit()
            # Получаем ID созданной записи
            contact_id = cursor.lastrowid
            # Если lastrowid = 0, пробуем другой способ
            if contact_id == 0:
                cursor.execute("SELECT LAST_INSERT_ID()")
                last_id_result = cursor.fetchone()
                if last_id_result and last_id_result[0]:
                    contact_id = last_id_result[0]
            # Если все еще 0, ищем максимальный ID
            if contact_id == 0:
                cursor.execute("SELECT MAX(ID_contact) FROM Contact_registry")
                max_id_result = cursor.fetchone()
                if max_id_result and max_id_result[0]:
                    contact_id = max_id_result[0]
            print(f" Контакт создан с ID: {contact_id}")
            return json_response({
                'message': 'Contact created successfully',
                'contact_id': contact_id,
                'details': {
                    'Position_title': data['Position_title'],
                    'Full_name': data['Full_name'],
                    'Phone_number': data['Phone_number'],
                    'Email': data['Email'],
                    'FK_category': data['FK_category']
                }
            }), 201
        except Exception as e:
            conn.rollback()
            print(f" Ошибка при создании контакта: {e}")
            return json_response({'error': str(e)}), 500
        finally:
            cursor.close()
            conn.close()
    except Exception as e:
        print(f" Общая ошибка в create_contact: {e}")
        import traceback
        traceback.print_exc()
        return json_response({'error': str(e)}), 500

@app.route('/api/contacts/<int:contact_id>', methods=['PUT'])
@admin_required
def update_contact(contact_id):
    """Обновить контакт (только для администратора)"""
    try:
        data = request.get_json()
        print(f" Обновление контакта ID={contact_id}")
        print(f" Данные: {data}")
        # Сначала проверим существование контакта
        check_query = "SELECT * FROM Contact_registry WHERE ID_contact = %s"
        existing = execute_query(check_query, (contact_id,), fetch_one=True)

        if not existing:
            return json_response({'error': f'Contact with ID={contact_id} not found'}), 404
        # Используем существующие значения по умолчанию
        position_title = data.get('Position_title', existing['Position_title'])
        full_name = data.get('Full_name', existing['Full_name'])
        phone_number = data.get('Phone_number', existing['Phone_number'])
        email = data.get('Email', existing['Email'])
        fk_category = data.get('FK_category', existing['FK_category'])

        # Если передали FK_category, проверяем существование категории
        if 'FK_category' in data:
            category_check = "SELECT ID_category FROM Contact_category WHERE ID_category = %s"
            category_exists = execute_query(category_check, (fk_category,), fetch_one=True)
            if not category_exists:
                return json_response({
                    'error': f'Category with ID={fk_category} does not exist'
                }), 400
        # Используем прямой SQL запрос
        def escape_sql(value):
            if value is None:
                return "NULL"
            escaped = str(value).replace("'", "''")
            return f"'{escaped}'"
        # Создаем SQL запрос с прямыми значениями
        query = f"""
        UPDATE Contact_registry 
        SET Position_title = {escape_sql(position_title)},
            Full_name = {escape_sql(full_name)},
            Phone_number = {escape_sql(phone_number)},
            Email = {escape_sql(email)},
            FK_category = {fk_category}
        WHERE ID_contact = {contact_id}
        """
        print(f" SQL запрос: {query[:200]}...")
        result = execute_query(query, commit=True)
        if result is not None:
            if result > 0:
                # Инвалидируем кеш после успешного обновления
                cache.invalidate_pattern(f'api:contact:{contact_id}')
                cache.invalidate_pattern('api:contacts:all')

                return json_response({
                    'message': f'Contact {contact_id} updated successfully',
                    'updated': True,
                    'contact_id': contact_id,
                    'rows_affected': result
                })
            elif result == 0:
                return json_response({
                    'message': f'No changes made to contact {contact_id}',
                    'updated': False,
                    'contact_id': contact_id
                })
        else:
            return json_response({
                'error': 'Failed to update contact - database returned None'
            }, 500)
    except Exception as e:
        print(f" Общая ошибка обновления контакта: {e}")
        return json_response({'error': str(e)}), 500

@app.route('/api/contacts/<int:contact_id>', methods=['DELETE'])
@admin_required
def delete_contact(contact_id):
    """Удалить контакт (только для администратора)"""
    try:
        query = "DELETE FROM Contact_registry WHERE ID_contact = %s"
        result = execute_query(query, (contact_id,), commit=True)
        if result is not None:
            # Инвалидируем кеш после успешного удаления
            cache.invalidate_pattern(f'api:contact:{contact_id}')
            cache.invalidate_pattern('api:contacts:all')
            return json_response({'message': 'Contact deleted'})
        return json_response({'error': 'Contact not found'}), 404
    except Exception as e:
        return json_response({'error': str(e)}), 500

# ========== CONTACT_CATEGORY ==========
@app.route('/api/contact_categories', methods=['GET'])
@admin_required
@cached(timeout=600, key_prefix='api:contact_categories:all')
def get_contact_categories():
    """Получить все категории контактов"""
    try:
        query = """
        SELECT cc.*, u.Username as author_name
        FROM Contact_category cc
        JOIN Users u ON cc.FK_author = u.ID_users
        ORDER BY cc.ID_category ASC
        """
        categories = execute_query(query, fetch_all=True)
        return json_response(categories or [])
    except Exception as e:
        return json_response({'error': str(e)}), 500

@app.route('/api/contact_categories/<int:category_id>', methods=['GET'])
@admin_required
@cached(timeout=600, key_prefix='api:contact_category:')
def get_contact_category_by_id(category_id):
    """Получить категорию контактов по ID"""
    try:
        query = """
        SELECT cc.*, u.Username as author_name
        FROM Contact_category cc
        JOIN Users u ON cc.FK_author = u.ID_users
        WHERE cc.ID_category = %s
        """
        category = execute_query(query, (category_id,), fetch_one=True)
        if category:
            return json_response(category)
        return json_response({'error': 'Contact category not found'}), 404
    except Exception as e:
        return json_response({'error': str(e)}), 500

@app.route('/api/contact_categories', methods=['POST'])
@admin_required
@invalidate_cache('api:contact_categories:')
def create_contact_category():
    """Создать категорию контактов (только для администратора)"""
    try:
        data = request.get_json()
        required_fields = ['Category_name']
        if not all(field in data for field in required_fields):
            return json_response({'error': 'Missing required fields'}, 400)
        # Получаем ID текущего пользователя (автора)
        current_user_id = get_current_user_id()
        if not current_user_id:
            return json_response({'error': 'User not authenticated'}, 401)
        query = "INSERT INTO Contact_category (Category_name, FK_author) VALUES (%s, %s)"
        category_id = execute_query(query, (data['Category_name'], current_user_id), commit=True,
                                    return_lastrowid=True)
        return json_response({'message': 'Contact category created', 'category_id': category_id}), 201
    except Exception as e:
        return json_response({'error': str(e)}), 500

@app.route('/api/contact_categories/<int:category_id>', methods=['PUT'])
@admin_required
def update_contact_category(category_id):
    """Обновить категорию контактов (только для администратора)"""
    try:
        data = request.get_json()
        print(f" Обновление категории контактов ID={category_id}")
        print(f" Данные: {data}")
        # Сначала проверим существование категории
        check_query = "SELECT * FROM Contact_category WHERE ID_category = %s"
        existing = execute_query(check_query, (category_id,), fetch_one=True)

        if not existing:
            # Получим список всех категорий
            all_categories_query = "SELECT ID_category, Category_name FROM Contact_category ORDER BY ID_category"
            all_categories = execute_query(all_categories_query, fetch_all=True) or []

            available_ids = [str(c['ID_category']) for c in all_categories]

            return json_response({
                'error': f'Contact category with ID={category_id} not found',
                'available_category_ids': available_ids,
                'total_categories': len(all_categories)
            }), 404
        # Используем существующие значения по умолчанию
        category_name = data.get('Category_name', existing['Category_name'])
        fk_author = data.get('FK_author', existing['FK_author'])
        # Если передали FK_author, проверяем существование автора
        if 'FK_author' in data:
            author_check = "SELECT ID_users FROM Users WHERE ID_users = %s"
            author_exists = execute_query(author_check, (fk_author,), fetch_one=True)
            if not author_exists:
                return json_response({
                    'error': f'Author with ID={fk_author} does not exist'
                }), 400
        # Используем прямой SQL запрос
        def escape_sql(value):
            if value is None:
                return "NULL"
            escaped = str(value).replace("'", "''")
            return f"'{escaped}'"
        # Создаем SQL запрос с прямыми значениями
        query = f"""
        UPDATE Contact_category 
        SET Category_name = {escape_sql(category_name)},
            FK_author = {fk_author}
        WHERE ID_category = {category_id}
        """
        print(f" SQL запрос: {query}")
        result = execute_query(query, commit=True)
        if result is not None:
            if result > 0:
                # Инвалидируем кеш после успешного обновления
                cache.invalidate_pattern(f'api:contact_category:{category_id}')
                cache.invalidate_pattern('api:contact_categories:all')
                return json_response({
                    'message': f'Contact category {category_id} updated successfully',
                    'updated': True,
                    'category_id': category_id,
                    'rows_affected': result,
                    'changes': {
                        'Category_name': {'old': existing['Category_name'], 'new': category_name},
                        'FK_author': {'old': existing['FK_author'], 'new': fk_author}
                    }
                })
            elif result == 0:
                # Проверяем, совпадают ли значения
                values_match = (
                        category_name == existing['Category_name'] and
                        fk_author == existing['FK_author']
                )
                return json_response({
                    'message': f'No changes made to contact category {category_id}',
                    'updated': False,
                    'category_id': category_id,
                    'values_match': values_match
                })
        else:
            return json_response({
                'error': 'Failed to update contact category - database returned None'
            }, 500)
    except Exception as e:
        print(f" Общая ошибка обновления категории контактов: {e}")
        return json_response({'error': str(e)}), 500
@app.route('/api/contact_categories/<int:category_id>', methods=['DELETE'])
@admin_required
def delete_contact_category(category_id):
    """Удалить категорию контактов (только для администратора)"""
    try:
        query = "DELETE FROM Contact_category WHERE ID_category = %s"
        result = execute_query(query, (category_id,), commit=True)
        if result is not None:
            # Инвалидируем кеш после успешного удаления
            cache.invalidate_pattern(f'api:contact_category:{category_id}')
            cache.invalidate_pattern('api:contact_categories:all')

            return json_response({'message': 'Contact category deleted'})
        return json_response({'error': 'Contact category not found'}), 404
    except Exception as e:
        return json_response({'error': str(e)}), 500
@app.route('/api/cache/clear-all', methods=['POST'])
@admin_required
def clear_all_cache():
    """Очистить весь кеш и инвалидировать все паттерны"""
    try:
        cache.clear()
        # Инвалидируем все возможные паттерны
        patterns = [
            'api:news:', 'api:announcements:', 'api:events:',
            'api:forum:', 'api:documents:', 'api:users:',
            'api:content:', 'api:historical:', 'api:attractions:',
            'api:honor_board:', 'api:contacts:'
        ]
        for pattern in patterns:
            cache.invalidate_pattern(pattern)
        return json_response({'message': 'All cache cleared successfully'})
    except Exception as e:
        return json_response({'error': str(e)}), 500
# ========== HTML СТРАНИЦЫ ==========
@app.route('/')
def index():
    """Главная страница"""
    try:
        # Получаем статистику
        stats_data = get_stats_dict()

        # Получаем последние новости (3 шт)
        news_query = """
        SELECT n.ID_news, c.Title, c.Body,
               DATE_FORMAT(c.Publication_date, '%d.%m.%Y') as Publication_date
        FROM News n
        JOIN Content_unit c ON n.FK_content = c.ID_content
        WHERE c.Content_type = 'news'
        ORDER BY c.Publication_date ASC
        LIMIT 3
        """
        news = execute_query(news_query, fetch_all=True) or []
        # Получаем предстоящие события (3 шт)
        events_query = """
        SELECT e.ID_event, c.Title, c.Body,
               DATE_FORMAT(e.Event_datetime, '%d.%m.%Y %H:%i') as Event_datetime,
               e.Event_location
        FROM Event_announcements e
        JOIN Content_unit c ON e.FK_content = c.ID_content
        WHERE e.Event_datetime >= NOW() AND c.Content_type = 'event'
        ORDER BY e.Event_datetime ASC
        LIMIT 3
        """
        events = execute_query(events_query, fetch_all=True) or []
        # Получаем актуальные объявления (3 шт)
        announcements_query = """
        SELECT a.ID_announcement, c.Title, c.Body,
               DATE_FORMAT(a.Event_date, '%d.%m.%Y') as Event_date,
               a.Target_audience
        FROM Announcements a
        JOIN Content_unit c ON a.FK_content = c.ID_content
        WHERE a.Event_date >= CURDATE() AND c.Content_type = 'announcement'
        ORDER BY a.Event_date ASC
        LIMIT 3
        """
        announcements = execute_query(announcements_query, fetch_all=True) or []

        return render_template('index.html',
                               stats=stats_data,
                               news=news,
                               events=events,  # <-- ПЕРЕДАЕМ СОБЫТИЯ
                               announcements=announcements,  # <-- ПЕРЕДАЕМ ОБЪЯВЛЕНИЯ
                               is_logged_in='user_id' in session,
                               is_admin=session.get('is_admin', False),
                               username=session.get('username'),
                               year=datetime.now().year)

    except Exception as e:
        print(f"Ошибка загрузки главной страницы: {e}")
        # В случае ошибки передаем пустые списки
        return render_template('index.html',
                               stats={'total_news': 0, 'upcoming_events': 0, 'active_announcements': 0},
                               news=[],
                               events=[],  # <-- ПУСТОЙ СПИСОК
                               announcements=[],  # <-- ПУСТОЙ СПИСОК
                               is_logged_in='user_id' in session,
                               is_admin=session.get('is_admin', False),
                               username=session.get('username'),
                               year=datetime.now().year)
@app.route('/news')
@guest_allowed
@cached(timeout=300)  # 5 минут для страницы новостей
def news_page():
    """Страница новостей"""
    try:
        news_query = """
        SELECT 
            n.ID_news,
            n.News_type,
            n.Event_location,
            n.Information_source,
            c.Title,
            c.Body,
            DATE_FORMAT(c.Publication_date, '%d.%m.%Y %H:%i') as Publication_date,
            m.file_path as photo_path,
            u.Username as author
        FROM News n
        JOIN Content_unit c ON n.FK_content = c.ID_content
        JOIN Users u ON c.FK_authore = u.ID_users
        LEFT JOIN Media_file m ON m.FK_content = c.ID_content AND m.File_type = 'image'
        WHERE c.Content_type = 'news'
        ORDER BY c.Publication_date DESC
        """
        news = execute_query(news_query, fetch_all=True) or []
        is_admin = session.get('is_admin', False)
        is_logged_in = 'user_id' in session

        print(f"DEBUG: is_admin={is_admin}, is_logged_in={is_logged_in}")

        return render_template('news.html',
                               news=news,
                               is_logged_in=is_logged_in,  # <-- БЕЗ скобок! Это переменная
                               is_admin=is_admin,  # <-- БЕЗ скобок! Это переменная
                               username=session.get('username'),
                               year=datetime.now().year)
    except Exception as e:
        print(f"Ошибка загрузки страницы новостей: {e}")
        return render_template('news.html',
                               news=[],
                               is_logged_in=is_logged_in(),
                               is_admin=is_admin(),
                               username=session.get('username'),
                               year=datetime.now().year)

@app.route('/documents')
@guest_allowed
def documents_page():
    """Страница документов (НПА, отчёты)"""
    return render_template('documents.html',
                         is_logged_in=is_logged_in(),
                         is_admin=is_admin(),
                         username=session.get('username'),
                         year=datetime.now().year)

@app.route('/announcements')
@guest_allowed
@cached(timeout=300)  # 5 минут для страницы объявлений
def announcements_page():
    """Страница объявлений"""
    try:
        announcements_query = """
        SELECT 
            a.ID_announcement,
            DATE_FORMAT(a.Event_date, '%d.%m.%Y') as Event_date,
            a.Target_audience,
            c.Title,
            c.Body,
            DATE_FORMAT(c.Publication_date, '%d.%m.%Y %H:%i') as Publication_date,
            m.file_path as photo_path,
            u.Username as author,
            u.ID_users as author_id
        FROM Announcements a
        JOIN Content_unit c ON a.FK_content = c.ID_content
        JOIN Users u ON c.FK_authore = u.ID_users
        LEFT JOIN Media_file m ON m.FK_content = c.ID_content AND m.File_type = 'image'
        WHERE c.Content_type = 'announcement'
        ORDER BY a.Event_date DESC
        """
        announcements = execute_query(announcements_query, fetch_all=True) or []

        return render_template('announcements.html',
                               announcements=announcements,
                               is_logged_in=is_logged_in(),
                               is_admin=is_admin(),
                               user_id=get_current_user_id(),
                               username=session.get('username'),
                               year=datetime.now().year)
    except Exception as e:
        print(f"Ошибка загрузки страницы объявлений: {e}")
        return render_template('announcements.html',
                               announcements=[],
                               is_logged_in=is_logged_in(),
                               is_admin=is_admin(),
                               username=session.get('username'),
                               year=datetime.now().year)
@app.route('/announcements/create')
@login_required  # Только авторизованные пользователи
def create_announcement_page():
    """Страница создания нового объявления"""
    return render_template('create_announcement.html',
                         is_logged_in=is_logged_in(),
                         is_admin=is_admin(),
                         username=session.get('username'),
                         year=datetime.now().year)


@app.route('/announcements/edit/<int:announcement_id>')
@login_required
def edit_announcement_page(announcement_id):
    """Страница редактирования объявления"""
    # Проверяем права (админ или автор)
    if not can_edit_announcement(announcement_id):
        flash('У вас нет прав для редактирования этого объявления', 'error')
        return redirect(url_for('announcements_page'))

    # Получаем данные объявления
    query = """
    SELECT a.ID_announcement, a.Event_date, a.Target_audience, 
           c.Title, c.Body, c.ID_content
    FROM Announcements a
    JOIN Content_unit c ON a.FK_content = c.ID_content
    WHERE a.ID_announcement = %s
    """
    announcement = execute_query(query, (announcement_id,), fetch_one=True)

    if not announcement:
        flash('Объявление не найдено', 'error')
        return redirect(url_for('announcements_page'))

    return render_template('edit_announcement.html',
                           announcement=announcement,
                           is_logged_in=is_logged_in(),
                           is_admin=is_admin(),
                           username=session.get('username'),
                           year=datetime.now().year)


@app.route('/announcements/create', methods=['POST'])
@login_required
def create_announcement_form():
    """Создание нового объявления (обработка формы)"""
    try:
        title = request.form.get('title')
        body = request.form.get('body')
        event_date = request.form.get('event_date')  # Может быть пустым
        target_audience = request.form.get('target_audience')

        # Проверяем только title, body, target_audience (event_date - не обязателен)
        if not all([title, body, target_audience]):
            flash('Пожалуйста, заполните все обязательные поля (Заголовок, Текст, Аудитория)', 'error')
            return redirect(url_for('create_announcement_page'))

        current_user_id = get_current_user_id()

        # Экранируем спецсимволы
        def escape_sql(value):
            if value is None:
                return "NULL"
            escaped = str(value).replace("'", "''")
            return f"'{escaped}'"

        # Создаем контент
        query = f"""
        INSERT INTO Content_unit (Title, Body, Publication_date, Content_type, FK_authore)
        VALUES (
            {escape_sql(title)},
            {escape_sql(body)},
            NOW(),
            'announcement',
            {current_user_id}
        )
        """
        content_id = execute_query(query, commit=True, return_lastrowid=True)

        if not content_id:
            flash('Ошибка при создании объявления', 'error')
            return redirect(url_for('create_announcement_page'))

        # Создаем объявление - обрабатываем пустую дату
        # Если event_date пустой, вставляем NULL
        if event_date and event_date.strip():
            date_value = f"'{event_date}'"
        else:
            date_value = "NULL"

        query2 = f"""
        INSERT INTO Announcements (Event_date, Target_audience, FK_content)
        VALUES (
            {date_value},
            {escape_sql(target_audience)},
            {content_id}
        )
        """
        execute_query(query2, commit=True)

        cache.invalidate_pattern('api:announcements:')
        flash('Объявление успешно создано!', 'success')
        return redirect(url_for('announcements_page'))

    except Exception as e:
        print(f"Ошибка создания объявления: {e}")
        flash('Произошла ошибка при создании объявления', 'error')
        return redirect(url_for('create_announcement_page'))


def can_edit_announcement(announcement_id):
    """Проверка, может ли пользователь редактировать объявление"""
    if not is_logged_in():
        print(f"❌ can_edit: пользователь не авторизован")
        return False
    if is_admin():
        print(f"✅ can_edit: пользователь админ, разрешено")
        return True

    user_id = get_current_user_id()
    print(f"🔍 can_edit: проверяем user_id={user_id} для announcement_id={announcement_id}")

    query = """
    SELECT c.FK_authore 
    FROM Announcements a
    JOIN Content_unit c ON a.FK_content = c.ID_content
    WHERE a.ID_announcement = %s
    """
    announcement = execute_query(query, (announcement_id,), fetch_one=True)

    if announcement:
        print(f"📝 Найдено: FK_authore={announcement['FK_authore']}")
        if announcement['FK_authore'] == user_id:
            print(f"✅ can_edit: пользователь автор, разрешено")
            return True
        else:
            print(f"❌ can_edit: пользователь НЕ автор")
    else:
        print(f"❌ can_edit: объявление {announcement_id} не найдено")

    return False


# ========== ФУНКЦИЯ РЕДАКТИРОВАНИЯ (С маршрутом) ==========
@app.route('/announcements/edit/<int:announcement_id>', methods=['POST'])
@login_required
def edit_announcement(announcement_id):
    """Редактирование объявления (обработка формы)"""
    try:
        # Проверяем права
        if not can_edit_announcement(announcement_id):
            flash('У вас нет прав для редактирования этого объявления', 'error')
            return redirect(url_for('announcements_page'))

        title = request.form.get('title')
        body = request.form.get('body')
        event_date = request.form.get('event_date')
        target_audience = request.form.get('target_audience')

        # Получаем FK_content
        query = "SELECT FK_content FROM Announcements WHERE ID_announcement = %s"
        announcement = execute_query(query, (announcement_id,), fetch_one=True)

        if not announcement:
            flash('Объявление не найдено', 'error')
            return redirect(url_for('announcements_page'))

        # Обновляем контент
        content_query = "UPDATE Content_unit SET Title = %s, Body = %s WHERE ID_content = %s"
        execute_query(content_query, (title, body, announcement['FK_content']), commit=True)

        # Обновляем объявление (обрабатываем пустую дату)
        if event_date and event_date.strip():
            announcement_query = """
            UPDATE Announcements SET Event_date = %s, Target_audience = %s 
            WHERE ID_announcement = %s
            """
            execute_query(announcement_query, (event_date, target_audience, announcement_id), commit=True)
        else:
            announcement_query = """
            UPDATE Announcements SET Event_date = NULL, Target_audience = %s 
            WHERE ID_announcement = %s
            """
            execute_query(announcement_query, (target_audience, announcement_id), commit=True)

        # Инвалидируем кеш
        cache.invalidate_pattern('api:announcements:')

        flash('Объявление успешно обновлено!', 'success')
        return redirect(url_for('announcements_page'))

    except Exception as e:
        print(f"Ошибка редактирования объявления: {e}")
        flash('Произошла ошибка при редактировании объявления', 'error')
        return redirect(url_for('announcements_page'))


@app.route('/announcements/delete/<int:announcement_id>', methods=['POST'])
@login_required
def delete_announcement_form(announcement_id):
    """Удаление объявления через HTML форму"""
    try:
        print(f"🔍 Попытка удаления объявления ID={announcement_id}")

        # Проверяем права
        if not can_edit_announcement(announcement_id):
            print(f"❌ Нет прав для удаления")
            flash('У вас нет прав для удаления этого объявления', 'error')
            return redirect(url_for('announcements_page'))

        print(f"✅ Права есть, продолжаем...")

        # Получаем FK_content
        query = "SELECT FK_content FROM Announcements WHERE ID_announcement = %s"
        announcement = execute_query(query, (announcement_id,), fetch_one=True)

        if not announcement:
            print(f"❌ Объявление {announcement_id} не найдено")
            flash('Объявление не найдено', 'error')
            return redirect(url_for('announcements_page'))

        print(f"📝 Найдено объявление, FK_content={announcement['FK_content']}")

        # Удаляем объявление
        delete_announcement_query = "DELETE FROM Announcements WHERE ID_announcement = %s"
        result1 = execute_query(delete_announcement_query, (announcement_id,), commit=True)
        print(f"🗑 Результат удаления из Announcements: {result1}")

        # Удаляем связанный контент
        delete_content_query = "DELETE FROM Content_unit WHERE ID_content = %s"
        result2 = execute_query(delete_content_query, (announcement['FK_content'],), commit=True)
        print(f"🗑 Результат удаления из Content_unit: {result2}")

        # Инвалидируем кеш
        cache.invalidate_pattern('api:announcements:')

        flash('Объявление успешно удалено!', 'success')
        print(f"✅ Объявление {announcement_id} успешно удалено")
        return redirect(url_for('announcements_page'))

    except Exception as e:
        print(f"❌ Ошибка удаления объявления: {e}")
        import traceback
        traceback.print_exc()
        flash('Произошла ошибка при удалении объявления', 'error')
        return redirect(url_for('announcements_page'))

@app.route('/events')
@guest_allowed
@cached(timeout=300)  # 5 минут для страницы событий
def events_page():
    """Страница событий"""
    try:
        events_query = """
        SELECT 
            e.ID_event,
            DATE_FORMAT(e.Event_datetime, '%d.%m.%Y %H:%i') as Event_datetime,
            e.Event_location,
            e.Organizer,
            e.Registration_required,
            e.Contact_person,
            e.Participation_cost,
            c.Title,
            c.Body,
            DATE_FORMAT(c.Publication_date, '%d.%m.%Y %H:%i') as Publication_date,
            m.file_path as photo_path,
            u.Username as author
        FROM Event_announcements e
        JOIN Content_unit c ON e.FK_content = c.ID_content
        JOIN Users u ON c.FK_authore = u.ID_users
        LEFT JOIN Media_file m ON m.FK_content = c.ID_content AND m.File_type = 'image'
        WHERE c.Content_type = 'event'
        ORDER BY e.Event_datetime ASC
        """
        events = execute_query(events_query, fetch_all=True) or []

        return render_template('events.html',
                               events=events,
                               is_logged_in=is_logged_in(),
                               is_admin=is_admin(),
                               username=session.get('username'),
                               year=datetime.now().year)
    except Exception as e:
        print(f"Ошибка загрузки страницы событий: {e}")
        return render_template('events.html',
                               events=[],
                               is_logged_in=is_logged_in(),
                               is_admin=is_admin(),
                               username=session.get('username'),
                               year=datetime.now().year)
@app.route('/contacts')
@guest_allowed
@cached(timeout=600)  # 10 минут для страницы контактов
def contacts_page():
    """Страница контактов"""
    try:
        contacts_query = """
        SELECT 
            cr.ID_contact,
            cr.Position_title,
            cr.Full_name,
            cr.Phone_number,
            cr.Email,
            cc.Category_name
        FROM Contact_registry cr
        JOIN Contact_category cc ON cr.FK_category = cc.ID_category
        ORDER BY cr.ID_contact ASC
        """
        contacts = execute_query(contacts_query, fetch_all=True) or []

        return render_template('contacts.html',
                               contacts=contacts,
                               is_logged_in=is_logged_in(),
                               is_admin=is_admin(),
                               username=session.get('username'),
                               year=datetime.now().year)
    except Exception as e:
        print(f"Ошибка загрузки страницы контактов: {e}")
        return render_template('contacts.html',
                               contacts=[],
                               is_logged_in=is_logged_in(),
                               is_admin=is_admin(),
                               username=session.get('username'),
                               year=datetime.now().year)
@app.route('/forum')
@guest_allowed
def forum_page():
    """Страница форума"""
    try:
        # Получаем все темы с датой из Content_unit
        topics_query = """
        SELECT 
            ft.ID_topic,
            c.Title,
            c.Body as topic_description,
            c.views_count,
            DATE_FORMAT(c.Publication_date, '%d.%m.%Y') as Publication_date,
            (SELECT COUNT(*) FROM Forum_post WHERE FK_topic = ft.ID_topic) as post_count,
            u.Username as author,
            u.ID_users as author_id
        FROM Forum_topic ft
        JOIN Content_unit c ON ft.FK_content = c.ID_content
        JOIN Users u ON c.FK_authore = u.ID_users
        WHERE c.Content_type = 'topic'
        ORDER BY ft.ID_topic DESC
        """
        topics = execute_query(topics_query, fetch_all=True) or []

        # Получаем сообщения для каждой темы (без даты)
        for topic in topics:
            posts_query = """
            SELECT 
                fp.ID_post,
                fp.Message,
                fp.Answer,
                COALESCE(fp.FK_author, 0) as author_id,
                COALESCE(u.Username, 'Гость') as author_name
            FROM Forum_post fp
            LEFT JOIN Users u ON u.ID_users = fp.FK_author
            WHERE fp.FK_topic = %s
            ORDER BY fp.ID_post ASC
            """
            posts = execute_query(posts_query, (topic['ID_topic'],), fetch_all=True) or []
            topic['posts'] = posts

        return render_template('forum.html',
                               topics=topics,
                               is_logged_in=is_logged_in(),
                               is_admin=is_admin(),
                               user_id=get_current_user_id(),
                               username=session.get('username'),
                               year=datetime.now().year)
    except Exception as e:
        print(f"Ошибка загрузки страницы форума: {e}")
        import traceback
        traceback.print_exc()
        return render_template('forum.html',
                               topics=[],
                               is_logged_in=is_logged_in(),
                               is_admin=is_admin(),
                               user_id=get_current_user_id(),
                               username=session.get('username'),
                               year=datetime.now().year)


@app.route('/forum/add-topic', methods=['POST'])
@user_required
def add_forum_topic():
    """Добавить новую тему на форум"""
    title = request.form.get('title', '').strip()
    description = request.form.get('description', '').strip()

    print("=" * 60)
    print(f"СОЗДАНИЕ ТЕМЫ ФОРУМА")
    print(f"Заголовок: '{title}'")
    print(f"Описание: '{description}'")

    if not all([title, description]):
        flash('Пожалуйста, заполните все обязательные поля', 'error')
        return redirect('/forum')

    current_user_id = get_current_user_id()
    print(f"User ID: {current_user_id}")

    if not current_user_id:
        flash('Пользователь не авторизован', 'error')
        return redirect('/forum')

    # Экранирование для безопасной вставки
    def escape_sql(value):
        if value is None:
            return "NULL"
        escaped = str(value).replace("'", "''")
        return f"'{escaped}'"

    try:
        # Вставляем в Content_unit через прямой SQL без параметров
        query = f"""
        INSERT INTO Content_unit (Title, Body, Publication_date, Content_type, FK_authore)
        VALUES (
            {escape_sql(title)},
            {escape_sql(description)},
            NOW(),
            'topic',
            {current_user_id}
        )
        """
        print(f"SQL запрос: {query}")

        content_id = execute_query(query, commit=True, return_lastrowid=True)
        print(f"content_id = {content_id}")

        if content_id and content_id > 0:
            # Вставляем в Forum_topic
            query2 = f"INSERT INTO Forum_topic (FK_content) VALUES ({content_id})"
            topic_id = execute_query(query2, commit=True, return_lastrowid=True)
            print(f"topic_id = {topic_id}")

            if topic_id and topic_id > 0:
                cache.invalidate_pattern('forum')
                cache.invalidate_pattern('api:forum:')
                flash('Тема успешно создана!', 'success')
                print("✅ ТЕМА СОЗДАНА!")
            else:
                flash('Ошибка при создании темы', 'error')
        else:
            flash('Ошибка при создании контента', 'error')

    except Exception as e:
        print(f"❌ Ошибка: {e}")
        import traceback
        traceback.print_exc()
        flash(f'Ошибка: {str(e)}', 'error')

    return redirect('/forum')
@app.route('/historical')
@guest_allowed
@cached(timeout=1200)  # 20 минут для страницы истории
def historical_page():
    """Страница истории с фотографиями"""
    try:
        history_query = """
        SELECT 
            h.ID_history,
            h.Title,
            h.Body,
            DATE_FORMAT(h.Event_date, '%d.%m.%Y') as Event_date,
            u.Username as author,
            m.file_path as photo_path
        FROM Historical_catalog h
        JOIN Users u ON h.FK_author = u.ID_users
        LEFT JOIN Media_file m ON m.FK_history = h.ID_history AND m.File_type = 'image'
        ORDER BY h.ID_history ASC
        """
        history = execute_query(history_query, fetch_all=True) or []

        return render_template('historical.html',
                               history=history,
                               is_logged_in=is_logged_in(),
                               is_admin=is_admin(),
                               username=session.get('username'),
                               year=datetime.now().year)
    except Exception as e:
        print(f"Ошибка загрузки страницы истории: {e}")
        return render_template('historical.html',
                               history=[],
                               is_logged_in=is_logged_in(),
                               is_admin=is_admin(),
                               username=session.get('username'),
                               year=datetime.now().year)
@app.route('/attractions')
@guest_allowed
@cached(timeout=1200)  # 20 минут для страницы достопримечательностей
def attractions_page():
    """Страница достопримечательностей с фотографиями"""
    try:
        attractions_query = """
        SELECT 
            a.ID_attraction,
            a.Name,
            a.Description,
            a.Location_address,
            h.Title as historical_title,
            DATE_FORMAT(h.Event_date, '%d.%m.%Y') as Event_date,
            m.file_path as photo_path
        FROM Attraction a
        LEFT JOIN Historical_catalog h ON a.FK_history = h.ID_history
        LEFT JOIN Media_file m ON m.FK_attraction = a.ID_attraction AND m.File_type = 'image'
        ORDER BY a.ID_attraction ASC
        """
        attractions = execute_query(attractions_query, fetch_all=True) or []

        return render_template('attractions.html',
                               attractions=attractions,
                               is_logged_in=is_logged_in(),
                               is_admin=is_admin(),
                               username=session.get('username'),
                               year=datetime.now().year)
    except Exception as e:
        print(f"Ошибка загрузки страницы достопримечательностей: {e}")
        return render_template('attractions.html',
                               attractions=[],
                               is_logged_in=is_logged_in(),
                               is_admin=is_admin(),
                               username=session.get('username'),
                               year=datetime.now().year)
@app.route('/honor_board')
@guest_allowed
@cached(timeout=1200)  # 20 минут для страницы доски почета
def honor_board_page():
    """Страница доски почета с фотографиями"""
    try:
        honor_query = """
        SELECT 
            hb.ID_honor,
            hb.Full_name,
            hb.Achievements,
            DATE_FORMAT(hb.Award_date, '%d.%m.%Y') as Award_date,
            hb.Biography,
            u.Username as author,
            m.file_path as photo_path
        FROM Honor_board hb
        JOIN Users u ON hb.FK_author = u.ID_users
        LEFT JOIN Media_file m ON m.ID_file = hb.FK_media AND m.File_type = 'image'
        ORDER BY hb.ID_honor ASC
        """
        honor_board = execute_query(honor_query, fetch_all=True) or []
        print(f"Найдено записей на доске почета: {len(honor_board)}")  # Для отладки
        return render_template('honor_board.html',
                               honor_board=honor_board,
                               is_logged_in=is_logged_in(),
                               is_admin=is_admin(),
                               username=session.get('username'),
                               year=datetime.now().year)
    except Exception as e:
        print(f"Ошибка загрузки страницы доски почета: {e}")
        return render_template('honor_board.html',
                               honor_board=[],
                               is_logged_in=is_logged_in(),
                               is_admin=is_admin(),
                               username=session.get('username'),
                               year=datetime.now().year)
@app.route('/admin/users')
@admin_required
def admin_users_page():
    """Страница управления пользователями (только для админов)"""
    return render_template('admin_users.html',
                         is_logged_in=True,
                         is_admin=True,
                         username=session.get('username'),
                         year=datetime.now().year)
@app.route('/api/content/stats', methods=['GET'])
@admin_required
def get_content_stats():
    """Получить статистику по контенту (только для администратора)"""
    try:
        query = """
        SELECT 
            c.ID_content,
            c.Title,
            c.Content_type,
            c.views_count,
            c.Publication_date,
            u.Username as author_name
        FROM Content_unit c
        JOIN Users u ON c.FK_authore = u.ID_users
        ORDER BY c.views_count DESC
        """
        stats = execute_query(query, fetch_all=True)
        return json_response(stats or [])
    except Exception as e:
        return json_response({'error': str(e)}), 500
# ========== ЗАГРУЗКА ФАЙЛОВ ==========
@app.route('/api/upload', methods=['POST'])
@user_required
def upload_file():
    """Загрузить файл на сервер (доступно пользователям)"""
    try:
        if 'file' not in request.files:
            return json_response({'error': 'No file part'}, 400)
        file = request.files['file']
        if file.filename == '':
            return json_response({'error': 'No selected file'}, 400)
        if file and allowed_file(file.filename):
            filename = secure_filename(file.filename)
            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
            filename = f"{timestamp}_{filename}"
            filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
            file.save(filepath)
            # Определяем тип файла
            if filename.lower().endswith(('png', 'jpg', 'jpeg', 'gif')):
                file_type = 'image'
            elif filename.lower().endswith(('mp4', 'avi', 'mov')):
                file_type = 'video'
            elif filename.lower().endswith(('mp3', 'wav')):
                file_type = 'audio'
            else:
                file_type = 'document'
            return json_response({
                'message': 'File uploaded successfully',
                'filename': filename,
                'filepath': filepath,
                'file_type': file_type
            }, 201)
        return json_response({'error': 'File type not allowed'}, 400)
    except Exception as e:
        return json_response({'error': str(e)}, 500)
# ========== Запуск приложения ==========
if __name__ == '__main__':
    # Создаем папку для загрузок, если ее нет
    if not os.path.exists(UPLOAD_FOLDER):
        os.makedirs(UPLOAD_FOLDER)
    # Проверяем подключение к базе данных
    conn = get_db_connection()
    if conn:
        print("=" * 80)
        print(" ПОДКЛЮЧЕНИЕ К БАЗЕ ДАННЫХ УСПЕШНО!")
        print(f" База данных: {DB_CONFIG['database']}")
        print(f" Хост: {DB_CONFIG['host']}:{DB_CONFIG['port']}")
        print("=" * 80)
        try:
            cursor = conn.cursor()
            # УЛУЧШЕННАЯ ПРОВЕРКА ВСЕХ ТАБЛИЦ
            print("\n СТАТУС ВСЕХ ТАБЛИЦ БАЗЫ ДАННЫХ:")
            print("-" * 50)
            tables = [
                'Users', 'Content_unit', 'News', 'Announcements',
                'Event_announcements', 'Forum_topic', 'Forum_post',
                'Historical_catalog', 'Attraction', 'Honor_board',
                'Media_file', 'Contact_registry', 'Contact_category'
            ]
            for table in tables:
                try:
                    cursor.execute(f"SELECT COUNT(*) as count FROM `{table}`")
                    count = cursor.fetchone()[0]
                    status = "" if count > 0 else ""
                    print(f"{status} Таблица {table:25} : {count:4} записей")
                except Exception as table_error:
                    print(f" Таблица {table:25} : ОШИБКА - {str(table_error)[:50]}")
            cursor.close()
        except Exception as e:
            print(f" Ошибка при проверке данных: {e}")
        conn.close()
    else:
        print(" Ошибка подключения к базе данных!")
        sys.exit(1)
    print("\n ЗАПУСК ПОРТАЛА СЕЛА ЧАЙКА")
    print("=" * 80)
    print(" Главная страница: http://localhost:5000")
    print(" Новости: http://localhost:5000/news")
    print(" Объявления: http://localhost:5000/announcements")
    print(" События: http://localhost:5000/events")
    print(" Форум: http://localhost:5000/forum")
    print(" Контакты: http://localhost:5000/contacts")
    print(" История: http://localhost:5000/historical")
    print("️Достопримечательности: http://localhost:5000/attractions")
    print(" Доска почета: http://localhost:5000/honor_board")
    print("=" * 80)
    # Выводим начальную статистику кеша
    print(f"\n СЕРВЕРНЫЙ КЕШ:")
    print(f"   Размер кеша: {len(cache.cache)} записей")
    print(f"   Таймаут по умолчанию: {cache.default_timeout} секунд")
    print("-" * 50)
    app.run(debug=True, host='0.0.0.0', port=5000)