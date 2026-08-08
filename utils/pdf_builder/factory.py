from .smart_credit_pdf_builder import SmartCreditPDFBuilder
from .my_free_score_now_pdf_builder import MyFreeScoreNowPDFBuilder
from .identity_iq_pdf_builder import IdentityIqPDFBuilder
from .my_score_iq_pdf_builder import MyScoreIqPDFBuilder


def get_pdf_builder(provider: str):
    mapping = {
        "myFreeScoreNow": MyFreeScoreNowPDFBuilder,
        "myScoreIQ": MyScoreIqPDFBuilder,
        "smartCredit": SmartCreditPDFBuilder,
        "identityIQ": IdentityIqPDFBuilder
    }

    return mapping.get(provider)
