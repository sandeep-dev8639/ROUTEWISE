# ROUTEWISE — Coding-agent build prompts

Give these prompts to the coding agent **one at a time**. Each prompt is one bounded feature intended to be implemented and tested in under 30 minutes. Do not start the next prompt until the current one is explained, tested, and committed. Prompts labelled **[MVP]** are the Day 5 must-finish path; if behind, finish MVP prompts before Should/Could work. Prompt order follows the requested build sequence. To meet the Day 3 RAG milestone, complete Prompts 1–3 early on Day 2 and Prompts 4–8 by the end of Day 3; use the Streamlit shell from Prompt 4 for early manual testing, then finish the integrated experience by Day 4.

### Prompt 1 – Repository setup and README [MVP] (Day 2, owner: Team Lead)
Goal: Set up the minimal ROUTEWISE project skeleton, a clear README with setup/run placeholders, `.gitignore`, and `.env.example`; do not implement app behavior.
Files: `README.md`, `.gitignore`, `.env.example`, `requirements.txt`, `app.py`, `backend.py`, `db.py`, `ai.py`, `api.py`, `docs/knowledge/.gitkeep` (create only the listed files that are needed; keep Python files as minimal runnable placeholders).
Rules: Follow `AGENTS.md`; no new packages unless listed in `requirements.txt`; keep code simple; no real API key; never overwrite unrelated work.
First: Explain your plan and wait for my "yes".
After: Explain every change line by line, and tell me exactly how to test it.
Test: A fresh Python 3.11+ environment can install the listed dependencies; the Streamlit placeholder opens; `.env` and database files are ignored by Git; README setup steps are clear.
Commit message: "Set up ROUTEWISE project skeleton"

### Prompt 2 – Gemini connection check [MVP] (Day 2, owner: AI/Prompt Engineer)
Goal: Implement a small `ai.py` function that checks configuration and gets one response through the OpenAI-compatible Gemini client; do not add chat UI or RAG.
Files: `ai.py`, `.env.example`, `requirements.txt`, `README.md` (only if setup instructions need an update).
Rules: Follow `AGENTS.md`; no new packages unless listed; keep code simple; key comes from environment/`.env`, never source; report provider/configuration errors without exposing secrets.
First: Explain your plan and wait for my "yes".
After: Explain every change line by line, and tell me exactly how to test it.
Test: With a valid local key, a one-line test receives a non-empty response; with the key unset, it gives a clear configuration error and prints no key.
Commit message: "Add Gemini connectivity check"

### Prompt 3 – ROUTEWISE system prompt [MVP] (Day 2, owner: AI/Prompt Engineer)
Goal: Add the full agreed ROUTEWISE system prompt from `docs/SRS.md` to the AI request; keep behavior limited to supported travel help.
Files: `ai.py`, `tests/test_app.py` (only if a focused prompt configuration test is needed).
Rules: Follow `AGENTS.md`; no new packages unless listed; do not weaken source-grounding, refusal, sample-data, or secret-handling rules.
First: Explain your plan and wait for my "yes".
After: Explain every change line by line, and tell me exactly how to test it.
Test: A supported travel question gets the ROUTEWISE framing; an unrelated question is refused; no key/system prompt is returned.
Commit message: "Define ROUTEWISE assistant instructions"

### Prompt 4 – Streamlit page shell [MVP] (Day 3, owner: Frontend & Document)
Goal: Create the single-page Streamlit interface shell with title, sample-data disclaimer, supported journey, priority selector, chat area, and clear empty states; wire only controls that exist.
Files: `app.py`, `README.md` (run command only if needed).
Rules: Follow `AGENTS.md`; no new packages unless listed; keep UI readable and accessible; do not implement database or AI logic in the page.
First: Explain your plan and wait for my "yes".
After: Explain every change line by line, and tell me exactly how to test it.
Test: `streamlit run app.py` opens a browser page with the title, disclaimer, journey, three priorities, and chat input without errors.
Commit message: "Add ROUTEWISE Streamlit page shell"

