"""Kiểm thử trực tiếp REG-DP trong ZIP phát hành, không chỉ mẫu nguồn."""
from __future__ import annotations

import io
import shutil
import subprocess
from datetime import datetime
from pathlib import Path
from zipfile import ZipFile

import pytest
from openpyxl import load_workbook

ZIP = Path(__file__).resolve().parents[1] / "toolkits/dlcn/phat-hanh/bo-cong-cu-bao-ve-du-lieu-ca-nhan.zip"

REG_DP = "REG-DP_So_bao_ve_DLCN.xlsx"
SHEET = "Yêu cầu chủ thể"
SOFFICE = shutil.which("soffice") or shutil.which("libreoffice")


def _load():
    with ZipFile(ZIP) as bundle:
        return load_workbook(io.BytesIO(bundle.read(REG_DP)))


def test_bao_ve_cong_thuc_va_phan_loai_trong_goi():
    sheet = _load()[SHEET]
    valid = {str(rule.sqref): rule for rule in sheet.data_validations.dataValidation}
    assert "Khiếu nại" in valid["E4:E203"].formula1
    assert valid["X4:X203"].formula2 == "1"
    assert "W4:W203" in valid
    assert sheet["U9"].value == 10   # Khoản 3: nhánh 15 ngày chỉ cho chỉnh sửa.
    for row in (4, 103, 203):
        assert "$W$4:$W$203" in sheet[f"H{row}"].value
        assert "Rà soát thủ công" in sheet[f"J{row}"].value
        assert f"VLOOKUP(E{row},$S$4:$V$11,4,FALSE)" in sheet[f"R{row}"].value
        assert f"X{row}<>1" in sheet[f"R{row}"].value
        assert f"TRIM(Y{row})" in sheet[f"R{row}"].value
        assert f'J{row}+K{row},J{row}' in sheet[f"L{row}"].value


@pytest.mark.skipif(not SOFFICE, reason="Cần LibreOffice để tính lại tệp Excel có công thức")
@pytest.mark.parametrize("extra_day_off", [False, True])
def test_tinh_lai_han_va_gia_han(tmp_path, extra_day_off):
    book = _load()
    sheet = book[SHEET]
    friday = datetime(2026, 12, 11)
    base = datetime(2026, 12, 21)
    cases = {
        4: ("Xem dữ liệu", "Không", 11, 1, "F-01"),
        5: ("Xem dữ liệu", "Không", 10, 1, "F-02"),
        6: ("Xem dữ liệu", "Không", 10, 1, " "),
        7: ("Xem dữ liệu", "Không", 10, 2, "F-03"),
        8: ("Khiếu nại", "Không", None, None, None),
        9: ("Cung cấp dữ liệu", "Có", None, None, None),
        10: ("Chỉnh sửa", "Có", None, None, None),
        11: ("Chỉnh sửa", None, None, None, None),
        12: ("Xem dữ liệu", "Không", 1.5, 1, "F-04"),
        13: ("*", "Không", None, None, None),
        14: ("Xóa", "Có", 20, 1, "F-05"),
        15: ("Xem dữ liệu", "Không", "10", 1, "F-06"),
        16: ("Xem dữ liệu", "Không", 0, None, None),
        203: ("Xem dữ liệu", "Không", 10, 1, "F-07"),
    }
    if extra_day_off:
        sheet["W4"] = datetime(2026, 12, 14)
    for row, (kind, processor, days, attempt, evidence) in cases.items():
        for col, value in zip("BEFKXY", (friday, kind, processor, days, attempt, evidence), strict=True):
            if value is not None:
                sheet[f"{col}{row}"] = value
    xlsx = tmp_path / "fixture.xlsx"
    book.save(xlsx)
    output = tmp_path / "recalculated"
    output.mkdir()
    p = subprocess.run(
        [
            SOFFICE, f"-env:UserInstallation={(tmp_path / 'profile').as_uri()}",
            "--headless", "--convert-to", "xlsx", "--outdir", str(output), str(xlsx),
        ],
        capture_output=True, text=True, timeout=60, check=False,
    )
    assert p.returncode == 0 and (output / xlsx.name).is_file(), p.stdout + p.stderr
    calc = load_workbook(output / xlsx.name, data_only=True)[SHEET]

    assert calc["H4"].value == datetime(2026, 12, 16 if extra_day_off else 15)
    assert calc["R16"].value in ((None, "") if extra_day_off else ("Lịch: chỉ trừ T7/CN",))
    assert calc["J4"].value == calc["L4"].value == base
    assert calc["L16"].value == base
    assert calc["R4"].value == "Gia hạn sai số ngày"
    assert calc["L5"].value == calc["L203"].value == datetime(2026, 12, 31)
    assert calc["R5"].value == "Đủ dữ liệu gia hạn"
    assert calc["R6"].value == "Thiếu căn cứ gia hạn"
    assert calc["R7"].value == "Chỉ được gia hạn 1 lần"
    assert calc["L6"].value == calc["L7"].value == calc["L12"].value == calc["L15"].value == base
    for row in (8, 13):
        assert calc[f"H{row}"].value in (None, "")
        assert calc[f"J{row}"].value == calc[f"R{row}"].value == "Rà soát thủ công"
        assert calc[f"L{row}"].value in (None, "")
    assert calc["J9"].value == base
    assert calc["J10"].value == datetime(2026, 12, 26)
    assert calc["J11"].value in (None, "")
    assert calc["R11"].value == "Xác nhận bên xử lý"
    assert calc["L14"].value == datetime(2027, 1, 30)
    assert all(cell.data_type != "e" for row in calc.iter_rows() for cell in row)
