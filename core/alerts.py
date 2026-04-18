import smtplib
import time
from email.mime.text import MIMEText

from core.telegram_notify import send_telegram_message


class AlertSystem:

    def __init__(self, telegram_token=None, telegram_chat_id=None,
                 email_user=None, email_pass=None, email_to=None):

        # Legacy single chat_id still supported if env multi-target not set.
        self.telegram_token = telegram_token
        self.telegram_chat_id = telegram_chat_id

        self.email_user = email_user
        self.email_pass = email_pass
        self.email_to = email_to
        self._last_alert_ts: dict[str, float] = {}

    # ---------- TELEGRAM ----------
    def send_telegram(self, message):
        if send_telegram_message(message):
            return True
        if not self.telegram_token or not self.telegram_chat_id:
            return False
        try:
            import requests

            url = f"https://api.telegram.org/bot{self.telegram_token}/sendMessage"
            res = requests.post(
                url,
                json={"chat_id": self.telegram_chat_id, "text": message},
                timeout=8,
            )
            return bool(res.ok)
        except Exception:
            return False

    # ---------- EMAIL ----------
    def send_email(self, subject, message):
        if not self.email_user or not self.email_pass or not self.email_to:
            return False

        msg = MIMEText(message)
        msg["Subject"] = subject
        msg["From"] = self.email_user
        msg["To"] = self.email_to

        try:
            with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=10) as server:
                server.login(self.email_user, self.email_pass)
                server.send_message(msg)
            return True
        except Exception:
            return False

    # ---------- UNIFIED ----------
    def alert(self, level, message):
        full_msg = f"[{level}] {message}"
        key = f"{level}:{str(message)[:120]}"
        now = time.time()
        if key in self._last_alert_ts and (now - self._last_alert_ts[key]) < 30.0:
            return
        self._last_alert_ts[key] = now
        if len(self._last_alert_ts) > 400:
            for k in list(self._last_alert_ts.keys())[:200]:
                self._last_alert_ts.pop(k, None)

        self.send_telegram(full_msg)
        self.send_email(f"Mia Alert: {level}", full_msg)
