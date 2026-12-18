# 28. K-Means

> K-Means is an unsupervised learning algorithm that groups similar data points into K clusters based on their similarities.

## Introduction

The algorithm pages so far were all supervised: they learn from examples with known answers. K-Means is different. It is an [unsupervised learning](19-unsupervised-learning.md) algorithm, so it works on data that has no answers at all.

## What is it?

**K-Means** is an unsupervised learning algorithm that **groups similar data points into K clusters (K groups) based on similarities**.

> K-Means = group similar things together.

### Example: supermarket customers

Imagine you have a supermarket, and you have the monthly spending of your customers:

| Customer | Monthly spending | Group found |
|---|---|---|
| A | 500 | Low spenders |
| B | 600 | Low spenders |
| C | 700 | Low spenders |
| D | 5,000 | Medium spenders |
| E | 5,500 | Medium spenders |
| F | 5,600 | Medium spenders |
| G | 10,500 | High spenders |
| H | 11,000 | High spenders |
| I | 11,500 | High spenders |

- You want to divide the customers into 3 groups, but you don't know how.
- You give this information to K-Means, with K = 3.
- It automatically identifies similar customers and groups them.
- It discovers the groups by looking at the spending patterns. Nobody told it which customer belongs where.

![Monthly spending of nine customers, grouped by K-Means into low, medium and high spenders](images/k-means.png)

## Why is it needed?

- Most data has no labels, so supervised algorithms cannot be used on it.
- Grouping by hand is slow and breaks down when there are thousands of customers.
- The groups it finds can be acted on: different offers for low, medium and high spenders.

## How does it work?

1. Choose **K**, the number of groups you want (here, 3).
2. The algorithm starts with K centre points.
3. Every data point is assigned to its nearest centre.
4. Each centre moves to the average of the points assigned to it.
5. Steps 3 and 4 repeat until the groups stop changing.

The "means" in the name are those averages.

## K-Means vs KNN

The names are similar, but the algorithms are not:

| | K-Means | [KNN](27-knn.md) |
|---|---|---|
| Type | Unsupervised | Supervised |
| Goal | Group similar data points | Predict the result for a new item |
| What K means | Number of groups | Number of nearest examples to look at |

## Flow diagram

```mermaid
flowchart LR
    A["Data with no labels<br/>(customer spending)"] --> B["Choose K<br/>(3 groups)"] --> C["Assign each point to<br/>its nearest centre"] --> D["Move each centre to<br/>the average of its group"]
    D -- repeat --> C
    D --> E["K groups<br/>(low / medium / high spenders)"]
```

## Runnable example

The supermarket customers above, grouped by K-Means with K = 3.

Needs NumPy and scikit-learn · [how to run the examples](README.md#running-the-examples)

```python
import numpy as np
from sklearn.cluster import KMeans

# Monthly spend (rupees) of nine supermarket customers. No labels.
spend = np.array([500, 600, 700, 5000, 5500, 5600, 10500, 11000, 11500]).reshape(-1, 1)
kmeans = KMeans(n_clusters=3, n_init=10, random_state=0).fit(spend)

order = np.argsort(kmeans.cluster_centers_[:, 0])               # name groups from low to high centre
names = {cluster: name for cluster, name in zip(order, ["Low", "Medium", "High"])}
for cluster in order:
    members = spend[kmeans.labels_ == cluster, 0].tolist()
    print(f"{names[cluster]:6} centre {kmeans.cluster_centers_[cluster, 0]:>8,.0f}: {members}")
print("a new customer spending 6,000 joins:", names[kmeans.predict([[6000]])[0]])
```

Output:

```text
Low    centre      600: [500, 600, 700]
Medium centre    5,367: [5000, 5500, 5600]
High   centre   11,000: [10500, 11000, 11500]
a new customer spending 6,000 joins: Medium
```

The groups match the table above. K-Means numbers its groups in no particular order, so the code names them by sorting their centres.

## Real-world use cases

- Customer segmentation
- Grouping similar products or documents
- Reducing the number of colours in an image
- Grouping delivery locations into zones

## In our project

**Not used yet.** We don't cluster data.

---

**Previous:** [← KNN](27-knn.md) · [Home](../README.md) · **Next:** [Naive Bayes →](29-naive-bayes.md)
