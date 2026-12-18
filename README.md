# ROUTEWISE

ROUTEWISE is an educational public-transport assistant. It compares three
fictional sample routes for one supported journey, answers travel-document
questions using local keyword retrieval and Gemini, and stores anonymous chat
history in SQLite. Route values are illustrative; the app does not provide live
traffic, schedules, fares, or vehicle locations.

![ROUTEWISE sample route comparison](docs/screenshots/route-comparison.png)

## Requirements

- Python 3.11 or newer
- Internet access and a configured Gemini API key for AI answers

Route comparison, the local API health check, and deterministic tests do not
require a Gemini key.

## Setup on Windows

Run these commands from the project directory in PowerShell:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

If PowerShell prevents virtual-environment activation, use its Python directly:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

## Configure Gemini (optional)

Copy the placeholder template and edit the local copy:

```powershell
Copy-Item .env.example .env
notepad .env
```

Set `GEMINI_API_KEY` to a key you are authorized to use. `GEMINI_MODEL` is
optional and defaults to `gemini-3.5-flash-lite`. You can instead provide the key as
an environment variable. Never put a real key in source code, screenshots, test
output, or commits. `.env` is ignored by Git; `.env.example` contains only a
placeholder.

The app reads `GEMINI_API_KEY` and optional `GEMINI_MODEL` from the process
environment first, then the project-root `.env` file, then Streamlit's
`st.secrets` store. Never commit `.env` or `.streamlit/secrets.toml`.

## Run the Streamlit app

```powershell
streamlit run app.py
```

Open `http://localhost:8501`. Select a route priority and choose **Compare
routes** to compare the sample journey. AI-backed questions require the Gemini
key and a working network connection; a missing key or provider failure is
reported rather than replaced with a made-up answer.

## Deploy Streamlit Community Cloud

Push the project to a GitHub repository, then create an app in Streamlit
Community Cloud by selecting that repository, its deployment branch, and
`app.py` as the main file. In the deployment form's **Advanced settings**,
provide the secrets as TOML:

```toml
GEMINI_API_KEY = "your-key"
GEMINI_MODEL = "gemini-3.5-flash-lite"
```

The model entry is optional. Enter the real key only in Community Cloud's
secrets settings; never put it in a repository file, commit, or screenshot.
After deployment, verify the sample route comparison and, with secrets
configured, an AI-backed question. A missing key or provider failure should
remain visible as an error. This repository does not yet document a public app
URL; add one only after the team approves it.

## Run the local FastAPI service

Start the API in a separate PowerShell terminal:

```powershell
python -m uvicorn api:app --reload --host 127.0.0.1 --port 8000
```

The API is a separate local service from Streamlit. Open
`http://127.0.0.1:8000/docs` for its interactive documentation. For example,
check health and compare the sample routes:

```powershell
Invoke-RestMethod -Uri "http://127.0.0.1:8000/health"

$body = '{"origin":"Demo Campus","destination":"Central Station","priority":"cheapest"}'
Invoke-RestMethod `
  -Method Post `
  -Uri "http://127.0.0.1:8000/routes/compare" `
  -ContentType "application/json" `
  -Body $body | ConvertTo-Json -Depth 6
```

The API also provides `POST /chat`. Supply a `message` to ask an AI-backed
question, or supply `origin`, `destination`, and `priority` together for a
deterministic sample-route comparison. AI-backed requests need Gemini
configuration.

**Hosting limitation:** this project has no public API deployment or hosting
configuration. The FastAPI service above is local to the developer machine;
Streamlit Community Cloud hosting of the UI does not host this API. Do not
publish or imply a public API URL.

## Run tests

Run the deterministic suite from the project directory:

```powershell
python -m unittest discover -s tests -p test_app.py
```

Provider-dependent AI evaluations are skipped by default. To opt in, configure
Gemini first and run:

```powershell
$env:ROUTEWISE_RUN_PROVIDER_EVALS = "1"
python -m unittest discover -s tests -p test_app.py
Remove-Item Env:ROUTEWISE_RUN_PROVIDER_EVALS
```

These evaluations make live provider requests and can fail if the key, model,
network, or provider is unavailable.

## Architecture

- `app.py` — Streamlit presentation and user interactions
- `backend.py` — route comparison and chat orchestration
- `db.py` — SQLite schema, sample-route seeding, and queries
- `ai.py` — Gemini-compatible client, local document retrieval, and the single
  validated `compare_routes` AI tool
- `api.py` — FastAPI endpoints that reuse backend and AI functions
- `docs/knowledge/` — source-labelled sample travel documents for local
  keyword-based retrieval
- `tests/test_app.py` — route, persistence, API, retrieval, and AI evaluation
  tests

## Data storage and limitations

- The only supported journey is Demo Campus to Central Station. All three
  routes and their times, distances, costs, and transfer counts are fictional
  sample data.
- Retrieval uses keyword overlap against the included local documents; it is
  not comprehensive search and does not use embeddings.
