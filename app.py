import os
import streamlit as st
import pandas as pd
import json
from langchain.callbacks import get_openai_callback
import nest_asyncio
import sys
from utils.company_utils import load_companies, save_companies, delete_company, delete_contributor
from utils.file_utils import get_controls, read_files_by_path
from utils.report_utils import load_json_report
from utils.llm_utils import run_all_clauses
from chains.audit_chain import analyze_module
from chains.evidence_chain import analyze_evidence
from chains.improvement_chain import get_improvement_chain
from chains.summary_report_chain import get_summary
from langchain.chat_models import ChatOpenAI
import asyncio
from bs4 import BeautifulSoup
from docx import Document
from dotenv import load_dotenv
from datetime import datetime
import base64

# Setup
load_dotenv()
nest_asyncio.apply()
st.set_page_config(page_title="Valecta AI Auditor", layout="wide")

# --- Init ---
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
controls = pd.read_json("./data/ISO_27001_2022_Controls_List.json")
llm = ChatOpenAI(model="gpt-4.1-mini", temperature=0, streaming=False, api_key=OPENAI_API_KEY)
clauses = get_controls(controls)


audit_chain = analyze_module(llm)
evidence_chain = analyze_evidence(llm)
summary_chain = get_summary(llm)

# === Folder Setup ===
uploaded_folder = "files"
policy_folder = os.path.join(uploaded_folder, "policy_files")
evidence_folder = os.path.join(uploaded_folder, "evidence_files")
output_folder = "./outputs"
os.makedirs(output_folder, exist_ok=True)
os.makedirs(policy_folder, exist_ok=True)
os.makedirs(evidence_folder, exist_ok=True)
os.makedirs("./outputs", exist_ok=True)


from xhtml2pdf import pisa
from io import BytesIO

def convert_html_to_pdf(html_str, output_path):
    with open(output_path, "wb") as pdf_file:
        pisa_status = pisa.CreatePDF(html_str, dest=pdf_file)
    return not pisa_status.err


# === Load Uploaded File Tracking ===
UPLOAD_TRACK_FILE = "./data/uploaded_files.json"

def load_uploaded_files():
    if os.path.exists(UPLOAD_TRACK_FILE):
        with open(UPLOAD_TRACK_FILE, "r") as f:
            return json.load(f)
    return {"policy_files": [], "evidence_files": []}

def save_uploaded_files(data):
    with open(UPLOAD_TRACK_FILE, "w") as f:
        json.dump(data, f, indent=2)

uploaded_state = load_uploaded_files()

if "policy_files" not in st.session_state:
    st.session_state.policy_files = uploaded_state.get("policy_files", [])

if "evidence_files" not in st.session_state:
    st.session_state.evidence_files = uploaded_state.get("evidence_files", [])


# --- Background Styling ---
def get_base64_image(image_path):
    with open(image_path, "rb") as img_file:
        return base64.b64encode(img_file.read()).decode()

img_base64 = get_base64_image("./data/valecta.jpg")

st.markdown(
    f"""
    <style>
    .stApp {{
        background-image: url("data:image/jpeg;base64,{img_base64}");
        background-size: cover;
        background-position: center;
    }}
    .stApp::before {{
        content: "";
        position: fixed;
        top: 0; left: 0; right: 0; bottom: 0;
        background: rgba(0, 0, 0, 0.4);
        z-index: -1;
    }}
    h1 {{ text-align: center; color: white; font-size: 2.5em; }}
    </style>
    """,
    unsafe_allow_html=True
)

st.markdown("<h1 style='color: #42eff5;'>📄 Valecta AI - The Auditor</h1>", unsafe_allow_html=True)


if "companies" not in st.session_state:
    st.session_state.companies = load_companies()
if "policy_files" not in st.session_state:
    st.session_state.policy_files = []
if "evidence_files" not in st.session_state:
    st.session_state.evidence_files = []

# --- Sidebar Upload ---
# --- Temporary Upload Section (by buttons) ---
temp_folder = "./temp_uploads"
os.makedirs(temp_folder, exist_ok=True)

st.sidebar.markdown("### 📁 Upload Documents for Analysis")

# Upload policy files
uploaded_policy_files = st.sidebar.file_uploader(
    "📄 Upload Policy Files",
    type=["pdf", "docx"],
    accept_multiple_files=True,
    key="upload_policy_files"
)

# Upload evidence files
uploaded_evidence_files = st.sidebar.file_uploader(
    "📄 Upload Evidence Files",
    type=["pdf", "docx"],
    accept_multiple_files=True,
    key="upload_evidence_files"
)

