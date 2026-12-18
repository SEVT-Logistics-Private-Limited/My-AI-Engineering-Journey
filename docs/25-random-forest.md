# 25. Random Forest

> Random Forest is a supervised learning algorithm that combines multiple Decision Trees to make a final prediction.

## Introduction

A single [Decision Tree](24-decision-tree.md) can make mistakes, in the same way one person's opinion can be wrong. Asking many trees and combining their answers gives a more reliable result.

## What is it?

**Random Forest (RF)** is a [supervised learning](18-supervised-learning.md) algorithm that **combines multiple Decision Trees to make a final prediction**.

- For **classification**, the trees **vote**.
- For **regression**, the predictions are **averaged**.
- The many trees work **independently** of each other.

![One dataset feeding three independent trees whose votes are combined into a final prediction](images/random-forest.png)

## Why is it needed?

- One tree can learn its training examples too closely and then do badly on new data.
- Different trees make different mistakes; combining them cancels many of those mistakes out.
- The result is usually more accurate and more stable than a single tree.

## How does it work?

1. Start with one dataset.
2. Build many Decision Trees, each from a different random sample of the data, so every tree is slightly different.
3. Give a new input to every tree; each tree makes its own prediction independently.
4. Combine the predictions:

| Task | How the trees are combined | Example |
|---|---|---|
| **Classification** | Trees vote; the majority wins | Spam, Spam, Not spam → **Spam** |
| **Regression** | Predictions are averaged | 7, 8, 9 LPA → **8 LPA** |

## Flow diagram

```mermaid
flowchart TD
    D[("Dataset")] --> T1["Tree 1"] & T2["Tree 2"] & T3["Tree 3"]
    T1 & T2 & T3 --> C["Combined prediction<br/>(vote or average)"]
```

## Runnable example

One Decision Tree against a forest of 100 on noisy, overlapping data, scored with 5-fold cross-validation: each round tests on data held out from training.

Needs scikit-learn · [how to run the examples](README.md#running-the-examples)

```python
from sklearn.datasets import make_moons
from sklearn.ensemble import RandomForestClassifier
from sklearn.model_selection import cross_val_score
from sklearn.tree import DecisionTreeClassifier

X, y = make_moons(n_samples=1000, noise=0.35, random_state=0)       # two overlapping, noisy groups

tree = DecisionTreeClassifier(random_state=0)
forest = RandomForestClassifier(n_estimators=100, random_state=0)
for name, model in (("one tree", tree), ("forest of 100 trees", forest)):
    scores = cross_val_score(model, X, y, cv=5)          # 5 rounds, each tested on data held out from training
    print(f"{name:20} {scores.mean():.1%} correct on new data (average of 5 rounds)")

forest.fit(X, y)
point = [[0.5, 0.25]]                                    # a point near the border between the groups
votes = sum(int(tree.predict(point)[0]) for tree in forest.estimators_)
print(f"point {point[0]}: {votes} of 100 trees say group 1, {100 - votes} say group 0 "
      f"-> the forest answers group {forest.predict(point)[0]}")
```

Output:

```text
one tree             81.3% correct on new data (average of 5 rounds)
forest of 100 trees  87.6% correct on new data (average of 5 rounds)
point [0.5, 0.25]: 84 of 100 trees say group 1, 16 say group 0 -> the forest answers group 1
```

The forest does better on new data because the trees' mistakes partly cancel out. scikit-learn averages the trees' probabilities rather than counting votes; with fully grown trees, as here, the two are the same.

## Real-world use cases

- Loan and credit risk scoring
- Fraud detection
- Predicting which customers will leave
- Disease prediction from patient data

## In our project

**Not used yet.** We don't train tree-based models.

---

**Previous:** [← Decision Tree](24-decision-tree.md) · [Home](../README.md) · **Next:** [Gradient Boosting / XGBoost →](26-gradient-boosting.md)
