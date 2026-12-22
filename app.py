
from flask import Flask, render_template, request, session, redirect, url_for
import mysql.connector
import os
import secrets
import tempfile
from decimal import Decimal, InvalidOperation
from datetime import date
from werkzeug.security import check_password_hash


BASE_DIR = os.path.dirname(os.path.abspath(__file__))

app = Flask(
    __name__,
    template_folder=os.path.join(BASE_DIR, "templates")
)
app.secret_key = os.environ.get("FLASK_SECRET_KEY") or secrets.token_hex(32)


# =====================================================
# PREVENT ADMIN PAGES FROM BEING CACHED AFTER LOGOUT
# =====================================================

@app.after_request
def prevent_admin_cache(response):
    if request.path.startswith("/admin/"):
        response.headers["Cache-Control"] = (
            "no-store, no-cache, must-revalidate, max-age=0"
        )
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
    return response


# =====================================================
# DATABASE CONNECTION
# =====================================================

def get_db_connection():
    config = {
        "host": os.environ.get("DB_HOST", "localhost"),
        "port": int(os.environ.get("DB_PORT") or 3306),
        "user": os.environ.get("DB_USER", "root"),
        "password": os.environ.get("DB_PASSWORD", "root"),
        "database": os.environ.get("DB_NAME", "DonationTransparencyDB"),
    }

    ssl_ca = os.environ.get("DB_SSL_CA", "").strip()
    ssl_ca_pem = os.environ.get("DB_SSL_CA_PEM", "").strip()
    ssl_enabled = os.environ.get("DB_SSL", "").strip().lower() in (
        "1", "true", "yes", "required"
    )

    if ssl_ca_pem and not ssl_ca:
        ca_path = os.path.join(
            tempfile.gettempdir(), "trustledger_mysql_ca.pem"
        )
        if not os.path.exists(ca_path):
            with open(ca_path, "w", encoding="utf-8") as ca_file:
                ca_file.write(ssl_ca_pem.replace("\\n", "\n"))
        ssl_ca = ca_path

    if ssl_ca or ssl_enabled:
        config["use_pure"] = True
        config["ssl_verify_cert"] = True
        config["ssl_verify_identity"] = True
        if ssl_ca:
            config["ssl_ca"] = ssl_ca
        elif os.path.exists("/etc/ssl/certs/ca-certificates.crt"):
            config["ssl_ca"] = "/etc/ssl/certs/ca-certificates.crt"

    return mysql.connector.connect(**config)


# =====================================================
# HOME PAGE
# =====================================================

@app.route("/")
def home():
    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)

    try:
        cursor.execute("""
            SELECT campaign_id, campaign_name,
                   description, target_amount, status
            FROM Campaigns
            WHERE status = 'ACTIVE'
            ORDER BY campaign_id
        """)

        campaigns = cursor.fetchall()

        return render_template(
            "index.html",
            campaigns=campaigns
        )

    finally:
        cursor.close()
        connection.close()


# =====================================================
# DONATION FORM
# =====================================================

@app.route("/donate/<int:campaign_id>")
def donate(campaign_id):
    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)

    try:
        cursor.execute("""
            SELECT campaign_id, campaign_name
            FROM Campaigns
            WHERE campaign_id = %s
              AND status = 'ACTIVE'
        """, (campaign_id,))

        campaign = cursor.fetchone()

        if campaign is None:
            return "Campaign not found or inactive.", 404

        return render_template(
            "donate.html",
            campaign=campaign
        )

    finally:
        cursor.close()
        connection.close()


# =====================================================
# DATABASE CONNECTION TEST
# =====================================================

@app.route("/test-db")
def test_db():
    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor()

        cursor.execute("SELECT DATABASE()")
        database_name = cursor.fetchone()[0]

        return f"Database connected successfully: {database_name}"

    except mysql.connector.Error as error:
        return f"Database connection failed: {error}", 500

    finally:
        if cursor is not None:
            cursor.close()
        if connection is not None and connection.is_connected():
            connection.close()


# =====================================================
# SUBMIT MONEY OR MATERIAL DONATION
# =====================================================

@app.route("/submit-donation", methods=["POST"])
def submit_donation():

    donor_name = request.form.get("donor_name", "").strip()
    email = request.form.get("email", "").strip().lower()
    donation_type = request.form.get("donation_type", "").upper()
    payment_method = request.form.get("payment_method", "")
    campaign_id_text = request.form.get("campaign_id", "")

    if not donor_name or len(donor_name) > 100:
        return "Please enter a valid donor name.", 400

    if not email or len(email) > 100 or "@" not in email:
        return "Please enter a valid email.", 400

    if donation_type not in ("MONEY", "MATERIAL"):
        return "Invalid donation type.", 400

    try:
        campaign_id = int(campaign_id_text)
        if campaign_id <= 0:
            raise ValueError()
    except ValueError:
        return "Invalid campaign ID.", 400

    amount = None
    item_name = None
    quantity = None
    unit = None
    notes = None

    if donation_type == "MONEY":
        try:
            amount = Decimal(request.form.get("amount", ""))
        except InvalidOperation:
            return "Invalid donation amount.", 400

        if (
            not amount.is_finite()
            or amount <= 0
            or amount > Decimal("9999999999.99")
            or amount.as_tuple().exponent < -2
        ):
            return "Please enter a valid donation amount.", 400

        if payment_method not in ("ONLINE", "OFFLINE"):
            return "Invalid payment method.", 400

    else:
        payment_method = None

        item_name = request.form.get("item_name", "").strip()
        quantity_text = request.form.get("quantity", "")
        unit = request.form.get("unit", "").strip()
        notes = request.form.get("notes", "").strip()

        if not item_name or len(item_name) > 100:
            return "Please enter a valid item name.", 400

        try:
            quantity = int(quantity_text)
        except ValueError:
            return "Invalid material quantity.", 400

        if quantity <= 0 or quantity > 2147483647:
            return "Material quantity must be positive.", 400

        if unit not in ("Pieces", "Kg", "Litres", "Packets", "Boxes"):
            return "Please select a valid unit.", 400

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        connection.start_transaction()
        cursor = connection.cursor()

        cursor.execute("""
            SELECT campaign_id, campaign_name
            FROM Campaigns
            WHERE campaign_id = %s
              AND status = 'ACTIVE'
        """, (campaign_id,))

        campaign = cursor.fetchone()

        if campaign is None:
            connection.rollback()
            return "Campaign not found or inactive.", 404

        cursor.execute("""
            SELECT user_id
            FROM Users
            WHERE email = %s
        """, (email,))

        user = cursor.fetchone()

        if user:
            user_id = user[0]
        else:
            cursor.execute("""
                INSERT INTO Users
                    (full_name, email, password_hash, role)
                VALUES (%s, %s, %s, 'DONOR')
            """, (
                donor_name,
                email,
                "FORM_DEMO_NO_LOGIN"
            ))

            user_id = cursor.lastrowid

        cursor.execute("""
            INSERT INTO Donations
                (user_id, campaign_id, amount,
                 donation_type, payment_method, status)
            VALUES (%s, %s, %s, %s, %s, 'PENDING')
        """, (
            user_id,
            campaign_id,
            amount,
            donation_type,
            payment_method
        ))

        donation_id = cursor.lastrowid

        if donation_type == "MATERIAL":
            cursor.execute("""
                INSERT INTO MaterialDonations
                    (donation_id, item_name, quantity,
                     unit, notes)
                VALUES (%s, %s, %s, %s, %s)
            """, (
                donation_id,
                item_name,
                quantity,
                unit,
                notes or None
            ))

        connection.commit()

        return render_template(
            "success.html",
            donation_id=donation_id,
            campaign_name=campaign[1],
            donation_type=donation_type,
            status="PENDING",
            amount=amount,
            payment_method=payment_method,
            item_name=item_name,
            quantity=quantity,
            unit=unit
        )

    except mysql.connector.Error:
        if connection is not None:
            connection.rollback()

        app.logger.exception("Donation submission failed")

        return (
            "Could not save the donation. "
            "Please check the Flask terminal."
        ), 500

    finally:
        if cursor is not None:
            cursor.close()

        if connection is not None and connection.is_connected():
            connection.close()


# =====================================================
# FINANCIAL TRANSPARENCY DASHBOARD
# =====================================================


@app.route("/transparency")
def transparency():
    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        # ==========================================
        # 1. FETCH ACTIVE CAMPAIGNS AND FINANCIALS
        # ==========================================

        cursor.execute("""
            SELECT
                c.campaign_id,
                c.campaign_name,

                COALESCE(
                    (
                        SELECT SUM(d.amount)
                        FROM Donations d
                        WHERE d.campaign_id = c.campaign_id
                          AND d.donation_type = 'MONEY'
                          AND d.status = 'VERIFIED'
                    ), 0
                ) AS total_donations,

                COALESCE(
                    (
                        SELECT SUM(e.amount)
                        FROM Expenses e
                        WHERE e.campaign_id = c.campaign_id
                          AND e.status = 'APPROVED'
                    ), 0
                ) AS total_expenses

            FROM Campaigns c
            WHERE c.status = 'ACTIVE'
            ORDER BY c.campaign_id
        """)

        campaigns = cursor.fetchall()

        # ==========================================
        # 2. FETCH APPROVED EXPENSE DETAILS
        # ==========================================

        cursor.execute("""
            SELECT
                e.expense_id,
                e.campaign_id,
                e.expense_title,
                e.description,
                e.amount,
                e.expense_date

            FROM Expenses e

            INNER JOIN Campaigns c
                ON e.campaign_id = c.campaign_id

            WHERE e.status = 'APPROVED'
              AND c.status = 'ACTIVE'

            ORDER BY
                e.campaign_id,
                e.expense_date DESC,
                e.expense_id DESC
        """)

        approved_expenses = cursor.fetchall()

        # ==========================================
        # 3. GROUP EXPENSES BY CAMPAIGN
        # ==========================================

        expenses_by_campaign = {}

        for expense in approved_expenses:

            campaign_id = expense["campaign_id"]

            if campaign_id not in expenses_by_campaign:
                expenses_by_campaign[campaign_id] = []

            expenses_by_campaign[campaign_id].append(
                expense
            )

        # ==========================================
        # 4. DISPLAY PUBLIC TRANSPARENCY PAGE
        # ==========================================

        return render_template(
            "transparency.html",
            campaigns=campaigns,
            expenses_by_campaign=expenses_by_campaign
        )

    except mysql.connector.Error:
        app.logger.exception(
            "Transparency dashboard query failed"
        )
        return "Unable to load transparency data.", 500

    finally:
        if cursor is not None:
            cursor.close()

        if connection is not None and connection.is_connected():
            connection.close()

