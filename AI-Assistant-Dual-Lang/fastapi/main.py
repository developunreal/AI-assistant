import os, json, requests
from datetime import datetime, timedelta
from fastapi import FastAPI, Depends, HTTPException, status, Query
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from fastapi.responses import StreamingResponse
from fastapi.middleware.cors import CORSMiddleware
from passlib.context import CryptContext
from jose import JWTError, jwt
from pydantic import BaseModel
from sqlalchemy import create_engine, Column, Integer, String, Text, ForeignKey, select, distinct
from sqlalchemy.orm import sessionmaker, declarative_base, relationship

# ===== Config from env =====
SECRET_KEY = os.getenv("SECRET_KEY", "dev-secret-change-this")
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 60

OLLAMA_API = os.getenv("OLLAMA_API", "http://ollama:11434/api/chat")
MODEL = os.getenv("OLLAMA_MODEL", "llama3.2")

# ===== FastAPI app =====
app = FastAPI()
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ===== SQLite / SQLAlchemy setup =====
DATABASE_URL = "sqlite:///./data/chat.db"
os.makedirs("./data", exist_ok=True)
engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(bind=engine)
Base = declarative_base()

class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True, index=True)
    username = Column(String, unique=True, index=True)
    password_hash = Column(String)
    messages = relationship("Message", back_populates="owner")

class Message(Base):
    __tablename__ = "messages"
    id = Column(Integer, primary_key=True, index=True)
    session_id = Column(String, index=True)
    role = Column(String)
    content = Column(Text)
    user_id = Column(Integer, ForeignKey("users.id"))
    owner = relationship("User", back_populates="messages")

Base.metadata.create_all(bind=engine)

# ===== Security helpers =====
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="login")

def verify_password(plain, hashed):
    return pwd_context.verify(plain, hashed)

def hash_password(password):
    return pwd_context.hash(password)

def create_access_token(data: dict, expires_delta: timedelta | None = None):
    to_encode = data.copy()
    expire = datetime.utcnow() + (expires_delta or timedelta(minutes=15))
    to_encode.update({"exp": expire, "sub": data.get("sub")})
    return jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)

def get_user(username: str):
    db = SessionLocal()
    user = db.query(User).filter(User.username == username).first()
    db.close()
    return user

def get_current_user(token: str = Depends(oauth2_scheme)):
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        username: str = payload.get("sub")
        if username is None:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED)
    except JWTError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED)
    user = get_user(username)
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED)
    return user

# ===== Pydantic models =====
class SignupIn(BaseModel):
    username: str
    password: str

class AskIn(BaseModel):
    query: str

# ===== Auth endpoints =====
@app.post("/signup")
def signup(payload: SignupIn):
    username = payload.username
    password = payload.password
    if not username or not password:
        raise HTTPException(status_code=400, detail="username & password required")
    db = SessionLocal()
    if db.query(User).filter(User.username == username).first():
        db.close()
        raise HTTPException(status_code=400, detail="Username already exists")
    user = User(username=username, password_hash=hash_password(password))
    db.add(user)
    db.commit()
    db.close()
    return {"msg": "User created successfully"}

@app.post("/login")
def login(form_data: OAuth2PasswordRequestForm = Depends()):
    user = get_user(form_data.username)
    if not user or not verify_password(form_data.password, user.password_hash):
        raise HTTPException(status_code=400, detail="Invalid credentials")
    access_token = create_access_token(
        data={"sub": user.username},
        expires_delta=timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES),
    )
    return {"access_token": access_token, "token_type": "bearer"}

# ===== DB helpers =====
def get_history(session_id: str, user_id: int):
    db = SessionLocal()
    msgs = db.query(Message).filter_by(session_id=session_id, user_id=user_id).order_by(Message.id).all()
    db.close()
    return [{"role": m.role, "content": m.content} for m in msgs]

def save_message(session_id: str, role: str, content: str, user_id: int):
    db = SessionLocal()
    msg = Message(session_id=session_id, role=role, content=content, user_id=user_id)
    db.add(msg)
    db.commit()
    db.close()

# ===== Chat endpoints =====
@app.post("/ask/{session_id}")
def ask_ollama(
    session_id: str,
    payload: AskIn,
    stream: bool = True,
    lang: str = Query("auto", enum=["auto","hindi","english"]),
    current_user: User = Depends(get_current_user),
):
    user_query = payload.query
    save_message(session_id, "user", user_query, current_user.id)
    history = get_history(session_id, current_user.id)

    if lang == "hindi":
        system_msg = {"role": "system", "content": "Reply only in Hindi language."}
    elif lang == "english":
        system_msg = {"role": "system", "content": "Reply only in English language."}
    else:
        system_msg = {"role": "system", "content": "Always reply in the same language as the user's input."}

    request_payload = {"model": MODEL, "messages": [system_msg] + history + [{"role":"user","content":user_query}], "stream": stream}

    if stream:
        def event_stream():
            reply_accum = ""
            with requests.post(OLLAMA_API, json=request_payload, stream=True) as r:
                for line in r.iter_lines():
                    if line:
                        try:
                            data = json.loads(line.decode("utf-8"))
                            if "message" in data and "content" in data["message"]:
                                chunk = data["message"]["content"]
                                reply_accum += chunk
                                yield chunk
                        except Exception:
                            continue
            save_message(session_id, "assistant", reply_accum, current_user.id)
        return StreamingResponse(event_stream(), media_type="text/plain")
    else:
        r = requests.post(OLLAMA_API, json=request_payload)
        reply = r.json()
        if "message" in reply and "content" in reply["message"]:
            save_message(session_id, "assistant", reply["message"]["content"], current_user.id)
        return reply

@app.get("/history/{session_id}")
def get_chat_history(session_id: str, current_user: User = Depends(get_current_user)):
    return {"history": get_history(session_id, current_user.id)}

@app.get("/sessions")
def get_sessions(current_user: User = Depends(get_current_user)):
    db = SessionLocal()
    sessions = db.query(Message.session_id).filter_by(user_id=current_user.id).distinct().all()
    db.close()
    return {"sessions": [s[0] for s in sessions]}
