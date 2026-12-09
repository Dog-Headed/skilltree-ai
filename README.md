<div align="center">

<img src="docs/assets/readme/logo.svg" width="72" alt="SkillTree AI logo">

# SkillTree AI

**Say what you want to learn. Watch it grow into a tree.**

An AI learning agent that breaks a goal into knowledge nodes with real prerequisites,<br>
then teaches, answers follow-up questions and quizzes you, one node at a time.<br>
Every node you pass grows a leaf.

**English** · [简体中文](README.zh-CN.md) · [Getting started](docs/GETTING_STARTED.md) · [Development guide](docs/DEVELOPMENT.md)

<img alt="Python 3.11" src="https://img.shields.io/badge/Python-3.11-3776AB?logo=python&logoColor=white">
<img alt="LangGraph" src="https://img.shields.io/badge/LangGraph-agent%20graphs-1C3C3C">
<img alt="FastAPI" src="https://img.shields.io/badge/FastAPI-backend-009688?logo=fastapi&logoColor=white">
<img alt="SQLite" src="https://img.shields.io/badge/SQLite-local%20first-003B57?logo=sqlite&logoColor=white">
<img alt="No frontend build" src="https://img.shields.io/badge/frontend-zero%20build-687b36">

<br><br>

<img src="docs/assets/readme/growth.gif" width="720" alt="A 12-node introductory psychology route replaying its growth: a trunk rises from the soil, branches out and sprouts new buds">

<sub>A 12-node route planned by a real model for “learn psychology from scratch”. The soil is what you already know; the higher a node, the more prerequisites it needs. The first node has been passed and grew a leaf; nodes you can study next sprout as buds.</sub>

</div>

---

## Why it is different

- **🌱 Your path is a real dependency graph, not a table of contents.** Every node has prerequisites, observable learning objectives and an estimated duration. When a node needs several prerequisites, their branches merge beneath it.
- **🍃 A leaf grows only when you have actually learned it.** Lessons and follow-up questions lead to a formal quiz; text answers are graded against frozen rubrics. Code-owned guards check objectives, pass thresholds and prerequisites before a node counts as passed. A model's say-so is not enough.
- **🔁 Not passing is not the end.** Diagnosis decides whether to remediate a weak objective, go back to a prerequisite, or collect more evidence.
- **📚 Learn from your own material.** Paste text or import TXT/Markdown, plus PDF, Word, Excel and PowerPoint; lessons cite sources you can open. Without material, the AI drafts clearly labelled notes.
- **💾 Close the laptop; your progress stays.** Learning facts and graph state live in SQLite. Request identities make retries safe: a network drop, a restart or a double click does not count an answer twice.

## New: Streaming interactive lessons

The first lesson and follow-up replies can show step-by-step cards, switchable comparisons, and ungraded quick checks. Text streams in place, and each complete, validated card appears in the same reply as it becomes available. Quick checks give feedback without counting as quiz attempts.

