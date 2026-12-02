# How it works

[← Project README](../README.md) · [How it works](how-it-works.md) · [Security](security.md) · [Telugu language model](telugu-model.md) · [Concepts](concepts.md)

**On this page:** [The pipeline](#the-pipeline) · [Architecture and deployment](#architecture-and-deployment) · [API](#api) · [Testing and evaluation](#testing-and-evaluation) · [Technology stack](#technology-stack) · [Limitations and roadmap](#limitations-and-roadmap)

## The pipeline

```mermaid
flowchart LR
    Q["Question spoken<br/>in Telugu"] --> STT["Speech<br/>to text"]
    STT --> R{"Simple<br/>question?"}
    R -- "yes" --> RU["Instant answer<br/>from rules"]
    R -- "no" --> RET["Search the manuals<br/>with the Telugu question"]
    RET -- "close match" --> LLM["Gemini answers<br/>as Yodha"]
    RET -- "no close match" --> TR["Translate to English<br/>and search again"]
    TR --> LLM
    LLM --> TTS["Text to speech<br/>Telugu audio"]
    RU --> TTS
```

| Step | What happens | Technology |
|---|---|---|
| 1. Speech to text | Telugu speech becomes Telugu text | Browser speech recognition (`te-IN`); Gemini transcribes the audio when the browser can't |
| 2. Simple question? | Simple questions are answered immediately by rules | Rule engine |
| 3. Retrieve | The Telugu question is matched against the manuals. Only if nothing is close enough is it translated to English, the language of the manuals, and matched again | [RAG](../../../docs/14-rag.md): ChromaDB, multilingual e5 embeddings; [LLM](../../../docs/12-llm.md) for translation |
| 4. Answer | Gemini answers in Telugu from that section, in the role of "Yodha" | [LLM](../../../docs/12-llm.md), [Prompt Engineering](../../../docs/32-prompt-engineering.md) |
| 5. Text to speech | The Telugu answer becomes audio, sentence by sentence | gTTS |

## Architecture and deployment

```mermaid
flowchart LR
    B["Browser<br/>voice UI, sign-in"] -- "question (audio)" --> API["FastAPI service<br/>Azure Container Apps"]
    API -- "answer (text + audio)" --> B
    API <--> KB[("ChromaDB<br/>vehicle manuals")]
    API <--> LLM["Google Gemini<br/>3-model fallback"]
    API <--> TTS["Text to speech"]
```

Every push to `main` is tested, then shipped automatically:

```mermaid
flowchart LR
    GH["Push to main"] --> T["GitHub Actions<br/>runs the tests"] --> ACR["Azure Container Registry<br/>builds the image"] --> ACA["Azure Container Apps<br/>runs the live service"]
```

The deployment stops early if a required secret is missing or malformed, and each image is tagged with its commit.

The manual knowledge base is a ChromaDB volume attached to the container. After each deployment, and before any demo, check that `GET /` reports `"kb": "loaded"`; `"kb": "disabled"` means retrieval is off and answers are not grounded in the manuals.

## API

A REST API built with [FastAPI](../../../docs/16-fastapi.md). Version 10.1 exposes 12 endpoints; the main ones:

| Method | Endpoint | Purpose |
|---|---|---|
| POST | `/auth/login` | Sign in |
| GET | `/assistant` | The voice assistant web app |
| POST | `/converse` | Voice question → answer as text and audio |
| POST | `/converse_text_stream` | Text question → answer streamed step by step |
| POST | `/tts` | Text → Telugu speech |
| GET | `/healthz` | Service health |
| GET | `/` | Version and knowledge-base status |

The others are `/converse_stream`, `/voice`, `/speak`, `/feedback` and `/debug`. The full machine-readable specification is published at [`/openapi.json`](https://telugu-voice-app.gentletree-f4002f64.southindia.azurecontainerapps.io/openapi.json).

## Testing and evaluation

**Automated tests.** The implementation repository's test suite (`voice-assistant/tests/`: security, bug-fix regression and speed tests) runs on every pull request, and the deployment workflow runs it again before each production build. To run it locally:

```bash
git clone https://github.com/SEVT-Logistics-Private-Limited/tiny-llm-jetson.git
cd tiny-llm-jetson
pip install -r voice-assistant/requirements.txt pytest httpx
pytest voice-assistant/tests
```

**Answer quality: not measured yet.** There is no benchmark yet for retrieval accuracy, answer quality or end-to-end latency. Each query already writes one structured log line (search path, distances, time in ms), so the planned retrieval evaluation set can report:

- how often the top retrieved section is the right one
- how often the Telugu-first search succeeds without translation
- median and 95th-percentile response time

## Technology stack

| Layer | Technology |
|---|---|
| Interface | Browser voice UI with sign-in |
| API | Python, FastAPI (Pydantic validation, streaming) |
| Knowledge | ChromaDB vector database, e5 embeddings |
| Language model | Google Gemini, with a three-model fallback chain |
| Speech | Browser speech recognition, with Gemini transcription as a fallback; gTTS text to speech |
| Infrastructure | Docker, GitHub Actions, Azure Container Registry, Azure Container Apps (CPU) |

## Limitations and roadmap

**Known limitations**

- **Knowledge base switched off in the live deployment.** `GET /` reports `"kb": "disabled"` (checked 1 December 2026), so live answers do not use the manuals until the ChromaDB volume is attached again.
- **The container runs as root.** The Dockerfile has an unprivileged user (`yodha`, uid 10001) ready, but after switching to it the knowledge base stopped loading from the mounted volume in production. It goes back to the unprivileged user once the volume is mounted writable for that user.
- **The Content-Security-Policy allows inline scripts and styles.** The web app is a single HTML file with inline code, so `script-src` and `style-src` include `'unsafe-inline'`. The policy still blocks other origins for scripts and connections, framing and plug-in objects.
- **Not yet evaluated.** Retrieval accuracy, answer quality and latency have not been measured yet; see [Testing and evaluation](#testing-and-evaluation).
- **Knowledge source.** Answers come from the indexed vehicle manuals, which are in English. Telugu questions are matched directly by a multilingual embedding model and translated only when that misses.
- **One section per answer.** Retrieval uses the single best-matching section, and only if its similarity distance is 0.35 or less.
- **Knowledge base dependency.** If the ChromaDB volume is not attached, retrieval is disabled; `GET /` reports this.
- **CPU hosting.** The live service, including the embedding model, runs on CPU-only cloud machines.
- **Per-process rate limits.** The rate limiter keeps its counts in memory, so with several replicas each one counts separately.

**Roadmap**, from the [implementation repository](https://github.com/SEVT-Logistics-Private-Limited/tiny-llm-jetson#roadmap):

1. A retrieval evaluation set, with the knowledge base defined as infrastructure-as-code, so answer quality is reproducible and measurable.
2. My own Telugu LLM: a pretrained 3B model fine-tuned for Telugu and compressed with ternary quantisation, to remove the dependency on a hosted LLM.
3. Offline deployment on a Jetson Orin Nano, so the assistant runs with no cloud connection.
