"""InvoiceGuard AI: Streamlit invoice extraction, verification and review app."""
from datetime import date
from decimal import Decimal
import json
import os
from pathlib import Path
import re

import streamlit as st
from PIL import Image
from pydantic import ValidationError
from dotenv import load_dotenv

from database import db
from models.invoice_schema import InvoiceExtraction
from services.gemini_extractor import DEFAULT_MODEL, MAX_UPLOAD_BYTES, SUPPORTED_MIME_TYPES, extract_invoice
from services.verification import verify_invoice

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")
APP_VERSION = "1.0.0"
STATUS_COLORS = {
    "READY FOR APPROVAL": ("#ecfdf3", "#15803d"),
    "NEEDS HUMAN REVIEW": ("#fffbeb", "#d97706"),
    "DUPLICATE / BLOCKED": ("#fef2f2", "#dc2626"),
    "APPROVED": ("#ecfdf3", "#15803d"),
    "REJECTED": ("#fef2f2", "#dc2626"),
    "UPLOADED": ("#edf2ff", "#315ee8"),
}


def _api_key():
    key = os.getenv("GEMINI_API_KEY", "").strip()
    if key:
        return key
    try:
        return str(st.secrets.get("GEMINI_API_KEY", "")).strip()
    except Exception:
        return ""


def _db_path():
    return os.getenv("INVOICEGUARD_DB_PATH") or None


def _model_name():
    model=os.getenv("GEMINI_MODEL","").strip()
    if model:return model
    try:return str(st.secrets.get("GEMINI_MODEL",DEFAULT_MODEL))
    except Exception:return DEFAULT_MODEL


def _init():
    db.initialize_database(_db_path())


def _badge(status):
    bg, fg = STATUS_COLORS.get(status, ("#edf0f4", "#596579"))
    st.markdown(f'<span style="background:{bg};color:{fg};padding:5px 10px;border-radius:20px;font-size:12px;font-weight:700">{status}</span>', unsafe_allow_html=True)


def _style():
    st.markdown("""<style>
    html,body,[data-testid="stAppViewContainer"]{font-family:Inter,"Segoe UI",Arial,sans-serif;font-size:17px!important;color:#172033}
    [data-testid="stMarkdownContainer"] p{font-size:1rem;line-height:1.5}
    [data-testid="stCaptionContainer"]{font-size:14px!important;line-height:1.45}
    [data-testid="stWidgetLabel"] p{font-size:15px!important;line-height:1.4}
    [data-testid="stTextInput"] input,[data-testid="stTextArea"] textarea,[data-testid="stSelectbox"] div[data-baseweb="select"]{font-size:16px!important}
    [data-testid="stButton"] button{font-size:16px!important}
    *,*::before,*::after{box-sizing:border-box}
    .stApp{background:#F5F7FB;color:#172033}
    [data-testid="stMainBlockContainer"],.block-container{width:100%!important;max-width:none!important;padding:1.75rem clamp(1.25rem,2vw,2.5rem) 3rem!important}
    [data-testid="stSidebar"]{background:#172E50!important;width:280px!important;min-width:280px!important;max-width:280px!important;flex:0 0 280px!important}
    [data-testid="stSidebar"]>div:first-child{background:#172E50;width:100%!important;min-width:100%!important}
    [data-testid="stSidebar"] [data-testid="stRadio"] label{min-width:0;padding:.65rem .75rem!important;margin:.18rem 0;border-radius:9px;background:rgba(255,255,255,.045);transition:background .15s ease;word-break:normal;overflow-wrap:normal}
    [data-testid="stSidebar"] [data-testid="stRadio"] label:hover{background:rgba(255,255,255,.13)}
    [data-testid="stSidebar"] [data-testid="stRadio"] label:has(input:checked){background:#2563EB;color:#fff;font-weight:700}
    [data-testid="stSidebar"] [data-testid="stRadio"] label p{color:#e8eef8;font-size:1rem!important;white-space:normal;word-break:normal;overflow-wrap:normal}
    [data-testid="stSidebar"] [data-testid="stRadio"] label:has(input:checked) p{color:#fff}
    [data-testid="stSidebarCollapsedControl"]{display:flex!important;visibility:visible!important;opacity:1!important;background:#172E50!important;border-radius:0 8px 8px 0!important}
    [data-testid="stHorizontalBlock"]{width:100%;max-width:100%;min-width:0}
    [data-testid="stColumn"]{min-width:0!important}
    @media(max-width:800px){[data-testid="stMainBlockContainer"],.block-container{padding:1rem!important}[data-testid="stSidebar"]{width:280px!important;min-width:280px!important;max-width:280px!important;flex-basis:280px!important}}
    h1,h2,h3{font-family:Inter,"Segoe UI",Arial,sans-serif;letter-spacing:-.025em;color:#172033}
    h1{font-size:2.15rem!important}h2{font-size:1.5rem!important}h3{font-size:1.2rem!important}
    .ig-brand{font:800 20px Inter,"Segoe UI",Arial,sans-serif;color:white;padding:10px 0 20px}.ig-brand span{color:#91aaff}
    .ig-tagline{color:#c4d0e2;font-size:14px;line-height:1.5;margin-top:-18px;margin-bottom:24px;white-space:normal}
    [data-testid="stMetric"]{background:#fff;border:1px solid #e2e8f0;padding:20px;border-radius:12px;box-shadow:0 3px 12px rgba(23,32,51,.05);min-height:128px;min-width:0;width:100%}
    [data-testid="stMetricLabel"]{font-size:1rem}
    [data-testid="stMetricValue"]{font-size:2rem}
    div.stButton>button{border-radius:7px;font-weight:600;min-height:2.75rem}
    div.stButton>button[kind="primary"]{background:#2563EB;border-color:#2563EB}
    div[data-testid="stDataFrame"]{background:#fff;border:1px solid #e2e8f0;border-radius:10px}
    .small-muted{font-size:14px;color:#64748B}
    .notice-card{background:#fff;border:1px solid #e2e8f0;border-radius:12px;padding:18px 20px;margin:7px 0 14px}
    .status-dot{display:inline-block;width:9px;height:9px;border-radius:50%;background:#22a06b;margin-right:7px}
    </style>""", unsafe_allow_html=True)


