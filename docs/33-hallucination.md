# 33. Hallucination

> An LLM hallucinates when it generates information that appears plausible but is incorrect, unsupported or fabricated.

## Introduction

LLMs sound confident even when they're wrong. When an LLM makes something up, it's called **hallucination**.

## What is it?

An LLM **hallucinates** when it generates information that **appears plausible but is incorrect, unsupported or fabricated**.

> **Example:** "Who invented XYZ technology?" The model confidently names a person who never invented it.

## Why is it needed?

Knowing about hallucination is important before using an LLM for real work. A wrong answer that sounds right can mislead users.

## How does it work?

### Why does hallucination happen?

LLMs generate outputs based on **learned patterns** and the **information or context available to them**. They don't automatically verify every statement against a trusted database or reality.

**Factors can include:**
1. Missing information
2. Ambiguous questions
3. Poor prompts
4. Outdated knowledge
5. Insufficient context
6. Long or complex tasks
7. Retrieval failures

### How can you reduce hallucinations?

1. **RAG:** give the model real documents to answer from
2. **Better prompts**
3. **Structured outputs**
4. **Validation against trusted sources**
5. **Lower randomness (temperature) when appropriate**
6. **Citations / source grounding**

## Flow diagram

Why it happens:

```mermaid
flowchart LR
    A["Question"] --> B["LLM uses<br/>learned patterns"] --> C["No fact-check"] --> D["Plausible but<br/>wrong answer"]
```

How to reduce it:

```mermaid
flowchart LR
    A["Question"] --> B["RAG (real documents)<br/>+ better prompt<br/>+ low temperature"] --> C["LLM"] --> D["Grounded answer<br/>with sources"]
```

## Runnable example

A model's plan is never run blindly. This checker accepts a plan only if every step uses a known action and an object or zone that exists, in a safe order, ending with END: the checks in [In our project](#in-our-project).

Standard library only · [how to run the examples](README.md#running-the-examples)

```python
OBJECTS = {"RED_BLOCK", "GREEN_BLOCK", "BLUE_BLOCK"}
ZONES = {"RED_ZONE", "GREEN_ZONE", "BLUE_ZONE"}

def check_plan(plan):
    """Reject a model's plan unless every step is real and in a safe order."""
    held = None
    for i, step in enumerate(plan):
        verb, _, target = step.partition(" ")
        if verb == "END":
            return "ok" if i == len(plan) - 1 and held is None else f"step {i + 1}: END too early"
        if verb not in ("FIND", "PICK", "PLACE"):
            return f"step {i + 1}: unknown action {verb!r}"
        if target not in (ZONES if verb == "PLACE" else OBJECTS):
            return f"step {i + 1}: {target!r} does not exist"          # an invented object
        if verb == "PICK" and plan[:i].count(f"FIND {target}") == 0:
            return f"step {i + 1}: picks {target} before finding it"
        if verb == "PICK":
            held = target
        if verb == "PLACE":
            if held is None:
                return f"step {i + 1}: places without holding anything"
            held = None
    return "missing END"

plans = {
    "good plan": ["FIND RED_BLOCK", "PICK RED_BLOCK", "PLACE BLUE_ZONE", "END"],
    "invented object": ["FIND PURPLE_BLOCK", "PICK PURPLE_BLOCK", "PLACE BLUE_ZONE", "END"],
    "wrong order": ["PICK RED_BLOCK", "FIND RED_BLOCK", "PLACE BLUE_ZONE", "END"],
    "no END": ["FIND RED_BLOCK", "PICK RED_BLOCK", "PLACE BLUE_ZONE"],
}
for name, plan in plans.items():
    print(f"{name:16} -> {check_plan(plan)}")
```

Output:

```text
good plan        -> ok
invented object  -> step 1: 'PURPLE_BLOCK' does not exist
wrong order      -> step 1: picks RED_BLOCK before finding it
no END           -> missing END
```

The checker doesn't stop the model from hallucinating; it stops a hallucinated plan from reaching the robot.

## Real-world use cases

- Chatbots must not invent company policies
- Medical and legal assistants must give correct facts
- Vehicle assistants must not invent service details

## In our project

### Telugu Voice AI Assistant

**Used. The assistant has four protections against hallucination:**

| Protection | How it works in our code | Mitigation from this page |
|---|---|---|
| **"Don't imagine" rule** | The prompt says: if you don't know, say so; don't imagine | Better prompts |
| **Live-data rule** | For cricket scores, weather and news, reply "అది నాకు live గా తెలియదు మిత్రమా" ("I don't know that live") | Better prompts |
| **RAG** | Answers about vehicles use the real manual passage | RAG, source grounding |
| **Relevance check** | A manual passage is used only if it's close enough (distance ≤ 0.35), so unrelated text isn't used | Validation |

```text
Question about live cricket score → prompt rule → "I don't know that live"
Question about engine oil         → RAG finds the manual → grounded answer
```

How often these protections succeed has not been measured yet. A retrieval evaluation set is on the [roadmap](../ROADMAP.md).

Code: [`voice-assistant/api.py`](https://github.com/SEVT-Logistics-Private-Limited/tiny-llm-jetson/blob/main/voice-assistant/api.py) (functions `build_system`, `retrieve_manual_context`)

### Vision-RL Pick-and-Place

**Used. A plan from the planner model is never trusted blindly.** Before the arm moves, our server checks it:

| Protection | How it works | Mitigation from this page |
|---|---|---|
| **Closed vocabulary** | The request lists the only names the planner may use: the objects and zones in this scene | Better prompts (constrained output) |
| **Schema check** | The answer must parse into the plan format (Pydantic models) | Validation |
| **Scene and order checks** | Every name must exist here; `PICK` needs a `FIND` first, `PLACE` comes after `PICK`, and the plan ends with `END` | Validation |
| **Honest refusals** | "make me tea" is `unsupported`; "the blue block", which doesn't exist, is `cannot_plan`: never a guessed plan | Saying "I don't know" |
| **Fallback** | If the planner is down, slow (5 s) or its plan fails the checks, a rule planner answers and the page says so | Validation |

**Measured:** 300 of 300 instructions end with the block in the right zone after the [enhancements](../projects/vision-rl-pickplace/README.md#enhancements-before-and-after) (199 of 200 in the first release).

```text
Planner answer → schema → names exist? → sensible order? → yes: run it
                                                         → no:  rule planner, or a clear error
```

Code: [`planning/validate.py`](../projects/vision-rl-pickplace/src/pickplace/planning/validate.py), [`planning/spec.py`](../projects/vision-rl-pickplace/src/pickplace/planning/spec.py) · Details: [Instructions](../projects/vision-rl-pickplace/docs/instructions.md)

---

**Previous:** [← Prompt Engineering](32-prompt-engineering.md) · [Home](../README.md) · **Next:** [Tokenization →](34-tokenization.md)
