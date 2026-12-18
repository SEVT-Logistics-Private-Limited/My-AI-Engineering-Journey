# 23. Logistic Regression

> Logistic Regression is a supervised learning classification algorithm that predicts the probability of a class and uses that probability to make a classification decision.

## Introduction

[Linear Regression](22-linear-regression.md) predicts a number. Logistic Regression, despite its name, is used for **classification**: deciding which category something belongs to.

## What is it?

**Logistic Regression (LR)** is a [supervised learning](18-supervised-learning.md) **classification** algorithm. It **predicts the probability of a class** and **uses that probability to make the classification decision**.

### Example: 1000 emails

- You have 1000 emails, each marked spam or not spam.
- Your model studies this historical data and learns the patterns associated with **spam / not spam**.
- When a new mail comes in, the model determines spam / not spam based on those patterns.

This is where Logistic Regression helps.

## Why is it needed?

- Many decisions are yes/no: spam or not, fraud or genuine, pass or fail.
- A probability is more useful than a bare answer: "95% spam" and "55% spam" can be handled differently.
- It is simple, fast and easy to explain.

## How does it work?

1. Collect examples with known categories (emails marked spam / not spam).
2. The model looks at the available features of each example, for instance:
   - number of suspicious words
   - links
   - sender information
3. During training it learns a **weight** for each feature: how strongly that feature points towards spam.
4. For a new email, it combines the features and their weights into a **probability** between 0 and 1.
5. The probability is turned into a decision, usually: above 0.5 → spam, otherwise not spam.

![An S-shaped curve turning the number of suspicious words into a probability of spam, with a decision threshold at 0.5](images/logistic-regression.png)

## Flow diagram

```mermaid
flowchart LR
    A["New email"] --> B["Features<br/>(suspicious words, links,<br/>sender info)"] --> C["Learned weights"] --> D["Probability of spam<br/>(e.g. 0.92)"] --> E{"Spam / Not spam"}
```

## Runnable example

Logistic Regression on 1,000 generated emails, each described by two features: suspicious words and links. The probability is computed twice, by scikit-learn and by the sigmoid formula, to show they agree.

Needs NumPy and scikit-learn · [how to run the examples](README.md#running-the-examples)

```python
import numpy as np
from sklearn.linear_model import LogisticRegression

rng = np.random.default_rng(0)
# 1,000 emails, each described by two numbers: suspicious words and links.
spam = np.column_stack([rng.poisson(6, 500), rng.poisson(4, 500)])
ham = np.column_stack([rng.poisson(1, 500), rng.poisson(1, 500)])
X = np.vstack([spam, ham])
y = np.array([1] * 500 + [0] * 500)                          # 1 = spam, 0 = not spam

model = LogisticRegression().fit(X, y)
w, b = model.coef_[0], model.intercept_[0]
print(f"score = {w[0]:.2f} × words + {w[1]:.2f} × links + ({b:.2f})")

for email in ([0, 0], [2, 1], [7, 5]):
    p = model.predict_proba([email])[0, 1]                    # probability of spam
    by_hand = 1 / (1 + np.exp(-(w @ email + b)))              # the same sigmoid, written out
    print(f"words={email[0]}, links={email[1]} -> P(spam) = {p:.3f} (by hand {by_hand:.3f}) -> "
          f"{'spam' if p >= 0.5 else 'not spam'}")
```

Output:

```text
score = 1.85 × words + 1.32 × links + (-7.77)
words=0, links=0 -> P(spam) = 0.000 (by hand 0.000) -> not spam
words=2, links=1 -> P(spam) = 0.059 (by hand 0.059) -> not spam
words=7, links=5 -> P(spam) = 1.000 (by hand 1.000) -> spam
```

Both weights are positive: more suspicious words or more links push an email towards spam.

## Real-world use cases

- Spam detection
- Fraud detection (fraud / genuine)
- Medical screening (disease / no disease)
- Predicting whether a customer will leave

## In our project

**Not used yet.** We don't train a classifier on labelled examples.

---

**Previous:** [← Linear Regression](22-linear-regression.md) · [Home](../README.md) · **Next:** [Decision Tree →](24-decision-tree.md)