def _money(value, currency="USD"):
    if value in (None, ""):
        return "—"
    try:
        return f"{currency or 'USD'} {Decimal(str(value)):,.2f}"
    except Exception:
        return str(value)


def _json_rows(rows):
    return [{k: (str(v) if isinstance(v, Decimal) else v) for k, v in row.items()} for row in rows]


def _latest_result(invoice):
    return invoice["verification_results"][0] if invoice.get("verification_results") else None


def _get_model(invoice):
    data = {
        "vendor": {"name": invoice.get("vendor_name"), "address": invoice.get("vendor_address"),
                   "email": invoice.get("vendor_email"), "tax_id": invoice.get("vendor_tax_id")},
        "invoice_number": invoice.get("invoice_number"), "invoice_date": invoice.get("invoice_date"),
        "due_date": invoice.get("due_date"), "purchase_order": invoice.get("purchase_order"),
        "currency": invoice.get("currency"),
        "line_items": [{key: line.get(key) for key in ("description","quantity","unit_price","tax_percentage","line_total")} for line in invoice.get("line_items", [])],
        "financial": {key: invoice.get(key) for key in ("subtotal","tax_amount","discount","grand_total")},
        "payment_terms": invoice.get("payment_terms"), "bank_details": invoice.get("bank_details"),
        "missing_fields": invoice.get("missing_fields", []), "uncertain_fields": invoice.get("uncertain_fields", []),
        "extraction_confidence": invoice.get("extraction_confidence"),
        "field_confidence": invoice.get("field_confidence", {}),
    }
    return InvoiceExtraction.model_validate(data)


def _page_header(title, subtitle):
    st.caption("INVOICEGUARD AI  /  " + title.upper())
    st.title(title)
    st.caption(subtitle)


