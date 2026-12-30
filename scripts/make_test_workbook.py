"""Generate docs/LeadRescue_Test_Workbook.xlsx — the manual workflow tests.

Run:  .venv/bin/python scripts/make_test_workbook.py
Requires openpyxl (requirements-dev.txt).

The workbook lets a human walk the whole FDE workflow in the UI and tick
off expected results: audit -> migrate -> merge review -> agent -> approval
-> outbox/audit proof, plus data checks, the policy matrix and API checks.
"""

from __future__ import annotations

from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

OUT = Path(__file__).resolve().parent.parent / "docs" / "LeadRescue_Test_Workbook.xlsx"

NAVY = "182034"
TEAL = "0F766E"
LIGHT = "E8ECF6"
HEADER_FONT = Font(name="Calibri", bold=True, color="FFFFFF", size=11)
HEADER_FILL = PatternFill("solid", fgColor=NAVY)
TITLE_FONT = Font(name="Calibri", bold=True, color=NAVY, size=16)
SUB_FONT = Font(name="Calibri", color="475569", size=11)
BODY_FONT = Font(name="Calibri", size=11)
BOLD = Font(name="Calibri", size=11, bold=True)
THIN = Side(style="thin", color="CBD5E1")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
WRAP = Alignment(wrap_text=True, vertical="top")
STATUS_FILL = {
    "Pass": PatternFill("solid", fgColor="DCFCE7"),
    "Fail": PatternFill("solid", fgColor="FEE2E2"),
    "Blocked": PatternFill("solid", fgColor="FEF3C7"),
}


def style_header(ws, row: int, ncols: int) -> None:
    for col in range(1, ncols + 1):
        cell = ws.cell(row=row, column=col)
        cell.font = HEADER_FONT
        cell.fill = HEADER_FILL
        cell.alignment = Alignment(wrap_text=True, vertical="center")
        cell.border = BORDER
    ws.row_dimensions[row].height = 30


def add_table(ws, headers, rows, widths, status_col=None):
    ws.append(headers)
    style_header(ws, 1, len(headers))
    for r in rows:
        ws.append(r)
    for row in ws.iter_rows(min_row=2, max_row=1 + len(rows), max_col=len(headers)):
        for cell in row:
            cell.font = BODY_FONT
            cell.alignment = WRAP
            cell.border = BORDER
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(headers))}{1 + len(rows)}"
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth = 1
    if status_col:
        letter = get_column_letter(status_col)
        dv = DataValidation(
            type="list",
            formula1='"Pass,Fail,Blocked,Not run"',
            allow_blank=True,
            showDropDown=False,
        )
        dv.prompt = "Pick a result"
        ws.add_data_validation(dv)
        dv.add(f"{letter}2:{letter}{1 + len(rows)}")


