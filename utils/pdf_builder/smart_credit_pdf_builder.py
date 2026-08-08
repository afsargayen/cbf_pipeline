from .base import BasePDFBuilder


class SmartCreditPDFBuilder(BasePDFBuilder):

    def get_provider_name(self) -> str:
        return "SmartCredit"