def _dashboard():
    _page_header("Dashboard", "Monitor invoice processing, verification and approval activity.")
    stats=db.get_dashboard_statistics(_db_path())
    c1,c2,c3,c4,c5=st.columns(5)
    c1.metric("▣ Invoices processed",stats["total"])
    c2.metric("✓ Ready for approval",stats["ready"])
    c3.metric("! Needs human review",stats["review"])
    c4.metric("⛔ Duplicates blocked",stats["duplicates"])
    value_text=" · ".join(f"{currency} {amount:,.2f}" for currency,amount in stats["value_by_currency"].items()) or "0.00"
    c5.metric("$ Total invoice value",value_text)
    left,right=st.columns([1.65,1])
    with left:
        st.subheader("Recent invoices")
        filter_col1,filter_col2=st.columns([2,1])
        quick_search=filter_col1.text_input("Dashboard search",placeholder="Vendor or invoice number",label_visibility="collapsed")
        quick_status=filter_col2.selectbox("Dashboard status",["All","READY FOR APPROVAL","NEEDS HUMAN REVIEW","DUPLICATE / BLOCKED"],label_visibility="collapsed")
        stats["recent"]=db.get_invoices(quick_search,None if quick_status=="All" else quick_status,limit=8,path=_db_path())
        if stats["recent"]:
            _invoice_table(stats["recent"],key_prefix="dashboard",compact=True)
        else:
            with st.container(border=True):
                st.markdown("### Your invoice workspace is ready")
                st.write("Upload a supplier invoice to extract its details and run independent checks.")
                if not _api_key(): st.info("Configure GEMINI_API_KEY before uploading an invoice for extraction.")
                st.button("Go to Upload Invoice",type="primary",on_click=_navigate,args=("Upload Invoice",))
    with right:
        st.subheader("Verification overview")
        counts={x["status"]:x["count"] for x in stats["by_status"]}
        for status in ("READY FOR APPROVAL","NEEDS HUMAN REVIEW","DUPLICATE / BLOCKED","APPROVED","REJECTED"):
            count=counts.get(status,0);st.write(f"**{status.title()}** · {count}");st.progress(count/max(1,stats["total"]))
        st.subheader("Quick actions")
        st.button("Upload invoice",width="stretch",on_click=_navigate,args=("Upload Invoice",))
        st.button("Open review queue",width="stretch",on_click=_navigate,args=("Review Queue",))
    st.markdown('<div class="notice-card"><b>Every invoice gets an independent check.</b><br><span class="small-muted">Required fields · Decimal arithmetic · Date ordering · Duplicate identity · Human decision record</span></div>',unsafe_allow_html=True)


def _preview(data,mime,height=640,key_prefix="invoice-preview"):
    if mime.startswith("image/"):
        st.image(data,caption="Invoice preview",width="stretch")
    elif mime=="application/pdf":
        try:
            import pymupdf
            with pymupdf.open(stream=data,filetype="pdf") as pdf:
                page_count=len(pdf)
                if page_count>1:
                    page_number=st.selectbox("Invoice page",range(1,page_count+1),key=f"{key_prefix}-page")
                else:
                    page_number=1
                page=pdf.load_page(page_number-1)
                max_dimension=max(page.rect.width,page.rect.height)
                scale=min(3.0,3000/max_dimension)
                pixmap=page.get_pixmap(matrix=pymupdf.Matrix(scale,scale),alpha=False)
                rendered=Image.frombytes("RGB",(pixmap.width,pixmap.height),pixmap.samples)
                st.image(rendered,caption=f"Page {page_number} of {page_count}",width="stretch")
        except ImportError:
            st.pdf(data,height=height,alt="Original invoice PDF")
        except Exception as exc:
            st.warning(f"Could not render a sharp PDF preview ({exc}). The embedded viewer is shown instead.")
            st.pdf(data,height=height,alt="Original invoice PDF")


def _upload_page():
    _page_header("Upload invoice", "Upload a supplier invoice to extract its information and run independent checks.")
    key=_api_key()
    if key:
        st.success(f"Gemini is configured · {_model_name()}")
    else:
        st.warning("Gemini API key is not configured. Upload processing is disabled until GEMINI_API_KEY is set.")
    with st.container(border=True):
        st.subheader("Select an invoice")
        st.caption("Drag a file here or browse your device · PDF, JPG, JPEG or PNG · up to 12 MB")
        uploaded=st.file_uploader("Choose an invoice",type=["pdf","jpg","jpeg","png"],help="Supported formats: PDF, JPG, JPEG and PNG. Maximum size: 12 MB.",label_visibility="collapsed")
    if not uploaded:
        return
    file_bytes=uploaded.getvalue()
    mime=uploaded.type or ""
    if len(file_bytes)>MAX_UPLOAD_BYTES:
        st.error("This document exceeds the 12 MB file limit.")
        return
    if mime not in SUPPORTED_MIME_TYPES:
        st.error("Unsupported document type. Upload a PDF, JPG, JPEG or PNG.")
        return
    expected_mime={".pdf":"application/pdf",".jpg":"image/jpeg",".jpeg":"image/jpeg",".png":"image/png"}.get(Path(uploaded.name).suffix.lower())
    if expected_mime!=mime:
        st.error("The selected filename extension does not match its detected file type.")
        return
    preview,details=st.columns([1.35,1],gap="large")
    with preview:
        st.subheader("Invoice preview")
        _preview(file_bytes,mime,height=720,key_prefix="upload-invoice-preview")
    with details:
        st.subheader("Document details")
        st.write(f"**File:** {uploaded.name}")
        st.write(f"**Type:** {mime}")
        st.write(f"**Size:** {len(file_bytes)/1024/1024:.2f} MB")
        st.download_button("Download original document",file_bytes,file_name=uploaded.name,mime=mime,width="stretch")
        if st.button("Process invoice",type="primary",disabled=not key,width="stretch"):
            try:
                with st.spinner("Gemini is reading the invoice and validating its structure..."):
                    extracted,mode=extract_invoice(file_bytes,mime,key,uploaded.name,_model_name())
                    invoice_id,result=db.insert_invoice(extracted,uploaded.name,mime,mode,_db_path(),file_bytes)
                st.session_state.pending_page="Invoice details"
                st.session_state.selected_invoice_id=invoice_id
                st.rerun()
            except Exception as exc:
                st.error(str(exc))