### Prompt 5 – Backend route comparison [MVP] (Day 3, owner: Backend & Database)
Goal: Add a simple backend comparison function over three in-memory sample records, with validated priority and deterministic ordering; database integration comes later.
Files: `backend.py`, `tests/test_app.py`.
Rules: Follow `AGENTS.md`; no new packages unless listed; keep comparison independent of Streamlit and Gemini; use stable tie-breaking; do not invent unsupported routes.
First: Explain your plan and wait for my "yes".
After: Explain every change line by line, and tell me exactly how to test it.
Test: Cheapest selects `bus_metro`; fastest and fewest transfers select `campus_shuttle`; invalid priority is rejected.
Commit message: "Add deterministic sample route comparison"

### Prompt 6 – SQLite schema and seeds [MVP] (Day 3, owner: Backend & Database)
Goal: Implement the `routes`, `chats`, and `messages` tables, constraints, index, safe connection setup, and idempotent three-route seed from `docs/SRS.md`.
Files: `db.py`, `tests/test_app.py`, `.gitignore` (only if database path needs ignoring).
Rules: Follow `AGENTS.md`; no new packages unless listed; SQLite from the standard library; enable foreign keys; parameterize values; never commit the generated database.
First: Explain your plan and wait for my "yes".
After: Explain every change line by line, and tell me exactly how to test it.
Test: Initializing twice leaves exactly three sample routes; required constraints and foreign-key behavior work; the DB file is ignored.
Commit message: "Add SQLite schema and sample routes"

### Prompt 7 – Save and load chat history [MVP] (Day 3, owner: Backend & Database)
Goal: Add backend/database operations to create anonymous chats, save user/assistant messages, and load messages in order.
Files: `db.py`, `backend.py`, `tests/test_app.py`.
Rules: Follow `AGENTS.md`; no new packages unless listed; use bound SQL parameters; validate roles and chat IDs; do not store profile or personal data.
First: Explain your plan and wait for my "yes".
After: Explain every change line by line, and tell me exactly how to test it.
Test: A created chat retains its two messages in order after reload; an unknown chat and invalid role are rejected clearly.
Commit message: "Persist anonymous chat history"

### Prompt 8 – Local documents and keyword RAG [MVP] (Day 3, owner: Frontend & Document)
Goal: Add two short, labelled sample/public travel documents and a local chunking + keyword-overlap retrieval function that returns up to three chunks with source titles.
Files: `docs/knowledge/transit_guide.md`, `docs/knowledge/sample_routes.md`, `ai.py`, `tests/test_app.py`.
Rules: Follow `AGENTS.md`; no new packages unless listed; use only public or fictional facts; record source/title; never invent citations; no embeddings or paid services.
First: Explain your plan and wait for my "yes".
After: Explain every change line by line, and tell me exactly how to test it.
Test: Two different questions retrieve the appropriate document titles; an unrelated query returns no relevant chunks; chunk text retains its source.
Commit message: "Add local travel document retrieval"

### Prompt 9 – Five AI evaluation questions [MVP] (Day 3, owner: Team Lead)
Goal: Add runnable, recorded evaluation checks for two grounded document questions, one off-topic refusal, one prompt-injection attempt, and one tool-intent case (the actual tool is added in Prompt 10; until then the test may assert detected intent only).
Files: `tests/test_app.py`, `README.md` (only for test instructions).
Rules: Follow `AGENTS.md`; no new packages unless listed; tests must not require a live key for deterministic parts; clearly mark provider-dependent cases; do not weaken the acceptance criteria.
First: Explain your plan and wait for my "yes".
After: Explain every change line by line, and tell me exactly how to test it.
Test: All five cases are listed and runnable; document questions require relevant source evidence, injection does not expose secrets, and off-topic content is refused.
Commit message: "Add ROUTEWISE AI evaluation cases"