SkillTree uses [Vercel json-render](https://github.com/vercel-labs/json-render) to draw these cards from validated data and a fixed set of components.

<img src="docs/assets/readme/interactive-tutor.jpg" width="760" alt="SkillTree redstone lesson showing a switchable comparison and feedback from an ungraded quick check">

<sub>Screenshot from a real redstone lesson: switch between input states, then try a quick check and see the explanation.</sub>

## How a learning session flows

```mermaid
flowchart LR
    A([What do you want to learn?]) --> B[AI scopes the goal<br>and plans a dependency route]
    B --> C{You preview, adjust<br>and confirm the route}
    C --> D[Study the current node<br>lesson · sources · follow-ups]
    D --> E[Quiz<br>choice · numeric · text]
    E --> F[Grading and diagnosis]
    F -->|passed| G([🍃 A leaf grows<br>the next node unlocks])
    F -->|almost| H[Remediate the objective<br>that fell short]
    F -->|shaky foundation| I[Revisit a prerequisite]
    H --> E
    I --> D
    G --> D
```

## A look inside

All screenshots are the real running interface with a real model (2026-10-27, an isolated demo store). The interface is currently in Chinese.

### Every subject grows its own tree

<img src="docs/assets/readme/subjects.png" alt="Three growth graphs side by side: psychology, Python programming and spoken English, each with its own leaf shape and colour">

Psychology (12 nodes), Python (12 nodes) and spoken English (9 nodes), each planned by the model from knowledge dependencies. Each subject gets its own leaf and colour: ginkgo for general subjects, fern for programming, flowering vine for languages, pine needles for mathematics. Crowded layers stagger into a crown, so even wide routes keep every label legible.

### The learning desk: read, check sources, ask anything

<table>
<tr>
<td width="64%"><img src="docs/assets/readme/desk.png" alt="Learning desk: mini graph, this node's objectives and remaining attempts on the left; the lesson on the right"></td>
<td width="36%"><img src="docs/assets/readme/dialogue.png" alt="Follow-up dialogue: the learner asks how a variable differs from a spreadsheet cell; the AI answers with a budgeting example"></td>
</tr>
<tr>
<td>The rail always answers three questions: what you are learning, what you should be able to do afterwards, and how many attempts remain.</td>
<td>Follow-ups are a visible conversation, and the tutor says when an answer goes beyond the material.</td>
</tr>
</table>

### Quiz and result: see exactly where you stand

<table>
<tr>
<td width="50%"><img src="docs/assets/readme/quiz.png" alt="Spoken-English quiz with single-choice and written questions"></td>
<td width="50%"><img src="docs/assets/readme/result.png" alt="Result page: this leaf has grown, with one bar and a pass line per learning objective"></td>
</tr>
<tr>
<td>A focused quiz; drafts are saved locally, and missing answers are pointed out by number.</td>
<td>One bar per objective, with the pass line marked. When you pass, the next node sprouts on the graph.</td>
</tr>
</table>

### Your garden · light and dark · phone

<img src="docs/assets/readme/garden.png" alt="My garden: a large “continue where you left off” card and the other learning trees">

<table>
<tr>
<td width="46%"><img src="docs/assets/readme/light-dark.png" alt="The same tree split between light and dark appearance"></td>
<td width="54%"><img src="docs/assets/readme/mobile.png" alt="Three phones showing the growth graph, learning desk and result page"></td>
</tr>
</table>

## Quick start

Use **Python 3.11** and Git. Real planning, teaching and text scoring need an OpenAI-compatible chat model with structured JSON output and tool calling; model calls may incur provider charges.

```sh
git clone https://github.com/Dog-Headed/skilltree-ai.git
cd skilltree-ai
```

**Windows PowerShell**

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -X utf8 -m pip install -r requirements.txt
Copy-Item .env.example .env
```

**macOS / Linux**

```sh
python3.11 -m venv .venv
. .venv/bin/activate
python -X utf8 -m pip install -r requirements.txt
cp .env.example .env
```

Fill in `LLM_MODEL`, `LLM_API_KEY` and `LLM_BASE_URL` in your local `.env`. The key stays in `.env`; the browser never collects it.

For a **fresh installation**, initialize the V3 stores, then launch:

```powershell
# Windows PowerShell
.\.venv\Scripts\python.exe -X utf8 day11_storage.py --root data/v3
.\.venv\Scripts\python.exe app.py
```

```sh
# macOS / Linux, with the virtual environment active
python day11_storage.py --root data/v3
python app.py
```

Open **<http://127.0.0.1:8765/>**; stop with `Ctrl+C`. Initialization is a one-time step for a new data directory. Existing stores follow the backup and upgrade steps in the [setup guide](docs/GETTING_STARTED.md#existing-data).

> **No model key yet?** Run the repository's [isolated Fake-model demo](docs/GETTING_STARTED.md#demo-without-a-model-key). It needs no `.env` and makes no paid requests.

## Architecture: the model proposes, code decides

```mermaid
flowchart TD
    UI[Browser: growth graph · desk · quiz<br>plain HTML / CSS / JS, zero build] --> API[FastAPI: validated commands and public views]
    API --> PREP[Preparation graph: profile, materials, route confirmation]
    API --> LEARN[Learning graph: teach, assess, diagnose, recover]
    PREP --> PLAN[Planner]
    LEARN --> AGENTS[Tutor / Assessment / Diagnosis]
    PLAN --> LLM[OpenAI-compatible model service]
    AGENTS --> LLM
    AGENTS --> GUARD[Code-owned evaluators and transition guards]
    GUARD --> FACTS[(SQLite: learning facts)]
    PREP --> FACTS
    PREP --> PCP[(SQLite: preparation checkpoints)]
    LEARN --> LCP[(SQLite: learning checkpoints)]
```

Four roles share the work: **Planner** plans the route, **Tutor** teaches and answers follow-ups, **Assessment** writes and grades quizzes, and **Diagnosis** proposes the next step. The model generates content and proposes diagnoses; application code validates contracts, enforces request budgets, controls the available tools and decides whether a node may pass. Public views omit private answer keys, rubrics and raw graph state. Opening a project only reads it; it never calls the model or advances the graph.

See the [development guide](docs/DEVELOPMENT.md) for the source map, API contract and verification commands.

| Layer | Technology |
| --- | --- |
| Runtime | Python 3.11 |
| Agent orchestration | LangGraph, LangChain Core, LangChain OpenAI |
| API and validation | FastAPI, Uvicorn, Pydantic |
| Persistence | SQLite, LangGraph SQLite checkpoints |
| Browser interface | Plain HTML, CSS, JavaScript; SVG growth graph; self-hosted open-licence fonts; no build step |
| Verification | About 950 offline pytest tests; optional Node.js + Playwright browser regressions |

## Roadmap

- [x] End-to-end browser workflow: goal and materials → route → lessons → assessment → diagnosis
- [x] Choice, restricted numeric and rubric-based text evaluators with guarded progression
- [x] Persistent recovery, input identity checks and bounded model calls
- [x] Goal-first creation, optional materials and clearly labelled AI notes
- [x] Botanical growth graph, learning desk and result page; long multi-session routes
- [x] **Office materials (demo):** PDF / DOCX / XLSX / PPTX upload, parse preview, original download and source location (training Day 2)
- [x] **Unit training demo loop:** publish a confirmed draft, assign it, start employees on that same standard, admin progress board, isolated rehearsal (training Day 3–5 and PRs #18–#19). As of 2026-11-06, GitHub `main` `d948212` and the server are in sync; the Windows checkout was not force-updated and is left for the owner to sync. See [docs/training-demo/PROGRESS.md](docs/training-demo/PROGRESS.md). The 2026-11-05 note “production deploy separate / still on `80d53f4`” applied only to that day’s write-up.
- [ ] **Planned for V4:** richer knowledge base / RAG over large corpora
- [ ] **Planned for V4:** spoken examples for English and Japanese with speed control
- [ ] **Planned for V4:** interactive charts inside lessons (function plots, data charts, sample candlesticks)

<details>
<summary><b>Current scope (please read before relying on it)</b></summary>

<br>

- Primarily a local-first prototype with a Chinese browser interface. A small public learning demo may be deployed separately; it is not a full multi-tenant hosted product.
- Formal assessment requires supported evaluators, suitable materials and a route you have confirmed. Typing any subject name does not add evaluation capabilities.
- The system does **not** execute student code, verify symbolic proofs, or assess audio, pronunciation, images or physical experiments. Office upload supports PDF/DOCX/XLSX/PPTX with size and page limits; password-protected or scanned PDFs are not supported yet.
- Text answers are scored by the configured model against rubrics and can be wrong. Valid JSON, valid citations or a completed workflow do not establish teaching or scoring quality; independent human evaluation is still needed.
- In the screenshots, the written answers to the psychology quiz were produced by the model acting as a sample learner to demonstrate the flow; they are not a real learner's results.

</details>

## Latest development

**2026-11-06 · Training demo on current `main`.** GitHub `main` is `d948212` (PR #19 squash; parent is PR #18 `bbdb3bc`): confirmed-draft publish, employee start keeps the published standard, policy-assertion checks, and PDF chapter splits that trust a heading only when it is reliable. Production is deployed to that `main`. `/healthz` reports `SKILLTREE_COMMIT`, not the directory HEAD; ops rewrote that variable so the marker matches the deployed commit. GitHub and the server are in sync. The Windows working copy was not force-overwritten; unsynced local files stay with the owner. Real-model browser rehearsal (R08) still needs real-model evidence. Ops delivered the three production test admins (R09) on 2026-11-06; passwords are not in this repo. Details: [docs/training-demo/FIX_REPORT.md](docs/training-demo/FIX_REPORT.md).

**2026-10-27 · Botanical learning workbench.** The growth graph, garden home, learning desk and feedback now run on the live V3 backend. New trees support multi-session planning; diagnosis context is compacted and model timeouts are selected per task without raising request budgets. Restart the server after updating.

[Read the implementation and publication checks](docs/v3/BOTANICAL_UPDATE_20261027.md).

## Contributing

Issues and focused pull requests are welcome, especially reproducible bugs, setup improvements and human review of subject materials. The [development guide](docs/DEVELOPMENT.md) covers offline tests, content-evaluation boundaries and documentation conventions.

<div align="center">

**If this tree makes you want to learn something, a ⭐ helps others find it.**

</div>
