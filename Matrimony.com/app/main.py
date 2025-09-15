from fastapi import FastAPI, Depends, APIRouter, HTTPException
from sqlalchemy.orm import Session
from . import models, crud, database
from app.utils import *
from fastapi.security import OAuth2PasswordBearer
from fastapi_utils.tasks import repeat_every  # pip install fastapi-utils

models.Base.metadata.create_all(bind=database.engine)


app = FastAPI(title="Matrimony API")

authObj = AuthManager()

@app.on_event("startup")
@repeat_every(seconds=2)  # every 2 seconds check queue
async def process_notifications() -> None:
    db: Session = next(database.get_db())

    while not notification_queue.empty():
        event = await notification_queue.get()
        notif = models.Notification(
            user_id=event["to_user_id"],
            message=event["message"]
        )
        db.add(notif)
        db.commit()
        notification_queue.task_done()

# Define OAuth2 Bearer
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="users/login")  # <-- your login endpoint

# ---------------- USERS ----------------
usersrouter = APIRouter(prefix="/users", tags=["users"])

@usersrouter.post("/")
def create_user(request: crud.UserCreateRequest, db: Session = Depends(database.get_db)):
    hashed_password = authObj.hash_password(request.password)
    return crud.create_user(db, request.name, request.email, hashed_password, request.dob)

@usersrouter.get("/")
def list_users(skip: int = 0, limit: int = 10, db: Session = Depends(database.get_db)):
    return crud.get_users(db, skip, limit)

@usersrouter.get("/others/{user_id}")
def read_user(user_id: int, db: Session = Depends(database.get_db)):
    user = crud.get_user(db, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    return user

@usersrouter.post("/login")
def login(request: crud.LoginRequest, db: Session = Depends(database.get_db)):
    token = crud.authenticate_user(db, request.email, request.password)
    return {"access_token": token, "token_type": "bearer"}

@usersrouter.get("/me")
def read_me(current_user=Depends(authObj.get_current_user)):
    return {"id": current_user.id, "name": current_user.name, "email": current_user.email}


# ---------------- PREFERENCES ----------------
preferencesrouter = APIRouter(prefix="/preferences", tags=["preferences"])

@preferencesrouter.post("/")
def create_preference(
    preference: crud.UserPreferenceCreate,
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(authObj.get_current_user),
):
    db_pref = crud.get_user_preference(db, current_user.id)
    if db_pref:
        raise HTTPException(status_code=400, detail="Preferences already set. Use update.")
    return crud.create_user_preference(db, preference, current_user.id)

@preferencesrouter.get("/me")
def read_my_preference(
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(authObj.get_current_user),
):
    pref = crud.get_user_preference(db, current_user.id)
    if not pref:
        raise HTTPException(status_code=404, detail="No preferences found")
    return pref

@preferencesrouter.put("/")
def update_preference(
    preference: crud.UserPreferenceUpdate,
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(authObj.get_current_user),
):
    updated = crud.update_user_preference(db, preference, current_user.id)
    if not updated:
        raise HTTPException(status_code=404, detail="No preferences found")
    return updated


# ---------------- MATCHES ----------------
matchesrouter = APIRouter(prefix="/matches", tags=["matches"])

# @matchesrouter.get("/me")
# def get_my_matches(
#     skip: int = 0,
#     limit: int = 10,
#     db: Session = Depends(database.get_db),
#     current_user: models.User = Depends(authObj.get_current_user),
# ):
#     matches = crud.find_matches(db, current_user.id, skip, limit)
#     return {"user_id": current_user.id, "matches": matches}

@matchesrouter.get("/me")
def get_my_matches(
    skip: int = 0,
    limit: int = 10,
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(authObj.get_current_user),
):
    matches = crud.get_matches_with_cache(current_user.id, db, skip, limit)

    # Return simplified JSON with score
    return [
        {
            "id": m["user"].id,
            "name": m["user"].name,
            "dob": m["user"].dob,
            "location": m["user"].location,
            "score": m["score"]
        }
        for m in matches
    ]

@matchesrouter.get("/me/mutual")
def get_my_mutual_matches(
    skip: int = 0,
    limit: int = 10,
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(authObj.get_current_user),
):
    matches = crud.get_mutual_matches_with_cache(current_user.id,db, skip, limit)

    return [
        {
            "id": m["user"].id,
            "name": m["user"].name,
            "dob": m["user"].dob,
            "location": m["user"].location,
            "score": m["score"]
        }
        for m in matches
    ]


likesrouter = APIRouter(prefix="/likes", tags=["likes"])

@likesrouter.post("/{to_user_id}")
async def like_user(
    to_user_id: int,
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(authObj.get_current_user)
):
    if current_user.id == to_user_id:
        raise HTTPException(status_code=400, detail="You cannot like yourself")

    # create like
    like = crud.create_like(db, from_user_id=current_user.id, to_user_id=to_user_id)

    # trigger notification producer
    await produce_notification(to_user_id, f"{current_user.name} liked your profile!")

    return {"message": "Like registered", "like_id": like.id}

notificationsrouter = APIRouter(prefix="/notifications", tags=["notifications"])

@notificationsrouter.get("/me")
def get_my_notifications(
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(authObj.get_current_user),
):
    return db.query(models.Notification).filter(
        models.Notification.user_id == current_user.id,
        models.Notification.is_read == False
    ).all()

@notificationsrouter.put("/{notification_id}/read")
def mark_notification_read(
    notification_id: int,
    db: Session = Depends(database.get_db),
    current_user: models.User = Depends(authObj.get_current_user),
):
    notif = db.query(models.Notification).filter(
        models.Notification.id == notification_id,
        models.Notification.user_id == current_user.id
    ).first()

    if not notif:
        raise HTTPException(status_code=404, detail="Notification not found")

    notif.is_read = True
    db.commit()
    db.refresh(notif)
    return notif

# Register routers
app.include_router(usersrouter)
app.include_router(preferencesrouter)
app.include_router(matchesrouter)
app.include_router(likesrouter)
app.include_router(notificationsrouter)  # from earlier step
