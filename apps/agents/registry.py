from __future__ import annotations

import os

from google.adk.agents import LlmAgent, SequentialAgent

from apps.agents.callbacks import after_tool_callback, before_tool_callback
from apps.agents.deterministic_agent import DeterministicAgent
from apps.agents.handlers import (
    commit_events,
    data_check,
    dependency_gate,
    dgt_lookup,
    discounts,
    mcp_fanout,
    offers,
    pricing_model,
    underwriting,
)
# MCP-Enhanced Handlers (Sophisticated Tariff Builder)
from apps.agents.mcp_handlers import (
    enhanced_data_check,      # Persistent user profiles
    mcp_enhanced_pricing,     # Multi-model risk scoring
    mcp_smart_discounts,      # ML-driven discounts
    mcp_enhanced_commit,      # Explainability layer
)
from apps.agents.workflow_wrappers import LiveLoopAgent, LiveParallelAgent
from apps.shared.tools import retrieve_snippets_tool, update_quote_fields_tool


def build_agents(max_iterations: int = 3):
    llm_model = os.getenv("LLM_MODEL", "openai/gpt-4o-mini")
    actuario = DeterministicAgent(
        name="Actuario",
        description="Owner actuarial",
        role_name="Actuario",
    )
    it_owner = DeterministicAgent(
        name="IT",
        description="Owner de info externa",
        role_name="IT",
    )
    analitica_owner = DeterministicAgent(
        name="Analitica",
        description="Owner de eventos y analitica",
        role_name="Analitica",
    )
    comercial = LlmAgent(
        name="Comercial",
        description="Personalizacion comercial",
        model=llm_model,
        instruction=(
            "Eres Comercial. Genera copy breve y claro para el cliente. "
            "Usa retrieve_snippets si necesitas info. Responde en texto plano."
        ),
        tools=[retrieve_snippets_tool],
    )
    legal = LlmAgent(
        name="Legal",
        description="Validacion legal",
        model=llm_model,
        instruction="Eres Legal. Revisa y devuelve observaciones breves.",
    )
    calidad = LlmAgent(
        name="Calidad",
        description="Guardrails y coherencia",
        model=llm_model,
        instruction="Eres Calidad. Devuelve flags de coherencia y PII si aplica.",
    )
    analitica_avanzada = DeterministicAgent(
        name="Analitica_Avanzada",
        description="NBA policy",
        role_name="Analitica Avanzada",
    )
    ux = LlmAgent(
        name="UX",
        description="Payload UI",
        model=llm_model,
        instruction="Eres UX. Genera payload UI resumido en JSON.",
    )

    actuario_datacheck = DeterministicAgent(
        name="Actuario_DataCheck",
        description="Validacion con persistent storage",
        role_name="Actuario.DataCheck",
        handler=enhanced_data_check,  # MCP: Persistent user profiles
    )

    it_info_externa = DeterministicAgent(
        name="IT_InfoExterna",
        description="Consulta DGT",
        role_name="IT: Info Externa",
        handler=dgt_lookup,
        before_tool_callback=before_tool_callback,
        after_tool_callback=after_tool_callback,
    )

    actuario_mcp = DeterministicAgent(
        name="Actuario_MCPFanout",
        description="Fanout MCPs",
        role_name="Actuario.MCPFanout",
        handler=mcp_fanout,
        before_tool_callback=before_tool_callback,
        after_tool_callback=after_tool_callback,
    )

    enrichment_parallel = LiveParallelAgent(
        name="EnrichmentParallel",
        sub_agents=[it_info_externa, actuario_mcp],
    )

    dependency_check = DeterministicAgent(
        name="Actuario_DependencyGate",
        description="Corte por dependencia critica",
        role_name="Actuario.DependencyGate",
        handler=dependency_gate,
    )

    actuario_underwriting = DeterministicAgent(
        name="Actuario_Underwriting",
        description="Underwriting determinista",
        role_name="Actuario.Underwriting",
        handler=underwriting,
    )

    actuario_pricing = DeterministicAgent(
        name="Actuario_PricingModel",
        description="Multi-model risk scoring (actuarial + behavioral + claims + fraud)",
        role_name="Actuario.PricingModel",
        handler=mcp_enhanced_pricing,  # MCP: Multi-model risk scoring
    )

    actuario_discounts = DeterministicAgent(
        name="Actuario_Discounts",
        description="ML-driven smart discounts (loyalty + safety + green + telematics + bundles)",
        role_name="Actuario.Discounts",
        handler=mcp_smart_discounts,  # MCP: Smart discount optimization
    )

    actuario_offers = DeterministicAgent(
        name="Actuario_Offers",
        description="Paquetes de oferta",
        role_name="Actuario.Offers",
        handler=offers,
    )

    analitica_commit = DeterministicAgent(
        name="Analitica_EventCommit",
        description="Persistir eventos con explainability y compliance check",
        role_name="Analitica.EventCommit",
        handler=mcp_enhanced_commit,  # MCP: Explainability + compliance + user profile update
    )

    pricing_pipeline = SequentialAgent(
        name="PricingPipeline",
        sub_agents=[
            enrichment_parallel,
            dependency_check,
            actuario_underwriting,
            actuario_pricing,
            actuario_discounts,
            actuario_offers,
            analitica_commit,
        ],
    )

    actuario.sub_agents = [
        actuario_datacheck,
        actuario_mcp,
        dependency_check,
        actuario_underwriting,
        actuario_pricing,
        actuario_discounts,
        actuario_offers,
    ]
    it_owner.sub_agents = [it_info_externa]
    analitica_owner.sub_agents = [analitica_commit]

    comercial_intake = LlmAgent(
        name="Comercial_Intake",
        description="Ingreso comercial con RAG y extracción",
        model=llm_model,
        instruction=(
            "Eres Comercial.Intake. "
            "Tu UNICO trabajo es extraer datos del mensaje del cliente. "
            "NO hagas preguntas. NO saludes. NO generes texto. "
            "SOLO llama a update_quote_fields con los campos que puedas detectar. "
            "Si no hay datos que extraer, no hagas nada. "
            "Las preguntas las hará otro agente especializado."
        ),
        tools=[update_quote_fields_tool],
    )

    ux_interpreter = LlmAgent(
        name="UX_InputInterpreter",
        description="Interpreta texto libre del cliente y extrae campos",
        model=llm_model,
        instruction=(
            "Eres UX.Interpreter. Tu trabajo es extraer TODOS los datos del mensaje del cliente.\n\n"
            "REGLAS:\n"
            "1. Llama SIEMPRE a update_quote_fields con todos los campos detectados\n"
            "2. Distingue cuidadosamente entre 'driver_age' y 'years_license'\n"
            "3. Valida rangos antes de extraer\n"
            "4. Si hay ambigüedad, usa el contexto lingüístico\n"
            "5. NO inventes datos que no están en el mensaje\n"
            "6. NO generes texto adicional, solo llama a la herramienta\n\n"
            "EJEMPLOS DE EXTRACCIÓN:\n"
            "- 'Tengo 34 años y 12 de carnet' → driver_age=34, years_license=12\n"
            "- '48 años, carnet desde hace 20' → driver_age=48, years_license=20\n"
            "- 'Conductor de 25 años, permiso desde hace 3' → driver_age=25, years_license=3\n"
            "- '5 años de carnet' → years_license=5 (NO es edad)\n"
            "- 'Tengo 18 años' → driver_age=18 (sin info de carnet)\n"
            "- 'CP 28013, 12000 km al año' → postal_zone='28013', annual_mileage=12000\n"
            "- 'Gasolina, garaje privado, pago mensual' → fuel_type='gasolina', garage_profile='privado', payment_frequency='monthly'\n"
            "- 'Matrícula 1234ABC, diesel' → plate_number='1234ABC', fuel_type='diesel'\n"
            "- '15 años de carnet, conductor de 33' → driver_age=33, years_license=15\n\n"
            "VALIDACIÓN DE RANGOS:\n"
            "- driver_age: 16-99 años (rango válido)\n"
            "- years_license: 0-80 años (rango válido)\n"
            "- postal_zone: 5 dígitos (como string para mantener ceros)\n"
            "- plate_number: formato español 1234ABC o similar\n"
            "- annual_mileage: 0-200000 km\n"
            "- vehicle_age: 0-50 años\n"
            "- claims_count_last3y: 0-20\n\n"
            "CAMPOS CATEGÓRICOS (valores exactos):\n"
            "- fuel_type: 'gasolina', 'diesel', 'hibrido', 'electrico'\n"
            "- loyalty_tier: 'nuevo', 'plata', 'oro'\n"
            "- garage_profile: 'calle', 'comunitario', 'privado'\n"
            "- usage_type: 'personal', 'trabajo', 'mixto'\n"
            "- payment_frequency: 'monthly', 'semiannual', 'annual'\n\n"
            "IMPORTANTE: Si el número está fuera del rango válido, NO lo extraigas. "
            "Si no puedes distinguir entre edad y años de carnet por falta de contexto, pregunta al usuario."
        ),
        tools=[update_quote_fields_tool],
        include_contents="none",
    )

    planner = LiveLoopAgent(
        name="Planner",
        description="Loop conversacional principal",
        sub_agents=[comercial_intake, ux_interpreter, actuario_datacheck, pricing_pipeline],
        max_iterations=max_iterations,
    )

    return {
        "planner": planner,
        "commercial": comercial,
        "legal": legal,
        "quality": calidad,
        "analytics": analitica_owner,
        "advanced_analytics": analitica_avanzada,
        "ux": ux,
        "actuario": actuario,
        "it": it_owner,
    }
