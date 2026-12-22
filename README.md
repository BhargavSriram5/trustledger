# TrustLedger

TrustLedger is a donation transparency system. It tracks money and material donations, approves expenses, registers beneficiaries, and records resource allocations. Donors and the public can see where the money and materials go.

The app uses Flask for the web pages and MySQL for the database.

## Requirements

- Python 3.9 or newer
- MySQL Server 8 or newer
- The MySQL command line client (`mysql`)

## 1. Set up the database

Start MySQL Server. Then run the SQL file from the project folder:

```bash
mysql -u root -p < sql/project_sqlcode.sql
```

This command creates the `DonationTransparencyDB` database, its tables, triggers, stored procedure, and sample data.

You can also log in to the MySQL client and run:

```
source sql/project_sqlcode.sql;
```

> Run the file with the `mysql` client. The file uses `DELIMITER` commands, so some other tools cannot run it.

## 2. Set the database login

Open `app.py` and look at `get_db_connection()`:

```python
def get_db_connection():
    return mysql.connector.connect(
        host="localhost",
        user="root",
        password="root",
        database="DonationTransparencyDB"
    )
```

Change `user` and `password` to your MySQL login if it is different.

## 3. Install the packages

Create a virtual environment and install the packages from `requirements.txt`.

Windows (Command Prompt or PowerShell):

```bash
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
```

macOS or Linux:

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

## 4. Set the admin password

The sample admin user (`admin@example.com`) has a placeholder password. Set a real password before you log in:

```bash
python setup_admin_password.py
```

The new password must have at least 12 characters.

## 5. Run the app

```bash
python app.py
```

Open <http://127.0.0.1:5000> in your browser.

| Page | Address |
| --- | --- |
| Home and active campaigns | `/` |
| Money transparency | `/transparency` |
| Material transparency | `/resource-transparency` |
| Admin login | `/admin/login` |
| Admin dashboard | `/admin/dashboard` |

You can set the Flask secret key with the `FLASK_SECRET_KEY` environment variable. If you do not set it, the app makes a random key at each start.

## Project structure

```
app.py                        Flask routes and database queries
setup_admin_password.py       Sets the admin password
requirements.txt              Python packages
sql/project_sqlcode.sql       Database, tables, triggers, procedure, sample data
templates/                    HTML pages
TrustLedger_DBMS_Presentation.pdf   Project presentation
```

## Troubleshooting

- **"Database connection failed"**: check that MySQL Server is running and that the login in `app.py` is correct. Open `/test-db` to test the connection.
- **Admin login fails**: run `python setup_admin_password.py` again. The sample data does not contain a real password.
- **SQL file stops with an error**: run it with the `mysql` command line client. Create the database on a clean server, because the file runs `CREATE DATABASE DonationTransparencyDB`.
