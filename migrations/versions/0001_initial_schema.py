"""initial schema"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = '0001'
down_revision = None
branch_labels = None
depends_on = None

ACCOUNTS = [
    ("111005", "Bancos moneda nacional", "DEBITO"),
    ("137010", "Préstamos a particulares con garantía personal", "DEBITO"),
    ("13451001", "Intereses corrientes por cobrar", "DEBITO"),
    ("13451002", "Intereses de mora por cobrar", "DEBITO"),
    ("138095", "Costas judiciales por cobrar", "DEBITO"),
    ("281505", "Seguros recaudados para terceros", "CREDITO"),
    ("41502001", "Ingresos por intereses corrientes", "CREDITO"),
    ("41502002", "Ingresos por intereses de mora", "CREDITO"),
    ("429505", "Aprovechamientos y otros cobros", "CREDITO"),
]

ENUM_TYPES = [
    "account_nature",
    "accrual_kind",
    "allocation_concept",
    "amortization_type",
    "document_type",
    "entry_type",
    "installment_status",
    "loan_status",
    "payment_method",
    "payment_status",
    "rate_type",
    "risk_category",
]

USURY_NO_OVERLAP = """
ALTER TABLE usury_rates ADD CONSTRAINT ex_usury_rates_no_overlap
    EXCLUDE USING gist (daterange(valid_from, valid_to, '[]') WITH &&)
"""

BALANCE_FUNCTION = """
CREATE FUNCTION check_entry_balance() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    v_difference numeric;
    v_reversed_id bigint;
    v_reversed_difference numeric;
BEGIN
    SELECT COALESCE(SUM(debit - credit), 0) INTO v_difference
    FROM journal_lines WHERE entry_id = NEW.entry_id;
    IF v_difference = 0 THEN
        RETURN NULL;
    END IF;

    SELECT reverses_entry_id INTO v_reversed_id FROM journal_entries WHERE id = NEW.entry_id;
    IF v_reversed_id IS NOT NULL THEN
        SELECT COALESCE(SUM(debit - credit), 0) INTO v_reversed_difference
        FROM journal_lines WHERE entry_id = v_reversed_id;
        IF v_difference + v_reversed_difference = 0 THEN
            RETURN NULL;
        END IF;
    END IF;

    RAISE EXCEPTION 'journal entry % is unbalanced by %', NEW.entry_id, v_difference
        USING ERRCODE = 'check_violation';
END;
$$
"""

BALANCE_TRIGGER = """
CREATE CONSTRAINT TRIGGER trg_journal_lines_balance
    AFTER INSERT ON journal_lines
    DEFERRABLE INITIALLY DEFERRED
    FOR EACH ROW EXECUTE FUNCTION check_entry_balance()
"""

IMMUTABLE_FUNCTION = """
CREATE FUNCTION forbid_change() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION '% on % is not allowed, post a reversal instead', TG_OP, TG_TABLE_NAME
        USING ERRCODE = 'restrict_violation';