# Initialize session state lists if not already present
if "temp_policy_paths" not in st.session_state:
    st.session_state.temp_policy_paths = []

if "temp_evidence_paths" not in st.session_state:
    st.session_state.temp_evidence_paths = []

# Track newly saved filenames to avoid re-saving after deletion
if "policy_uploaded_names" not in st.session_state:
    st.session_state.policy_uploaded_names = set()

if "evidence_uploaded_names" not in st.session_state:
    st.session_state.evidence_uploaded_names = set()

# Save uploaded policy files
# --- Save uploaded policy files (only if new & not deleted) ---
if uploaded_policy_files:
    for file in uploaded_policy_files:
        filename = f"policy_{file.name}"
        if filename in st.session_state.policy_uploaded_names:
            continue  # Already saved

        path = os.path.join(temp_folder, filename)
        with open(path, "wb") as f:
            f.write(file.getbuffer())

        st.session_state.temp_policy_paths.append(path)
        st.session_state.policy_uploaded_names.add(filename)  # ✅ Mark as saved

    st.sidebar.success(f"{len(uploaded_policy_files)} policy files uploaded.")


# --- Save uploaded evidence files (only if new & not deleted) ---
if uploaded_evidence_files:
    for file in uploaded_evidence_files:
        filename = f"evidence_{file.name}"
        if filename in st.session_state.evidence_uploaded_names:
            continue  # Already saved

        path = os.path.join(temp_folder, filename)
        with open(path, "wb") as f:
            f.write(file.getbuffer())

        st.session_state.temp_evidence_paths.append(path)
        st.session_state.evidence_uploaded_names.add(filename)  # ✅ Mark as saved

    st.sidebar.success(f"{len(uploaded_evidence_files)} evidence files uploaded.")


# --- Delete Uploaded Policy Files ---
if st.session_state.temp_policy_paths:
    st.sidebar.markdown("### 🗑️ Delete Uploaded Policy Files")
    for path in st.session_state.temp_policy_paths.copy():
        fname = os.path.basename(path)
        if st.sidebar.button(f"❌ Delete {fname}", key=f"del_policy_{fname}"):
            if os.path.exists(path):
                try:
                    os.remove(path)
                    st.session_state.temp_policy_paths.remove(path)
                    st.session_state.policy_uploaded_names.discard(fname)
                    st.sidebar.success(f"Deleted {fname}")
                except Exception as e:
                    st.sidebar.error(f"Error deleting {fname}: {e}")
            else:
                st.sidebar.warning(f"{fname} already removed.")


# --- Delete Uploaded Evidence Files ---
if st.session_state.temp_evidence_paths:
    st.sidebar.markdown("### 🗑️ Delete Uploaded Evidence Files")
    for path in st.session_state.temp_evidence_paths.copy():
        fname = os.path.basename(path)
        if st.sidebar.button(f"❌ Delete {fname}", key=f"del_evidence_{fname}"):
            if os.path.exists(path):
                try:
                    os.remove(path)
                    st.session_state.temp_evidence_paths.remove(path)
                    st.session_state.evidence_uploaded_names.discard(fname)
                    st.sidebar.success(f"Deleted {fname}")
                except Exception as e:
                    st.sidebar.error(f"Error deleting {fname}: {e}")
            else:
                st.sidebar.warning(f"{fname} already removed.")


# --- Optional: Delete All Uploaded Files ---
if st.sidebar.button("🧹 Delete All Uploaded Files"):
    for path in st.session_state.temp_policy_paths + st.session_state.temp_evidence_paths:
        try:
            os.remove(path)
        except:
            pass
    st.session_state.temp_policy_paths.clear()
    st.session_state.temp_evidence_paths.clear()
    st.session_state.policy_uploaded_names.clear()
    st.session_state.evidence_uploaded_names.clear()
    st.sidebar.success("All uploaded files deleted.")



# --- Company Info ---
st.markdown("<h3 style='color: #42eff5;'>🏢 Company Information</h3>", unsafe_allow_html=True)