# =====================================================
# ADMIN LOGIN
# =====================================================

@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    if request.method == "GET":
        return render_template("admin_login.html")

    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        cursor.execute("""
            SELECT user_id, full_name, password_hash
            FROM Users
            WHERE email = %s AND role = 'ADMIN'
        """, (email,))

        admin = cursor.fetchone()

        if admin and check_password_hash(
            admin["password_hash"], password
        ):
            session.clear()
            session["admin_id"] = admin["user_id"]

            
            return redirect(url_for("admin_dashboard"))


        return render_template(
            "admin_login.html",
            error="Invalid email or password."
        ), 401

    except Exception:
        app.logger.exception("Admin login failed")
        return "Unable to process login.", 500

    finally:
        if cursor is not None:
            cursor.close()

        if connection is not None and connection.is_connected():
            connection.close()


# =====================================================
# ADMIN PENDING DONATIONS
# =====================================================

@app.route("/admin/donations")
def admin_donations():
    if "admin_id" not in session:
        return redirect(url_for("admin_login"))

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        cursor.execute("""
            SELECT
                d.donation_id,
                u.full_name AS donor_name,
                u.email,
                c.campaign_name,
                d.amount,
                d.donation_type,
                d.payment_method,
                d.donation_date,
                d.status,
                m.item_name,
                m.quantity,
                m.unit
            FROM Donations d
            JOIN Users u
                ON d.user_id = u.user_id
            JOIN Campaigns c
                ON d.campaign_id = c.campaign_id
            LEFT JOIN MaterialDonations m
                ON d.donation_id = m.donation_id
            WHERE d.status = 'PENDING'
            ORDER BY d.donation_date DESC,
                     d.donation_id DESC
        """)

        donations = cursor.fetchall()

        return render_template(
            "admin_donations.html",
            donations=donations
        )

    except mysql.connector.Error:
        app.logger.exception("Unable to load pending donations")
        return "Unable to load pending donations.", 500

    finally:
        if cursor is not None:
            cursor.close()

        if connection is not None and connection.is_connected():
            connection.close()


# =====================================================
# VERIFY OR REJECT DONATION
# =====================================================

@app.route("/admin/review-donation", methods=["POST"])
def review_donation():
    if "admin_id" not in session:
        return redirect(url_for("admin_login"))

    donation_id = request.form.get("donation_id", "")
    action = request.form.get("action", "").upper()

    if not donation_id.isdigit() or action not in ("VERIFY", "REJECT"):
        return "Invalid donation ID or action.", 400

    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)

    try:
        connection.start_transaction()

        cursor.execute("""
            SELECT donation_id, user_id
            FROM Donations
            WHERE donation_id = %s
              AND status = 'PENDING'
            FOR UPDATE
        """, (int(donation_id),))

        donation = cursor.fetchone()

        if donation is None:
            connection.rollback()
            return "Donation not found or already reviewed.", 400

        new_status = (
            "VERIFIED" if action == "VERIFY"
            else "REJECTED"
        )

        cursor.execute("""
            UPDATE Donations
            SET status = %s
            WHERE donation_id = %s
              AND status = 'PENDING'
        """, (new_status, int(donation_id)))

        # Existing MySQL trigger records status changes.
        connection.commit()

        return render_template(
            "admin_review_success.html",
            donation_id=int(donation_id),
            status=new_status
        )

    except Exception:
        connection.rollback()
        app.logger.exception("Failed to review donation")

        return (
            "Could not review donation. "
            "Check the Flask terminal."
        ), 500

    finally:
        cursor.close()
        connection.close()


# =====================================================
# ADMIN LOGOUT
# =====================================================

@app.route("/admin/logout", methods=["POST"])
def admin_logout():
    session.clear()
    return redirect(url_for("home"), code=303)


# =====================================================
# ADMIN EXPENSE MANAGEMENT
# =====================================================

@app.route("/admin/expenses")
def admin_expenses():
    if "admin_id" not in session:
        return redirect(url_for("admin_login"))

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        cursor.execute("""
            SELECT campaign_id, campaign_name
            FROM Campaigns
            WHERE status = 'ACTIVE'
            ORDER BY campaign_id
        """)

        campaigns = cursor.fetchall()

        cursor.execute("""
            SELECT
                e.expense_id,
                c.campaign_name,
                e.expense_title,
                e.amount,
                e.expense_date
            FROM Expenses e
            JOIN Campaigns c
                ON e.campaign_id = c.campaign_id
            WHERE e.status = 'PENDING'
            ORDER BY e.expense_date DESC
        """)

        expenses = cursor.fetchall()

        return render_template(
            "admin_expenses.html",
            campaigns=campaigns,
            expenses=expenses
        )

    except mysql.connector.Error:
        app.logger.exception("Unable to load expenses")
        return "Unable to load expenses.", 500

    finally:
        if cursor is not None:
            cursor.close()

        if connection is not None and connection.is_connected():
            connection.close()


# =====================================================
# ADD EXPENSE
# =====================================================

@app.route("/admin/add-expense", methods=["POST"])
def add_expense():
    if "admin_id" not in session:
        return redirect(url_for("admin_login"))

    campaign_id = request.form.get("campaign_id", "")
    expense_title = request.form.get("expense_title", "").strip()
    description = request.form.get("description", "").strip()
    amount_text = request.form.get("amount", "")
    expense_date = request.form.get("expense_date", "")

    try:
        campaign_id = int(campaign_id)
        amount = Decimal(amount_text)
        parsed_date = date.fromisoformat(expense_date)

    except (ValueError, InvalidOperation):
        return "Invalid campaign, amount, or expense date.", 400

    if (
        not expense_title
        or len(expense_title) > 150
        or not amount.is_finite()
        or amount <= 0
        or amount > Decimal("9999999999.99")
        or amount.as_tuple().exponent < -2
    ):
        return "Please enter a valid expense title and amount.", 400

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor()

        cursor.execute("""
            INSERT INTO Expenses
                (campaign_id, expense_title, description,
                 amount, expense_date, recorded_by, status)
            SELECT
                campaign_id, %s, %s, %s, %s, %s, 'PENDING'
            FROM Campaigns
            WHERE campaign_id = %s
              AND status = 'ACTIVE'
        """, (
            expense_title,
            description,
            amount,
            parsed_date,
            session["admin_id"],
            campaign_id
        ))

        if cursor.rowcount != 1:
            connection.rollback()
            return "Active campaign not found.", 400

        connection.commit()

        return redirect(url_for("admin_expenses"))

    except mysql.connector.Error:
        if connection is not None:
            connection.rollback()

        app.logger.exception("Failed to record expense")
        return "Unable to record expense.", 500

    finally:
        if cursor is not None:
            cursor.close()

        if connection is not None and connection.is_connected():
            connection.close()


# =====================================================
# APPROVE OR REJECT EXPENSE
# =====================================================

@app.route("/admin/review-expense", methods=["POST"])
def review_expense():
    if "admin_id" not in session:
        return redirect(url_for("admin_login"))

    expense_id = request.form.get("expense_id", "")
    action = request.form.get("action", "").upper()

    if (
        not expense_id.isdigit()
        or action not in ("APPROVE", "REJECT")
    ):
        return "Invalid expense ID or action.", 400

    new_status = (
        "APPROVED" if action == "APPROVE"
        else "REJECTED"
    )

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        connection.start_transaction()
        cursor = connection.cursor(dictionary=True)

        cursor.execute("""
            SELECT campaign_id
            FROM Expenses
            WHERE expense_id = %s
        """, (int(expense_id),))

        expense_info = cursor.fetchone()

        if expense_info is None:
            connection.rollback()
            return "Expense not found.", 404

        campaign_id = expense_info["campaign_id"]

        cursor.execute("""
            SELECT campaign_id
            FROM Campaigns
            WHERE campaign_id = %s
            FOR UPDATE
        """, (campaign_id,))

        campaign = cursor.fetchone()

        if campaign is None:
            connection.rollback()
            return "Campaign not found.", 404

        cursor.execute("""
            SELECT expense_id, campaign_id, amount
            FROM Expenses
            WHERE expense_id = %s
              AND status = 'PENDING'
            FOR UPDATE
        """, (int(expense_id),))

        expense = cursor.fetchone()

        if expense is None:
            connection.rollback()
            return "Expense already reviewed or not found.", 400

        expense_amount = expense["amount"]

        if action == "APPROVE":
            cursor.execute("""
                SELECT COALESCE(SUM(amount), 0) AS total
                FROM Donations
                WHERE campaign_id = %s
                  AND donation_type = 'MONEY'
                  AND status = 'VERIFIED'
            """, (campaign_id,))

            total_donations = cursor.fetchone()["total"]

            cursor.execute("""
                SELECT COALESCE(SUM(amount), 0) AS total
                FROM Expenses
                WHERE campaign_id = %s
                  AND status = 'APPROVED'
            """, (campaign_id,))

            total_expenses = cursor.fetchone()["total"]

            remaining_funds = total_donations - total_expenses

            if expense_amount > remaining_funds:
                connection.rollback()

                return render_template(
                    "expense_review_result.html",
                    expense_id=int(expense_id),
                    expense_amount=expense_amount,
                    available_funds=remaining_funds,
                    status="INSUFFICIENT_FUNDS"
                ), 400

        cursor.execute("""
            UPDATE Expenses
            SET status = %s
            WHERE expense_id = %s
              AND status = 'PENDING'
        """, (new_status, int(expense_id)))

        if cursor.rowcount != 1:
            connection.rollback()
            return "Expense could not be updated.", 400

        connection.commit()

        return render_template(
            "expense_review_result.html",
            expense_id=int(expense_id),
            expense_amount=expense_amount,
            status=new_status
        )

    except mysql.connector.Error:
        if connection is not None:
            connection.rollback()

        app.logger.exception("Failed to review expense")
        return "Unable to review expense.", 500

    finally:
        if cursor is not None:
            cursor.close()

        if connection is not None and connection.is_connected():
            connection.close()


