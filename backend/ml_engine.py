import math
import re
from collections import Counter, defaultdict
from typing import Dict, List

import numpy as np

# Training corpus for Naive Bayes expense category classification
TRAINING_DATA: Dict[str, List[str]] = {
    "Food": [
        "swiggy zomato dinner lunch breakfast coffee cafe restaurant pizza burger",
        "groceries supermarket vegetables fruits milk bakery snacks tea juice food",
        "canteen biryani noodles meal delivery bigbasket blinkit zepto",
    ],
    "Transport": [
        "uber ola rapido auto cab taxi metro bus train flight ticket",
        "petrol diesel fuel refill parking toll highway commute travel",
    ],
    "Housing": [
        "rent pg hostel apartment flat maintenance deposit brokerage housing",
    ],
    "Utilities": [
        "electricity power water gas bill wifi broadband internet mobile recharge jio airtel",
    ],
    "Shopping": [
        "amazon flipkart myntra shoes shirt clothes jeans headphones laptop mouse gadget",
        "mall shopping electronics accessories watch bag",
    ],
    "Entertainment": [
        "movie cinema netflix spotify prime hotstar concert game subscription popcorn",
    ],
    "Education": [
        "course udemy coursera book textbook tuition college exam fee notebook stationery",
    ],
    "Health": [
        "pharmacy medicine doctor hospital clinic checkup gym fitness protein vitamin",
    ],
    "Income": [
        "salary stipend freelance bonus dividend refund cashback income payment received",
    ],
}


def _tokenize(text: str) -> List[str]:
    return re.findall(r"[a-z]+", text.lower())


class ExpenseClassifier:
    """Multinomial Naive Bayes text classifier implemented with NumPy."""

    def __init__(self) -> None:
        self.categories = list(TRAINING_DATA.keys())
        self.vocab: Dict[str, int] = {}
        self.log_priors = np.zeros(len(self.categories), dtype=np.float64)
        self.log_likelihoods = None
        self._fit()

    def _fit(self) -> None:
        cat_counts = []
        all_tokens = set()
        for cat in self.categories:
            counts = Counter()
            for sample in TRAINING_DATA[cat]:
                tokens = _tokenize(sample)
                counts.update(tokens)
                all_tokens.update(tokens)
            cat_counts.append(counts)

        self.vocab = {tok: i for i, tok in enumerate(sorted(all_tokens))}
        v_size = len(self.vocab)
        n_cats = len(self.categories)
        self.log_priors = np.full(n_cats, -math.log(n_cats), dtype=np.float64)
        self.log_likelihoods = np.zeros((n_cats, v_size), dtype=np.float64)

        # Laplace-smoothed log likelihoods
        for c_idx, counts in enumerate(cat_counts):
            total = sum(counts.values()) + v_size
            vec = np.ones(v_size, dtype=np.float64)
            for tok, cnt in counts.items():
                vec[self.vocab[tok]] += cnt
            self.log_likelihoods[c_idx] = np.log(vec / total)

    def predict(self, description: str) -> dict:
        tokens = [t for t in _tokenize(description) if t in self.vocab]
        if not tokens:
            return {"category": "Shopping", "confidence": 0.0, "matched_tokens": []}

        scores = self.log_priors.copy()
        for tok in tokens:
            scores += self.log_likelihoods[:, self.vocab[tok]]

        # Softmax for confidence
        shifted = scores - np.max(scores)
        probs = np.exp(shifted)
        probs /= np.sum(probs)
        best_idx = int(np.argmax(probs))
        return {
            "category": self.categories[best_idx],
            "confidence": round(float(probs[best_idx]), 3),
            "matched_tokens": sorted(set(tokens)),
        }


CLASSIFIER = ExpenseClassifier()


def detect_anomalies(transactions: List[dict], z_threshold: float = 2.0) -> List[dict]:
    """
    Detect unusual expense spikes using NumPy z-score / modified IQR rules.
    Runs per category when >= 4 expenses exist in that category, and globally otherwise.
    """
    expenses = [tx for tx in transactions if tx.get("tx_type") == "expense"]
    if len(expenses) < 4:
        return []

    by_category: Dict[str, List[dict]] = defaultdict(list)
    for tx in expenses:
        by_category[tx["category"]].append(tx)

    global_amounts = np.array([float(tx["amount"]) for tx in expenses], dtype=np.float64)
    g_mean = float(np.mean(global_amounts))
    g_std = float(np.std(global_amounts))

    anomalies: List[dict] = []
    for tx in expenses:
        amt = float(tx["amount"])
        cat_group = by_category[tx["category"]]
        if len(cat_group) >= 4:
            arr = np.array([float(x["amount"]) for x in cat_group], dtype=np.float64)
            mean = float(np.mean(arr))
            std = float(np.std(arr))
            scope = f"{tx['category']} category"
        else:
            mean, std, scope = g_mean, g_std, "overall expenses"

        if std <= 1e-6:
            continue

        z_score = (amt - mean) / std
        if z_score >= z_threshold:
            anomalies.append(
                {
                    "id": tx["id"],
                    "description": tx["description"],
                    "category": tx["category"],
                    "amount": amt,
                    "tx_date": tx["tx_date"],
                    "z_score": round(z_score, 2),
                    "baseline_mean": round(mean, 2),
                    "reason": f"{z_score:.1f}σ above average {scope} (avg ₹{mean:,.0f})",
                }
            )

    anomalies.sort(key=lambda x: x["z_score"], reverse=True)
    return anomalies
