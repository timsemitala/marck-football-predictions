
import os
from getpass import getpass
from dotenv import load_dotenv
from app import app, db, User

load_dotenv()

with app.app_context():
    db.create_all()
    username = os.getenv("ADMIN_USERNAME", "admin")
    user = User.query.filter_by(username=username).first()

    password = getpass("Enter new admin password: ")

    if len(password) < 10:
        print("Password must be at least 10 characters.")
    else:
        if user is None:
            user = User(username=username, role="admin")
            db.session.add(user)

        user.role = "admin"
        user.set_password(password)
        db.session.commit()

        print("Administrator account successfully reset!")
        print("Username:", username)
