# 22. Linear Regression

> Linear Regression is a supervised learning regression algorithm used to predict a continuous numerical value.

## Introduction

This is the first of the classic ML **algorithms**. The earlier pages explained the *types* of learning; from here on, each page is one concrete algorithm. Linear Regression is the simplest, and the usual starting point.

## What is it?

**Linear Regression (LR)** is a [supervised learning](18-supervised-learning.md) **regression** algorithm. It is used to **predict a continuous numerical value** such as a salary, a price or a temperature.

### Example: experience and salary

Suppose you have this data:

| Experience (years) | Salary |
|---|---|
| 1 | 3 LPA |
| 2 | 4 LPA |
| 3 | 5 LPA |
| 4 | 6 LPA |
| 5 | 7 LPA |

(LPA = lakhs per annum, the yearly salary in lakhs of rupees.)

You can observe a pattern: as the years of experience increase, the salary increases. Linear Regression learns that pattern and uses it to find the salary for an employee who is not in the data:

```text
6 years of experience → 8 LPA
```

![Five known salary points, the fitted straight line, and the predicted salary of 8 LPA at 6 years of experience](images/linear-regression.png)

## Why is it needed?

- Many real questions have a number as the answer: "how much?", "how many?", "how long?".
- When the input and output move together in a steady way, a straight line describes the relationship well.
- It is simple, fast to train and easy to explain, so it is a good first model to try.

## How does it work?

1. Collect examples with an input and a known numerical output (experience → salary).
2. The algorithm fits the **straight line** that passes as close as possible to all the data points.
3. The line is described by `output = slope × input + intercept`.
4. For a new input, read the output off the line.

For the data above, the line is:

```text
Salary = 1 × Experience + 2

Experience = 6  →  Salary = 1 × 6 + 2 = 8 LPA
```

## Flow diagram

```mermaid
flowchart LR
    A["Training data:<br/>Experience → Salary"] --> B["Fit the best straight<br/>line through the points"]
    C["New input<br/>(6 years)"] --> B --> D["Predicted number<br/>(8 LPA)"]
```

## Runnable example

The salary example above, fitted with scikit-learn, then the same data with noise added.

Needs NumPy and scikit-learn · [how to run the examples](README.md#running-the-examples)

```python
import numpy as np
from sklearn.linear_model import LinearRegression

experience = np.array([[1], [2], [3], [4], [5]])            # years
salary = np.array([3, 4, 5, 6, 7])                          # lakh per year (LPA)

model = LinearRegression().fit(experience, salary)          # finds the best-fitting straight line
print(f"Salary = {model.coef_[0]:.1f} × Experience + {model.intercept_:.1f}")
print(f"6 years of experience -> {model.predict([[6]])[0]:.1f} LPA")

# Real data is noisy: the line no longer passes through every point, so we measure the error.
rng = np.random.default_rng(0)
noisy = salary + rng.normal(0, 0.3, size=5)
model = LinearRegression().fit(experience, noisy)
errors = noisy - model.predict(experience)
print(f"noisy data: Salary = {model.coef_[0]:.2f} × Experience + {model.intercept_:.2f}, "
      f"mean squared error {np.mean(errors ** 2):.3f}")
```

Output:

```text
Salary = 1.0 × Experience + 2.0
6 years of experience -> 8.0 LPA
noisy data: Salary = 0.97 × Experience + 2.11, mean squared error 0.011
```

On perfect data the line is exact (1.0 and 2.0). Real data is noisy, so the fitted line is close but not exact, and the error is measured.

## Real-world use cases

- Predicting salary from years of experience
- Predicting house prices from size
- Forecasting sales from advertising spend
- Estimating delivery time from distance

## In our project

**Not used yet.** Our voice assistant does not predict numerical values from data.

---

**Previous:** [← Reinforcement Learning](21-reinforcement-learning.md) · [Home](../README.md) · **Next:** [Logistic Regression →](23-logistic-regression.md)