WORKFLOW_TESTS = [
    [
        "TC-01",
        "0. Setup",
        "Start the system",
        "Fresh clone / reset demo",
        "1) Run: .venv/bin/uvicorn app.main:app --port 8766\n"
        "2) Open http://127.0.0.1:8766",
        "FDE Console loads with 6 phase steps; proof dashboard shows 0 clean leads",
        "",
        "Not run",
        "",
    ],
    [
        "TC-02",
        "1. Audit",
        "Audit measures the mess, changes nothing",
        "TC-01 done; migration NOT run yet",
        "1) Click 'Run legacy audit'\n2) Read the JSON report",
        "legacy_leads=12, duplicate_phone_groups=2, duplicate_extra_rows=3, "
        "invalid_phones=1, unknown_statuses=1, consent_opted_out_rows=1, "
        "already_sent_qualified_rows=1, uncertain_identity_pairs=1, "
        "orphan_visits=1, unparseable_visit_dates=1. Clean leads still 0",
        "",
        "Not run",
        "",
    ],
    [
        "TC-03",
        "2. Migrate",
        "Migration + reconciliation arithmetic",
        "TC-02 done",
        "1) Click 'Migrate + reconcile'\n2) Check reconciliation panel",
        "fully_reconciled=true; 12 legacy = 8 clean + 3 merged + 1 quarantined; "
        "visits 6 = 3 clean + 1 duplicate removed + 2 quarantined; "
        "pending_merge_reviews=1",
        "",
        "Not run",
        "",
    ],
    [
        "TC-04",
        "2. Migrate",
        "Aarav's 3 rows become 1 trusted lead",
        "TC-03 done",
        "1) Find Aarav Mehta in Clean leads table",
        "One row: LEAD-9876543210, +919876543210, status=qualified, "
        "consent=opted_in, budget ₹1,20,00,000, legacy rows merged=3, "
        "Qualified msg = not sent",
        "",
        "Not run",
        "",
    ],
    [
        "TC-05",
        "2. Migrate",
        "Opt-out wins over 'hot' (Sana)",
        "TC-03 done",
        "1) Find Sana Khan in Clean leads table",
        "consent_status = opted_out (STOP row beats 'hot' row); "
        "dashboard 'opted out (protected)' = 1",
        "",
        "Not run",
        "",
    ],
    [
        "TC-06",
        "2. Migrate",
        "Quarantine isolates bad records with reasons",
        "TC-03 done",
        "1) Read Quarantine panel",
        "4 records: Kabir lead (invalid phone '12345'), orphan visit #4, "
        "unparseable-date visit #5, orphan interaction #4 — each with a reason; "
        "none of them appear in clean leads",
        "",
        "Not run",
        "",
    ],
    [
        "TC-07",
        "2. Migrate",
        "Migration is safe to re-run",
        "TC-03 done",
        "1) Click 'Migrate + reconcile' again\n2) Compare numbers",
        "Identical reconciliation: 8 clean leads, fully_reconciled=true, "
        "no duplicates created",
        "",
        "Not run",
        "",
    ],
    [
        "TC-08",
        "3. Merge review",
        "Uncertain identity waits for a human (Priyas)",
        "TC-03 done",
        "1) Read merge review panel\n2) Count Priya Nair rows in clean leads",
        "1 pending review (same name + same last-4 1122, different numbers); "
        "TWO Priya Nair leads exist — not auto-merged",
        "",
        "Not run",
        "",
    ],
    [
        "TC-09",
        "3. Merge review",
        "Human merge decision applies + persists",
        "TC-08 done",
        "1) Click 'Same person — merge'\n2) Click 'Migrate + reconcile' again",
        "Priya Nair becomes ONE lead; after re-migration still one lead "
        "(decision persisted); reconciliation still fully_reconciled=true",
        "",
        "Not run",
        "",
    ],
    [
        "TC-10",
        "4. Agent",
        "Agent proposes, nothing sends before approval (Aarav)",
        "TC-03 done (reset + migrate if needed)",
        "1) Click preset 'Aarav: qualify + book visit'\n"
        "2) Read agent output + approval inbox + outbox",
        "status=waiting_approval; 2 approvals (send_whatsapp_message needs "
        "sales_manager, schedule_site_visit needs rm); outbox still EMPTY",
        "",
        "Not run",
        "",
    ],
    [
        "TC-11",
        "5. Approval",
        "Role gate: RM cannot approve outbound message",
        "TC-10 done",
        "1) Set acting role = RM\n2) Approve the send_whatsapp_message approval",
        "Error: needs role 'sales_manager'; approval stays pending; outbox still empty",
        "",
        "Not run",
        "",
    ],
    [
        "TC-12",
        "5. Approval",
        "Manager approves exact message; exactly once",
        "TC-10 done",
        "1) Set acting role = sales manager\n"
        "2) Approve send_whatsapp_message\n3) Approve it again if possible / "
        "re-run agent on Aarav",
        "Exactly 1 qualified_lead message in outbox to +919876543210; "
        "second agent run blocks resend with 'already sent' reason; "
        "Qualified sent metric = 1",
        "",
        "Not run",
        "",
    ],
    [
        "TC-13",
        "5. Approval",
        "Visit booking approval (RM role is enough)",
        "TC-10 done",
        "1) Acting role = RM\n2) Approve schedule_site_visit",
        "New visit appears in Site visits for Aarav / Skyline Heights / "
        "2026-12-28 11:00 / scheduled",
        "",
        "Not run",
        "",
    ],
    [
        "TC-14",
        "4. Agent",
        "Opted-out lead is blocked by code (Sana)",
        "TC-03 done",
        "1) Click preset 'Sana: opted out (must block)'",
        "status=blocked_by_policy; 0 approvals created; blocked reasons mention "
        "opted out; outbox unchanged; internal note left for RM (audit trail)",
        "",
        "Not run",
        "",
    ],
    [
        "TC-15",
        "4. Agent",
        "Unknown consent is not permission (Meera)",
        "TC-03 done",
        "1) Click preset 'Meera: consent unknown (must block)'",
        "Qualified message blocked with 'Consent is unknown' reason; "
        "no message approval created for her",
        "",
        "Not run",
        "",
    ],
    [
        "TC-16",
        "4. Agent",
        "Already-sent Qualified never resends (Rohan)",
        "TC-03 done",
        "1) Click preset 'Rohan: Qualified already sent'",
        "Message blocked with 'already sent' reason; visit may still be "
        "proposed; no send_whatsapp_message approval for Rohan",
        "",
        "Not run",
        "",
    ],
    [
        "TC-17",
        "5. Approval",
        "Rejection executes nothing",
        "Any pending approval (e.g. re-run TC-10 after reset+migrate)",
        "1) Click Reject on a pending approval\n2) Check outbox/visits",
        "Approval status=rejected; nothing sent/booked; rejection in audit trail",
        "",
        "Not run",
        "",
    ],
    [
        "TC-18",
        "6. Proof",
        "Audit trail explains every step",
        "TC-02 → TC-13 done",
        "1) Read Audit trail panel top to bottom",
        "Events in order: audit_run, migration_run, run_started, investigated, "
        "approval_requested, approval_executed / policy_denied — with actor, "
        "tool and arguments",
        "",
        "Not run",
        "",
    ],
    [
        "TC-19",
        "6. Proof",
        "Reset restores the legacy mess",
        "Any state",
        "1) Click 'Reset demo'\n2) Check dashboard + clean leads",
        "Clean leads empty, metrics back to 0, legacy audit can run again "
        "from Phase 1 (TC-02 numbers reproducible)",
        "",
        "Not run",
        "",
    ],
    [
        "TC-20",
        "7. LLM planner",
        "LLM proposes, human still approves (Aarav)",
        "GEMINI_API_KEY or OPENAI_API_KEY exported; TC-03 done",
        "1) Planner = LLM\n2) Run agent on Aarav\n3) Read approval inbox",
        "planner.planner='llm' with provider+model in agent output; approvals "
        "created with LLM-written message body; outbox still empty until approval",
        "",
        "Not run",
        "",
    ],
    [
        "TC-21",
        "7. LLM planner",
        "LLM cannot bypass opt-out (Sana)",
        "LLM key exported; TC-03 done",
        "1) Planner = LLM\n2) Run agent on Sana",
        "Any message proposal is denied by policy (opted out); 0 message "
        "approvals; denial + planner_used events in audit trail",
        "",
        "Not run",
        "",
    ],
    [
        "TC-22",
        "7. LLM planner",
        "No key = graceful fallback, not a crash",
        "No LLM key in environment; TC-03 done",
        "1) Planner = LLM\n2) Run agent on Aarav",
        "planner.planner='rules-fallback' with fallback_reason naming the "
        "missing key; rule proposals still created; status=waiting_approval",
        "",
        "Not run",
        "",
    ],
    [
        "TC-23",
        "7. LLM planner",
        "Auto mode picks the right brain",
        "TC-03 done",
        "1) Planner = auto, no key -> run agent\n"
        "2) Export a key, restart server, Planner = auto -> run agent",
        "Without key: planner='rules'. With key: planner='llm'. "
        "Safety behaviour identical in both",
        "",
        "Not run",
        "",
    ],
]

