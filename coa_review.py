import streamlit as st
import google.generativeai as genai
import json
import os
import time
from dotenv import load_dotenv

load_dotenv()

def get_gemini_api_key():
    try:
        api_key = st.secrets.get("GEMINI_API_KEY")
    except Exception:
        api_key = None

    return (api_key or os.getenv("GEMINI_API_KEY") or "").strip()


GEMINI_API_KEY = get_gemini_api_key()


def safe_display_text(value, default="N/A", max_length=None):
    """Return a display-safe string for nullable AI-extracted values."""
    if value is None:
        text = default
    else:
        text = str(value)

    if max_length is not None and len(text) > max_length:
        return text[:max_length] + "..."
    return text

# ──────────────────────────────────────────────────────────────────────────────
# PROMPT 1: Extract Raw Data (HPLC chromatogram data, peak tables, weights, etc.)
# ──────────────────────────────────────────────────────────────────────────────
RAW_DATA_PROMPT = """You are an expert pharmaceutical QC data analyst. You are given a scanned PDF of a Certificate of Analysis (COA) report package for a finished pharmaceutical product batch.

Your task is to extract ALL RAW ANALYTICAL DATA from this document. The raw data includes HPLC chromatogram results, peak tables, weighing records, calculation sheets, and any analyst-filled worksheets.

WHAT TO LOOK FOR:
1. **Chromatogram Peak Tables** — These appear as tables below HPLC chromatogram graphs. Extract:
   - Peak Name (e.g., Sulfadoxine, Pyrimethamine, or any drug/impurity name)
   - Retention Time (RT) in minutes
   - Area (the integration area under the peak)
   - Height
   - Tailing Factor
   - Theoretical Plates (N)
   - Resolution (Rs)
   - RRT (Relative Retention Time) if present

2. **Sample Information Headers** from chromatograms:
   - Sample Name (e.g., "Standard-1", "Standard-2", "Sample-1", "Blank", etc.)
   - Method File name
   - Data File path
   - Date Acquired
   - Injection Volume
   - Instrument/Channel info

3. **Analyst Calculation/Worksheet Data** (handwritten or printed Excel sheets):
   - Standard weights (mg)
   - Sample weights (mg)
   - Dilution volumes (mL)
   - Purity of reference standards (%)
   - Standard areas (from replicate injections)
   - Sample areas
   - Calculated Assay % or content (mg)
   - System suitability results (similarity factor, tailing, plates, resolution, RSD)

4. **Other Test Raw Data** (if present):
   - Dissolution results (% dissolved at time points)
   - Related substances / impurity areas and calculated percentages
   - Content uniformity individual tablet results
   - Water content (Karl Fischer) readings
   - Weight variation individual tablet weights
   - Disintegration time readings
   - Hardness, thickness, diameter readings
   - Friability results
   - Microbiological test results

Return a JSON object with this structure:
{
  "product_name": "string",
  "batch_number": "string",
  "generic_name": "string",
  "manufacturing_date": "string",
  "expiry_date": "string",
  "batch_size": "string",
  "pack_size": "string",
  "date_of_sampling": "string",

  "system_suitability": {
    "injections": [
      {
        "injection_name": "string (e.g. Standard-1, Standard-2, etc.)",
        "peaks": [
          {
            "peak_name": "string",
            "retention_time": number,
            "area": number,
            "height": number,
            "tailing_factor": number,
            "theoretical_plates": number,
            "resolution": number or null
          }
        ]
      }
    ],
    "rsd_percent": number or null,
    "similarity_factor": number or null
  },

  "standard_data": {
    "standard_weights": [
      {"name": "string", "weight_mg": number, "purity_percent": number}
    ],
    "standard_areas": [
      {"injection": "string", "peak_name": "string", "area": number}
    ],
    "average_standard_area": [
      {"peak_name": "string", "average_area": number}
    ]
  },

  "sample_data": {
    "sample_weights": [
      {"sample_id": "string", "weight_mg": number, "label_claim_mg": number}
    ],
    "dilutions": [
      {"step": "string", "volume_ml": number}
    ],
    "sample_areas": [
      {"sample_id": "string", "peak_name": "string", "area": number}
    ]
  },

  "assay_results": [
    {
      "analyte": "string",
      "calculated_amount_mg": number,
      "assay_percent": number
    }
  ],

  "dissolution_results": [
    {
      "analyte": "string",
      "individual_results_percent": [number],
      "average_percent": number
    }
  ] or null,

  "related_substances": [
    {
      "impurity_name": "string",
      "rrt": number,
      "area_percent": number
    }
  ] or null,

  "content_uniformity": {
    "individual_results": [number],
    "mean": number,
    "acceptance_value": number
  } or null,

  "physical_tests": {
    "average_weight_mg": number or null,
    "weight_variation": {"max_deviation_percent": number} or null,
    "hardness": {"values": [number], "unit": "string"} or null,
    "thickness_mm": number or null,
    "diameter_mm": number or null,
    "friability_percent": number or null,
    "disintegration_time": "string" or null,
    "water_content_percent": number or null
  },

  "microbiological_results": {
    "tamc_cfu_g": "string or number",
    "tymc_cfu_g": "string or number",
    "specific_organisms": {
      "e_coli": "string",
      "salmonella": "string",
      "s_aureus": "string",
      "pseudomonas": "string"
    }
  } or null,

  "chromatogram_count": number,
  "blank_runs_present": true or false,
  "total_injections": number
}

CRITICAL INSTRUCTIONS:
- Extract EVERY numerical value you can find. Do not skip any data.
- If a value is handwritten and hard to read, provide your best interpretation and note it.
- For peak areas, these are typically large numbers (e.g., 931328, 479358). Do NOT confuse them with retention times.
- If the document is for a combination product (e.g., Sulfadoxine + Pyrimethamine), extract data for ALL active ingredients separately.
- If data is not present for a section, use null.
- Return ONLY valid JSON, no markdown formatting, no code blocks.
"""

