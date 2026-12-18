# 19. Unsupervised Learning

> In unsupervised learning, the training data has **no** known target outputs. The algorithm tries to discover patterns on its own.

## Introduction

In [Supervised Learning](18-supervised-learning.md), every example comes with the correct answer. Often, though, we only have raw data and no answers. Unsupervised learning is for that case.

## What is it?

**Unsupervised Learning (USL)** is a type of ML where **the training data doesn't have known target outputs**. Nobody tells the model what the right answer is; the **algorithm tries to discover patterns** in the data by itself.

### Example: customer data

| Customer | Income |
|---|---|
| A | ₹50K |
| B | ₹60K |
| C | ₹5 L |

There is no "output" column here, only inputs. An unsupervised algorithm can still notice that A and B are similar, while C is very different, and group them:

```text
Group 1: A, B   (similar income)
Group 2: C      (much higher income)
```

A business could then target each group differently, without anyone defining the groups in advance.

## Why is it needed?

- Labelling data (writing the correct output for every example) is slow and expensive.
- Most real-world data has no labels at all.
- Sometimes we don't know what we are looking for yet, and want the data to show us its structure.

## How does it work?

1. Collect data with inputs only (no target outputs).
2. The algorithm measures how similar or different the data points are.
3. It finds structure, such as groups of similar items or unusual items that don't fit.
4. People look at the discovered patterns and decide what they mean.

Common tasks:

| Task | What it does | Example |
|---|---|---|
| **Clustering** | Groups similar items together | Customer segments by income and spending |
| **Anomaly detection** | Finds items that don't fit the pattern | An unusual transaction that may be fraud |

The most common clustering algorithm is [K-Means](28-k-means.md), which has its own page.

## Supervised vs unsupervised

| | Supervised | Unsupervised |
|---|---|---|
| Training data | Inputs **+ known target outputs** | Inputs **only** |
| Goal | Predict the output for new inputs | Discover patterns and groups |
| Example | House size → price | Group customers by income |

## Flow diagram

```mermaid
flowchart LR
    A["Training data:<br/>inputs only (no known outputs)"] --> B["Algorithm discovers<br/>patterns"] --> C["Groups / structure<br/>(e.g. customer segments)"]
```

## Runnable example

Two unsupervised tasks, with no labels at all: grouping customers by income (the table above, with three more customers) and spotting an unusual card transaction.

Needs NumPy and scikit-learn · [how to run the examples](README.md#running-the-examples)

```python
import numpy as np
from sklearn.cluster import AgglomerativeClustering

# Clustering: monthly income in thousands of rupees. No labels: nobody says who belongs together.
customers = {"A": 50, "B": 60, "C": 500, "D": 55, "E": 520, "F": 48}
incomes = np.array(list(customers.values()), dtype=float).reshape(-1, 1)
groups = AgglomerativeClustering(n_clusters=2).fit_predict(incomes)
for group in sorted(set(groups), key=lambda g: incomes[groups == g].mean()):
    members = [name for name, label in zip(customers, groups) if label == group]
    print(f"group: {', '.join(members)} (average income {incomes[groups == group].mean():.0f}K)")

# Anomaly detection: one card's transactions. Flag amounts far from the typical one.
amounts = np.array([420, 380, 510, 450, 395, 9800, 470, 430])
median = np.median(amounts)
spread = np.median(np.abs(amounts - median))                 # median absolute deviation
score = 0.6745 * (amounts - median) / spread                 # robust z-score
print("unusual transactions:", amounts[np.abs(score) > 3.5].tolist())
```

Output:

```text
group: A, B, D, F (average income 53K)
group: C, E (average income 510K)
unusual transactions: [9800]
```

Nobody told the algorithms what the groups or the normal range are; both come from the data. The score uses the median, so one huge amount can't hide itself by dragging the average up.

## Real-world use cases

- Customer segmentation for marketing
- Grouping similar news articles or products
- Detecting unusual transactions
- Recommendations based on similar users

## In our project

**Not used yet.** We don't group or cluster data without labels.

A related idea appears in our [RAG](14-rag.md) search: embeddings place text with similar meaning close together, and we pick the closest manual section. But we use a pretrained embedding model and don't run any clustering ourselves.

---

**Previous:** [← Supervised Learning](18-supervised-learning.md) · [Home](../README.md) · **Next:** [Semi-Supervised Learning →](20-semi-supervised-learning.md)