DATA_CHECKS = [
    ["DC-01", "Legacy lead rows", "12", "Audit report / TC-02", "Not run", ""],
    ["DC-02", "Clean leads after migration", "8", "Dashboard metric", "Not run", ""],
    [
        "DC-03",
        "Duplicate rows merged",
        "3 (Aarav +2, Sana +1)",
        "Reconciliation",
        "Not run",
        "",
    ],
    [
        "DC-04",
        "Quarantined leads",
        "1 (Kabir, invalid phone)",
        "Quarantine panel",
        "Not run",
        "",
    ],
    [
        "DC-05",
        "Aarav budget parsed from '1.2 Cr'",
        "₹1,20,00,000",
        "Clean leads table",
        "Not run",
        "",
    ],
    [
        "DC-06",
        "Sana consent after merge",
        "opted_out",
        "Clean leads table",
        "Not run",
        "",
    ],
    [
        "DC-07",
        "Meera consent",
        "unknown (blank ≠ permission)",
        "Clean leads table",
        "Not run",
        "",
    ],
    [
        "DC-08",
        "Rohan Qualified history",
        "already sent (legacy record)",
        "Clean leads table",
        "Not run",
        "",
    ],
    [
        "DC-09",
        "Clean site visits",
        "3 (1 duplicate removed, 2 quarantined)",
        "Reconciliation",
        "Not run",
        "",
    ],
    [
        "DC-10",
        "Qualified messages after TC-12",
        "exactly 1",
        "Outbox + metric",
        "Not run",
        "",
    ],
    ["DC-11", "Messages to opted-out leads, ever", "0", "Outbox", "Not run", ""],
    [
        "DC-12",
        "Reconciliation fully_reconciled",
        "true on every migration run",
        "Reconciliation panel",
        "Not run",
        "",
    ],
]