# ──────────────────────────────────────────────────────────────────────────────
# PROMPT 2: Extract STP / Specification Data
# ──────────────────────────────────────────────────────────────────────────────
STP_SPEC_PROMPT = """You are an expert pharmaceutical regulatory analyst. You are given a scanned PDF of a Certificate of Analysis (COA) report package for a finished pharmaceutical product batch.

Your task is to extract ALL SPECIFICATION AND STP (Standard Test Procedure) DETAILS from this document. This includes the acceptance criteria, test methods, limits, and formulas defined for each test parameter.

WHAT TO LOOK FOR:

1. **COA Specification Table** — Usually the first few pages, a structured table with columns like:
   - Sr. No / Test No
   - Test Name
   - Specification (the acceptance limit/criteria)
   - Result (the actual result — extract this too for comparison)
   - Reference to STP or pharmacopeia (IP, BP, USP, WHO)

2. **Analytical Worksheet / STP Details** — Handwritten or printed worksheets that contain:
   - Specification Version / Number (e.g., SPC/FPW/S250/W/01)
   - Reference pharmacopeia (IP, BP, USP, WHO)
   - HPLC Method Parameters:
     - Column details (type, dimensions, particle size)
     - Mobile phase composition
     - Flow rate (mL/min)
     - Wavelength (nm)
     - Injection volume (µL)
     - Run time (minutes)
     - Detector type
   - System Suitability Acceptance Criteria:
     - Tailing factor limit (e.g., NMT 2.0)
     - Theoretical plates limit (e.g., NLT 2000)
     - Resolution limit (e.g., NLT 2.0)
     - RSD limit for replicate injections (e.g., NMT 2.0%)
     - Similarity factor range (e.g., 0.98 to 1.02)
   - Assay Acceptance Limits:
     - For each active ingredient: lower limit – upper limit (e.g., 237.5 mg to 262.5 mg, or 95.0% to 105.0%)
   - Dissolution Acceptance Criteria (e.g., NLT 80% in 30 min)
   - Related Substances Limits:
     - Individual impurity limit
     - Total impurities limit
   - Content Uniformity acceptance value
   - Formulas for calculation (Assay, Similarity Factor, etc.)

3. **Physical Test Specifications**:
   - Description (appearance)
   - Average weight and tolerance
   - Uniformity of weight deviation limits
   - Hardness range
   - Friability limit
   - Disintegration time limit
   - Water content limit

4. **Microbiological Limits**:
   - TAMC limit
   - TYMC limit
   - Specific organism limits (E. coli, Salmonella, etc.)

Return a JSON object with this structure:
{
  "specification_number": "string",
  "specification_version": "string",
  "reference_pharmacopeia": "string (e.g., IP, BP, USP, WHO)",
  "product_name": "string",
  "generic_name": "string",
  "label_claim": "string (e.g., Each tablet contains Sulfadoxine 250 mg and Pyrimethamine 12.5 mg)",

  "tests": [
    {
      "test_number": "string (e.g., 1.00, 2.01)",
      "test_name": "string",
      "category": "string (one of: Description, Identification, Physical, Assay, Dissolution, Related Substances, Content Uniformity, Microbiological, Water Content)",
      "specification_text": "string (the full specification/acceptance criteria text)",
      "specification_limits": {
        "type": "string (one of: range, nmt, nlt, complies, range_percent, info)",
        "lower": number or null,
        "upper": number or null,
        "unit": "string (e.g., mg, %, minutes, N, mm)"
      },
      "result_from_coa": "string or number (the result as printed on the COA)",
      "method": "string (e.g., HPLC, TLC, Visual, Karl Fischer, USP <71>)"
    }
  ],

  "hplc_method": {
    "column": "string",
    "mobile_phase": "string",
    "flow_rate_ml_min": number,
    "wavelength_nm": number,
    "injection_volume_ul": number,
    "run_time_min": number,
    "detector": "string",
    "column_temperature": "string or null"
  },

  "system_suitability_criteria": {
    "tailing_factor_nmt": number,
    "theoretical_plates_nlt": number,
    "resolution_nlt": number,
    "rsd_nmt_percent": number,
    "similarity_factor_range": {"lower": number, "upper": number}
  },

  "assay_formula": "string (the formula text as written in the STP)",

  "calculations": {
    "assay_formula_components": [
      "string (list each component: area of sample, area of standard, weight of standard, etc.)"
    ]
  }
}

CRITICAL INSTRUCTIONS:
- Extract specifications for EVERY test listed in the COA table.
- For specification limits, parse them into structured lower/upper/unit format. Examples:
  - "237.5 mg to 262.5 mg" → type: "range", lower: 237.5, upper: 262.5, unit: "mg"
  - "Not more than 2.0%" → type: "nmt", lower: null, upper: 2.0, unit: "%"
  - "Not less than 2000" → type: "nlt", lower: 2000, upper: null, unit: ""
  - "Complies" → type: "complies", lower: null, upper: null, unit: ""
- Include the actual result from the COA so we can compare against the spec.
- Return ONLY valid JSON, no markdown formatting, no code blocks.
"""

