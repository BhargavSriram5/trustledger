# TrustLedger

TrustLedger is a **Flask + MySQL** donation transparency web application. It tracks money and material donations, manages campaign budgets, approves expenses, registers beneficiaries, allocates donated resources, and publishes live transparency views so donors and the public can verify how funds and supplies are used.

## Features

- **Public Portal**: Browse active campaigns, submit money or material donations, and view live money and material transparency dashboards.
- **Admin Dashboard**: Secure session-based admin login with no-cache headers for `/admin/*` routes.
- **Campaign, Donation & Expense Management**: Create/manage campaigns, verify or reject donations, approve or reject expenses, and review full history logs.
- **Beneficiaries & Resource Allocations**: Register and approve beneficiaries and allocate verified material inventory with quantity checks.
- **Audit Logs & CSV Reports**: View audit records and export transparency reports as CSV files.
- **Database Integrity**: Normalized MySQL schema with foreign keys, `CHECK` constraints, the `CampaignTransparency` SQL view, and an index on `Donations(campaign_id, status)`. The full local script also includes a trigger (`trg_donation_status_audit`) and stored procedure (`VerifyDonation`).

## Main Routes

| Page | Route |
| --- | --- |
| Home and active campaigns | `/` |
| Donate to a campaign | `/donate/<campaign_id>` |
| Submit donation (POST) | `/submit-donation` |
| Money transparency | `/transparency` |
| Material transparency | `/resource-transparency` |
| Admin login | `/admin/login` |
| Admin dashboard | `/admin/dashboard` |
| Database connectivity check | `/test-db` |

## Environment Variables

`app.py` reads configuration from environment variables and falls back to local defaults if they are not set:

| Variable | Default | Description |
| --- | --- | --- |
| `DB_HOST` | `localhost` | MySQL server hostname |
| `DB_PORT` | `3306` | MySQL server port |
| `DB_USER` | `root` | MySQL username |
| `DB_PASSWORD` | `root` | MySQL password |
| `DB_NAME` | `DonationTransparencyDB` | MySQL database name |
| `DB_SSL` | *(empty)* | Set to `1` to require TLS/SSL (needed for cloud MySQL like TiDB Cloud / Aiven) |
| `DB_SSL_CA` | *(empty)* | Optional path to a MySQL CA certificate file (defaults to `/etc/ssl/certs/ca-certificates.crt` on Linux when `DB_SSL=1`) |
| `DB_SSL_CA_PEM` | *(empty)* | Optional raw CA certificate PEM text (useful on Vercel when you cannot upload a `.pem` file) |
| `FLASK_SECRET_KEY` | Random key per restart | Secret key for Flask sessions (set a strong fixed value in production) |
| `FLASK_DEBUG` | `0` | Set to `1` only for local development debugging |
| `PORT` | `5000` | Port used when running `python app.py` directly |

> **Never commit real passwords or secret keys to Git.** Set them in your shell locally or inside your host's environment/WSGI configuration.

---

## Option A: Deploy on Vercel + External MySQL (Zero-Config Flask)

Vercel automatically detects Flask applications from `app.py` and `requirements.txt`. Because **Vercel does not provide a built-in MySQL database**, pair it with a free MySQL-compatible cloud database such as **TiDB Cloud Serverless** or **Aiven for MySQL**.

### 1. Create a free cloud MySQL database

For example, with **TiDB Cloud Serverless** (or Aiven for MySQL):

1. Create a free cluster and a database named `DonationTransparencyDB`.
2. Copy the connection details: **Host**, **Port** (e.g., `4000` for TiDB Cloud or your Aiven port), **User**, **Password**, and **Database**.
3. Import [sql/pythonanywhere_schema.sql](sql/pythonanywhere_schema.sql) into that database (it omits `CREATE DATABASE`, `USE`, triggers, and stored procedures so it runs cleanly on managed cloud MySQL tiers).
4. Run `setup_admin_password.py` with those `DB_*` variables (plus `DB_SSL=1`) to replace the placeholder password for `admin@example.com`:

```bash
DB_HOST="<your-host>" \
DB_PORT="<your-port>" \
DB_USER="<your-user>" \
DB_PASSWORD="<your-password>" \
DB_NAME="DonationTransparencyDB" \
DB_SSL="1" \
python setup_admin_password.py
```

### 2. Import the repository into Vercel

1. Go to <https://vercel.com/new> and import `BhargavSriram5/trustledger`.
2. Leave the framework preset as **Flask** (Vercel auto-detects `app.py` and `requirements.txt`).
3. Add these **Environment Variables** before clicking **Deploy**:
   - `DB_HOST`
   - `DB_PORT`
   - `DB_USER`
   - `DB_PASSWORD`
   - `DB_NAME`
   - `DB_SSL` = `1`
   - `DB_SSL_CA_PEM` *(only if your host uses a custom CA cert, such as Aiven)*
   - `FLASK_SECRET_KEY` *(generate with `python -c "import secrets; print(secrets.token_hex(32))"`)*.
