import json
from typing import Union
from selenium.webdriver.common.by import By
# from fastapi import HTTPException, status
from selenium.common.exceptions import (
    TimeoutException,
    ElementClickInterceptedException,
    NoSuchElementException,
)

from src.core.settings import settings
from .base import BaseReportDownloader


class SmartCreditDownloader(BaseReportDownloader):

    def __init__(
        self,
        client_id: str,
        username: str,
        password: str,
        ssn: Union[str, None] = None,
        is_refresh: bool = False
    ):
        super().__init__(client_id)
        self.username = username
        self.password = password
        self.is_refresh = is_refresh

    # -----------------------------------------
    # Provider
    # -----------------------------------------
    def get_provider_name(self):
        return "SmartCredit"

    # -----------------------------------------
    # LOGIN
    # -----------------------------------------
    def login(self):
        self.driver.get(f"{settings.SMARTCREDIT_BASE_URI}/login")
        self.wait_ready()

        self.wait_css("#loginId", visible=True).send_keys(self.username)
        self.wait_css("#password", visible=True).send_keys(self.password)

        btn = self.wait_css('button[name="login"]', visible=True)
        self.driver.execute_script("arguments[0].click();", btn)

        self.wait_ready()
        self.validate_error_message("p.mx-auto.my-0.pl-2rem")

        if "reactivation" in self.driver.current_url:
            raise HTTPException(
                status_code=401,
                detail="SmartCredit account is blocked."
            )

    # -----------------------------------------
    # REFRESH
    # -----------------------------------------
    def refresh_report(self):
        self.driver.get(
            f"{settings.SMARTCREDIT_BASE_URI}/member/credit-report/3b/confirm.htm"
        )
        self.wait_ready()

        try:
            checkbox = self.wait_css("[name=isConfirmedTerms]", timeout=5)
            if checkbox:
                self.driver.execute_script("arguments[0].click();", checkbox)

                btn = self.wait_css("button.btn.btn-lg.btn-primary", visible=True)
                self.driver.execute_script("arguments[0].click();", btn)

                self.wait_ready()
        except TimeoutException:
            pass  # already refreshed

    # -----------------------------------------
    # FETCH
    # -----------------------------------------
    def fetch_report(self) -> dict:
        if self.is_refresh:
            self.refresh_report()

        self.build_authenticated_session(
            f"{settings.SMARTCREDIT_BASE_URI}/member/home/"
        )

        response = self.session.get(
            f"{settings.SMARTCREDIT_BASE_URI}/member/credit-report/3b/simple.htm?format=JSON",
            allow_redirects=True,
            timeout=(15, 90),
        )

        # session expired
        if "/login" in response.url:
            raise HTTPException(
                status_code=401,
                detail="Session expired while accessing SmartCredit report."
            )

        if response.url.endswith("/confirm.htm"):
            raise HTTPException(
                status_code=401,
                detail="SmartCredit requires report refresh."
            )

        if not response.text.strip():
            raise HTTPException(
                status_code=502,
                detail="Empty response received from SmartCredit."
            )
        
        try:
            data = json.loads(response.text)
            raw_report = data.get("rawReport", {})

            # SmartCredit returns rawReport as string JSON
            if isinstance(raw_report, str):
                raw_report = json.loads(raw_report)

            return raw_report
        except Exception:
            raise HTTPException(
                status_code=502,
                detail="Invalid JSON received from SmartCredit."
            )