# ──────────────────────────────────────────────────────────────────────────────
# PROMPT 3: Review — Pass/Fail Analysis
# ──────────────────────────────────────────────────────────────────────────────
REVIEW_PROMPT_TEMPLATE = """You are a senior pharmaceutical QC reviewer. You have been given:
1. RAW DATA extracted from a COA report package (chromatogram data, peak tables, weights, calculations)
2. SPECIFICATION / STP DATA (acceptance criteria, limits, methods)

Your job is to perform a COMPREHENSIVE REVIEW — check every result against its specification and determine PASS or FAIL for each parameter.

=== RAW DATA ===
{raw_data_json}

=== SPECIFICATION DATA ===
{stp_data_json}

PERFORM THESE CHECKS:

1. **SYSTEM SUITABILITY REVIEW**
   - Tailing factor for each peak: Is it within the limit?
   - Theoretical plates for each peak: Is it within the limit?
   - Resolution between peaks: Is it within the limit?
   - RSD of replicate standard injections: Is it within the limit?
   - Similarity factor (if applicable): Is it within range?
   - For each parameter, show: Parameter | Observed Value | Limit | PASS/FAIL

2. **DATA INTEGRITY CHECKS**
   - Are standard and sample areas consistent across injections?
   - Are there any blank chromatograms confirming no carryover?
   - Do the number of injections match what's expected per the STP?

3. **CALCULATION VERIFICATION**
   - Using the raw data (standard areas, sample areas, weights, dilutions, purity), independently recalculate:
     - Assay % for each active ingredient
     - Show your calculation step by step
   - Compare your calculated result with the analyst's reported result
   - Flag if any discrepancy > 0.5%

4. **SPECIFICATION COMPLIANCE**
   - For EVERY test in the specification list, check the result against the limit:
     - Test Name | Specification | Result | PASS/FAIL
   - Include: Description, Identification, Average Weight, Uniformity of Weight, Hardness, Thickness, Diameter, Disintegration, Friability, Water Content, Dissolution, Related Substances, Assay, Content Uniformity, Microbiological

5. **OVERALL ASSESSMENT**
   - Total tests: X
   - Passed: Y
   - Failed: Z
   - Overall verdict: APPROVED / REJECTED / NEEDS INVESTIGATION

Return a JSON object with this structure:
{{
  "batch_number": "string",
  "product_name": "string",
  "review_date": "string (today's date)",

  "system_suitability_review": [
    {{
      "parameter": "string",
      "analyte": "string",
      "observed_value": number or string,
      "acceptance_limit": "string",
      "status": "PASS" or "FAIL"
    }}
  ],

  "data_integrity": {{
    "blank_run_present": true or false,
    "standard_consistency": "string (brief assessment)",
    "injection_count_adequate": true or false,
    "overall_data_integrity": "PASS" or "FAIL" or "NEEDS REVIEW",
    "notes": "string"
  }},

  "calculation_verification": [
    {{
      "analyte": "string",
      "standard_area_used": number,
      "sample_area_used": number,
      "standard_weight_mg": number,
      "sample_weight_mg": number,
      "standard_purity_percent": number,
      "calculated_assay_percent": number,
      "analyst_reported_percent": number,
      "discrepancy_percent": number,
      "status": "MATCH" or "DISCREPANCY"
    }}
  ],

  "specification_compliance": [
    {{
      "test_number": "string",
      "test_name": "string",
      "specification": "string",
      "result": "string or number",
      "status": "PASS" or "FAIL" or "NOT TESTED" or "N/A"
    }}
  ],

  "summary": {{
    "total_tests": number,
    "passed": number,
    "failed": number,
    "not_tested": number,
    "overall_verdict": "APPROVED" or "REJECTED" or "NEEDS INVESTIGATION",
    "critical_observations": ["string"],
    "recommendations": ["string"]
  }}
}}

CRITICAL INSTRUCTIONS:
- Be thorough — check EVERY test, not just the HPLC ones.
- If data is insufficient to verify a particular test, mark it as "NEEDS REVIEW" and explain why.
- Show actual numbers, not just pass/fail.
- Return ONLY valid JSON, no markdown, no code blocks.
"""

