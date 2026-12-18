# 29. Naive Bayes

> Naive Bayes is a supervised learning algorithm that uses probability to predict which category something belongs to, based on the information available.

## Introduction

After [K-Means](28-k-means.md), this page returns to supervised learning. Naive Bayes is a classification algorithm, like [Logistic Regression](23-logistic-regression.md). Both predict a category; they differ in how they arrive at the probability.

## What is it?

**Naive Bayes (NB)** is a [supervised learning](18-supervised-learning.md) algorithm that **uses probability to predict which category something belongs to, based on the information available**.

- It is similar to Logistic Regression and is used for classification.
- Both predict a category, for example:
  1. spam / not spam
  2. positive / negative

Naive Bayes looks at the available features and calculates the probability for each category.

It is called "naive" because it treats every feature as independent of the others, which keeps the calculation simple.

## Why is it needed?

- It is very fast and works even with a small amount of training data.
- It suits text well, where the features are the words themselves.
- It gives a probability for every category, not only the final answer.

## How does it work?

For an email, Naive Bayes:

1. Checks the words in the email.
2. Checks how frequently those words appear in spam and in not-spam emails.
3. Calculates the probability of each category.
4. Chooses the category with the highest probability.

![How often the words free, offer and meeting appear in spam and not-spam emails](images/naive-bayes.png)

### Naive Bayes vs Logistic Regression

Logistic Regression also looks at the available features. For an email it looks at the number of suspicious words, links and sender information.

| | Naive Bayes | Logistic Regression |
|---|---|---|
| Used for | Classification | Classification |
| Looks at | Available features (e.g. the words) | Available features (e.g. suspicious words, links, sender info) |
| How it gets the probability | Bayes' probability, from how often features appear in each category | Weights learned during training |

```text
Naive Bayes:          Information → Bayes' probability → Prediction
Logistic Regression:  Information → Learned weights → Probability → Prediction
```

## Flow diagram

```mermaid
flowchart LR
    A["New email"] --> B["Words in the email"] --> C["How often do these words appear<br/>in spam / not-spam emails?"] --> D["Probability of<br/>each category"] --> E["Choose the category with<br/>the highest probability"]
```

## Runnable example

Naive Bayes on six short emails: count the words, then compare how often they appear in spam and in not-spam emails.

Needs scikit-learn · [how to run the examples](README.md#running-the-examples)

```python
from sklearn.feature_extraction.text import CountVectorizer
from sklearn.naive_bayes import MultinomialNB

emails = ["win a free offer now", "free prize claim now", "limited offer win cash",
          "meeting at 10 tomorrow", "project report attached", "lunch meeting with the team"]
labels = ["spam", "spam", "spam", "not spam", "not spam", "not spam"]

vectorizer = CountVectorizer()                       # turns each email into word counts
model = MultinomialNB().fit(vectorizer.fit_transform(emails), labels)

for email in ("claim your free cash offer", "team meeting moved to 11"):
    probabilities = model.predict_proba(vectorizer.transform([email]))[0]
    detail = ", ".join(f"{label} {p:.2f}" for label, p in zip(model.classes_, probabilities))
    print(f"{email!r}: {detail} -> {model.predict(vectorizer.transform([email]))[0]}")
```

Output:

```text
'claim your free cash offer': not spam 0.03, spam 0.97 -> spam
'team meeting moved to 11': not spam 0.86, spam 0.14 -> not spam
```

Words the model never saw in training are ignored. Smoothing (scikit-learn's default `alpha=1`) stops a word that was seen in only one category from making the other category's probability exactly zero.

## Real-world use cases

- Spam filtering
- Sentiment analysis (positive / negative reviews)
- Sorting news articles or documents by topic
- Routing support tickets to the right team

## In our project

**Not used yet.** We don't train a probability-based classifier.

---

**Previous:** [← K-Means](28-k-means.md) · [Home](../README.md) · **Next:** [DL →](30-dl.md)