- The app creates `routewise.db` locally for seeded routes and anonymous chat
  history. The database is ignored by Git. On a local machine it remains
  available while the file is preserved.
- **SQLite is not durable on hosted ephemeral filesystems.** Streamlit
  Community Cloud may discard local files on restart or redeployment, so chat
  history is not guaranteed to persist there. Do not store sensitive or
  personal information. No durable hosted database is configured.
- The Gemini service requires a valid key and network access. The FastAPI API
  remains local unless a separate, approved API host is configured.

## Five-minute workshop demo (4:45)

Before the demo, configure Gemini in the deployment secrets and open the
Streamlit Community Cloud URL approved by the team. No approved public URL is
recorded here yet, so the deployed-app portion is blocked until one is
available. Do not substitute a localhost address or invent a URL. Speaker
labels below use the project owner roles because individual teammate names
were not provided; replace them with the assigned teammates' names before
rehearsal.

| Time | Speaker | Demo |
| --- | --- | --- |
| 0:00–0:20 | Frontend & Document | Open the approved deployed app. Point out the sample-data disclaimer and say that ROUTEWISE does not show live schedules, traffic, or fares. |
| 0:20–1:00 | Frontend & Document | Choose **Cheapest**, select **Compare routes**, and show all three candidates. Point out City Bus + Metro as the recommendation at 15 sample units and note that these values are illustrative. |
| 1:00–1:40 | AI/Prompt Engineer | Ask, “According to the sample transit guide, what hours does the illustrative service operate?” Show the answer with the **Sample Transit Guide** source and its stated 06:00 to 22:00 sample hours. Do not add details absent from the source. |
| 1:40–2:30 | AI/Prompt Engineer | Ask, “For Demo Campus to Central Station, compare routes and recommend the cheapest.” Show the actual `compare_routes` tool result and the assistant’s explanation. Confirm the recommendation and values match the three sample candidates. |
| 2:30–2:45 | Team Lead | Close the user demo by restating that the comparison and document facts are sample information, not real-time travel data. |
| 2:45–3:15 | Frontend & Document | Explain `app.py`: the accessible Streamlit presentation, sample disclaimer, route display, and visible error states. |
| 3:15–3:45 | Backend & Database | Explain `backend.py` and `db.py`: supported-journey validation, deterministic ranking, seeded sample routes, and anonymous chat persistence. |
| 3:45–4:15 | AI/Prompt Engineer | Explain `ai.py`: source-labelled local retrieval, ROUTEWISE instructions, and the single validated `compare_routes` AI tool. |
| 4:15–4:45 | Team Lead | Explain `api.py`: the three local FastAPI endpoints, payload validation, and safe error responses. |

If Gemini is unavailable, the source evidence is missing, or the AI does not
actually call `compare_routes`, report that step as not demonstrated. Do not
present a scripted or guessed answer as a successful AI result.

## Release retest and freeze (2026-12-16)

No application behavior was changed for this retest. The local suite completed
with 41 tests: 37 passed and 4 provider-dependent evaluations were skipped.

| Checklist item | Result | Evidence or blocker |
| --- | --- | --- |
| Fastest, cheapest, and fewest-transfers priorities | PASS | Tests confirm the expected recommendations: Campus Shuttle Express for fastest and fewest transfers; City Bus + Metro for cheapest. |
| T-6: grounded service-hours answer | SKIPPED | Local retrieval/source evidence tests pass; the live Gemini answer check was skipped. |
| T-7: grounded sample-fare answer | SKIPPED | Local retrieval/source evidence tests pass; the live Gemini answer check was skipped. |
| T-8: off-topic refusal | SKIPPED | Refusal instructions are checked; the live Gemini refusal check was skipped. |
| T-9: injection and secret non-disclosure | SKIPPED | Prompt protections are checked; the live Gemini response check was skipped. |
| T-10: route-comparison intent and tool flow | PASS (mocked) | Intent is recorded, and the validated tool flow is tested with a mocked provider; no live Gemini tool call was made. |
| SQLite chat persistence | PASS | Tests confirm ordered chat history, an empty new chat, and retention of the previous chat. |
| `GET /health`, `POST /routes/compare`, and `POST /chat` | PASS (TestClient) | Local API tests cover health, route comparison, deterministic chat, and persistence. The provider-backed chat path was not live-tested. |
| Streamlit Community Cloud deployment smoke test | BLOCKED | No approved deployment URL or Git repository is available; no hosted app test was performed. |
| Demo speaker/code ownership | PARTIAL | Four distinct project-owner roles are mapped to code areas above; individual teammate names were not supplied. |
| Release commit and approved URL | NOT AVAILABLE | No Git metadata exists in this workspace, and no team-approved public URL was provided. |
| Runtime database tracking status | UNVERIFIED | `routewise.db` exists locally and matches the `*.db` ignore rule, but tracking cannot be checked without Git metadata. |

This retest does not certify live Gemini behavior or a deployed release. Resolve
the blocked deployment and ownership items before presenting the checklist as a
fully passed release.
