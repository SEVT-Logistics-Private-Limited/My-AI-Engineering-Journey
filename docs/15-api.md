# 15. API (Application Programming Interface)

> An API is a medium that lets two software systems communicate. You send a request to the API and get a response.

## Introduction

When an app shows you the weather, it doesn't calculate the weather itself. It asks another system through an **API** and gets the answer back.

## What is it?

**API (Application Programming Interface)** is a **medium (contract) that lets two software systems communicate**.

> You **send a request → to the API → and get a response**.

### Types of APIs

1. **REST** (Representational State Transfer): uses HTTP
2. **SOAP** (Simple Object Access Protocol): uses XML
3. **GraphQL**
4. **WebSocket**
5. **Webhooks**

## Why is it needed?

- It lets apps, websites and services talk to each other.
- It lets you use an AI model (like Gemini) from your own app.

## How does it work?

### 1. REST API

A REST API is a medium for two software systems to communicate **over HTTP**.
- Simple and flexible
- Follows REST principles and usually communicates over HTTP

**REST methods:**

| Method | Does |
|---|---|
| GET | Get data |
| POST | Create data |
| PUT | Update data |
| DELETE | Delete data |

### 2. SOAP API

**SOAP (Simple Object Access Protocol)** is **structured and strict**.
- SOAP is a protocol used by applications to communicate with each other over a network.
- A SOAP API lets two applications communicate using **formatted XML messages**.
- Unlike GET/PUT/POST/DELETE, SOAP uses **"operations" (functions)**.

### REST vs SOAP

| REST | SOAP |
|---|---|
| Flexible | Strict |
| JSON | XML |
| HTTP methods (GET / POST / PATCH / DELETE) | Operations + WSDL |
| Web / mobile / microservices | Enterprise / legacy systems |

## Flow diagram

```mermaid
sequenceDiagram
    participant C as Client (app)
    participant A as API
    participant S as Server
    C->>A: sends a request
    A->>S: request
    S-->>A: response
    A-->>C: gets a response
```

A concrete exchange with a JSON API, as in the runnable example below. The status code tells the client what happened:

```mermaid
sequenceDiagram
    participant C as Client
    participant S as Server
    C->>S: GET /healthz
    S-->>C: 200 {"status": "ok"}
    C->>S: POST /plan {"instruction": "put the red block in the blue zone"}
    S-->>C: 200 {"plan": [...]}
    C->>S: GET /missing
    S-->>C: 404 {"error": "not found"}
```

```mermaid
flowchart TD
    API --> REST & SOAP
    REST --> R1["Flexible"] --> R2["JSON"] --> R3["HTTP methods"] --> R4["Web / Mobile /<br/>Microservices"]
    SOAP --> S1["Strict"] --> S2["XML"] --> S3["Operations + WSDL"] --> S4["Enterprise /<br/>legacy systems"]
```

## Runnable example

An API is a contract over HTTP. This starts a small JSON API with Python's standard library, then calls it the way any client would: a health check, a POST, and a path that doesn't exist.

