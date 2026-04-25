import os
import sys
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# Get credentials from .env
db_host = os.getenv('DB_HOST')
db_user = os.getenv('DB_USER')
db_password = os.getenv('DB_PASSWORD')
db_name = os.getenv('DB_NAME')

print(f"Credentials from .env:")
print(f"  Host: {db_host}")
print(f"  User: {db_user}")
print(f"  Database: {db_name}")
print(f"  Password: {'*' * len(db_password) if db_password else 'None'}")
print()

# Try to connect using mysql.connector
try:
    import mysql.connector
    
    print("Attempting to connect to MySQL database...")
    connection = mysql.connector.connect(
        host=db_host,
        user=db_user,
        password=db_password,
        database=db_name
    )
    
    print("✓ Connection successful!")
    print(f"✓ Connected to database: {db_name}")
    print()
    
    # Get table information
    cursor = connection.cursor()
    cursor.execute("SHOW TABLES;")
    
    tables = cursor.fetchall()
    
    if tables:
        print(f"✓ Tables found in database '{db_name}':")
        for table in tables:
            print(f"  - {table[0]}")
    else:
        print(f"⚠ No tables found in database '{db_name}'")
    
    cursor.close()
    connection.close()
    
except ImportError:
    print("ERROR: mysql.connector module not installed")
    print("Installing mysql-connector-python...")
    os.system("pip install mysql-connector-python")
except mysql.connector.Error as err:
    if err.errno == 2003:
        print(f"✗ ERROR: Cannot connect to MySQL server on '{db_host}'")
        print("  Make sure MySQL is running and accessible")
    elif err.errno == 1045:
        print(f"✗ ERROR: Access denied for user '{db_user}'@'{db_host}'")
        print("  Check your username and password")
    elif err.errno == 1049:
        print(f"✗ ERROR: Unknown database '{db_name}'")
    else:
        print(f"✗ ERROR: {err}")
except Exception as e:
    print(f"✗ ERROR: {type(e).__name__}: {e}")