# =====================================================
# ADMIN BENEFICIARIES
# =====================================================

@app.route("/admin/beneficiaries")
def admin_beneficiaries():
    if "admin_id" not in session:
        return redirect(url_for("admin_login"))

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        cursor.execute("""
            SELECT
                beneficiary_id,
                full_name,
                assistance_type,
                registered_date,
                status
            FROM Beneficiaries
            WHERE status = 'REGISTERED'
            ORDER BY registered_date DESC, beneficiary_id DESC
        """)

        beneficiaries = cursor.fetchall()

        return render_template(
            "admin_beneficiaries.html",
            beneficiaries=beneficiaries
        )

    except mysql.connector.Error:
        app.logger.exception("Unable to load beneficiaries")
        return "Unable to load beneficiaries.", 500

    finally:
        if cursor is not None:
            cursor.close()

        if connection is not None and connection.is_connected():
            connection.close()


# =====================================================
# REGISTER BENEFICIARY
# =====================================================

@app.route("/admin/add-beneficiary", methods=["POST"])
def add_beneficiary():
    if "admin_id" not in session:
        return redirect(url_for("admin_login"))

    full_name = request.form.get("full_name", "").strip()
    contact_number = request.form.get("contact_number", "").strip()
    address = request.form.get("address", "").strip()
    assistance_type = request.form.get("assistance_type", "").strip()
    registered_date = request.form.get("registered_date", "")

    if not full_name or len(full_name) > 100:
        return "Please enter a valid beneficiary name.", 400

    if len(contact_number) > 15 or len(address) > 255:
        return "Contact number or address is too long.", 400

    if len(assistance_type) > 100:
        return "Assistance type is too long.", 400

    try:
        parsed_date = date.fromisoformat(registered_date)
    except ValueError:
        return "Invalid registration date.", 400

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor()

        cursor.execute("""
            INSERT INTO Beneficiaries
                (full_name, contact_number, address,
                 assistance_type, registered_date, status)
            VALUES (%s, %s, %s, %s, %s, 'REGISTERED')
        """, (
            full_name,
            contact_number or None,
            address or None,
            assistance_type or None,
            parsed_date
        ))

        beneficiary_id = cursor.lastrowid

        connection.commit()

        return render_template(
            "beneficiary_registration_success.html",
            beneficiary_id=beneficiary_id,
            full_name=full_name,
            assistance_type=assistance_type,
            registered_date=parsed_date
        )

    except mysql.connector.Error:
        if connection is not None:
            connection.rollback()

        app.logger.exception("Failed to register beneficiary")
        return "Unable to register beneficiary.", 500

    finally:
        if cursor is not None:
            cursor.close()

        if connection is not None and connection.is_connected():
            connection.close()


# =====================================================
# APPROVE OR REJECT BENEFICIARY
# =====================================================

@app.route("/admin/review-beneficiary", methods=["POST"])
def review_beneficiary():
    if "admin_id" not in session:
        return redirect(url_for("admin_login"))

    beneficiary_id = request.form.get("beneficiary_id", "")
    action = request.form.get("action", "").upper()

    if (
        not beneficiary_id.isdigit()
        or action not in ("APPROVE", "REJECT")
    ):
        return "Invalid beneficiary ID or action.", 400

    new_status = (
        "APPROVED" if action == "APPROVE"
        else "REJECTED"
    )

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        connection.start_transaction()
        cursor = connection.cursor()

        cursor.execute("""
            UPDATE Beneficiaries
            SET status = %s
            WHERE beneficiary_id = %s
              AND status = 'REGISTERED'
        """, (
            new_status,
            int(beneficiary_id)
        ))

        if cursor.rowcount != 1:
            connection.rollback()
            return "Beneficiary not found or already reviewed.", 400

        connection.commit()

        return render_template(
            "beneficiary_review_result.html",
            beneficiary_id=int(beneficiary_id),
            status=new_status
        )

    except mysql.connector.Error:
        if connection is not None:
            connection.rollback()

        app.logger.exception("Failed to review beneficiary")
        return "Unable to review beneficiary.", 500

    finally:
        if cursor is not None:
            cursor.close()

        if connection is not None and connection.is_connected():
            connection.close()


# =====================================================
# RESOURCE ALLOCATION MANAGEMENT
# =====================================================

@app.route("/admin/allocations")
def admin_allocations():
    if "admin_id" not in session:
        return redirect(url_for("admin_login"))

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        cursor.execute("""
            SELECT campaign_id, campaign_name
            FROM Campaigns
            WHERE status = 'ACTIVE'
            ORDER BY campaign_id
        """)

        campaigns = cursor.fetchall()

        cursor.execute("""
            SELECT beneficiary_id, full_name
            FROM Beneficiaries
            WHERE status = 'APPROVED'
            ORDER BY full_name, beneficiary_id
        """)

        beneficiaries = cursor.fetchall()

        cursor.execute("""
            SELECT
                a.allocation_id,
                c.campaign_name,
                b.full_name,
                a.resource_name,
                a.quantity,
                a.unit,
                a.allocation_date
            FROM Allocations a
            JOIN Campaigns c
                ON a.campaign_id = c.campaign_id
            JOIN Beneficiaries b
                ON a.beneficiary_id = b.beneficiary_id
            WHERE a.status = 'PLANNED'
            ORDER BY a.allocation_date DESC,
                     a.allocation_id DESC
        """)

        allocations = cursor.fetchall()

        return render_template(
            "admin_allocations.html",
            campaigns=campaigns,
            beneficiaries=beneficiaries,
            allocations=allocations
        )

    except mysql.connector.Error:
        app.logger.exception("Unable to load allocations")
        return "Unable to load resource allocations.", 500

    finally:
        if cursor is not None:
            cursor.close()

        if connection is not None and connection.is_connected():
            connection.close()


# =====================================================
# CREATE RESOURCE ALLOCATION
# =====================================================

@app.route("/admin/add-allocation", methods=["POST"])
def add_allocation():
    if "admin_id" not in session:
        return redirect(url_for("admin_login"))

    campaign_id = request.form.get("campaign_id", "")
    beneficiary_id = request.form.get("beneficiary_id", "")
    resource_name = request.form.get("resource_name", "").strip()
    quantity_text = request.form.get("quantity", "")
    unit = request.form.get("unit", "").strip()
    allocation_date = request.form.get("allocation_date", "")

    try:
        campaign_id = int(campaign_id)
        beneficiary_id = int(beneficiary_id)
        quantity = int(quantity_text)
        parsed_date = date.fromisoformat(allocation_date)

    except (ValueError, TypeError):
        return "Invalid allocation details.", 400

    if (
        campaign_id <= 0
        or beneficiary_id <= 0
        or not resource_name
        or len(resource_name) > 100
        or quantity <= 0
        or quantity > 2147483647
    ):
        return "Please enter valid resource allocation details.", 400

    allowed_units = ("Pieces", "Kg", "Litres", "Packets", "Boxes")

    if unit not in allowed_units:
        return "Please select a valid measurement unit.", 400

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor()

        cursor.execute("""
            SELECT campaign_id
            FROM Campaigns
            WHERE campaign_id = %s
              AND status = 'ACTIVE'
        """, (campaign_id,))

        if cursor.fetchone() is None:
            return "Campaign not found or inactive.", 400

        cursor.execute("""
            SELECT beneficiary_id
            FROM Beneficiaries
            WHERE beneficiary_id = %s
              AND status = 'APPROVED'
        """, (beneficiary_id,))

        if cursor.fetchone() is None:
            return "Beneficiary is not approved.", 400

        cursor.execute("""
            INSERT INTO Allocations
                (campaign_id, beneficiary_id, resource_name,
                 quantity, unit, allocation_date, status)
            VALUES (%s, %s, %s, %s, %s, %s, 'PLANNED')
        """, (
            campaign_id,
            beneficiary_id,
            resource_name,
            quantity,
            unit,
            parsed_date
        ))

        connection.commit()

        return redirect(url_for("admin_allocations"))

    except mysql.connector.Error:
        if connection is not None:
            connection.rollback()

        app.logger.exception("Failed to create allocation")
        return "Unable to create allocation.", 500

    finally:
        if cursor is not None:
            cursor.close()

        if connection is not None and connection.is_connected():
            connection.close()


# =====================================================
# DISTRIBUTE OR CANCEL RESOURCE ALLOCATION
# =====================================================

