-- ============================================================================
-- SmartBill AI — Multi-Business GST Invoicing, Inventory & WhatsApp AI Schema
-- MySQL 8.0+ / 9.0+ | InnoDB | utf8mb4 | DECIMAL monetary precision
-- ============================================================================

CREATE DATABASE IF NOT EXISTS smartbill_db
    CHARACTER SET utf8mb4
    COLLATE utf8mb4_unicode_ci;

USE smartbill_db;

-- ----------------------------------------------------------------------------
-- 0. schema_migrations: Tracks applied database migrations safely
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS schema_migrations (
    migration_id   VARCHAR(80) PRIMARY KEY,
    description    VARCHAR(255) NOT NULL,
    applied_at     DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB;

-- ----------------------------------------------------------------------------
-- 1. businesses: Multi-business tenant master table
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS businesses (
    business_id            INT AUTO_INCREMENT PRIMARY KEY,
    legal_name             VARCHAR(180) NOT NULL,
    trade_name             VARCHAR(180),
    gst_registration_type  ENUM('REGULAR', 'COMPOSITION', 'UNREGISTERED') NOT NULL DEFAULT 'REGULAR',
    gstin                  VARCHAR(20),
    address                TEXT,
    city                   VARCHAR(80),
    state                  VARCHAR(60) NOT NULL DEFAULT 'Maharashtra',
    state_code             VARCHAR(4) NOT NULL DEFAULT '27',
    pincode                VARCHAR(12),
    phone                  VARCHAR(30),
    email                  VARCHAR(120),
    website                VARCHAR(150),
    bank_details           TEXT,
    authorized_signatory   VARCHAR(120),
    logo_path              VARCHAR(255),
    e_invoicing_applicable TINYINT(1) NOT NULL DEFAULT 0,
    is_active              TINYINT(1) NOT NULL DEFAULT 1,
    created_at             DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at             DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
) ENGINE=InnoDB;

INSERT INTO businesses (
    business_id, legal_name, trade_name, gst_registration_type,
    address, state, state_code, phone, email
)
VALUES (
    1, 'SmartBill Retail Store', 'SmartBill Retail Store', 'REGULAR',
    '123 Market Road, City Center', 'Maharashtra', '27',
    '+91 98765 43210', 'billing@smartbill.local'
)
ON DUPLICATE KEY UPDATE business_id = business_id;

-- ----------------------------------------------------------------------------
-- 2. business_settings: Per-business numbering, defaults & policy configuration
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS business_settings (
    business_id                 INT PRIMARY KEY,
    business_name               VARCHAR(150) NOT NULL DEFAULT 'SmartBill Retail Store',
    address                     TEXT,
    phone                       VARCHAR(30),
    email                       VARCHAR(120),
    gstin                       VARCHAR(20),
    state                       VARCHAR(60) NOT NULL DEFAULT 'Maharashtra',
    state_code                  VARCHAR(4) NOT NULL DEFAULT '27',
    financial_year              VARCHAR(12) NOT NULL DEFAULT '2026-27',
    invoice_prefix              VARCHAR(20) NOT NULL DEFAULT 'SB-',
    bill_of_supply_prefix       VARCHAR(20) NOT NULL DEFAULT 'BOS-',
    credit_note_prefix          VARCHAR(20) NOT NULL DEFAULT 'CN-',
    debit_note_prefix           VARCHAR(20) NOT NULL DEFAULT 'DN-',
    proforma_prefix             VARCHAR(20) NOT NULL DEFAULT 'PI-',
    receipt_prefix              VARCHAR(20) NOT NULL DEFAULT 'RCP-',
    default_terms               TEXT,
    default_low_stock_threshold INT NOT NULL DEFAULT 10,
    next_invoice_seq            INT NOT NULL DEFAULT 1,
    next_bos_seq                INT NOT NULL DEFAULT 1,
    next_cn_seq                 INT NOT NULL DEFAULT 1,
    next_dn_seq                 INT NOT NULL DEFAULT 1,
    next_pi_seq                 INT NOT NULL DEFAULT 1,
    next_receipt_seq            INT NOT NULL DEFAULT 1,
    apply_round_off             TINYINT(1) NOT NULL DEFAULT 1,
    allow_negative_stock        TINYINT(1) NOT NULL DEFAULT 0,
    updated_at                  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT fk_settings_business FOREIGN KEY (business_id) REFERENCES businesses (business_id)
        ON DELETE RESTRICT ON UPDATE CASCADE
) ENGINE=InnoDB;

INSERT INTO business_settings (
    business_id, business_name, address, phone, email, state, state_code,
    default_terms
)
VALUES (
    1, 'SmartBill Retail Store', '123 Market Road, City Center',
    '+91 98765 43210', 'billing@smartbill.local', 'Maharashtra', '27',
    '1. Goods once sold will not be taken back without a valid invoice.\n2. All disputes are subject to local jurisdiction.\n3. Thank you for your business!'
)
ON DUPLICATE KEY UPDATE business_id = business_id;

-- ----------------------------------------------------------------------------
-- 3. users: Role-based desktop/API accounts (scrypt hashed passwords)
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS users (
    user_id       INT AUTO_INCREMENT PRIMARY KEY,
    business_id   INT NOT NULL,
    username      VARCHAR(80) NOT NULL,
    full_name     VARCHAR(120) NOT NULL,
    password_hash VARCHAR(255) NOT NULL,
    role          ENUM('OWNER', 'STAFF', 'ACCOUNTANT') NOT NULL DEFAULT 'STAFF',
    is_active     TINYINT(1) NOT NULL DEFAULT 1,
    last_login_at DATETIME NULL,
    created_at    DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY uq_users_username (username),
    INDEX idx_users_business (business_id),
    CONSTRAINT fk_users_business FOREIGN KEY (business_id) REFERENCES businesses (business_id)
        ON DELETE RESTRICT ON UPDATE CASCADE
) ENGINE=InnoDB;

-- ----------------------------------------------------------------------------
-- 4. whatsapp_authorized_numbers: Verified E.164 sender -> business mapping
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS whatsapp_authorized_numbers (
    auth_id      INT AUTO_INCREMENT PRIMARY KEY,
    business_id  INT NOT NULL,
    phone_e164   VARCHAR(25) NOT NULL,
    label        VARCHAR(120) NOT NULL,
    role         ENUM('OWNER', 'MANAGER', 'BILLER') NOT NULL DEFAULT 'OWNER',
    is_active    TINYINT(1) NOT NULL DEFAULT 1,
    approved_by  VARCHAR(120),
    created_at   DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY uq_wa_phone_business (phone_e164),
    INDEX idx_wa_business (business_id),
    CONSTRAINT fk_wa_auth_business FOREIGN KEY (business_id) REFERENCES businesses (business_id)
        ON DELETE RESTRICT ON UPDATE CASCADE
) ENGINE=InnoDB;

-- ----------------------------------------------------------------------------
-- 5. suppliers: Vendor directory linked to products and stock purchases
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS suppliers (
    supplier_id    INT AUTO_INCREMENT PRIMARY KEY,
    business_id    INT NOT NULL DEFAULT 1,
    supplier_code  VARCHAR(30) NOT NULL,
    supplier_name  VARCHAR(150) NOT NULL,
    contact_person VARCHAR(120),
    phone          VARCHAR(30),
    email          VARCHAR(120),
    address        TEXT,
    gstin          VARCHAR(20),
    state          VARCHAR(60),
    state_code     VARCHAR(4),
    category       VARCHAR(80) DEFAULT 'General',
    is_active      TINYINT(1) NOT NULL DEFAULT 1,
    created_at     DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at     DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    UNIQUE KEY uq_supplier_biz_code (business_id, supplier_code),
    INDEX idx_supplier_biz_name (business_id, supplier_name),
    CONSTRAINT fk_suppliers_business FOREIGN KEY (business_id) REFERENCES businesses (business_id)
        ON DELETE RESTRICT ON UPDATE CASCADE
) ENGINE=InnoDB;

-- ----------------------------------------------------------------------------
-- 6. products: Multi-business inventory master with HSN/SAC, UOM, Cess, barcode
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS products (
    product_id          INT AUTO_INCREMENT PRIMARY KEY,
    business_id         INT NOT NULL DEFAULT 1,
    supplier_id         INT NULL,
    product_code        VARCHAR(30) NOT NULL,
    product_name        VARCHAR(150) NOT NULL,
    category            VARCHAR(80) NOT NULL DEFAULT 'General',
    description         TEXT,
    hsn_sac             VARCHAR(20),
    barcode             VARCHAR(64),
    unit                VARCHAR(20) NOT NULL DEFAULT 'PCS',
    purchase_price      DECIMAL(12, 2) NOT NULL DEFAULT 0.00,
    selling_price       DECIMAL(12, 2) NOT NULL DEFAULT 0.00,
    gst_rate            DECIMAL(5, 2) NOT NULL DEFAULT 0.00,
    cess_rate           DECIMAL(5, 2) NOT NULL DEFAULT 0.00,
    is_exempt           TINYINT(1) NOT NULL DEFAULT 0,
    quantity            INT NOT NULL DEFAULT 0,
    min_stock_threshold INT NOT NULL DEFAULT 10,
    is_active           TINYINT(1) NOT NULL DEFAULT 1,
    date_added          DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at          DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    UNIQUE KEY uq_products_biz_code (business_id, product_code),
    INDEX idx_products_biz_name (business_id, product_name),
    INDEX idx_products_biz_cat (business_id, category),
    INDEX idx_products_barcode (business_id, barcode),
    INDEX idx_products_supplier (supplier_id),
    CONSTRAINT fk_products_business FOREIGN KEY (business_id) REFERENCES businesses (business_id)
        ON DELETE RESTRICT ON UPDATE CASCADE,
    CONSTRAINT fk_products_supplier FOREIGN KEY (supplier_id) REFERENCES suppliers (supplier_id)
        ON DELETE SET NULL ON UPDATE CASCADE,
    CONSTRAINT chk_products_prices CHECK (purchase_price >= 0 AND selling_price >= 0),
    CONSTRAINT chk_products_tax CHECK (gst_rate >= 0 AND gst_rate <= 100 AND cess_rate >= 0)
) ENGINE=InnoDB;

-- ----------------------------------------------------------------------------
-- 7. inventory_movements: Immutable ledger of every stock change
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS inventory_movements (
    movement_id     INT AUTO_INCREMENT PRIMARY KEY,
    business_id     INT NOT NULL DEFAULT 1,
    product_id      INT NOT NULL,
    supplier_id     INT NULL,
    movement_type   ENUM('OPENING', 'PURCHASE', 'SALE', 'ADJUSTMENT', 'VOID_RESTORE', 'CREDIT_NOTE_RETURN') NOT NULL,
    quantity_change INT NOT NULL,
    quantity_before INT NOT NULL,
    quantity_after  INT NOT NULL,
    unit_cost       DECIMAL(12, 2) NULL,
    reference_type  VARCHAR(40),
    reference_id    INT NULL,
    reason          VARCHAR(255) NOT NULL,
    created_by      VARCHAR(100) DEFAULT 'desktop',
    created_at      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_mov_biz_prod (business_id, product_id),
    INDEX idx_mov_date (created_at),
    CONSTRAINT fk_mov_business FOREIGN KEY (business_id) REFERENCES businesses (business_id)
        ON DELETE RESTRICT ON UPDATE CASCADE,
    CONSTRAINT fk_mov_product FOREIGN KEY (product_id) REFERENCES products (product_id)
        ON DELETE RESTRICT ON UPDATE CASCADE,
    CONSTRAINT fk_mov_supplier FOREIGN KEY (supplier_id) REFERENCES suppliers (supplier_id)
        ON DELETE SET NULL ON UPDATE CASCADE
) ENGINE=InnoDB;

-- ----------------------------------------------------------------------------
-- 8. customers: Business-scoped customer directory
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS customers (
    customer_id       INT AUTO_INCREMENT PRIMARY KEY,
    business_id       INT NOT NULL DEFAULT 1,
    customer_code     VARCHAR(30) NOT NULL,
    customer_name     VARCHAR(150) NOT NULL,
    customer_type     ENUM('B2C', 'B2B', 'Walk-in', 'Wholesale') NOT NULL DEFAULT 'B2C',
    phone             VARCHAR(30),
    email             VARCHAR(120),
    address           TEXT,
    shipping_address  TEXT,
    state             VARCHAR(60),
    state_code        VARCHAR(4),
    gstin             VARCHAR(20),
    opening_balance   DECIMAL(14, 2) NOT NULL DEFAULT 0.00,
    is_active         TINYINT(1) NOT NULL DEFAULT 1,
    registration_date DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at        DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    UNIQUE KEY uq_customers_biz_code (business_id, customer_code),
    INDEX idx_customers_biz_name (business_id, customer_name),
    INDEX idx_customers_phone (business_id, phone),
    CONSTRAINT fk_customers_business FOREIGN KEY (business_id) REFERENCES businesses (business_id)
        ON DELETE RESTRICT ON UPDATE CASCADE
) ENGINE=InnoDB;

-- ----------------------------------------------------------------------------
-- 9. invoices: All GST business documents with historical snapshots
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS invoices (
    invoice_id           INT AUTO_INCREMENT PRIMARY KEY,
    business_id          INT NOT NULL DEFAULT 1,
    document_type        ENUM('TAX_INVOICE', 'BILL_OF_SUPPLY', 'CREDIT_NOTE', 'DEBIT_NOTE', 'PROFORMA_INVOICE') NOT NULL DEFAULT 'TAX_INVOICE',
    invoice_number       VARCHAR(50) NOT NULL,
    financial_year       VARCHAR(12) NOT NULL DEFAULT '2026-27',
    related_invoice_id   INT NULL,
    customer_id          INT NULL,
    customer_name        VARCHAR(150) NOT NULL,
    customer_phone       VARCHAR(30),
    customer_email       VARCHAR(120),
    customer_address     TEXT,
    shipping_address     TEXT,
    customer_state       VARCHAR(60),
    customer_state_code  VARCHAR(4),
    customer_gstin       VARCHAR(20),
    is_walk_in           TINYINT(1) NOT NULL DEFAULT 0,
    invoice_date         DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    business_state       VARCHAR(60) NOT NULL,
    business_state_code  VARCHAR(4) NOT NULL DEFAULT '27',
    business_gstin       VARCHAR(20),
    place_of_supply      VARCHAR(60),
    place_of_supply_code VARCHAR(4),
    reverse_charge       TINYINT(1) NOT NULL DEFAULT 0,
    tax_type             ENUM('INTRA_STATE', 'INTER_STATE', 'EXEMPT_NO_TAX') NOT NULL DEFAULT 'INTRA_STATE',
    subtotal             DECIMAL(14, 2) NOT NULL DEFAULT 0.00,
    discount_percent     DECIMAL(5, 2) NOT NULL DEFAULT 0.00,
    discount_amount      DECIMAL(14, 2) NOT NULL DEFAULT 0.00,
    taxable_amount       DECIMAL(14, 2) NOT NULL DEFAULT 0.00,
    cgst_total           DECIMAL(14, 2) NOT NULL DEFAULT 0.00,
    sgst_total           DECIMAL(14, 2) NOT NULL DEFAULT 0.00,
    igst_total           DECIMAL(14, 2) NOT NULL DEFAULT 0.00,
    cess_total           DECIMAL(14, 2) NOT NULL DEFAULT 0.00,
    tax_total            DECIMAL(14, 2) NOT NULL DEFAULT 0.00,
    round_off            DECIMAL(6, 2) NOT NULL DEFAULT 0.00,
    grand_total          DECIMAL(14, 2) NOT NULL DEFAULT 0.00,
    amount_paid          DECIMAL(14, 2) NOT NULL DEFAULT 0.00,
    balance_due          DECIMAL(14, 2) NOT NULL DEFAULT 0.00,
    payment_method       ENUM('Cash', 'UPI', 'Card', 'Bank Transfer', 'Cheque', 'Other') NOT NULL DEFAULT 'Cash',
    payment_status       ENUM('Paid', 'Pending', 'Partially Paid') NOT NULL DEFAULT 'Paid',
    status               ENUM('ACTIVE', 'VOIDED') NOT NULL DEFAULT 'ACTIVE',
    source               ENUM('DESKTOP', 'WHATSAPP_AI') NOT NULL DEFAULT 'DESKTOP',
    void_reason          VARCHAR(255),
    voided_at            DATETIME NULL,
    notes                TEXT,
    terms_and_conditions TEXT,
    pdf_path             VARCHAR(255),
    created_by           VARCHAR(100) DEFAULT 'desktop',
    created_at           DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY uq_invoices_biz_num (business_id, invoice_number),
    INDEX idx_invoices_biz_date (business_id, invoice_date),
    INDEX idx_invoices_biz_doc_type (business_id, document_type),
    INDEX idx_invoices_customer (customer_id),
    INDEX idx_invoices_status (business_id, status),
    INDEX idx_invoices_related (related_invoice_id),
    CONSTRAINT fk_invoices_business FOREIGN KEY (business_id) REFERENCES businesses (business_id)
        ON DELETE RESTRICT ON UPDATE CASCADE,
    CONSTRAINT fk_invoices_customer FOREIGN KEY (customer_id) REFERENCES customers (customer_id)
        ON DELETE SET NULL ON UPDATE CASCADE,
    CONSTRAINT fk_invoices_related FOREIGN KEY (related_invoice_id) REFERENCES invoices (invoice_id)
        ON DELETE SET NULL ON UPDATE CASCADE
) ENGINE=InnoDB;

-- ----------------------------------------------------------------------------
-- 10. invoice_items: Immutable historical line snapshots
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS invoice_items (
    item_id               INT AUTO_INCREMENT PRIMARY KEY,
    invoice_id            INT NOT NULL,
    product_id            INT NULL,
    product_code_snapshot VARCHAR(30) NOT NULL,
    product_name_snapshot VARCHAR(150) NOT NULL,
    category_snapshot     VARCHAR(80) NOT NULL,
    hsn_sac_snapshot      VARCHAR(20),
    unit_snapshot         VARCHAR(20) DEFAULT 'PCS',
    description_snapshot  TEXT,
    is_exempt             TINYINT(1) NOT NULL DEFAULT 0,
    quantity              INT NOT NULL,
    unit_price            DECIMAL(12, 2) NOT NULL,
    line_subtotal         DECIMAL(14, 2) NOT NULL,
    discount_amount       DECIMAL(14, 2) NOT NULL DEFAULT 0.00,
    taxable_value         DECIMAL(14, 2) NOT NULL,
    gst_rate              DECIMAL(5, 2) NOT NULL DEFAULT 0.00,
    cgst_rate             DECIMAL(5, 2) NOT NULL DEFAULT 0.00,
    sgst_rate             DECIMAL(5, 2) NOT NULL DEFAULT 0.00,
    igst_rate             DECIMAL(5, 2) NOT NULL DEFAULT 0.00,
    cess_rate             DECIMAL(5, 2) NOT NULL DEFAULT 0.00,
    cgst_amount           DECIMAL(14, 2) NOT NULL DEFAULT 0.00,
    sgst_amount           DECIMAL(14, 2) NOT NULL DEFAULT 0.00,
    igst_amount           DECIMAL(14, 2) NOT NULL DEFAULT 0.00,
    cess_amount           DECIMAL(14, 2) NOT NULL DEFAULT 0.00,
    line_tax_total        DECIMAL(14, 2) NOT NULL DEFAULT 0.00,
    line_total            DECIMAL(14, 2) NOT NULL,
    INDEX idx_items_invoice (invoice_id),
    INDEX idx_items_product (product_id),
    CONSTRAINT fk_items_invoice FOREIGN KEY (invoice_id) REFERENCES invoices (invoice_id)
        ON DELETE RESTRICT ON UPDATE CASCADE,
    CONSTRAINT fk_items_product FOREIGN KEY (product_id) REFERENCES products (product_id)
        ON DELETE SET NULL ON UPDATE CASCADE,
    CONSTRAINT chk_items_qty CHECK (quantity > 0)
) ENGINE=InnoDB;

-- ----------------------------------------------------------------------------
-- 11. payments: Cash-flow receipts and refunds
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS payments (
    payment_id      INT AUTO_INCREMENT PRIMARY KEY,
    business_id     INT NOT NULL DEFAULT 1,
    receipt_number  VARCHAR(50) NOT NULL,
    invoice_id      INT NOT NULL,
    entry_type      ENUM('PAYMENT', 'REFUND') NOT NULL DEFAULT 'PAYMENT',
    payment_date    DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    amount_received DECIMAL(14, 2) NOT NULL,
    payment_method  ENUM('Cash', 'UPI', 'Card', 'Bank Transfer', 'Cheque', 'Other') NOT NULL DEFAULT 'Cash',
    reference_note  VARCHAR(255),
    is_voided       TINYINT(1) NOT NULL DEFAULT 0,
    created_by      VARCHAR(100) DEFAULT 'desktop',
    created_at      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY uq_payments_biz_receipt (business_id, receipt_number),
    INDEX idx_payments_invoice (invoice_id),
    INDEX idx_payments_biz_date (business_id, payment_date),
    CONSTRAINT fk_payments_business FOREIGN KEY (business_id) REFERENCES businesses (business_id)
        ON DELETE RESTRICT ON UPDATE CASCADE,
    CONSTRAINT fk_payments_invoice FOREIGN KEY (invoice_id) REFERENCES invoices (invoice_id)
        ON DELETE RESTRICT ON UPDATE CASCADE,
    CONSTRAINT chk_payments_amount CHECK (amount_received > 0)
) ENGINE=InnoDB;

-- ----------------------------------------------------------------------------
-- 12. document_files: Registry of every generated PDF document
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS document_files (
    document_id    INT AUTO_INCREMENT PRIMARY KEY,
    business_id    INT NOT NULL DEFAULT 1,
    invoice_id     INT NULL,
    payment_id     INT NULL,
    invoice_number VARCHAR(50),
    document_type  VARCHAR(40) NOT NULL,
    paper_size     VARCHAR(20) DEFAULT 'A4',
    copy_label     VARCHAR(60),
    file_path      VARCHAR(300) NOT NULL,
    file_size      BIGINT DEFAULT 0,
    created_at     DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_docs_biz_inv (business_id, invoice_id),
    CONSTRAINT fk_docs_business FOREIGN KEY (business_id) REFERENCES businesses (business_id)
        ON DELETE RESTRICT ON UPDATE CASCADE
) ENGINE=InnoDB;

-- ----------------------------------------------------------------------------
-- 13. einvoice_records: Genuine IRP responses only (never fabricated)
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS einvoice_records (
    einvoice_id       INT AUTO_INCREMENT PRIMARY KEY,
    business_id       INT NOT NULL DEFAULT 1,
    invoice_id        INT NOT NULL,
    irp_provider      VARCHAR(100),
    irn               VARCHAR(100),
    ack_no            VARCHAR(80),
    ack_date          DATETIME NULL,
    signed_qr_code    TEXT,
    status            ENUM('NOT_APPLICABLE', 'PENDING_SUBMISSION', 'REGISTERED', 'CANCELLED', 'FAILED') NOT NULL DEFAULT 'PENDING_SUBMISSION',
    error_message     TEXT,
    irp_response_json LONGTEXT,
    updated_at        DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    UNIQUE KEY uq_einvoice_invoice (invoice_id),
    INDEX idx_einvoice_irn (irn),
    CONSTRAINT fk_einvoice_business FOREIGN KEY (business_id) REFERENCES businesses (business_id)
        ON DELETE RESTRICT ON UPDATE CASCADE,
    CONSTRAINT fk_einvoice_invoice FOREIGN KEY (invoice_id) REFERENCES invoices (invoice_id)
        ON DELETE RESTRICT ON UPDATE CASCADE
) ENGINE=InnoDB;

-- ----------------------------------------------------------------------------
-- 14. whatsapp_messages: Webhook idempotency & audit metadata
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS whatsapp_messages (
    id              BIGINT AUTO_INCREMENT PRIMARY KEY,
    meta_message_id VARCHAR(128) NOT NULL,
    business_id     INT NULL,
    sender_phone    VARCHAR(25) NOT NULL,
    direction       ENUM('INBOUND', 'OUTBOUND') NOT NULL DEFAULT 'INBOUND',
    message_type    VARCHAR(30) DEFAULT 'text',
    status          VARCHAR(40) DEFAULT 'RECEIVED',
    summary_text    VARCHAR(500),
    error_text      TEXT,
    created_at      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY uq_wa_meta_msg_id (meta_message_id),
    INDEX idx_wa_msg_biz (business_id, created_at)
) ENGINE=InnoDB;

-- ----------------------------------------------------------------------------
-- 15. whatsapp_sessions: Expiring two-step invoice confirmation drafts
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS whatsapp_sessions (
    session_id          INT AUTO_INCREMENT PRIMARY KEY,
    business_id         INT NOT NULL,
    sender_phone        VARCHAR(25) NOT NULL,
    status              ENUM('AWAITING_INFO', 'AWAITING_CONFIRMATION', 'CONFIRMED', 'CANCELLED', 'EXPIRED') NOT NULL DEFAULT 'AWAITING_INFO',
    draft_json          LONGTEXT NOT NULL,
    preview_text        TEXT,
    created_invoice_id  INT NULL,
    idempotency_key     VARCHAR(100),
    expires_at          DATETIME NOT NULL,
    created_at          DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at          DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    UNIQUE KEY uq_wa_session_idem (idempotency_key),
    INDEX idx_wa_sess_lookup (business_id, sender_phone, status),
    CONSTRAINT fk_wa_sess_business FOREIGN KEY (business_id) REFERENCES businesses (business_id)
        ON DELETE RESTRICT ON UPDATE CASCADE
) ENGINE=InnoDB;

-- ----------------------------------------------------------------------------
-- 16. audit_logs: Immutable record of critical business actions
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS audit_logs (
    log_id       BIGINT AUTO_INCREMENT PRIMARY KEY,
    business_id  INT NOT NULL DEFAULT 1,
    actor        VARCHAR(120) NOT NULL DEFAULT 'desktop',
    action       VARCHAR(80) NOT NULL,
    entity_type  VARCHAR(50) NOT NULL,
    entity_id    VARCHAR(60),
    details      TEXT,
    created_at   DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_audit_biz_date (business_id, created_at),
    INDEX idx_audit_action (action)
) ENGINE=InnoDB;

-- ----------------------------------------------------------------------------
-- 17. backup_history: Verified database & document backup log
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS backup_history (
    backup_id    INT AUTO_INCREMENT PRIMARY KEY,
    business_id  INT NULL,
    backup_type  ENUM('MANUAL', 'SCHEDULED') NOT NULL DEFAULT 'MANUAL',
    file_path    VARCHAR(300) NOT NULL,
    size_bytes   BIGINT NOT NULL DEFAULT 0,
    sha256_hash  VARCHAR(64) NOT NULL,
    status       ENUM('VERIFIED', 'FAILED') NOT NULL DEFAULT 'VERIFIED',
    notes        VARCHAR(255),
    created_at   DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB;

INSERT INTO schema_migrations (migration_id, description)
VALUES ('002_smartbill_ai_schema', 'SmartBill AI full multi-business GST & WhatsApp schema')
ON DUPLICATE KEY UPDATE migration_id = migration_id;