def _invoice_table(rows, key_prefix="invoice", compact=False):
    if not rows:
        st.info("No invoices match this view yet.")
        return
    pending_delete=st.session_state.get("confirm_delete_invoice_id")
    if pending_delete:
        pending=db.get_invoice_by_id(pending_delete,_db_path())
        if pending:
            label=f"{pending.get('vendor_name') or 'Unknown vendor'} · {pending.get('invoice_number') or pending.get('source_filename')}"
            st.warning(f"Delete **{label}** permanently? Its uploaded document, extracted fields and review records will be removed.")
            confirm_col,cancel_col,_=st.columns([1,1,5])
            confirm_col.button("Delete invoice",key=f"confirm-delete-{pending_delete}",type="primary",on_click=_confirm_delete_invoice,args=(pending_delete,))
            cancel_col.button("Cancel",key=f"cancel-delete-{pending_delete}",on_click=_cancel_delete_invoice)
        else:
            st.session_state.pop("confirm_delete_invoice_id",None)
    if compact:
        headers=["Vendor","Invoice","Date","Amount","Status","Processed","Actions"]
        weights=[2.0,1.15,1.0,1.15,1.55,1.55,1.1]
    else:
        headers=["Vendor","Invoice number","Invoice date","Due date","Total amount","Status","Processed","Actions"]
        weights=[2.0,1.2,1.0,1.0,1.15,1.55,1.55,1.1]
    header_cols=st.columns(weights,gap="small")
    for column,label in zip(header_cols,headers):
        column.caption(f"**{label}**")
    for row in rows:
        with st.container(border=True):
            columns=st.columns(weights,gap="small",vertical_alignment="center")
            values=[row.get("vendor_name") or "Unknown vendor",row.get("invoice_number") or "—",row.get("invoice_date") or "—"]
            if not compact:
                values.append(row.get("due_date") or "—")
            values.extend([_money(row.get("grand_total"),row.get("currency"))])
            values.append(row.get("status") or "—")
            processed=(row.get("processed_at") or "—").replace("T"," ")[:16]
            values.append(processed)
            for column,value in zip(columns[:-1],values):
                if value in STATUS_COLORS:
                    bg,fg=STATUS_COLORS[value]
                    column.markdown(f'<span style="background:{bg};color:{fg};padding:5px 9px;border-radius:999px;font-size:12px;font-weight:700">{value}</span>',unsafe_allow_html=True)
                else:
                    column.write(value)
            with columns[-1]:
                st.button("Open",key=f"{key_prefix}-open-{row['id']}",on_click=_open_invoice,args=(row["id"],),width="stretch")
                st.button("Delete",key=f"{key_prefix}-delete-{row['id']}",on_click=_request_delete_invoice,args=(row["id"],),width="stretch")

def _all_invoices():
    _page_header("All invoices", "Search, filter and inspect invoice records.")
    a,b,c=st.columns([2,1,1]);search=a.text_input("Search vendor or invoice number",label_visibility="collapsed",placeholder="Search vendor or invoice number…")
    statuses=["All statuses","READY FOR APPROVAL","NEEDS HUMAN REVIEW","DUPLICATE / BLOCKED","APPROVED","REJECTED"]
    status=b.selectbox("Status",statuses,label_visibility="collapsed")
    sort=c.selectbox("Sort",["created_at","invoice_date","grand_total"],format_func=lambda x:{"created_at":"Newest","invoice_date":"Invoice date","grand_total":"Amount"}[x],label_visibility="collapsed")
    rows=db.get_invoices(search,None if status=="All statuses" else status,sort,path=_db_path())
    _invoice_table(rows)