# ──────────────────────────────────────────────────────────────────────────────
# PROMPT 4: Generate COA Summary
# ──────────────────────────────────────────────────────────────────────────────
SUMMARY_PROMPT_TEMPLATE = """You are a pharmaceutical QC documentation specialist. Based on the review data below, generate a professional COA (Certificate of Analysis) summary suitable for batch release documentation.

=== REVIEW DATA ===
{review_data_json}

=== RAW DATA ===
{raw_data_json}

=== SPECIFICATION DATA ===
{stp_data_json}

Generate a comprehensive COA summary in the following format:

{{
  "coa_summary": {{
    "header": {{
      "document_title": "CERTIFICATE OF ANALYSIS - FINISHED PRODUCT",
      "company_name": "string (from the data)",
      "product_name": "string",
      "generic_name": "string",
      "batch_number": "string",
      "batch_size": "string",
      "manufacturing_date": "string",
      "expiry_date": "string",
      "date_of_sampling": "string",
      "date_of_analysis": "string",
      "specification_reference": "string",
      "pack_size": "string"
    }},

    "test_results_table": [
      {{
        "sr_no": "string",
        "test_name": "string",
        "specification": "string",
        "result": "string",
        "status": "Complies" or "Does Not Comply"
      }}
    ],

    "conclusion": "string (e.g., 'The above batch has been tested as per the specification [spec number] and the results comply with the prescribed limits. The batch is recommended for release.')",

    "signatures": {{
      "prepared_by": "QC Analyst",
      "checked_by": "QC Executive",
      "approved_by": "QC Manager"
    }},

    "deviations": "string (None observed / list any deviations)",
    "remarks": "string (any additional notes)"
  }}
}}

INSTRUCTIONS:
- The test_results_table should include ALL tests in the same order as the COA specification.
- Results should be formatted professionally:
  - For numerical results: show the value with unit (e.g., "253.9 mg (101.6%)")
  - For pass/fail tests: use "Complies" or the specific measured value
  - For description: quote the observed description
- The conclusion should reference the specific specification number and batch number.
- If any test failed, the conclusion should reflect that the batch DOES NOT comply and should NOT be recommended for release.
- Return ONLY valid JSON, no markdown, no code blocks.
"""


# ──────────────────────────────────────────────────────────────────────────────
# Helper: Call Gemini API
# ──────────────────────────────────────────────────────────────────────────────
def call_gemini(prompt_text, pdf_bytes=None, max_retries=3):
    """Call Gemini API with a prompt and optional PDF attachment."""
    genai.configure(api_key=GEMINI_API_KEY)
    model = genai.GenerativeModel("gemini-2.0-flash")

    contents = [prompt_text]
    if pdf_bytes:
        contents.append({"mime_type": "application/pdf", "data": pdf_bytes})

    for attempt in range(max_retries):
        try:
            response = model.generate_content(
                contents,
                generation_config=genai.types.GenerationConfig(
                    temperature=0.1,
                    max_output_tokens=65536
                )
            )
            raw_text = response.text.strip()
            # Clean markdown code fences
            if raw_text.startswith("```"):
                raw_text = raw_text.split("\n", 1)[1]
                if raw_text.endswith("```"):
                    raw_text = raw_text[:-3].strip()
            return json.loads(raw_text)
        except json.JSONDecodeError:
            if attempt < max_retries - 1:
                time.sleep(2)
                continue
            raise
        except Exception as e:
            if attempt < max_retries - 1:
                time.sleep(2)
                continue
            raise


