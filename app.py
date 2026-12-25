import streamlit as st
import google.generativeai as genai
import json
import pandas as pd
import io
import os
from dotenv import load_dotenv
from openpyxl import Workbook
from openpyxl.styles import Font, Alignment, Border, Side, PatternFill

load_dotenv()

def get_gemini_api_key():
    try:
        api_key = st.secrets.get("GEMINI_API_KEY")
    except Exception:
        api_key = None

    return (api_key or os.getenv("GEMINI_API_KEY") or "").strip()


GEMINI_API_KEY = get_gemini_api_key()

EXTRACTION_PROMPT = """You are an expert invoice data extractor. Analyze this commercial invoice image carefully and extract ALL line items.

CRITICAL RULES:
1. Each row in the invoice table is a SEPARATE line item — even if multiple rows share the same HS Code, they must be extracted individually as separate items.
2. The invoice has these columns: QTY, Part Number, Description, Order#, CSO (Country), Sell Price ($/100), Extension
3. For "Sell Price ($/100)" — this is the price per unit multiplied by 100. To get the actual unit price, DIVIDE this value by 100.
   Example: If Sell Price ($/100) = 59.09, then actual Unit Price = 59.09 / 100 = 0.5909
4. "Extension" is the total value for that line item (QTY × Unit Price).
5. Some items are GROUPED under one HS Code block with a combined Qty and Value shown at the bottom of the group. IGNORE the grouped totals — extract each individual row separately with its own QTY, Sell Price, and Extension.
6. Extract the HS Code (shown as "HS Code (US):" in the invoice) for each item. If multiple items share the same HS Code, assign the same HS code to each of them individually.
7. Extract the Invoice Number, Invoice Date, and Currency from the invoice header.
8. Look at the ECCN field for each item if present.

Return a JSON object with this exact structure:
{
  "invoice_number": "string",
  "invoice_date": "string",
  "currency": "string (e.g. USD, EUR)",
  "total_invoice_value": number,
  "items": [
    {
      "part_number": "string",
      "description": "string (full description from the Description column)",
      "order_number": "string",
      "cso_country": "string",
      "qty": number,
      "sell_price_per_100": number,
      "unit_price": number,
      "extension": number,
      "hs_code": "string (digits only, no dots)",
      "eccn": "string or null"
    }
  ]
}

IMPORTANT:
- Extract EVERY single row. Do not skip any.
- Do not merge or combine rows even if they have the same HS code.
- Make sure qty, sell_price_per_100, unit_price, and extension are numbers, not strings.
- unit_price = sell_price_per_100 / 100
- Return ONLY valid JSON, no markdown formatting, no code blocks.
"""

