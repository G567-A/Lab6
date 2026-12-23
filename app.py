import sqlite3
from pathlib import Path
from flask import Flask, abort, g, redirect, render_template, request, url_for

app = Flask(__name__)
app.config['DATABASE'] = Path(app.root_path) / 'points.db'


def get_db():
    if 'db' not in g:
        path = Path(app.config['DATABASE']).resolve()
        options = {'isolation_level': 'DEFERRED'}
        if hasattr(sqlite3, 'LEGACY_TRANSACTION_CONTROL'):
            options['autocommit'] = sqlite3.LEGACY_TRANSACTION_CONTROL
        db = sqlite3.connect(path.as_uri() + '?mode=rw', uri=True, **options)
        try:
            db.row_factory = sqlite3.Row
            db.execute('PRAGMA foreign_keys = ON')
        except Exception:
            db.close()
            raise
        g.db = db
    return g.db


@app.teardown_appcontext
def close_db(error=None):
    db = g.pop('db', None)
    if db is not None:
        db.close()


# 1. Головна — загальний список усіх оцінок
@app.get('/')
@app.get('/grades')
def grades_list():
    rows = get_db().execute("""
        SELECT p.id, s.id AS student_id, s.name AS student_name,
               c.id AS course_id, c.title AS course_title,
               c.semester, p.value
        FROM points AS p
        JOIN student AS s ON s.id = p.id_student
        JOIN course AS c ON c.id = p.id_course
        ORDER BY s.name, s.id, c.semester, c.title, p.id
    """).fetchall()
    return render_template('grades.html', grades=rows)


# 2. Список студентів
@app.get('/students')
def students_list():
    rows = get_db().execute(
        'SELECT id, name FROM student ORDER BY name, id'
    ).fetchall()
    return render_template('students.html', students=rows)


# 3. Оцінки конкретного студента
@app.get('/students/<int:student_id>/grades')
def student_grades(student_id):
    db = get_db()
    student = db.execute(
        'SELECT id, name FROM student WHERE id = ?', (student_id,)
    ).fetchone()
    if student is None:
        abort(404)
    rows = db.execute("""
        SELECT p.id, c.title AS course_title, c.semester, p.value
        FROM points AS p
        JOIN course AS c ON c.id = p.id_course
        WHERE p.id_student = ?
        ORDER BY c.semester, c.title, p.id
    """, (student_id,)).fetchall()
    return render_template('student_grades.html', student=student, grades=rows)


# 4. Список дисциплін
@app.get('/courses')
def courses_list():
    rows = get_db().execute(
        'SELECT id, title, semester FROM course ORDER BY semester, title, id'
    ).fetchall()
    return render_template('courses.html', courses=rows)


# 5. Рейтинг студентів за вибраною дисципліною
@app.get('/courses/<int:course_id>/rating')
def course_rating(course_id):
    db = get_db()
    course = db.execute(
        'SELECT id, title, semester FROM course WHERE id = ?', (course_id,)
    ).fetchone()
    if course is None:
        abort(404)
    rows = db.execute("""
        SELECT p.id, s.id AS student_id, s.name AS student_name, p.value
        FROM points AS p
        JOIN student AS s ON s.id = p.id_student
        WHERE p.id_course = ?
        ORDER BY p.value DESC, s.name, s.id, p.id
    """, (course_id,)).fetchall()
    return render_template('rating.html', course=course, rating=rows)


# 6. Середній бал по кожній дисципліні
@app.get('/stats/averages')
def stats_averages():
    rows = get_db().execute("""
        SELECT c.id, c.title, c.semester,
               ROUND(AVG(p.value), 2) AS average_score,
               COUNT(p.id) AS grade_count
        FROM course AS c
        LEFT JOIN points AS p ON p.id_course = c.id
        GROUP BY c.id, c.title, c.semester
        ORDER BY c.semester, c.title, c.id
    """).fetchall()
    return render_template('averages.html', averages=rows)


# 7. Кількість оцінок ECTS по кожній дисципліні
@app.get('/stats/ects-courses')
def stats_ects_courses():
    rows = get_db().execute("""
        WITH classified AS (
            SELECT id_course,
                   CASE
                       WHEN value IS NULL OR value < 0 OR value > 100 THEN 'INVALID'
                       WHEN value >= 90 THEN 'A'
                       WHEN value >= 82 THEN 'B'
                       WHEN value >= 75 THEN 'C'
                       WHEN value >= 64 THEN 'D'
                       WHEN value >= 60 THEN 'E'
                       WHEN value >= 35 THEN 'FX'
                       ELSE 'F'
                   END AS ects
            FROM points
        )
        SELECT c.id, c.title, c.semester, cl.ects, COUNT(*) AS grade_count
        FROM classified AS cl
        JOIN course AS c ON c.id = cl.id_course
        GROUP BY c.id, c.title, c.semester, cl.ects
        ORDER BY c.semester, c.title, c.id,
                 CASE cl.ects
                     WHEN 'A' THEN 1 WHEN 'B' THEN 2 WHEN 'C' THEN 3
                     WHEN 'D' THEN 4 WHEN 'E' THEN 5 WHEN 'FX' THEN 6
                     WHEN 'F' THEN 7 ELSE 8
                 END
    """).fetchall()
    return render_template('ects_courses.html', rows=rows)


