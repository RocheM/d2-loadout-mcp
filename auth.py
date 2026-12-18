"""One-time Bungie OAuth setup for the D2 MCP server.

Usage:
  py auth.py status   # token health
  py auth.py login    # authorize your Bungie app (one time); tokens then auto-refresh
"""
import sys, time, secrets, webbrowser
import d2lib as L

REDIRECT_URL = "https://localhost:7777/"  # must match your Bungie app's registered Redirect URL

def status():
    tok = L._read_tokens()
    if not tok.get("refresh_token"):
        print("Not authorized yet. Run: py auth.py login")
        return
    now = time.time()
    print(f"Access token: {'valid' if tok.get('access_expires_at',0) > now else 'expired (auto-refreshes on next use)'}")
    print(f"Refresh token: ~{(tok.get('refresh_expires_at',0)-now)/86400:.0f} days left (re-run login before it expires)")
    try:
        mt, mid = L.get_membership()
        print(f"Membership: type={mt} id={mid}  (access token works)")
    except Exception as e:
        print(f"Membership check failed: {e}")

def login():
    cfg = L.load_config()
    state = secrets.token_urlsafe(16)
    auth_url = (f"https://www.bungie.net/en/OAuth/Authorize?client_id={cfg['oauth_client_id']}"
                f"&response_type=code&state={state}")
    print(f"\n1) Authorize (opening browser):\n{auth_url}\n")
    print(f"2) Approve. Browser lands on {REDIRECT_URL}?code=...  (the page won't load — that's fine).")
    print("3) Copy the `code` value from the address bar and paste it below.\n")
    webbrowser.open(auth_url)
    # ponytail: manual code paste for a one-time local auth — no callback server/cert worth owning.
    mid = L.exchange_code(input("code = ").strip())
    print(f"\nAuthorized. Bungie membership {mid} stored. Tokens auto-refresh from now on.")

if __name__ == "__main__":
    {"status": status, "login": login}.get(sys.argv[1] if len(sys.argv) > 1 else "status", status)()
