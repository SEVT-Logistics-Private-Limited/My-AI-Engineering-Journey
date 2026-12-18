# 26. Gradient Boosting / XGBoost

> Gradient Boosting is an ML technique where multiple models work one after another, with each new model trying to correct the mistakes made by the previous models.

## Introduction

[Random Forest](25-random-forest.md) builds many trees that work independently. Boosting takes the opposite approach: the trees work **one after another**, and each one learns from the mistakes of the ones before it.

## What is it?

**Gradient Boosting (GB)** is an ML technique where **multiple models work one after another, with each new model trying to correct the mistakes made by the previous models**.

- Many trees work one after another to fix mistakes.
- **XGBoost** is a popular, fast implementation of gradient boosting.

### Example: learning maths

Imagine you are learning maths.

- The teacher asks: what is 25 × 4?
- Your answer: 80.
- The teacher says it is incorrect; the answer is 100.
- You understand the mistake and try again.
- Next time your answer is 90. The teacher says you are closer.
- You try again and reach 100.

This is the basic idea behind boosting: every attempt improves on the mistakes of the previous one.

![The answer to 25 × 4 improving from 80 to 90 to 100 as each new tree corrects the previous mistakes](images/gradient-boosting.png)

## Why is it needed?

- A single small model is often not accurate enough.
- Focusing each new model on what is still wrong improves the result step by step.
- On table-style data (rows and columns), boosting is often among the most accurate methods.

## How does it work?

1. Train the first tree on the data.
2. Find its errors: where its predictions are wrong, and by how much.
3. Train the next tree to correct those errors.
4. Repeat; every new tree improves the result a little further.
5. The final prediction combines all the trees.

### Random Forest vs boosting

| | Random Forest | Gradient Boosting |
|---|---|---|
| How trees are built | Independently | One after another |
| What each tree does | Makes its own prediction | Corrects the previous trees' mistakes |
| Final prediction | Vote or average | Sum of all the trees' contributions |

## Flow diagram

```mermaid
flowchart LR
    A["Data"] --> T1["Tree 1"] --> E["Find errors"] --> T2["Tree 2<br/>(improves on errors)"] --> T3["Tree 3<br/>(improves further)"] --> N["..."] --> F["Final prediction"]
```

## Runnable example

Gradient boosting with scikit-learn on a curved pattern: the error on new data after 1, 5, 20, 100 and 200 trees.

Needs NumPy and scikit-learn · [how to run the examples](README.md#running-the-examples)

```python
import numpy as np
from sklearn.ensemble import GradientBoostingRegressor
from sklearn.metrics import mean_absolute_error
from sklearn.model_selection import train_test_split

rng = np.random.default_rng(0)
X = rng.uniform(0, 10, size=(500, 1))
y = 3 * np.sin(X[:, 0]) + 0.5 * X[:, 0] + rng.normal(0, 0.3, size=500)   # a curvy pattern + noise
X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.3, random_state=0)

model = GradientBoostingRegressor(n_estimators=200, learning_rate=0.1, max_depth=2, random_state=0)
model.fit(X_train, y_train)

# Each new tree corrects the errors left by the trees before it.
for trees, prediction in enumerate(model.staged_predict(X_test), start=1):
    if trees in (1, 5, 20, 100, 200):
        print(f"after {trees:3} trees: average error on new data {mean_absolute_error(y_test, prediction):.2f}")
```

Output:

```text
after   1 trees: average error on new data 1.90
after   5 trees: average error on new data 1.39
after  20 trees: average error on new data 0.66
after 100 trees: average error on new data 0.28
after 200 trees: average error on new data 0.28
```

Each tree corrects what the trees before it got wrong, so the error falls fast, then levels off near the noise in the data (random noise with a spread of 0.3 alone gives an average error of about 0.24). XGBoost applies the same idea with a faster, regularised implementation.

## Real-world use cases

- Credit scoring and fraud detection
- Predicting sales and demand
- Ranking search results
- Predicting which customers will leave

## In our project

**Not used yet.** We don't train boosted tree models.

---

**Previous:** [← Random Forest](25-random-forest.md) · [Home](../README.md) · **Next:** [KNN →](27-knn.md)
