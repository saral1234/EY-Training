# Capstone #2 Conversational Financial Statement Analyzer

Name: ____________ · Lab VM: hgenai__ · Date: 12 Dec 2026

## 1. Problem and user

The user is a Meridian corporate banking credit analyst reviewing Kaveri Textiles and Sahyadri Foods. Today, the analyst manually combines three years of statement data with annual-report notes, which is slow and increases the risk of inconsistent ratios or omitted risks. This assistant makes routine borrower analysis faster and more consistent while keeping sensitive credit decisions under human review. It is out of scope for executing loans, changing records, or replacing final credit judgement.

## 2. Architecture

```mermaid
flowchart TD
    START --> understand
    understand -->|in scope| analyse
    understand -->|out of scope| refuse
    analyse --> supervisor
    supervisor --> numbers
    supervisor --> notes
    supervisor -->|finish| writer
    numbers --> supervisor
    notes --> supervisor
    writer --> guardrail
    guardrail -->|red flag or unsafe| human_review
    guardrail -->|safe| finalize
    human_review --> finalize
    finalize --> END
    refuse --> END
```

The request mapper validates scope and extracts the company, year, and task. Deterministic rules calculate facts and red flags before an agent team selects relevant tools. A numbers analyst handles statements and ratios, while a notes reader searches annual-report extracts. The writer combines findings, the guardrail checks unsupported numbers, and red-flag reports pause for senior approval before finalization.

## 3. Integration points and design decisions

In this lab, the tools read a sample financials CSV and Markdown annual-report notes. Production integrations would retrieve controlled statement extracts from an ERP or document platform, preserve source identifiers in a document store or vector database, and obtain borrower context through the core banking API. Ratios and red flags use code because they are measurable, auditable, and should not depend on probabilistic model arithmetic. Agents are useful for selecting tools and synthesizing findings, but classification, calculations, guardrails, and approval routing remain deterministic. Human approval is required for red-flag reports and any guardrail concern before distribution.

## 4. How to run

Install the workspace dependencies with `python -m pip install -r requirements.txt`. Select this kit with `python day3/labs/lab7_capstone.py --kit p2`, run one test with `--only T3`, and run every stretch test with `--stretch`. Launch the browser demo using `streamlit run day3/capstone/ui.py --server.port 8502`. The required Azure model environment names are defined in `.env.example`; the values must remain outside source control. The implementation is in `day3/capstone/p2_fin_statements/agent.py`, with sample data in `data/financials.csv` and `data/notes/`, tests in `tests.json`, and presentation evidence in `CAPSTONE.md`, `graph.mmd`, and `eval_report.md`.

## 5. Agentic depth

The tools return figures, calculate ratios, summarize trends, search annual-report notes, and compare companies in a coded table. The supervisor chooses a numbers analyst or notes reader, then stops after the requested analysis is complete. Findings carry source tags such as `[F:...]`, `[R:...]`, or `[N:...]`, allowing the writer to cite evidence rather than inventing numbers. The in-memory LangGraph checkpointer maintains state and interrupts the graph for approval. A red-flag task or guardrail problem creates a human-review pause that can approve or reject the draft.

## 6. Enterprise readiness

The lab runs as a Python LangGraph application and can be deployed on Azure Container Apps or an enterprise Kubernetes platform. Production use should expose it behind FastAPI, move state to a Postgres checkpointer, isolate approval records in a queue, and retrieve source documents from authenticated internal services. Horizontal scaling is possible because most request state is externalized, while model calls remain bounded. Cost and latency for a measured run appear in `eval_report.md`. If the model is unavailable, deterministic calculations and data retrieval can still produce an error-safe result, or route the request to a human rather than fabricating an answer.

## 7. Governance and evaluation

Input handling rejects out-of-scope questions and prompt injection, while PII masking protects request text. Tools are read-only and expose only approved sample statement fields or notes. Output guardrails reject unsupported numbers and route flagged or red-flag reports for human approval. The audit trail records understand, rules, specialist, supervisor, guardrail, approval, and finalize steps. No real customer data or credentials are used. Evaluation output is preserved in `eval_report.md`, including passed tests, approval pauses, latency, token use, and any remaining failures.

## 8. Limitations and next steps

The current data is limited to two fictional borrowers and three reporting years. Search is a simple keyword selection over short Markdown extracts rather than a production retrieval system, and the checkpointer is in memory rather than durable. The next steps are to add approved enterprise data connections, replace the in-memory state with Postgres, and add stronger document retrieval with access controls. We should also expand regression tests, add authentication and cost controls, instrument LangSmith or Langfuse-style tracing, and run representative red-team and fairness evaluations before production use.
