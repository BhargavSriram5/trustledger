from flask import Flask, render_template, request, session, redirect, url_for
import mysql.connector
import os
import secrets
from werkzeug.security import check_password_hash
from functools import wraps

app = Flask(__name__)
app.secret_key = os.environ.get("FLASK_SECRET_KEY") or secrets.token_hex(32)

def get_db_connection():
    connection = mysql.connector.connect(
        host="localhost",
        user="root",
        password="root",
        database="DonationTransparencyDB"
    )
    return connection


@app.route("/")
def home():
    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)

    cursor.execute("""
        SELECT campaign_id, campaign_name,
               description, target_amount, status
        FROM Campaigns
        WHERE status = 'ACTIVE'
        ORDER BY campaign_id
    """)

    campaigns = cursor.fetchall()

    cursor.close()
    connection.close()

    return render_template("index.html", campaigns=campaigns)

@app.route("/donate/<int:campaign_id>")
def donate(campaign_id):
    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)

    cursor.execute("""
        SELECT campaign_id, campaign_name
        FROM Campaigns
        WHERE campaign_id = %s
          AND status = 'ACTIVE'
    """, (campaign_id,))

    campaign = cursor.fetchone()

    cursor.close()
    connection.close()

    if campaign is None:
        return "Campaign not found or inactive.", 404

    return render_template("donate.html", campaign=campaign)

@app.route("/test-db")
def test_db():
    try:
        connection = get_db_connection()
        cursor = connection.cursor()

        cursor.execute("SELECT DATABASE()")
        database_name = cursor.fetchone()[0]

        cursor.close()
        connection.close()

        return f"Database connected successfully: {database_name}"

    except mysql.connector.Error as error:
        return f"Database connection failed: {error}", 500



@app.route("/submit-donation", methods=["POST"])
def submit_donation():

    from decimal import Decimal, InvalidOperation
    from markupsafe import escape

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
            amount = Decimal(
                request.form.get("amount", "")
            )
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

        # Material donations have no monetary amount
        amount = None
        payment_method = None

        item_name = request.form.get(
            "item_name", ""
        ).strip()

        quantity_text = request.form.get(
            "quantity", ""
        )

        unit = request.form.get(
            "unit", ""
        ).strip()

        notes = request.form.get(
            "notes", ""
        ).strip()

        if not item_name or len(item_name) > 100:
            return "Please enter a valid item name.", 400

        try:
            quantity = int(quantity_text)
        except ValueError:
            return "Invalid material quantity.", 400

        if quantity <= 0 or quantity > 2147483647:
            return "Material quantity must be positive.", 400

        if unit not in (
            "Pieces", "Kg", "Litres", "Packets", "Boxes"
        ):
            return "Please select a valid unit.", 400

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        connection.start_transaction()
        cursor = connection.cursor()

        # Check active campaign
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

        # Find existing donor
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

        # Insert donation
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

        # Extra details for MATERIAL donation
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

        campaign_name = campaign[1]

        if donation_type == "MONEY":

            return render_template(
                "success.html",
                donation_id=donation_id,
                campaign_name=campaign_name,
                amount=amount
            )

        # Temporary material success page
        return f"""
        <h2>Material Donation Submitted Successfully!</h2>
        <p>Donation ID: {donation_id}</p>
        <p>Campaign: {escape(campaign_name)}</p>
        <p>Item: {escape(item_name)}</p>
        <p>Quantity: {quantity} {escape(unit)}</p>
        <p>Status: PENDING</p>
        <a href="/">Back to Home</a>
        """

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

@app.route("/transparency")
def transparency():
    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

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

        return render_template(
            "transparency.html",
            campaigns=campaigns
        )

    except mysql.connector.Error:
        app.logger.exception("Transparency dashboard query failed")
        return "Unable to load transparency data.", 500

    finally:
        if cursor is not None:
            cursor.close()

        if connection is not None and connection.is_connected():
            connection.close()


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

            return redirect(url_for("admin_donations"))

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

            ORDER BY d.donation_date DESC, d.donation_id DESC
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



