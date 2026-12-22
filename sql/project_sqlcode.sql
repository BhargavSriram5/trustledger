CREATE DATABASE DonationTransparencyDB;
USE DonationTransparencyDB;

CREATE TABLE Users
(
    user_id INT AUTO_INCREMENT PRIMARY KEY,
    full_name VARCHAR(100) NOT NULL,
    email VARCHAR(100) NOT NULL UNIQUE,
    password_hash VARCHAR(255) NOT NULL,
    phone VARCHAR(15),
    role ENUM('DONOR', 'ADMIN') NOT NULL DEFAULT 'DONOR',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE Campaigns
(
    campaign_id INT AUTO_INCREMENT PRIMARY KEY,
    campaign_name VARCHAR(150) NOT NULL,
    description TEXT,
    target_amount DECIMAL(12,2) NOT NULL,
    start_date DATE NOT NULL,
    end_date DATE,
    status ENUM('ACTIVE', 'COMPLETED', 'CANCELLED')
        NOT NULL DEFAULT 'ACTIVE',
    created_by INT NOT NULL,

    CONSTRAINT chk_target_amount
        CHECK (target_amount > 0),

    CONSTRAINT fk_campaign_creator
        FOREIGN KEY (created_by)
        REFERENCES Users(user_id)
);

CREATE TABLE Donations
(
    donation_id INT AUTO_INCREMENT PRIMARY KEY,
    user_id INT NOT NULL,
    campaign_id INT NOT NULL,
    amount DECIMAL(12,2) NOT NULL,
    donation_type ENUM('MONEY', 'MATERIAL')
        NOT NULL,
    payment_method ENUM('ONLINE', 'OFFLINE')
        NOT NULL,
    donation_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    status ENUM('PENDING', 'VERIFIED', 'REJECTED')
        NOT NULL DEFAULT 'PENDING',

    CONSTRAINT chk_donation_amount
        CHECK (amount > 0),

    CONSTRAINT fk_donation_user
        FOREIGN KEY (user_id)
        REFERENCES Users(user_id),

    CONSTRAINT fk_donation_campaign
        FOREIGN KEY (campaign_id)
        REFERENCES Campaigns(campaign_id)
);

CREATE TABLE Expenses
(
    expense_id INT AUTO_INCREMENT PRIMARY KEY,
    campaign_id INT NOT NULL,
    expense_title VARCHAR(150) NOT NULL,
    description TEXT,
    amount DECIMAL(12,2) NOT NULL,
    expense_date DATE NOT NULL,
    recorded_by INT NOT NULL,
    status ENUM('PENDING', 'APPROVED', 'REJECTED')
        NOT NULL DEFAULT 'PENDING',

    CONSTRAINT chk_expense_amount
        CHECK (amount > 0),

    CONSTRAINT fk_expense_campaign
        FOREIGN KEY (campaign_id)
        REFERENCES Campaigns(campaign_id),

    CONSTRAINT fk_expense_recorder
        FOREIGN KEY (recorded_by)
        REFERENCES Users(user_id)
);

CREATE TABLE Beneficiaries
(
    beneficiary_id INT AUTO_INCREMENT PRIMARY KEY,
    full_name VARCHAR(100) NOT NULL,
    contact_number VARCHAR(15),
    address VARCHAR(255),
    assistance_type VARCHAR(100),
    registered_date DATE NOT NULL,
    status ENUM('REGISTERED', 'APPROVED', 'REJECTED')
        NOT NULL DEFAULT 'REGISTERED'
);

CREATE TABLE Allocations
(
    allocation_id INT AUTO_INCREMENT PRIMARY KEY,
    campaign_id INT NOT NULL,
    beneficiary_id INT NOT NULL,
    resource_name VARCHAR(100) NOT NULL,
    quantity INT NOT NULL,
    allocation_date DATE NOT NULL,
    status ENUM('PLANNED', 'DISTRIBUTED', 'CANCELLED')
        NOT NULL DEFAULT 'PLANNED',

    CONSTRAINT chk_allocation_quantity
        CHECK (quantity > 0),

    CONSTRAINT fk_allocation_campaign
        FOREIGN KEY (campaign_id)
        REFERENCES Campaigns(campaign_id),

    CONSTRAINT fk_allocation_beneficiary
        FOREIGN KEY (beneficiary_id)
        REFERENCES Beneficiaries(beneficiary_id)
);

CREATE TABLE MaterialDonations
(
    material_donation_id INT AUTO_INCREMENT PRIMARY KEY,
    donation_id INT NOT NULL UNIQUE,
    item_name VARCHAR(100) NOT NULL,
    quantity INT NOT NULL,
    unit VARCHAR(30) NOT NULL,
    notes TEXT,

    CONSTRAINT chk_material_quantity
        CHECK (quantity > 0),

    CONSTRAINT fk_material_donation
        FOREIGN KEY (donation_id)
        REFERENCES Donations(donation_id)
);

CREATE TABLE AuditLogs
(
    log_id INT AUTO_INCREMENT PRIMARY KEY,
    user_id INT,
    action_type VARCHAR(50) NOT NULL,
    table_name VARCHAR(50) NOT NULL,
    record_id INT,
    action_details TEXT,
    action_time TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT fk_audit_user
        FOREIGN KEY (user_id)
        REFERENCES Users(user_id)
        ON DELETE SET NULL
);

SHOW TABLES;

SELECT
    TABLE_NAME,
    COLUMN_NAME,
    CONSTRAINT_NAME,
    REFERENCED_TABLE_NAME,
    REFERENCED_COLUMN_NAME
FROM INFORMATION_SCHEMA.KEY_COLUMN_USAGE
WHERE TABLE_SCHEMA = 'DonationTransparencyDB'
  AND REFERENCED_TABLE_NAME IS NOT NULL
ORDER BY TABLE_NAME;

INSERT INTO Users
    (full_name, email, password_hash, phone, role)
VALUES
    ('Rahul Kumar', 'rahul@example.com',
     'DEMO_HASH_001', '9000000001', 'DONOR'),

    ('Priya Sharma', 'priya@example.com',
     'DEMO_HASH_002', '9000000002', 'DONOR'),

    ('Admin User', 'admin@example.com',
     'DEMO_HASH_003', '9000000003', 'ADMIN');
     
  
INSERT INTO Campaigns
    (campaign_name, description, target_amount,
     start_date, end_date, status, created_by)
VALUES
    (
        'Flood Relief Fund',
        'Financial support for families affected by floods',
        100000.00,
        '2026-10-01',
        '2026-12-31',
        'ACTIVE',
        3
    ),
    (
        'Education Support Fund',
        'Support for students who need educational resources',
        50000.00,
        '2026-10-01',
        '2027-03-31',
        'ACTIVE',
        3
    );
    
SELECT
    campaign_id,
    campaign_name,
    target_amount,
    status,
    created_by
FROM Campaigns;

INSERT INTO Donations
    (user_id, campaign_id, amount, donation_type,
     payment_method, status)
VALUES
    (1, 1, 5000.00, 'MONEY', 'ONLINE', 'VERIFIED'),
    (2, 1, 3000.00, 'MONEY', 'OFFLINE', 'VERIFIED'),
    (1, 2, 2000.00, 'MONEY', 'ONLINE', 'PENDING');
    
SELECT
    donation_id,
    user_id,
    campaign_id,
    amount,
    donation_type,
    payment_method,
    status,
    donation_date
FROM Donations;

INSERT INTO Expenses
    (campaign_id, expense_title, description,
     amount, expense_date, recorded_by, status)
VALUES
    (1, 'Food Supplies',
     'Purchase of food packets for flood-affected families',
     2000.00, '2026-10-10', 3, 'APPROVED'),

    (1, 'Medical Supplies',
     'Purchase of basic medical supplies',
     1000.00, '2026-10-12', 3, 'PENDING');
     
SELECT
    expense_id,
    campaign_id,
    expense_title,
    amount,
    expense_date,
    status
FROM Expenses;

INSERT INTO Beneficiaries
    (full_name, contact_number, address,
     assistance_type, registered_date, status)
VALUES
    ('Ravi Kumar', '9111111111',
     'Kurnool', 'Food and Blankets',
     '2026-10-10', 'APPROVED'),

    ('Sita Devi', '9222222222',
     'Kurnool', 'Medical Supplies',
     '2026-10-11', 'APPROVED');
     
SELECT beneficiary_id, full_name,
       assistance_type, status
FROM Beneficiaries;

INSERT INTO Allocations
    (campaign_id, beneficiary_id, resource_name,
     quantity, allocation_date, status)
VALUES
    (1, 1, 'Blankets', 20,
     '2026-10-12', 'DISTRIBUTED'),

    (1, 2, 'Food Kits', 10,
     '2026-10-12', 'PLANNED');
     
SELECT allocation_id, campaign_id,
       beneficiary_id, resource_name,
       quantity, status
FROM Allocations;

INSERT INTO Donations
    (user_id, campaign_id, amount, donation_type,
     payment_method, status)
VALUES
    (1, 1, 1500.00, 'MATERIAL',
     'OFFLINE', 'VERIFIED');
     
SELECT donation_id
FROM Donations
WHERE donation_type = 'MATERIAL'
ORDER BY donation_id DESC;

INSERT INTO MaterialDonations
    (donation_id, item_name, quantity, unit, notes)
VALUES
    (4, 'Blankets', 20, 'pieces',
     'Blankets donated for flood relief');
     
INSERT INTO AuditLogs
    (user_id, action_type, table_name,
     record_id, action_details)
VALUES
    (3, 'VERIFY', 'Donations', 1,
     'Demo: administrator verified a monetary donation'),

    (3, 'CREATE', 'Campaigns', 1,
     'Demo: administrator created Flood Relief Fund'),

    (3, 'APPROVE', 'Expenses', 1,
     'Demo: administrator approved food supply expenses');
     
SELECT log_id, user_id, action_type,
       table_name, record_id, action_time
FROM AuditLogs;

SELECT 'Users' AS table_name, COUNT(*) AS total FROM Users
UNION ALL
SELECT 'Campaigns', COUNT(*) FROM Campaigns
UNION ALL
SELECT 'Donations', COUNT(*) FROM Donations
UNION ALL
SELECT 'Expenses', COUNT(*) FROM Expenses
UNION ALL
SELECT 'Beneficiaries', COUNT(*) FROM Beneficiaries
UNION ALL
SELECT 'Allocations', COUNT(*) FROM Allocations
UNION ALL
SELECT 'MaterialDonations', COUNT(*) FROM MaterialDonations
UNION ALL
SELECT 'AuditLogs', COUNT(*) FROM AuditLogs;

SELECT
    d.donation_id,
    u.full_name AS donor_name,
    c.campaign_name,
    d.amount,
    d.donation_type,
    d.payment_method,
    d.status
FROM Donations d
JOIN Users u
    ON d.user_id = u.user_id
JOIN Campaigns c
    ON d.campaign_id = c.campaign_id;
    
SELECT
    c.campaign_id,
    c.campaign_name,

    (
        SELECT COALESCE(SUM(d.amount), 0)
        FROM Donations d
        WHERE d.campaign_id = c.campaign_id
          AND d.donation_type = 'MONEY'
          AND d.status = 'VERIFIED'
    ) AS total_verified_money,

    (
        SELECT COALESCE(SUM(e.amount), 0)
        FROM Expenses e
        WHERE e.campaign_id = c.campaign_id
          AND e.status = 'APPROVED'
    ) AS approved_expenses

FROM Campaigns c;

CREATE OR REPLACE VIEW CampaignTransparency AS
SELECT
    c.campaign_id,
    c.campaign_name,
    c.target_amount,

    (
        SELECT COALESCE(SUM(d.amount), 0)
        FROM Donations d
        WHERE d.campaign_id = c.campaign_id
          AND d.donation_type = 'MONEY'
          AND d.status = 'VERIFIED'
    ) AS total_verified_money,

    (
        SELECT COALESCE(SUM(e.amount), 0)
        FROM Expenses e
        WHERE e.campaign_id = c.campaign_id
          AND e.status = 'APPROVED'
    ) AS approved_expenses

FROM Campaigns c;

SELECT * FROM CampaignTransparency;

START TRANSACTION;
INSERT INTO AuditLogs
    (user_id, action_type, table_name,
     record_id, action_details)
VALUES
    (3, 'TEST', 'Expenses', 1,
     'Testing transaction rollback');
ROLLBACK;

SELECT *
FROM AuditLogs
WHERE action_type = 'TEST';

DELIMITER //

CREATE TRIGGER trg_donation_status_audit
AFTER UPDATE ON Donations
FOR EACH ROW
BEGIN
    IF OLD.status <> NEW.status THEN
        INSERT INTO AuditLogs
            (user_id, action_type, table_name,
             record_id, action_details)
        VALUES
            (NULL, 'STATUS_CHANGE', 'Donations',
             NEW.donation_id,
             CONCAT(
                 'Donation status changed from ',
                 OLD.status,
                 ' to ',
                 NEW.status
             ));
    END IF;
END //

DELIMITER ;

SHOW TRIGGERS;

DELIMITER //

CREATE PROCEDURE VerifyDonation(
    IN p_donation_id INT
)
BEGIN
    UPDATE Donations
    SET status = 'VERIFIED'
    WHERE donation_id = p_donation_id
      AND status = 'PENDING';
END //

DELIMITER ;

CALL VerifyDonation(3);

SELECT donation_id, amount, status
FROM Donations
WHERE donation_id = 3;

CREATE INDEX idx_donations_campaign_status
ON Donations (campaign_id, status);

SHOW INDEX FROM Donations;


SELECT
    donation_id,
    user_id,
    campaign_id,
    amount,
    donation_type,
    payment_method,
    donation_date,
    status
FROM Donations
ORDER BY donation_id DESC
LIMIT 5;

DESCRIBE AuditLogs;