def _review_queue():
    _page_header("Review queue", "Invoices that need a person to check the details or resolve a duplicate.")
    rows=db.get_review_queue(_db_path())
    if not rows:
        st.success("The review queue is clear.");return
    for row in rows:
        with st.container(border=True):
            details,action=st.columns([5,1],vertical_alignment="top")
            details.markdown(f"### {row.get('vendor_name') or 'Unknown vendor'} · {row.get('invoice_number') or 'Invoice number missing'}")
            amount,confidence,status=details.columns([1,1,2])
            amount.write(_money(row.get("grand_total"),row.get("currency")))
            confidence.write(f"Reliability {row.get('extraction_confidence') if row.get('extraction_confidence') is not None else 'unavailable'}")
            status.markdown(f"**{row.get('status')}**")
            details.caption(f"Processed {row.get('processed_at') or 'date unavailable'}")
            for message in row.get("errors",[])+row.get("warnings",[]):details.caption("• "+message)
            if row.get("status")=="DUPLICATE / BLOCKED":
                duplicate_id=row.get("duplicate_of")
                details.error(f"Duplicate of invoice #{duplicate_id}" if duplicate_id else "Duplicate identity matched; original invoice reference is unavailable.")
            action.button("Review invoice",key=f"review-{row['id']}",on_click=_open_invoice,args=(row["id"],),width="stretch")


def _verification_history():
    _page_header("Verification history", "A time-ordered record of automated checks and review outcomes.")
    rows=db.get_verification_history(_db_path())
    if not rows:st.info("No verification runs recorded yet.");return
    for row in rows:
        with st.expander(f"{row.get('created_at')} · {row.get('vendor_name') or 'Unknown vendor'} · {row.get('invoice_number') or 'No invoice number'} · {row['status']}"):
            for check in row.get("checks",[]):
                st.write(("PASS" if check["passed"] else "REVIEW") + f" | **{check['name']}** - {check['detail']}")
            for warning in row.get("warnings",[]):st.warning(warning)
            for error in row.get("errors",[]):st.error(error)
            st.caption(f"Invoice ID {row['invoice_id']} · duplicate of {row.get('duplicate_of') or '—'}")


