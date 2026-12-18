# 14. RAG (Retrieval-Augmented Generation)

> RAG is an approach that combines information retrieval with an LLM to generate answers.

## Introduction

An LLM only knows what it was trained on. It doesn't know your private documents or the latest information. RAG fixes this: first **find** the relevant information, then let the LLM **answer using it**.

## What is it?

**RAG (Retrieval-Augmented Generation)** is an approach that **combines information retrieval with an LLM to generate answers**.

| Step | Meaning |
|---|---|
| **Retrieval** | Find relevant information from documents or a knowledge base |
| **Augmentation** | Add the retrieved information to the LLM prompt |
| **Generation** | Let the LLM produce an answer using the question and the retrieved context |

## Why is it needed?

1. **Reduces hallucination:** the LLM answers from real documents
2. **Latest information:** just update the documents
3. **Cost effective:** no need to retrain the model
4. **Better accuracy**

### RAG vs fine-tuning

| RAG | Fine-tuning |
|---|---|
| Requires a retrieval pipeline | Requires a training dataset and workflow |
| Good for private, changing knowledge | Good for adapting style, tone, behaviour and domain patterns |
| Update knowledge by updating the sources | Requires another training or fine-tuning process |

## How does it work?

### Important terms

- **Document ingestion:** the process of bringing source data into the RAG system and preparing it for retrieval. Sources include:
  1. PDF files
  2. Word documents
  3. HTML pages, text files
  4. Knowledge bases, databases
- **Chunking:** splitting a large document into smaller pieces of text.
- **Embedding:** a numerical vector representing text or other information.
- **Retrieval:** the process of finding relevant information from the indexed knowledge base.

### How do you know your RAG system is working well?

Evaluate it using different metrics:
1. **Retrieval accuracy:** Precision@K, Recall@K
2. **Faithfulness:** does the answer stick to the retrieved information?
3. **Answer relevance:** does the answer match the question?
4. **Context precision:** was the retrieved context useful?
5. **Monitor latency, response quality and hallucination rate in production**

## Flow diagram

```mermaid
flowchart LR
    A["User query"] --> B["Embedding<br/>generation"] --> C["Vector database<br/>search"] --> D["Retrieved<br/>context"] --> E["LLM"] --> F["Final<br/>response"]
```

Preparing the documents (done once):

```mermaid
flowchart LR
    A["Documents<br/>(PDF, Word, HTML)"] --> B["Document ingestion"] --> C["Chunking"] --> D["Embeddings"] --> E[("Vector database")]
```

Answering a question, step by step. The relevance check decides whether the retrieved passage is used at all (the runnable example below does the same with a similarity threshold):

```mermaid
sequenceDiagram
    actor U as User
    participant App as App (API)
    participant Emb as Embedding model
    participant DB as Vector database
    participant LLM
    U->>App: question
    App->>Emb: embed the question
    Emb-->>App: query vector
    App->>DB: find the nearest chunks
    DB-->>App: best chunk and its distance
    alt close enough (our assistant: distance ≤ 0.35)
        App->>LLM: rules + retrieved chunk + question
    else nothing relevant
        App->>LLM: rules + question (if unsure, say so)
    end
    LLM-->>App: answer
    App-->>U: final response
```

## Runnable example

The whole RAG flow in plain Python: chunk the documents, embed them, search, and build the prompt that goes to the LLM. A similarity threshold makes an unrelated question get "I don't know" instead of an invented answer.

