from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from typing import Optional
import httpx
from datetime import date as dt_date, datetime, timezone, timedelta
IST = timezone(timedelta(hours=5, minutes=30))

app = FastAPI(title="WMS API")

# React frontend requests allow cheyadaniki CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Production lo frontend URL matrame allow cheyyandi
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mee existing Google Apps Script Web App URL
GOOGLE_SCRIPT_URL = "https://script.google.com/macros/s/AKfycbwNPf3fTfvTZmO8fxeOD5N7oDeRy2kqPrVAcAwP_t1-8KGNoDW3mVY9a3U0G_DIjY3Xyg/exec"


async def apps_script_get(sheet_name: str):
    """Google Apps Script nundi oka sheet rows fetch chestundi."""
    try:
        async with httpx.AsyncClient(follow_redirects=True) as client:
            response = await client.get(
                GOOGLE_SCRIPT_URL,
                params={"sheet": sheet_name, "action": "get"},
                timeout=20.0,
            )

        response.raise_for_status()
        result = response.json()

        if result.get("status") == "error":
            raise HTTPException(
                status_code=400,
                detail=f"Google Apps Script error ({sheet_name}): {result.get('message')}",
            )

        rows = result.get("data", [])
        if not isinstance(rows, list):
            raise HTTPException(
                status_code=502,
                detail=f"{sheet_name} sheet nundi valid list data raledu.",
            )
        return rows

    except httpx.RequestError as exc:
        raise HTTPException(status_code=502, detail=f"Google Sheets connection error: {exc}")
    except ValueError:
        raise HTTPException(status_code=502, detail="Google Apps Script valid JSON return cheyyaledu.")


async def apps_script_create(sheet_name: str, data: dict):
    """Google Apps Script dwara sheet lo new row add chestundi."""
    payload = {
        "sheet": sheet_name,
        "action": "create",
        "data": data,
    }

    try:
        async with httpx.AsyncClient(follow_redirects=True) as client:
            response = await client.post(
                GOOGLE_SCRIPT_URL,
                json=payload,
                timeout=20.0,
            )

        response.raise_for_status()
        result = response.json()

        if result.get("status") == "error":
            raise HTTPException(
                status_code=400,
                detail=f"Google Apps Script error ({sheet_name}): {result.get('message')}",
            )
        return result

    except httpx.RequestError as exc:
        raise HTTPException(status_code=502, detail=f"Google Sheets connection error: {exc}")
    except ValueError:
        raise HTTPException(status_code=502, detail="Google Apps Script valid JSON return cheyyaledu.")


# -------------------- WORKERS --------------------

class WorkerData(BaseModel):
    peru: str
    vayasu: Optional[int] = None
    number: Optional[str] = None
    roju_kooli: float
    advance: float


@app.post("/add-worker")
async def add_worker(worker: WorkerData):
    script_res = await apps_script_create(
        "manushulu",
        worker.model_dump(exclude_none=True),
    )
    return {
        "status": "success",
        "message": "Data Google Sheets lo save ayyindi!",
        "data": script_res,
    }


# -------------------- NEW WORK --------------------

class KotthapaniData(BaseModel):
    pani_peru: str
    pani_owner: str
    owner_number: Optional[str] = None
    advance: float = 0.0
    mottham_dabbulu: float
    thedi: str
    work_type: str  # "material" or "non-material"


@app.post("/kotthapani")
async def add_kotthapani(pani: KotthapaniData):
    script_res = await apps_script_create(
        "panulu",
        pani.model_dump(exclude_none=True),
    )
    return {
        "status": "success",
        "message": "Kottha pani Google Sheets (panulu) lo save ayyindi!",
        "data": script_res,
    }


# -------------------- GET WORKS --------------------

@app.get("/panulu")
async def get_panulu():
    rows = await apps_script_get("panulu")
    return {"status": "success", "data": rows}


@app.get("/panivallu")
async def get_panivallu():
    rows = await apps_script_get("manushulu")
    return {"status": "success", "data": rows}


# -------------------- KARCHULU --------------------

class KarchuluData(BaseModel):
    # karchulu Google Sheet tab lo unna exact column names
    pani_peru: str
    pani_owner: str = ""
    category: str
    amount: float = Field(gt=0)
    thedi: str


@app.get("/karchulu")
async def get_karchulu():
    """
    React page ki material works mariyu already saved expenses rendu pampistundi.
    """
    works_rows = await apps_script_get("panulu")
    expense_rows = await apps_script_get("karchulu")

    # Material works matrame Karchulu page lo chupistam.
    material_works = [
        row for row in works_rows
        if str(row.get("work_type", "")).strip().lower() == "material"
    ]

    return {
        "status": "success",
        "works": material_works,
        "expenses": expense_rows,
    }


@app.post("/karchulu")
async def add_karchulu(expense: KarchuluData):
    """
    React nundi vachina expense ni karchulu tab lo new row ga save chestundi.
    """
    expense_data = expense.model_dump()

    script_res = await apps_script_create("karchulu", expense_data)

    return {
        "status": "success",
        "message": "Kharchu Google Sheets (karchulu) lo save ayyindi!",
        "data": script_res,
        "expense": expense_data,
    }


