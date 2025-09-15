import bcrypt
import jwt
from datetime import datetime, timedelta
from fastapi import Depends, HTTPException
from sqlalchemy.orm import Session
from fastapi.security import OAuth2PasswordBearer
from app import database
from app import models
from datetime import date, timedelta

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="login")

import asyncio
notification_queue = asyncio.Queue()

class AuthManager():

    def __init__(self):
        self.SECRET_KEY = b"my_custom_secret_123"  # must be bytes
        self.ALGORITHM = "HS256"
        self.ACCESS_TOKEN_EXPIRE_MINUTES = 60
        pass
    
    # Your custom secret (keep it safe, ideally in env variables)
    SECRET_KEY = b"my_custom_secret_123"  # must be bytes
    JWT_SECRET = b"my_custom_secret_123"
    def hash_password(self, password: str) -> str:
        # Combine password + secret
        password_bytes = password.encode('utf-8') + self.SECRET_KEY
        # Generate salt (bcrypt requires a salt)
        salt = bcrypt.gensalt()
        # Hash the password + secret
        hashed = bcrypt.hashpw(password_bytes, salt)
        return hashed.decode('utf-8')

    def verify_password(self, password: str, hashed_password: str) -> bool:
        password_bytes = password.encode('utf-8') + self.SECRET_KEY
        p = bcrypt.checkpw(password_bytes, hashed_password.encode('utf-8'))
        return p

    def create_access_token(self, data: dict):
        to_encode = data.copy()
        expire = datetime.utcnow() + timedelta(minutes=self.ACCESS_TOKEN_EXPIRE_MINUTES)
        to_encode.update({"exp": expire})
        return jwt.encode(to_encode, self.JWT_SECRET, algorithm=self.ALGORITHM)

    def decode_access_token(self, token: str):
        try:
            payload = jwt.decode(token, self.JWT_SECRET, algorithms=[self.ALGORITHM])
            return payload
        except jwt.ExpiredSignatureError:
            return None
        except jwt.InvalidTokenError:
            return None
    
    # ---- Dependency for protected routes ----
    def get_current_user(self, token: str = Depends(oauth2_scheme), db: Session = Depends(database.get_db)):
        payload = self.decode_access_token(token)
        if not payload:
            raise HTTPException(status_code=401, detail="Invalid or expired token")
        user = db.query(models.User).filter(models.User.email == payload.get("username")).first()
        if not user:
            raise HTTPException(status_code=404, detail="User not found")
        return user

def calculate_age(born):
    today = date.today()
    return today.year - born.year - ((today.month, today.day) < (born.month, born.day))

async def produce_notification(to_user_id: int, message: str):
    event = {"to_user_id": to_user_id, "message": message}
    await notification_queue.put(event)

async def notification_worker(db: Session):
    while True:
        event = await notification_queue.get()
        notif = models.Notification(
            user_id=event["to_user_id"],
            message=event["message"]
        )
        db.add(notif)
        db.commit()
        notification_queue.task_done()

