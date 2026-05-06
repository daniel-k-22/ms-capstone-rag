# Conflict-Aware Self-Healing RAG for Supply Chain Decision Support

Masters-phase prototype for a supply chain decision-support tool.

The system uses:

```text
real retail transaction data
synthetic supply chain conflict scenarios
local RAG retrieval
RAG case-based decisioning
feedback-driven self-healing
optional LLM explanations
evaluation metrics
```

## Main Documentation

Read the complete beginner-friendly and business-friendly guide here:

[docs/TECHNICAL_DOCUMENTATION.md](docs/TECHNICAL_DOCUMENTATION.md)

It explains:

```text
business purpose
technical architecture
required resources
setup steps
how to run
how RAG works
how feedback learning works
how optional LLMs work
cost notes
evaluation metrics
troubleshooting
```

## Quick Start

From the project folder:

```bash
cd /Users/daniel22/Desktop/Desktop/Education/Walsh_DBA/DBA/Capstone/code
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python3 -m src.data.prepare --format parquet
python3 -m src.data.generate_scenarios --format parquet --sample-size 400
python3 -m src.data.build_rag_index
python3 -m src.evaluation --limit 100
python3 -m src.self_healing_evaluation --train-size 80 --test-size 120
```

Run the UI:

```bash
python3 -m streamlit run app/streamlit_app.py --server.port 8501 --server.fileWatcherType poll
```

Then open:

```text
http://localhost:8501
```

## Default Cost

The default implementation is open-source-first and costs `$0` in API usage:

```text
ChromaDB RAG retrieval: free
RAG case-based decision engine: free
SQLite feedback memory: free
LLM: optional
```

Use Ollama for local LLM explanations with no API token cost, or OpenAI-compatible APIs only if you want a paid comparison.