# ──────────────────────────────────────────────────────────────────────────────
# Display Helpers
# ──────────────────────────────────────────────────────────────────────────────
def render_raw_data(data):
    """Render the raw data extraction results in Streamlit."""
    st.markdown("#### Batch Information")
    cols = st.columns(4)
    cols[0].metric("Product", data.get("product_name", "N/A"))
    cols[1].metric("Batch No", data.get("batch_number", "N/A"))
    cols[2].metric("Mfg Date", data.get("manufacturing_date", "N/A"))
    cols[3].metric("Expiry", data.get("expiry_date", "N/A"))

    cols2 = st.columns(4)
    cols2[0].metric("Batch Size", data.get("batch_size", "N/A"))
    cols2[1].metric("Pack Size", data.get("pack_size", "N/A"))
    cols2[2].metric("Chromatograms", data.get("chromatogram_count", "N/A"))
    cols2[3].metric("Total Injections", data.get("total_injections", "N/A"))

    # System Suitability
    ss = data.get("system_suitability")
    if ss:
        st.markdown("#### System Suitability Data")
        injections = ss.get("injections", [])
        for inj in injections:
            with st.expander(f"Injection: {inj.get('injection_name', 'Unknown')}"):
                peaks = inj.get("peaks", [])
                if peaks:
                    rows = []
                    for p in peaks:
                        rows.append({
                            "Peak": p.get("peak_name", ""),
                            "RT (min)": p.get("retention_time", ""),
                            "Area": p.get("area", ""),
                            "Height": p.get("height", ""),
                            "Tailing": p.get("tailing_factor", ""),
                            "Theo. Plates": p.get("theoretical_plates", ""),
                            "Resolution": p.get("resolution", "")
                        })
                    st.table(rows)
        if ss.get("rsd_percent") is not None:
            st.info(f"**RSD of Standard Injections:** {ss['rsd_percent']}%")
        if ss.get("similarity_factor") is not None:
            st.info(f"**Similarity Factor:** {ss['similarity_factor']}")

    # Assay Results
    assay = data.get("assay_results", [])
    if assay:
        st.markdown("#### Assay Results (Analyst Reported)")
        rows = []
        for a in assay:
            rows.append({
                "Analyte": a.get("analyte", ""),
                "Amount (mg)": a.get("calculated_amount_mg", ""),
                "Assay %": a.get("assay_percent", "")
            })
        st.table(rows)

    # Physical Tests
    phys = data.get("physical_tests", {})
    if phys and any(v is not None for v in phys.values()):
        st.markdown("#### Physical Test Data")
        phys_rows = []
        if phys.get("average_weight_mg") is not None:
            phys_rows.append({"Test": "Average Weight", "Value": f"{phys['average_weight_mg']} mg"})
        if phys.get("hardness") is not None:
            h = phys["hardness"]
            vals = h.get("values", [])
            unit = h.get("unit", "")
            phys_rows.append({"Test": "Hardness", "Value": f"{vals} {unit}" if vals else "N/A"})
        if phys.get("thickness_mm") is not None:
            phys_rows.append({"Test": "Thickness", "Value": f"{phys['thickness_mm']} mm"})
        if phys.get("diameter_mm") is not None:
            phys_rows.append({"Test": "Diameter", "Value": f"{phys['diameter_mm']} mm"})
        if phys.get("disintegration_time") is not None:
            phys_rows.append({"Test": "Disintegration", "Value": phys["disintegration_time"]})
        if phys.get("water_content_percent") is not None:
            phys_rows.append({"Test": "Water Content", "Value": f"{phys['water_content_percent']}%"})
        if phys.get("friability_percent") is not None:
            phys_rows.append({"Test": "Friability", "Value": f"{phys['friability_percent']}%"})
        if phys_rows:
            st.table(phys_rows)

    # Dissolution
    diss = data.get("dissolution_results")
    if diss:
        st.markdown("#### Dissolution Results")
        for d in diss:
            st.write(f"**{d.get('analyte', '')}:** Average = {d.get('average_percent', 'N/A')}%")
            indiv = d.get("individual_results_percent", [])
            if indiv:
                st.write(f"Individual: {indiv}")

    # Related Substances
    rs = data.get("related_substances")
    if rs:
        st.markdown("#### Related Substances")
        st.table(rs)