@app.route("/admin/review-allocation", methods=["POST"])
def review_allocation():
    if "admin_id" not in session:
        return redirect(url_for("admin_login"))

    allocation_id = request.form.get("allocation_id", "")
    action = request.form.get("action", "").upper()

    if (
        not allocation_id.isdigit()
        or int(allocation_id) <= 0
        or action not in ("DISTRIBUTE", "CANCEL")
    ):
        return "Invalid allocation ID or action.", 400

    new_status = (
        "DISTRIBUTED" if action == "DISTRIBUTE"
        else "CANCELLED"
    )

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        connection.start_transaction()
        cursor = connection.cursor(dictionary=True)

        cursor.execute("""
            SELECT campaign_id
            FROM Allocations
            WHERE allocation_id = %s
        """, (int(allocation_id),))

        allocation_info = cursor.fetchone()

        if allocation_info is None:
            connection.rollback()
            return "Allocation not found.", 404

        campaign_id = allocation_info["campaign_id"]

        cursor.execute("""
            SELECT campaign_id
            FROM Campaigns
            WHERE campaign_id = %s
            FOR UPDATE
        """, (campaign_id,))

        if cursor.fetchone() is None:
            connection.rollback()
            return "Campaign not found.", 404

        cursor.execute("""
            SELECT
                a.allocation_id,
                a.campaign_id,
                a.resource_name,
                a.quantity,
                a.unit
            FROM Allocations a
            JOIN Beneficiaries b
                ON a.beneficiary_id = b.beneficiary_id
            WHERE a.allocation_id = %s
              AND a.campaign_id = %s
              AND a.status = 'PLANNED'
              AND b.status = 'APPROVED'
            FOR UPDATE
        """, (int(allocation_id), campaign_id))

        allocation = cursor.fetchone()

        if allocation is None:
            connection.rollback()
            return (
                "Allocation not found, already reviewed, "
                "or beneficiary not approved."
            ), 400

        if action == "DISTRIBUTE":
            resource_name = allocation["resource_name"]
            unit = allocation["unit"]
            requested_quantity = allocation["quantity"]

            if not unit:
                connection.rollback()
                return "Allocation measurement unit is missing.", 400

            cursor.execute("""
                SELECT COALESCE(SUM(m.quantity), 0) AS total
                FROM Donations d
                JOIN MaterialDonations m
                    ON d.donation_id = m.donation_id
                WHERE d.campaign_id = %s
                  AND d.status = 'VERIFIED'
                  AND LOWER(TRIM(m.item_name))
                      = LOWER(TRIM(%s))
                  AND LOWER(TRIM(m.unit))
                      = LOWER(TRIM(%s))
            """, (
                campaign_id,
                resource_name,
                unit
            ))

            total_received = cursor.fetchone()["total"]

            cursor.execute("""
                SELECT COALESCE(SUM(quantity), 0) AS total
                FROM Allocations
                WHERE campaign_id = %s
                  AND status = 'DISTRIBUTED'
                  AND LOWER(TRIM(resource_name))
                      = LOWER(TRIM(%s))
                  AND LOWER(TRIM(unit))
                      = LOWER(TRIM(%s))
            """, (
                campaign_id,
                resource_name,
                unit
            ))

            total_distributed = cursor.fetchone()["total"]

            available_quantity = total_received - total_distributed

            if requested_quantity > available_quantity:
                connection.rollback()

                return render_template(
                    "inventory_error.html",
                    resource_name=resource_name,
                    available_quantity=available_quantity,
                    requested_quantity=requested_quantity,
                    unit=unit
                ), 400

        cursor.execute("""
            UPDATE Allocations
            SET status = %s
            WHERE allocation_id = %s
              AND status = 'PLANNED'
        """, (new_status, int(allocation_id)))

        if cursor.rowcount != 1:
            connection.rollback()
            return "Allocation could not be updated.", 400

        connection.commit()

        return render_template(
            "allocation_success.html",
            allocation_id=int(allocation_id),
            status=new_status,
            resource_name=allocation["resource_name"],
            quantity=allocation["quantity"],
            unit=allocation["unit"]
        )

    except mysql.connector.Error:
        if connection is not None:
            connection.rollback()

        app.logger.exception("Failed to review allocation")
        return "Unable to review allocation.", 500

    finally:
        if cursor is not None:
            cursor.close()

        if connection is not None and connection.is_connected():
            connection.close()


# =====================================================
# PUBLIC RESOURCE INVENTORY TRANSPARENCY
# =====================================================



@app.route("/resource-transparency")
def resource_transparency():
    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        # ==========================================
        # 1. FETCH ACTIVE CAMPAIGNS
        # ==========================================

        cursor.execute("""
            SELECT
                campaign_id,
                campaign_name
            FROM Campaigns
            WHERE status = 'ACTIVE'
            ORDER BY campaign_id
        """)

        campaigns = cursor.fetchall()

        # ==========================================
        # 2. FETCH RESOURCE INVENTORY SUMMARY
        # ==========================================

        cursor.execute("""
            SELECT
                inventory.campaign_id,
                inventory.resource_name,
                inventory.unit,

                SUM(inventory.received)
                    AS total_received,

                SUM(inventory.distributed)
                    AS total_distributed,

                SUM(inventory.received)
                    - SUM(inventory.distributed)
                    AS remaining_quantity

            FROM (
                SELECT
                    d.campaign_id,
                    TRIM(m.item_name) AS resource_name,
                    TRIM(m.unit) AS unit,
                    m.quantity AS received,
                    0 AS distributed

                FROM Donations d

                JOIN MaterialDonations m
                    ON d.donation_id = m.donation_id

                WHERE d.status = 'VERIFIED'

                UNION ALL

                SELECT
                    a.campaign_id,
                    TRIM(a.resource_name) AS resource_name,
                    TRIM(a.unit) AS unit,
                    0 AS received,
                    a.quantity AS distributed

                FROM Allocations a

                WHERE a.status = 'DISTRIBUTED'
                  AND a.unit IS NOT NULL

            ) AS inventory

            GROUP BY
                inventory.campaign_id,
                inventory.resource_name,
                inventory.unit

            ORDER BY
                inventory.campaign_id,
                inventory.resource_name,
                inventory.unit
        """)

        resources = cursor.fetchall()

        # ==========================================
        # 3. ATTACH INVENTORY TO CAMPAIGNS
        # ==========================================

        for campaign in campaigns:

            campaign["resources"] = [
                resource
                for resource in resources
                if resource["campaign_id"]
                == campaign["campaign_id"]
            ]

        # ==========================================
        # 4. FETCH DISTRIBUTION HISTORY
        # ==========================================

        cursor.execute("""
            SELECT
                a.allocation_id,
                a.campaign_id,
                TRIM(a.resource_name) AS resource_name,
                TRIM(a.unit) AS unit,
                a.quantity,
                a.allocation_date

            FROM Allocations a

            INNER JOIN Campaigns c
                ON a.campaign_id = c.campaign_id

            WHERE a.status = 'DISTRIBUTED'
              AND a.unit IS NOT NULL
              AND c.status = 'ACTIVE'

            ORDER BY
                a.campaign_id,
                a.allocation_date DESC,
                a.allocation_id DESC
        """)

        distributions = cursor.fetchall()

        # ==========================================
        # 5. NORMALIZE RESOURCE NAMES AND UNITS
        # ==========================================
        # Example:
        #
        # "Blankets" and "blankets" match
        # "pieces" and "Pieces" match
        #
        # The database records are NOT modified.

        def normalize_text(value):
            return str(value or "").strip().casefold()

        # Map normalized keys to the exact keys
        # used by the existing HTML resource cards.

        resource_key_lookup = {}

        for resource in resources:

            normalized_key = (
                resource["campaign_id"],
                normalize_text(resource["resource_name"]),
                normalize_text(resource["unit"])
            )

            display_key = (
                resource["campaign_id"],
                resource["resource_name"],
                resource["unit"]
            )

            resource_key_lookup[normalized_key] = display_key

        # ==========================================
        # 6. GROUP DISTRIBUTION RECORDS
        # ==========================================

        distribution_by_resource = {}

        for allocation in distributions:

            normalized_key = (
                allocation["campaign_id"],
                normalize_text(allocation["resource_name"]),
                normalize_text(allocation["unit"])
            )

            # Match the allocation with the resource
            # name/unit displayed by the inventory query.

            display_key = resource_key_lookup.get(
                normalized_key
            )

            if display_key is None:
                app.logger.warning(
                    "No matching inventory resource for "
                    "allocation_id=%s",
                    allocation["allocation_id"]
                )
                continue

            if display_key not in distribution_by_resource:
                distribution_by_resource[display_key] = []

            distribution_by_resource[display_key].append(
                allocation
            )

        # ==========================================
        # 7. DISPLAY RESOURCE TRANSPARENCY
        # ==========================================

        return render_template(
            "resource_transparency.html",
            campaigns=campaigns,
            distribution_by_resource=distribution_by_resource
        )

    except mysql.connector.Error:

        app.logger.exception(
            "Unable to load resource transparency"
        )

        return "Unable to load resource transparency.", 500

    finally:

        if cursor is not None:
            cursor.close()

        if connection is not None and connection.is_connected():
            connection.close()


# =====================================================
# ADMIN DASHBOARD - CORRECTED MYSQL COLUMN NAMES
# =====================================================

