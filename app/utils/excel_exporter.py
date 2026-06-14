from typing import Any, Dict, List, Optional
from datetime import datetime
from io import BytesIO
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter


class ExcelExporter:
    def __init__(self):
        self.wb = Workbook()
        self.header_font = Font(name="微软雅黑", size=12, bold=True, color="FFFFFF")
        self.header_fill = PatternFill(start_color="4472C4", end_color="4472C4", fill_type="solid")
        self.header_alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        self.cell_font = Font(name="微软雅黑", size=11)
        self.cell_alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
        self.thin_border = Border(
            left=Side(style="thin"),
            right=Side(style="thin"),
            top=Side(style="thin"),
            bottom=Side(style="thin"),
        )

    def create_sheet(
        self,
        sheet_name: str,
        headers: List[str],
        data: List[List[Any]],
        column_widths: Optional[List[int]] = None,
    ) -> None:
        ws = self.wb.active if len(self.wb.sheetnames) == 1 else self.wb.create_sheet(sheet_name)
        if len(self.wb.sheetnames) == 1:
            ws.title = sheet_name

        for col_idx, header in enumerate(headers, 1):
            cell = ws.cell(row=1, column=col_idx, value=header)
            cell.font = self.header_font
            cell.fill = self.header_fill
            cell.alignment = self.header_alignment
            cell.border = self.thin_border

        for row_idx, row_data in enumerate(data, 2):
            for col_idx, value in enumerate(row_data, 1):
                cell = ws.cell(row=row_idx, column=col_idx, value=value)
                cell.font = self.cell_font
                cell.alignment = self.cell_alignment
                cell.border = self.thin_border

        if column_widths:
            for col_idx, width in enumerate(column_widths, 1):
                ws.column_dimensions[get_column_letter(col_idx)].width = width
        else:
            for col_idx in range(1, len(headers) + 1):
                ws.column_dimensions[get_column_letter(col_idx)].width = 18

        ws.row_dimensions[1].height = 30
        ws.freeze_panes = "A2"

    def export(self) -> BytesIO:
        output = BytesIO()
        self.wb.save(output)
        output.seek(0)
        return output

    def get_filename(self, base_name: str) -> str:
        timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
        return f"{base_name}_{timestamp}.xlsx"
