import json
import hashlib
import random
from datetime import date, timedelta
from faker import Faker
from sqlalchemy.orm import Session
from app.models import User, UserPreference
from app.database import SessionLocal
from app.utils import *
import os

fake = Faker("en_IN")
authObj = AuthManager()

# Config
TOTAL_USERS = 10
PASSWORD = "password123"
BASE_URL = "http://localhost:8001"
OUTPUT_DIR = "postman_envs"

if not os.path.exists(OUTPUT_DIR):
    os.makedirs(OUTPUT_DIR)

# def hash_password(password: str) -> str:
#     """SHA256 password hash for dev seeding"""
#     return hashlib.sha256(password.encode()).hexdigest()

def random_dob(min_age=21, max_age=40):
    today = date.today()
    age = random.randint(min_age, max_age)
    return today - timedelta(days=age*365 + random.randint(0, 365))

def weighted_choice(options, weights):
    return random.choices(options, weights=weights, k=1)[0]

def seed_users_and_create_envs():
    db: Session = SessionLocal()

    # Clear old data
    db.query(UserPreference).delete()
    db.query(User).delete()
    db.commit()

    users = []

    male_pref_age = (24, 38)
    female_pref_age = (21, 35)

    for i in range(TOTAL_USERS):
        gender = "male" if i % 2 == 0 else "female"
        name = fake.first_name_male() if gender == "male" else fake.first_name_female()
        email = f"user{i}@test.com"
        location = fake.city()

        # Create User
        user = User(
            name=name,
            email=email,
            password_hash=authObj.hash_password(PASSWORD),
            dob=random_dob(),
            gender=gender,
            location=location
        )
        db.add(user)
        db.flush()  # get user.id

        # Preferences
        if gender == "male":
            pref_min_age, pref_max_age = female_pref_age
        else:
            pref_min_age, pref_max_age = male_pref_age

        # Weighted age
        if random.random() < 0.3:
            min_age = random.randint(pref_min_age, pref_max_age-3)
            max_age = min_age + random.randint(1,3)
        else:
            min_age = pref_min_age
            max_age = pref_max_age

        # Weighted height
        if random.random() < 0.3:
            min_height = round(random.uniform(5.2, 5.6),1)
            max_height = min_height + round(random.uniform(0.1,0.3),1)
        else:
            min_height = 5.0
            max_height = 6.2

        pref = UserPreference(
            user_id=user.id,
            min_age=min_age,
            max_age=max_age,
            min_height=min_height,
            max_height=max_height,
            religion=weighted_choice(["Hindu","Christian","Muslim"], [0.7,0.2,0.1]),
            caste=weighted_choice(["Brahmin","OBC","General","Other"], [0.4,0.3,0.2,0.1]),
            education=weighted_choice(["B.Tech","MBA","MCA","B.Sc"], [0.4,0.3,0.2,0.1]),
            occupation=weighted_choice(["Engineer","Doctor","Teacher","Designer"], [0.4,0.3,0.2,0.1]),
            location=location,
            marital_status="Single",
            diet=weighted_choice(["Veg","Non-Veg"], [0.7,0.3]),
            smoking=weighted_choice([True,False], [0.2,0.8]),
            drinking=weighted_choice([True,False], [0.3,0.7]),
        )
        db.add(pref)
        users.append(user)

        # Create Postman environment JSON
        env = {
            "id": f"matrimony-env-user{i}",
            "name": f"MatrimonyEnv-user{i}",
            "values": [
                {"key": "base_url", "value": BASE_URL, "type": "text", "enabled": True},
                {"key": "user_email", "value": email, "type": "text", "enabled": True},
                {"key": "user_password", "value": PASSWORD, "type": "text", "enabled": True},
                {"key": "auth_token", "value": "", "type": "text", "enabled": True},
                {"key": "user_id", "value": "", "type": "text", "enabled": True}
            ],
            "_postman_variable_scope": "environment",
            "_postman_exported_at": "2025-09-14T12:00:00.000Z",
            "_postman_exported_using": "Postman/10.0"
        }

        # Save JSON file
        with open(os.path.join(OUTPUT_DIR, f"user{i}_env.json"), "w") as f:
            json.dump(env, f, indent=2)

    db.commit()
    db.close()
    print(f"✅ Seeded {TOTAL_USERS} users and created Postman environment JSONs in '{OUTPUT_DIR}'")

if __name__ == "__main__":
    seed_users_and_create_envs()
