# 32. Prompt Engineering

> Prompt engineering is the skill of writing the input (prompt) to an LLM so that it gives the answer you want.

## Introduction

The same LLM can give a vague answer or a precise one depending on **how you ask**. Prompt engineering is about asking well.

## What is it?

**Prompt engineering** means designing the prompt (the instructions and examples) you give an LLM. The main techniques:

| Technique | Meaning | Examples given |
|---|---|---|
| **Zero-shot prompting** | Asking the model to perform a task without providing an example | None |
| **One-shot prompting** | Providing one example before asking the model to perform the task | One |
| **Few-shot prompting** | Providing multiple examples | Several |
| **Chain of thought** | Step-by-step reasoning used to solve a complex problem | – |
| **Role prompting** | Telling the model what role or perspective to adopt | – |

## Why is it needed?

- Better prompts give better, more accurate answers.
- It costs nothing: no training needed.
- Good prompts help reduce [hallucination](33-hallucination.md).

## How does it work?

- **Zero-shot:** "Classify this review as Positive or Negative: *The service was quick.*"
- **One-shot:** give one example first ("*I love this phone* → Positive"), then ask.
- **Few-shot:** give several examples first, then ask.
- **Chain of thought:** "Solve this step by step."
- **Role prompting:** "You are an experienced AWS cloud engineer. Explain AWS IAM."

## Flow diagram

```mermaid
flowchart LR
    Z["Zero-shot:<br/>question"] --> L["LLM"]
    O["One-shot:<br/>1 example + question"] --> L
    F["Few-shot:<br/>many examples + question"] --> L
    C["Chain of thought:<br/>question + “think step by step”"] --> L
    R["Role:<br/>“You are an expert…” + question"] --> L
    L --> A["Answer<br/>(steps first, for chain of thought;<br/>in that role, for role prompting)"]
```

## Runnable example

The three prompt styles, written as the message lists an LLM API receives. The role goes in the first user message with a short model reply, as in our voice assistant (which replies "సరే.", Telugu for "Okay.").

Standard library only · [how to run the examples](README.md#running-the-examples)

```python
import json

question = "Put the red block in the blue zone."

zero_shot = [{"role": "user", "content": f"Turn this into robot steps: {question}"}]

few_shot = [
    {"role": "user", "content": "Turn this into robot steps: Put the green block in the red zone."},
    {"role": "model", "content": "FIND GREEN_BLOCK, PICK GREEN_BLOCK, PLACE RED_ZONE, END"},
    {"role": "user", "content": f"Turn this into robot steps: {question}"},
]

# Role prompting, sent the way our assistant sends it: the role as the first user turn,
# a short acknowledgement from the model, then the examples and the real question.
role = ("You are a robot planner. Use only FIND, PICK, PLACE and END. "
        "If a request is unsafe or impossible, answer REFUSE.")
role_and_few_shot = [{"role": "user", "content": role}, {"role": "model", "content": "Okay."}] + few_shot

for name, messages in (("zero-shot", zero_shot), ("few-shot", few_shot), ("role + few-shot", role_and_few_shot)):
    print(f"{name:16} {len(messages)} message(s), {len(json.dumps(messages))} characters")
print(json.dumps(role_and_few_shot[:2], indent=1))
```

Output:

```text
zero-shot        1 message(s), 96 characters
few-shot         3 message(s), 282 characters
role + few-shot  5 message(s), 467 characters
[
 {
  "role": "user",
  "content": "You are a robot planner. Use only FIND, PICK, PLACE and END. If a request is unsafe or impossible, answer REFUSE."
 },
 {
  "role": "model",
  "content": "Okay."
 }
]
```

Each style adds context, and characters (tokens) on every request: more cost for more reliable answers.

## Real-world use cases

- Chatbots with a fixed personality or role
- Getting answers in a specific format
- Solving maths and logic problems step by step

## In our project

**Used. Our assistant's personality and rules come from its prompt.** It's built fresh for every question (function `build_system`):

| Prompt part | What it says (written in Telugu) | Technique |
|---|---|---|
| **Role** | "You are **Yodha**, a friendly Telugu AI assistant" | Role prompting |
| **Current time** | The current IST time, date and weekday | Giving context |
| **Facts** | Capitals of India, Telangana and Andhra Pradesh | Giving context |
| **Rules** | Answer mainly in Telugu, short answers for short questions, no symbols like `*` `#` `_` `/` | Clear instructions |
| **Honesty** | For live data (cricket scores, weather) say "అది నాకు live గా తెలియదు మిత్రమా" ("I don't know that live, friend"), and don't imagine unknown facts | Reducing hallucination |
| **Manual text** | The vehicle-manual passage from RAG, with its source | Giving context (RAG) |
| **History** | The last 8 messages of the conversation | Memory |

```text
Role (Yodha) + time + rules + manual passage (RAG) + last 8 messages + user question
        ↓
      Gemini
        ↓
  Telugu answer
```

**A lesson we learned:** some Gemini models returned **empty answers** when the role was sent as a "system instruction". The fix was to send the role as the first user message, followed by a model reply "సరే." ("Okay."). It works with every model.

Code: [`voice-assistant/api.py`](https://github.com/SEVT-Logistics-Private-Limited/tiny-llm-jetson/blob/main/voice-assistant/api.py) (functions `build_system`, `telugu_llm`, `get_context`)

---

**Previous:** [← Transformers](31-transformers.md) · [Home](../README.md) · **Next:** [Hallucination →](33-hallucination.md)
