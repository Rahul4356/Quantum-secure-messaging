from fastapi import FastAPI, Depends, HTTPException, WebSocket, WebSocketDisconnect, Header
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session
from . import models, auth
from .database import engine, get_db, create_database
from .crypto_simple import SimpleCrypto
from pydantic import BaseModel
from typing import List
from fastapi import Header
import json

# Create database tables
create_database()

app = FastAPI(title="Quantum Messaging API")

# CORS middleware for frontend
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://localhost:8080"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Initialize crypto handler
crypto_handler = SimpleCrypto()

# Pydantic models for API
class UserCreate(BaseModel):
    username: str
    password: str

class UserLogin(BaseModel):
    username: str
    password: str

class MessageSend(BaseModel):
    to_username: str
    content: str

# WebSocket connection manager
class ConnectionManager:
    def __init__(self):
        self.active_connections: List[WebSocket] = []
        self.user_connections: dict = {}
    
    async def connect(self, websocket: WebSocket, username: str):
        await websocket.accept()
        self.active_connections.append(websocket)
        self.user_connections[username] = websocket
    
    def disconnect(self, websocket: WebSocket, username: str):
        if websocket in self.active_connections:
            self.active_connections.remove(websocket)
        if username in self.user_connections:
            del self.user_connections[username]
    
    async def send_personal_message(self, message: str, username: str):
        if username in self.user_connections:
            try:
                await self.user_connections[username].send_text(message)
            except:
                pass

manager = ConnectionManager()

@app.get("/")
async def root():
    return {"message": "Quantum Messaging API is running"}

@app.post("/api/register")
async def register_user(user: UserCreate, db: Session = Depends(get_db)):
    # Check if user exists
    db_user = db.query(models.User).filter(models.User.username == user.username).first()
    if db_user:
        raise HTTPException(status_code=400, detail="Username already registered")
    
    # Generate cryptographic keys
    keys = crypto_handler.generate_user_keys()
    
    # Create user
    hashed_password = auth.get_password_hash(user.password)
    db_user = models.User(
        username=user.username,
        password_hash=hashed_password,
        **keys
    )
    
    db.add(db_user)
    db.commit()
    db.refresh(db_user)
    
    return {"message": "User created successfully", "user_id": db_user.id}

@app.post("/api/messages/send")
async def send_message(message: MessageSend, authorization: str = Header(None), db: Session = Depends(get_db)):
    # Simple token extraction (in a real app, use proper dependency injection)
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="No valid token")
    access_token = auth.create_access_token(data={"sub": user.username})
    return {"access_token": access_token, "token_type": "bearer", "username": user.username}

@app.get("/api/users")
async def get_users(db: Session = Depends(get_db)):
    users = db.query(models.User).all()
    return [{"id": user.id, "username": user.username} for user in users]

@app.post("/api/messages/send")
async def send_message(message: MessageSend, authorization: str = None, db: Session = Depends(get_db)):
    # Simple token extraction (in a real app, use proper dependency injection)
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="No valid token")
    
    token = authorization.replace("Bearer ", "")
    current_user = auth.verify_token(token)
    if not current_user:
        raise HTTPException(status_code=401, detail="Invalid token")
    
    # Get sender and receiver
    sender = db.query(models.User).filter(models.User.username == current_user).first()
    receiver = db.query(models.User).filter(models.User.username == message.to_username).first()
    
    if not receiver:
        raise HTTPException(status_code=404, detail="Recipient not found")
    
    # Get or create session
    session = db.query(models.Session).filter(
        ((models.Session.user1_id == sender.id) & (models.Session.user2_id == receiver.id)) |
        ((models.Session.user1_id == receiver.id) & (models.Session.user2_id == sender.id))
    ).first()
    
    if not session:
        # Create new session with key exchange
        sender_keys = {
            'ecdh_private': sender.ecdh_private,
            'ecdh_public': sender.ecdh_public
        }
        receiver_keys = {
            'ecdh_public': receiver.ecdh_public
        }
        
        session_key = crypto_handler.perform_key_exchange(sender_keys, receiver_keys)
        
        session = models.Session(
            user1_id=sender.id,
            user2_id=receiver.id,
            session_key=session_key
        )
        db.add(session)
        db.commit()
    
    # Encrypt message
    encrypted_data = crypto_handler.encrypt_message(session.session_key, message.content)
    
    # Sign message
    sender_keys = {
        'ecdsa_private': sender.ecdsa_private
    }
    signature = crypto_handler.sign_message(sender_keys, message.content)
    
    # Store message
    db_message = models.Message(
        from_user_id=sender.id,
        to_user_id=receiver.id,
        encrypted_content=json.dumps(encrypted_data),
        signature_data=json.dumps(signature)
    )
    db.add(db_message)
    db.commit()
    
    # Send via WebSocket
    await manager.send_personal_message(
        json.dumps({
            "type": "new_message",
            "from": sender.username,
            "content": message.content,
            "timestamp": str(db_message.timestamp)
        }),
        receiver.username
    )
    
    return {"message": "Message sent successfully"}

@app.get("/api/messages/{other_username}")
async def get_messages(other_username: str, authorization: str = Header(None), db: Session = Depends(get_db)):
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="No valid token")
    
    token = authorization.replace("Bearer ", "")
    current_user = auth.verify_token(token)
    if not current_user:
        raise HTTPException(status_code=401, detail="Invalid token")
    
    # Get users
    user = db.query(models.User).filter(models.User.username == current_user).first()
    other = db.query(models.User).filter(models.User.username == other_username).first()
    
    if not other:
        raise HTTPException(status_code=404, detail="User not found")
    
    # Get session
    session = db.query(models.Session).filter(
        ((models.Session.user1_id == user.id) & (models.Session.user2_id == other.id)) |
        ((models.Session.user1_id == other.id) & (models.Session.user2_id == user.id))
    ).first()
    
    if not session:
        return []
    
    # Get messages
    messages = db.query(models.Message).filter(
        ((models.Message.from_user_id == user.id) & (models.Message.to_user_id == other.id)) |
        ((models.Message.from_user_id == other.id) & (models.Message.to_user_id == user.id))
    ).order_by(models.Message.timestamp).all()
    
    result = []
    for msg in messages:
        # Decrypt message
        encrypted_data = json.loads(msg.encrypted_content)
        decrypted_content = crypto_handler.decrypt_message(session.session_key, encrypted_data)
        
        # Verify signature
        signature_data = json.loads(msg.signature_data)
        sender = db.query(models.User).filter(models.User.id == msg.from_user_id).first()
        sender_keys = {
            'ecdsa_public': sender.ecdsa_public
        }
        signature_valid = crypto_handler.verify_signature(sender_keys, decrypted_content, signature_data)
        
        result.append({
            "id": msg.id,
            "from_username": sender.username,
            "content": decrypted_content,
            "timestamp": str(msg.timestamp),
            "signature_verified": signature_valid
        })
    
    return result

@app.websocket("/api/ws/{username}")
async def websocket_endpoint(websocket: WebSocket, username: str):
    await manager.connect(websocket, username)
    try:
        while True:
            data = await websocket.receive_text()
    except WebSocketDisconnect:
        manager.disconnect(websocket, username)

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)