# -------------------- HAJARU (ATTENDANCE) --------------------

class WorkerAttendanceData(BaseModel):
    worker_id: int | str
    name: str
    date: str
    status: str        # "full", "half", "absent"
    status_label: str  # "పూర్తి రోజు", "సగం రోజు", "అసలు చేయలేదు"


class WorkAttendanceData(BaseModel):
    work_id: int | str
    title: str
    date: str
    status: str        # "worked", "not_worked"
    status_label: str  # "పని జరిగింది", "జరగలేదు"


# main.py లో ఉన్న _normalize_date_str ఫంక్షన్‌ను దీనితో రీప్లేస్ చేయండి:
def _normalize_date_str(value) -> str:
    """Google Sheets nundi vachina UTC ('Z') date string ni IST (YYYY-MM-DD) ga marchutundi."""
    text = str(value or "").strip()
    if not text:
        return ""
    if "T" in text and (text.endswith("Z") or "+" in text[10:]):
        try:
            dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
            return dt.astimezone(IST).date().isoformat()
        except ValueError:
            pass
    if len(text) >= 10 and text[4] == "-" and text[7] == "-":
        return text[:10]
    return text


@app.get("/api/workers")
async def get_hajaru_workers():
    """
    manushulu sheet nundi workers mariyu panivallu_hajaru sheet nundi valla attendance history fetch chestundi.
    """
    worker_rows = await apps_script_get("manushulu")
    attendance_rows = await apps_script_get("panivallu_hajaru")
    today_str = dt_date.today().isoformat()

    # Prathi worker peru + date ki latest entry matrame unchutam
    latest_by_worker: dict[str, dict[str, dict]] = {}
    for row in attendance_rows:
        peru = str(row.get("peru", "")).strip()
        thedi = _normalize_date_str(row.get("thedi", ""))
        if not peru or not thedi:
            continue
        latest_by_worker.setdefault(peru, {})[thedi] = {
            "date": thedi,
            "status": str(row.get("status_label") or row.get("status") or "").strip(),
            "raw_status": str(row.get("status", "")).strip().lower(),
        }

    workers = []
    for idx, row in enumerate(worker_rows, start=1):
        name = str(row.get("peru", "")).strip()
        if not name:
            continue

        date_map = latest_by_worker.get(name, {})
        history = [
            {"date": item["date"], "status": item["status"]}
            for item in sorted(date_map.values(), key=lambda x: x["date"], reverse=True)
        ]

        today_entry = date_map.get(today_str)
        today_status = today_entry["raw_status"] if today_entry else ""

        workers.append(
            {
                "id": idx,
                "name": name,
                "todayStatus": today_status,
                "history": history,
            }
        )

    return {"status": "success", "workers": workers}


@app.post("/api/workers/attendance")
async def save_worker_attendance(att: WorkerAttendanceData):
    """
    React nundi vachina worker attendance ni panivallu_hajaru sheet lo save chestundi.
    """
    row_data = {
        "worker_id": att.worker_id,
        "peru": att.name,
        "thedi": att.date,
        "status": att.status,
        "status_label": att.status_label,
    }
    script_res = await apps_script_create("panivallu_hajaru", row_data)
    return {
        "status": "success",
        "message": "Worker hajaru Google Sheets (panivallu_hajaru) lo save ayyindi!",
        "data": script_res,
    }


@app.get("/api/works")
async def get_hajaru_works():
    """
    panulu sheet nundi works mariyu panulu_hajaru sheet nundi worked/absent dates fetch chestundi.
    """
    work_rows = await apps_script_get("panulu")
    attendance_rows = await apps_script_get("panulu_hajaru")
    today_str = dt_date.today().isoformat()

    # Prathi pani_peru + date ki latest status matrame unchutam
    latest_by_work: dict[str, dict[str, str]] = {}
    for row in attendance_rows:
        pani_peru = str(row.get("pani_peru", "")).strip()
        thedi = _normalize_date_str(row.get("thedi", ""))
        status = str(row.get("status", "")).strip().lower()
        if not pani_peru or not thedi:
            continue
        latest_by_work.setdefault(pani_peru, {})[thedi] = status

    works = []
    for idx, row in enumerate(work_rows, start=101):
        title = str(row.get("pani_peru", "")).strip()
        if not title:
            continue

        date_map = latest_by_work.get(title, {})
        worked_dates = sorted([d for d, st in date_map.items() if st == "worked"])
        absent_dates = sorted([d for d, st in date_map.items() if st == "not_worked"])
        today_status = date_map.get(today_str, "")

        works.append(
            {
                "id": idx,
                "title": title,
                "todayStatus": today_status,
                "workedDates": worked_dates,
                "absentDates": absent_dates,
            }
        )

    return {"status": "success", "works": works}