@app.route("/admin/dashboard")
def admin_dashboard():

    if "admin_id" not in session:
        return redirect(url_for("admin_login"))

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        # 1. Total donations
        cursor.execute("""
            SELECT COUNT(*) AS total
            FROM Donations
        """)
        total_donations = cursor.fetchone()["total"]

        # 2. Pending donations
        cursor.execute("""
            SELECT COUNT(*) AS total
            FROM Donations
            WHERE status = 'PENDING'
        """)
        pending_donations = cursor.fetchone()["total"]

        # 3. Financial statistics
        # Uses actual columns from CampaignTransparency
        cursor.execute("""
            SELECT
                COALESCE(SUM(total_verified_money), 0)
                    AS verified_amount,

                COALESCE(SUM(approved_expenses), 0)
                    AS approved_expenses,

                COALESCE(SUM(total_verified_money), 0)
                  - COALESCE(SUM(approved_expenses), 0)
                    AS remaining_funds

            FROM CampaignTransparency
        """)

        financial = cursor.fetchone()

        # 4. Active campaigns
        cursor.execute("""
            SELECT COUNT(*) AS total
            FROM Campaigns
            WHERE status = 'ACTIVE'
        """)
        active_campaigns = cursor.fetchone()["total"]

        # 5. Approved beneficiaries
        cursor.execute("""
            SELECT COUNT(*) AS total
            FROM Beneficiaries
            WHERE status = 'APPROVED'
        """)
        approved_beneficiaries = cursor.fetchone()["total"]

        # 6. Distributed allocations
        cursor.execute("""
            SELECT COUNT(*) AS total
            FROM Allocations
            WHERE status = 'DISTRIBUTED'
        """)
        distributed_allocations = cursor.fetchone()["total"]

        return render_template(
            "admin_dashboard.html",
            total_donations=total_donations,
            pending_donations=pending_donations,
            verified_amount=financial["verified_amount"],
            approved_expenses=financial["approved_expenses"],
            remaining_funds=financial["remaining_funds"],
            active_campaigns=active_campaigns,
            approved_beneficiaries=approved_beneficiaries,
            distributed_allocations=distributed_allocations
        )

    except mysql.connector.Error:
        app.logger.exception("Unable to load admin dashboard")
        return "Unable to load admin dashboard. Check Flask terminal.", 500

    finally:
        if cursor is not None:
            cursor.close()

        if connection is not None and connection.is_connected():
            connection.close()


# =====================================================
# ADMIN CAMPAIGN MANAGEMENT
# =====================================================

@app.route("/admin/campaigns")
def admin_campaigns():
    if "admin_id" not in session:
        return redirect(url_for("admin_login"))

    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)

    try:
        cursor.execute("""
            SELECT
                campaign_id,
                campaign_name,
                description,
                target_amount,
                status
            FROM Campaigns
            ORDER BY campaign_id DESC
        """)

        campaigns = cursor.fetchall()

        return render_template(
            "admin_campaigns.html",
            campaigns=campaigns
        )

    finally:
        cursor.close()
        connection.close()


# =====================================================
# CREATE NEW CAMPAIGN
# =====================================================


# =====================================================
# CREATE NEW CAMPAIGN - CORRECTED
# =====================================================

@app.route("/admin/add-campaign", methods=["POST"])
def admin_add_campaign():

    if "admin_id" not in session:
        return redirect(url_for("admin_login"))

    from decimal import Decimal, InvalidOperation
    from datetime import date

    name = request.form.get("campaign_name", "").strip()
    description = request.form.get("description", "").strip()
    target_text = request.form.get("target_amount", "")
    status = request.form.get("status", "").upper()

    if not name or len(name) > 150:
        return "Invalid campaign name.", 400

    if not description:
        return "Campaign description is required.", 400

    # Actual MySQL ENUM values
    if status not in ("ACTIVE", "COMPLETED", "CANCELLED"):
        return "Invalid campaign status.", 400

    try:
        target = Decimal(target_text)
    except InvalidOperation:
        return "Invalid target amount.", 400

    if (
        not target.is_finite()
        or target <= 0
        or target > Decimal("9999999999.99")
        or target.as_tuple().exponent < -2
    ):
        return "Invalid target amount.", 400

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor()

        cursor.execute("""
            INSERT INTO Campaigns
                (
                    campaign_name,
                    description,
                    target_amount,
                    start_date,
                    status,
                    created_by
                )
            VALUES (%s, %s, %s, %s, %s, %s)
        """, (
            name,
            description,
            target,
            date.today(),
            status,
            session["admin_id"]
        ))

        connection.commit()

        return redirect(url_for("admin_campaigns"))

    except mysql.connector.Error:
        if connection is not None:
            connection.rollback()

        app.logger.exception("Failed to create campaign")
        return "Unable to create campaign.", 500

    finally:
        if cursor is not None:
            cursor.close()

        if connection is not None and connection.is_connected():
            connection.close()


# =====================================================
# EDIT EXISTING CAMPAIGN
# =====================================================

@app.route("/admin/edit-campaign", methods=["POST"])
def admin_edit_campaign():
    if "admin_id" not in session:
        return redirect(url_for("admin_login"))

    from decimal import Decimal, InvalidOperation

    campaign_id = request.form.get("campaign_id", "")
    name = request.form.get("campaign_name", "").strip()
    description = request.form.get("description", "").strip()
    target_text = request.form.get("target_amount", "")

    if not campaign_id.isdigit() or int(campaign_id) <= 0:
        return "Invalid campaign ID.", 400

    if not name or len(name) > 150 or not description:
        return "Invalid campaign details.", 400

    try:
        target = Decimal(target_text)
    except InvalidOperation:
        return "Invalid target amount.", 400

    if (
        not target.is_finite()
        or target <= 0
        or target > Decimal("9999999999.99")
        or target.as_tuple().exponent < -2
    ):
        return "Invalid target amount.", 400

    connection = get_db_connection()
    cursor = connection.cursor()

    try:
        cursor.execute("""
            UPDATE Campaigns
            SET campaign_name = %s,
                description = %s,
                target_amount = %s
            WHERE campaign_id = %s
              AND status != 'CLOSED'
        """, (name, description, target, int(campaign_id)))

        if cursor.rowcount == 0:
            connection.rollback()
            return "Campaign not found, closed, or unchanged.", 400

        connection.commit()
        return redirect(url_for("admin_campaigns"))

    except mysql.connector.Error:
        connection.rollback()
        app.logger.exception("Failed to edit campaign")
        return "Unable to edit campaign.", 500

    finally:
        cursor.close()
        connection.close()


# =====================================================
# ACTIVATE, DEACTIVATE OR CLOSE CAMPAIGN
# =====================================================


# =====================================================
# COMPLETE OR CANCEL CAMPAIGN
# =====================================================

@app.route("/admin/update-campaign-status", methods=["POST"])
def admin_update_campaign_status():

    if "admin_id" not in session:
        return redirect(url_for("admin_login"))

    campaign_id = request.form.get("campaign_id", "")
    new_status = request.form.get("status", "").upper()

    if not campaign_id.isdigit() or int(campaign_id) <= 0:
        return "Invalid campaign ID.", 400

    # Actual statuses supported by MySQL
    if new_status not in ("COMPLETED", "CANCELLED"):
        return "Invalid campaign status.", 400

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        connection.start_transaction()
        cursor = connection.cursor(dictionary=True)

        cursor.execute("""
            SELECT campaign_id, status
            FROM Campaigns
            WHERE campaign_id = %s
            FOR UPDATE
        """, (int(campaign_id),))

        campaign = cursor.fetchone()

        if campaign is None:
            connection.rollback()
            return "Campaign not found.", 404

        # Only ACTIVE campaigns can be completed or cancelled.
        if campaign["status"] != "ACTIVE":
            connection.rollback()
            return (
                "Only ACTIVE campaigns can be "
                "completed or cancelled."
            ), 400

        cursor.execute("""
            UPDATE Campaigns
            SET status = %s
            WHERE campaign_id = %s
              AND status = 'ACTIVE'
        """, (new_status, int(campaign_id)))

        if cursor.rowcount != 1:
            connection.rollback()
            return "Campaign status could not be updated.", 400

        connection.commit()

        return redirect(url_for("admin_campaigns"))

    except mysql.connector.Error:
        if connection is not None:
            connection.rollback()

        app.logger.exception("Campaign status update failed")
        return "Unable to update campaign status.", 500

    finally:
        if cursor is not None:
            cursor.close()

        if connection is not None and connection.is_connected():
            connection.close()


# =====================================================
# ADMIN DONATION HISTORY
# =====================================================

