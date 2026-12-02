# In-house Telugu language model

[← Project README](../README.md) · [How it works](how-it-works.md) · [Security](security.md) · [Telugu language model](telugu-model.md) · [Concepts](concepts.md)

Alongside the production assistant, I built a small Telugu language model from scratch to understand how LLMs work internally. It is not used by the live assistant yet; replacing the hosted LLM with my own Telugu model is on the [roadmap](../../../ROADMAP.md).

| Setting | Value | Meaning |
|---|---|---|
| Parameters | 25.4 million | A GPT-style, decoder-only Transformer |
| Training data | 50,000 Telugu sentences (2.9 million characters) | Real Telugu text from the `ai4bharat/samanantar` dataset |
| Transformer layers | 8 | Each layer refines the output of the one before |
| Attention heads | 8 | Eight attention operations run in parallel |
| Context length | 128 tokens | The most text the model reads at once |
| Vocabulary | 245 tokens | One token per Telugu character |
| Training | Batch 16, 10,000 steps | On a Colab A100 (80 GB), in 16-bit (bf16) precision with gradient checkpointing |

A separate scaling study trained the same architecture at sizes from 984 parameters to 3.07 billion on a deliberately tiny corpus, one English sentence repeated, to find how large a model a Jetson Orin Nano and an A100 can train. It is a memory experiment, not a language model. See [GPU](../../../docs/02-gpu.md#in-our-project), [Transformers](../../../docs/31-transformers.md) and [Tokenization](../../../docs/34-tokenization.md).
