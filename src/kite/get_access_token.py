import os
import sys
import webbrowser
from urllib.parse import urlparse, parse_qs
from typing import Optional

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
print(f"Project root: {PROJECT_ROOT}")
# try loading .env if python-dotenv is available
try:
    from dotenv import load_dotenv  # type: ignore
    env_path = os.path.join(PROJECT_ROOT, ".env")
    if os.path.exists(env_path):
        load_dotenv(env_path)
except Exception:
    pass

# lazy import kiteconnect
try:
    import importlib

    _kc = importlib.import_module("kiteconnect")
    KiteConnect = getattr(_kc, "KiteConnect")
except Exception:
    KiteConnect = None


def _get_env_or_prompt(name: str, prompt_msg: str) -> str:
    val = os.getenv(name, "")
    if val:
        return val
    try:
        return input(f"{prompt_msg}: ").strip()
    except KeyboardInterrupt:
        print("\nAborted.")
        sys.exit(1)


def extract_request_token(redirect_url_or_token: str) -> Optional[str]:
    # accept either raw token or the full redirected URL
    if "request_token=" in redirect_url_or_token:
        parsed = urlparse(redirect_url_or_token)
        qs = parse_qs(parsed.query)
        tokens = qs.get("request_token") or qs.get("requestToken")
        if tokens:
            return tokens[0]
        return None
    # if looks like a token (no spaces, short), return as-is
    token = redirect_url_or_token.strip()
    if token and "=" not in token and len(token) > 10:
        return token
    return None


def main():
    if KiteConnect is None:
        print("kiteconnect library not found. Install with: pip install kiteconnect")
        sys.exit(1)

    api_key = _get_env_or_prompt("API_KEY", "Enter your Kite API_KEY")
    api_secret = _get_env_or_prompt("API_SECRET", "Enter your Kite API_SECRET")

    kite = KiteConnect(api_key=api_key)

    login_url = kite.login_url()
    print("\nOpen the following URL in a browser, login and authorize the app:")
    print(login_url)
    try:
        webbrowser.open(login_url)
    except Exception:
        pass

    # prompt for the request_token (or full redirected URL)
    rt_input = input("\nAfter login, paste the redirected URL or the request_token value: ").strip()
    request_token = extract_request_token(rt_input)
    if not request_token:
        print("Could not extract request_token. Paste the full redirected URL that contains ?request_token=...")
        sys.exit(1)

    try:
        data = kite.generate_session(request_token, api_secret=api_secret)
    except Exception as e:
        print("Failed to generate session:", e)
        sys.exit(1)

    access_token = data.get("access_token") or data.get("data", {}).get("access_token")
    if not access_token:
        print("No access_token returned. Full response:")
        print(data)
        sys.exit(1)

    print("\nSUCCESS: Access token obtained.")
    print("ACCESS_TOKEN=", access_token)
    print("You can export this value as environment variable or save it to .env in the project root.")
    save = input(f"Save ACCESS_TOKEN to {os.path.join(PROJECT_ROOT, '.env')}? [y/N]: ").strip().lower()
    if save == "y":
        env_file = os.path.join(PROJECT_ROOT, ".env")
        # preserve existing file and append/update ACCESS_TOKEN (simple append; user should not commit)
        lines = []
        if os.path.exists(env_file):
            with open(env_file, "r", encoding="utf8") as f:
                lines = f.read().splitlines()
        # remove existing ACCESS_TOKEN line(s)
        lines = [ln for ln in lines if not ln.strip().startswith("ACCESS_TOKEN=")]
        lines.append(f"ACCESS_TOKEN={access_token}")
        with open(env_file, "w", encoding="utf8") as f:
            f.write("\n".join(lines) + "\n")
        print(f"Wrote ACCESS_TOKEN to {env_file} (do not commit this file).")

    print("Done.")


if __name__ == "__main__":
    main()