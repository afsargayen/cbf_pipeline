import inspect


class BaseDisputeDetector:

    def detect(self, row, **kwargs):
        """
        Returns dispute name if found, otherwise None.
        """
        for check in self.checks:
            func_params = inspect.signature(check).parameters
            args = []
            
            args.append(row)
            if "filtered_df" in func_params:
                args.append(kwargs.get("filtered_df"))

            if "latest_public_record" in func_params:
                args.append(kwargs.get("latest_public_record"))

            dispute = check(*args)
            if dispute:
                return dispute

        return None
