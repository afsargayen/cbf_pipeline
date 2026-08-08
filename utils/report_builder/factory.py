from .smart_credit_builder import SmartCreditBuilder
from .my_free_score_now_builder import MyFreeScoreNowBuilder
from .identity_iq_builder import IdentityIqBuilder
from .my_score_iq_builder import MyScoreIqBuilder


def get_builder(provider: str):
    mapping = {
        "myFreeScoreNow": MyFreeScoreNowBuilder,
        "myScoreIQ": MyScoreIqBuilder,
        "smartCredit": SmartCreditBuilder,
        "identityIQ": IdentityIqBuilder
    }

    return mapping.get(provider)