4. Click **Deploy**.
5. Once live, open `/test-db`, `/`, `/transparency`, `/resource-transparency`, and `/admin/login`.

---

## Option B: Deploy on PythonAnywhere (Free Flask + Built-in MySQL)

PythonAnywhere hosts both the Flask web app and a built-in MySQL database on the same free account.

### 1. Create a PythonAnywhere account

Sign up for a free **Beginner** account at <https://www.pythonanywhere.com>. Note your **username** (shown at the top of the dashboard) — it is used in your database name and URL (`https://<username>.pythonanywhere.com`).

### 2. Create the MySQL database

1. Open the **Databases** tab in PythonAnywhere.
2. Under **MySQL**, set a database password and click **Initialize MySQL** (first time only).
3. Under **Create a database**, enter `DonationTransparencyDB` and click **Create**.
   - PythonAnywhere names your database `<username>$DonationTransparencyDB`.
   - Note your MySQL **Database host address** (e.g., `<username>.mysql.pythonanywhere-services.com`), **username**, **password**, and full **database name**.

### 3. Clone the repository and create a virtual environment

Open a **Bash** console from the **Consoles** tab and run:

```bash
git clone https://github.com/BhargavSriram5/trustledger.git
cd trustledger
mkvirtualenv --python=/usr/bin/python3.12 trustledger-env
pip install -r requirements.txt
```

> If `python3.12` is unavailable in your account image, run `ls /usr/bin/python3.*` and pick the newest installed version (3.10–3.13).

### 4. Import the database schema

From the same Bash console (inside `~/trustledger`), import the PythonAnywhere-compatible schema file into your database. Replace `<username>` with your actual PythonAnywhere username:

```bash
mysql -u <username> -h <username>.mysql.pythonanywhere-services.com -p '<username>$DonationTransparencyDB' < sql/pythonanywhere_schema.sql
```

Enter your MySQL password when prompted.

> **Why `sql/pythonanywhere_schema.sql`?** PythonAnywhere's free MySQL tier does not allow `CREATE DATABASE` or creating triggers/stored procedures on shared servers. `sql/pythonanywhere_schema.sql` omits those statements so all 8 tables, sample data, the `CampaignTransparency` view, and the index import cleanly. For local MySQL 8+ or paid plans that allow triggers and procedures, use `sql/project_sqlcode.sql`.

### 5. Set the admin password

The sample admin account (`admin@example.com`) starts with a placeholder password hash. Set a real password (at least 12 characters) against your PythonAnywhere database:

```bash
DB_HOST="<username>.mysql.pythonanywhere-services.com" \
DB_USER="<username>" \
DB_PASSWORD="<your-mysql-password>" \
DB_NAME="<username>$DonationTransparencyDB" \
python setup_admin_password.py
```

### 6. Configure the Web app

1. Go to the **Web** tab and click **Add a new web app**.
2. Choose **Manual configuration** → pick the same Python version you used for the virtualenv (e.g., **Python 3.12**).
3. Under **Code**:
   - **Source code**: `/home/<username>/trustledger`
   - **Working directory**: `/home/<username>/trustledger`
4. Under **Virtualenv**:
   - Enter `/home/<username>/.virtualenvs/trustledger-env`
5. Click the link next to **WSGI configuration file** (e.g., `/var/www/<username>_pythonanywhere_com_wsgi.py`), replace its contents with the following (updating all `<...>` placeholders), and click **Save**:

```python
import os
import sys

project_home = '/home/<username>/trustledger'
if project_home not in sys.path:
    sys.path.insert(0, project_home)

os.environ['DB_HOST'] = '<username>.mysql.pythonanywhere-services.com'
os.environ['DB_PORT'] = '3306'
os.environ['DB_USER'] = '<username>'
os.environ['DB_PASSWORD'] = '<your-mysql-password>'
os.environ['DB_NAME'] = '<username>$DonationTransparencyDB'
os.environ['FLASK_SECRET_KEY'] = '<generate-a-long-random-hex-string>'

from app import app as application
```

To generate a strong `FLASK_SECRET_KEY`, run this in your Bash console:

```bash
python -c "import secrets; print(secrets.token_hex(32))"
```

### 7. Reload and verify