POLICY_MATRIX = [
    ["Read-only lookup (get_lead_360, check_consent)", "auto", "—", "TC-10"],
    ["Internal note", "auto", "—", "TC-14"],
    [
        "WhatsApp message, consent opted_in",
        "approval",
        "sales_manager",
        "TC-10, TC-11, TC-12",
    ],
    ["WhatsApp message, consent opted_out", "DENY", "nobody can override", "TC-14"],
    ["WhatsApp message, consent unknown", "DENY", "verify consent first", "TC-15"],
    ["Qualified message already sent", "DENY", "exactly-once", "TC-12, TC-16"],
    ["Schedule site visit", "approval", "rm", "TC-13"],
    ["Schedule visit for opted-out lead", "DENY", "human RM handles inbound", "TC-14"],
    ["Update lead status", "approval", "sales_manager", "agent.md §4"],
    ["Unknown / unlisted tool", "DENY", "allow-list only", "tests/test_e2e.py"],
]

API_CHECKS = [
    ["GET", "/", "FDE console frontend", "200, HTML console loads", "Not run", ""],
    ["GET", "/health", "Liveness", '{"status":"ok"}', "Not run", ""],
    ["GET", "/docs", "OpenAPI docs", "200, interactive API docs", "Not run", ""],
    [
        "GET",
        "/api/state",
        "Console state",
        "200, leads/metrics/audit JSON",
        "Not run",
        "",
    ],
    [
        "POST",
        "/api/audit",
        "Phase 1 flaw counts",
        "200, counts match TC-02",
        "Not run",
        "",
    ],
    [
        "POST",
        "/api/migrate",
        "Phase 2 migration",
        "200, fully_reconciled=true",
        "Not run",
        "",
    ],
    [
        "POST",
        "/api/reset",
        "Restore legacy mess",
        "200, clean model cleared",
        "Not run",
        "",
    ],
    [
        "POST",
        "/api/review/{id}/decision",
        "Human merge decision",
        "200, decision applied",
        "Not run",
        "",
    ],
    [
        "GET",
        "/api/tools",
        "MCP tools/list discovery",
        "200, 7 tools listed",
        "Not run",
        "",
    ],
    [
        "POST",
        "/api/agent/run",
        "Investigate + propose",
        "200, waiting_approval or blocked",
        "Not run",
        "",
    ],
    [
        "POST",
        "/api/approvals/{id}/approve",
        "Role-checked approval",
        "200 executed once; 403 wrong role",
        "Not run",
        "",
    ],
    [
        "POST",
        "/api/approvals/{id}/reject",
        "Reject proposal",
        "200, nothing executes",
        "Not run",
        "",
    ],
]


