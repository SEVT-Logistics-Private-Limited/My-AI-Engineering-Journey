# 31. Transformers

> A Transformer is a type of deep learning architecture that helps computers understand and generate human language.

## Introduction

Every modern LLM (GPT, Claude, Gemini, Llama) is built on the Transformer. This page covers its architecture, encoders and decoders, embeddings, self-attention (Query, Key, Value), multi-head attention and masking.

## What is it?

A **Transformer** is a **type of deep learning architecture**. It helps computers **understand and generate human language**.

## Why is it needed?

A Transformer looks at **all the words at once** and works out how they relate to each other. That's what lets it understand context, for example which meaning of "bank" is intended in a sentence.

## How does it work?

### Architecture

| Step | What it does |
|---|---|
| Input text | The sentence |
| Tokenization | Split the text into [tokens](34-tokenization.md) |
| Embeddings | Convert the tokens into vectors (numbers) |
| Positional encoding | Add word-order information |
| Transformer layers | Understand context, using self-attention and a feed-forward network |
| Output predictions | Generate or classify text |

**Transformer layers:** one layer processes the input, then the next layer processes the updated result (attention + feed-forward).

### Embeddings

An **embedding** is a **numerical vector representation of data**, such as text, designed to capture useful **semantic relationships** (meaning).

- Tokens are units of text.
- Embeddings are numerical representations.

Embeddings are mostly used in:
1. Semantic search
2. Recommendation systems
3. Clustering
4. RAG
5. Document retrieval

### Encoder vs decoder

| Encoder | Decoder |
|---|---|
| **Understands** the given text | **Generates** the next token |
| A neural network that processes input text and understands the relationships between tokens | A Transformer architecture that generates text one token at a time, using the previous tokens as context |
| Builds rich representations of the input | Designed for generating output tokens |
| Used for understanding / classification | Used for text generation |
| Examples: text classification, sentiment analysis | Examples: GPT-style models |

### Self-attention

**Self-attention** is a mechanism that allows Transformers to **understand the relationship between different words (tokens) in a sentence**.

Example: **"bank"** can mean a money bank or a river bank. Self-attention looks at the other words to work out which one is meant.

### Query, Key and Value (Q / K / V)

| | Question |
|---|---|
| **Query** | What am I looking for? |
| **Key** | What does each item offer? How relevant is it? |
| **Value** | What information do I get? |

**The library example:** imagine you're in a library with 1000 books, and you want a book about AI.
1. You ask the librarian: "I want a book about AI." → this is your **Query**.
2. The librarian checks the labels and titles of each book (Python, AI, Cooking) and compares your request with those labels. This is the purpose of the **Key**: the information used to decide which book matches your search.
3. The librarian finds the book and gives it to you. You open it and get the actual information. This information is the **Value**: the actual content of the selected book.

In a sentence like **"I love Artificial Intelligence"**, each word becomes a token, each token gets a vector of numbers, and **every token has its own Q, K and V**.

### Multi-head attention

Instead of performing only one attention calculation, Transformers use **multiple attention heads**. Each head can learn different types of relationships:
- Head 1: grammatical relationships
- Head 2: nearby-word relationships
- Head 3: coreference (which word "it" refers to)
- Head 4: semantic relationships

**Definition:** multi-head attention performs attention in multiple learned representation subspaces in parallel, allowing the model to capture different relationships between tokens.

| Self-attention | Multi-head attention |
|---|---|
| One attention operation | Multiple attention operations running in parallel |

### Masking

**Masking** is a technique that prevents the Transformer from accessing certain information when it shouldn't. It **hides selected words or tokens from the attention mechanism**.

**The exam example:** imagine you are writing an exam and the question is:

> "The capital of India is ______"

You need to fill in the blank. But imagine the teacher shows you the answer before you even attempt it. Then you learn nothing. **This is where masking comes in:** when the model learns to predict the next word, the future words are hidden.

## Flow diagram

Transformer architecture:

```mermaid
flowchart TD
    A["Input text"] --> B["Tokenization<br/>(split text into tokens)"] --> C["Embeddings<br/>(convert tokens into vectors)"] --> D["Positional encoding<br/>(add word-order information)"] --> E["Transformer layers<br/>(self-attention + feed-forward network)"] --> F["Output predictions<br/>(generate or classify text)"]
```

Embeddings:

```mermaid
flowchart LR
    A["Text"] --> B["Tokens"] --> C["Token IDs"] --> D["Embedding vectors"]
```

Self-attention:

```mermaid
flowchart TD
    S["“I love Artificial Intelligence”"] --> T1["I"] & T2["Love"] & T3["Artificial"] & T4["Intelligence"]
    T1 & T2 & T3 & T4 --> V["Each token gets a vector (numbers)"] --> Q["Each token gets its own Q, K, V"]
```

Multi-head attention:

```mermaid
flowchart TD
    I["Input"] --> H1["Head 1"] & H2["Head 2"] & H3["Head 3"]
    H1 & H2 & H3 --> C["Combine"] --> O["Output"]
```

