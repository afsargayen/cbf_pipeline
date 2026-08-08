import json
import logging
import requests
from typing import Optional, Union, Dict, Any
from cryptography.fernet import Fernet

# from fastapi import HTTPException, status
from requests.exceptions import RequestException, Timeout, ReadTimeout, ConnectTimeout
from selenium.common.exceptions import TimeoutException

from config.settings import settings
from .base import BaseReportDownloader
from ..common import detect_client_token

logger = logging.getLogger(__name__)


class MyFreeScoreNowDownloader(BaseReportDownloader):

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

        self.is_client_token = detect_client_token(password)
        self.token: Optional[str] = None
        self.base_url = settings.MY_FREE_SCORE_NOW_BASE_URI
        self.scrape_url = settings.MY_FREE_SCORE_NOW_BASE_SCRAPPED_URI

        self.auth_username = settings.MY_FREE_SCORE_NOW_AUTH_USERNAME
        self.auth_password = self.get_decrypted_password()

    # -----------------------------------------
    # STATIC: decrypt API password
    # -----------------------------------------
    @staticmethod
    def get_decrypted_password() -> str:
        """
        Decrypt MyFreeScoreNow API password stored in settings.
        Static because it does not depend on instance state.
        """
        try:
            encryption_key = settings.FERNET_KEY.encode()
            encrypted_password = settings.MY_FREE_SCORE_NOW_AUTH_PASSWORD.encode()

            cipher = Fernet(encryption_key)
            decrypted_password = cipher.decrypt(encrypted_password).decode()

            return decrypted_password
            
        except Exception as e:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Failed to decrypt MyFreeScoreNow credentials."
            ) from e
            
    # -----------------------------------------
    # STATIC: encrypt API password
    # -----------------------------------------
    @staticmethod
    def get_encrypted_password(password: str) -> str:
        """
        Encrypt MyFreeScoreNow API password stored in settings.
        Static because it does not depend on instance state.
        """
        try:
            key = settings.FERNET_KEY.encode()
            cipher = Fernet(key)
            encrypted = cipher.encrypt(password.encode())
            return encrypted.decode()

        except Exception as e:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Failed to decrypt MyFreeScoreNow credentials."
            ) from e
                
    # -----------------------------------------
    # Provider
    # -----------------------------------------
    def get_provider_name(self):
        return "MyFreeScoreNow"
    
    # -----------------------------------------
    # OVERRIDE start() method
    # -----------------------------------------
    def start(self):
        try:
            if self.is_refresh or not self.is_client_token:
                self.driver = self.get_driver()
        except Exception as e:
            self.stop()
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=f"{self.get_provider_name()} initialization failed."
            ) from e
        else:
            self.login()
            
    # -----------------------------------------
    # LOGIN
    # -----------------------------------------
    def login(self):
        if self.is_client_token:
            try:
                response = self.session.post(
                    f"{self.base_url}/login",
                    data={
                        "email": self.auth_username,
                        "password": self.auth_password,
                    },
                    timeout=30
                )

                response.raise_for_status()

                data = response.json()
                self.token = data.get("token")

                if not self.token:
                    raise HTTPException(
                        status_code=status.HTTP_401_UNAUTHORIZED,
                        detail="Authentication token not received."
                    )
            except (Timeout, ReadTimeout, ConnectTimeout):
                raise HTTPException(
                    status_code=status.HTTP_408_REQUEST_TIMEOUT,
                    detail="MyFreeScoreNow authentication timed out."
                )

            except RequestException:
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail="Failed to authenticate with MyFreeScoreNow."
                )
        elif self.driver:
            self.login_via_portal()

    def login_via_portal(self):
        self.driver.get(f"{self.scrape_url}/login")
        self.wait_ready()

        self.wait_css("#j_username", visible=True).send_keys(self.username)
        self.wait_css("#j_password", visible=True).send_keys(self.password)

        btn = self.wait_css("button.btn.btn-lg.btn-primary", visible=True)
        self.driver.execute_script("arguments[0].click();", btn)

        self.wait_ready()
        self.validate_error_message(".alert-error")

        if "reactivation" in self.driver.current_url:
            raise HTTPException(
                status_code=401,
                detail="SmartCredit account is blocked."
            )
            
    # -----------------------------------------
    # REFRESH
    # -----------------------------------------
    def refresh_report(self, check_only: bool = True) -> Optional[bool]:
        """
        check_only=True  -> only checks refresh availability
        check_only=False -> triggers refresh if available

        Returns:
            True  -> refresh successful / available
            False -> not available / failed
            None  -> unexpected error
        """

        def _post(url: str, context: str) -> Optional[Dict[str, Any]]:
            """Safe POST wrapper with retries + JSON parsing"""
            for attempt in range(2):  # simple retry
                try:
                    response = self.session.post(
                        url,
                        headers={"Authorization": f"Bearer {self.token}"},
                        data={
                            "email": self.username,
                            "client_token": self.password,
                        },
                        timeout=60,
                    )

                    response.raise_for_status()

                    try:
                        return response.json()
                    except ValueError:
                        logger.error("[%s] Invalid JSON response", context)
                        return None

                except requests.exceptions.Timeout:
                    logger.warning(
                        "[%s] Timeout (attempt %s) – retrying...",
                        context,
                        attempt + 1,
                    )
                except requests.exceptions.HTTPError as e:
                    logger.error(
                        "[%s] HTTP %s: %s",
                        context,
                        e.response.status_code if e.response else "Unknown",
                        str(e),
                    )
                    return None
                except requests.exceptions.RequestException as e:
                    logger.error("[%s] Network error: %s", context, str(e))
                    return None

            return None

        # Step 1: Check status
        status_data = _post(f"{self.base_url}/member/3B/status-check", "status-check")
        if not status_data:
            return None

        success = status_data.get("success")
        refresh_available = status_data.get("refresh_available", False)

        if not success:
            logger.warning("[status-check] API returned success=False")
            return False

        # Only checking availability
        if check_only:
            logger.info("[status-check] Refresh available: %s", refresh_available)
            return refresh_available

        # Step 2: Refresh if available
        if not refresh_available:
            logger.info("[refresh] No free refresh available.")
            return False

        refresh_data = _post(f"{self.base_url}/member/3B/refresh", "refresh")
        if not refresh_data:
            return None
        
        if refresh_data.get("success"):
            logger.info("[refresh] Report refreshed successfully.")
            return True

        logger.warning("[refresh] Refresh failed.")
        return False

    # -----------------------------------------
    # FETCH
    # -----------------------------------------
    def fetch_report(self) -> dict:
        if self.is_refresh:
            self.refresh_report(False)

        if self.is_client_token:
            if not self.token:
                raise HTTPException(
                    status_code=401,
                    detail="Authentication token missing."
                )

            try:
                response = self.session.post(
                    f"{self.base_url}/fetch-3B-json",
                    headers={"Authorization": f"Bearer {self.token}"},
                    data={
                        "email": self.username,
                        "client_token": self.password,
                    },
                    timeout=60
                )

                response.raise_for_status()

                data = response.json()
                report = data.get("data")

                if not report:
                    raise HTTPException(
                        status_code=502,
                        detail="Empty report received from MyFreeScoreNow."
                    )

                return report

            except (Timeout, ReadTimeout, ConnectTimeout):
                raise HTTPException(
                    status_code=408,
                    detail="MyFreeScoreNow report request timed out."
                )

            except RequestException:
                raise HTTPException(
                    status_code=502,
                    detail="Failed to fetch report from MyFreeScoreNow."
                )

            except json.JSONDecodeError:
                raise HTTPException(
                    status_code=502,
                    detail="Invalid JSON received from MyFreeScoreNow."
                )
        else:
            self.build_authenticated_session(
                f"{self.scrape_url}/member/home/"
            )

            response = self.session.get(
                f"{self.scrape_url}/member/credit-report/3b/simple.htm?format=JSON",
                allow_redirects=True,
                timeout=(15, 90),
            )

            # session expired
            if "/login" in response.url:
                raise HTTPException(
                    status_code=401,
                    detail="Session expired while accessing MyFreeScoreNow report."
                )

            if response.url.endswith("/confirm.htm"):
                raise HTTPException(
                    status_code=401,
                    detail="MyFreeScoreNow requires report refresh."
                )

            if not response.text.strip():
                raise HTTPException(
                    status_code=502,
                    detail="Empty response received from MyFreeScoreNow."
                )
            
            try:
                data = json.loads(response.text)
                raw_report = data.get("rawReport", {})

                # MyFreeScoreNow returns rawReport as string JSON
                if isinstance(raw_report, str):
                    raw_report = json.loads(raw_report)

                return raw_report
            except Exception:
                raise HTTPException(
                    status_code=502,
                    detail="Invalid JSON received from MyFreeScoreNow."
                )
    
    # -----------------------------------------
    # LOGOUT
    # -----------------------------------------
    def logout(self) -> None:
        if not self.token:
            return

        try:
            self.session.get(
                f"{self.base_url}/logout",
                headers={"Authorization": f"Bearer {self.token}"},
                timeout=15
            )
        except Exception:
            # logout failure should NEVER break flow
            pass
        finally:
            self.token = None
    
    # -----------------------------------------
    # OVERRIDE stop() method
    # -----------------------------------------
    def stop(self):
        if self.driver:
            try:
                self.driver.quit()
            except Exception:
                pass
            finally:
                self.driver = None
        
        if self.is_client_token:
            self.logout()