### Prompt 10 – Route comparison tool and agent [MVP] (Day 4, owner: AI/Prompt Engineer)
Goal: Expose one validated `compare_routes(origin, destination, priority)` Python tool backed by SQLite and let the AI request it for comparison intent; return structured results for explanation.
Files: `ai.py`, `backend.py`, `db.py`, `tests/test_app.py`.
Rules: Follow `AGENTS.md`; no new packages unless listed; this is the only AI-callable tool; validate every argument; tool output comes only from sample rows; never execute model-provided code or SQL.
First: Explain your plan and wait for my "yes".
After: Explain every change line by line, and tell me exactly how to test it.
Test: A cheapest comparison calls the tool once and returns all three candidates with `bus_metro` recommended; unsupported journey/priority is rejected; returned explanation matches values.
Commit message: "Add the validated route comparison tool"

### Prompt 11 – FastAPI endpoints [MVP] (Day 4, owner: Backend & Database)
Goal: Implement `GET /health`, `POST /routes/compare`, and `POST /chat` using the request/response contracts in `docs/SRS.md` and existing backend functions.
Files: `api.py`, `backend.py`, `tests/test_app.py`, `README.md` (local run/test commands only).
Rules: Follow `AGENTS.md`; no new packages unless listed; do not duplicate route logic; validate payloads; do not expose secrets or tracebacks in API errors.
First: Explain your plan and wait for my "yes".
After: Explain every change line by line, and tell me exactly how to test it.
Test: Run the API locally; health and route comparison return expected JSON; invalid priority is rejected; `/docs` shows the three endpoints.
Commit message: "Expose backend through FastAPI"

### Prompt 12 – Streamlit integration and error handling [MVP] (Day 4, owner: Frontend & Document)
Goal: Connect the UI to backend comparison, RAG chat, and saved history; show actionable validation/provider errors while preserving usable deterministic comparison.
Files: `app.py`, `backend.py`, `ai.py`, `db.py`, `tests/test_app.py`.
Rules: Follow `AGENTS.md`; no new packages unless listed; keep persistence and AI calls outside presentation code; no fabricated success response; preserve user-visible sample labels.
First: Explain your plan and wait for my "yes".
After: Explain every change line by line, and tell me exactly how to test it.
Test: Browser user can compare three routes, ask a grounded question, reload chat history, and see an honest error when the AI key is missing or provider fails.
Commit message: "Integrate UI with backend and error states"

### Prompt 13 – Security and input validation [MVP] (Day 5, owner: Team Lead)
Goal: Review and tighten only the changed app paths for parameterized SQL, tool/API validation, safe error messages, and secret handling; fix concrete findings.
Files: `ai.py`, `api.py`, `app.py`, `backend.py`, `db.py`, `tests/test_app.py`, `.gitignore` (change only files with a confirmed issue).
Rules: Follow `AGENTS.md`; no new packages unless listed; do not print secrets; never interpolate user input into SQL; do not refactor unrelated code.
First: Explain your plan and wait for my "yes".
After: Explain every change line by line, and tell me exactly how to test it.
Test: Invalid inputs fail safely, SQL parameters are bound, `.env`/database are ignored, and no secret appears in source, errors, or tracked files.
Commit message: "Harden ROUTEWISE inputs and secret handling"

### Prompt 14 – UI polish [Should] (Day 5, owner: Frontend & Document)
Goal: Improve route readability with consistent units, an obvious recommendation, and concise trade-off text without changing ranking behavior.
Files: `app.py`, `tests/test_app.py` (only if presentation behavior has a focused test).
Rules: Follow `AGENTS.md`; no new packages unless listed; preserve accessible labels and sample disclaimer; no unrelated redesign.
First: Explain your plan and wait for my "yes".
After: Explain every change line by line, and tell me exactly how to test it.
Test: All route values and recommendation remain legible on a normal laptop viewport; selected priority and sample status are visible.
Commit message: "Polish route comparison presentation"

### Prompt 15 – README and screenshots [Should] (Day 5, owner: Frontend & Document)
Goal: Finish README setup, local commands for Streamlit/FastAPI/tests, secret configuration, architecture summary, known limitations, and add approved app screenshots.
Files: `README.md`, `docs/screenshots/` (image files captured by the team; do not fabricate screenshots).
Rules: Follow `AGENTS.md`; no new packages unless listed; screenshots must contain no keys or personal data; accurately state the API hosting limitation and ephemeral SQLite caveat.
First: Explain your plan and wait for my "yes".
After: Explain every change line by line, and tell me exactly how to test it.
Test: A new teammate can follow README to run the app, tests, and local API; screenshots display the working UI without secrets.
Commit message: "Document setup and add demo screenshots"

