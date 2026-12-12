import os
from datetime import datetime, timezone
from functools import wraps
import secrets
import requests
from datetime import timedelta
from sqlalchemy import UniqueConstraint

from flask import Flask, render_template, request, redirect, url_for, flash, abort
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin, login_user, logout_user, login_required, current_user
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "change-this-development-secret")
app.config["SQLALCHEMY_DATABASE_URI"] = os.environ.get("DATABASE_URL", "sqlite:///marck_predictions.db")
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

db = SQLAlchemy(app)
login_manager = LoginManager(app)
login_manager.login_view = "login"
login_manager.login_message_category = "info"


class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), default="admin", nullable=False)

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)


class Prediction(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    competition = db.Column(db.String(120), nullable=False)
    home_team = db.Column(db.String(120), nullable=False)
    away_team = db.Column(db.String(120), nullable=False)
    kickoff = db.Column(db.DateTime, nullable=True)
    pick = db.Column(db.String(80), nullable=False)
    confidence = db.Column(db.Integer, nullable=False, default=50)
    over25 = db.Column(db.String(30), default="Not provided")
    btts = db.Column(db.String(30), default="Not provided")
    correct_score = db.Column(db.String(30), default="Not provided")
    access = db.Column(db.String(10), default="free", nullable=False)  # free or vip
    status = db.Column(db.String(20), default="upcoming", nullable=False)  # upcoming/won/lost/void
    notes = db.Column(db.Text, default="")
    published = db.Column(db.Boolean, default=True, nullable=False)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))


@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))


def admin_required(view):
    @wraps(view)
    @login_required
    def wrapped(*args, **kwargs):
        if current_user.role != "admin":
            abort(403)
        return view(*args, **kwargs)
    return wrapped


@app.context_processor
def inject_now():
    return {"year": datetime.now().year}


@app.route("/")
def home():
    predictions = Prediction.query.filter_by(published=True).order_by(Prediction.kickoff.asc(), Prediction.created_at.desc()).all()
    free = [p for p in predictions if p.access == "free"]
    vip_count = sum(1 for p in predictions if p.access == "vip")
    return render_template("home.html", predictions=free, vip_count=vip_count)


@app.route("/vip")
def vip():
    # VIP picks are deliberately not exposed here; connect a payment/subscription provider
    # and authenticated member accounts before granting access.
    return render_template("vip.html")


@app.route("/results")
def results():
    completed = Prediction.query.filter(
        Prediction.published.is_(True), Prediction.status.in_(["won", "lost", "void"])
    ).order_by(Prediction.created_at.desc()).all()
    return render_template("results.html", predictions=completed)


@app.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("admin"))
    if request.method == "POST":
        user = User.query.filter_by(username=request.form.get("username", "").strip()).first()
        if user and user.check_password(request.form.get("password", "")):
            login_user(user)
            return redirect(url_for("admin"))
        flash("Incorrect username or password.", "error")
    return render_template("login.html")


@app.route("/logout")
@login_required
def logout():
    logout_user()
    return redirect(url_for("home"))


@app.route("/admin")
@admin_required
def admin():
    predictions = Prediction.query.order_by(Prediction.created_at.desc()).all()
    return render_template("admin.html", predictions=predictions)


@app.route("/admin/predictions/new", methods=["GET", "POST"])
@admin_required
def new_prediction():
    if request.method == "POST":
        try:
            confidence = int(request.form.get("confidence", "50"))
            if not 1 <= confidence <= 99:
                raise ValueError()
        except ValueError:
            flash("Confidence must be a whole number from 1 to 99.", "error")
            return render_template("prediction_form.html", prediction=None)

        kickoff_raw = request.form.get("kickoff", "").strip()
        kickoff = datetime.fromisoformat(kickoff_raw) if kickoff_raw else None
        p = Prediction(
            competition=request.form.get("competition", "").strip(),
            home_team=request.form.get("home_team", "").strip(),
            away_team=request.form.get("away_team", "").strip(),
            kickoff=kickoff,
            pick=request.form.get("pick", "").strip(),
            confidence=confidence,
            over25=request.form.get("over25", "Not provided"),
            btts=request.form.get("btts", "Not provided"),
            correct_score=request.form.get("correct_score", "").strip() or "Not provided",
            access=request.form.get("access", "free"),
            notes=request.form.get("notes", "").strip(),
            published=request.form.get("published") == "on",
        )
        if not all([p.competition, p.home_team, p.away_team, p.pick]):
            flash("Competition, both teams and main prediction are required.", "error")
            return render_template("prediction_form.html", prediction=None)
        if p.access not in ("free", "vip"):
            p.access = "free"
        db.session.add(p)
        db.session.commit()
        flash("Prediction saved.", "success")
        return redirect(url_for("admin"))
    return render_template("prediction_form.html", prediction=None)


@app.route("/admin/predictions/<int:prediction_id>/edit", methods=["GET", "POST"])
@admin_required
def edit_prediction(prediction_id):
    p = db.get_or_404(Prediction, prediction_id)
    if request.method == "POST":
        try:
            confidence = int(request.form.get("confidence", "50"))
            if not 1 <= confidence <= 99:
                raise ValueError()
        except ValueError:
            flash("Confidence must be a whole number from 1 to 99.", "error")
            return render_template("prediction_form.html", prediction=p)
        p.competition = request.form.get("competition", "").strip()
        p.home_team = request.form.get("home_team", "").strip()
        p.away_team = request.form.get("away_team", "").strip()
        kickoff_raw = request.form.get("kickoff", "").strip()
        p.kickoff = datetime.fromisoformat(kickoff_raw) if kickoff_raw else None
        p.pick = request.form.get("pick", "").strip()
        p.confidence = confidence
        p.over25 = request.form.get("over25", "Not provided")
        p.btts = request.form.get("btts", "Not provided")
        p.correct_score = request.form.get("correct_score", "").strip() or "Not provided"
        p.access = request.form.get("access", "free")
        p.status = request.form.get("status", "upcoming")
        p.notes = request.form.get("notes", "").strip()
        p.published = request.form.get("published") == "on"
        db.session.commit()
        flash("Prediction updated.", "success")
        return redirect(url_for("admin"))
    return render_template("prediction_form.html", prediction=p)


@app.post("/admin/predictions/<int:prediction_id>/delete")
@admin_required
def delete_prediction(prediction_id):
    p = db.get_or_404(Prediction, prediction_id)
    db.session.delete(p)
    db.session.commit()
    flash("Prediction deleted.", "success")
    return redirect(url_for("admin"))


@app.cli.command("init-db")
def init_db():
    """Create tables and an initial admin account from environment variables."""
    db.create_all()
    username = os.environ.get("ADMIN_USERNAME", "admin")
    password = os.environ.get("ADMIN_PASSWORD")
    if not password:
        print("Set ADMIN_PASSWORD before creating the admin account.")
        return
    if not User.query.filter_by(username=username).first():
        user = User(username=username, role="admin")
        user.set_password(password)
        db.session.add(user)
        db.session.commit()
        print(f"Admin account '{username}' created.")
    else:
        print(f"Admin account '{username}' already exists.")


with app.app_context():
    db.create_all()


if __name__ == "__main__":
    app.run(debug=os.environ.get("FLASK_DEBUG") == "1")
