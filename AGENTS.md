# ROUTEWISE coding-agent rules

1. Keep code simple, readable, and appropriate for a III-year CSE student to explain line by line.
2. Use plain-English comments only when they clarify non-obvious behavior. Follow the existing naming, formatting, and module boundaries.
3. Never put API keys, passwords, tokens, or other secrets in source, tests, screenshots, logs, commits, or documentation. Use local `.env` and deployment secrets; `.env.example` contains placeholders only.
4. Use only public or fictional sample travel data. Do not request or store real personal information.
5. Use parameterized SQL for every value. Never concatenate user/model input into SQL or execute model-provided code.
6. Do not add packages or change the technology stack without asking the project owner first. Prefer Python's standard library where suitable.
7. Change only the files named in the current prompt. If another file must change, explain why and wait for approval before editing it.
8. Before editing, inspect the named files and preserve existing work. Do not overwrite unrelated changes.
9. Keep `app.py` for Streamlit presentation, `backend.py` for reusable application logic, `db.py` for SQLite, `ai.py` for Gemini/RAG/tool handling, and `api.py` for FastAPI.
10. The only AI-callable tool is the validated `compare_routes` function. It uses seeded database data and cannot execute arbitrary code or SQL.
11. Do not claim live traffic, live schedules, real fares, map coverage, or successful AI/API behavior that was not verified. Clearly label sample values.
12. Surface AI/network/configuration failures clearly. Do not invent fallback answers or hide errors as successful responses; never reveal keys or stack traces to users.
13. For every prompt, first explain the plan and wait for the user's exact "yes" before editing. After editing, explain every change line by line and give exact test steps and expected results.
14. Run the smallest relevant test after a change. Report the exact command and whether it passed; do not claim unrun tests passed.
15. Keep the requested feature scope small. Do not refactor unrelated code or add optional features while MVP requirements remain unfinished.