st.markdown("""
<style>
/* Global label color override (e.g., Company Mode) */
label, .css-1n76uvr {
    color: #42eff5 !important;
    font-weight: 600 !important;
}

/* Radio button label styling */
div[data-testid="stRadio"] label {
    color: #42eff5 !important;
    font-weight: 500 !important;
    font-size: 1.05rem !important;
}

/* Dropdown text */
.css-16huue1, .css-1cpxqw2 {
    color: #42eff5 !important;
}

/* Dropdown options */
.css-1wa3eu0-placeholder {
    color: #42eff5 !important;
}

/* Dropdown arrows */
.css-1okebmr-indicatorSeparator {
    background-color: #42eff5 !important;
}
</style>
""", unsafe_allow_html=True)

st.markdown("""
<style>
/* Style the radio label (e.g. 'Company Mode') */
div[data-testid="stRadio"] > label {
    color: #42eff5 !important;
    font-size: 1.2rem !important;
    font-weight: 600 !important;
}

/* Style the radio options (e.g. 'Select Existing', 'Create New') */
div[data-testid="stRadio"] div[role="radiogroup"] label {
    color: #42eff5 !important;
    font-weight: 500 !important;
    font-size: 1.05rem !important;
}

/* Optional: change the accent color of radio inputs */
div[data-testid="stRadio"] input[type="radio"] {
    accent-color: #42eff5 !important;
}
</style>
""", unsafe_allow_html=True)

st.markdown("""
<style>
/* Multiselect tag (chip) background and text color */
.css-1r6slb0, .css-12jo7m5 {
    background-color: #42eff5 !important;
    color: black !important;
    font-weight: 500;
}

/* Multiselect X (close/delete) icon inside chip */
.css-12jo7m5 svg {
    fill: black !important;
}
</style>
""", unsafe_allow_html=True)

st.markdown("""
<style>
/* Make 'Company Mode' label bigger and bold */
div[data-testid="stRadio"] > label {
    color: #42eff5 !important;
    font-size: 1.3rem !important;
    font-weight: 700 !important;
}
</style>
""", unsafe_allow_html=True)


company_names = list(st.session_state.companies.keys())
company_mode = st.radio("Company Mode", ["Select Existing", "Create New"], horizontal=True)

selected_companies = []
if company_mode == "Create New":
    new_company_name = st.text_input("Enter new company name:")
    if new_company_name:
        if new_company_name not in st.session_state.companies:
            st.session_state.companies[new_company_name] = []
            save_companies(st.session_state.companies)
            st.rerun()
        selected_companies = [new_company_name]
else:
    selected_companies = st.multiselect("Select one or more companies", company_names)

if selected_companies:
    st.markdown(f"**Selected Companies:** {', '.join(selected_companies)}")
    all_contributors = set()
    for company in selected_companies:
        all_contributors.update(st.session_state.companies.get(company, []))
    selected_contributors = st.multiselect(
        "Contributors from all selected companies:",
        options=list(all_contributors),
        default=list(all_contributors),
        key="contributors_global"
    )

    new_contributor = st.text_input("Add a new contributor:")
    if st.button("➕ Add Contributor") and new_contributor:
        for company in selected_companies:
            if new_contributor not in st.session_state.companies[company]:
                st.session_state.companies[company].append(new_contributor)
        save_companies(st.session_state.companies)
        st.rerun()

st.markdown("<h3 style='color: #42eff5;'>Manage Companies & Contributors</h3>", unsafe_allow_html=True)

company_to_delete = st.selectbox("Delete a company:", company_names, key="delete_company")
if st.button("❌ Delete Company"):
    delete_company(st.session_state.companies, company_to_delete)
    st.success(f"Deleted company: {company_to_delete}")
    st.rerun()

if selected_companies:
    company_for_contrib = st.selectbox("Select company to delete contributor from:", selected_companies)
    contributors = st.session_state.companies.get(company_for_contrib, [])
    if contributors:
        contributor_to_delete = st.selectbox("Delete a contributor:", contributors, key="delete_contrib")
        if st.button("🗑️ Delete Contributor"):
            delete_contributor(st.session_state.companies, company_for_contrib, contributor_to_delete)
            st.success(f"Deleted contributor: {contributor_to_delete}")
            st.rerun()

# --- Analyze Button Logic ---
policy_files = st.session_state.get("temp_policy_paths", [])
evidence_files = st.session_state.get("temp_evidence_paths", [])

can_analyze = (
    policy_files and
    evidence_files and
    selected_companies and
    selected_contributors
)



if not can_analyze:
    st.warning("Please upload both policy and evidence files, and select company and contributors.")