@app.route("/admin/donation-history")
def admin_donation_history():

    # Allow only logged-in administrators
    if "admin_id" not in session:
        return redirect(url_for("admin_login"))

    # Read search and filter values from the URL
    search = request.args.get("search", "").strip()
    status = request.args.get("status", "").strip().upper()
    donation_type = request.args.get(
        "donation_type", ""
    ).strip().upper()

    # Validate filter values
    if status not in ("", "PENDING", "VERIFIED", "REJECTED"):
        status = ""

    if donation_type not in ("", "MONEY", "MATERIAL"):
        donation_type = ""

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        # Summary statistics across ALL donations
        cursor.execute("""
            SELECT
                COUNT(*) AS total_donations,

                COALESCE(SUM(
                    CASE WHEN status = 'VERIFIED'
                    THEN 1 ELSE 0 END
                ), 0) AS verified_count,

                COALESCE(SUM(
                    CASE WHEN status = 'PENDING'
                    THEN 1 ELSE 0 END
                ), 0) AS pending_count,

                COALESCE(SUM(
                    CASE WHEN status = 'REJECTED'
                    THEN 1 ELSE 0 END
                ), 0) AS rejected_count

            FROM Donations
        """)

        stats = cursor.fetchone()

        # Build a read-only query with optional filters
        query = """
            SELECT
                d.donation_id,
                u.full_name AS donor_name,
                u.email,
                c.campaign_name,
                d.donation_type,
                d.amount,
                d.payment_method,
                d.donation_date,
                d.status,
                m.item_name,
                m.quantity,
                m.unit

            FROM Donations d

            JOIN Users u
                ON d.user_id = u.user_id

            JOIN Campaigns c
                ON d.campaign_id = c.campaign_id

            LEFT JOIN MaterialDonations m
                ON d.donation_id = m.donation_id

            WHERE 1 = 1
        """

        params = []

        # Search donor, email, campaign, or donation ID
        if search:
            pattern = "%" + search + "%"

            query += """
                AND (
                    u.full_name LIKE %s
                    OR u.email LIKE %s
                    OR c.campaign_name LIKE %s
                    OR CAST(d.donation_id AS CHAR) LIKE %s
                )
            """

            params.extend([
                pattern,
                pattern,
                pattern,
                pattern
            ])

        # Filter by verification status
        if status:
            query += " AND d.status = %s"
            params.append(status)

        # Filter by donation type
        if donation_type:
            query += " AND d.donation_type = %s"
            params.append(donation_type)

        query += """
            ORDER BY
                d.donation_date DESC,
                d.donation_id DESC
        """

        cursor.execute(query, tuple(params))
        donations = cursor.fetchall()

        return render_template(
            "admin_donation_history.html",
            donations=donations,
            total_donations=stats["total_donations"],
            verified_count=stats["verified_count"],
            pending_count=stats["pending_count"],
            rejected_count=stats["rejected_count"],
            search=search,
            status=status,
            donation_type=donation_type
        )

    except mysql.connector.Error:
        app.logger.exception(
            "Unable to load donation history"
        )
        return "Unable to load donation history.", 500

    finally:
        if cursor is not None:
            cursor.close()

        if connection is not None and connection.is_connected():
            connection.close()

# =====================================================
# ADMIN DONATION HISTORY - DOWNLOAD COMPLETE CSV
# =====================================================

@app.route("/admin/donation-history/download")
def admin_export_donation_history():

    if "admin_id" not in session:
        return redirect(url_for("admin_login"))

    import csv
    import io
    from datetime import datetime
    from flask import Response

    search = request.args.get("search", "").strip()
    status = request.args.get("status", "").strip().upper()
    donation_type = request.args.get(
        "donation_type", ""
    ).strip().upper()

    if status not in ("", "PENDING", "VERIFIED", "REJECTED"):
        status = ""

    if donation_type not in ("", "MONEY", "MATERIAL"):
        donation_type = ""

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        query = """
            SELECT
                d.donation_id,
                u.full_name AS donor_name,
                u.email,
                c.campaign_name,
                d.donation_type,
                d.amount,
                m.item_name,
                m.quantity,
                m.unit,
                d.payment_method,
                d.donation_date,
                d.status

            FROM Donations d

            JOIN Users u
                ON d.user_id = u.user_id

            JOIN Campaigns c
                ON d.campaign_id = c.campaign_id

            LEFT JOIN MaterialDonations m
                ON d.donation_id = m.donation_id

            WHERE 1 = 1
        """

        params = []

        # Search by donor, email, campaign, or ID
        if search:
            query += """
                AND (
                    u.full_name LIKE %s
                    OR u.email LIKE %s
                    OR c.campaign_name LIKE %s
                    OR CAST(d.donation_id AS CHAR) LIKE %s
                )
            """

            pattern = "%" + search + "%"
            params.extend([pattern] * 4)

        # Filter by status
        if status:
            query += " AND d.status = %s"
            params.append(status)

        # Filter by type
        if donation_type:
            query += " AND d.donation_type = %s"
            params.append(donation_type)

        query += """
            ORDER BY
                d.donation_date DESC,
                d.donation_id DESC
        """

        cursor.execute(query, tuple(params))
        donations = cursor.fetchall()

        # Create CSV in memory
        output = io.StringIO(newline="")
        writer = csv.writer(output)

        # Same 8 columns as the Donation History page
        writer.writerow([
            "Donation ID",
            "Donor",
            "Campaign",
            "Type",
            "Donation Details",
            "Payment",
            "Date",
            "Status"
        ])

        # Protect against spreadsheet formula injection
        def safe_cell(value):
            text = "" if value is None else str(value)

            text = (
                text.replace("\r", " ")
                    .replace("\n", " ")
                    .replace("\t", " ")
            )

            if text.lstrip().startswith(("=", "+", "-", "@")):
                text = "'" + text

            return text

        for donation in donations:

            # Donor name and email together
            donor = "{} ({})".format(
                donation["donor_name"] or "",
                donation["email"] or ""
            )

            # Different details for money and material
            if donation["donation_type"] == "MONEY":

                details = "INR {:,.2f}".format(
                    donation["amount"] or 0
                )

            else:

                details = "{} - {} {}".format(
                    donation["item_name"] or "-",
                    (
                        donation["quantity"]
                        if donation["quantity"] is not None
                        else 0
                    ),
                    donation["unit"] or ""
                ).strip()

            writer.writerow([
                donation["donation_id"],
                safe_cell(donor),
                safe_cell(donation["campaign_name"]),
                safe_cell(donation["donation_type"]),
                safe_cell(details),
                safe_cell(donation["payment_method"] or "N/A"),
                safe_cell(donation["donation_date"]),
                safe_cell(donation["status"])
            ])

        # Generate filename with current timestamp
        filename = (
            "TrustLedger_Donation_History_"
            + datetime.now().strftime("%Y%m%d_%H%M%S")
            + ".csv"
        )

        # Send CSV as a downloadable file
        return Response(
            "\ufeff" + output.getvalue(),
            mimetype="text/csv; charset=utf-8",
            headers={
                "Content-Disposition":
                    f'attachment; filename="{filename}"',
                "Cache-Control": "no-store"
            }
        )

    except mysql.connector.Error:

        app.logger.exception(
            "Donation history CSV export failed"
        )

        return "Unable to download donation history.", 500

    finally:

        if cursor is not None:
            cursor.close()

        if connection is not None and connection.is_connected():
            connection.close()


# =====================================================
# ADMIN EXPENSE HISTORY
# =====================================================

@app.route("/admin/expense-history")
def admin_expense_history():

    if "admin_id" not in session:
        return redirect(url_for("admin_login"))

    search = request.args.get("search", "").strip()
    status = request.args.get("status", "").strip().upper()

    if status not in ("", "PENDING", "APPROVED", "REJECTED"):
        status = ""

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        # Summary cards: all expense records
        cursor.execute("""
            SELECT
                COUNT(*) AS total_expenses,

                COALESCE(SUM(
                    CASE WHEN status = 'APPROVED'
                    THEN 1 ELSE 0 END
                ), 0) AS approved_count,

                COALESCE(SUM(
                    CASE WHEN status = 'PENDING'
                    THEN 1 ELSE 0 END
                ), 0) AS pending_count,

                COALESCE(SUM(
                    CASE WHEN status = 'REJECTED'
                    THEN 1 ELSE 0 END
                ), 0) AS rejected_count

            FROM Expenses
        """)

        stats = cursor.fetchone()

        # Fetch every expense, not only pending ones
        query = """
            SELECT
                e.expense_id,
                c.campaign_name,
                e.expense_title,
                e.description,
                e.amount,
                e.expense_date,
                e.status

            FROM Expenses e

            JOIN Campaigns c
                ON e.campaign_id = c.campaign_id

            WHERE 1 = 1
        """

        params = []

        if search:
            pattern = "%" + search + "%"

            query += """
                AND (
                    e.expense_title LIKE %s
                    OR c.campaign_name LIKE %s
                    OR CAST(e.expense_id AS CHAR) LIKE %s
                )
            """

            params.extend([pattern, pattern, pattern])

        if status:
            query += " AND e.status = %s"
            params.append(status)

        query += """
            ORDER BY
                e.expense_date DESC,
                e.expense_id DESC
        """

        cursor.execute(query, tuple(params))
        expenses = cursor.fetchall()

        return render_template(
            "admin_expense_history.html",
            expenses=expenses,
            total_expenses=stats["total_expenses"],
            approved_count=stats["approved_count"],
            pending_count=stats["pending_count"],
            rejected_count=stats["rejected_count"],
            search=search,
            status=status
        )

    except mysql.connector.Error:
        app.logger.exception(
            "Unable to load expense history"
        )
        return "Unable to load expense history.", 500

    finally:
        if cursor is not None:
            cursor.close()

        if connection is not None and connection.is_connected():
            connection.close()


# =====================================================
# DOWNLOAD EXPENSE HISTORY AS CSV
# =====================================================

