from app.database import create_database, SessionLocal
from app.models import User

# Create database
create_database()

# Test database connection
db = SessionLocal()
print("Database connection successful!")

# Test creating a user (without crypto keys for now)
test_user = User(username="testuser", password_hash="dummy_hash")
db.add(test_user)
db.commit()
print("User created successfully!")

db.close()
print("Basic setup working!")