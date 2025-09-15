import json

from datetime import date
from sqlalchemy.orm import Session
from . import models
from pydantic import BaseModel
from app.utils import AuthManager
from typing import Optional
from sqlalchemy import and_
from app.cache import redis_client

authObj = AuthManager()

class LoginRequest(BaseModel):
    email: str
    password: str

class UserCreateRequest(BaseModel):
    name: str
    email: str
    password: str
    dob: date          # <-- Pydantic will parse "YYYY-MM-DD" automatically
    gender: str 
    location: str

def create_user(db: Session, name: str, email: str, password_hash: str, dob: date):
    db_user = models.User(name=name, email=email, password_hash=password_hash, dob=dob)
    db.add(db_user)
    db.commit()
    db.refresh(db_user)
    return db_user

def get_users(db: Session, skip: int = 0, limit: int = 10):
    return db.query(models.User).offset(skip).limit(limit).all()

def get_user(db: Session, user_id: int):
    return db.query(models.User).filter(models.User.id == user_id).first()

def get_user_by_email(db: Session, email: str):
    return db.query(models.User).filter(models.User.email == email).first()

def authenticate_user(db: Session, email: str, password: str):
    user = db.query(models.User).filter(models.User.email == email).first()
    # print(user)
    if not user:
        return None
    if not authObj.verify_password(password, user.password_hash):
        return None
    return authObj.create_access_token({"username":user.email})

class UserPreferenceBase(BaseModel):
    min_age: Optional[int]
    max_age: Optional[int]
    min_height: Optional[float]
    max_height: Optional[float]
    religion: Optional[str]
    caste: Optional[str]
    education: Optional[str]
    occupation: Optional[str]
    location: Optional[str]
    marital_status: Optional[str]
    diet: Optional[str]
    smoking: Optional[bool]
    drinking: Optional[bool]

class UserPreferenceCreate(UserPreferenceBase):
    pass

class UserPreferenceUpdate(UserPreferenceBase):
    pass

class UserPreference(UserPreferenceBase):
    id: int
    user_id: int

    class Config:
        orm_mode = True

def create_user_preference(db: Session, preference: UserPreferenceCreate, user_id: int):
    db_pref = models.UserPreference(**preference.dict(), user_id=user_id)
    db.add(db_pref)
    db.commit()
    db.refresh(db_pref)
    return db_pref

def get_user_preference(db: Session, user_id: int):

    return db.query(models.UserPreference).filter(models.UserPreference.user_id == user_id).first()

def update_user_preference(db: Session, preference: UserPreferenceUpdate, user_id: int):
    db_pref = get_user_preference(db, user_id)
    if not db_pref:
        return None
    for key, value in preference.dict(exclude_unset=True).items():
        setattr(db_pref, key, value)
    db.commit()
    db.refresh(db_pref)
    return db_pref

# def find_matches(db: Session, user_id: int, skip: int = 0, limit: int = 10):
#     pref = get_user_preference(db, user_id)
#     print(pref)
#     if not pref:
#         return []

#     query = db.query(models.User).filter(models.User.id != user_id)

#     # Age filtering (if preference has min/max age)
#     if pref.min_age and pref.max_age:
#         today = date.today()
#         min_dob = date(today.year - pref.max_age, today.month, today.day)
#         max_dob = date(today.year - pref.min_age, today.month, today.day)

#         query = query.filter(
#             and_(
#                 models.User.dob != None,
#                 models.User.dob.between(min_dob, max_dob)
#             )
#         )

#     # Location filter
#     if pref.location:
#         query = query.filter(models.User.location == pref.location)

#     # Gender filter
#     if pref.religion:
#         query = query.filter(models.User.gender != None)  # placeholder
#         # Later: add proper religion column

#     # TODO: Extend filters (education, occupation, etc.)
#     matches = query.offset(skip).limit(limit).all()
#     return matches

def find_matches(db: Session, user_id: int, skip: int = 0, limit: int = 10):
    pref = get_user_preference(db, user_id)
    if not pref:
        return []

    query = db.query(models.User).filter(models.User.id != user_id)

    # Preliminary filters (age, location, religion)
    today = date.today()
    if pref.min_age and pref.max_age:
        min_dob = date(today.year - pref.max_age, today.month, today.day)
        max_dob = date(today.year - pref.min_age, today.month, today.day)
        query = query.filter(models.User.dob.between(min_dob, max_dob))

    # if pref.location:
    #     query = query.filter(models.User.location == pref.location)

    candidates = query.all()
    
    # Compute score for each candidate
    scored_candidates = []
    for candidate in candidates:
        print(candidate)
        score = calculate_match_score(pref, candidate)
        scored_candidates.append({"user": candidate, "score": score})

    # Sort by score descending
    scored_candidates.sort(key=lambda x: x["score"], reverse=True)

    # Apply skip & limit
    return scored_candidates[skip: skip + limit]

def get_mutual_like_users(user_id: int, db: Session):
    # Subquery: users I liked
    my_likes = db.query(models.Like.to_user_id).filter(models.Like.from_user_id == user_id).subquery()
    
    # Mutual likes: those who liked me AND I liked them
    mutual_likes = db.query(models.Like.from_user_id).filter(
        models.Like.from_user_id.in_(my_likes),
        models.Like.to_user_id == user_id
    ).subquery()

    # Get full User objects
    mutual_users = db.query(models.User).filter(models.User.id.in_(mutual_likes)).all()
    
    return mutual_users

