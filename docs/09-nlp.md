# 9. NLP (Natural Language Processing)

> NLP is the branch of AI that helps computers understand, process and work with human language.

## Introduction

Humans talk in languages like English and Telugu. Computers only understand numbers. NLP is the bridge between the two.

## What is it?

**NLP (Natural Language Processing)** is a **branch of AI** that helps computers **understand, process and work with human language**. It deals with **text**.

## Why is it needed?

- It helps computers understand human language.
- It helps computers process human language requests.

## How does it work?

Example: you tell the computer **"Book a ticket to Hyderabad"**.

NLP helps the computer understand:
- **what you are asking**
- **what action you want**
- **what information it needs**

## Flow diagram

```mermaid
flowchart LR
    A["Human language<br/>“Book a ticket to Hyderabad”"] --> B["NLP"] --> C["Understand"] --> D["Process"] --> E["Work with it"] --> F["Action:<br/>book the ticket"]
```

*NLP helps the computer understand, process and work with human language.*

## Runnable example

Rule-based NLP in a few lines: find the intent and the information it needs, and answer "unsupported" for anything else instead of guessing.

Standard library only · [how to run the examples](README.md#running-the-examples)

```python
import re

def understand(request):
    """Rule-based NLP: find the action wanted (intent) and the information it needs."""
    text = request.lower()
    if match := re.search(r"\bbook (?:a )?ticket to (\w+)", text):
        return {"intent": "book_ticket", "destination": match.group(1).title()}
    if match := re.search(r"\bput the (\w+) block in the (\w+) zone", text):
        colour, zone = (word.upper() for word in match.groups())
        return {"intent": "move_block", "plan": [f"FIND {colour}_BLOCK", f"PICK {colour}_BLOCK", f"PLACE {zone}_ZONE", "END"]}
    return {"intent": "unsupported"}               # never guess what was meant

for request in ["Book a ticket to Hyderabad", "Put the red block in the blue zone", "Make me a cup of tea"]:
    print(f"{request!r}\n  -> {understand(request)}")
```

Output:

```text
'Book a ticket to Hyderabad'
  -> {'intent': 'book_ticket', 'destination': 'Hyderabad'}
'Put the red block in the blue zone'
  -> {'intent': 'move_block', 'plan': ['FIND RED_BLOCK', 'PICK RED_BLOCK', 'PLACE BLUE_ZONE', 'END']}
'Make me a cup of tea'
  -> {'intent': 'unsupported'}
```

Rules are predictable but brittle: "Place the red cube into the blue area" would come back unsupported. An [LLM](12-llm.md) copes with that variety, at the cost of needing its output checked.

## Real-world use cases

- Google Translate
- Voice assistants (Siri, Alexa)
- Chatbots and customer support
- Spam detection

## In our project

### Telugu Voice AI Assistant

**Used. The whole assistant is an NLP system:** it understands Telugu requests and replies in Telugu.

| NLP task | How we do it |
|---|---|
| **Understand speech** | Telugu speech → Telugu text (browser speech recognition, `te-IN`, with Gemini as backup) |
| **Recognise simple requests** | Exact keyword matching for time, date and greetings (`సమయం`, `తేదీ`, `నమస్కారం`…), answered instantly without the LLM |
| **Translate (only when needed)** | The Telugu question is first matched against the English manuals directly, using a multilingual embedding model. Only if nothing close enough is found is it translated to English and searched again |
| **Understand and answer** | The LLM reads the question and generates a Telugu answer |
| **Clean the text** | Remove symbols (`*`, `#`), list numbers and English-only lines so speech sounds natural |
| **Detect the language** | Count Telugu characters (Unicode range `ఀ`–`౿`) line by line. Lines with no Telugu that are mostly English words, usually a translation the model added, are left out of the spoken answer; if nothing Telugu is left, the original is spoken. The text on screen is unchanged |

```text
"ఇప్పుడు సమయం?" (what's the time?) → keyword match → instant answer
"ఇంజిన్ ఆయిల్ ఎప్పుడు మార్చాలి?" (when to change engine oil?) → RAG (translated to English only if needed) → LLM → Telugu answer
```

Code: [`voice-assistant/api.py`](https://github.com/SEVT-Logistics-Private-Limited/tiny-llm-jetson/blob/main/voice-assistant/api.py) (functions `check_instant`, `gemini_translate`, `clean_for_tts`)

### Vision-RL Pick-and-Place

**Used, for instructions.** Type *"put the red block in the blue zone"* on the live page and the arm does it. The language part is a separate planner service, which turns the words into a plan in a tiny fixed language:

| NLP task | How it is done |
|---|---|
| **Understand the request** | The planner (a trained 551M-parameter [Transformer](31-transformers.md#vision-rl-pick-and-place)) turns the sentence into steps: `FIND RED_BLOCK → PICK RED_BLOCK → PLACE BLUE_ZONE → END` |
| **Stay inside what the robot can do** | The request lists the only names allowed (the objects and zones in the scene) |
| **Refuse what it cannot do** | "make me tea" → `unsupported`; "the blue block" (not in the scene) → `cannot_plan`, never a guessed plan |
| **Check the answer** | Our server validates every plan before the arm moves ([Hallucination](33-hallucination.md#vision-rl-pick-and-place)) |

```text
"put the red block in the blue zone" → planner → FIND → PICK → PLACE → END → checked → the arm carries it out
```

Details: [Instructions](../projects/vision-rl-pickplace/docs/instructions.md) · Code: [`planning/client.py`](../projects/vision-rl-pickplace/src/pickplace/planning/client.py), [`planning/validate.py`](../projects/vision-rl-pickplace/src/pickplace/planning/validate.py)

---

**Previous:** [← FPS](08-fps.md) · [Home](../README.md) · **Next:** [VLM →](10-vlm.md)
