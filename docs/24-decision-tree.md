# 24. Decision Tree

> A Decision Tree is a supervised learning algorithm that makes predictions by asking a series of questions and following the answers to reach a decision.

## Introduction

People make many decisions by asking themselves a few simple questions in order. A Decision Tree does exactly the same thing, with questions it has learned from data.

## What is it?

A **Decision Tree (DT)** is a [supervised learning](18-supervised-learning.md) algorithm that **makes predictions by asking a series of questions and following the answers to reach a decision**.

### Example: play outside or stay inside?

Imagine you want to play a game and have to decide whether to play outside or stay inside. You ask yourself:

1. Is it raining?
2. Is it sunny?
3. Is it too cold?

Based on the answers, you make the decision. That is exactly the idea behind a Decision Tree.

![A decision tree that asks whether it is raining and whether it is too cold, ending in stay inside or play outside](images/decision-tree.png)

## Why is it needed?

- The decision can be read and explained step by step, unlike many other models.
- It works for both classification (play / don't play) and regression (predict a number).
- It handles different kinds of inputs (yes/no, categories, numbers) without much preparation.

## How does it work?

1. You give the model some historical examples (the weather on past days, and whether you played outside).
2. The model studies them and learns the patterns: which questions separate the outcomes best.
3. It arranges those questions as a tree: the most useful question at the top, follow-up questions below.
4. For a new case, it starts at the top, follows the answers down the branches, and the end of the path is the prediction.

## Flow diagram

```mermaid
flowchart TD
    A{"Is it raining?"} -- Yes --> B["Stay inside"]
    A -- No --> C{"Is it too cold?"}
    C -- Yes --> D["Stay inside"]
    C -- No --> E["Play outside"]
```

## Runnable example

A Decision Tree learned from twelve past days. `export_text` prints the questions it chose.

Needs scikit-learn · [how to run the examples](README.md#running-the-examples)

```python
from sklearn.tree import DecisionTreeClassifier, export_text

# Past days: [is it raining (1 = yes), temperature in °C] and what you decided.
days = [[1, 25], [1, 30], [1, 12], [1, 20], [1, 27], [0, 8], [0, 5], [0, 10],
        [0, 22], [0, 28], [0, 31], [0, 18]]
decision = ["stay inside"] * 8 + ["play outside"] * 4

tree = DecisionTreeClassifier(random_state=0).fit(days, decision)
print(export_text(tree, feature_names=["raining", "temperature"]))      # the questions it learned
for day in ([0, 26], [1, 26], [0, 6]):
    print(f"raining={day[0]}, {day[1]}°C -> {tree.predict([day])[0]}")
```

Output:

```text
|--- raining <= 0.50
|   |--- temperature <= 14.00
|   |   |--- class: stay inside
|   |--- temperature >  14.00
|   |   |--- class: play outside
|--- raining >  0.50
|   |--- class: stay inside

raining=0, 26°C -> play outside
raining=1, 26°C -> stay inside
raining=0, 6°C -> stay inside
```

The tree learned the same questions as the diagram above: first "Is it raining?", then "Is it too cold?" (14 °C or below).

## Real-world use cases

- Loan approval (income, credit history, existing loans)
- Medical diagnosis from symptoms
- Deciding which customers get an offer
- Troubleshooting guides

## In our project

**Not used yet.** We don't train a Decision Tree on historical examples.

---

**Previous:** [← Logistic Regression](23-logistic-regression.md) · [Home](../README.md) · **Next:** [Random Forest →](25-random-forest.md)
