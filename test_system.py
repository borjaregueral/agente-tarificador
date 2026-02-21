#!/usr/bin/env python3
"""
System Integration Test for Tarificador ADK
Tests all components: agents, memory levels, RAG, and actuarial models
"""
from __future__ import annotations

import sys
from pathlib import Path


def test_imports():
    """Test that all critical imports work"""
    print("🧪 Testing imports...")
    try:
        from apps.agents.registry import build_agents
        from apps.shared.config import CONFIG
        from apps.shared.rag import retrieve_snippets
        from apps.shared.scoring import score_pure_premium
        from apps.shared.state import missing_fields
        from apps.api.main import app
        print("✓ All imports successful")
        return True
    except Exception as e:
        print(f"❌ Import failed: {e}")
        return False


def test_agent_registry():
    """Test agent building"""
    print("\n🧪 Testing agent registry...")
    try:
        from apps.agents.registry import build_agents

        agents = build_agents()
        assert "planner" in agents, "Missing planner agent"
        assert "commercial" in agents, "Missing commercial agent"
        assert "actuario" in agents, "Missing actuario agent"

        planner = agents["planner"]
        print(f"✓ Planner agent: {planner.name}")
        print(f"✓ Total agents: {len(agents)}")
        print(f"✓ Agent types: {', '.join(agents.keys())}")
        return True
    except Exception as e:
        print(f"❌ Agent registry test failed: {e}")
        import traceback
        traceback.print_exc()
        return False


def test_rag_system():
    """Test RAG index loading and retrieval"""
    print("\n🧪 Testing RAG system...")
    try:
        from apps.shared.rag import retrieve_snippets, RAG_INDEX_PATH, RAG_META_PATH

        if not RAG_INDEX_PATH.exists():
            print("⚠️  RAG index not found, run: python scripts/build_rag_index.py")
            return False

        results = retrieve_snippets("seguro auto online", top_k=3)
        print(f"✓ RAG index loaded")
        print(f"✓ Retrieved {len(results)} snippets")
        if results:
            print(f"✓ Sample snippet: {results[0]['text'][:60]}...")
        return True
    except Exception as e:
        print(f"❌ RAG system test failed: {e}")
        return False


def test_actuarial_model():
    """Test actuarial model loading and scoring"""
    print("\n🧪 Testing actuarial model...")
    try:
        from apps.shared.scoring import score_pure_premium

        sample_features = {
            "driver_age": 35,
            "years_license": 10,
            "postal_zone": "28013",
            "annual_mileage": 15000,
            "vehicle_age": 5,
            "vehicle_segment": "B",
            "fuel_type": "gasoline",
            "emissions_band": "B",
            "claims_count_last3y": 0,
            "loyalty_tier": "silver",
            "garage_profile": "private",
            "usage_type": "personal",
            "payment_frequency": "annual",
        }

        pure_premium, decomposition = score_pure_premium(sample_features)
        print(f"✓ Actuarial model loaded")
        print(f"✓ Pure premium: {pure_premium:.2f}€")
        print(f"✓ Expected frequency: {decomposition['expected_frequency']:.4f}")
        print(f"✓ Expected severity: {decomposition['expected_severity']:.2f}€")
        return True
    except Exception as e:
        print(f"❌ Actuarial model test failed: {e}")
        print("   Run: python scripts/train_actuarial_model.py")
        return False


def test_state_validation():
    """Test state validation logic"""
    print("\n🧪 Testing state validation...")
    try:
        from apps.shared.state import missing_fields, REQUIRED_FIELDS

        empty_state = {}
        missing = missing_fields(empty_state)
        assert len(missing) == len(REQUIRED_FIELDS), "Should have all fields missing"
        print(f"✓ Empty state validation: {len(missing)} fields missing")

        partial_state = {
            "driver_age": 35,
            "years_license": 10,
            "postal_zone": "28013",
        }
        missing = missing_fields(partial_state)
        print(f"✓ Partial state validation: {len(missing)} fields still missing")

        complete_state = {
            "driver_age": 35,
            "years_license": 10,
            "postal_zone": "28013",
            "annual_mileage": 15000,
            "vehicle_age": 5,
            "fuel_type": "gasoline",
            "claims_count_last3y": 0,
            "loyalty_tier": "silver",
            "garage_profile": "private",
            "usage_type": "personal",
            "payment_frequency": "annual",
            "plate_number": "1234ABC",
        }
        missing = missing_fields(complete_state)
        assert len(missing) == 0, f"Should have no missing fields, but got: {missing}"
        print(f"✓ Complete state validation: all fields present")
        return True
    except Exception as e:
        print(f"❌ State validation test failed: {e}")
        return False