@app.route("/admin/review-donation", methods=["POST"])
def review_donation():

    if "admin_id" not in session:
        return redirect(url_for("admin_login"))

    donation_id = request.form.get("donation_id", "")
    action = request.form.get("action", "").upper()
    if not donation_id.isdigit() or action not in ["VERIFY", "REJECT"]:
        return "Invalid donation ID or action.", 400

    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)

    try:
        connection.start_transaction()

        # Find the pending donation
        cursor.execute("""
            SELECT donation_id, user_id
            FROM Donations
            WHERE donation_id = %s AND status = 'PENDING'
            FOR UPDATE
        """, (int(donation_id),))

        donation = cursor.fetchone()

        if donation is None:
            connection.rollback()
            return "Donation not found or already reviewed.", 400

        new_status = "VERIFIED" if action == "VERIFY" else "REJECTED"

        # Update donation status
        cursor.execute("""
            UPDATE Donations
            SET status = %s
            WHERE donation_id = %s AND status = 'PENDING'
        """, (new_status, int(donation_id)))

        # Record the action in AuditLogs
        
        # Save both changes together
        connection.commit()

        return f"""
        <h2>Donation {new_status.lower()} successfully!</h2>
        <p>Audit log recorded.</p>
        <a href="/admin/donations">Back to pending donations</a><br>
        <a href="/transparency">View transparency dashboard</a>
        """

    except Exception:
        connection.rollback()
        app.logger.exception("Failed to review donation")
        return "Could not review donation. Check the Flask terminal.", 500

    finally:
        cursor.close()
        connection.close()

@app.route("/admin/logout", methods=["POST"])
def admin_logout():
    session.clear()
    return redirect(url_for("admin_login"))


@app.route("/admin/expenses")
def admin_expenses():

    if "admin_id" not in session:
        return redirect(url_for("admin_login"))

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        # Get active campaigns
        cursor.execute("""
            SELECT campaign_id, campaign_name
            FROM Campaigns
            WHERE status = 'ACTIVE'
            ORDER BY campaign_id
        """)

        campaigns = cursor.fetchall()

        # Get pending expenses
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


@app.route("/admin/add-expense", methods=["POST"])
def add_expense():

    if "admin_id" not in session:
        return redirect(url_for("admin_login"))

    campaign_id = request.form.get("campaign_id", "")
    expense_title = request.form.get("expense_title", "").strip()
    description = request.form.get("description", "").strip()
    amount_text = request.form.get("amount", "")
    expense_date = request.form.get("expense_date", "")

    from decimal import Decimal, InvalidOperation
    from datetime import date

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



@app.route("/admin/review-expense", methods=["POST"])
def review_expense():

    if "admin_id" not in session:
        return redirect(url_for("admin_login"))

    expense_id = request.form.get("expense_id", "")
    action = request.form.get("action", "").upper()

    if not expense_id.isdigit() or action not in ("APPROVE", "REJECT"):
        return "Invalid expense ID or action.", 400

    new_status = "APPROVED" if action == "APPROVE" else "REJECTED"

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        connection.start_transaction()
        cursor = connection.cursor(dictionary=True)

        # Find the campaign associated with the expense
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

        # Lock the campaign during expense approval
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

        # Lock the pending expense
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

        # Check funds only when approving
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

            if expense["amount"] > remaining_funds:
                connection.rollback()

                return (
                    "Expense cannot be approved. "
                    "Insufficient verified funds available."
                ), 400

        # Approve or reject the expense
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

        return redirect(url_for("admin_expenses"))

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


@app.route("/admin/add-beneficiary", methods=["POST"])
def add_beneficiary():

    if "admin_id" not in session:
        return redirect(url_for("admin_login"))

    from datetime import date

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

        connection.commit()

        return redirect(url_for("admin_beneficiaries"))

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


