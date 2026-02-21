#!/bin/bash
set -e

echo "🚀 Tarificador ADK Quick Start"
echo "================================"
echo ""

# Check Python version
if ! command -v python3.13 &> /dev/null; then
    echo "❌ Python 3.13 is required but not found"
    echo "   Please install Python 3.13 first"
    exit 1
fi
echo "✓ Python 3.13 found"

# Load environment variables from .env files
if [ -f "infra/.env" ]; then
    echo "✓ Loading environment from infra/.env"
    set -a
    source infra/.env
    set +a
elif [ -f ".env" ]; then
    echo "✓ Loading environment from .env"
    set -a
    source .env
    set +a
fi

# Check if virtual environment exists
if [ ! -d ".venv" ]; then
    echo "📦 Creating virtual environment..."
    python3.13 -m venv .venv
fi
echo "✓ Virtual environment ready"

# Activate virtual environment
source .venv/bin/activate
echo "✓ Virtual environment activated"

# Install dependencies
echo "📦 Installing dependencies..."
pip install -q -e .
echo "✓ Dependencies installed"

# Check for OpenAI API key
if [ -z "$OPENAI_API_KEY" ]; then
    echo "⚠️  OPENAI_API_KEY not set"
    echo "   Please set it in infra/.env or export it:"
    echo "   export OPENAI_API_KEY=your_key_here"
    echo ""
    if [ -t 0 ]; then
        read -p "   Enter your OpenAI API key (or press Enter to skip): " api_key
        if [ ! -z "$api_key" ]; then
            export OPENAI_API_KEY=$api_key
            echo "✓ API key set"
        else
            echo "⚠️  Continuing without API key (LLM agents will fail)"
        fi
    else
        echo "⚠️  Running non-interactively, skipping API key prompt"
    fi
else
    echo "✓ OPENAI_API_KEY is set"
fi

# Set default LLM model
if [ -z "$LLM_MODEL" ]; then
    export LLM_MODEL=openai/gpt-4o-mini
fi
echo "✓ LLM model: $LLM_MODEL"

# Train actuarial model
if [ ! -d "data/synth/model" ] || [ ! -f "data/synth/model/freq_model.joblib" ]; then
    echo "🧮 Training actuarial models..."
    python scripts/train_actuarial_model.py
else
    echo "✓ Actuarial models found"
fi

# Build RAG index
if [ ! -f "data/rag/index.faiss" ]; then
    echo "📚 Building RAG index..."
    python scripts/build_rag_index.py
else
    echo "✓ RAG index found"
fi

# Check for Docker
if ! command -v docker &> /dev/null; then
    echo "⚠️  Docker not found - infrastructure services will not start"
    echo "   Please install Docker to run PostgreSQL and Redis"
    SKIP_DOCKER=1
else
    echo "✓ Docker found"
fi

# Start infrastructure
if [ -z "$SKIP_DOCKER" ]; then
    echo ""
    echo "🐳 Starting infrastructure services..."

    # Check if containers are already running
    if docker ps | grep -q tarificador-postgres; then
        echo "✓ PostgreSQL already running"
    else
        echo "  Starting PostgreSQL..."
        docker run -d --name tarificador-postgres \
            -e POSTGRES_PASSWORD=postgres \
            -e POSTGRES_DB=tarificador \
            -p 5432:5432 \
            postgres:16 > /dev/null 2>&1 || true
        echo "  Waiting for PostgreSQL to be ready..."
        sleep 3
        echo "✓ PostgreSQL started"
    fi

    if docker ps | grep -q tarificador-redis; then
        echo "✓ Redis already running"
    else
        echo "  Starting Redis..."
        docker run -d --name tarificador-redis \
            -p 6379:6379 \
            redis:7-alpine > /dev/null 2>&1 || true
        echo "✓ Redis started"
    fi
fi

# Set environment variables
export EVENT_STORE_DSN=${EVENT_STORE_DSN:-postgresql+psycopg://postgres:postgres@localhost:5432/tarificador}
export SESSION_STORE_DSN=${SESSION_STORE_DSN:-postgresql+asyncpg://postgres:postgres@localhost:5432/tarificador}
export REDIS_URL=${REDIS_URL:-redis://localhost:6379/0}
export DGT_BASE_URL=${DGT_BASE_URL:-http://localhost:8000}
export MCP_BASE_URL=${MCP_BASE_URL:-http://localhost:8000}

echo ""
echo "✅ Setup complete!"
echo ""
echo "📋 Environment:"
echo "   - Event Store: $EVENT_STORE_DSN"
echo "   - Session Store: $SESSION_STORE_DSN"
echo "   - Redis: $REDIS_URL"
echo "   - LLM Model: $LLM_MODEL"
echo ""
echo "🚀 To start the API server:"
echo "   uvicorn apps.api.main:app --reload --port 8000"
echo ""
echo "🌐 To start the web UI:"
echo "   cd web && npm install && npm run dev"
echo ""
echo "📖 For more information, see DEVOPS.md"
echo ""

# Ask if user wants to start the server (only if interactive)
if [ -t 0 ]; then
    read -p "Start the API server now? (y/N): " start_server
    if [ "$start_server" = "y" ] || [ "$start_server" = "Y" ]; then
        echo ""
        echo "🚀 Starting API server on http://localhost:8000"
        echo "   Press Ctrl+C to stop"
        echo ""
        uvicorn apps.api.main:app --reload --port 8000
    fi
else
    echo "💡 Run this to start the server:"
    echo "   source .venv/bin/activate"
    echo "   uvicorn apps.api.main:app --reload --port 8000"
fi
    echo ""
    uvicorn apps.api.main:app --reload --port 8000
fi