def _details():
    invoice_id=st.session_state.get("selected_invoice_id")
    if not invoice_id:
        st.info("Choose an invoice from All Invoices or the Review Queue.")
        st.button("Back to all invoices",on_click=_navigate,args=("All Invoices",))
        return
    invoice=db.get_invoice_by_id(invoice_id,_db_path())
    if not invoice:st.error("Invoice record not found.");return
    _page_header(f"Invoice {invoice.get('invoice_number') or '#' + str(invoice_id)}",f"{invoice.get('vendor_name') or 'Unknown vendor'} · {invoice.get('extraction_mode')}")
    col_status,col_conf=st.columns([1,3]);col_status.markdown(f"**{invoice['status']}**");col_conf.caption(f"Application-estimated extraction reliability: {invoice.get('extraction_confidence') if invoice.get('extraction_confidence') is not None else 'unavailable'} · This is a heuristic, not a Gemini confidence value.")
    document=invoice.get("document_data")
    mime=invoice.get("mime_type","application/pdf")
    full_preview=st.toggle("Show original invoice at full width",value=False,key=f"full-preview-v3-{invoice_id}")
    if full_preview and document:
        _preview(document,mime,height=820,key_prefix=f"invoice-{invoice_id}")
    preview,edit=st.columns([1,1.35],gap="large")
    with preview:
        st.subheader("Original invoice")
        if document and not full_preview:_preview(document,mime,height=680,key_prefix=f"invoice-{invoice_id}")
        elif document:st.caption("Full-width document preview is displayed above.")
        else:st.info("No original document was stored for this record.")
        if document:
            st.download_button("Download original invoice",document,file_name=invoice.get("source_filename") or "invoice",mime=mime,key=f"download-original-{invoice_id}",width="stretch")
        st.caption(f"{invoice.get('source_filename')} · {invoice.get('extraction_mode')}")
        if invoice.get("duplicate_of"):
            original=db.get_invoice_by_id(invoice["duplicate_of"],_db_path())
            st.error(f"Duplicate blocked · matches existing invoice #{invoice['duplicate_of']}")
            if original:
                st.write(f"Original: **{original.get('vendor_name')} · {original.get('invoice_number')} · {_money(original.get('grand_total'),original.get('currency'))}**")
                st.button("Open original invoice",key=f"original-{invoice_id}",on_click=_open_invoice,args=(original["id"],))
    with edit:
        st.subheader("Extracted details · edit and save")
        model=_get_model(invoice)
        if st.button("Recalculate saved line totals",key=f"recalc-{invoice_id}"):
            try:
                subtotal_calc=Decimal("0.00")
                for line in model.line_items:
                    if line.quantity is not None and line.unit_price is not None:
                        line.line_total=(line.quantity*line.unit_price).quantize(Decimal("0.01"))
                        subtotal_calc+=line.line_total
                tax_calc=model.financial.tax_amount or Decimal("0.00")
                discount_calc=model.financial.discount or Decimal("0.00")
                model.financial.subtotal=subtotal_calc
                model.financial.grand_total=(subtotal_calc+tax_calc-discount_calc).quantize(Decimal("0.01"))
                result=db.update_invoice(invoice_id,model,_db_path())
                st.info(f"Totals recalculated from saved line items · {result['status']}");st.rerun()
            except Exception as exc:st.error(f"Could not recalculate totals: {exc}")
        with st.form(f"edit-invoice-{invoice_id}"):
            st.markdown("#### Vendor information")
            vendor_name=st.text_input("Vendor name",model.vendor.name or "")
            vc1,vc2=st.columns(2);vendor_address=vc1.text_input("Vendor address",model.vendor.address or "");vendor_email=vc2.text_input("Vendor email",model.vendor.email or "")
            vendor_tax=st.text_input("Tax ID",model.vendor.tax_id or "")
            st.markdown("#### Invoice information")
            ic1,ic2=st.columns(2);number=ic1.text_input("Invoice number",model.invoice_number or "");inv_date=ic2.text_input("Invoice date (YYYY-MM-DD)",str(model.invoice_date or ""))
            ic1,ic2=st.columns(2);due_date=ic1.text_input("Due date (YYYY-MM-DD)",str(model.due_date or ""));po=ic2.text_input("Purchase order",model.purchase_order or "")
            currency=st.text_input("Currency",model.currency or "USD")
            st.markdown("#### Financial information")
            financial=model.financial
            fc=st.columns(2)
            subtotal=fc[0].text_input("Subtotal",str(financial.subtotal) if financial.subtotal is not None else "");tax=fc[1].text_input("Tax",str(financial.tax_amount) if financial.tax_amount is not None else "")
            fc=st.columns(2)
            discount=fc[0].text_input("Discount",str(financial.discount) if financial.discount is not None else "");grand=fc[1].text_input("Grand total",str(financial.grand_total) if financial.grand_total is not None else "")
            st.markdown("#### Line items")
            line_data=[{"description":x.description,"quantity":str(x.quantity) if x.quantity is not None else "","unit_price":str(x.unit_price) if x.unit_price is not None else "","tax_percentage":str(x.tax_percentage) if x.tax_percentage is not None else "","line_total":str(x.line_total) if x.line_total is not None else ""} for x in model.line_items]
            if not line_data:line_data=[{"description":"","quantity":"","unit_price":"","tax_percentage":"","line_total":""}]
            edited_lines=st.data_editor(line_data,num_rows="dynamic",width="stretch",key=f"line-editor-{invoice_id}")
            st.markdown("#### Additional information")
            payment=st.text_input("Payment terms",model.payment_terms or "")
            missing_fields=st.text_input("Missing fields (comma separated)",", ".join(model.missing_fields))
            uncertain_fields=st.text_input("Uncertain fields (comma separated)",", ".join(model.uncertain_fields))
            if st.form_submit_button("Save corrections and verify",type="primary"):
                try:
                    cleaned_lines=[]
                    # Streamlit returns the same editor content as a list of row
                    # dictionaries when the input is a list, and as a DataFrame
                    # in some versions/configurations.
                    edited_rows = (
                        edited_lines.to_dict(orient="records")
                        if hasattr(edited_lines, "to_dict")
                        else edited_lines
                    )
                    for line in edited_rows:
                        if not any(str(v or "").strip() for v in line.values()):continue
                        cleaned_lines.append({
                            key: (value if not isinstance(value, str) or value.strip() else None)
                            for key, value in line.items()
                        })
                    updated=InvoiceExtraction.model_validate({"vendor":{"name":vendor_name or None,"address":vendor_address or None,"email":vendor_email or None,"tax_id":vendor_tax or None},"invoice_number":number or None,"invoice_date":inv_date or None,"due_date":due_date or None,"purchase_order":po or None,"currency":currency or None,"line_items":cleaned_lines,"financial":{"subtotal":subtotal or None,"tax_amount":tax or None,"discount":discount or None,"grand_total":grand or None},"payment_terms":payment or None,"bank_details":model.bank_details,"missing_fields":[x.strip() for x in missing_fields.split(",") if x.strip()],"uncertain_fields":[x.strip() for x in uncertain_fields.split(",") if x.strip()],"extraction_confidence":model.extraction_confidence,"field_confidence":model.field_confidence})
                    result=db.update_invoice(invoice_id,updated,_db_path())
                    st.success(f"Saved and verified · {result['status']}");st.rerun()
                except (ValidationError,ValueError,TypeError) as exc:st.error(f"Corrections were not saved: {exc}")
    st.divider()
    result=_latest_result(invoice)
    if result:
        st.subheader("Verification results")
        for check in result.get("checks",[]):
            st.write(("PASS" if check["passed"] else "REVIEW") + f" | **{check['name']}** - {check['detail']}")
        for error in result.get("errors",[]):st.error(error)
        for warning in result.get("warnings",[]):st.warning(warning)
    decisions=invoice.get("review_decisions",[])
    if decisions:
        st.subheader("Human decision history")
        st.dataframe([{"Decision":x.get("decision"),"Reason":x.get("reason") or "—","Reviewer":x.get("reviewer"),"Recorded":x.get("created_at")} for x in decisions],width="stretch",hide_index=True)
    a,b,c=st.columns(3)
    if a.button("Run verification again"):
        try:
            model=_get_model(invoice);result=verify_invoice(model.model_dump(mode="json"),conn=None)
            # Persist and recheck identity against the invoice record using the edit transaction.
            db.update_invoice(invoice_id,model,_db_path());st.success("Verification saved.");st.rerun()
        except Exception as exc:st.error(str(exc))
    if b.button("Approve invoice",type="primary",disabled=invoice["status"]!="READY FOR APPROVAL"):
        try:
            db.save_review_decision(invoice_id,"APPROVED",path=_db_path())
            st.session_state.workflow_notice="Invoice approved. The decision was added to verification history."
            st.rerun()
        except Exception as exc:st.error(str(exc))
    already_in_queue = invoice["status"] in ("NEEDS HUMAN REVIEW", "DUPLICATE / BLOCKED")
    review_label = "Open review queue" if already_in_queue else "Send for human review"
    c.button(
        review_label,
        on_click=_open_review_queue,
        args=(invoice_id, already_in_queue),
    )
    reason=st.text_input("Rejection reason (required)",placeholder="Explain why this invoice is rejected",key=f"reject-reason-{invoice_id}")
    if not reason.strip():st.caption("Enter a reason to enable rejection.")
    if st.button("Reject invoice",disabled=not reason.strip()):
        try:
            db.save_review_decision(invoice_id,"REJECTED",reason,path=_db_path())
            st.session_state.workflow_notice="Invoice rejected. The reason was added to verification history."
            st.rerun()
        except Exception as exc:st.error(f"Could not reject invoice: {exc}")


