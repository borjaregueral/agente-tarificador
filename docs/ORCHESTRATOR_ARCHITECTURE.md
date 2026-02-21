# Pricing Orchestrator Architecture

## Overview

Phase 3 introduces an **explicit orchestrator pattern** that makes agent coordination visible and controllable. This addresses the issue of "framework-implicit orchestration" by providing a clear, observable workflow manager.

## Architecture Components

### 1. PricingOrchestrator (`apps/agents/orchestrator.py`)

**Purpose**: Central workflow manager that coordinates all pricing phases.

**Responsibilities**:
- Manage workflow execution phases
- Coordinate team execution
- Handle errors and retries
- Collect metrics and health status
- Provide observability

**Key Methods**:
```python
async def execute_workflow(session, user_message) -> WorkflowResult:
    """Execute full 9-phase pricing workflow"""

async def _execute_team(team_name, func, max_retries=2):
    """Execute team operation with retry logic"""

def get_health_status() -> dict:
    """Get health status of all teams"""
```

**Workflow Phases**:
1. **UX Interpretation** - Extract data from user message
2. **Data Validation** - Check field completeness
3. **Parallel Enrichment** - DGT + MCP (simultaneous)
4. **Dependency Check** - Verify critical data
5. **Underwriting** - Risk assessment
6. **Pricing** - Calculate premium
7. **Discounts** - Apply discount rules
8. **Offers** - Generate offer packages
9. **Analytics Commit** - Persist quote events

### 2. Team Coordinators (`apps/agents/team_coordinators.py`)

**Purpose**: Provide clean interfaces for team-specific workflows.

**Teams**:

#### UXTeamCoordinator
- **Members**: ux_interpreter, comercial_intake
- **Responsibility**: User input interpretation and field extraction
- **Key Method**: `interpret_user_input(session, user_message)`

#### ActuarialTeamCoordinator
- **Members**: 7 subagents (datacheck, mcp, dependency, underwriting, pricing, discounts, offers)
- **Responsibilities**:
  - Data validation: `validate_data(session)`
  - MCP enrichment: `fetch_mcp_scores(session)`
  - Pricing pipeline: `execute_pricing_pipeline(session)`

#### ITTeamCoordinator
- **Members**: it_info_externa
- **Responsibility**: External data enrichment (DGT)
- **Key Method**: `fetch_dgt_data(session)`

#### AnalyticsTeamCoordinator
- **Members**: analitica_commit
- **Responsibility**: Event persistence and analytics
- **Key Method**: `commit_quote(session)`

## Integration Approach

### Current State (Phase 2)

The application uses Google ADK's agent framework:
- `LiveLoopAgent` as planner
- `SequentialAgent` for pipelines
- `LiveParallelAgent` for parallel execution
- Framework-implicit orchestration

### Phase 3 Hybrid Approach

We introduce the orchestrator **alongside** the existing framework:

```
┌─────────────────────────────────────────────────────────────┐
│                    Application Layer                         │
│  ┌────────────────┐            ┌─────────────────┐          │
│  │ FastAPI Routes │────────────▶ Session Manager │          │
│  └────────────────┘            └─────────────────┘          │
└───────────────────────────────┬─────────────────────────────┘
                                │
                ┌───────────────┴───────────────┐
                │                               │
    ┌───────────▼─────────┐      ┌──────────────▼─────────────┐
    │ PricingOrchestrator │      │  Google ADK Framework      │
    │   (Explicit)        │      │    (Existing)              │
    │                     │      │                            │
    │ • Workflow phases   │      │ • LiveLoopAgent (planner)  │
    │ • Health monitoring │      │ • SequentialAgent          │
    │ • Metrics           │      │ • LiveParallelAgent        │
    │ • Retry logic       │      │ • Agent callbacks          │
    └─────────┬───────────┘      └────────────┬───────────────┘
              │                               │
              │    ┌──────────────────────────┘
              │    │
    ┌─────────▼────▼────────────────────────────────┐
    │         Team Coordinators                      │
    │  ┌──────────┐  ┌───────────┐  ┌────────────┐ │
    │  │    UX    │  │ Actuarial │  │     IT     │ │
    │  └──────────┘  └───────────┘  └────────────┘ │
    │  ┌──────────┐                                 │
    │  │Analytics │                                 │
    │  └──────────┘                                 │
    └───────────────────────────────────────────────┘
              │
    ┌─────────▼─────────────────────────────────────┐
    │          Agent Implementations                 │
    │  • ux_interpreter (LLM extraction)            │
    │  • actuario_datacheck (validation)            │
    │  • it_info_externa (DGT lookup)               │
    │  • actuario_pricing (premium calc)            │
    │  • analitica_commit (event store)             │
    │  • ... (14 total agents)                      │
    └───────────────────────────────────────────────┘
```

### Benefits of Hybrid Approach

1. **Explicit Workflow Visibility**
   - Clear workflow phases (9 steps)
   - Observable state transitions
   - Explicit error handling

