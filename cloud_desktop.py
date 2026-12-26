"""Shareable desktop launcher: contains no keys, asks for a password at start.

The database login is fetched over HTTPS and kept only in memory.
"""

from __future__ import annotations

import os
import tkinter as tk
from tkinter import messagebox, simpledialog

import httpx

SERVER = os.getenv("SMARTBILL_SERVER", "https://smartbill-psar.onrender.com")
KEYS = ("DB_HOST", "DB_PORT", "DB_USER", "DB_PASSWORD", "DB_NAME")


def fetch_settings(password: str, server: str = SERVER) -> dict:
    """Return database settings, or raise RuntimeError with a message for the user."""
    try:
        # The free server can take about a minute to wake up.
        reply = httpx.post(
            f"{server}/desktop/config",
            headers={"X-Desktop-Password": password.encode("utf-8")},
            timeout=90,
        )
    except httpx.HTTPError as exc:
        raise RuntimeError(f"Could not reach the SmartBill server. Check the internet.\n\n{exc}") from exc
    if reply.status_code == 200:
        data = reply.json()
        return {key: str(data[key]) for key in KEYS}
    if reply.status_code in (401, 429):
        raise RuntimeError(reply.json().get("detail", "Wrong password."))
    raise RuntimeError(f"The server answered {reply.status_code}. Wait a minute and try again.")


def main() -> None:
    root = tk.Tk()
    root.withdraw()
    password = simpledialog.askstring("SmartBill", "Password:", show="*", parent=root)
    if not password:
        return
    try:
        os.environ.update(fetch_settings(password))
    except RuntimeError as exc:
        messagebox.showerror("SmartBill", str(exc), parent=root)
        return
    root.destroy()

    from main import main as run_app

    run_app()


if __name__ == "__main__":
    main()
