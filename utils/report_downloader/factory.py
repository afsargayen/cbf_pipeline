# from .smart_credit_downloader import SmartCreditDownloader
from .my_free_score_now_downloader import MyFreeScoreNowDownloader
# from .identity_iq_downloader import IdentityIQDownloader
# from .my_score_iq_downloader import MyScoreIQDownloader


def get_report_downloader(provider: str):
    mapping = {
        "myFreeScoreNow": MyFreeScoreNowDownloader,
        # "myScoreIQ": MyScoreIQDownloader,
        # "smartCredit": SmartCreditDownloader,
        # "identityIQ": IdentityIQDownloader
    }

    return mapping.get(provider)


def get_report_refresher(provider: str):
    mapping = {
        "myFreeScoreNow": MyFreeScoreNowDownloader,
        # "myScoreIQ": MyScoreIQDownloader,
        # "smartCredit": SmartCreditDownloader,
        # "identityIQ": IdentityIQDownloader
    }

    return mapping.get(provider)
