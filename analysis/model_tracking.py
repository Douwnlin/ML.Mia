from collections import deque, Counter

class ModelTracker:
    def __init__(self, window=200):
        self.window = window
        self.rows = deque(maxlen=window)  # (pred, actual, conf)

    def add(self, pred, actual, conf):
        self.rows.append((pred, actual, float(conf)))

    def metrics(self):
        if not self.rows:
            return {"n": 0, "accuracy": None, "avg_conf": None}

        n = len(self.rows)
        correct = sum(1 for p,a,_ in self.rows if p == a)
        avg_conf = sum(c for _,_,c in self.rows) / n
        return {"n": n, "accuracy": correct / n, "avg_conf": avg_conf}

    def confusion(self):
        if not self.rows:
            return {}
        c = Counter((p,a) for p,a,_ in self.rows)
        return dict(c)