def render_stp_data(data):
    """Render the STP / specification data in Streamlit."""
    st.markdown("#### Specification Info")
    cols = st.columns(3)
    cols[0].metric("Spec No", safe_display_text(data.get("specification_number")))
    cols[1].metric("Pharmacopeia", safe_display_text(data.get("reference_pharmacopeia")))
    cols[2].metric("Label Claim", safe_display_text(data.get("label_claim"), max_length=40))

    # HPLC Method
    hplc = data.get("hplc_method")
    if hplc:
        st.markdown("#### HPLC Method Parameters")
        method_rows = []
        if hplc.get("column"):
            method_rows.append({"Parameter": "Column", "Value": hplc["column"]})
        if hplc.get("mobile_phase"):
            method_rows.append({"Parameter": "Mobile Phase", "Value": hplc["mobile_phase"]})
        if hplc.get("flow_rate_ml_min"):
            method_rows.append({"Parameter": "Flow Rate", "Value": f"{hplc['flow_rate_ml_min']} mL/min"})
        if hplc.get("wavelength_nm"):
            method_rows.append({"Parameter": "Wavelength", "Value": f"{hplc['wavelength_nm']} nm"})
        if hplc.get("injection_volume_ul"):
            method_rows.append({"Parameter": "Injection Volume", "Value": f"{hplc['injection_volume_ul']} µL"})
        if hplc.get("run_time_min"):
            method_rows.append({"Parameter": "Run Time", "Value": f"{hplc['run_time_min']} min"})
        if method_rows:
            st.table(method_rows)

    # System Suitability Criteria
    ssc = data.get("system_suitability_criteria")
    if ssc:
        st.markdown("#### System Suitability Acceptance Criteria")
        criteria_rows = []
        if ssc.get("tailing_factor_nmt"):
            criteria_rows.append({"Parameter": "Tailing Factor", "Limit": f"NMT {ssc['tailing_factor_nmt']}"})
        if ssc.get("theoretical_plates_nlt"):
            criteria_rows.append({"Parameter": "Theoretical Plates", "Limit": f"NLT {ssc['theoretical_plates_nlt']}"})
        if ssc.get("resolution_nlt"):
            criteria_rows.append({"Parameter": "Resolution", "Limit": f"NLT {ssc['resolution_nlt']}"})
        if ssc.get("rsd_nmt_percent"):
            criteria_rows.append({"Parameter": "RSD (%)", "Limit": f"NMT {ssc['rsd_nmt_percent']}%"})
        sf = ssc.get("similarity_factor_range")
        if sf:
            criteria_rows.append({"Parameter": "Similarity Factor", "Limit": f"{sf.get('lower', '')} to {sf.get('upper', '')}"})
        if criteria_rows:
            st.table(criteria_rows)

    # All Tests Specification Table
    tests = data.get("tests", [])
    if tests:
        st.markdown("#### Specification Table (All Tests)")
        test_rows = []
        for t in tests:
            test_rows.append({
                "Sr. No": t.get("test_number", ""),
                "Test": t.get("test_name", ""),
                "Category": t.get("category", ""),
                "Specification": safe_display_text(t.get("specification_text"), default="", max_length=100),
                "Method": t.get("method", ""),
                "COA Result": str(t.get("result_from_coa", ""))[:50]
            })
        st.dataframe(test_rows, use_container_width=True, hide_index=True)


def render_review(data):
    """Render the review / pass-fail analysis."""

    summary = data.get("summary", {})

    # Top-level verdict
    verdict = summary.get("overall_verdict", "UNKNOWN")
    if verdict == "APPROVED":
        st.success(f"## OVERALL VERDICT: {verdict}")
    elif verdict == "REJECTED":
        st.error(f"## OVERALL VERDICT: {verdict}")
    else:
        st.warning(f"## OVERALL VERDICT: {verdict}")

    # Score metrics
    cols = st.columns(4)
    cols[0].metric("Total Tests", summary.get("total_tests", 0))
    cols[1].metric("Passed", summary.get("passed", 0))
    cols[2].metric("Failed", summary.get("failed", 0))
    cols[3].metric("Not Tested", summary.get("not_tested", 0))

    # System Suitability Review
    ss_review = data.get("system_suitability_review", [])
    if ss_review:
        st.markdown("#### System Suitability Review")
        ss_rows = []
        for s in ss_review:
            status = s.get("status", "")
            ss_rows.append({
                "Parameter": s.get("parameter", ""),
                "Analyte": s.get("analyte", ""),
                "Observed": str(s.get("observed_value", "")),
                "Limit": s.get("acceptance_limit", ""),
                "Status": f"{'✅' if status == 'PASS' else '❌'} {status}"
            })
        st.dataframe(ss_rows, use_container_width=True, hide_index=True)

    # Data Integrity
    di = data.get("data_integrity", {})
    if di:
        st.markdown("#### Data Integrity Assessment")
        di_status = di.get("overall_data_integrity", "")
        if di_status == "PASS":
            st.success(f"Data Integrity: **{di_status}**")
        else:
            st.warning(f"Data Integrity: **{di_status}**")
        if di.get("notes"):
            st.caption(di["notes"])

    # Calculation Verification
    calc = data.get("calculation_verification", [])
    if calc:
        st.markdown("#### Calculation Verification")
        for c in calc:
            status = c.get("status", "")
            icon = "✅" if status == "MATCH" else "⚠️"
            st.write(f"{icon} **{c.get('analyte', '')}:** Calculated = {c.get('calculated_assay_percent', '')}% | "
                     f"Analyst Reported = {c.get('analyst_reported_percent', '')}% | "
                     f"Discrepancy = {c.get('discrepancy_percent', '')}% — **{status}**")

    # Specification Compliance
    spec = data.get("specification_compliance", [])
    if spec:
        st.markdown("#### Specification Compliance (All Tests)")
        spec_rows = []
        for s in spec:
            status = s.get("status", "")
            if status == "PASS":
                icon = "✅"
            elif status == "FAIL":
                icon = "❌"
            else:
                icon = "ℹ️"
            spec_rows.append({
                "Sr. No": s.get("test_number", ""),
                "Test": s.get("test_name", ""),
                "Specification": safe_display_text(s.get("specification"), default="", max_length=80),
                "Result": str(s.get("result", "")),
                "Status": f"{icon} {status}"
            })
        st.dataframe(spec_rows, use_container_width=True, hide_index=True)

    # Critical Observations
    obs = summary.get("critical_observations", [])
    if obs:
        st.markdown("#### Critical Observations")
        for o in obs:
            st.write(f"- {o}")

    recs = summary.get("recommendations", [])
    if recs:
        st.markdown("#### Recommendations")
        for r in recs:
            st.write(f"- {r}")