def _settings():
    _page_header("Settings", "Application configuration and runtime status.")
    key=bool(_api_key());model=_model_name()
    conn=None
    try:
        db.initialize_database(_db_path());conn=db.get_connection(_db_path());db_status="Connected · SQLite";conn.close()
    except Exception as exc:db_status=f"Unavailable · {exc}"
    c1,c2,c3=st.columns(3);c1.metric("Gemini configuration","Configured" if key else "Not configured");c2.metric("Gemini model",model);c3.metric("Database",db_status)
    st.write(f"**Application version:** {APP_VERSION}")
    st.write(f"**Mode:** {'Gemini extraction enabled' if key else 'Demo scenarios only; uploaded documents are not represented as AI-extracted'}")
    st.write(f"**Verification settings:** confidence threshold {os.getenv('EXTRACTION_CONFIDENCE_THRESHOLD','0.75')} · rounding tolerance {os.getenv('INVOICE_ROUNDING_TOLERANCE','0.02')}")
    st.info("Set GEMINI_API_KEY in your environment or Streamlit secrets. The secret value is never displayed.")
    st.markdown("SQLite stores records and uploaded document bytes in a local file. Streamlit Community Cloud storage is ephemeral; records may be lost on restart or redeploy. Use persistent managed storage before relying on this for operational records.")