1. Back on the **Web** tab, click the green **Reload** button.
2. Open:
   - `https://<username>.pythonanywhere.com/test-db` — should display `Database connected successfully: <username>$DonationTransparencyDB`
   - `https://<username>.pythonanywhere.com/` — active campaigns home page
   - `https://<username>.pythonanywhere.com/transparency` — money transparency
   - `https://<username>.pythonanywhere.com/resource-transparency` — material transparency
   - `https://<username>.pythonanywhere.com/admin/login` — log in with `admin@example.com` and the password from step 5

### Updating your live app later

Whenever you push new commits to GitHub, open a PythonAnywhere Bash console and run:

```bash
cd ~/trustledger
git pull origin main
workon trustledger-env
pip install -r requirements.txt
```

Then click **Reload** on the **Web** tab.

---

## Option C: Run Locally

### Requirements

- Python 3.9 or newer
- MySQL Server 8.0 or newer
- MySQL command-line client (`mysql`)

### 1. Set up the local database

Start MySQL Server and run the full SQL script from the project folder:

```bash
mysql -u root -p < sql/project_sqlcode.sql
```

This creates the `DonationTransparencyDB` database, all 8 tables, sample data, the `CampaignTransparency` view, the `trg_donation_status_audit` trigger, the `VerifyDonation` stored procedure, and the `idx_donations_campaign_status` index.

> Run the file with the `mysql` CLI client because it uses `DELIMITER` commands that some GUI tools do not support.

### 2. Install Python dependencies

**Windows (PowerShell):**

```powershell
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
```

**macOS / Linux:**

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

### 3. Configure environment variables (optional)

If your local MySQL login differs from `root` / `root`, set the environment variables before running the scripts:

**Windows (PowerShell):**

```powershell
$env:DB_HOST="localhost"
$env:DB_USER="root"
$env:DB_PASSWORD="your-password"
$env:DB_NAME="DonationTransparencyDB"
$env:FLASK_SECRET_KEY="your-local-secret-key"
```

**macOS / Linux:**

```bash
export DB_HOST="localhost"
export DB_USER="root"
export DB_PASSWORD="your-password"
export DB_NAME="DonationTransparencyDB"
export FLASK_SECRET_KEY="your-local-secret-key"
```

### 4. Set the admin password

```bash
python setup_admin_password.py
```

The password must be at least 12 characters long.

### 5. Run the Flask server

```bash
python app.py
```

For local debug mode, set `FLASK_DEBUG=1` before running `python app.py`.

Open <http://127.0.0.1:5000> in your browser.

---

## Project Structure

```text
app.py                              Flask routes, validation, and MySQL queries
setup_admin_password.py             CLI script to set the admin password hash
requirements.txt                    Python dependencies (Flask, MySQL connector, Werkzeug, Gunicorn)
sql/project_sqlcode.sql             Full MySQL script (database, trigger, stored procedure, demo queries)
sql/pythonanywhere_schema.sql       Cloud/free-tier MySQL schema (tables, sample data, view, index)
templates/                          Jinja2 HTML templates
TrustLedger_DBMS_Presentation.pdf   Project presentation
```

## Troubleshooting

- **"Database connection failed" / `/test-db` returns 500**: Confirm the MySQL server is running and check `DB_HOST`, `DB_PORT`, `DB_USER`, `DB_PASSWORD`, and `DB_NAME`. On PythonAnywhere, remember the database name includes your username prefix (`<username>$DonationTransparencyDB`) and always click **Reload** on the **Web** tab after editing the WSGI file.
- **Table or view not found on Linux (`CampaignTransparency`)**: Linux MySQL table/view names are case-sensitive (`lower_case_table_names=0`). Keep queries matching the exact PascalCase names defined in the SQL schema (`CampaignTransparency`, `Donations`, `Users`, etc.).
- **Admin login fails**: Run `setup_admin_password.py` with the same `DB_*` environment variables as the web app. The seeded admin account (`admin@example.com`) uses a placeholder hash until updated.
- **`ERROR 1044` / `CREATE DATABASE` or `TRIGGER` denied on PythonAnywhere**: Free PythonAnywhere MySQL accounts cannot run `CREATE DATABASE`, `CREATE TRIGGER`, or `CREATE PROCEDURE`. Import `sql/pythonanywhere_schema.sql` into the database you created from the **Databases** tab.
- **Sessions log out after every restart**: Set a fixed `FLASK_SECRET_KEY` environment variable (in WSGI on PythonAnywhere or your shell locally).
- **Web app error on PythonAnywhere**: Check the **Error log** link under **Log files** on the **Web** tab.
- **Note on Render / static hosts**: TrustLedger is a server-rendered Python Flask + MySQL app, so it cannot be deployed as a static site (e.g., with `npm install && npm run build`). If you prefer a container/PaaS host instead of PythonAnywhere, use a Python web service (`gunicorn app:app`) paired with an external managed MySQL database.
