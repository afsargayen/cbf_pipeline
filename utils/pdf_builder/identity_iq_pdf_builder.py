from .base import BasePDFBuilder


class IdentityIqPDFBuilder(BasePDFBuilder):

    def get_provider_name(self) -> str:
        return "IdentityIQ"