def _navigation_changed():
    """Apply a user's sidebar selection before the next app rerun syncs state."""
    st.session_state.page=st.session_state.nav_radio


def _navigate(page):
    """Change the page and its sidebar radio value from a widget callback."""
    st.session_state.page=page
    st.session_state.nav_radio=page


def _open_invoice(invoice_id):
    st.session_state.selected_invoice_id=invoice_id
    _navigate("Invoice details")


def _request_delete_invoice(invoice_id):
    st.session_state.confirm_delete_invoice_id=invoice_id


def _cancel_delete_invoice():
    st.session_state.pop("confirm_delete_invoice_id",None)


def _confirm_delete_invoice(invoice_id):
    try:
        invoice=db.get_invoice_by_id(invoice_id,_db_path())
        if not invoice:
            st.session_state.workflow_notice="This invoice was already deleted."
        else:
            label=f"{invoice.get('vendor_name') or 'Unknown vendor'} · {invoice.get('invoice_number') or invoice.get('source_filename')}"
            db.delete_invoice(invoice_id,_db_path())
            st.session_state.workflow_notice=f"Deleted {label}. You can upload it again."
        if st.session_state.get("selected_invoice_id")==invoice_id:
            st.session_state.pop("selected_invoice_id",None)
            st.session_state.page="All Invoices"
            st.session_state.nav_radio="All Invoices"
    except Exception as exc:
        st.session_state.workflow_notice=f"Could not delete invoice: {exc}"
    finally:
        st.session_state.pop("confirm_delete_invoice_id",None)


def _open_review_queue(invoice_id, already_in_queue):
    """Send the invoice for review, then navigate to the queue with feedback."""
    try:
        if not already_in_queue:
            db.send_for_review(invoice_id, path=_db_path())
        st.session_state.review_queue_notice = (
            "This invoice is already in the review queue."
            if already_in_queue else "Invoice sent to the review queue."
        )
        st.session_state.page = "Review Queue"
        st.session_state.nav_radio = "Review Queue"
    except Exception as exc:
        st.session_state.review_queue_error = f"Could not send invoice for review: {exc}"


def main():
    st.set_page_config(page_title="InvoiceGuard AI",page_icon="🛡️",layout="wide",initial_sidebar_state="expanded")
    _style();_init()
    if "page" not in st.session_state:st.session_state.page="Dashboard"
    pending_page=st.session_state.pop("pending_page",None)
    if pending_page:
        st.session_state.page=pending_page
        st.session_state.nav_radio=pending_page
    with st.sidebar:
        st.markdown('<div class="ig-brand">INVOICEGUARD <span>AI</span></div><div class="ig-tagline">Intelligent Invoice Extraction &amp; Verification</div>',unsafe_allow_html=True)
        pages=["Dashboard","Upload Invoice","All Invoices","Review Queue","Verification History","Settings"]
        if st.session_state.get("selected_invoice_id"):
            pages.append("Invoice details")
        nav_labels={"Dashboard":"▦  Dashboard","Upload Invoice":"↑  Upload invoice","All Invoices":"▤  All invoices","Review Queue":"◷  Review queue","Verification History":"✓  Verification history","Settings":"⚙  Settings","Invoice details":"▣  Invoice details"}
        if st.session_state.get("nav_radio") not in pages:
            st.session_state.nav_radio=st.session_state.page if st.session_state.page in pages else "Dashboard"
        page=st.radio("Navigation",pages,key="nav_radio",format_func=lambda value:nav_labels[value],label_visibility="collapsed",on_change=_navigation_changed)
        st.divider()
        st.caption("Local invoice workspace")
        st.caption("Gemini configured" if _api_key() else "Gemini key needed")
        st.caption(f"InvoiceGuard AI · v{APP_VERSION}")
    notice=st.session_state.pop("review_queue_notice",None)
    if notice:st.success(notice)
    review_error=st.session_state.pop("review_queue_error",None)
    if review_error:st.error(review_error)
    workflow_notice=st.session_state.pop("workflow_notice",None)
    if workflow_notice:st.success(workflow_notice)
    if page=="Dashboard":_dashboard()
    elif page=="Upload Invoice":_upload_page()
    elif page=="All Invoices":_all_invoices()
    elif page=="Review Queue":_review_queue()
    elif page=="Verification History":_verification_history()
    elif page=="Settings":_settings()
    elif page=="Invoice details":_details()


if __name__=="__main__":
    main()