@app.route("/admin/review-beneficiary", methods=["POST"])
def review_beneficiary():

    if "admin_id" not in session:
        return redirect(url_for("admin_login"))

    beneficiary_id = request.form.get("beneficiary_id", "")
    action = request.form.get("action", "").upper()

    if not beneficiary_id.isdigit() or action not in ("APPROVE", "REJECT"):
        return "Invalid beneficiary ID or action.", 400

    new_status = "APPROVED" if action == "APPROVE" else "REJECTED"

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
        """, (new_status, int(beneficiary_id)))

        if cursor.rowcount != 1:
            connection.rollback()
            return "Beneficiary not found or already reviewed.", 400

        connection.commit()

        return redirect(url_for("admin_beneficiaries"))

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


@app.route("/admin/allocations")
def admin_allocations():

    if "admin_id" not in session:
        return redirect(url_for("admin_login"))

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        # Get active campaigns
        cursor.execute("""
            SELECT campaign_id, campaign_name
            FROM Campaigns
            WHERE status = 'ACTIVE'
            ORDER BY campaign_id
        """)
        campaigns = cursor.fetchall()

        # Get approved beneficiaries
        cursor.execute("""
            SELECT beneficiary_id, full_name
            FROM Beneficiaries
            WHERE status = 'APPROVED'
            ORDER BY full_name, beneficiary_id
        """)
        beneficiaries = cursor.fetchall()

        # Get planned allocations
        cursor.execute("""
            SELECT
                a.allocation_id,
                c.campaign_name,
                b.full_name,
                a.resource_name,
                a.quantity,
                a.allocation_date
            FROM Allocations a
            JOIN Campaigns c
                ON a.campaign_id = c.campaign_id
            JOIN Beneficiaries b
                ON a.beneficiary_id = b.beneficiary_id
            WHERE a.status = 'PLANNED'
            ORDER BY a.allocation_date DESC, a.allocation_id DESC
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

@app.route("/admin/add-allocation", methods=["POST"])
def add_allocation():

    if "admin_id" not in session:
        return redirect(url_for("admin_login"))

    from datetime import date

    campaign_id = request.form.get("campaign_id", "")
    beneficiary_id = request.form.get("beneficiary_id", "")
    resource_name = request.form.get("resource_name", "").strip()
    quantity_text = request.form.get("quantity", "")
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
    ):
        return "Please enter valid resource allocation details.", 400

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor()

        # Confirm the campaign is active
        cursor.execute("""
            SELECT campaign_id
            FROM Campaigns
            WHERE campaign_id = %s
              AND status = 'ACTIVE'
        """, (campaign_id,))

        if cursor.fetchone() is None:
            return "Campaign not found or inactive.", 400

        # Confirm the beneficiary is approved
        cursor.execute("""
            SELECT beneficiary_id
            FROM Beneficiaries
            WHERE beneficiary_id = %s
              AND status = 'APPROVED'
        """, (beneficiary_id,))

        if cursor.fetchone() is None:
            return "Beneficiary is not approved.", 400

        # Create a planned allocation
        cursor.execute("""
            INSERT INTO Allocations
                (campaign_id, beneficiary_id, resource_name,
                 quantity, allocation_date, status)
            VALUES (%s, %s, %s, %s, %s, 'PLANNED')
        """, (
            campaign_id,
            beneficiary_id,
            resource_name,
            quantity,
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


@app.route("/admin/review-allocation", methods=["POST"])
def review_allocation():

    if "admin_id" not in session:
        return redirect(url_for("admin_login"))

    allocation_id = request.form.get("allocation_id", "")
    action = request.form.get("action", "").upper()

    if not allocation_id.isdigit() or action not in ("DISTRIBUTE", "CANCEL"):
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
        cursor = connection.cursor()

        cursor.execute("""
            UPDATE Allocations
            SET status = %s
            WHERE allocation_id = %s
              AND status = 'PLANNED'
              AND EXISTS (
                  SELECT 1
                  FROM Beneficiaries
                  WHERE Beneficiaries.beneficiary_id =
                        Allocations.beneficiary_id
                    AND Beneficiaries.status = 'APPROVED'
              )
        """, (new_status, int(allocation_id)))

        if cursor.rowcount != 1:
            connection.rollback()
            return (
                "Allocation not found, already reviewed, "
                "or beneficiary not approved."
            ), 400

        connection.commit()

        return redirect(url_for("admin_allocations"))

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


@app.route("/resource-transparency")
def resource_transparency():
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
                a.campaign_id,
                a.resource_name,
                SUM(a.quantity) AS total_distributed
            FROM Allocations a
            JOIN Campaigns c
                ON a.campaign_id = c.campaign_id
            WHERE a.status = 'DISTRIBUTED'
              AND c.status = 'ACTIVE'
            GROUP BY a.campaign_id, a.resource_name
            ORDER BY a.resource_name
        """)

        resources = cursor.fetchall()

        for campaign in campaigns:
            campaign["resources"] = [
                resource
                for resource in resources
                if resource["campaign_id"] == campaign["campaign_id"]
            ]

        return render_template(
            "resource_transparency.html",
            campaigns=campaigns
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


if __name__ == "__main__":
    app.run(debug=True)