# 8. Кількість оцінок ECTS по кожному студенту для кожного семестру
@app.get('/stats/ects-students')
def stats_ects_students():
    rows = get_db().execute("""
        WITH classified AS (
            SELECT p.id_student, c.semester,
                   CASE
                       WHEN p.value IS NULL OR p.value < 0 OR p.value > 100 THEN 'INVALID'
                       WHEN p.value >= 90 THEN 'A'
                       WHEN p.value >= 82 THEN 'B'
                       WHEN p.value >= 75 THEN 'C'
                       WHEN p.value >= 64 THEN 'D'
                       WHEN p.value >= 60 THEN 'E'
                       WHEN p.value >= 35 THEN 'FX'
                       ELSE 'F'
                   END AS ects
            FROM points AS p
            JOIN course AS c ON c.id = p.id_course
        )
        SELECT s.id, s.name, cl.semester, cl.ects, COUNT(*) AS grade_count
        FROM classified AS cl
        JOIN student AS s ON s.id = cl.id_student
        GROUP BY s.id, s.name, cl.semester, cl.ects
        ORDER BY s.name, s.id, cl.semester,
                 CASE cl.ects
                     WHEN 'A' THEN 1 WHEN 'B' THEN 2 WHEN 'C' THEN 3
                     WHEN 'D' THEN 4 WHEN 'E' THEN 5 WHEN 'FX' THEN 6
                     WHEN 'F' THEN 7 ELSE 8
                 END
    """).fetchall()
    return render_template('ects_students.html', rows=rows)


# Допоміжні функції для форм додавання та редагування
def grade_form_page(values, error=None, status=200, title='Внесення оцінки'):
    db = get_db()
    students = db.execute(
        'SELECT id, name FROM student ORDER BY name, id'
    ).fetchall()
    courses = db.execute(
        'SELECT id, title, semester FROM course ORDER BY semester, title, id'
    ).fetchall()
    return render_template(
        'grade_form.html',
        students=students,
        courses=courses,
        values=values,
        error=error,
        title=title
    ), status


def read_grade_form(db):
    try:
        id_student = int(request.form.get('id_student', ''))
        id_course = int(request.form.get('id_course', ''))
        value = int(request.form.get('value', ''))
    except ValueError:
        raise ValueError('Усі поля мають містити цілі числа.') from None

    if not (0 <= value <= 100):
        raise ValueError('Оцінка має бути в межах від 0 до 100.')
    if db.execute('SELECT id FROM student WHERE id = ?', (id_student,)).fetchone() is None:
        raise ValueError('Обраного студента не існує.')
    if db.execute('SELECT id FROM course WHERE id = ?', (id_course,)).fetchone() is None:
        raise ValueError('Обраної дисципліни не існує.')
    return id_student, id_course, value


# 9. Додавання оцінки (POST -> 303 -> GET)
@app.route('/grades/new', methods=['GET', 'POST'])
def grade_create():
    if request.method == 'GET':
        return grade_form_page({}, title='Додати нову оцінку')

    db = get_db()
    try:
        data = read_grade_form(db)
    except ValueError as error:
        return grade_form_page(request.form, str(error), 400, title='Додати нову оцінку')

    try:
        with db:
            db.execute(
                'INSERT INTO points (id_student, id_course, value) VALUES (?, ?, ?)',
                data
            )
    except sqlite3.IntegrityError:
        return grade_form_page(
            request.form, 'Запис порушує обмеження бази даних.', 400, title='Додати нову оцінку'
        )

    return redirect(url_for('student_grades', student_id=data[0]), code=303)


# 10. Редагування оцінки (POST -> 303 -> GET)
@app.route('/grades/<int:grade_id>/edit', methods=['GET', 'POST'])
def grade_edit(grade_id):
    db = get_db()
    grade = db.execute('SELECT * FROM points WHERE id = ?', (grade_id,)).fetchone()
    if grade is None:
        abort(404)

    if request.method == 'GET':
        return grade_form_page(dict(grade), title=f'Редагування оцінки №{grade_id}')

    try:
        data = read_grade_form(db)
    except ValueError as error:
        return grade_form_page(
            request.form, str(error), 400, title=f'Редагування оцінки №{grade_id}'
        )

    try:
        with db:
            cursor = db.execute(
                'UPDATE points SET id_student = ?, id_course = ?, value = ? WHERE id = ?',
                (*data, grade_id)
            )
            if cursor.rowcount != 1:
                abort(404)
    except sqlite3.IntegrityError:
        return grade_form_page(
            request.form, 'Зміни порушують обмеження бази даних.', 400,
            title=f'Редагування оцінки №{grade_id}'
        )

    return redirect(url_for('student_grades', student_id=data[0]), code=303)


# 11. Видалення оцінки з підтвердженням (POST -> 303 -> GET)
@app.route('/grades/<int:grade_id>/delete', methods=['GET', 'POST'])
def grade_delete(grade_id):
    db = get_db()
    grade = db.execute("""
        SELECT p.id, p.id_student, p.value, s.name AS student_name, c.title AS course_title
        FROM points AS p
        JOIN student AS s ON s.id = p.id_student
        JOIN course AS c ON c.id = p.id_course
        WHERE p.id = ?
    """, (grade_id,)).fetchone()
    if grade is None:
        abort(404)

    if request.method == 'GET':
        return render_template('grade_delete.html', grade=grade)

    try:
        with db:
            cursor = db.execute('DELETE FROM points WHERE id = ?', (grade_id,))
            if cursor.rowcount != 1:
                abort(404)
    except sqlite3.IntegrityError:
        abort(409, description="Видалення порушує зв'язки між даними.")

    return redirect(url_for('student_grades', student_id=grade['id_student']), code=303)


if __name__ == '__main__':
    app.run(debug=True)
    