def render_coa_summary(data):
    """Render the final COA summary."""
    coa = data.get("coa_summary", {})
    header = coa.get("header", {})
    table = coa.get("test_results_table", [])
    conclusion = coa.get("conclusion", "")
    deviations = coa.get("deviations", "None")
    remarks = coa.get("remarks", "")

    st.markdown(f"### {header.get('document_title', 'CERTIFICATE OF ANALYSIS')}")
    st.markdown(f"**{header.get('company_name', '')}**")

    st.markdown("---")
    info_cols = st.columns(3)
    info_cols[0].write(f"**Product:** {header.get('product_name', '')}")
    info_cols[0].write(f"**Generic Name:** {header.get('generic_name', '')}")
    info_cols[0].write(f"**Batch No:** {header.get('batch_number', '')}")
    info_cols[0].write(f"**Batch Size:** {header.get('batch_size', '')}")

    info_cols[1].write(f"**Mfg Date:** {header.get('manufacturing_date', '')}")
    info_cols[1].write(f"**Expiry Date:** {header.get('expiry_date', '')}")
    info_cols[1].write(f"**Sampling Date:** {header.get('date_of_sampling', '')}")
    info_cols[1].write(f"**Analysis Date:** {header.get('date_of_analysis', '')}")

    info_cols[2].write(f"**Spec Reference:** {header.get('specification_reference', '')}")
    info_cols[2].write(f"**Pack Size:** {header.get('pack_size', '')}")

    st.markdown("---")

    if table:
        st.markdown("#### Test Results")
        coa_rows = []
        for row in table:
            status = safe_display_text(row.get("status"), default="")
            icon = "✅" if "Compl" in status else "❌"
            coa_rows.append({
                "Sr. No": row.get("sr_no", ""),
                "Test": row.get("test_name", ""),
                "Specification": safe_display_text(row.get("specification"), default="", max_length=100),
                "Result": row.get("result", ""),
                "Status": f"{icon} {status}"
            })
        st.dataframe(coa_rows, use_container_width=True, hide_index=True)

    st.markdown("---")
    st.markdown(f"**Conclusion:** {conclusion}")
    st.markdown(f"**Deviations:** {deviations}")
    if remarks:
        st.markdown(f"**Remarks:** {remarks}")

    sigs = coa.get("signatures", {})
    if sigs:
        st.markdown("---")
        sig_cols = st.columns(3)
        sig_cols[0].write(f"**Prepared By:** {sigs.get('prepared_by', '')}")
        sig_cols[1].write(f"**Checked By:** {sigs.get('checked_by', '')}")
        sig_cols[2].write(f"**Approved By:** {sigs.get('approved_by', '')}")


# ──────────────────────────────────────────────────────────────────────────────
# MAIN STREAMLIT APP
# ──────────────────────────────────────────────────────────────────────────────
st.set_page_config(page_title="COA Review - AI Assisted", page_icon="🔬", layout="wide")

st.title("🔬 COA Review — AI-Assisted Pharmaceutical QC")
st.markdown("Upload a COA report PDF → AI extracts raw data & specifications → Review pass/fail → Generate COA summary")

