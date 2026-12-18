# 20. Semi-Supervised Learning

> Semi-supervised learning uses a small amount of labelled data together with a large amount of unlabelled data.

## Introduction

[Supervised Learning](18-supervised-learning.md) needs a known output (label) for every example. [Unsupervised Learning](19-unsupervised-learning.md) uses no labels at all. Semi-supervised learning sits **between the two**.

## What is it?

**Semi-Supervised Learning** is a type of ML that uses a **combination of**:

- a **small amount of labelled data** (inputs with known outputs), and
- a **large amount of unlabelled data** (inputs only).

It **learns patterns from the labelled data** and uses them to make sense of the unlabelled data, so the model ends up trained on far more data than was labelled by hand.

### Example: 1000 emails

Suppose you have 1000 emails:

| Emails | Labelled? |
|---|---|
| 100 | **Labelled** (marked spam / not spam) |
| 900 | **Unlabelled** |

The model learns patterns from the 100 labelled emails and **applies them to the 900 unlabelled emails**.

## Why is it needed?

- Labelling data by hand is slow and expensive.
- Unlabelled data is cheap and easy to collect in large amounts.
- A small labelled set alone is often not enough to train a good model. Adding the unlabelled data improves it without labelling everything.

## How does it work?

1. Train a model on the small labelled set.
2. Use that model to predict labels for the unlabelled data.
3. Keep the predictions the model is confident about and treat them as labels.
4. Retrain on the labelled data plus these newly labelled examples, and repeat.

## Where it fits

| | Supervised | Semi-supervised | Unsupervised |
|---|---|---|---|
| Labelled data | All of it | A small part | None |
| Unlabelled data | None | Most of it | All of it |
| Example | 1000 labelled emails | 100 labelled + 900 unlabelled emails | 1000 unlabelled emails |

## Flow diagram

```mermaid
flowchart LR
    L["Small labelled data<br/>(100 emails)"] --> M["Model learns patterns"]
    U["Large unlabelled data<br/>(900 emails)"] --> P["Predicted labels"]
    M -- applies them to --> P
    P --> R["Retrain on labelled +<br/>newly labelled data"] --> B["Better model"]
    L --> R
```

## Runnable example

Self-training, following the steps above: 20 labelled points and 980 unlabelled ones, and each round the model labels the points it is most confident about, then retrains. The result is an average over 20 random choices of the labelled points, so one lucky choice can't decide it.

Needs NumPy and scikit-learn · [how to run the examples](README.md#running-the-examples)

```python
import numpy as np
from sklearn.datasets import make_moons
from sklearn.model_selection import train_test_split
from sklearn.neighbors import KNeighborsClassifier

X, y = make_moons(n_samples=1200, noise=0.15, random_state=0)          # two curved groups of points
X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=200, random_state=0)

def self_train(X_lab, y_lab, X_unl, per_round=20):
    """The four steps above, repeated until every point has a label."""
    model = KNeighborsClassifier(n_neighbors=3)
    while len(X_unl):
        model.fit(X_lab, y_lab)                                      # 1. train on the labelled points
        proba = model.predict_proba(X_unl)                           # 2. predict the unlabelled ones
        best = np.argsort(-proba.max(axis=1), kind="stable")[:per_round]   # 3. most confident first;
        X_lab = np.vstack([X_lab, X_unl[best]])                      #    a stable sort breaks ties the same
        y_lab = np.append(y_lab, proba[best].argmax(axis=1))         #    way on every computer
        X_unl = np.delete(X_unl, best, axis=0)                       # 4. add them as labels, and repeat
    return model.fit(X_lab, y_lab)

results = []
for draw in range(20):                                   # 20 different random choices of the labelled points
    labelled = np.random.default_rng(draw).choice(len(X_train), size=20, replace=False)
    unlabelled = np.setdiff1d(np.arange(len(X_train)), labelled)        # the other 980: labels hidden
    labels_only = KNeighborsClassifier(n_neighbors=3).fit(X_train[labelled], y_train[labelled])
    self_trained = self_train(X_train[labelled], y_train[labelled], X_train[unlabelled])
    results.append((labels_only.score(X_test, y_test), self_trained.score(X_test, y_test)))

only, semi = np.array(results).T
print(f"20 labels only:             {only.mean():.1%} correct on new data (average of 20 draws)")
print(f"20 labels + 980 unlabelled: {semi.mean():.1%} correct on new data (average of 20 draws)")
print(f"self-training was better in {np.sum(semi > only)} draws and worse in {np.sum(semi < only)}")
```

Output:

```text
20 labels only:             94.6% correct on new data (average of 20 draws)
20 labels + 980 unlabelled: 98.8% correct on new data (average of 20 draws)
self-training was better in 19 draws and worse in 1
```

Self-training helped in most draws, not all: when its early guesses are wrong, the model learns from its own mistakes, so always compare it with the labels-only model on held-out data. Many points tie on confidence, and the stable sort breaks those ties by position, so the result is the same on every computer. scikit-learn's `SelfTrainingClassifier` does the same job but leaves the order of tied points open, and it gave a different count on the CI machine than on ours.

## Real-world use cases

- Spam detection with only a few emails marked by users
- Medical image analysis, where only experts can label scans
- Speech recognition, where transcribing audio by hand is costly
- Sorting large collections of documents or web pages

## In our project

**Not used yet.** We don't train a model on a mix of labelled and unlabelled data.

---

**Previous:** [← Unsupervised Learning](19-unsupervised-learning.md) · [Home](../README.md) · **Next:** [Reinforcement Learning →](21-reinforcement-learning.md)