Standard library only · [how to run the examples](README.md#running-the-examples)

```python
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener

class Handler(BaseHTTPRequestHandler):
    def send_json(self, status, body):
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):                                              # GET: read data
        if self.path == "/healthz":
            self.send_json(200, {"status": "ok"})
        else:
            self.send_json(404, {"error": "not found"})

    def do_POST(self):                                             # POST: send data, get a result
        if self.path != "/plan":
            return self.send_json(404, {"error": "not found"})
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        zone = request["instruction"].split()[-2].upper()          # a stand-in planner: "... blue zone" -> BLUE
        self.send_json(200, {"plan": ["FIND RED_BLOCK", "PICK RED_BLOCK", f"PLACE {zone}_ZONE", "END"]})

    def log_message(self, *args):                                  # keep the server quiet
        pass

server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)           # port 0: any free port
threading.Thread(target=server.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{server.server_port}"
client = build_opener(ProxyHandler({}))                            # talk to localhost directly

with client.open(f"{base}/healthz") as response:
    print("GET  /healthz ->", response.status, json.load(response))

body = json.dumps({"instruction": "put the red block in the blue zone"}).encode()
request = Request(f"{base}/plan", data=body, headers={"Content-Type": "application/json"}, method="POST")
with client.open(request) as response:
    print("POST /plan    ->", response.status, json.load(response))

try:
    client.open(f"{base}/missing")
except HTTPError as error:
    print("GET  /missing ->", error.code, json.load(error))
server.shutdown()
```

Output:

```text
GET  /healthz -> 200 {'status': 'ok'}
POST /plan    -> 200 {'plan': ['FIND RED_BLOCK', 'PICK RED_BLOCK', 'PLACE BLUE_ZONE', 'END']}
GET  /missing -> 404 {'error': 'not found'}
```

The status code carries the outcome: 200 for success, 404 for an unknown path. [FastAPI](16-fastapi.md) removes most of this code.

## Real-world use cases

- Weather, maps and payment apps
- Calling an LLM (Gemini, GPT) from your own code
- Mobile apps talking to their servers

## In our project

### Telugu Voice AI Assistant

**Used, in both directions.** Our project **provides** an API and **uses** other APIs.

**Our API (REST):** the browser talks to our server through these endpoints:

| Method | Endpoint | What it does |
|---|---|---|
| GET | `/healthz` | Checks the server is running |
| GET | `/` | Shows the status: version, time, knowledge base loaded or not |
| GET | `/assistant` | Opens the voice assistant web page |
| POST | `/tts` | Text → Telugu speech |
| POST | `/converse` | Voice + chat history → transcript, answer and audio |
| POST | `/converse_stream` | Same, but sends the steps back one by one |
| POST | `/converse_text_stream` | Text → answer, sent back step by step (used by the web page) |
| POST | `/voice` | One question in voice → one answer in voice |

**APIs we call:**

| External API | Used for |
|---|---|
| **Google Gemini API** | LLM answers, translation, speech-to-text backup |
| **gTTS** (Google Text-to-Speech) | Telugu speech output |

```text
Browser → POST /converse_text_stream → Our API → Gemini API → Our API → Browser
Browser → POST /tts → Our API → gTTS → Our API → Browser (plays audio)
```

All our endpoints use **REST + JSON**. The streaming endpoints use **Server-Sent Events (SSE)** to send each step (transcript → answer → done) as soon as it's ready.

Code: [`voice-assistant/api.py`](https://github.com/SEVT-Logistics-Private-Limited/tiny-llm-jetson/blob/main/voice-assistant/api.py), [`voice-assistant/telugu_assistant.html`](https://github.com/SEVT-Logistics-Private-Limited/tiny-llm-jetson/blob/main/voice-assistant/telugu_assistant.html)

### Vision-RL Pick-and-Place

**Used: a WebSocket API for the live page, and a REST API to the planner.**

| API | Type | What it does |
|---|---|---|
| `GET /healthz` | REST | Is the server up, and how many people are connected |
| `/ws` | **WebSocket** | One open, two-way connection per browser. In: keys held, events, instructions. Out: 24 states a second, plans, step results, camera pictures (binary). Every message type is defined in one place ([`protocol.py`](../projects/vision-rl-pickplace/src/pickplace/remote/protocol.py)) |
| `POST /plan` | REST, **called by** our server | Sends the instruction and the allowed names to the planner service and gets a plan back; after 5 s, a built-in rule planner answers instead |

**Why a WebSocket here:** REST is one request, one response. The robot needs a continuous stream both ways, 24 times a second, so a single long-lived connection is far cheaper than a new request for every state.

```text
Browser ⇄ /ws (WebSocket) ⇄ our server ⇄ simulation process
                               ↓ instruction
                         POST /plan → planner service → plan
```

Code: [`remote/server.py`](../projects/vision-rl-pickplace/src/pickplace/remote/server.py), [`remote/protocol.py`](../projects/vision-rl-pickplace/src/pickplace/remote/protocol.py), [`planning/client.py`](../projects/vision-rl-pickplace/src/pickplace/planning/client.py)

---

**Previous:** [← RAG](14-rag.md) · [Home](../README.md) · **Next:** [FastAPI →](16-fastapi.md)
