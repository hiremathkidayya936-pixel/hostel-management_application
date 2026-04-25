"""Migration script — creates all SIH-specific tables for Hostel Management."""
import mysql.connector, os
from dotenv import load_dotenv
load_dotenv()
db = mysql.connector.connect(host=os.getenv("DB_HOST","localhost"), user=os.getenv("DB_USER","root"),
    password=os.getenv("DB_PASSWORD",""), database=os.getenv("DB_NAME","hostel"))
c = db.cursor()

# Installment plans table
c.execute("""CREATE TABLE IF NOT EXISTS installments (
    id INT AUTO_INCREMENT PRIMARY KEY,
    student_id INT NOT NULL,
    installment_no INT NOT NULL,
    amount INT NOT NULL,
    due_date DATE NOT NULL,
    status VARCHAR(10) DEFAULT 'Pending',
    paid_date DATE DEFAULT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
)""")

# Scholarships/waivers table
c.execute("""CREATE TABLE IF NOT EXISTS scholarships (
    id INT AUTO_INCREMENT PRIMARY KEY,
    student_id INT NOT NULL,
    scholarship_type VARCHAR(50) NOT NULL,
    amount INT NOT NULL,
    applied_by INT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
)""")

# Reminders log table
c.execute("""CREATE TABLE IF NOT EXISTS reminders (
    id INT AUTO_INCREMENT PRIMARY KEY,
    student_id INT NOT NULL,
    reminder_type VARCHAR(20) DEFAULT 'email',
    message TEXT,
    sent_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
)""")

# Payment history table
c.execute("""CREATE TABLE IF NOT EXISTS payment_history (
    id INT AUTO_INCREMENT PRIMARY KEY,
    student_id INT NOT NULL,
    amount INT NOT NULL,
    method VARCHAR(30) DEFAULT 'cash',
    transaction_id VARCHAR(50),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
)""")

# Audit log table (SIH requirement)
c.execute("""CREATE TABLE IF NOT EXISTS audit_log (
    id INT AUTO_INCREMENT PRIMARY KEY,
    user_id INT,
    user_name VARCHAR(100),
    user_role VARCHAR(20),
    action VARCHAR(50) NOT NULL,
    details TEXT,
    target_type VARCHAR(30) DEFAULT '',
    target_id INT DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
)""")

db.commit()
print("[OK] Tables created: installments, scholarships, reminders, payment_history, audit_log")
c.close(); db.close()
