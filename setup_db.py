"""Database setup script for Hostel Management - creates new tables and admin user."""
import os
import mysql.connector
from dotenv import load_dotenv

load_dotenv()

db = mysql.connector.connect(
    host=os.getenv("DB_HOST", "localhost"),
    user=os.getenv("DB_USER", "root"),
    password=os.getenv("DB_PASSWORD", ""),
    database=os.getenv("DB_NAME", "hostel")
)
cursor = db.cursor()

# Add role column to users
try:
    cursor.execute("ALTER TABLE users ADD COLUMN role VARCHAR(20) DEFAULT 'student'")
    db.commit()
    print("Added role column")
except:
    print("Role column exists")

# Rooms table
cursor.execute("""CREATE TABLE IF NOT EXISTS rooms (
    id INT AUTO_INCREMENT PRIMARY KEY, room_no VARCHAR(10) NOT NULL UNIQUE,
    room_type VARCHAR(20) DEFAULT 'double', capacity INT DEFAULT 2,
    occupied INT DEFAULT 0, floor INT DEFAULT 1,
    status VARCHAR(20) DEFAULT 'available', created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
)""")
db.commit()

# Complaints table
cursor.execute("""CREATE TABLE IF NOT EXISTS complaints (
    id INT AUTO_INCREMENT PRIMARY KEY, user_id INT NOT NULL,
    subject VARCHAR(200) NOT NULL, description TEXT,
    status VARCHAR(20) DEFAULT 'open',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP, resolved_at TIMESTAMP NULL
)""")
db.commit()

# Notices table
cursor.execute("""CREATE TABLE IF NOT EXISTS notices (
    id INT AUTO_INCREMENT PRIMARY KEY, title VARCHAR(200) NOT NULL,
    content TEXT, posted_by INT NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
)""")
db.commit()

# Default admin accounts
for email in [
    ('Admin', 'admin@hostelhub.com'),
    ('Admin', 'admin@gmail.com')
]:
    name, addr = email
    password = 'admin123'
    cursor.execute("SELECT id FROM users WHERE email=%s", (addr,))
    user_exists = cursor.fetchone()
    if user_exists:
        cursor.execute("UPDATE users SET role='admin', password=%s WHERE email=%s", (password, addr))
        db.commit()
        print(f"Admin updated: {addr} / {password}")
    else:
        cursor.execute("INSERT INTO users (name, email, password, role) VALUES (%s,%s,%s,%s)",
                       (name, addr, password, 'admin'))
        db.commit()
        print(f"Admin created: {addr} / {password}")

# Update null or empty roles to default student role
cursor.execute("UPDATE users SET role='student' WHERE role IS NULL OR role=''")
db.commit()

# Sample rooms
for r in [('101','single',1,0,1),('102','double',2,0,1),('103','double',2,0,1),
          ('201','single',1,0,2),('202','double',2,0,2),('203','triple',3,0,2),
          ('301','double',2,0,3),('302','double',2,0,3)]:
    try:
        cursor.execute("INSERT INTO rooms (room_no,room_type,capacity,occupied,floor) VALUES (%s,%s,%s,%s,%s)", r)
        db.commit()
    except: pass

print("Database setup complete!")
cursor.close()
db.close()
