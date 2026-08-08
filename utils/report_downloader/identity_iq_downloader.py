import json
from typing import Union
from selenium.webdriver.common.by import By
from fastapi import HTTPException, status
from selenium.common.exceptions import (
    TimeoutException,
    ElementClickInterceptedException,
    NoSuchElementException,
)

from src.core.settings import settings
from .base import BaseReportDownloader


class IdentityIQDownloader(BaseReportDownloader):

    def __init__(
        self,
        client_id: str,
        username: str,
        password: str,
        ssn: Union[str, None] = None,
        is_refresh: bool = False
    ):
        super().__init__(client_id)
        self.ssn = ssn
        self.username = username
        self.password = password
        self.is_refresh = is_refresh

    # -----------------------------------------
    # Provider
    # -----------------------------------------
    def get_provider_name(self):
        return "IdentityIQ"

    # -----------------------------------------
    # LOGIN
    # -----------------------------------------
    def login(self):
        self.driver.get(f"{settings.IDIQ_BASE_URI}/login.aspx")
        self.wait_ready()

        try:
            self.wait_css("#close-pc-btn-handler", clickable=True).click()
        except:
            pass
        
        self.wait_css("#txtUsername", visible=True).send_keys(self.username)
        self.wait_css("#txtPassword", visible=True).send_keys(self.password)

        self.wait_css("#imgBtnLogin", clickable=True).click()

        self.wait_ready()
        self.validate_error_message([
            ".css-qa23dg",
            "section.chakra-modal__content .chakra-text.css-1bqncbg"
        ])

        self._handle_security_question()

    # -----------------------------------------
    # SECURITY QUESTION
    # -----------------------------------------
    def _handle_security_question(self):
        if "security-question" not in self.driver.current_url:
            return

        self.wait_css("#FBfbforcechangesecurityanswer_txtSecurityAnswer", visible=True).send_keys(self.ssn)
        self.wait_css("#FBfbforcechangesecurityanswer_ibtSubmit", clickable=True).click()
        self.wait_ready()
        self.validate_error_message(".css-qa23dg")
        
    # -----------------------------------------
    # REFRESH
    # -----------------------------------------
    def refresh_report(self):
        pass

    # -----------------------------------------
    # FETCH
    # -----------------------------------------
    def fetch_report(self) -> dict:
        if self.is_refresh:
            self.refresh_report()

        self.build_authenticated_session(
            f"{settings.IDIQ_BASE_URI}/CreditReport.aspx"
        )

        response = self.session.get(
            f"{settings.IDIQ_BASE_URI}/CreditReport.aspx?view=json",
            allow_redirects=True,
            timeout=(15, 90),
        )

        # session expired
        if "login" in response.url.lower():
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Session expired while accessing IdentityIQ report."
            )

        if any(x in response.url.lower() for x in ["techerror", "404"]):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="This account is not accessible on IdentityIQ."
            )
            
        if "JSON_CALLBACK" not in response.text:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Credit report JSON not returned from IdentityIQ."
            )
        
        try:
            json_data = response.text.replace(
                "JSON_CALLBACK(", ""
            ).rstrip(")")

            return json.loads(json_data)
        except Exception:
            raise HTTPException(
                status_code=502,
                detail="Invalid JSON received from IdentityIQ."
            )