# --- Analyze Button ---
if st.button("🚀 Analyze", type="primary", disabled=not can_analyze):
    status_box = st.empty()
    with st.spinner("📄 Extracting documents and analyzing..."):
        status_box.markdown("📄 Step 1/4: Extracting Policy and Evidence Text...")

        policy_text = read_files_by_path(policy_files)
        evidence_text = read_files_by_path(evidence_files)


        if sys.platform == "win32":
            asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

        try:
            status_box.markdown("🧠 Step 2/4: Analyzing Policies...")
            final_results = asyncio.run(run_all_clauses(policy_text, llm, clauses))
        except RuntimeError:
            loop = asyncio.get_event_loop()
            final_results = loop.run_until_complete(run_all_clauses(policy_text, llm, clauses))

        audit_df = pd.DataFrame(load_json_report(final_results))
        filtered_json = json.dumps(
            audit_df[["Control Id", "Clause", "Control Title", "Policy"]].to_dict(orient="records"), indent=2
        )

        status_box.markdown("🔍 Step 3/4: Analyzing Evidence...")
        evidence_result = evidence_chain.run(text=evidence_text, control_json=filtered_json)
        evidence_df = pd.DataFrame(load_json_report(evidence_result))
        merged_df = pd.merge(audit_df, evidence_df, on="Control Id", how="outer")
        merged_df['Evidence'] = merged_df['Evidence'].replace('', pd.NA).fillna('❌')
        merged_df.to_excel(os.path.join(output_folder, "analysis.xlsx"), index=False)

        doc = Document("./data/ISO 27001 - Valecta - Template - Report.docx")
        docx_text = "\n".join([para.text for para in doc.paragraphs if para.text.strip() != ""])
        metadata = f"Companies: {', '.join(selected_companies)}\nContributors: {', '.join(selected_contributors)}"
        metadata_json = [{"company": c, "contributors": st.session_state.companies[c]} for c in selected_companies]

        status_box.markdown("📄 Step 4/4: Generating Final Report...")
        summary_html = summary_chain.run(
            report=docx_text,
            assessment=merged_df.to_json(orient="records", indent=2),
            companies=metadata_json,
            date=datetime.today().strftime("%Y-%m-%d")
        )

        soup = BeautifulSoup(summary_html, 'html.parser')
        def image_to_base64_tag(image_path):
            with open(image_path, "rb") as img_file:
                img_base64 = base64.b64encode(img_file.read()).decode()
                return f'<img src="data:image/jpeg;base64,{img_base64}" style="width:150px;" />'

        img_html = image_to_base64_tag("data/Valecta_logo.jpg")

        html_content = f"""
        <html>
        <head>
            <style>
                @page {{
                    size: A4;
                    margin: 2cm;
                }}
                body {{
                    font-family: Arial, sans-serif;
                    font-size: 11pt;
                    line-height: 1.3;
                    margin: 0;
                    padding: 0;
                }}
                h1, h2, h3, h4 {{
                    font-weight: bold;
                    margin: 10px 0 5px 0;
                }}
                p {{
                    margin: 5px 0 5px 0;
                }}
                table {{
                    border-collapse: collapse;
                    width: 100%;
                    margin: 10px 0;
                }}
                th, td {{
                    border: 1px solid #ccc;
                    padding: 5px;
                    font-size: 10pt;
                }}
                img {{
                    width: 150px;
                    margin-bottom: 10px;
                }}
            </style>
        </head>
        <body>
            {img_html}
            {str(soup.body)}
        </body>
        </html>
        """



        # Convert HTML to PDF and save
        convert_html_to_pdf(html_content, "./outputs/summary.pdf")


        # soup = BeautifulSoup(summary_html, 'html.parser')
        # img_tag = soup.new_tag("img", src=f"file://{os.path.abspath('./data/Vlectra_logo.jpg')}", style="width:150px;")
        # soup.body.insert(0, img_tag)
        # HTML(string=str(soup)).write_pdf("./outputs/summary.pdf")
        


        with open(os.path.join(output_folder, "summary.html"), "w", encoding="utf-8") as f:
            f.write(metadata + summary_html)

        st.success("✅ Analysis Complete!")

# --- Download Section ---
st.markdown("<h3 style='color: #42eff5;'>📁 Download Output Files</h3>", unsafe_allow_html=True)
output_files = os.listdir(output_folder)

if output_files:
    for file_name in output_files:
        file_path = os.path.join(output_folder, file_name)
        with open(file_path, "rb") as file:
            st.download_button(
                label=f"📄 Download {file_name}",
                data=file,
                file_name=file_name,
                mime="application/octet-stream"
            )
else:
    st.info("No output files found yet.")
