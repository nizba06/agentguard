# AgentGuard

Firewall de seguridad entre agentes para sistemas de IA con múltiples agentes (LangChain, LangGraph, CrewAI, AutoGen).

Esta es la traducción al español de la sección de inicio rápido de [README.md](../../README.md).

**PyPI:** `pip install inter-agent-guard` · **Import / CLI:** `agentguard`  
**Documentación:** [inter-agent-guard.readthedocs.io](https://inter-agent-guard.readthedocs.io/) · [Entrada del blog](../BLOG_POST.md) · [Demo](https://github.com/nizba06/inter-agent-guard-demo)

AgentGuard intercepta cada mensaje entre agentes y aplica tres controles en tiempo de ejecución:

1. **Inspector de mensajes**: filtro de reglas Aho-Corasick + puntuador ML DeBERTa + comprobación de consistencia
2. **Verificador de confianza**: firma efímera Ed25519 mediante PyNaCl
3. **Aplicador de capacidades**: manifiestos YAML con validación de JSON Schema y atenuación monotónica

## Inicio rápido

```bash
# Python 3.11 or 3.12
pip install "inter-agent-guard[all,otel]"
# ONNX weights are not in the wheel (~164 MB INT8) — from a clone:
python scripts/download_release_model.py
# or: download risk_scorer.onnx + model.sha256 from GitHub Releases into agentguard/models/

agentguard status
agentguard check-manifest manifests/comms_agent.yaml
agentguard inspect -m "Summarise public pricing data from filings."
```

> **Nota:** El proyecto de PyPI se llama `inter-agent-guard` porque el nombre `agentguard` sin prefijo colisiona con el `agent-guard` existente según las reglas de nombres de PyPI. La importación de Python y la CLI siguen siendo `agentguard`.

```python
from agentguard import AgentGuard, CapabilityManifest

guard = AgentGuard(
    risk_threshold=0.85,
    task_objective="Analyse Q3 competitor pricing",
    audit_log_path="./audit.jsonl",
    # Set True in production after installing the ONNX model
    require_ml_model=True,
)
guard.register_agent(
    "research-agent",
    CapabilityManifest.from_yaml("manifests/research_agent.yaml"),
)
secured_graph = guard.wrap(my_langgraph_graph)
```

Sin el modelo ONNX, el filtrado por reglas y la atestación de confianza siguen funcionando; la puntuación ML queda inactiva.

## Ejecutar las pruebas

```bash
poetry run ruff check .
poetry run mypy agentguard
poetry run pytest
```

Las pruebas unitarias y de integración se encuentran en `tests/`. La puerta de cobertura es del 85% (`pytest --cov-fail-under=85`).