def find_mutual_matches(db: Session, user_id: int, skip: int = 0, limit: int = 10):


    # Get current user & preferences
    user = db.query(models.User).filter(models.User.id == user_id).first()
    user_pref = get_user_preference(db, user_id)
    if not user or not user_pref:
        return []

    # Step 1: Get all candidates who match current user's preference
    today = date.today()
    
    # first go to likes table if their is a muthual like.
    mutual_like_users = get_mutual_like_users(user_id, db)
    query = db.query(models.User).filter(models.User.id != user_id)

    # Apply broad filters first (age, location, etc.)
    if user_pref.min_age and user_pref.max_age:
        min_dob = date(today.year - user_pref.max_age, today.month, today.day)
        max_dob = date(today.year - user_pref.min_age, today.month, today.day)
        query = query.filter(models.User.dob.between(min_dob, max_dob))

    if user_pref.location:
        query = query.filter(models.User.location == user_pref.location)

    candidates = query.all() + mutual_like_users

    # Step 2: Mutual scoring
    scored_candidates = []
    for candidate in candidates:
        # Candidate’s own preference
        cand_pref = get_user_preference(db, candidate.id)
        if not cand_pref:
            continue

        # Check if candidate also considers "user" a good match
        user_score = calculate_match_score(user_pref, candidate)
        cand_score = calculate_match_score(cand_pref, user)

        # Mutual condition → both scores above threshold
        if user_score >= 40 and cand_score >= 40:
            avg_score = (user_score + cand_score) // 2
            scored_candidates.append({"user": candidate, "score": avg_score})

    # Sort by highest mutual score
    scored_candidates.sort(key=lambda x: x["score"], reverse=True)

    return scored_candidates[skip: skip + limit]


def calculate_match_score(user_pref, candidate):
    """
    Returns a match score (0-100) for a candidate user
    based on the current user's preferences.
    """
    score = 0

    # Age within range → +20
    if user_pref.min_age and user_pref.max_age and candidate.dob:
        from datetime import date
        today = date.today()
        age = today.year - candidate.dob.year - ((today.month, today.day) < (candidate.dob.month, candidate.dob.day))
        if user_pref.min_age <= age <= user_pref.max_age:
            score += 40

    # Height within range → +10
    if user_pref.min_height and user_pref.max_height and getattr(candidate, "height", None):
        if user_pref.min_height <= candidate.height <= user_pref.max_height:
            score += 10

    # Religion match → +20
    # if user_pref.religion and getattr(candidate, "religion", None):
    #     if candidate.religion.lower() == user_pref.religion.lower():
    #         score += 20

    # Caste match → +10
    # if user_pref.caste and getattr(candidate, "caste", None):
    #     if candidate.caste.lower() == user_pref.caste.lower():
    #         score += 10

    # Education match → +10
    if user_pref.education and getattr(candidate, "education", None):
        if candidate.education.lower() == user_pref.education.lower():
            score += 10

    # Occupation match → +10
    if user_pref.occupation and getattr(candidate, "occupation", None):
        if candidate.occupation.lower() == user_pref.occupation.lower():
            score += 10

    # Location match → +20
    if user_pref.location and candidate.location:
        if candidate.location.lower() == user_pref.location.lower():
            score += 30

    # Lifestyle filters → +10 each
    if user_pref.smoking is not None and hasattr(candidate, "smoking"):
        if candidate.smoking == user_pref.smoking:
            score += 5
    if user_pref.drinking is not None and hasattr(candidate, "drinking"):
        if candidate.drinking == user_pref.drinking:
            score += 5

    return score

def create_like(db: Session, from_user_id: int, to_user_id: int):
    like = models.Like(from_user_id=from_user_id, to_user_id=to_user_id)
    db.add(like)
    db.commit()
    db.refresh(like)
    return like

def get_matches_with_cache(user_id: int, db: Session, skip, limit):
    key = f"matches:{user_id}"

    # 1️⃣ Check cache
    cached = redis_client.get(key)
    if cached:
        print("✅ Cache hit matches")
        return json.loads(cached)

    # 2️⃣ Cache miss → fetch from DB
    print("❌ Cache miss → querying DB")
    matches = find_matches(db, user_id, skip, limit)
    results = [m.as_dict() for m in matches]

    # 3️⃣ Store in Redis with TTL (10 min)
    print("✅ Caching to matches")
    redis_client.setex(key, 600, json.dumps(results))
    return results

def get_mutual_matches_with_cache(user_id: int, db: Session, skip, limit):
    key = f"mutual_matches:{user_id}"

    # 1️⃣ Check cache
    cached = redis_client.get(key)
    if cached:
        print("✅ Cache hit mutual_matches")
        return json.loads(cached)

    # 2️⃣ Cache miss → fetch from DB
    print("❌ Cache miss → querying DB")
    matches = find_mutual_matches(db, user_id, skip, limit)
    results = [m.as_dict() for m in matches]

    # 3️⃣ Store in Redis with TTL (10 min)
    print("✅ Caching to mutual_matches")
    redis_client.setex(key, 600, json.dumps(results))
    return results

def invalidate_user_cache(user_id: int):
    key = f"matches:{user_id}"
    redis_client.delete(key)
    print(f"🗑️ Cache invalidated for {key}")