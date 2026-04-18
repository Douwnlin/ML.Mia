import joblib
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import Pipeline

FEATURES = ["volatility", "trend_strength"]

def train_scenario_model(df):
    X = df[FEATURES]
    y = df["scenario"]

    model = Pipeline([
        ("scaler", StandardScaler()),
        ("clf", LogisticRegression(max_iter=1000))
    ])

    model.fit(X, y)
    joblib.dump(model, "ml/scenario_model.pkl")
    return model


def load_model():
    return joblib.load("ml/scenario_model.pkl")