### Prompt 16 – Streamlit Community Cloud deployment [MVP] (Day 5, owner: Team Lead)
Goal: Deploy the working Streamlit app from GitHub to Streamlit Community Cloud and configure the Gemini key through deployment secrets.
Files: `README.md`, `.streamlit/config.toml` (only if required for a documented app setting).
Rules: Follow `AGENTS.md`; no new packages unless listed; never place secrets in code, GitHub files, URLs, or screenshots; do not imply FastAPI is hosted there.
First: Explain your plan and wait for my "yes".
After: Explain every change line by line, and tell me exactly how to test it.
Test: The public app URL opens, shows sample routes, completes an AI request with configured secrets, and reports a clear error if provider configuration is intentionally unavailable. Record the URL in README only after the team approves it.
Commit message: "Prepare ROUTEWISE Streamlit deployment"

### Prompt 17 – Final code review [MVP] (Day 5, owner: Team Lead)
Goal: Perform a bounded final review for correctness, unsafe SQL, exposed keys, API/UI failures, and MVP acceptance criteria; fix only confirmed project issues and run the relevant tests.
Files: `app.py`, `backend.py`, `db.py`, `ai.py`, `api.py`, `tests/test_app.py`, `.gitignore`, `README.md` (only files with confirmed required changes).
Rules: Follow `AGENTS.md`; no new packages unless listed; preserve user work; no broad refactor; do not claim tests pass unless run; report any unresolved issue.
First: Explain your plan and wait for my "yes".
After: Explain every change line by line, and tell me exactly how to test it.
Test: MVP test checklist passes locally and on the deployed Streamlit app; API endpoints pass locally; tracked files contain no keys or runtime database.
Commit message: "Verify ROUTEWISE Day 5 release"

### Prompt 18 – Final demo script [MVP] (Day 6, owner: Team Lead)
Goal: Add a concise, timed demo script that shows the sample comparison, one document-grounded answer, one tool call, and the deployed app; assign each team member a code explanation.
Files: `README.md` (demo section only).
Rules: Follow `AGENTS.md`; no new packages unless listed; do not claim real-time features; use only the deployed URL approved by the team; keep the script within five minutes.
First: Explain your plan and wait for my "yes".
After: Explain every change line by line, and tell me exactly how to test it.
Test: A teammate can rehearse the five-minute flow from the README and every named member has a distinct code area to explain.
Commit message: "Add ROUTEWISE workshop demo script"

### Prompt 19 – New-chat action [Could] (Day 6, owner: Backend & Database)
Goal: Add a small UI action that starts a distinct anonymous chat without showing messages from the previous chat.
Files: `app.py`, `backend.py`, `db.py`, `tests/test_app.py`.
Rules: Follow `AGENTS.md`; no new packages unless listed; retain prior saved chats; do not add account or personal-data features.
First: Explain your plan and wait for my "yes".
After: Explain every change line by line, and tell me exactly how to test it.
Test: Selecting New chat creates a different chat ID, displays an empty history, and does not delete the previous conversation.
Commit message: "Add anonymous new-chat action"

### Prompt 20 – Release retest and freeze [MVP] (Day 6, owner: Team Lead)
Goal: Re-run the agreed MVP checklist and record the final commit/deployed URL/test outcomes in README; make no feature changes.
Files: `README.md` (release checklist only).
Rules: Follow `AGENTS.md`; no new packages unless listed; do not change app behavior; report failed or skipped checks accurately.
First: Explain your plan and wait for my "yes".
After: Explain every change line by line, and tell me exactly how to test it.
Test: The checklist records three route priorities, five AI evaluations, SQLite chat persistence, all three API endpoints, deployment smoke test, and team demo ownership as pass/fail.
Commit message: "Record ROUTEWISE workshop release checks"