2. **Health Monitoring**
   - Per-team health status
   - Execution metrics (duration, retries)
   - Performance tracking (p95, avg, min/max)

3. **Retry & Resilience**
   - Configurable retry logic (exponential backoff)
   - Team-level failure isolation
   - Graceful degradation

4. **Observability**
   - Workflow metrics collection
   - Phase-level timing
   - Error tracking by phase

5. **Gradual Migration Path**
   - Keep existing agent framework working
   - Add orchestrator capabilities incrementally
   - No breaking changes to current system

## Usage Example

### Initialize Orchestrator

```python
from apps.agents.orchestrator import init_orchestrator
from apps.agents.team_coordinators import (
    UXTeamCoordinator,
    ActuarialTeamCoordinator,
    ITTeamCoordinator,
    AnalyticsTeamCoordinator,
)

# Initialize orchestrator
orchestrator = init_orchestrator()

# Create team coordinators
ux_team = UXTeamCoordinator("UX", [ux_interpreter, comercial_intake])
actuarial_team = ActuarialTeamCoordinator("Actuarial", [
    actuario_datacheck,
    actuario_mcp,
    dependency_check,
    actuario_underwriting,
    actuario_pricing,
    actuario_discounts,
    actuario_offers,
])
it_team = ITTeamCoordinator("IT", [it_info_externa])
analytics_team = AnalyticsTeamCoordinator("Analytics", [analitica_commit])

# Register teams
orchestrator.register_team("ux", ux_team)
orchestrator.register_team("actuarial", actuarial_team)
orchestrator.register_team("it", it_team)
orchestrator.register_team("analytics", analytics_team)
```

### Execute Workflow

```python
# Execute pricing workflow
result = await orchestrator.execute_workflow(session, user_message)

# Check result
if result.success:
    print(f"Premium: €{session.quote_data['premium']:.2f}")
    print(f"Execution time: {result.execution_time_ms:.2f}ms")
else:
    print(f"Errors: {result.errors}")
    print(f"Failed at phase: {result.workflow_phase}")
```

### Monitor Health

```python
# Get health status
health = orchestrator.get_health_status()

print(f"Orchestrator: {health['orchestrator']}")
print(f"Teams:")
for team_name, team_status in health['teams'].items():
    print(f"  - {team_name}: {team_status['status']}")

print(f"\nMetrics:")
for metric_name, stats in health['metrics'].items():
    print(f"  {metric_name}:")
    print(f"    Avg: {stats['avg_ms']:.2f}ms")
    print(f"    P95: {stats['p95_ms']:.2f}ms")
```

## Implementation Status

### ✅ Completed (Phase 3)

1. **PricingOrchestrator class** (`apps/agents/orchestrator.py`)
   - Workflow execution with 9 phases
   - Retry logic with exponential backoff
   - Health monitoring
   - Metrics collection (duration, p95, avg)

2. **Team Coordinators** (`apps/agents/team_coordinators.py`)
   - UXTeamCoordinator
   - ActuarialTeamCoordinator
   - ITTeamCoordinator
   - AnalyticsTeamCoordinator
   - Base TeamCoordinator class

3. **Architecture Documentation** (this file)

### 🔄 Pending

1. **Integration with FastAPI Routes**
   - Update handlers to use orchestrator
   - Add health check endpoint
   - Expose metrics endpoint

2. **Testing**
   - Unit tests for orchestrator
   - Integration tests for team coordinators
   - End-to-end workflow tests

3. **Phase 4 Enhancements** (Production Readiness)
   - Circuit breakers for external dependencies
   - Prometheus metrics export
   - Alert rules configuration
   - Timeout decorators

## Migration Notes

### Option 1: Dual Mode (Recommended for Phase 3)

Keep both orchestrator and existing agent framework:
- Current routes continue using `LiveLoopAgent` (planner)
- New routes can use `PricingOrchestrator`
- Gradual migration per endpoint

**Pros**:
- Zero breaking changes
- Safe incremental rollout
- Can compare both approaches

**Cons**:
- Two orchestration paths to maintain temporarily

### Option 2: Full Migration (Future)

Replace agent framework with orchestrator:
- Remove `LiveLoopAgent` planner
- All routes use `PricingOrchestrator`
- Team coordinators invoke agents directly

**Pros**:
- Single orchestration path
- Simpler codebase

**Cons**:
- Requires full testing
- Higher migration risk

## Next Steps

1. **Create integration tests** for orchestrator and coordinators
2. **Add health check endpoint** to FastAPI routes
3. **Update plan documentation** with Phase 3 completion status
4. **Begin Phase 4** (Circuit breakers, monitoring, alerts)

## References

- Plan: `/Users/borja/.claude/plans/golden-exploring-sun.md`
- Orchestrator: `apps/agents/orchestrator.py`
- Team Coordinators: `apps/agents/team_coordinators.py`
- Agent Registry: `apps/agents/registry.py`
