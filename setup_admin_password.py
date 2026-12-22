
from getpass import getpass
from werkzeug.security import generate_password_hash
from app import get_db_connection

password = getpass("Enter new admin password: ")
confirm = getpass("Confirm admin password: ")

if len(password) < 12:
    print("Password must have at least 12 characters.")

elif password != confirm:
    print("Passwords do not match.")

else:
    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor()

        hashed_password = generate_password_hash(password)

        cursor.execute("""
            UPDATE Users
            SET password_hash = %s
            WHERE user_id = 3
              AND email = 'admin@example.com'
              AND role = 'ADMIN'
        """, (hashed_password,))

        if cursor.rowcount == 1:
            connection.commit()
            print("Admin password updated successfully!")
        else:
            connection.rollback()
            print("Admin account not found.")

    except Exception as error:
        if connection is not None:
            connection.rollback()
        print("Error updating admin password:", error)

    finally:
        if cursor is not None:
            cursor.close()
        if connection is not None:
            connection.close()