ITEM_COLUMNS = [
    "INV_SR_NO", "ITEM_DESCRIPTION", "GENERAL_DESCRIPTION", "CHECKLIST_DESCRIPTION",
    "QTY", "UQC", "UNIT_PRICE", "CURRENCY_CODE", "TOTAL",
    "MANUFACTURER_NAME", "END_USE", "MODEL_NO", "BRAND", "ACCESSORY_STATUS",
    "ORIGIN_COUNTRY", "RITC", "CTH", "CETH",
    "IGST_NOTN_NO", "IGST_NOTN_SLNO", "AIDC_DUTY_NOTN_NO", "AIDC_DUTY_NOTN_SLNO",
    "IGST_IGST_FLAG", "IGST_EXMP_NOTN_NO", "IGST_EXMP_NOTN_SLNO",
    "IGSTCESS_IGST_FLAG", "IGSTCESS_NOTN_NO", "IGSTCESS_NOTN_SLNO",
    "IGSTCESS_EXMP_NOTN_NO", "IGSTCESS_EXMP_NOTN_SLNO",
    "BCD_NOTN", "BCD_SLNO", "SWS_NOTN", "SWS_SLNO",
    "SAPTA_NOTN", "SAPTA_SLNO", "SCHEME_CODE", "SCHEME_NOTN_NO", "SCHEME_NOTN_SLNO",
    "EXEMPTION_FLAG", "LICENSE_REG_NO", "REG_DATE", "REG_PORT", "ITEM_SLNO_LIC",
    "PREVIOUS_SB_NO", "PREVIOUS_SB_DT", "PORT_OF_EXPORT", "INV_SLNO_SB", "ITEM_SLNO_SB",
    "REIMPORT_NOTN", "REIMPORT_NOTN_SLNO", "SB_FREIGHT", "SB_INSURANCE",
    "CUSTOM_DUTY", "EXCISE_DUTY",
    "MNF_CODE_TYPE", "MNF_CODE", "MNF_ADD1", "MNF_ADD2", "MNF_CITY",
    "MNF_CTRY_SUBDV", "MNF_PIN", "MNF_CTRY",
    "SOURCE_CTRY", "TRANSIT_CTRY", "ITEM_ACCESSORIES",
    "CVD_NOTN", "CVD_SLNO", "ADDCVD_NOTN", "ADDCVD_SLNO",
    "AD1_NOTN", "AD1_SLNO", "AD2_NOTN", "AD2_SLNO",
    "OTHER_NOTN", "OTHER_SLNO", "RSP_AMOUNT", "RSP_FLAG",
    "SVB_LOAD_ON_ASSVAL", "SVB_LOAD_ON_DUTY", "EXEMPTING_FLG",
    "LIC_URN", "CTH_UQC", "CTH_UQC_QUANTITY",
    "SIMS_INFO_CODE", "SIMS_INFO_TEXT",
    "HEALTHCESS_NOTN_NO", "HEALTHCESS_NOTN_SLNO",
    "ITEM_TEMPLATE", "COO_INFO_CODE", "COO_INFO_TEXT", "ACM_INFO_CODE",
    "AIDC_DUTY_FG", "RIS_INFO_CODE", "DC_INFO_CODE",
    "COWO_CONWO_INFO_QUALIFIER", "COWO_CONWO_INFO_CODE",
    "COWO_CONWO_INFO_TEXT", "COWO_CONWO_INFO_UQC", "InvoiceNo"
]

INVOICE_COLUMNS = [
    "InvoiceNo", "InvoiceDate", "Currency", "TotalValue", "Terms",
    "FrtAmt", "FrtCur", "FrtRate", "InsAmt", "InsCur", "InsRate",
    "SupplierName", "Address1", "Address2", "Address3",
    "SupplierCountry", "SupplierPinCode",
    "SellerName", "SellerAdd1", "SellerAdd2", "SellerAdd3",
    "SellerCountry", "SellerPinCode",
    "BrokerName", "BrokerAdd1", "BrokerAdd2", "BrokerAdd3",
    "BrokerCountry", "BrokerPinCode",
    "AgencyComm", "AgencyCommCur", "AgencyCommRate",
    "LoadingCharges", "LoadingCur", "LoadingRate",
    "MiscCharges", "MiscCur", "MiscRate",
    "HssRate", "HssAmt", "DiscntNat", "DiscntRate", "DiscntAmt",
    "SVBRefNo", "SVBDate", "CustomHouse",
    "SVBonAssess", "SVBonDuty", "SVBFlag", "SVBonAssessFlag", "SVBonDutyFlag",
    "Description", "NatureOfTransaction", "TermsOfPayment",
    "BuyerSellerReln", "ValMethodApplicable",
    "ThirdPartyName", "ThirdPartyAdd1", "ThirdPartyAdd2",
    "ThirdPartyCity", "ThirdPartyCtrySubdv", "ThirdPartyCtry", "ThirdPartyPinCode",
    "TermsPlace", "AEOCode", "AEOCtry", "AEORole", "BuyerSellerRelated"
]