if not GEMINI_API_KEY:
    st.error("GEMINI_API_KEY not found. Add it to Streamlit Cloud Secrets or your local `.env` file.")
    st.stop()

# File upload
uploaded_file = st.file_uploader("Upload COA Report PDF", type=["pdf"], key="coa_pdf")

if uploaded_file:
    st.info(f"Uploaded: **{uploaded_file.name}** ({uploaded_file.size / 1024:.1f} KB)")
    pdf_bytes = uploaded_file.read()
    st.session_state["pdf_bytes"] = pdf_bytes

    # ── STEP 1: Extract Button ──
    if st.button("📊 Extract & Analyze", type="primary"):
        col_left, col_right = st.columns(2)

        # Extract Raw Data
        with col_left:
            with st.spinner("Extracting raw analytical data via Gemini AI..."):
                try:
                    raw_data = call_gemini(RAW_DATA_PROMPT, pdf_bytes)
                    st.session_state["raw_data"] = raw_data
                except Exception as e:
                    st.error(f"Raw data extraction failed: {e}")
                    st.session_state["raw_data"] = None

        # Extract STP/Spec Data
        with col_right:
            with st.spinner("Extracting specification & STP data via Gemini AI..."):
                try:
                    stp_data = call_gemini(STP_SPEC_PROMPT, pdf_bytes)
                    st.session_state["stp_data"] = stp_data
                except Exception as e:
                    st.error(f"STP extraction failed: {e}")
                    st.session_state["stp_data"] = None

        if st.session_state.get("raw_data") and st.session_state.get("stp_data"):
            st.success("Extraction complete! Scroll down to see the results.")
        # Clear downstream state
        st.session_state.pop("review_data", None)
        st.session_state.pop("coa_summary_data", None)

    # ── Display Extracted Data Side by Side ──
    if st.session_state.get("raw_data") and st.session_state.get("stp_data"):
        st.markdown("---")
        st.markdown("## 📋 Extracted Data")
        col_left, col_right = st.columns(2)

        with col_left:
            st.markdown("### 🧪 Raw Analytical Data")
            render_raw_data(st.session_state["raw_data"])

        with col_right:
            st.markdown("### 📜 Specification / STP")
            render_stp_data(st.session_state["stp_data"])

        # ── STEP 2: Review Button ──
        st.markdown("---")
        if st.button("🔍 Run Review (Pass/Fail Analysis)", type="primary"):
            with st.spinner("AI is reviewing all parameters against specifications..."):
                try:
                    review_prompt = REVIEW_PROMPT_TEMPLATE.format(
                        raw_data_json=json.dumps(st.session_state["raw_data"], indent=2),
                        stp_data_json=json.dumps(st.session_state["stp_data"], indent=2)
                    )
                    review_data = call_gemini(review_prompt)
                    st.session_state["review_data"] = review_data
                except Exception as e:
                    st.error(f"Review failed: {e}")
                    st.session_state["review_data"] = None
            st.session_state.pop("coa_summary_data", None)

    # ── Display Review Results ──
    if st.session_state.get("review_data"):
        st.markdown("---")
        st.markdown("## 🔍 Review Results")
        render_review(st.session_state["review_data"])

        # ── STEP 3: Generate Summary Button ──
        st.markdown("---")
        if st.button("📝 Generate COA Summary", type="primary"):
            with st.spinner("AI is generating COA summary for batch release..."):
                try:
                    summary_prompt = SUMMARY_PROMPT_TEMPLATE.format(
                        review_data_json=json.dumps(st.session_state["review_data"], indent=2),
                        raw_data_json=json.dumps(st.session_state["raw_data"], indent=2),
                        stp_data_json=json.dumps(st.session_state["stp_data"], indent=2)
                    )
                    coa_summary = call_gemini(summary_prompt)
                    st.session_state["coa_summary_data"] = coa_summary
                except Exception as e:
                    st.error(f"Summary generation failed: {e}")
                    st.session_state["coa_summary_data"] = None

    # ── Display COA Summary ──
    if st.session_state.get("coa_summary_data"):
        st.markdown("---")
        st.markdown("## 📝 COA Summary (Ready for Release)")
        render_coa_summary(st.session_state["coa_summary_data"])

        # Download the full JSON data
        st.markdown("---")
        st.download_button(
            label="📥 Download Full Review Data (JSON)",
            data=json.dumps({
                "raw_data": st.session_state.get("raw_data"),
                "stp_data": st.session_state.get("stp_data"),
                "review_data": st.session_state.get("review_data"),
                "coa_summary": st.session_state.get("coa_summary_data")
            }, indent=2),
            file_name=f"COA_Review_{st.session_state.get('raw_data', {}).get('batch_number', 'batch')}.json",
            mime="application/json"
        )
