# 18. Supervised Learning

> In supervised learning, the training data contains inputs **and** their known target outputs. The model learns to map one to the other.

## Introduction

[ML](17-ml.md) is about learning patterns from data. The first question to ask about any ML problem is: **does the training data already have the correct answers?** If yes, it is supervised learning.

## What is it?

**Supervised Learning (SL)** is a type of ML where **the training data contains inputs and known target outputs** (also called labels).

The word "supervised" comes from the answers acting like a teacher: for every example, the model is shown what the correct output should be.

Examples: predicting house prices, spam detection.

### Example: house prices

| Input (house size) | Output (price) |
|---|---|
| 1000 sq ft | ₹50 L |
| 1500 sq ft | ₹75 L |
| 2000 sq ft | ₹1 Cr |
| ↑ input we have | ↑ **known target output** |

(L = lakh, Cr = crore.)

The model learns the pattern "bigger house → higher price" from these pairs, then predicts the price of a house it has never seen.

## Why is it needed?

Many real problems have past examples with known answers: past house sales with their prices, emails already marked as spam or not spam. Supervised learning turns those examples into a model that predicts the answer for new data.

## How does it work?

1. Collect examples where each input has its correct output.
2. The model makes a prediction for each input.
3. Compare the prediction with the known output and measure the error.
4. Adjust the model to reduce the error, and repeat.
5. Use the trained model to predict outputs for new inputs.

### Two major problem types

| Type | Predicts | Example input → output |
|---|---|---|
| **Classification** | A **category** | Email → spam / not spam; medical test → disease positive / negative |
| **Regression** | A **numeric value** | House size 1000 sq ft → price ₹50 L |

Quick way to tell them apart: if the answer is a **label from a fixed list**, it is classification. If the answer is a **number on a scale**, it is regression.

### Supervised learning algorithms

Each of these is a concrete algorithm with its own page:

| Algorithm | Problem type | Core idea |
|---|---|---|
| [Linear Regression](22-linear-regression.md) | Regression | Fit a straight line through the data |
| [Logistic Regression](23-logistic-regression.md) | Classification | Learned weights → probability → decision |
| [Decision Tree](24-decision-tree.md) | Both | Ask a series of questions |
| [Random Forest](25-random-forest.md) | Both | Many independent trees vote or average |
| [Gradient Boosting / XGBoost](26-gradient-boosting.md) | Both | Trees built one after another, each fixing earlier mistakes |
| [KNN](27-knn.md) | Both | Look at the nearest existing examples |
| [Naive Bayes](29-naive-bayes.md) | Classification | Pick the category with the highest probability |

## Flow diagram

```mermaid
flowchart LR
    A["Training data:<br/>input + known target output"] --> B["Model predicts"] --> C["Compare with<br/>known output"] --> D["Adjust"]
    D -- repeat --> B
    D --> E["Trained model"]
    N["New input"] --> E --> P["Prediction"]
```

```mermaid
flowchart TD
    S["Supervised Learning"] --> C["Classification<br/>predicts a category: spam / not spam"]
    S --> R["Regression<br/>predicts a number: house price"]
```

## Runnable example

Both kinds of supervised learning with scikit-learn: regression (house size → price) and classification (spam or not), each scored on data held back from training.

Needs NumPy and scikit-learn · [how to run the examples](README.md#running-the-examples)

```python
import numpy as np
from sklearn.linear_model import LinearRegression, LogisticRegression
from sklearn.model_selection import train_test_split

rng = np.random.default_rng(0)

# Regression: house size (sq ft) -> price (lakh). The known prices are the "teacher".
size = rng.uniform(600, 2500, size=(200, 1))
price = 0.05 * size[:, 0] + rng.normal(0, 3, size=200)        # about 5,000 rupees per sq ft, plus noise
X_train, X_test, y_train, y_test = train_test_split(size, price, test_size=0.25, random_state=0)
regressor = LinearRegression().fit(X_train, y_train)
print(f"regression: 1500 sq ft -> {regressor.predict([[1500]])[0]:.0f} lakh; "
      f"R² on houses it never saw = {regressor.score(X_test, y_test):.3f}")

# Classification: (links, suspicious words) -> spam (1) or not spam (0).
X = rng.integers(0, 10, size=(400, 2))
y = (X[:, 0] + X[:, 1] > 9).astype(int)                        # the pattern hidden in the labels
flip = rng.random(400) < 0.05
y[flip] = 1 - y[flip]                                          # real labels contain mistakes: flip 5%
X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.25, random_state=0)
classifier = LogisticRegression().fit(X_train, y_train)
print(f"classification: accuracy on emails it never saw = {classifier.score(X_test, y_test):.0%}")
print("8 links, 5 suspicious words ->", "spam" if classifier.predict([[8, 5]])[0] else "not spam")
```

Output:

```text
regression: 1500 sq ft -> 75 lakh; R² on houses it never saw = 0.988
classification: accuracy on emails it never saw = 94%
8 links, 5 suspicious words -> spam
```

Both scores come from the held-back data. 5% of the spam labels are flipped on purpose, as real labels contain mistakes, so a perfect score isn't possible.

## Real-world use cases

- Spam detection (classification)
- Disease detection from test results (classification)
- House price prediction (regression)
- Sales or demand forecasting (regression)

## In our project

**Not used directly.** We don't train a classic classifier or regression model.

The closest idea is how our Telugu language models learn: they predict the **next character** in real Telugu text, and the actual next character is the known target. Because those targets come from the text itself rather than from people labelling data, this is called **self-supervised learning**, a close relative of supervised learning. See [DL](30-dl.md).

---

**Previous:** [← ML](17-ml.md) · [Home](../README.md) · **Next:** [Unsupervised Learning →](19-unsupervised-learning.md)