def extract_invoice_data(pdf_bytes):
    """Send PDF to Gemini API and extract structured invoice data."""
    genai.configure(api_key=GEMINI_API_KEY)
    model = genai.GenerativeModel("gemini-2.0-flash")

    response = model.generate_content(
        [
            EXTRACTION_PROMPT,
            {"mime_type": "application/pdf", "data": pdf_bytes}
        ],
        generation_config=genai.types.GenerationConfig(
            temperature=0.1,
            max_output_tokens=8192
        )
    )

    raw_text = response.text.strip()
    # Clean up markdown code blocks if present
    if raw_text.startswith("```"):
        raw_text = raw_text.split("\n", 1)[1]
        if raw_text.endswith("```"):
            raw_text = raw_text[:-3].strip()

    return json.loads(raw_text)


def build_excel(data):
    """Build Excel workbook with INVOICE and ITEM sheets matching the template format."""
    wb = Workbook()

    # --- INVOICE sheet ---
    ws_inv = wb.active
    ws_inv.title = "INVOICE"
    ws_inv.append(INVOICE_COLUMNS)

    inv_row = {col: None for col in INVOICE_COLUMNS}
    inv_row["InvoiceNo"] = data.get("invoice_number", "")
    inv_row["InvoiceDate"] = data.get("invoice_date", "")
    inv_row["Currency"] = data.get("currency", "")
    inv_row["TotalValue"] = data.get("total_invoice_value", 0)
    inv_row["FrtAmt"] = 0
    inv_row["FrtRate"] = 0
    inv_row["InsAmt"] = 0
    inv_row["InsRate"] = 0
    inv_row["AgencyComm"] = 0
    inv_row["AgencyCommRate"] = 0
    inv_row["LoadingCharges"] = 0
    inv_row["LoadingRate"] = 0
    inv_row["MiscCharges"] = 0
    inv_row["MiscRate"] = 0
    inv_row["HssRate"] = 0
    inv_row["HssAmt"] = 0
    inv_row["DiscntRate"] = 0
    inv_row["DiscntAmt"] = 0
    inv_row["SVBonAssess"] = 0
    inv_row["SVBonDuty"] = 0
    inv_row["NatureOfTransaction"] = "O"
    inv_row["TermsOfPayment"] = "OTH"
    inv_row["ValMethodApplicable"] = "RULE4"
    ws_inv.append([inv_row.get(col) for col in INVOICE_COLUMNS])

    # Style header
    header_font = Font(bold=True, size=11, name="Arial")
    for cell in ws_inv[1]:
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", wrap_text=True)

    # --- ITEM sheet ---
    ws_item = wb.create_sheet("ITEM")
    ws_item.append(ITEM_COLUMNS)

    items = data.get("items", [])
    for idx, item in enumerate(items, start=1):
        part_num = item.get("part_number", "")
        desc = item.get("description", "")
        item_desc = f"{part_num} {desc}".strip()
        hs_code = str(item.get("hs_code", "")).replace(".", "")

        row_data = {col: None for col in ITEM_COLUMNS}
        row_data["INV_SR_NO"] = idx
        row_data["ITEM_DESCRIPTION"] = item_desc
        row_data["GENERAL_DESCRIPTION"] = item_desc
        row_data["CHECKLIST_DESCRIPTION"] = "N"
        row_data["QTY"] = item.get("qty", 0)
        row_data["UNIT_PRICE"] = round(item.get("unit_price", 0), 4)
        row_data["CURRENCY_CODE"] = data.get("currency", "USD")
        row_data["TOTAL"] = round(item.get("extension", 0), 4)
        row_data["MODEL_NO"] = "UNKNOWN"
        row_data["BRAND"] = "UNKNOWN"
        row_data["ACCESSORY_STATUS"] = 0
        row_data["RITC"] = hs_code
        row_data["CTH"] = hs_code
        row_data["CETH"] = hs_code
        row_data["IGST_NOTN_NO"] = "001/2017"
        row_data["AIDC_DUTY_NOTN_NO"] = "011/2021"
        row_data["ITEM_TEMPLATE"] = "N"
        row_data["InvoiceNo"] = data.get("invoice_number", "")

        ws_item.append([row_data.get(col) for col in ITEM_COLUMNS])

    # Style ITEM header
    for cell in ws_item[1]:
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", wrap_text=True)

    # Auto-fit key column widths
    for col_name in ["INV_SR_NO", "ITEM_DESCRIPTION", "QTY", "UNIT_PRICE", "TOTAL", "RITC", "CURRENCY_CODE"]:
        if col_name in ITEM_COLUMNS:
            col_idx = ITEM_COLUMNS.index(col_name) + 1
            if col_name == "ITEM_DESCRIPTION":
                ws_item.column_dimensions[ws_item.cell(1, col_idx).column_letter].width = 50
            elif col_name in ("RITC", "CTH", "CETH"):
                ws_item.column_dimensions[ws_item.cell(1, col_idx).column_letter].width = 15
            else:
                ws_item.column_dimensions[ws_item.cell(1, col_idx).column_letter].width = 15

    output = io.BytesIO()
    wb.save(output)
    output.seek(0)
    return output


