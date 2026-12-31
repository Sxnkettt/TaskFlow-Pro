from flask import (
    Flask, render_template, request,
    redirect, url_for, session, flash
)
from werkzeug.security import (
    generate_password_hash, check_password_hash
)
import sqlite3
import secrets
import os
from functools import wraps

app = Flask(__name__)

app.secret_key = os.environ.get(
    "SECRET_KEY", secrets.token_hex(32)
)

DATABASE = "taskflow.db"


def get_db():
    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_db()

    conn.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL
        )
    """)

    conn.execute("""
        CREATE TABLE IF NOT EXISTS projects (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            description TEXT,
            deadline TEXT,
            status TEXT DEFAULT 'Pending'
        )
    """)

    conn.execute("""
        CREATE TABLE IF NOT EXISTS tasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            project_id INTEGER NOT NULL,
            deadline TEXT,
            status TEXT DEFAULT 'Pending',
            FOREIGN KEY (project_id) REFERENCES projects(id)
        )
    """)

    conn.commit()
    conn.close()


# Login Required
def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if "user_id" not in session:
            return redirect(url_for("login"))
        return f(*args, **kwargs)
    return decorated


# Registration
@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = request.form["username"].strip()
        password = request.form["password"]

        if not username or len(password) < 8:
            flash("Enter a username and password of 8 or more characters.")
            return render_template("register.html")

        conn = get_db()

        existing = conn.execute(
            "SELECT id FROM users WHERE username = ?",
            (username,)
        ).fetchone()

        if existing:
            conn.close()
            flash("Username already exists.")
            return render_template("register.html")

        hashed = generate_password_hash(password)

        conn.execute("""
            INSERT INTO users (username, password)
            VALUES (?, ?)
        """, (username, hashed))

        conn.commit()
        conn.close()

        flash("Registration successful! Please login.")
        return redirect(url_for("login"))

    return render_template("register.html")


# Login
@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form["username"].strip()
        password = request.form["password"]

        conn = get_db()

        user = conn.execute(
            "SELECT * FROM users WHERE username = ?",
            (username,)
        ).fetchone()

        conn.close()

        if user and check_password_hash(
            user["password"], password
        ):
            session.clear()
            session["user_id"] = user["id"]
            session["username"] = user["username"]

            return redirect(url_for("dashboard"))

        flash("Invalid username or password.")

    return render_template("login.html")


# Logout
@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("login"))


# Automatic Project Status
def auto_update_projects(conn):
    conn.execute("""
        UPDATE projects
        SET status = CASE
            WHEN NOT EXISTS (
                SELECT 1 FROM tasks
                WHERE tasks.project_id = projects.id
            ) THEN 'Pending'

            WHEN NOT EXISTS (
                SELECT 1 FROM tasks
                WHERE tasks.project_id = projects.id
                AND (tasks.status IS NULL
                     OR tasks.status != 'Completed')
            ) THEN 'Completed'

            WHEN EXISTS (
                SELECT 1 FROM tasks
                WHERE tasks.project_id = projects.id
                AND tasks.status IN ('In Progress', 'Completed')
            ) THEN 'In Progress'

            ELSE 'Pending'
        END
    """)


# Dashboard
@app.route("/")
@login_required
def dashboard():
    conn = get_db()

    auto_update_projects(conn)
    conn.commit()

    projects = conn.execute("""
        SELECT * FROM projects ORDER BY id DESC
    """).fetchall()

    tasks = conn.execute("""
        SELECT tasks.*, projects.name AS project_name
        FROM tasks
        LEFT JOIN projects ON tasks.project_id = projects.id
        ORDER BY tasks.id DESC
    """).fetchall()

    conn.close()

    return render_template(
        "dashboard.html",
        projects=projects,
        tasks=tasks,
        total_projects=len(projects),
        total_tasks=len(tasks),
        pending_tasks=sum(
            1 for t in tasks if t["status"] == "Pending"
        ),
        completed_tasks=sum(
            1 for t in tasks if t["status"] == "Completed"
        )
    )


# Add Project
@app.route("/add-project", methods=["GET", "POST"])
@login_required
def add_project():
    if request.method == "POST":
        conn = get_db()

        conn.execute("""
            INSERT INTO projects (name, description, deadline)
            VALUES (?, ?, ?)
        """, (
            request.form["name"],
            request.form["description"],
            request.form["deadline"]
        ))

        conn.commit()
        conn.close()

        return redirect(url_for("dashboard"))

    return render_template("add_project.html")


# Add Task
@app.route("/add-task", methods=["GET", "POST"])
@login_required
def add_task():
    conn = get_db()

    if request.method == "POST":
        project_id = request.form["project_id"]

        project = conn.execute(
            "SELECT id FROM projects WHERE id = ?",
            (project_id,)
        ).fetchone()

        if project is None:
            conn.close()
            return "Invalid project", 400

        conn.execute("""
            INSERT INTO tasks (title, project_id, deadline)
            VALUES (?, ?, ?)
        """, (
            request.form["title"],
            project_id,
            request.form["deadline"]
        ))

        auto_update_projects(conn)

        conn.commit()
        conn.close()

        return redirect(url_for("dashboard"))

    projects = conn.execute("""
        SELECT * FROM projects ORDER BY id DESC
    """).fetchall()

    conn.close()

    return render_template("add_task.html", projects=projects)


# Update Task
@app.route("/update-task/<int:task_id>", methods=["POST"])
@login_required
def update_task(task_id):
    status = request.form.get("status")

    if status in ["Pending", "In Progress", "Completed"]:
        conn = get_db()

        conn.execute("""
            UPDATE tasks SET status = ? WHERE id = ?
        """, (status, task_id))

        auto_update_projects(conn)

        conn.commit()
        conn.close()

    return redirect(url_for("dashboard"))


# Delete Task
@app.route("/delete-task/<int:task_id>", methods=["POST"])
@login_required
def delete_task(task_id):
    conn = get_db()

    conn.execute("""
        DELETE FROM tasks WHERE id = ?
    """, (task_id,))

    auto_update_projects(conn)

    conn.commit()
    conn.close()

    return redirect(url_for("dashboard"))


if __name__ == "__main__":
    init_db()
    app.run(host="0.0.0.0", port=5000, debug=False)