@app.route("/admin/expense-history/download")
def admin_export_expense_history():

    if "admin_id" not in session:
        return redirect(url_for("admin_login"))

    import csv
    import io
    from datetime import datetime
    from flask import Response

    search = request.args.get("search", "").strip()
    status = request.args.get("status", "").strip().upper()

    if status not in ("", "PENDING", "APPROVED", "REJECTED"):
        status = ""

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        # Same columns and filters as the history page
        query = """
            SELECT
                e.expense_id,
                c.campaign_name,
                e.expense_title,
                e.description,
                e.amount,
                e.expense_date,
                e.status

            FROM Expenses e

            JOIN Campaigns c
                ON e.campaign_id = c.campaign_id

            WHERE 1 = 1
        """

        params = []

        if search:
            pattern = "%" + search + "%"

            query += """
                AND (
                    e.expense_title LIKE %s
                    OR c.campaign_name LIKE %s
                    OR CAST(e.expense_id AS CHAR) LIKE %s
                )
            """

            params.extend([pattern, pattern, pattern])

        if status:
            query += " AND e.status = %s"
            params.append(status)

        query += """
            ORDER BY
                e.expense_date DESC,
                e.expense_id DESC
        """

        cursor.execute(query, tuple(params))
        expenses = cursor.fetchall()

        # Prepare CSV
        output = io.StringIO(newline="")
        writer = csv.writer(output)

        # All seven columns from the history page
        writer.writerow([
            "Expense ID",
            "Campaign",
            "Expense Title",
            "Description",
            "Amount",
            "Date",
            "Status"
        ])

        # Protect spreadsheet users from formula injection
        def safe_cell(value):
            text = "" if value is None else str(value)

            text = (
                text.replace("\r", " ")
                    .replace("\n", " ")
                    .replace("\t", " ")
            )

            if text.lstrip().startswith(("=", "+", "-", "@")):
                text = "'" + text

            return text

        for expense in expenses:

            writer.writerow([
                expense["expense_id"],
                safe_cell(expense["campaign_name"]),
                safe_cell(expense["expense_title"]),
                safe_cell(expense["description"] or "-"),
                expense["amount"],
                str(expense["expense_date"]),
                expense["status"]
            ])

        filename = (
            "TrustLedger_Expense_History_"
            + datetime.now().strftime("%Y%m%d_%H%M%S")
            + ".csv"
        )

        return Response(
            "\ufeff" + output.getvalue(),
            mimetype="text/csv; charset=utf-8",
            headers={
                "Content-Disposition":
                    f'attachment; filename="{filename}"',
                "Cache-Control": "no-store"
            }
        )

    except mysql.connector.Error:
        app.logger.exception(
            "Unable to export expense history"
        )
        return "Unable to download expense history.", 500

    finally:
        if cursor is not None:
            cursor.close()

        if connection is not None and connection.is_connected():
            connection.close()

# =====================================================
# AUDIT LOG VIEWER - SHARED QUERY
# =====================================================

def get_filtered_audit_logs(cursor, search, table_name, action_type):

    query = """
        SELECT
            a.log_id,
            a.user_id,
            COALESCE(u.full_name, 'System') AS user_name,
            u.email AS user_email,
            a.action_type,
            a.table_name,
            a.record_id,
            a.action_details,
            a.action_time

        FROM AuditLogs a

        LEFT JOIN Users u
            ON a.user_id = u.user_id

        WHERE 1 = 1
    """

    params = []

    if search:
        pattern = "%" + search + "%"

        query += """
            AND (
                u.full_name LIKE %s
                OR u.email LIKE %s
                OR a.action_type LIKE %s
                OR a.action_details LIKE %s
                OR CAST(a.record_id AS CHAR) LIKE %s
                OR CAST(a.log_id AS CHAR) LIKE %s
            )
        """

        params.extend([pattern] * 6)

    if table_name:
        query += " AND LOWER(a.table_name) = LOWER(%s)"
        params.append(table_name)

    if action_type:
        query += " AND a.action_type = %s"
        params.append(action_type)

    query += """
        ORDER BY a.action_time DESC, a.log_id DESC
    """

    cursor.execute(query, tuple(params))
    return cursor.fetchall()


# =====================================================
# ADMIN AUDIT LOG VIEWER
# =====================================================

@app.route("/admin/audit-logs")
def admin_audit_logs():

    if "admin_id" not in session:
        return redirect(url_for("admin_login"))

    search = request.args.get("search", "").strip()
    table_name = request.args.get("table_name", "").strip()
    action_type = request.args.get("action_type", "").strip()

    if table_name.lower() not in ("", "donations", "expenses"):
        table_name = ""

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        # Summary counts across all audit records
        cursor.execute("""
            SELECT
                COUNT(*) AS total_logs,

                COALESCE(SUM(
                    CASE
                        WHEN LOWER(table_name) = 'donations'
                        THEN 1 ELSE 0
                    END
                ), 0) AS donation_actions,

                COALESCE(SUM(
                    CASE
                        WHEN LOWER(table_name) = 'expenses'
                        THEN 1 ELSE 0
                    END
                ), 0) AS expense_actions,

                COALESCE(SUM(
                    CASE
                        WHEN LOWER(table_name) NOT IN (
                            'donations', 'expenses'
                        )
                        THEN 1 ELSE 0
                    END
                ), 0) AS other_actions

            FROM AuditLogs
        """)

        stats = cursor.fetchone()

        # Populate the Action Type dropdown
        cursor.execute("""
            SELECT DISTINCT action_type
            FROM AuditLogs
            WHERE action_type IS NOT NULL
            ORDER BY action_type
        """)

        action_types = [
            row["action_type"]
            for row in cursor.fetchall()
        ]

        # Only accept action types that exist in the database
        if action_type and action_type not in action_types:
            action_type = ""

        logs = get_filtered_audit_logs(
            cursor,
            search,
            table_name,
            action_type
        )

        return render_template(
            "admin_audit_logs.html",
            logs=logs,
            total_logs=stats["total_logs"],
            donation_actions=stats["donation_actions"],
            expense_actions=stats["expense_actions"],
            other_actions=stats["other_actions"],
            action_types=action_types,
            search=search,
            table_name=table_name,
            action_type=action_type
        )

    except mysql.connector.Error:
        app.logger.exception("Unable to load audit logs")
        return "Unable to load audit logs.", 500

    finally:
        if cursor is not None:
            cursor.close()

        if connection is not None and connection.is_connected():
            connection.close()


# =====================================================
# DOWNLOAD AUDIT LOGS AS CSV
# =====================================================

@app.route("/admin/audit-logs/download")
def admin_export_audit_logs():

    if "admin_id" not in session:
        return redirect(url_for("admin_login"))

    import csv
    import io
    from datetime import datetime
    from flask import Response

    search = request.args.get("search", "").strip()
    table_name = request.args.get("table_name", "").strip()
    action_type = request.args.get("action_type", "").strip()

    if table_name.lower() not in ("", "donations", "expenses"):
        table_name = ""

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        # Validate the selected action type
        cursor.execute("""
            SELECT DISTINCT action_type
            FROM AuditLogs
            WHERE action_type IS NOT NULL
        """)

        valid_actions = {
            row["action_type"]
            for row in cursor.fetchall()
        }

        if action_type and action_type not in valid_actions:
            action_type = ""

        logs = get_filtered_audit_logs(
            cursor,
            search,
            table_name,
            action_type
        )

        output = io.StringIO(newline="")
        writer = csv.writer(output)

        # Seven columns matching the Audit Log Viewer
        writer.writerow([
            "Log ID",
            "User",
            "Action Type",
            "Table Name",
            "Record ID",
            "Action Details",
            "Action Time"
        ])

        # Prevent spreadsheet formula injection
        def safe_cell(value):

            text = "" if value is None else str(value)

            text = (
                text.replace("\r", " ")
                    .replace("\n", " ")
                    .replace("\t", " ")
            )

            if text.lstrip().startswith(("=", "+", "-", "@")):
                text = "'" + text

            return text

        for log in logs:

            user_info = log["user_name"] or "System"

            if log["user_email"]:
                user_info += " (" + log["user_email"] + ")"

            writer.writerow([
                log["log_id"],
                safe_cell(user_info),
                safe_cell(log["action_type"]),
                safe_cell(log["table_name"]),
                log["record_id"],
                safe_cell(log["action_details"] or "-"),
                str(log["action_time"])
            ])

        filename = (
            "TrustLedger_Audit_Logs_"
            + datetime.now().strftime("%Y%m%d_%H%M%S")
            + ".csv"
        )

        return Response(
            "\ufeff" + output.getvalue(),
            mimetype="text/csv; charset=utf-8",
            headers={
                "Content-Disposition":
                    f'attachment; filename="{filename}"',
                "Cache-Control": "no-store"
            }
        )

    except mysql.connector.Error:
        app.logger.exception("Audit log CSV export failed")
        return "Unable to download audit logs.", 500

    finally:
        if cursor is not None:
            cursor.close()

        if connection is not None and connection.is_connected():
            connection.close()

# =====================================================
# REPORTS & ANALYTICS - SHARED DATABASE QUERIES
# =====================================================