Standard library only · [how to run the examples](README.md#running-the-examples)

```python
import math
import re
from collections import Counter

# 1. Ingest and chunk: example manual text, one chunk per topic.
chunks = [
    "Change the engine oil every 10,000 km or every 12 months, whichever comes first.",
    "Check the tyre pressure once a month, when the tyres are cold.",
    "If the battery warning light stays on, stop and have the charging system checked.",
]
STOP_WORDS = {"a", "and", "are", "i", "if", "is", "on", "or", "should", "the", "when", "who"}

def embed(text):
    """Toy embedding: counts of the meaningful words. Real systems use a neural model
    (our assistant uses multilingual-e5-small), so "car" and "vehicle" also match."""
    return Counter(w for w in re.findall(r"[a-z]+", text.lower()) if w not in STOP_WORDS)

def similarity(a, b):                                       # cosine similarity: 1 = same direction
    dot = sum(a[word] * b[word] for word in a)
    norms = math.sqrt(sum(v * v for v in a.values())) * math.sqrt(sum(v * v for v in b.values()))
    return dot / norms if norms else 0.0

index = [(embed(chunk), chunk) for chunk in chunks]         # 2. the "vector database"

def build_prompt(question, min_similarity=0.3):
    query = embed(question)                                  # 3. embed the question
    score, best = max((similarity(query, vector), chunk) for vector, chunk in index)   # 4. search
    print(f"best match {score:.2f}: {best[:40]}...")
    if score < min_similarity:                               # nothing relevant: don't make one up
        return f"Question: {question}\nNo manual passage matches: say you don't know."
    return f"Answer using only this manual passage:\n{best}\nQuestion: {question}"     # 5. augment

for question in ["When should I change the engine oil?", "Who won the cricket match?"]:
    print(build_prompt(question), end="\n\n")                # 6. this prompt goes to the LLM
```

Output:

```text
best match 0.50: Change the engine oil every 10,000 km or...
Answer using only this manual passage:
Change the engine oil every 10,000 km or every 12 months, whichever comes first.
Question: When should I change the engine oil?

best match 0.00: If the battery warning light stays on, s...
Question: Who won the cricket match?
No manual passage matches: say you don't know.
```

Our voice assistant follows the same steps with a neural embedding model (multilingual-e5-small), which also matches different words with the same meaning, and uses a manual passage only when its distance is 0.35 or less.

## Real-world use cases

- Customer support bots that answer from company documents
- Searching internal company knowledge
- Assistants that answer from manuals

## In our project

**Used. This is the core of the assistant:** it answers vehicle questions from **vehicle manuals**.

| RAG part | What we used |
|---|---|
| Documents | Vehicle manuals |
| Embedding model | `intfloat/multilingual-e5-small` |
| Vector database | **ChromaDB** (collection `vehicle_manuals`) |
| Results used | The **1** closest chunk (`n_results=1`) |
| Relevance check | Only used if the distance is **≤ 0.35** (close enough) |
| LLM | Google Gemini |

```text
User asks in Telugu: "ఇంజిన్ ఆయిల్ ఎప్పుడు మార్చాలి?"
        ↓
Embedding (multilingual-e5-small, with "query:" prefix): works for Telugu and English
        ↓
Search ChromaDB (vehicle_manuals) with the Telugu question
        ↓
Closest chunk close enough? (distance ≤ 0.35)
   ├── yes → use it
   └── no  → translate to English ("When should I change the engine oil?") and search again
        ↓
Close enough now?
   ├── yes → add the manual text + source to the prompt
   └── no  → answer without the manual
        ↓
Gemini answers in Telugu
        ↓
User hears the answer
```

Details:
- The Telugu question is searched **directly first** (about 20 ms), because the embedding model is multilingual. Only when that misses is it translated to English, the language of the **manuals**, which costs an extra LLM call (about 1 s).
- Each search writes one structured log line (search path, distances, time in ms), which a retrieval evaluation can be scored against.
- The manual passage is limited to **1,200 characters** to keep the prompt small.
- The database loads in the **background** when the server starts, so the app works even if the database isn't available.
- `GET /` reports `"kb": "loaded"` or `"kb": "disabled"`, so we can check whether RAG is active.

Code: [`voice-assistant/api.py`](https://github.com/SEVT-Logistics-Private-Limited/tiny-llm-jetson/blob/main/voice-assistant/api.py) (functions `_load_kb`, `retrieve_manual_context`, `build_system`)

---

**Previous:** [← ROS](13-ros.md) · [Home](../README.md) · **Next:** [API →](15-api.md)
