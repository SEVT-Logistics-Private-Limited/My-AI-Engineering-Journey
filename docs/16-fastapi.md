# 16. FastAPI

> FastAPI is a Python framework for building REST APIs quickly.

## Introduction

Once you understand what an [API](15-api.md) is, the next question is how to build one. In Python, a popular choice is **FastAPI**. Our voice assistant is built with it.

## What is it?

**FastAPI** is a **Python web framework for building APIs**. You write normal Python functions, and FastAPI turns them into API endpoints that other apps can call over HTTP.

## Why is it needed?

- **Fast to build:** a few lines of Python give you a working API
- **Automatic documentation:** every FastAPI app gets an interactive docs page at `/docs`
- **Input checking:** it checks that requests contain the right data before your code runs
- Popular for serving **AI models**

## How does it work?

1. You write a Python function.
2. You attach it to a URL and an HTTP method (GET, POST, …).
3. FastAPI receives the request, checks the data, runs your function, and sends the response back (usually as JSON).

## Flow diagram

```mermaid
flowchart LR
    A["Client sends a request<br/>(e.g. POST /tts)"] --> B["FastAPI"] --> C["Checks the<br/>request data"] --> D["Runs your<br/>Python function"] --> E["Sends the<br/>response (JSON)"] --> F["Client gets<br/>the answer"]
```

In more detail, including what happens to invalid data (the runnable example below shows both paths):

```mermaid
sequenceDiagram
    participant C as Client
    participant S as Server (uvicorn)
    participant F as FastAPI
    participant P as Pydantic model
    participant Fn as Your function
    C->>S: POST /plan (JSON body)
    S->>F: request
    F->>P: check the body against PlanRequest
    alt valid
        P-->>F: PlanRequest object
        F->>Fn: plan(request)
        Fn-->>F: PlanResponse
        F-->>C: 200 + JSON
    else invalid
        P-->>F: validation errors
        F-->>C: 422 + the list of errors (your function never runs)
    end
```

## Runnable example

The same planner API in FastAPI: request and response models, validation and automatic documentation. FastAPI's `TestClient` sends real HTTP requests to the app in-process, so no server is needed.

Needs FastAPI · [how to run the examples](README.md#running-the-examples)

```python
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from pydantic import BaseModel, Field

app = FastAPI(title="Mini planner")

class PlanRequest(BaseModel):                          # FastAPI checks every request against this
    instruction: str = Field(min_length=1, max_length=200)
    zones: list[str]

class PlanResponse(BaseModel):
    plan: list[str]

@app.get("/healthz")
def healthz():
    return {"status": "ok"}

@app.post("/plan", response_model=PlanResponse)
def plan(request: PlanRequest):                        # a normal Python function becomes an endpoint
    words = request.instruction.lower().split()
    zone = next((z for z in request.zones if z.lower() in words), None)
    if zone is None:
        raise HTTPException(status_code=400, detail="the instruction names no known zone")
    return PlanResponse(plan=["FIND RED_BLOCK", "PICK RED_BLOCK", f"PLACE {zone.upper()}_ZONE", "END"])

client = TestClient(app)                               # sends real HTTP requests to the app, in-process
print(client.get("/healthz").json())
ok = client.post("/plan", json={"instruction": "Put the red block in the blue zone", "zones": ["blue", "green"]})
print(ok.status_code, ok.json())
bad = client.post("/plan", json={"instruction": ""})   # empty text and no zones: rejected before plan() runs
print(bad.status_code, [error["loc"][-1] for error in bad.json()["detail"]])
print(client.post("/plan", json={"instruction": "make tea", "zones": ["blue"]}).json())
print("documented at /docs:", list(app.openapi()["paths"]))
```

Output:

```text
{'status': 'ok'}
200 {'plan': ['FIND RED_BLOCK', 'PICK RED_BLOCK', 'PLACE BLUE_ZONE', 'END']}
422 ['instruction', 'zones']
{'detail': 'the instruction names no known zone'}
documented at /docs: ['/healthz', '/plan']
```

The 422 comes from validation alone: the bad request never reached `plan()`. The same models produce the interactive documentation at `/docs`.

## Real-world use cases

- Serving AI and machine learning models as APIs
- Back ends for web and mobile apps
- Microservices

## In our project

### Telugu Voice AI Assistant

**Used. Our voice assistant's server is a FastAPI app.**

| FastAPI feature | How we use it |
|---|---|
| `@app.get` / `@app.post` | Each endpoint (`/tts`, `/converse`, …) is a Python function |
| **Pydantic models** | Check incoming data: `TextReq` (text), `AudioReq` (base64 audio), `ConvReq` (audio + history), `TextConvReq` (text + history) |
| **StreamingResponse** | Streams the steps back (transcript → answer → done) with Server-Sent Events |
| **FileResponse** | Serves the voice assistant web page at `/assistant` |
| **CORS middleware** | Lets the web page call the API from the browser |
| **HTTPException** | Returns clear errors (for example, 400 when the transcript is empty) |
| **Automatic `/docs`** | The interactive API page below, created for free |

How one request flows through our FastAPI app:

```text
POST /converse_text_stream  { "text": "...", "history": [...] }
        ↓
Pydantic checks the request (TextConvReq)
        ↓
Instant reply? (time / date / greeting)
        ↓ no
RAG: search the vehicle manuals
        ↓
Gemini generates the answer
        ↓
StreamingResponse sends: transcript → response → done
```

It runs with **uvicorn** inside a **Docker** container on **Azure Container Apps**.

![FastAPI docs page of the voice assistant](../projects/telugu-voice-assistant/assets/api-docs.png)

Live docs: [`/docs`](https://telugu-voice-app.gentletree-f4002f64.southindia.azurecontainerapps.io/docs) · Code: [`voice-assistant/api.py`](https://github.com/SEVT-Logistics-Private-Limited/tiny-llm-jetson/blob/main/voice-assistant/api.py)

### Vision-RL Pick-and-Place

**Used. The live demo's server is a FastAPI app**, run by uvicorn in a Docker container on Azure.

| FastAPI feature | How we use it |
|---|---|
| `@app.websocket("/ws")` | One WebSocket per browser: controls in, states out |
| `@app.get("/healthz")` | Health check: is the server up, and how many people are connected |
| `StaticFiles` | Serves the page, three.js and the robot's 3D model |
| **async** | The planner is called with `httpx.AsyncClient`, so a slow planner never freezes anyone's view |
| **Pydantic** | Every planner answer is parsed into typed models ([`planning/spec.py`](../projects/vision-rl-pickplace/src/pickplace/planning/spec.py)) before it is trusted |

The physics runs in a separate process, not inside FastAPI: the web server only passes messages, so a slow client can never slow the simulation down.

```text
Browser → /ws → FastAPI (messages, sessions, limits) ⇄ simulation process (physics, policies, camera)
```

Code: [`remote/server.py`](../projects/vision-rl-pickplace/src/pickplace/remote/server.py), [`remote/worker.py`](../projects/vision-rl-pickplace/src/pickplace/remote/worker.py)

---

**Previous:** [← API](15-api.md) · [Home](../README.md) · **Next:** [ML →](17-ml.md)