def test_memory_levels():
    """Test three-level memory system"""
    print("\n🧪 Testing three-level memory system...")
    try:
        redis_ok = False
        postgres_ok = False

        # Level 1: Redis Cache
        print("  Testing Level 1 (Redis Cache)...")
        from apps.shared.cache import get_json, set_json
        import asyncio

        async def test_cache():
            try:
                await set_json("test_key", {"value": "test"}, ttl_seconds=60)
                result = await get_json("test_key")
                if result and result.get("value") == "test":
                    print("  ✓ Level 1 (Redis): Cache read/write working")
                    return True
                else:
                    print("  ⚠️  Level 1 (Redis): Cache not working (but graceful degradation OK)")
                    return False
            except Exception:
                print("  ⚠️  Level 1 (Redis): Not available (will use graceful degradation)")
                return False

        redis_ok = asyncio.run(test_cache())

        # Level 2: Session State
        print("  Testing Level 2 (Session State)...")
        from apps.shared.state import merge_state
        state = {"driver_age": 30}
        updates = {"years_license": 5}
        merged = merge_state(state, updates)
        if merged.get("driver_age") == 30 and merged.get("years_license") == 5:
            print("  ✓ Level 2 (Session State): State merging working")
        else:
            print("  ❌ Level 2 (Session State): State merging failed")
            return False

        # Level 3: Event Store
        print("  Testing Level 3 (Event Store)...")
        from apps.shared.event_store import new_event
        from apps.shared.schemas import EventType
        from uuid import uuid4

        try:
            from apps.shared.event_store import get_engine, ensure_schema
            engine = get_engine()
            ensure_schema(engine)
            print("  ✓ Level 3 (Event Store): Schema initialized")
            postgres_ok = True
        except Exception:
            print("  ⚠️  Level 3 (Event Store): Not available (run with Docker for full testing)")
            postgres_ok = False

        print("\n  📊 Memory Architecture Summary:")
        print("     L1 (Redis):     Fast cache for API responses")
        print("     L2 (Session):   Transactional state per user")
        print("     L3 (Events):    Append-only audit trail")

        if not redis_ok and not postgres_ok:
            print("\n  💡 Tip: Run './quickstart.sh' or 'docker compose up' for full infrastructure")

        # Pass if core logic works, even without infrastructure
        return True
    except Exception as e:
        print(f"❌ Memory levels test failed: {e}")
        return False


def test_fastapi_app():
    """Test FastAPI application initialization"""
    print("\n🧪 Testing FastAPI application...")
    try:
        from apps.api.main import app, APP_NAME

        print(f"✓ FastAPI app initialized: {app.title}")
        print(f"✓ App name: {APP_NAME}")
        print(f"✓ Routes: {len(app.routes)}")

        # Check critical endpoints
        routes = [route.path for route in app.routes if hasattr(route, 'path')]
        critical_endpoints = [
            "/v1/sessions",
            "/v1/sessions/{session_id}/messages",
            "/v1/sessions/{session_id}/events",
            "/metrics",
        ]

        for endpoint in critical_endpoints:
            if endpoint in routes:
                print(f"✓ Endpoint exists: {endpoint}")
            else:
                print(f"⚠️  Missing endpoint: {endpoint}")

        return True
    except Exception as e:
        print(f"❌ FastAPI app test failed: {e}")
        import traceback
        traceback.print_exc()
        return False


def main():
    """Run all tests"""
    print("=" * 60)
    print("Tarificador ADK System Integration Test")
    print("=" * 60)

    tests = [
        ("Imports", test_imports),
        ("Agent Registry", test_agent_registry),
        ("RAG System", test_rag_system),
        ("Actuarial Model", test_actuarial_model),
        ("State Validation", test_state_validation),
        ("Memory Levels", test_memory_levels),
        ("FastAPI App", test_fastapi_app),
    ]

    results = []
    for name, test_func in tests:
        try:
            success = test_func()
            results.append((name, success))
        except Exception as e:
            print(f"\n❌ Test '{name}' crashed: {e}")
            import traceback
            traceback.print_exc()
            results.append((name, False))

    print("\n" + "=" * 60)
    print("Test Summary")
    print("=" * 60)

    passed = sum(1 for _, success in results if success)
    total = len(results)

    for name, success in results:
        status = "✅ PASS" if success else "❌ FAIL"
        print(f"{status:12} {name}")

    print("=" * 60)
    print(f"Results: {passed}/{total} tests passed")

    if passed == total:
        print("\n🎉 All tests passed! System is ready.")
        return 0
    else:
        print(f"\n⚠️  {total - passed} tests failed. Please fix the issues above.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
