"""Streamlit browser interface for the Conflict-Aware Self-Healing Supply Chain RAG system.

Provides a single-page UI where a planner can enter a free-text decision query,
optionally specify a stock code, toggle RAG retrieval, feedback memory, and LLM
decision mode, and view the full structured recommendation including explanation,
retrieved scenarios, and feedback context.

Run:
    python3 -m streamlit run app/streamlit_app.py --server.port 8501 --server.fileWatcherType poll
"""

import streamlit as st

from src.decision import generate_decision
from src.schema import DecisionRequest

st.set_page_config(page_title="Self-Healing Supply Chain RAG", layout="wide")

st.title("Conflict-Aware Supply Chain Decision Support")

query = st.text_input("Decision query", "Should I reorder this product?")
stock_code = st.text_input("Stock code", "")
use_rag = st.toggle("Use RAG retrieval", value=True)
use_feedback = st.toggle("Use feedback memory", value=True)
use_llm = st.toggle("Use LLM explanation", value=False)
llm_provider = st.selectbox("LLM provider", ["none", "ollama", "openai"])
llm_model = st.text_input("LLM model", "llama3.1:8b" if llm_provider == "ollama" else "gpt-4.1-nano")

if st.button("Generate recommendation", type="primary"):
    request = DecisionRequest(
        query=query,
        stock_code=stock_code or None,
        use_rag=use_rag,
        use_feedback=use_feedback,
        use_llm=use_llm,
        llm_provider=llm_provider,
        llm_model=llm_model,
    )
    try:
        response = generate_decision(request)
    except FileNotFoundError as exc:
        st.error(str(exc))
    else:
        st.metric("Decision", response.decision.value)
        st.metric("Confidence", response.confidence)
        st.metric("Latency ms", response.latency_ms)
        st.metric("Estimated LLM cost", f"${response.estimated_cost_usd:.8f}")
        st.write(response.explanation)
        st.caption(f"Retrieval method: {response.retrieval_method}")
        st.caption(f"Feedback used: {response.feedback_used}")
        st.caption(f"Self-healing action: {response.self_healing_action}")
        st.caption(f"Explanation source: {response.explanation_source}")
        st.caption(f"LLM: {response.llm_provider} / {response.llm_model}")
        st.caption(f"Retrieved scenarios: {', '.join(response.retrieved_ids)}")
        with st.expander("Retrieved RAG context"):
            for item in response.retrieved_context:
                st.write(item)
        with st.expander("Feedback memory context"):
            for item in response.feedback_context:
                st.write(item)
