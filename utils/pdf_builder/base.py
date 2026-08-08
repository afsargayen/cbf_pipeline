import re
import json
import random
from typing import Optional
from datetime import datetime
from dateutil.relativedelta import relativedelta
from reportlab.lib.pagesizes import LETTER
from reportlab.platypus import Table, TableStyle, Paragraph, SimpleDocTemplate, Spacer
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.pdfgen import canvas
from reportlab.lib.enums import TA_CENTER

from ..common import remove_at_sign_from_keys, parse_date

class BasePDFBuilder:
    def __init__(self, credit_report: dict, directory: str):
        self.directory = directory
        self.credit_report = credit_report
        self.styles = self.__define_styles()

    def __define_styles(self):
        styles = getSampleStyleSheet()

        styles.add(ParagraphStyle(
            name="InfoText",
            parent=styles["Normal"],
            fontSize=9,
            textColor=colors.grey,
            leading=10,
            leftIndent=20,
            rightIndent=20,
            spaceAfter=6,
        ))

        styles.add(ParagraphStyle(
            name="CustomBodyText",
            parent=styles["BodyText"],
            fontSize=9,
            leading=12,
        ))

        styles.add(ParagraphStyle(
            name="CustomBodyText2",
            parent=styles["BodyText"],
            fontSize=7,
            leading=9,
        ))

        styles.add(ParagraphStyle(
            name="CustomBodyText3",
            parent=styles["BodyText"],
            fontSize=6,
            leading=8,
        ))

        styles.add(ParagraphStyle(
            name="Centered",
            alignment=TA_CENTER,
            fontSize=10,
            spaceAfter=12,
        ))

        styles.add(ParagraphStyle(
            name="Centered2",
            alignment=TA_CENTER,
            fontSize=15,
            spaceAfter=17,
        ))

        return styles

    def header_footer(self, canvas_obj, total_pages: int, report_date: str):
        width, height = LETTER
        report_date = parse_date(report_date)
        date_str = report_date.strftime("%B %d, %Y") if report_date else datetime.today().strftime("%B %d, %Y")
        canvas_obj.setFont("Helvetica", 9)
        canvas_obj.drawString(40, height - 30, date_str)
        canvas_obj.drawRightString(
            width - 40, height - 30, f"Credit Report - {self.get_provider_name()}")

        page_num = canvas_obj.getPageNumber()
        canvas_obj.drawRightString(width - 40, 30, f"Page {page_num} of {total_pages}")

    class NumberedCanvas(canvas.Canvas):
        def __init__(self, *args, header_footer_func=None, report_date=None, **kwargs):
            super().__init__(*args, **kwargs)
            self._saved_page_states = []
            self.report_date = report_date
            self.header_footer_func = header_footer_func

        def showPage(self):
            self._saved_page_states.append(dict(self.__dict__))
            self._startPage()

        def save(self):
            total_pages = len(self._saved_page_states)
            for state in self._saved_page_states:
                self.__dict__.update(state)
                if self.header_footer_func:
                    self.header_footer_func(self, total_pages, self.report_date)
                canvas.Canvas.showPage(self)
            canvas.Canvas.save(self)

    def __cell(self, text):
        text = text.replace("\n", "<br/>") if isinstance(text, str) else text or ""
        return Paragraph(text, self.styles["CustomBodyText"])

    def __extract_value(self, data: list|dict, field: str, bureau: str):
        if isinstance(data, list):
            value = next(
                (item for item in data if item.get("bureau", "").lower() == bureau.lower()),
                {}
            )
            
            return value.get(field, "-")
        else:
            return data.get(bureau, {}).get(field, "-")
        
    def __extract(self, data: list, field: str, is_same: bool = False):
        def try_parse_date(value):
            if not isinstance(value, str):
                return None
            value = value.strip()
            for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%d-%m-%Y"):
                try:
                    return datetime.strptime(value, fmt).strftime("%m/%d/%Y")
                except ValueError:
                    continue
            return None

        def clean_name(value):
            # Remove dashes and extra spaces
            cleaned = re.sub(r"\s*-\s*", " ", value)
            return " ".join(cleaned.split()) or '-'

        def format_value(value):
            if isinstance(value, list):
                if field == "c_employer" and is_same:
                    return "<br/>".join(format_value(v) for v in value[1:]) if len(value) > 1 else '-'
                elif field == "c_employer" and not is_same:
                    return value[0] if len(value) > 0 else '-'
                return "<br/>".join(format_value(v) for v in value)
            if isinstance(value, str):
                if field in ["name", "also_known_as"]:
                    return clean_name(value)
                parsed_date = try_parse_date(value)
                return parsed_date if parsed_date else value.strip()
            return str(value) if value not in [None, ""] else "-"

        return [
            self.__cell(format_value(self.__extract_value(data, field, "TransUnion"))),
            self.__cell(format_value(self.__extract_value(data, field, "Equifax"))),
            self.__cell(format_value(self.__extract_value(data, field, "Experian"))),
        ]

    def __build_credit_score_table(self, data: list):
        
        rows = [
            [
                Paragraph("<b>TransUnion</b>", self.styles["Centered"]),
                Paragraph("<b>Equifax</b>", self.styles["Centered"]),
                Paragraph("<b>Experian</b>", self.styles["Centered"])
            ],
            [
                Paragraph(str(self.__extract_value(data, "credit_score", "TransUnion")), self.styles["Centered2"]),
                Paragraph(str(self.__extract_value(data, "credit_score", "Equifax")), self.styles["Centered2"]),
                Paragraph(str(self.__extract_value(data, "credit_score", "Experian")), self.styles["Centered2"]),
            ]
        ]
        table = Table(rows, colWidths=[175, 175, 175])
        table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor("#EDEDED")),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('FONTNAME', (0, 1), (-1, -1), 'Helvetica'),
            ('FONTSIZE', (0, 0), (-1, -1), 9),
            ('WORDWRAP', (0, 0), (-1, -1), True),
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('LEFTPADDING', (0, 0), (-1, -1), 6),
            ('RIGHTPADDING', (0, 0), (-1, -1), 6),
        ]))

        return table

    def __build_personal_info_table(self, data: list):
        rows = [
            ["", "TransUnion", "Equifax", "Experian"],
            ["Name"] + self.__extract(data, "name"),
            ["Also Known As"] + self.__extract(data, "also_known_as"),
            ["Birth Year"] + self.__extract(data, "birth_year"),
            ["Current Address"] + self.__extract(data, "current_address"),
            ["Past Address"] + self.__extract(data, "past_address"),
            ["Current Employer"] + self.__extract(data, "c_employer"),
            ["Previous Employer"] + self.__extract(data, "c_employer", True),
        ]

        col_widths = [105, 140, 140, 140]

        table = Table(rows, repeatRows=1, colWidths=col_widths)
        table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor("#EDEDED")),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            # ('GRID', (0, 0), (-1, -1), 0.25, colors.grey),
            ('FONTNAME', (0, 1), (-1, -1), 'Helvetica'),
            ('FONTSIZE', (0, 0), (-1, -1), 9),
            ('WORDWRAP', (0, 0), (-1, -1), True),
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('LEFTPADDING', (0, 0), (-1, -1), 6),
            ('RIGHTPADDING', (0, 0), (-1, -1), 6),
        ]))

        return table

    def __build_summary_table(self, data: dict):
        bureau_data = {
            bureau: {
                **summary['summary'].get("account_summary", {}),
                **summary['summary'].get("inquiry_summary", {}),
                **summary['summary'].get("pub_rec_summary", {})
            }
            for bureau, summary in data.items()
            if 'summary' in summary
        }

        rows = [
            ["", "TransUnion", "Equifax", "Experian"],
            ["Total Accounts"] + self.__extract(bureau_data, "total_accounts"),
            ["Open Accounts"] + self.__extract(bureau_data, "open_accounts"),
            ["Closed Accounts"] + self.__extract(bureau_data, "close_accounts"),
            ["Delinquent"] + self.__extract(bureau_data, "delinquent_accounts"),
            ["Derogatory"] + self.__extract(bureau_data, "derogatory_accounts"),
            ["Balances"] + self.__extract(bureau_data, "total_balances"),
            ["Total Monthly Payments"] + self.__extract(bureau_data, "total_monthly_payments"),
            ["Public Records"] + self.__extract(bureau_data, "number_of_records"),
            ["Inquiries(2 years)"] + self.__extract(bureau_data, "number_of_last_2_years"),
        ]

        col_widths = [105, 140, 140, 140]  # total ≈ 520 points (adjust for your margins)

        table = Table(rows, repeatRows=1, colWidths=col_widths)
        table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor("#EDEDED")),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            # ('GRID', (0, 0), (-1, -1), 0.25, colors.grey),
            ('FONTNAME', (0, 1), (-1, -1), 'Helvetica'),
            ('FONTSIZE', (0, 0), (-1, -1), 9),
            ('WORDWRAP', (0, 0), (-1, -1), True),
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('LEFTPADDING', (0, 0), (-1, -1), 6),
            ('RIGHTPADDING', (0, 0), (-1, -1), 6),
        ]))

        return table

    def __build_account_table(self, account: dict):
        print(account)
        rows = [
            ["", "TransUnion", "Equifax", "Experian"],
            ["Account #"] + self.__extract(account["data"], "account_number"),
            ["Account Type"] + self.__extract(account["data"], "account_type"),
            ["Balance"] + self.__extract(account["data"], "current_balance"),
            ["Account Status"] + self.__extract(account["data"], "account_status"),
            ["Date of Last Activity"] + self.__extract(account["data"], "date_last_active"),
            ["Date Reported"] + self.__extract(account["data"], "date_reported"),
            ["Date Opened"] + self.__extract(account["data"], "date_opened"),
            ["Account Description"] + self.__extract(account["data"], "account_designator"),
            ["Creditor Type"] + self.__extract(account["data"], "account_type_details"),
            ["Payment Status"] + self.__extract(account["data"], "pay_status"),
            ["Payment Amount"] + self.__extract(account["data"], "monthly_payment"),
            ["Last Payment"] + self.__extract(account["data"], "date_last_payment"),
            ["Term Length"] + self.__extract(account["data"], "no_of_months"),
            ["Past Due Amount"] + self.__extract(account["data"], "past_due"),
            ["Credit Limit"] + self.__extract(account["data"], "credit_limits"),
            ["Comments"] + self.__extract(account["data"], "comments"),
        ]

        table = Table(rows, repeatRows=1, colWidths=[105, 140, 140, 140])
        table.setStyle(TableStyle([
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor("#EDEDED")),
            ('FONTSIZE', (0, 0), (-1, -1), 9),
            ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('LEFTPADDING', (0, 0), (-1, -1), 6),
            ('RIGHTPADDING', (0, 0), (-1, -1), 6),
            ('WORDWRAP', (0, 0), (-1, -1), True),
        ]))
        return table

    def __build_pay_history_table(self, pay_history: list, bureau: str):
        def pad_history_to_24_months(history):
            if history:
                first_date = datetime.strptime(history[0]["date"], "%Y-%m-%d")
            else:
                first_date = datetime.today()

            missing = 24 - len(history)
            if missing > 0:
                padding = []
                for i in range(missing, 0, -1):
                    pad_date = (first_date - relativedelta(months=i)).strftime("%Y-%m-%d")
                    padding.append({"date": pad_date, "status": ""})
                history = padding + history

            return history

        if len(pay_history) > 0:

            sorted_history = sorted(pay_history, key=lambda x: x["date"])

            # Show only month abbreviation (Jan, Feb, etc.)
            sorted_history = sorted_history[-24:] if len(sorted_history) >= 24 else pad_history_to_24_months(sorted_history)
            month_labels = [
                Paragraph(dt.strftime("%b %y"), self.styles['CustomBodyText2']) if dt.strftime("%b") == "Jan" else dt.strftime("%b")
                for dt in [datetime.strptime(item["date"], "%Y-%m-%d") for item in sorted_history]
            ]
            statuses = [Paragraph(item["status"].strip(), self.styles['CustomBodyText2']
            if len(item["status"].strip()) < 4  else self.styles['CustomBodyText3'])
                        if item["status"].strip() else " " for item in sorted_history]

            header_row = ["Month"] + month_labels
            status_row = [bureau] + statuses

            col_width = 480 / len(month_labels)  # Assuming 520pt total table width

            table = Table([header_row, status_row], colWidths=[45, *[col_width] * len(month_labels)])
            table.setStyle(TableStyle([
                ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor("#EDEDED")),
                # ('GRID', (0, 0), (-1, -1), 0.25, colors.grey),
                ('FONTNAME', (0, 0), (-1, -1), 'Helvetica'),
                ('FONTSIZE', (0, 0), (-1, -1), 7),
                ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
                ('VALIGN', (0, 0), (-1, -1), 'TOP'),
                ('LEFTPADDING', (0, 0), (-1, -1), 2),
                ('RIGHTPADDING', (0, 0), (-1, -1), 2),
                ('WORDWRAP', (0, 0), (-1, -1), True),
            ]))

            return table
        else:
            status_row = [bureau] + ["NONE REPORTED"]

            table = Table([status_row], colWidths=[45, 480])
            table.setStyle(TableStyle([
                # ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor("#EDEDED")),
                # ('GRID', (0, 0), (-1, -1), 0.25, colors.grey),
                ('FONTNAME', (0, 0), (-1, -1), 'Helvetica'),
                ('FONTSIZE', (0, 0), (-1, -1), 7),
                ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
                ('VALIGN', (0, 0), (-1, -1), 'TOP'),
                ('LEFTPADDING', (0, 0), (-1, -1), 2),
                ('RIGHTPADDING', (0, 0), (-1, -1), 2),
                ('WORDWRAP', (0, 0), (-1, -1), True),
            ]))

            return table

    def __build_inquiry_table(self, data: list):
        inquiries = [
            [
                Paragraph(inquiry.get('subscriber_name', '-'), self.styles["CustomBodyText"]),
                Paragraph(inquiry.get('business_type', '-'), self.styles["CustomBodyText"]),
                Paragraph(inquiry.get('inquiry_date', '-'), self.styles["CustomBodyText"]),
                Paragraph(inquiry.get('bureau', '-'), self.styles["CustomBodyText"])
            ]
            for inquiry in data
        ]
        if len(inquiries) > 0:
            col_widths = [140, 140, 140, 105]
            rows = [
                [
                    "Creditor Name",
                    "Type of Business",
                    "Date of inquiry",
                    "Credit Bureau",
                ],
                *inquiries
            ]

            table = Table(rows, repeatRows=1, colWidths=col_widths)
            table.setStyle(TableStyle([
                ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor("#EDEDED")),
                ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
                # ('GRID', (0, 0), (-1, -1), 0.25, colors.grey),
                ('FONTNAME', (0, 1), (-1, -1), 'Helvetica'),
                ('FONTSIZE', (0, 0), (-1, -1), 9),
                ('WORDWRAP', (0, 0), (-1, -1), True),
                ('VALIGN', (0, 0), (-1, -1), 'TOP'),
                ('LEFTPADDING', (0, 0), (-1, -1), 6),
                ('RIGHTPADDING', (0, 0), (-1, -1), 6),
            ]))

            return table
        else:
            return Paragraph("None Reported", self.styles["Centered"])

    def __build_public_record_table(self, public_record: dict):
        rows = [
            ["", "TransUnion", "Equifax", "Experian"],
            ["Type"] + self.__extract(public_record["data"], "type"),
            ["Status"] + self.__extract(public_record["data"], "status"),
            ["Date Filed/Reported"] + self.__extract(public_record["data"], "date_reported"),
            ["Reference #"] + self.__extract(public_record["data"], "reference_number"),
            ["Closing Date"] + self.__extract(public_record["data"], "closing_date"),
            ["Asset Amount"] + self.__extract(public_record["data"], "asset_amount"),
            ["Court"] + self.__extract(public_record["data"], "court_name"),
            ["Liability"] + self.__extract(public_record["data"], "liability"),
            ["Exempt Amount"] + self.__extract(public_record["data"], "exempt_amount"),
        ]

        col_widths = [105, 140, 140, 140]  # total ≈ 520 points (adjust for your margins)

        table = Table(rows, repeatRows=1, colWidths=col_widths)
        table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor("#EDEDED")),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            # ('GRID', (0, 0), (-1, -1), 0.25, colors.grey),
            ('FONTNAME', (0, 1), (-1, -1), 'Helvetica'),
            ('FONTSIZE', (0, 0), (-1, -1), 9),
            ('WORDWRAP', (0, 0), (-1, -1), True),
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('LEFTPADDING', (0, 0), (-1, -1), 6),
            ('RIGHTPADDING', (0, 0), (-1, -1), 6),
        ]))

        return table

    def __build_creditor_table(self, data: Optional[list]):
        def format_address(address_data: dict):
            street = address_data.get('unparsedStreet', '').strip()
            city = address_data.get('city', '').strip()
            state = address_data.get('stateCode', '').strip()
            postal = address_data.get('postalCode', '').strip()

            parts = [part for part in [street, city, state, postal] if part]
            return ', '.join(parts)

        def format_phone_number(phone_str: str):
            if not phone_str or not isinstance(phone_str, str):
                return "-"

            digits = ''.join(filter(str.isdigit, phone_str))
            if len(digits) == 10:
                return f"({digits[:3]}) {digits[3:6]}-{digits[6:]}"
            return "-"

        if data:
            creditors = [
                [
                    Paragraph(creditor.get('name', '-'), self.styles["CustomBodyText"]),
                    Paragraph(format_address(creditor.get('CreditAddress', '-')), self.styles["CustomBodyText"]),
                    Paragraph(format_phone_number(creditor.get('telephone', '-')), self.styles["CustomBodyText"]),
                ]
                for creditor in data
            ]
            if len(creditors) > 0:
                col_widths = [175, 225, 125]
                rows = [
                    [
                        "Creditor Name",
                        "Address",
                        "Phone Number",
                    ],
                    *creditors
                ]

                table = Table(rows, repeatRows=1, colWidths=col_widths)
                table.setStyle(TableStyle([
                    ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor("#EDEDED")),
                    ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
                    # ('GRID', (0, 0), (-1, -1), 0.25, colors.grey),
                    ('FONTNAME', (0, 1), (-1, -1), 'Helvetica'),
                    ('FONTSIZE', (0, 0), (-1, -1), 9),
                    ('WORDWRAP', (0, 0), (-1, -1), True),
                    ('VALIGN', (0, 0), (-1, -1), 'TOP'),
                    ('LEFTPADDING', (0, 0), (-1, -1), 6),
                    ('RIGHTPADDING', (0, 0), (-1, -1), 6),
                ]))

                return table

        return Paragraph("None Reported", self.styles["Centered"])

    def _get_creditor_details(self) -> Optional[list[dict]]:
        if not self.directory:
            return None

        try:
            with open(f"{self.directory}/credit_report.json", "r") as file:
                raw_data = json.load(file)
        except Exception:
            return None

        bundle_component = (
            raw_data.get("BundleComponents", {})
                    .get("BundleComponent", [])
        )

        def extract_subscribers(component: dict) -> Optional[list[dict]]:
            report = component.get("TrueLinkCreditReportType", {})
            subscribers = report.get("Subscriber")

            if not subscribers:
                return None

            if not isinstance(subscribers, list):
                subscribers = [subscribers]

            return remove_at_sign_from_keys(subscribers)

        # Case 1: BundleComponent is a dict
        if isinstance(bundle_component, dict):
            return extract_subscribers(bundle_component)

        # Case 2: BundleComponent is a list → take last item
        if isinstance(bundle_component, list) and bundle_component:
            return extract_subscribers(bundle_component[-1])

        return None

    def build(self, report_date: str):
        story = []
        creditors = self._get_creditor_details()
        credit_data = self.credit_report
        
        # Add title
        story.append(Paragraph("Three Bureau Credit Report", self.styles["Title"]))
        story.append(Spacer(1, 6))

        # Add Reference and Date (aligned left)
        reference_id = f"CB{random.randint(10000000, 99999999)}"
        
        report_date = datetime.strptime(report_date, "%Y-%m-%d").strftime("%m/%d/%Y")
        story.append(Paragraph(f"Reference #: {reference_id}", self.styles["CustomBodyText"]))
        story.append(Paragraph(f"Report Date: {report_date}", self.styles["CustomBodyText"]))
        story.append(Spacer(1, 12))

        # Add credit score section
        story.append(self.__build_credit_score_table(credit_data.get("scores", [])))
        story.append(Spacer(1, 20))
        
        # Add Personal Info
        story.append(Paragraph("Personal Information", self.styles["Heading2"]))
        story.append(Spacer(1, 5))
        story.append(Paragraph("Below is your personal information as it appears in your credit file. "
                                  "This information includes your legal name, current and previous addresses, "
                                  "employment information and other details.", self.styles["InfoText"]))
        story.append(Spacer(1, 10))
        story.append(self.__build_personal_info_table(credit_data.get("personal_info", [])))
        story.append(Spacer(1, 20))
        
        # # Add Summary Info
        # story.append(Paragraph("Summary", self.styles["Heading2"]))
        # story.append(Spacer(1, 5))
        # story.append(Paragraph("Below is an overview of your present and past credit status including open and "
        #                           "closed accounts and balance information.", self.styles["InfoText"]))
        # story.append(Spacer(1, 10))
        # story.append(self.__build_summary_table(credit_data.get("summary", [])))
        # story.append(Spacer(1, 20))

        # Add each account section
        account_map = {}
        highest_sort_order = 0
        for bureau in ["TransUnion", "Experian", "Equifax"]:
            accounts = credit_data.get("accounts", [])
            for acc in accounts:
                sort_order = acc.get("sort_order", 0)
                highest_sort_order = sort_order if sort_order > highest_sort_order else highest_sort_order
                if sort_order not in account_map:
                    account_map[sort_order] = {
                        "sort_order": acc.get("sort_order", 0),
                        "account_name": acc.get("account_name", "-"),
                        "data": {}
                    }
                else:
                    account_map[sort_order]['account_name'] = acc.get("account_name", "-") \
                        if account_map[sort_order]['account_name'] in ['-', ''] \
                        else account_map[sort_order]['account_name']

                account_map[sort_order]["data"][bureau] = {**acc}

        story.append(Paragraph("Account History", self.styles["Heading2"]))
        story.append(Spacer(1, 5))
        story.append(Paragraph("Information on accounts you have opened in the past is displayed below.",
                                  self.styles["InfoText"]))
        story.append(Spacer(1, 10))
        if len(account_map) > 0:
            for account in account_map.values():
                story.append(Paragraph(account.get("account_name", "-"), self.styles["Heading4"]))
                story.append(Spacer(1, 5))
                story.append(self.__build_account_table(account))
                story.append(Spacer(1, 5))
                story.append(Paragraph("Payment History", self.styles["Heading5"]))
                story.append(Spacer(1, 5))
                story.append(self.__build_pay_history_table(account["data"].get("TransUnion", {}).get("pay_history", []), 'TransUnion'))
                story.append(Spacer(1, 5))
                story.append(self.__build_pay_history_table(account["data"].get("Equifax", {}).get("pay_history", []), 'Equifax'))
                story.append(Spacer(1, 5))
                story.append(self.__build_pay_history_table(account["data"].get("Experian", {}).get("pay_history", []), 'Experian'))
                story.append(Spacer(1, 20))

        else:
            story.append(Paragraph("None Reported", self.styles["Centered"]))
            story.append(Spacer(1, 20))

        # Add Inquiries Info
        story.append(Paragraph("Inquiries", self.styles["Heading2"]))
        story.append(Spacer(1, 5))
        story.append(Paragraph("Below are the names of people and/or organizations who have obtained a "
                                  "copy of your Credit Report. Inquiries such as these can remain on your "
                                  "credit le for up to two years.", self.styles["InfoText"]))
        story.append(Spacer(1, 10))
        story.append(self.__build_inquiry_table(credit_data.get("inquiries", [])))
        story.append(Spacer(1, 20))

        # Add Public Records
        public_record_map = {}
        highest_sort_order = 0
        for bureau in ["TransUnion", "Experian", "Equifax"]:
            records = credit_data.get("public_records", [])
            for record in records:
                sort_order = record.get("sort_order", 0)
                highest_sort_order = sort_order if sort_order > highest_sort_order else highest_sort_order
                if sort_order not in public_record_map:
                    public_record_map[sort_order] = {
                        "sort_order": record.get("sort_order", 0),
                        "data": {}
                    }

                public_record_map[sort_order]["data"][bureau] = {**record}
        story.append(Paragraph("Public Information", self.styles["Heading2"]))
        story.append(Spacer(1, 5))
        story.append(Paragraph("Below is an overview of your public records and can include details of "
                                  "bankruptcy lings, court records, tax liens and other monetary judgments. "
                                  "Public records typically remain on your Credit Report for 7 - 10 years.",
                               self.styles["InfoText"]))
        story.append(Spacer(1, 10))

        if len(public_record_map) > 0:
            for public_record in public_record_map.values():
                story.append(Spacer(1, 5))
                story.append(self.__build_public_record_table(public_record))
                story.append(Spacer(1, 5))

            story.append(Spacer(1, 20))
        else:
            story.append(Paragraph("None Reported", self.styles["Centered"]))
            story.append(Spacer(1, 20))

        # Add Creditor Contacts
        story.append(Paragraph("Creditor Contacts", self.styles["Heading2"]))
        story.append(Spacer(1, 5))
        story.append(Paragraph("Information about how to contact people and/or organizations that appear on "
                               "this credit report is listed below.", self.styles["InfoText"]))
        story.append(Spacer(1, 10))
        story.append(self.__build_creditor_table(creditors))
        story.append(Spacer(1, 20))

        doc = SimpleDocTemplate(
            f"{self.directory}/credit_report.pdf",
            pagesize=LETTER,
            topMargin=80,
            bottomMargin=50,
            leftMargin=30,
            rightMargin=30,
        )

        doc.build(
            story,
            canvasmaker=lambda *args, **kwargs: self.NumberedCanvas(
                *args,
                header_footer_func=self.header_footer,
                report_date=report_date,
                **kwargs
            )
        )
