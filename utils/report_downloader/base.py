import os
import json
import time
import requests
from abc import ABC, abstractmethod
from typing import Optional, Union, List

# from fastapi import HTTPException, status

from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import (
    TimeoutException,
    ElementClickInterceptedException,
    NoSuchElementException,
)

from requests.adapters import HTTPAdapter
from requests.exceptions import Timeout, ReadTimeout, ConnectTimeout
from urllib3.util.retry import Retry


class BaseReportDownloader(ABC):

    def __init__(self, client_id: str):
        self.client_id = client_id
        self.driver: Optional[webdriver.Chrome] = None
        self.download_dir: Optional[str] = None

        # ---- Hardened requests session ----
        self.session = requests.Session()
        retry = Retry(
            total=2,
            backoff_factor=1,
            status_forcelist=[500, 502, 503, 504],
        )
        adapter = HTTPAdapter(max_retries=retry)
        self.session.mount("https://", adapter)
        self.session.mount("http://", adapter)

    # ---------------------------------------
    # DRIVER
    # ---------------------------------------
    def get_driver(self) -> webdriver.Chrome:
        chrome_options = Options()
        chrome_options.binary_location = "/usr/bin/chromium-browser"
        chrome_options.add_argument("--headless=new")
        chrome_options.add_argument("--no-sandbox")
        chrome_options.add_argument("--disable-dev-shm-usage")

        service = Service("/usr/lib/chromium-browser/chromedriver")
        return webdriver.Chrome(service=service, options=chrome_options)
        
    def start(self):
        try:
            self.driver = self.get_driver()
        except Exception as e:
            self.stop()
            raise RuntimeError(f"{self.get_provider_name()} initialization failed.")
            # raise HTTPException(
            #     status_code=503,
            #     detail=f"{self.get_provider_name()} initialization failed."
            # ) from e
        else:
            self.login()

    def stop(self):
        if self.driver:
            try:
                self.driver.quit()
            finally:
                self.driver = None

    # ---------------------------------------
    # UTILS
    # ---------------------------------------
    def _create_download_dir(self) -> str:
        path = os.path.join(os.getcwd(), "static", self.client_id, str(int(time.time())))
        os.makedirs(path, exist_ok=True)
        return path

    def wait_ready(self, timeout=30):
        WebDriverWait(self.driver, timeout).until(
            lambda d: d.execute_script("return document.readyState") == "complete"
        )

    def wait_css(self, selector: str, timeout=10, visible=False, clickable=False):
        if clickable:
            condition = EC.element_to_be_clickable((By.CSS_SELECTOR, selector))
        elif visible:
            condition = EC.visibility_of_element_located((By.CSS_SELECTOR, selector))
        else:
            condition = EC.presence_of_element_located((By.CSS_SELECTOR, selector))

        return WebDriverWait(self.driver, timeout).until(condition)

    def save_json(self, data: dict):
        with open(f"{self.download_dir}/credit_report.json", "w") as f:
            json.dump(data, f, indent=4)

    # ---------------------------------------
    # ERROR GUARD
    # ---------------------------------------
    def validate_error_message(self, identifiers: Union[str, List[str]]) -> None:
        if isinstance(identifiers, str):
            identifiers = [identifiers]

        for selector in identifiers:
            try:
                element = self.wait_css(selector, timeout=3, visible=True)
                message = element.text.strip()

                if message:
                    raise RuntimeError(message)
                    # raise HTTPException(
                    #     status_code=401,
                    #     detail=message
                    # )

            except TimeoutException:
                continue

    # -----------------------------------------
    # SESSION
    # -----------------------------------------
    def build_authenticated_session(self, warmup_url: str):

        self.driver.get(warmup_url)
        self.wait_ready()

        for cookie in self.driver.get_cookies():
            self.session.cookies.set(cookie["name"], cookie["value"])

        self.session.headers.update({
            "User-Agent": self.driver.execute_script(
                "return navigator.userAgent;"
            ),
            "Accept": "application/json,text/plain,*/*",
            "Referer": warmup_url,
        })

    # -----------------------------------------
    # TEMPLATE
    # -----------------------------------------
    def download(self) -> str:
        try:
            self.start()
            data = self.fetch_report()

        except TimeoutException:
            raise RuntimeError("Browser operation timed out.")
            # raise HTTPException(
            #     status_code=408,
            #     detail="Browser operation timed out."
            # )

        except (ReadTimeout, ConnectTimeout, Timeout):
            raise RuntimeError(f"{self.get_provider_name()} server timeout.")
            # raise HTTPException(
            #     status_code=408,
            #     detail=f"{self.get_provider_name()} server timeout."
            # )

        except ElementClickInterceptedException:
            raise RuntimeError(f"Unable to interact with {self.get_provider_name()} page.")
            # raise HTTPException(
            #     status_code=400,
            #     detail=f"Unable to interact with {self.get_provider_name()} page."
            # )
            
        else:
            self.download_dir = self._create_download_dir()
            self.save_json(data)
            return self.download_dir
        
        finally:
            self.stop()

    
    def refresh(self, check_only: bool = True) -> str:
        try:
            self.start()
            data = self.refresh_report(check_only)

        except TimeoutException:
            raise RuntimeError("Browser operation timed out.")
            # raise HTTPException(
            #     status_code=408,
            #     detail="Browser operation timed out."
            # )

        except (ReadTimeout, ConnectTimeout, Timeout):
            raise RuntimeError(f"{self.get_provider_name()} server timeout.")
            # raise HTTPException(
            #     status_code=408,
            #     detail=f"{self.get_provider_name()} server timeout."
            # )

        except ElementClickInterceptedException:
            raise RuntimeError(f"Unable to interact with {self.get_provider_name()} page.")
            # raise HTTPException(
            #     status_code=400,
            #     detail=f"Unable to interact with {self.get_provider_name()} page."
            # )
            
        else:
            return data
        finally:
            self.stop()


    # -----------------------------------------
    # ABSTRACT
    # -----------------------------------------
    @abstractmethod
    def login(self): pass

    @abstractmethod
    def refresh_report(self): pass

    @abstractmethod
    def fetch_report(self) -> dict: pass

    @abstractmethod
    def get_provider_name(self) -> str: pass
