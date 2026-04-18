import time
import uuid
from datetime import datetime, timezone

from core.runtime_health import traced_method


class OrderManager:

    def __init__(self, exchange, max_retries=3, on_update=None, alert_fn=None):
        self.exchange = exchange
        self.max_retries = max_retries
        self.on_update = on_update
        self.alert_fn = alert_fn
        self.orders = {}  # order_id -> state

    def _now(self):
        return datetime.now(timezone.utc).isoformat()

    def _emit(self, order):
        if self.on_update is None:
            return
        try:
            self.on_update(order.copy())
        except Exception:
            # OMS should not fail trading flow on logging callback errors.
            pass

    # ---------- CREATE ----------
    def create_order(self, symbol, side, amount):
        order_id = str(uuid.uuid4())

        self.orders[order_id] = {
            "id": order_id,
            "symbol": symbol,
            "side": side,
            "amount": float(amount),
            "status": "CREATED",
            "retries": 0,
            "exchange_id": None,
            "filled_price": None,
            "timestamp": self._now(),
        }
        self._emit(self.orders[order_id])

        return order_id

    # ---------- SUBMIT ----------
    @traced_method("OrderManager.submit_order")
    def submit_order(self, order_id):
        order = self.orders[order_id]

        try:
            res = self.exchange.create_market_order(
                order["symbol"],
                order["side"],
                order["amount"]
            )

            order["exchange_id"] = res.get("id")
            fp = res.get("average")
            if fp is not None:
                try:
                    order["filled_price"] = float(fp)
                except (TypeError, ValueError):
                    order["filled_price"] = None
            order["status"] = "FILLED"
            order["timestamp"] = self._now()
            self._emit(order)
            return order

        except Exception as e:
            order["status"] = "FAILED"
            order["error"] = str(e)
            order["timestamp"] = self._now()
            self._emit(order)
            return order

    # ---------- CHECK ----------
    def check_order(self, order_id):
        order = self.orders[order_id]

        if not order["exchange_id"]:
            return order

        try:
            res = self.exchange.fetch_order(
                order["exchange_id"],
                order["symbol"]
            )

            status = (res.get("status") or "").lower()

            if status == "closed":
                order["status"] = "FILLED"
                order["filled_price"] = res.get("average")
                order["timestamp"] = self._now()
                self._emit(order)
            elif status == "canceled":
                order["status"] = "FAILED"
                order["timestamp"] = self._now()
                self._emit(order)

        except Exception as e:
            order["error"] = str(e)
            order["timestamp"] = self._now()

        return order

    # ---------- RETRY ----------
    def retry_order(self, order_id):
        order = self.orders[order_id]

        if order["retries"] >= self.max_retries:
            order["status"] = "FAILED_FINAL"
            order["timestamp"] = self._now()
            self._emit(order)
            if self.alert_fn is not None:
                try:
                    self.alert_fn("WARNING", f"Order retries exceeded: {order['symbol']}")
                except Exception:
                    pass
            return order

        order["retries"] += 1
        order["timestamp"] = self._now()
        self._emit(order)
        time.sleep(1)

        return self.submit_order(order_id)

    # ---------- EXECUTE FULL FLOW ----------
    def execute(self, symbol, side, amount):
        order_id = self.create_order(symbol, side, amount)
        self.submit_order(order_id)

        for _ in range(5):  # check loop
            time.sleep(1)

            order = self.check_order(order_id)

            if order["status"] == "FILLED":
                return order

            if order["status"] == "FAILED":
                order = self.retry_order(order_id)
                if order["status"] == "FAILED_FINAL":
                    return order

        return self.orders[order_id]