@app.post("/api/works/attendance")
async def save_work_attendance(att: WorkAttendanceData):
    """
    React nundi vachina work attendance ni panulu_hajaru sheet lo save chestundi.
    """
    row_data = {
        "work_id": att.work_id,
        "pani_peru": att.title,
        "thedi": att.date,
        "status": att.status,
        "status_label": att.status_label,
    }
    script_res = await apps_script_create("panulu_hajaru", row_data)
    return {
        "status": "success",
        "message": "Pani hajaru Google Sheets (panulu_hajaru) lo save ayyindi!",
        "data": script_res,
    }
# -------------------- KOOLILU (WAGES & PAYMENTS) --------------------

class KooliPaymentData(BaseModel):
    name: str
    date: str
    isthunna_money: float = Field(gt=0)
    total: float


@app.get("/api/koolilu")
async def get_koolilu():
    """
    manushulu (roju_kooli, advance), panivallu_hajaru (attendance),
    mariyu koolilu (already paid amounts) ni kalipi React ki pampistundi.
    """
    worker_rows = await apps_script_get("manushulu")
    attendance_rows = await apps_script_get("panivallu_hajaru")
    koolilu_rows = await apps_script_get("koolilu")

    # 1. Prathi worker + date ki latest attendance matrame teesukuntam
    latest_att: dict[str, dict[str, str]] = {}
    for row in attendance_rows:
        peru = str(row.get("peru", "")).strip()
        thedi = _normalize_date_str(row.get("thedi", ""))
        status = str(row.get("status", "")).strip().lower()
        if not peru or not thedi:
            continue
        latest_att.setdefault(peru, {})[thedi] = status

    # 2. koolilu tab nundi prathi worker ki ippativaraku ichina payments
    payments_by_worker: dict[str, list[dict]] = {}
    for row in koolilu_rows:
        name = str(row.get("name", "")).strip()
        if not name:
            continue
        amount = float(row.get("isthunna_money") or 0)
        p_date = _normalize_date_str(row.get("date", ""))
        payments_by_worker.setdefault(name, []).append(
            {
                "date": p_date,
                "amount": amount,
                "note": "కూలీ చెల్లింపు",
            }
        )

    workers = []
    for idx, row in enumerate(worker_rows, start=1):
        name = str(row.get("peru", "")).strip()
        if not name:
            continue

        daily_wage = float(row.get("roju_kooli") or 0)
        advance = float(row.get("advance") or 0)
        number = str(row.get("number") or "").strip()

        date_map = latest_att.get(name, {})
        full_days = sum(1 for st in date_map.values() if st == "full")
        half_days = sum(1 for st in date_map.values() if st == "half")
        absent_days = sum(1 for st in date_map.values() if st == "absent")

        history = sorted(
            payments_by_worker.get(name, []),
            key=lambda x: x["date"],
            reverse=True,
        )
        paid_via_koolilu = sum(item["amount"] for item in history)

        workers.append(
            {
                "id": idx,
                "name": name,
                "role": f"📞 {number}" if number else "పనివాడు",
                "dailyWage": daily_wage,
                "fullDays": full_days,
                "halfDays": half_days,
                "absentDays": absent_days,
                "advance": advance,
                "paidAmount": advance + paid_via_koolilu,
                "paymentHistory": history,
            }
        )

    return {"status": "success", "workers": workers}


@app.post("/api/koolilu/pay")
async def pay_kooli(payment: KooliPaymentData):
    """
    Chellinchina kooli dabbulanu Google Sheets (koolilu tab) lo save chestundi.
    """
    row_data = payment.model_dump()
    script_res = await apps_script_create("koolilu", row_data)
    return {
        "status": "success",
        "message": "Kooli payment Google Sheets (koolilu) lo save ayyindi!",
        "data": script_res,
    }
# -------------------- DABBULU NAMODHU (RECEIVED MONEY) --------------------

class DabbuluNamodhuData(BaseModel):
    pani_peru: str
    date: str
    money: float = Field(gt=0)


@app.get("/api/dabbulunamodhu")
async def get_dabbulunamodhu():
    """
    dabbulunamodhu sheet nundi vacchina dabbulu rows fetch chestundi.
    """
    rows = await apps_script_get("dabbulunamodhu")
    cleaned = [
        {
            "pani_peru": str(r.get("pani_peru", "")).strip(),
            "date": _normalize_date_str(r.get("date", "")),
            "money": float(r.get("money") or 0),
        }
        for r in rows
        if str(r.get("pani_peru", "")).strip()
    ]
    return {"status": "success", "data": cleaned}


@app.post("/api/dabbulunamodhu")
async def add_dabbulunamodhu(entry: DabbuluNamodhuData):
    """
    React nundi vachina pani_peru, date, money ni Google Sheets (dabbulunamodhu) lo save chestundi.
    """
    row_data = entry.model_dump()
    script_res = await apps_script_create("dabbulunamodhu", row_data)
    return {
        "status": "success",
        "message": "Dabbulu Google Sheets (dabbulunamodhu) lo save ayyindi!",
        "data": script_res,
    }