## Runnable example

Scaled dot-product self-attention with a causal mask, in NumPy, on the sentence above. Toy embeddings make "Artificial" and "Intelligence" similar, so the pattern is easy to read.

Needs NumPy · [how to run the examples](README.md#running-the-examples)

```python
import numpy as np

tokens = ["I", "love", "Artificial", "Intelligence"]
# Toy 4-number embeddings; "Artificial" and "Intelligence" get similar vectors, as a trained model's would.
X = np.array([[1.0, 0.2, 0.0, 0.0],
              [0.2, 1.0, 0.1, 0.1],
              [0.0, 0.1, 1.0, 0.8],
              [0.0, 0.1, 0.8, 1.0]])

def attention(Q, K, V):
    scores = Q @ K.T / np.sqrt(K.shape[-1])              # how well each query matches each key
    scores[np.triu_indices(len(Q), k=1)] = -np.inf       # causal mask: a token can't look at later tokens
    weights = np.exp(scores - scores.max(axis=1, keepdims=True))
    weights /= weights.sum(axis=1, keepdims=True)        # softmax: each row sums to 1
    return weights @ V, weights

# A trained model first multiplies X by learned matrices to get Q, K and V; we use X itself.
output, weights = attention(X, X, X)
print(" " * 12 + "".join(f"{t:>13}" for t in tokens))      # row: the token; column: the token it attends to
for token, row in zip(tokens, weights):
    print(f"{token:>12}" + "".join(f"{w:13.2f}" for w in row))

# Multi-head attention: split each vector into 2 heads of 2 numbers, attend in each head, join the results.
heads = [attention(X[:, h:h + 2], X[:, h:h + 2], X[:, h:h + 2])[0] for h in (0, 2)]
print("output:", output.shape, "| 2 heads joined:", np.concatenate(heads, axis=1).shape)
```

Output:

```text
                        I         love   Artificial Intelligence
           I         1.00         0.00         0.00         0.00
        love         0.42         0.58         0.00         0.00
  Artificial         0.23         0.26         0.51         0.00
Intelligence         0.15         0.17         0.33         0.34
output: (4, 4) | 2 heads joined: (4, 4)
```

Each row sums to 1, and the zeros above the diagonal are the mask: a decoder can't look at later tokens. "Intelligence" gives two-thirds of its attention to "Artificial" and itself.

## Real-world use cases

- LLMs: GPT, Claude, Gemini, Llama
- Translation
- Text classification and sentiment analysis
- Image understanding (Vision Transformers in [VLMs](10-vlm.md))

## In our project

### Telugu Voice AI Assistant

**Used, in three places.**

**1. Our own Telugu Transformer (built from scratch):**

| Setting | Value | Meaning |
|---|---|---|
| Transformer layers | **8** | One layer processes the input, then the next processes the updated result |
| Attention heads | **8** | 8 attention operations in parallel |
| Context length | **128** | Max tokens processed together in one input |
| Embedding size | 512 | Each token becomes a vector of 512 numbers |
| Type | Decoder-only (like GPT) | Generates text one token at a time |

How the parts on this page appear in our code:
- **Embeddings:** a token embedding table plus a position embedding table (positional encoding)
- **Self-attention + feed-forward:** inside every layer (`Block` class)
- **Masking:** a causal mask (`torch.triu`) hides future tokens, the exam example in code
- The same `Block` was reused for every model, from 984 parameters to the 3-billion-parameter models of the [GPU scaling study](02-gpu.md#in-our-project)

**2. The embedding model for RAG** (`multilingual-e5-small`) is a Transformer **encoder**. It *understands* the question and turns it into a vector.

**3. Gemini** is a large Transformer that *generates* the answers.

```text
Encoder (understands): multilingual-e5-small → question becomes a vector for search
Decoder (generates):   Gemini and our Telugu GPT → write the answer token by token
```

Code: [`tiny_llm_telugu.py`](https://github.com/SEVT-Logistics-Private-Limited/tiny-llm-jetson/blob/main/research/telugu/tiny_llm_telugu.py), [`tiny_llm.py`](https://github.com/SEVT-Logistics-Private-Limited/tiny-llm-jetson/blob/main/research/scaling/tiny_llm.py)

### Vision-RL Pick-and-Place

**Used, as a service.** The robot's language part is a trained **551M-parameter Transformer** that turns an instruction into a plan. It is built in its own [repository](https://github.com/SEVT-Logistics-Private-Limited/Robot_Planner_v2-500M-Parameter-Version) and runs as a separate service next to the simulation on Azure; the two share no code, only a versioned plan format and its test cases.

```text
"put the red block in the blue zone" → planner (Transformer) → FIND RED_BLOCK → PICK RED_BLOCK → PLACE BLUE_ZONE → END
```

Details: [Instructions](../projects/vision-rl-pickplace/docs/instructions.md)

---

**Previous:** [← DL](30-dl.md) · [Home](../README.md) · **Next:** [Prompt Engineering →](32-prompt-engineering.md)
