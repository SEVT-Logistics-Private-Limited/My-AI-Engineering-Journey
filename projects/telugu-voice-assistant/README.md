<div align="center">

# Yodha: Telugu Voice AI Assistant

**Ask a vehicle question out loud in Telugu and hear the answer in Telugu, drawn from the vehicle manuals.**

[![Service status](https://img.shields.io/badge/dynamic/json?url=https%3A%2F%2Ftelugu-voice-app.gentletree-f4002f64.southindia.azurecontainerapps.io%2F&query=%24.status&label=service&color=16a34a)](https://telugu-voice-app.gentletree-f4002f64.southindia.azurecontainerapps.io/assistant)
[![API version](https://img.shields.io/badge/dynamic/json?url=https%3A%2F%2Ftelugu-voice-app.gentletree-f4002f64.southindia.azurecontainerapps.io%2F&query=%24.version&label=API%20version&color=0078d4)](https://telugu-voice-app.gentletree-f4002f64.southindia.azurecontainerapps.io/openapi.json)

```mermaid
flowchart LR
    A["Question spoken<br/>in Telugu"] --> B["Speech<br/>to text"] --> C["Search the manuals<br/>ChromaDB + e5"] --> D["Gemini answers<br/>from the manual"] --> E["Spoken answer<br/>in Telugu"]
```

| Live | 3 models | 25M |
|:---:|:---:|:---:|
| in production on Azure; tests gate every deploy | LLM fallback chain, answers streamed and spoken sentence by sentence | parameter Telugu language model, trained from scratch |

**[Open the assistant](https://telugu-voice-app.gentletree-f4002f64.southindia.azurecontainerapps.io/assistant)** (sign-in required) · [Source code](https://github.com/SEVT-Logistics-Private-Limited/tiny-llm-jetson) · [API specification](https://telugu-voice-app.gentletree-f4002f64.southindia.azurecontainerapps.io/openapi.json)

</div>

> [!NOTE]
> **Status:** live in production on Azure Container Apps. Manual retrieval is currently switched off in the live deployment, so answers come from the model alone until it is turned back on; `GET /` reports `"kb": "loaded"` or `"disabled"`.

## Problem

Vehicle manuals are long, written in English and text-only. For Telugu speakers, finding an answer means reading English documentation. Yodha lets them ask out loud in Telugu and hear the answer in Telugu.

## What I built

- **Voice in, voice out:** browser speech recognition (with Gemini transcription as a fallback), a Telugu answer, and Telugu speech, sentence by sentence as the answer streams in.
- **Answers from the manuals (RAG):** the manuals are indexed in ChromaDB with multilingual e5 embeddings. The Telugu question is searched directly and translated to English only when that misses.
- **Reliability:** a three-model LLM fallback chain with retry, rules that answer simple questions instantly, and the last 8 messages kept for follow-ups.
- **Security:** invite-only sign-in with PBKDF2 password hashing, signed expiring tokens, rate limiting, HSTS, clickjacking protection and a Content-Security-Policy.
- **Delivery:** every push to `main` is tested, built into a Docker image and deployed to Azure Container Apps by GitHub Actions.
- **My own Telugu model:** a 25M-parameter GPT-style Transformer trained from scratch on 50,000 Telugu sentences, plus a scaling study up to 3.07B parameters on a Jetson Orin Nano and an A100. Not yet used by the live assistant.

## Results

| What | Status |
|---|---|
| Production service | Live on Azure, version reported by the badge above; 12 API endpoints |
| Automated tests | Run on every pull request and again before each production build |
| Answer quality and latency | Not measured yet: a retrieval evaluation set is the next step |

## How it works

```mermaid
flowchart LR
    Q["Telugu question"] --> R{"Simple?"}
    R -- "yes" --> RU["Instant answer<br/>from rules"]
    R -- "no" --> RET["Search the manuals<br/>in Telugu"]
    RET -- "no close match" --> TR["Translate to English,<br/>search again"]
    RET -- "close match" --> LLM["Gemini answers<br/>from the manual"]
    TR --> LLM
    LLM --> TTS["Telugu speech"]
    RU --> TTS
```

The pipeline, deployment and API in depth: [How it works](docs/how-it-works.md).

## Run it

```bash
git clone https://github.com/SEVT-Logistics-Private-Limited/tiny-llm-jetson.git
cd tiny-llm-jetson
pip install -r voice-assistant/requirements.txt pytest httpx
pytest voice-assistant/tests
```

Or [open the live assistant](https://telugu-voice-app.gentletree-f4002f64.southindia.azurecontainerapps.io/assistant) (sign-in required).

## Limits and next steps

- **Live retrieval switched off** until the knowledge-base volume is attached again.
- **Not yet evaluated:** retrieval accuracy, answer quality and latency.
- **Security gaps:** the container runs as root, and the Content-Security-Policy allows inline scripts.

Next: a retrieval evaluation set, a compressed Telugu LLM in place of the hosted one, and offline use on a Jetson Orin Nano ([roadmap](../../ROADMAP.md)). Full list: [Limitations and roadmap](docs/how-it-works.md#limitations-and-roadmap).

## Learn more

| Page | What's inside |
|---|---|
| [How it works](docs/how-it-works.md) | The pipeline, architecture and deployment, API, tests, technology stack, limitations |
| [Security](docs/security.md) | Sign-in, tokens, rate limiting, HTTP headers, secrets |
| [Telugu language model](docs/telugu-model.md) | The 25M model trained from scratch and the GPU scaling study |
| [Concepts](docs/concepts.md) | The 34 concept notes and how this project uses each |

**Rishi Sasanala**, sole author: design, build and deployment · [rishisasanala@gmail.com](mailto:rishisasanala@gmail.com) · Yodha AI, SEVT Logistics Private Limited · [Portfolio home](../../README.md)
