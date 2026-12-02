# Concepts

[← Project README](../README.md) · [How it works](how-it-works.md) · [Security](security.md) · [Telugu language model](telugu-model.md) · [Concepts](concepts.md)

This project applies 14 of the 34 topics in the repository's [concept notes](../../../docs/README.md). Each topic page has an **"In our project"** section with details.

| # | Topic | Used? | How it is used |
|---|---|---|---|
| 1 | [CPU](../../../docs/01-cpu.md) | Yes | The live server runs on CPU-only cloud machines (Azure), including the embedding model; audio sent as binary → base64 in JSON |
| 2 | [GPU](../../../docs/02-gpu.md) | Yes | A scaling study on a Jetson Orin Nano and a Colab A100, up to the largest model each could train; the Telugu model on the A100; 16-bit (bf16) numbers to halve memory |
| 3 | [Text](../../../docs/03-text.md) | Yes | Telugu and English text throughout; Telugu Unicode range for script detection; one token per Telugu character |
| 4 | [Image](../../../docs/04-image.md) | Not yet | Not used yet |
| 5 | [Image Resolution](../../../docs/05-image-resolution.md) | Not yet | Not used yet |
| 6 | [Video](../../../docs/06-video.md) | Not yet | Not used yet |
| 7 | [Frame](../../../docs/07-frame.md) | Not yet | Not used yet |
| 8 | [FPS](../../../docs/08-fps.md) | Not yet | Not used yet |
| 9 | [NLP](../../../docs/09-nlp.md) | Yes | Telugu speech-to-text, keyword matching, translation, text cleanup, Telugu-script detection |
| 10 | [VLM](../../../docs/10-vlm.md) | Not yet | Not used yet |
| 11 | [VLA](../../../docs/11-vla.md) | Not yet | Not used yet |
| 12 | [LLM](../../../docs/12-llm.md) | Yes | Gemini with a 3-model fallback chain; my own 25M Telugu GPT, plus a 984 → 3.07B memory-scaling study |
| 13 | [ROS](../../../docs/13-ros.md) | Not yet | Not used yet |
| 14 | [RAG](../../../docs/14-rag.md) | Yes | Vehicle manuals in ChromaDB, e5 embeddings, top-1 chunk if distance ≤ 0.35; Telugu searched first, translation only on a miss |
| 15 | [API](../../../docs/15-api.md) | Yes | Its own REST endpoints; it calls the Gemini and gTTS APIs |
| 16 | [FastAPI](../../../docs/16-fastapi.md) | Yes | The server: Pydantic validation, streaming (SSE), automatic API specification |
| 17 | [ML](../../../docs/17-ml.md) | Yes | Rules for simple questions, learned models for everything else |
| 18 | [Supervised Learning](../../../docs/18-supervised-learning.md) | Not directly | No classic classifier or regression model; the language models here are self-supervised (they predict the next character) |
| 19 | [Unsupervised Learning](../../../docs/19-unsupervised-learning.md) | Not yet | Not used yet |
| 20 | [Semi-Supervised Learning](../../../docs/20-semi-supervised-learning.md) | Not yet | Not used yet |
| 21 | [Reinforcement Learning](../../../docs/21-reinforcement-learning.md) | Not yet | Not used yet |
| 22 | [Linear Regression](../../../docs/22-linear-regression.md) | Not yet | Not used yet |
| 23 | [Logistic Regression](../../../docs/23-logistic-regression.md) | Not yet | Not used yet |
| 24 | [Decision Tree](../../../docs/24-decision-tree.md) | Not yet | Not used yet |
| 25 | [Random Forest](../../../docs/25-random-forest.md) | Not yet | Not used yet |
| 26 | [Gradient Boosting / XGBoost](../../../docs/26-gradient-boosting.md) | Not yet | Not used yet |
| 27 | [KNN](../../../docs/27-knn.md) | Not directly | No KNN classifier; RAG retrieval is a related nearest-neighbour search (closest chunk by embedding distance) |
| 28 | [K-Means](../../../docs/28-k-means.md) | Not yet | Not used yet |
| 29 | [Naive Bayes](../../../docs/29-naive-bayes.md) | Not yet | Not used yet |
| 30 | [DL](../../../docs/30-dl.md) | Yes | Trained the Telugu model: batch 16, 10,000 steps, loss 331 → 1.42 |
| 31 | [Transformers](../../../docs/31-transformers.md) | Yes | The Telugu Transformer (8 layers, 8 heads, 128 context), e5 encoder, Gemini decoder |
| 32 | [Prompt Engineering](../../../docs/32-prompt-engineering.md) | Yes | "Yodha" role prompt with rules, time, manual text and the last 8 messages |
| 33 | [Hallucination](../../../docs/33-hallucination.md) | Yes | "Don't imagine" rules, a live-data rule, RAG, relevance threshold |
| 34 | [Tokenization](../../../docs/34-tokenization.md) | Yes | Character tokenizer (245 Telugu tokens); output-token limits on Gemini |

How the topics connect inside the assistant:

```text
User speaks (NLP: speech to text)
        ↓
Browser → the REST API (API, FastAPI; audio sent as base64)
        ↓
Simple question? → rules → instant answer (ML vs rules)
        ↓ no
RAG: embeddings + ChromaDB (RAG, Transformers: e5 encoder)
        ↓
Prompt: Yodha role + rules + manual text (Prompt Engineering, Hallucination)
        ↓
Gemini generates the answer (LLM, Tokenization: token limits)
        ↓
Clean text → speech → user hears it (NLP)

Behind the scenes: the Telugu model trained on a GPU (GPU, DL, Transformers, Tokenization)
                   live server runs on Azure CPUs (CPU)
```