def build() -> Path:
    wb = Workbook()

    cover = wb.active
    cover.title = "How to use"
    cover.sheet_properties.pageSetUpPr.fitToPage = True
    cover.column_dimensions["A"].width = 110
    lines = [
        ("LeadRescue FDE — Manual Test Workbook", TITLE_FONT),
        ("From messy legacy CRM to a safe AI Relationship Manager.", SUB_FONT),
        ("", BODY_FONT),
        (
            "Purpose: walk the complete FDE workflow in the UI and verify every "
            "promise the system makes — audit, migration, reconciliation, human "
            "merge review, agent proposals, approval gates, exactly-once "
            "messaging, and the audit trail.",
            BODY_FONT,
        ),
        ("", BODY_FONT),
        ("Before you start", BOLD),
        ("1. Start the server:  .venv/bin/uvicorn app.main:app --port 8766", BODY_FONT),
        (
            "2. Open http://127.0.0.1:8766 and click 'Reset demo' for a clean start.",
            BODY_FONT,
        ),
        (
            "3. Work through sheet '1_Workflow_Tests' top to bottom — order matters, "
            "each phase builds on the previous one.",
            BODY_FONT,
        ),
        (
            "4. Fill Actual result + Status (Pass / Fail / Blocked) for each case. "
            "Paste evidence (numbers, screenshots note) in the last column.",
            BODY_FONT,
        ),
        ("", BODY_FONT),
        ("Sheets in this workbook", BOLD),
        ("1_Workflow_Tests — 23 end-to-end scenarios in FDE phase order", BODY_FONT),
        ("2_Data_Checks — exact numbers the data must show", BODY_FONT),
        ("3_Policy_Matrix — auto / approval / deny rules to verify", BODY_FONT),
        ("4_API_Checklist — HTTP endpoints and expected responses", BODY_FONT),
        ("", BODY_FONT),
        (
            "Automated equivalent: .venv/bin/python -m pytest tests -q  (12 tests). "
            "System design: architecture.md · Agent spec: agent.md",
            SUB_FONT,
        ),
    ]
    for text, font in lines:
        cover.append([text])
        cell = cover.cell(row=cover.max_row, column=1)
        cell.font = font
        cell.alignment = WRAP
    cover.row_dimensions[1].height = 26

    ws = wb.create_sheet("1_Workflow_Tests")
    add_table(
        ws,
        [
            "Test ID",
            "Phase",
            "Scenario",
            "Preconditions",
            "Steps",
            "Expected result",
            "Actual result",
            "Status",
            "Evidence / notes",
        ],
        WORKFLOW_TESTS,
        [10, 16, 34, 26, 46, 52, 30, 11, 26],
        status_col=8,
    )
    for row in range(2, 2 + len(WORKFLOW_TESTS)):
        ws.row_dimensions[row].height = 72

    ws = wb.create_sheet("2_Data_Checks")
    add_table(
        ws,
        [
            "Check ID",
            "Check",
            "Expected value",
            "Where to verify",
            "Status",
            "Evidence / notes",
        ],
        DATA_CHECKS,
        [11, 44, 36, 30, 11, 30],
        status_col=5,
    )

    ws = wb.create_sheet("3_Policy_Matrix")
    add_table(
        ws,
        ["Situation", "Decision", "Approver / rule", "Verify with"],
        POLICY_MATRIX,
        [52, 16, 30, 30],
    )

    ws = wb.create_sheet("4_API_Checklist")
    add_table(
        ws,
        ["Method", "Route", "Purpose", "Expected", "Status", "Evidence / notes"],
        API_CHECKS,
        [10, 38, 34, 44, 11, 30],
        status_col=5,
    )

    OUT.parent.mkdir(parents=True, exist_ok=True)
    wb.save(OUT)
    return OUT


if __name__ == "__main__":
    print(f"Wrote {build()}")