END;
$$
"""

IMMUTABLE_TABLES = ["journal_entries", "journal_lines", "audit_log"]


def upgrade():
    accounts = op.create_table('accounts',
    sa.Column('code', sa.String(length=10), nullable=False),
    sa.Column('name', sa.String(length=120), nullable=False),
    sa.Column('nature', sa.Enum('DEBITO', 'CREDITO', name='account_nature'), nullable=False),
    sa.PrimaryKeyConstraint('code', name=op.f('pk_accounts')),
    comment='Cuentas PUC usadas por el sistema'
    )
    op.bulk_insert(accounts, [dict(zip(("code", "name", "nature"), row)) for row in ACCOUNTS])
    op.create_table('audit_log',
    sa.Column('id', sa.BigInteger(), sa.Identity(always=False), nullable=False),
    sa.Column('occurred_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('actor', sa.String(length=60), nullable=False),
    sa.Column('action', sa.String(length=60), nullable=False),
    sa.Column('entity', sa.String(length=40), nullable=False),
    sa.Column('entity_id', sa.BigInteger(), nullable=False),
    sa.Column('before', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('after', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('reason', sa.String(length=200), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_audit_log')),
    comment='Bitácora inmutable de correcciones de datos'
    )
    op.create_index('ix_audit_log_entity', 'audit_log', ['entity', 'entity_id'], unique=False)
    op.create_table('clients',
    sa.Column('id', sa.BigInteger(), sa.Identity(always=False), nullable=False),
    sa.Column('document_type', sa.Enum('CC', 'CE', 'NIT', 'PASAPORTE', name='document_type'), nullable=False, comment='CC, CE, NIT o pasaporte'),
    sa.Column('document_number', sa.String(length=20), nullable=False),
    sa.Column('first_name', sa.String(length=80), nullable=False),
    sa.Column('last_name', sa.String(length=80), nullable=False),
    sa.Column('birth_date', sa.Date(), nullable=True),
    sa.Column('email', sa.String(length=120), nullable=True),
    sa.Column('phone', sa.String(length=20), nullable=True),
    sa.Column('city', sa.String(length=80), nullable=False),
    sa.Column('credit_score', sa.SmallInteger(), nullable=False, comment='Puntaje de la central de riesgo (150 a 950)'),
    sa.Column('risk_category', sa.Enum('A', 'B', 'C', 'D', 'E', name='risk_category'), server_default='A', nullable=False, comment='Calificación de cartera (A a E) según días de mora'),
    sa.Column('monthly_income', sa.Numeric(precision=18, scale=2), nullable=False),
    sa.Column('monthly_obligations', sa.Numeric(precision=18, scale=2), server_default='0', nullable=False, comment='Cuotas declaradas en otras entidades'),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint('credit_score BETWEEN 150 AND 950', name=op.f('ck_clients_credit_score')),
    sa.CheckConstraint('monthly_income >= 0', name=op.f('ck_clients_monthly_income')),
    sa.CheckConstraint('monthly_obligations >= 0', name=op.f('ck_clients_monthly_obligations')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_clients')),
    sa.UniqueConstraint('document_type', 'document_number', name='uq_clients_document'),
    comment='Clientes y datos para evaluar su capacidad de pago'
    )
    op.create_table('usury_rates',
    sa.Column('id', sa.BigInteger(), sa.Identity(always=False), nullable=False),
    sa.Column('valid_from', sa.Date(), nullable=False),
    sa.Column('valid_to', sa.Date(), nullable=False),
    sa.Column('rate_percent', sa.Numeric(precision=9, scale=6), nullable=False),
    sa.Column('source', sa.String(length=120), nullable=False),
    sa.CheckConstraint('rate_percent > 0', name=op.f('ck_usury_rates_rate_percent')),
    sa.CheckConstraint('valid_to >= valid_from', name=op.f('ck_usury_rates_validity')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_usury_rates')),
    comment='Tasa de usura (EA) por vigencia, certificada por la Superfinanciera'
    )
    op.create_table('loans',
    sa.Column('id', sa.BigInteger(), sa.Identity(always=False), nullable=False),
    sa.Column('client_id', sa.BigInteger(), nullable=False),
    sa.Column('requested_amount', sa.Numeric(precision=18, scale=2), nullable=False),
    sa.Column('approved_amount', sa.Numeric(precision=18, scale=2), nullable=False),
    sa.Column('rate_type', sa.Enum('EA', 'NMV', name='rate_type'), nullable=False),
    sa.Column('rate_percent', sa.Numeric(precision=9, scale=6), nullable=False, comment='Tasa anual en porcentaje, EA o NMV según rate_type'),
    sa.Column('term_months', sa.SmallInteger(), nullable=False),
    sa.Column('amortization_type', sa.Enum('CUOTA_FIJA', 'ABONO_CONSTANTE', name='amortization_type'), nullable=False),
    sa.Column('insurance_rate_percent', sa.Numeric(precision=9, scale=6), server_default='0', nullable=False, comment='Seguro de vida mensual sobre saldo, en porcentaje'),
    sa.Column('status', sa.Enum('RADICADO', 'APROBADO', 'DESEMBOLSADO', 'AL_DIA', 'EN_MORA', 'REESTRUCTURADO', 'CASTIGADO', 'PAGADO', name='loan_status'), nullable=False, comment='Estado del ciclo de vida del crédito'),
    sa.Column('disbursement_date', sa.Date(), nullable=False),
    sa.Column('outstanding_principal', sa.Numeric(precision=18, scale=2), nullable=False, comment='Saldo de capital, se concilia contra los pagos aplicados y la contabilidad'),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint('approved_amount > 0', name=op.f('ck_loans_approved_amount')),
    sa.CheckConstraint('insurance_rate_percent >= 0', name=op.f('ck_loans_insurance_rate_percent')),
    sa.CheckConstraint('outstanding_principal >= 0', name=op.f('ck_loans_outstanding_principal')),
    sa.CheckConstraint('rate_percent >= 0', name=op.f('ck_loans_rate_percent')),
    sa.CheckConstraint('requested_amount > 0', name=op.f('ck_loans_requested_amount')),
    sa.CheckConstraint('term_months BETWEEN 1 AND 360', name=op.f('ck_loans_term_months')),
    sa.ForeignKeyConstraint(['client_id'], ['clients.id'], name=op.f('fk_loans_client_id')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_loans')),
    comment='Créditos de consumo'
    )
    op.create_index('ix_loans_client_id', 'loans', ['client_id'], unique=False)
    op.create_index('ix_loans_status', 'loans', ['status'], unique=False)
    op.create_table('installments',
    sa.Column('id', sa.BigInteger(), sa.Identity(always=False), nullable=False),
    sa.Column('loan_id', sa.BigInteger(), nullable=False),
    sa.Column('number', sa.SmallInteger(), nullable=False),
    sa.Column('due_date', sa.Date(), nullable=False),
    sa.Column('principal', sa.Numeric(precision=18, scale=2), nullable=False),
    sa.Column('interest', sa.Numeric(precision=18, scale=2), nullable=False),
    sa.Column('insurance', sa.Numeric(precision=18, scale=2), server_default='0', nullable=False),
    sa.Column('other_charges', sa.Numeric(precision=18, scale=2), server_default='0', nullable=False),
    sa.Column('total', sa.Numeric(precision=18, scale=2), sa.Computed('principal + interest + insurance + other_charges', persisted=True), nullable=False),
    sa.Column('closing_balance', sa.Numeric(precision=18, scale=2), nullable=False, comment='Saldo de capital después de pagar la cuota'),
    sa.Column('principal_paid', sa.Numeric(precision=18, scale=2), server_default='0', nullable=False),
    sa.Column('interest_paid', sa.Numeric(precision=18, scale=2), server_default='0', nullable=False),
    sa.Column('insurance_paid', sa.Numeric(precision=18, scale=2), server_default='0', nullable=False),
    sa.Column('other_paid', sa.Numeric(precision=18, scale=2), server_default='0', nullable=False),
    sa.Column('late_interest_paid', sa.Numeric(precision=18, scale=2), server_default='0', nullable=False),
    sa.Column('status', sa.Enum('PENDIENTE', 'PARCIAL', 'PAGADA', name='installment_status'), server_default='PENDIENTE', nullable=False),
    sa.Column('paid_on', sa.Date(), nullable=True),
    sa.CheckConstraint('insurance_paid BETWEEN 0 AND insurance', name=op.f('ck_installments_insurance_paid')),
    sa.CheckConstraint('interest_paid BETWEEN 0 AND interest', name=op.f('ck_installments_interest_paid')),
    sa.CheckConstraint('late_interest_paid >= 0', name=op.f('ck_installments_late_interest_paid')),
    sa.CheckConstraint('number > 0', name=op.f('ck_installments_number')),
    sa.CheckConstraint('other_paid BETWEEN 0 AND other_charges', name=op.f('ck_installments_other_paid')),
    sa.CheckConstraint('principal >= 0 AND interest >= 0 AND insurance >= 0 AND other_charges >= 0', name=op.f('ck_installments_amounts')),
    sa.CheckConstraint('principal_paid BETWEEN 0 AND principal', name=op.f('ck_installments_principal_paid')),
    sa.ForeignKeyConstraint(['loan_id'], ['loans.id'], name=op.f('fk_installments_loan_id')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_installments')),
    sa.UniqueConstraint('loan_id', 'number', name='uq_installments_loan_number'),
    comment='Plan de pagos (tabla de amortización)'
    )
    op.create_index('ix_installments_due_pending', 'installments', ['due_date'], unique=False, postgresql_where=sa.text("status <> 'PAGADA'"))
    op.create_table('legal_costs',
    sa.Column('id', sa.BigInteger(), sa.Identity(always=False), nullable=False),
    sa.Column('loan_id', sa.BigInteger(), nullable=False),
    sa.Column('description', sa.String(length=200), nullable=False),
    sa.Column('amount', sa.Numeric(precision=18, scale=2), nullable=False),
    sa.Column('amount_paid', sa.Numeric(precision=18, scale=2), server_default='0', nullable=False),
    sa.Column('incurred_on', sa.Date(), nullable=False),
    sa.CheckConstraint('amount > 0', name=op.f('ck_legal_costs_amount')),
    sa.CheckConstraint('amount_paid BETWEEN 0 AND amount', name=op.f('ck_legal_costs_amount_paid')),
    sa.ForeignKeyConstraint(['loan_id'], ['loans.id'], name=op.f('fk_legal_costs_loan_id')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_legal_costs')),
    comment='Costas judiciales cargadas al crédito'
    )
    op.create_index('ix_legal_costs_loan_id', 'legal_costs', ['loan_id'], unique=False)
    op.create_table('payments',
    sa.Column('id', sa.BigInteger(), sa.Identity(always=False), nullable=False),
    sa.Column('loan_id', sa.BigInteger(), nullable=False),
    sa.Column('payment_date', sa.Date(), nullable=False),
    sa.Column('received_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('amount', sa.Numeric(precision=18, scale=2), nullable=False),
    sa.Column('reference', sa.String(length=80), nullable=False, comment='Referencia de la pasarela o del banco'),
    sa.Column('method', sa.Enum('PSE', 'CONSIGNACION', 'DEBITO_AUTOMATICO', 'CORRESPONSAL', name='payment_method'), nullable=False),
    sa.Column('status', sa.Enum('APLICADO', 'ANULADO', name='payment_status'), server_default='APLICADO', nullable=False, comment='ANULADO cuando se corrige un pago duplicado'),
    sa.CheckConstraint('amount > 0', name=op.f('ck_payments_amount')),
    sa.ForeignKeyConstraint(['loan_id'], ['loans.id'], name=op.f('fk_payments_loan_id')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_payments')),
    comment='Pagos recibidos, method + reference garantiza idempotencia'
    )
    op.create_index('ix_payments_loan_date', 'payments', ['loan_id', 'payment_date'], unique=False)
    op.create_index('uq_payments_method_reference', 'payments', ['method', 'reference'], unique=True, postgresql_where=sa.text("status = 'APLICADO'"))
    op.create_table('journal_entries',
    sa.Column('id', sa.BigInteger(), sa.Identity(always=False), nullable=False),
    sa.Column('loan_id', sa.BigInteger(), nullable=False),
    sa.Column('payment_id', sa.BigInteger(), nullable=True),
    sa.Column('entry_type', sa.Enum('DESEMBOLSO', 'CAUSACION', 'RECAUDO', 'COSTAS', 'REVERSO', name='entry_type'), nullable=False),
    sa.Column('entry_date', sa.Date(), nullable=False),
    sa.Column('description', sa.String(length=200), nullable=False),
    sa.Column('reverses_entry_id', sa.BigInteger(), nullable=True, comment='Comprobante que este reverso anula'),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['loan_id'], ['loans.id'], name=op.f('fk_journal_entries_loan_id')),
    sa.ForeignKeyConstraint(['payment_id'], ['payments.id'], name=op.f('fk_journal_entries_payment_id')),
    sa.ForeignKeyConstraint(['reverses_entry_id'], ['journal_entries.id'], name=op.f('fk_journal_entries_reverses_entry_id')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_journal_entries')),
    sa.UniqueConstraint('reverses_entry_id', name='uq_journal_entries_reverses_entry_id'),
    comment='Comprobantes contables, no se editan ni se borran, se reversan'
    )
    op.create_index('ix_journal_entries_loan_id', 'journal_entries', ['loan_id'], unique=False)
    op.create_index('ix_journal_entries_payment_id', 'journal_entries', ['payment_id'], unique=False)
    op.create_table('payment_allocations',
    sa.Column('id', sa.BigInteger(), sa.Identity(always=False), nullable=False),
    sa.Column('payment_id', sa.BigInteger(), nullable=False),
    sa.Column('installment_id', sa.BigInteger(), nullable=True),
    sa.Column('legal_cost_id', sa.BigInteger(), nullable=True),
    sa.Column('concept', sa.Enum('COSTAS', 'SEGURO', 'OTROS', 'MORA', 'CORRIENTE', 'CAPITAL', 'ABONO_CAPITAL', name='allocation_concept'), nullable=False),
    sa.Column('amount', sa.Numeric(precision=18, scale=2), nullable=False),
    sa.CheckConstraint("(concept = 'COSTAS' AND legal_cost_id IS NOT NULL AND installment_id IS NULL) OR (concept = 'ABONO_CAPITAL' AND legal_cost_id IS NULL AND installment_id IS NULL) OR (concept NOT IN ('COSTAS', 'ABONO_CAPITAL') AND installment_id IS NOT NULL AND legal_cost_id IS NULL)", name=op.f('ck_payment_allocations_target')),
    sa.CheckConstraint('amount > 0', name=op.f('ck_payment_allocations_amount')),
    sa.ForeignKeyConstraint(['installment_id'], ['installments.id'], name=op.f('fk_payment_allocations_installment_id')),
    sa.ForeignKeyConstraint(['legal_cost_id'], ['legal_costs.id'], name=op.f('fk_payment_allocations_legal_cost_id')),
    sa.ForeignKeyConstraint(['payment_id'], ['payments.id'], name=op.f('fk_payment_allocations_payment_id')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_payment_allocations')),
    comment='Porción de cada pago aplicada a cada concepto'
    )
    op.create_index('ix_payment_allocations_installment_id', 'payment_allocations', ['installment_id'], unique=False)
    op.create_index('ix_payment_allocations_payment_id', 'payment_allocations', ['payment_id'], unique=False)
    op.create_table('interest_accruals',
    sa.Column('id', sa.BigInteger(), sa.Identity(always=False), nullable=False),
    sa.Column('installment_id', sa.BigInteger(), nullable=False),
    sa.Column('accrual_date', sa.Date(), nullable=False),
    sa.Column('kind', sa.Enum('CORRIENTE', 'CORRIENTE_ANTICIPADA', 'MORA', name='accrual_kind'), nullable=False),
    sa.Column('amount', sa.Numeric(precision=18, scale=2), nullable=False),
    sa.Column('journal_entry_id', sa.BigInteger(), nullable=False),
    sa.CheckConstraint('amount > 0', name=op.f('ck_interest_accruals_amount')),
    sa.ForeignKeyConstraint(['installment_id'], ['installments.id'], name=op.f('fk_interest_accruals_installment_id')),
    sa.ForeignKeyConstraint(['journal_entry_id'], ['journal_entries.id'], name=op.f('fk_interest_accruals_journal_entry_id')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_interest_accruals')),
    comment='Causación diaria de interés corriente y de mora'
    )
    op.create_index('ix_interest_accruals_installment_id', 'interest_accruals', ['installment_id'], unique=False)
    op.create_index('uq_interest_accruals_day', 'interest_accruals', ['installment_id', 'accrual_date', 'kind'], unique=True, postgresql_where=sa.text("kind <> 'CORRIENTE_ANTICIPADA'"))
    op.create_table('journal_lines',
    sa.Column('id', sa.BigInteger(), sa.Identity(always=False), nullable=False),
    sa.Column('entry_id', sa.BigInteger(), nullable=False),
    sa.Column('account_code', sa.String(length=10), nullable=False),
    sa.Column('debit', sa.Numeric(precision=18, scale=2), server_default='0', nullable=False),
    sa.Column('credit', sa.Numeric(precision=18, scale=2), server_default='0', nullable=False),
    sa.CheckConstraint('debit >= 0 AND credit >= 0 AND (debit > 0) <> (credit > 0)', name=op.f('ck_journal_lines_one_side')),
    sa.ForeignKeyConstraint(['account_code'], ['accounts.code'], name=op.f('fk_journal_lines_account_code')),
    sa.ForeignKeyConstraint(['entry_id'], ['journal_entries.id'], name=op.f('fk_journal_lines_entry_id')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_journal_lines')),
    comment='Movimientos de partida doble'
    )
    op.create_index('ix_journal_lines_account_code', 'journal_lines', ['account_code'], unique=False)
    op.create_index('ix_journal_lines_entry_id', 'journal_lines', ['entry_id'], unique=False)

    op.execute(USURY_NO_OVERLAP)
    op.execute(BALANCE_FUNCTION)
    op.execute(BALANCE_TRIGGER)
    op.execute(IMMUTABLE_FUNCTION)
    for table in IMMUTABLE_TABLES:
        op.execute(
            f"CREATE TRIGGER trg_{table}_immutable BEFORE UPDATE OR DELETE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION forbid_change()"
        )


def downgrade():
    op.drop_index('ix_journal_lines_entry_id', table_name='journal_lines')
    op.drop_index('ix_journal_lines_account_code', table_name='journal_lines')
    op.drop_table('journal_lines')
    op.drop_index('uq_interest_accruals_day', table_name='interest_accruals', postgresql_where=sa.text("kind <> 'CORRIENTE_ANTICIPADA'"))
    op.drop_index('ix_interest_accruals_installment_id', table_name='interest_accruals')
    op.drop_table('interest_accruals')
    op.drop_index('ix_payment_allocations_payment_id', table_name='payment_allocations')
    op.drop_index('ix_payment_allocations_installment_id', table_name='payment_allocations')
    op.drop_table('payment_allocations')
    op.drop_index('ix_journal_entries_payment_id', table_name='journal_entries')
    op.drop_index('ix_journal_entries_loan_id', table_name='journal_entries')
    op.drop_table('journal_entries')
    op.drop_index('uq_payments_method_reference', table_name='payments', postgresql_where=sa.text("status = 'APLICADO'"))
    op.drop_index('ix_payments_loan_date', table_name='payments')
    op.drop_table('payments')
    op.drop_index('ix_legal_costs_loan_id', table_name='legal_costs')
    op.drop_table('legal_costs')
    op.drop_index('ix_installments_due_pending', table_name='installments', postgresql_where=sa.text("status <> 'PAGADA'"))
    op.drop_table('installments')
    op.drop_index('ix_loans_status', table_name='loans')
    op.drop_index('ix_loans_client_id', table_name='loans')
    op.drop_table('loans')
    op.drop_table('usury_rates')
    op.drop_table('clients')
    op.drop_index('ix_audit_log_entity', table_name='audit_log')
    op.drop_table('audit_log')
    op.drop_table('accounts')

    op.execute("DROP FUNCTION check_entry_balance()")
    op.execute("DROP FUNCTION forbid_change()")
    for enum_type in ENUM_TYPES:
        op.execute(f"DROP TYPE {enum_type}")
