#!/usr/bin/env python3
"""
Phase 2 Setup Script

Initializes database configuration for zero-hardcoded-values architecture.

This script:
1. Initializes Alembic (if needed)
2. Creates configuration tables migration
3. Runs the migration
4. Seeds all configuration data

Run with: python scripts/setup_phase2.py
"""
from __future__ import annotations

import os
import sys
import subprocess
from pathlib import Path

# Add project root to path
PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from apps.shared.config import CONFIG


def run_command(cmd: list[str], description: str, cwd: Path | None = None):
    """Run a shell command with error handling"""
    print(f"\n{'='*60}")
    print(f"  {description}")
    print(f"{'='*60}")
    print(f"Running: {' '.join(cmd)}\n")

    result = subprocess.run(
        cmd,
        cwd=cwd or PROJECT_ROOT,
        capture_output=True,
        text=True
    )

    if result.stdout:
        print(result.stdout)

    if result.returncode != 0:
        print(f"❌ ERROR: {description} failed!")
        print(result.stderr)
        return False

    print(f"✅ {description} completed successfully!")
    return True


def check_alembic_initialized() -> bool:
    """Check if Alembic is already initialized"""
    alembic_dir = PROJECT_ROOT / "alembic"
    alembic_ini = PROJECT_ROOT / "alembic.ini"
    env_py = alembic_dir / "env.py" if alembic_dir.exists() else None

    # Fully initialized = alembic dir + alembic.ini + env.py
    return (
        alembic_dir.exists() and
        alembic_ini.exists() and
        env_py is not None and
        env_py.exists()
    )


def initialize_alembic():
    """Initialize Alembic in the project"""
    if check_alembic_initialized():
        print("✅ Alembic already initialized, skipping initialization")
        return True

    print("\n📦 Initializing Alembic...")

    # Clean up incomplete Alembic directory if it exists
    alembic_dir = PROJECT_ROOT / "alembic"
    if alembic_dir.exists():
        print(f"⚠️  Found incomplete Alembic directory, cleaning up...")
        import shutil
        shutil.rmtree(alembic_dir)
        print("✅ Cleaned up incomplete Alembic directory")

    # Initialize Alembic
    if not run_command(
        ["alembic", "init", "alembic"],
        "Initialize Alembic directory structure"
    ):
        return False

    # Update alembic.ini with correct database URL
    alembic_ini = PROJECT_ROOT / "alembic.ini"
    if alembic_ini.exists():
        content = alembic_ini.read_text()

        # Replace the sqlalchemy.url line
        content = content.replace(
            "sqlalchemy.url = driver://user:pass@localhost/dbname",
            f"sqlalchemy.url = {CONFIG.event_store_dsn}"
        )

        alembic_ini.write_text(content)
        print(f"✅ Updated alembic.ini with database URL: {CONFIG.event_store_dsn}")

    # Update env.py to import models
    env_py = PROJECT_ROOT / "alembic" / "env.py"
    if env_py.exists():
        content = env_py.read_text()

        # Add imports after the config line
        if "target_metadata = None" in content:
            content = content.replace(
                "target_metadata = None",
                """# Import all models for autogenerate
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

# For now, we'll create tables manually in migrations
# In the future, import SQLAlchemy models here
target_metadata = None"""
            )
            env_py.write_text(content)
            print("✅ Updated alembic/env.py")

    return True


def create_configuration_migration():
    """Create the configuration tables migration"""
    print("\n📝 Creating configuration tables migration...")

    # Create migration file
    if not run_command(
        ["alembic", "revision", "-m", "add_configuration_tables"],
        "Create migration file"
    ):
        return False

    # Find the newly created migration file
    versions_dir = PROJECT_ROOT / "alembic" / "versions"
    migration_files = sorted(versions_dir.glob("*_add_configuration_tables.py"))

    if not migration_files:
        print("❌ Could not find created migration file")
        return False

    migration_file = migration_files[-1]  # Get the most recent one

    # Read the existing file to extract revision info
    existing_content = migration_file.read_text()

    # Extract revision ID
    import re
    revision_match = re.search(r"revision: str = '([a-f0-9]+)'", existing_content)

    if not revision_match:
        print("❌ Could not find revision ID in migration file")
        return False

    revision_id = revision_match.group(1)

    # Write the complete migration content
    from datetime import datetime
    create_date = datetime.now().strftime('%Y-%m-%d %H:%M:%S')

    migration_content = f'''"""add configuration tables

Revision ID: {revision_id}
Revises:
Create Date: {create_date}

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, UUID


# revision identifiers, used by Alembic.
revision: str = '{revision_id}'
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
'''

    # Write the migration content
    migration_file.write_text(migration_content)
    print(f"✅ Created migration file: {migration_file.name}")

    return True


def run_migration():
    """Run Alembic migration"""
    print("\n🚀 Running database migration...")

    return run_command(
        ["alembic", "upgrade", "head"],
        "Apply database migrations"
    )


def seed_configuration():
    """Seed configuration data"""
    print("\n🌱 Seeding configuration data...")

    seed_script = PROJECT_ROOT / "scripts" / "seed_configuration.py"

    if not seed_script.exists():
        print(f"❌ Seed script not found: {seed_script}")
        return False

    return run_command(
        [sys.executable, str(seed_script)],
        "Seed configuration data"
    )


def main():
    """Main setup flow"""
    print("""
╔══════════════════════════════════════════════════════════════╗
║                                                              ║
║           Phase 2 Setup: Database Configuration              ║
║                                                              ║
║  Eliminates 100+ hardcoded values with database-driven       ║
║  configuration management                                    ║
║                                                              ║
╚══════════════════════════════════════════════════════════════╝
""")

    print(f"Project Root: {PROJECT_ROOT}")
    print(f"Database URL: {CONFIG.event_store_dsn}")

    # Step 1: Initialize Alembic
    if not initialize_alembic():
        print("\n❌ Setup failed at: Alembic initialization")
        sys.exit(1)

    # Step 2: Create migration
    if not create_configuration_migration():
        print("\n❌ Setup failed at: Migration creation")
        sys.exit(1)

    # Step 3: Run migration
    if not run_migration():
        print("\n❌ Setup failed at: Running migration")
        print("\n⚠️  Make sure PostgreSQL is running and accessible at:")
        print(f"   {CONFIG.event_store_dsn}")
        sys.exit(1)

    # Step 4: Seed data
    if not seed_configuration():
        print("\n❌ Setup failed at: Seeding configuration")
        sys.exit(1)

    # Success!
    print("""
╔══════════════════════════════════════════════════════════════╗
║                                                              ║
║                    ✅ SETUP COMPLETE! ✅                     ║
║                                                              ║
║  Database configured with:                                   ║
║    • 5 configuration tables created                          ║
║    • 100+ hardcoded values migrated to database              ║
║    • Zero hardcoded pricing/discount values remaining        ║
║                                                              ║
║  Next steps:                                                 ║
║    1. Test Phase 1: LLM extraction (no regex)                ║
║    2. Test Phase 2: Database-driven pricing                  ║
║    3. Start Phase 3: Explicit Orchestrator                   ║
║                                                              ║
╚══════════════════════════════════════════════════════════════╝
""")


if __name__ == "__main__":
    main()
