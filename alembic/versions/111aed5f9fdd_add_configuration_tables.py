"""add configuration tables

Revision ID: 111aed5f9fdd
Revises:
Create Date: 2026-02-17 01:45:28

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, UUID


# revision identifiers, used by Alembic.
revision: str = '111aed5f9fdd'
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Actuarial Parameters (versioned for regulatory audit)
    op.create_table(
        'actuarial_parameters',
        sa.Column('id', UUID, primary_key=True, server_default=sa.text('gen_random_uuid()')),
        sa.Column('parameter_type', sa.String(50), nullable=False),
        sa.Column('parameter_key', sa.String(100), nullable=False),
        sa.Column('parameter_value', JSONB, nullable=False),
        sa.Column('effective_date', sa.Date, nullable=False),
        sa.Column('expiry_date', sa.Date, nullable=True),
        sa.Column('version', sa.Integer, nullable=False, default=1),
        sa.Column('created_by', sa.String(100), nullable=True),
        sa.Column('created_at', sa.DateTime, nullable=False, server_default=sa.text('NOW()')),
        sa.UniqueConstraint('parameter_type', 'parameter_key', 'version', name='unique_param_version')
    )
    op.create_index('idx_actuarial_params', 'actuarial_parameters',
                    ['parameter_type', 'parameter_key', 'effective_date'])

    # 2. Discount Rules (business users can modify)
    op.create_table(
        'discount_rules',
        sa.Column('id', UUID, primary_key=True, server_default=sa.text('gen_random_uuid()')),
        sa.Column('rule_type', sa.String(50), nullable=False),
        sa.Column('rule_key', sa.String(100), nullable=False),
        sa.Column('discount_rate', sa.Numeric(5, 4), nullable=False),
        sa.Column('conditions', JSONB, nullable=True),
        sa.Column('active', sa.Boolean, default=True),
        sa.Column('priority', sa.Integer, default=0),
        sa.Column('effective_date', sa.Date, nullable=False),
        sa.Column('created_by', sa.String(100), nullable=True),
        sa.Column('created_at', sa.DateTime, nullable=False, server_default=sa.text('NOW()'))
    )
    op.create_index('idx_discount_rules', 'discount_rules',
                    ['rule_type', 'active', 'effective_date'])

    # 3. Regulatory Constraints (compliance-critical)
    op.create_table(
        'regulatory_constraints',
        sa.Column('id', UUID, primary_key=True, server_default=sa.text('gen_random_uuid()')),
        sa.Column('jurisdiction', sa.String(50), nullable=False),
        sa.Column('constraint_type', sa.String(100), nullable=False),
        sa.Column('constraint_value', JSONB, nullable=False),
        sa.Column('regulatory_reference', sa.String(200), nullable=True),
        sa.Column('mandatory', sa.Boolean, default=True),
        sa.Column('effective_date', sa.Date, nullable=False),
        sa.Column('audit_log', JSONB, nullable=True),
        sa.Column('created_at', sa.DateTime, nullable=False, server_default=sa.text('NOW()'))
    )

    # 4. Model Configurations (ML model parameters and blend ratios)
    op.create_table(
        'model_configurations',
        sa.Column('id', UUID, primary_key=True, server_default=sa.text('gen_random_uuid()')),
        sa.Column('model_name', sa.String(100), nullable=False),
        sa.Column('model_version', sa.String(50), nullable=False),
        sa.Column('parameters', JSONB, nullable=False),
        sa.Column('performance_metrics', JSONB, nullable=True),
        sa.Column('active', sa.Boolean, default=True),
        sa.Column('deployed_at', sa.DateTime, nullable=True),
        sa.Column('created_by', sa.String(100), nullable=True),
        sa.Column('created_at', sa.DateTime, nullable=False, server_default=sa.text('NOW()')),
        sa.UniqueConstraint('model_name', 'model_version', name='unique_model_version')
    )
    op.create_index('idx_model_configs', 'model_configurations',
                    ['model_name', 'active', 'deployed_at'])

    # 5. Service Endpoints (DGT, MCP, external APIs)
    op.create_table(
        'service_endpoints',
        sa.Column('id', UUID, primary_key=True, server_default=sa.text('gen_random_uuid()')),
        sa.Column('service_name', sa.String(100), nullable=False),
        sa.Column('endpoint_url', sa.String(500), nullable=False),
        sa.Column('stub_mode', sa.Boolean, default=False),
        sa.Column('stub_config', JSONB, nullable=True),
        sa.Column('timeout_ms', sa.Integer, default=5000),
        sa.Column('retry_policy', JSONB, nullable=True),
        sa.Column('circuit_breaker_config', JSONB, nullable=True),
        sa.Column('active', sa.Boolean, default=True),
        sa.Column('created_at', sa.DateTime, nullable=False, server_default=sa.text('NOW()'))
    )


def downgrade() -> None:
    op.drop_table('service_endpoints')
    op.drop_table('model_configurations')
    op.drop_table('regulatory_constraints')
    op.drop_table('discount_rules')
    op.drop_table('actuarial_parameters')