def load_trustledger_reports(cursor, selected_campaign_id=None):

    # Get every campaign, including completed/cancelled
    cursor.execute("""
        SELECT campaign_id, campaign_name, status
        FROM Campaigns
        ORDER BY campaign_id
    """)

    campaigns = cursor.fetchall()

    # Campaign-wise financial and donation statistics
    cursor.execute("""
        SELECT
            c.campaign_id,
            c.campaign_name,
            c.status,

            COALESCE((
                SELECT SUM(d.amount)
                FROM Donations d
                WHERE d.campaign_id = c.campaign_id
                  AND d.status = 'VERIFIED'
                  AND d.donation_type = 'MONEY'
            ), 0) AS verified_money,

            COALESCE((
                SELECT SUM(e.amount)
                FROM Expenses e
                WHERE e.campaign_id = c.campaign_id
                  AND e.status = 'APPROVED'
            ), 0) AS approved_expenses,

            (
                SELECT COUNT(*)
                FROM Donations d
                WHERE d.campaign_id = c.campaign_id
            ) AS total_donations,

            (
                SELECT COUNT(*)
                FROM Donations d
                WHERE d.campaign_id = c.campaign_id
                  AND d.status = 'VERIFIED'
                  AND d.donation_type = 'MONEY'
            ) AS verified_money_count,

            (
                SELECT COUNT(*)
                FROM Donations d
                WHERE d.campaign_id = c.campaign_id
                  AND d.status = 'VERIFIED'
                  AND d.donation_type = 'MATERIAL'
            ) AS verified_material_count,

            (
                SELECT COUNT(*)
                FROM Allocations a
                WHERE a.campaign_id = c.campaign_id
                  AND a.status = 'DISTRIBUTED'
            ) AS distributed_allocations

        FROM Campaigns c
        ORDER BY c.campaign_id
    """)

    financial_reports = cursor.fetchall()

    # Calculate remaining funds and utilization
    for report in financial_reports:

        verified = report["verified_money"]
        expenses = report["approved_expenses"]

        report["remaining_funds"] = verified - expenses

        if verified > 0:
            report["utilization"] = (
                float(expenses / verified) * 100
            )
        else:
            report["utilization"] = 0.0

    # Resource inventory: verified received vs distributed
    cursor.execute("""
        SELECT
            c.campaign_id,
            c.campaign_name,
            inventory.resource_name,
            inventory.unit,

            SUM(inventory.received) AS total_received,

            SUM(inventory.distributed) AS total_distributed,

            SUM(inventory.received)
                - SUM(inventory.distributed)
                AS remaining_quantity

        FROM (
            SELECT
                d.campaign_id,
                TRIM(m.item_name) AS resource_name,
                TRIM(m.unit) AS unit,
                m.quantity AS received,
                0 AS distributed

            FROM Donations d

            JOIN MaterialDonations m
                ON d.donation_id = m.donation_id

            WHERE d.status = 'VERIFIED'

            UNION ALL

            SELECT
                a.campaign_id,
                TRIM(a.resource_name) AS resource_name,
                TRIM(a.unit) AS unit,
                0 AS received,
                a.quantity AS distributed

            FROM Allocations a

            WHERE a.status = 'DISTRIBUTED'
              AND a.unit IS NOT NULL

        ) AS inventory

        JOIN Campaigns c
            ON inventory.campaign_id = c.campaign_id

        GROUP BY
            c.campaign_id,
            c.campaign_name,
            inventory.resource_name,
            inventory.unit

        ORDER BY
            c.campaign_name,
            inventory.resource_name,
            inventory.unit
    """)

    resource_reports = cursor.fetchall()

    # Apply campaign filter to both report tables
    if selected_campaign_id is not None:

        financial_reports = [
            report
            for report in financial_reports
            if report["campaign_id"] == selected_campaign_id
        ]

        resource_reports = [
            resource
            for resource in resource_reports
            if resource["campaign_id"] == selected_campaign_id
        ]

    # Calculate combined totals without duplicating money
    from decimal import Decimal

    summary = {
        "verified_money": Decimal("0.00"),
        "approved_expenses": Decimal("0.00"),
        "remaining_funds": Decimal("0.00"),
        "utilization": 0.0,
        "total_donations": 0,
        "verified_money_count": 0,
        "verified_material_count": 0,
        "distributed_allocations": 0
    }

    for report in financial_reports:

        summary["verified_money"] += report["verified_money"]

        summary["approved_expenses"] += (
            report["approved_expenses"]
        )

        summary["total_donations"] += (
            report["total_donations"]
        )

        summary["verified_money_count"] += (
            report["verified_money_count"]
        )

        summary["verified_material_count"] += (
            report["verified_material_count"]
        )

        summary["distributed_allocations"] += (
            report["distributed_allocations"]
        )

    summary["remaining_funds"] = (
        summary["verified_money"]
        - summary["approved_expenses"]
    )

    if summary["verified_money"] > 0:

        summary["utilization"] = (
            float(
                summary["approved_expenses"]
                / summary["verified_money"]
            ) * 100
        )

    return (
        campaigns,
        financial_reports,
        resource_reports,
        summary
    )


# =====================================================
# ADMIN REPORTS & ANALYTICS PAGE
# =====================================================

@app.route("/admin/reports")
def admin_reports():

    if "admin_id" not in session:
        return redirect(url_for("admin_login"))

    campaign_text = request.args.get(
        "campaign_id", ""
    ).strip()

    selected_campaign_id = None

    if campaign_text:

        try:
            selected_campaign_id = int(campaign_text)

            if selected_campaign_id <= 0:
                raise ValueError()

        except ValueError:
            return "Invalid campaign ID.", 400

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        (
            campaigns,
            financial_reports,
            resource_reports,
            summary
        ) = load_trustledger_reports(
            cursor,
            selected_campaign_id
        )

        # Reject unknown campaign IDs
        if selected_campaign_id is not None:

            if not any(
                campaign["campaign_id"] == selected_campaign_id
                for campaign in campaigns
            ):
                return "Campaign not found.", 404

        return render_template(
            "admin_reports.html",
            campaigns=campaigns,
            financial_reports=financial_reports,
            resource_reports=resource_reports,
            summary=summary,
            selected_campaign_id=(
                selected_campaign_id
                if selected_campaign_id is not None
                else ""
            )
        )

    except mysql.connector.Error:

        app.logger.exception(
            "Unable to load Reports & Analytics"
        )

        return "Unable to load reports.", 500

    finally:

        if cursor is not None:
            cursor.close()

        if connection is not None and connection.is_connected():
            connection.close()


# =====================================================
# ADMIN REPORTS - DOWNLOAD CSV
# =====================================================

@app.route("/admin/reports/download")
def admin_export_reports():

    if "admin_id" not in session:
        return redirect(url_for("admin_login"))

    import csv
    import io
    from datetime import datetime
    from flask import Response

    campaign_text = request.args.get(
        "campaign_id", ""
    ).strip()

    selected_campaign_id = None

    if campaign_text:

        try:
            selected_campaign_id = int(campaign_text)

            if selected_campaign_id <= 0:
                raise ValueError()

        except ValueError:
            return "Invalid campaign ID.", 400

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        (
            campaigns,
            financial_reports,
            resource_reports,
            summary
        ) = load_trustledger_reports(
            cursor,
            selected_campaign_id
        )

        if selected_campaign_id is not None:

            if not any(
                campaign["campaign_id"] == selected_campaign_id
                for campaign in campaigns
            ):
                return "Campaign not found.", 404

        output = io.StringIO(newline="")
        writer = csv.writer(output)

        # Avoid spreadsheet formula injection
        def safe_cell(value):

            text = "" if value is None else str(value)

            text = (
                text.replace("\r", " ")
                    .replace("\n", " ")
                    .replace("\t", " ")
            )

            if text.lstrip().startswith(
                ("=", "+", "-", "@")
            ):
                text = "'" + text

            return text

        # SECTION 1: OVERALL FINANCIAL SUMMARY
        writer.writerow(["TRUSTLEDGER REPORTS & ANALYTICS"])
        writer.writerow([])

        writer.writerow(["FINANCIAL SUMMARY"])

        writer.writerow([
            "Verified Monetary Donations (INR)",
            "Approved Expenses (INR)",
            "Remaining Funds (INR)",
            "Fund Utilization (%)",
            "Total Donations",
            "Verified Money Donations",
            "Verified Material Donations",
            "Distributed Allocations"
        ])

        writer.writerow([
            summary["verified_money"],
            summary["approved_expenses"],
            summary["remaining_funds"],
            round(summary["utilization"], 2),
            summary["total_donations"],
            summary["verified_money_count"],
            summary["verified_material_count"],
            summary["distributed_allocations"]
        ])

        writer.writerow([])
        writer.writerow([])

        # SECTION 2: CAMPAIGN-WISE FINANCIAL REPORT
        writer.writerow(["CAMPAIGN-WISE FINANCIAL REPORT"])

        writer.writerow([
            "Campaign",
            "Status",
            "Verified Donations (INR)",
            "Approved Expenses (INR)",
            "Remaining Funds (INR)",
            "Utilization (%)"
        ])

        for report in financial_reports:

            writer.writerow([
                safe_cell(report["campaign_name"]),
                safe_cell(report["status"]),
                report["verified_money"],
                report["approved_expenses"],
                report["remaining_funds"],
                round(report["utilization"], 2)
            ])

        writer.writerow([])
        writer.writerow([])

        # SECTION 3: DONATION STATISTICS BY CAMPAIGN
        writer.writerow(["DONATION STATISTICS"])

        writer.writerow([
            "Campaign",
            "Total Donations",
            "Verified Money Donations",
            "Verified Material Donations",
            "Distributed Allocations"
        ])

        for report in financial_reports:

            writer.writerow([
                safe_cell(report["campaign_name"]),
                report["total_donations"],
                report["verified_money_count"],
                report["verified_material_count"],
                report["distributed_allocations"]
            ])

        writer.writerow([])
        writer.writerow([])

        # SECTION 4: RESOURCE DISTRIBUTION REPORT
        writer.writerow(["RESOURCE DISTRIBUTION REPORT"])

        writer.writerow([
            "Campaign",
            "Resource",
            "Unit",
            "Received",
            "Distributed",
            "Remaining"
        ])

        for resource in resource_reports:

            writer.writerow([
                safe_cell(resource["campaign_name"]),
                safe_cell(resource["resource_name"]),
                safe_cell(resource["unit"]),
                resource["total_received"],
                resource["total_distributed"],
                resource["remaining_quantity"]
            ])

        filename = (
            "TrustLedger_Reports_"
            + datetime.now().strftime("%Y%m%d_%H%M%S")
            + ".csv"
        )

        return Response(
            "\ufeff" + output.getvalue(),
            mimetype="text/csv; charset=utf-8",
            headers={
                "Content-Disposition":
                    f'attachment; filename="{filename}"',
                "Cache-Control": "no-store"
            }
        )

    except mysql.connector.Error:

        app.logger.exception(
            "Reports CSV export failed"
        )

        return "Unable to download reports.", 500

    finally:

        if cursor is not None:
            cursor.close()

        if connection is not None and connection.is_connected():
            connection.close()

# =====================================================
# KEEP YOUR EXISTING START FLASK CODE BELOW THIS FUNCTION
# =====================================================

# =====================================================
# START FLASK APPLICATION
# =====================================================

if __name__ == "__main__":
    app.run(
        debug=os.environ.get("FLASK_DEBUG") == "1",
        port=int(os.environ.get("PORT") or 5000)
    )
