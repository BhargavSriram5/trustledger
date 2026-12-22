# TrustLedger

**Live app:** https://trustledger-omega.vercel.app

TrustLedger is a **Flask + MySQL** donation transparency web application. It tracks money and material donations, manages campaign budgets, approves expenses, registers beneficiaries, allocates donated resources, and publishes live transparency views so donors and the public can check how funds and supplies are used.

## Live Links

| Page | Link |
| --- | --- |
| Home and active campaigns | https://trustledger-omega.vercel.app/ |
| Money transparency | https://trustledger-omega.vercel.app/transparency |
| Material transparency | https://trustledger-omega.vercel.app/resource-transparency |
| Admin login | https://trustledger-omega.vercel.app/admin/login |
| Database check | https://trustledger-omega.vercel.app/test-db |

The live app runs on **Vercel** (Flask preset) with a **TiDB Cloud Serverless** database (MySQL-compatible, TLS required).

## Features

- **Public portal**: Browse active campaigns, submit money or material donations, and view live money and material transparency dashboards.
- **Admin dashboard**: Session-based admin login with no-cache headers for `/admin/*` routes.
- **Campaign, donation and expense management**: Create and manage campaigns, verify or reject donations, approve or reject expenses, and review history logs.
- **Beneficiaries and resource allocations**: Register and approve beneficiaries and allocate verified material inventory with quantity checks.
- **Audit logs and CSV reports**: View audit records and export transparency reports as CSV files.
- **Database integrity**: Normalized MySQL schema with foreign keys, `CHECK` constraints, the `CampaignTransparency` view, and an index on `Donations(campaign_id, status)`. The full local script also includes a trigger (`trg_donation_status_audit`) and a stored procedure (`VerifyDonation`).

## Tech Stack

| Layer | Tool |
| --- | --- |
| Backend | Python, Flask 3, Gunicorn |
| Database driver | `mysql-connector-python` |
| Database | MySQL 8 (local) / TiDB Cloud Serverless (live) |
| Frontend | Jinja2 templates, HTML, CSS |
| Hosting | Vercel (Flask preset, `app.py` entry point) |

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

## Environment Variables

`app.py` reads configuration from environment variables and falls back to local defaults if they are not set:

| Variable | Default | Description |
| --- | --- | --- |
| `DB_HOST` | `localhost` | MySQL server hostname |
| `DB_PORT` | `3306` | MySQL server port |
| `DB_USER` | `root` | MySQL username |
| `DB_PASSWORD` | `root` | MySQL password |
| `DB_NAME` | `DonationTransparencyDB` | MySQL database name |
| `DB_SSL` | *(empty)* | Set to `1` to require TLS/SSL (needed for cloud MySQL like TiDB Cloud or Aiven) |
| `DB_SSL_CA` | *(empty)* | Optional path to a MySQL CA certificate file (defaults to `/etc/ssl/certs/ca-certificates.crt` on Linux when `DB_SSL=1`) |
| `DB_SSL_CA_PEM` | *(empty)* | Optional raw CA certificate PEM text (useful on Vercel when you cannot upload a `.pem` file) |
| `FLASK_SECRET_KEY` | Random key per restart | Secret key for Flask sessions (set a strong fixed value in production) |
| `FLASK_DEBUG` | `0` | Set to `1` only for local development debugging |
| `PORT` | `5000` | Port used when running `python app.py` directly |

> **Never commit real passwords or secret keys to Git.** Set them in your shell locally or in Vercel project settings.

## Run Locally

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

## Deploy on Vercel + TiDB Cloud (live setup)

Vercel detects Flask from `app.py` and `requirements.txt`, so no `vercel.json` or `api/` folder is needed. Vercel does not offer MySQL, so the app uses **TiDB Cloud Serverless**, a free MySQL-compatible cloud database.

1. Create a free TiDB Cloud Serverless cluster and a database.
2. Import `sql/pythonanywhere_schema.sql` into that database.
3. Import `BhargavSriram5/trustledger` at <https://vercel.com/new> and keep the framework preset as **Flask**.
4. Add these **Environment Variables** in Vercel project settings (Production and Preview):

   | Variable | Example |
   | --- | --- |
   | `DB_HOST` | `<cluster>.prod.aws.tidbcloud.com` |
   | `DB_PORT` | `4000` |
   | `DB_USER` | `<user>.root` |
   | `DB_PASSWORD` | `<password>` |
   | `DB_NAME` | `trustledger` |
   | `DB_SSL` | `1` |
   | `FLASK_SECRET_KEY` | Long random hex string |

   Generate a key with `python -c "import secrets; print(secrets.token_hex(32))"`.

5. Deploy, or push a new commit to `main` to rebuild.
6. Set the admin password against the cloud database:

```bash
DB_HOST="<host>" DB_PORT="4000" DB_USER="<user>" DB_PASSWORD="<password>" \
DB_NAME="trustledger" DB_SSL="1" DB_SSL_CA_PEM="$(cat isrgrootx1.pem)" \
python setup_admin_password.py
```

   A small `Allocations.unit` column is part of the live schema. `app.py` filters on it, so make sure the table has it (`unit VARCHAR(20) NULL`).

7. Check the live site:

   - https://trustledger-omega.vercel.app/test-db shows `Database connected successfully: trustledger`
   - https://trustledger-omega.vercel.app/ loads active campaigns
   - https://trustledger-omega.vercel.app/admin/login opens the admin login

## Admin Login

- URL: https://trustledger-omega.vercel.app/admin/login
- Email: `admin@example.com`
- Password: **not stored in this repository.** Run `setup_admin_password.py` with the database settings to set or change it.

## Troubleshooting

- **"Database connection failed" / `/test-db` returns 500**: Check `DB_HOST`, `DB_PORT`, `DB_USER`, `DB_PASSWORD`, and `DB_NAME`. For cloud MySQL, also set `DB_SSL=1`. On Vercel, run a new deployment after changing environment variables.
- **Table or view not found on Linux (`CampaignTransparency`)**: Linux MySQL table/view names are case-sensitive (`lower_case_table_names=0`). Use the exact PascalCase names from the SQL schema (`CampaignTransparency`, `Donations`, `Users`, etc.).
- **Unknown column `a.unit`**: Add the missing column with `ALTER TABLE Allocations ADD COLUMN unit VARCHAR(20) NULL AFTER quantity;`.
- **Admin login fails**: Run `setup_admin_password.py` with the same `DB_*` environment variables as the web app. The seeded admin account (`admin@example.com`) uses a placeholder hash until updated.
- **Sessions log out after every restart**: Set a fixed `FLASK_SECRET_KEY`.
- **404 on `/` after deploy**: Use the production URL https://trustledger-omega.vercel.app. Per-deployment preview URLs are protected and return 404 for other users.
- **`ERROR 1044` / `CREATE DATABASE` or `TRIGGER` denied**: Use `sql/pythonanywhere_schema.sql` on free cloud MySQL tiers. Use `sql/project_sqlcode.sql` only on local MySQL or paid plans that allow triggers and procedures.
- **Admin password reset**: This project does not store real credentials. Set them only in Vercel environment variables or your local shell.
- **Note on static hosts**: TrustLedger is a server-rendered Flask + MySQL app, so it cannot run on a static host. Use Vercel with the Flask preset (or a Python host such as PythonAnywhere with `gunicorn app:app`) plus a MySQL-compatible database.
