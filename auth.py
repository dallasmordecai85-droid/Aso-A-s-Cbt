"""Login and logout."""
from flask import Blueprint, flash, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash

from database import get_db

bp = Blueprint("auth", __name__)


@bp.route("/")
def index():
    if session.get("role") == "teacher":
        if session.get("is_admin"):
            return redirect(url_for("teacher.teacher_dashboard"))
        return redirect(url_for("theory.marking_list"))          # subject teachers only mark
    if session.get("role") == "student":
        return redirect(url_for("student_exam.student_dashboard"))
    return redirect(url_for("auth.login"))


@bp.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form["username"].strip()
        password = request.form["password"]
        conn = get_db()
        user = conn.execute("SELECT * FROM users WHERE username=?",
                            (username,)).fetchone()
        conn.close()
        if user and check_password_hash(user["password"], password):
            session.clear()
            session["user_id"] = user["id"]
            session["role"] = user["role"]
            session["is_admin"] = bool(user["is_admin"])
            session["name"] = user["full_name"] or user["username"]
            return redirect(url_for("auth.index"))
        flash("Wrong username or password.")
    return render_template("login.html")


@bp.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("auth.login"))
