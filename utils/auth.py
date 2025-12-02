"""
Google OAuth gate for the Streamlit app.
"""

from __future__ import annotations

import requests
import streamlit as st
from streamlit_oauth import OAuth2Component

from src.config import SETTINGS

AUTHORIZE_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
USERINFO_URL = "https://www.googleapis.com/oauth2/v3/userinfo"


def _build_oauth_component() -> OAuth2Component:
    if not (SETTINGS.google_client_id and SETTINGS.google_client_secret and SETTINGS.google_redirect_uri):
        st.error("Google OAuth credentials are not configured. Please set GOOGLE_CLIENT_ID/SECRET/REDIRECT_URI.")
        st.stop()
    return OAuth2Component(
        client_id=SETTINGS.google_client_id,
        client_secret=SETTINGS.google_client_secret,
        authorize_endpoint=AUTHORIZE_URL,
        token_endpoint=TOKEN_URL,
        refresh_token_endpoint=TOKEN_URL,
    )


def _fetch_userinfo(access_token: str) -> dict:
    response = requests.get(
        USERINFO_URL,
        headers={"Authorization": f"Bearer {access_token}"},
        timeout=10,
    )
    response.raise_for_status()
    return response.json()


def require_google_login() -> dict:
    """
    Force the user through Google OAuth and return their profile if domain is allowed.
    """
    if "user_info" in st.session_state:
        return st.session_state["user_info"]

    if SETTINGS.disable_google_login:
        user = {
            "email": "demo@valecta.ai",
            "hd": "valecta.ai",
        }
        st.session_state["user_info"] = user
        return user

    if not SETTINGS.allowed_google_domains:
        st.error("No allowed Google domains configured. Set ALLOWED_GOOGLE_DOMAINS.")
        st.stop()

    oauth2 = _build_oauth_component()
    scope_str = "openid email profile"
    result = oauth2.authorize_button(
        "🔐 Sign in with Google",
        scope=scope_str,
        redirect_uri=SETTINGS.google_redirect_uri,
        key="google-oauth",
    )

    if not result:
        st.stop()

    token = result.get("token", {})
    access_token = token.get("access_token")
    if not access_token:
        st.error("Google authentication failed. Please try again.")
        st.stop()

    user_info = _fetch_userinfo(access_token)
    email = user_info.get("email", "")
    domain = (user_info.get("hd") or (email.split("@", maxsplit=1)[-1] if email else "")).lower()
    allowed = SETTINGS.allowed_google_domains

    if domain not in allowed:
        st.error("Your Google Workspace domain is not authorized for this app.")
        st.stop()

    st.session_state["user_info"] = user_info
    return user_info