# ─── Streamlit App ───

st.set_page_config(page_title="Invoice OCR - Express World", page_icon="📄", layout="wide")

st.title("📄 Invoice OCR Extractor")
st.markdown("Upload a commercial invoice PDF → extract line items via Gemini AI → download as Excel")

if not GEMINI_API_KEY:
    st.error("⚠️ GEMINI_API_KEY not found. Add it to Streamlit Cloud Secrets or your local `.env` file.")
    st.stop()

uploaded_file = st.file_uploader("Upload Invoice PDF", type=["pdf"])

if uploaded_file:
    st.info(f"Uploaded: **{uploaded_file.name}** ({uploaded_file.size / 1024:.1f} KB)")

    if st.button("🔍 Extract Invoice Data", type="primary"):
        with st.spinner("Sending PDF to Gemini API for extraction..."):
            try:
                pdf_bytes = uploaded_file.read()
                data = extract_invoice_data(pdf_bytes)
                st.session_state["extracted_data"] = data
                st.success("✅ Extraction complete!")
            except json.JSONDecodeError as e:
                st.error(f"Failed to parse Gemini response as JSON: {e}")
                st.stop()
            except Exception as e:
                st.error(f"Error during extraction: {e}")
                st.stop()

    if "extracted_data" in st.session_state:
        data = st.session_state["extracted_data"]

        # Invoice header info
        st.subheader("Invoice Details")
        col1, col2, col3, col4 = st.columns(4)
        col1.metric("Invoice No", data.get("invoice_number", "N/A"))
        col2.metric("Date", data.get("invoice_date", "N/A"))
        col3.metric("Currency", data.get("currency", "N/A"))
        col4.metric("Total Value", f"{data.get('total_invoice_value', 0):,.2f}")

        # Items table
        st.subheader(f"Extracted Line Items ({len(data.get('items', []))} items)")

        items = data.get("items", [])
        if items:
            display_rows = []
            for idx, item in enumerate(items, start=1):
                display_rows.append({
                    "Sr No": idx,
                    "Part Number": item.get("part_number", ""),
                    "Description": item.get("description", ""),
                    "Qty": item.get("qty", 0),
                    "Sell Price/100": item.get("sell_price_per_100", 0),
                    "Unit Price": round(item.get("unit_price", 0), 4),
                    "Extension (Total)": round(item.get("extension", 0), 4),
                    "HS Code": item.get("hs_code", ""),
                    "Order#": item.get("order_number", ""),
                })

            df_display = pd.DataFrame(display_rows)
            st.dataframe(df_display, use_container_width=True, hide_index=True)

            # Download button
            excel_buffer = build_excel(data)
            invoice_no = data.get("invoice_number", "invoice").replace("/", "_")
            filename = f"{invoice_no}_items.xlsx"

            st.download_button(
                label="📥 Download Excel",
                data=excel_buffer,
                file_name=filename,
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                type="primary"
            )
        else:
            st.warning("No items were extracted from the invoice.")
