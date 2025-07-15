import os
import streamlit as st
import pandas as pd
import shutil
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
from weasyprint import HTML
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

if "analysis_done" not in st.session_state:
    st.session_state.analysis_done = False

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
if "show_output_container" not in st.session_state:
    st.session_state.show_output_container = True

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

st.markdown("<h1 style='color: #000000;'>📄 Valecta AI - The Auditor</h1>", unsafe_allow_html=True)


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
    "**📄 Upload Policy Files**",
    type=["pdf", "docx"],
    accept_multiple_files=True,
    key="upload_policy_files"
)

# Upload evidence files
uploaded_evidence_files = st.sidebar.file_uploader(
    "**📄 Upload Evidence Files**",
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

    st.session_state.analysis_done = False  # 🚨 Reset download visibility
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

    st.session_state.analysis_done = False  # 🚨 Reset download visibility
    st.sidebar.success(f"{len(uploaded_evidence_files)} evidence files uploaded.")


# --- Optional: Delete All Uploaded Files ---
if st.sidebar.button("**🧹 Delete All Uploaded Files**"):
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
st.markdown("<h3 style='color: #000000;'>🏢 Company Setup</h3>", unsafe_allow_html=True)

# Existing company list
company_names = list(st.session_state.companies.keys())

# === Target company selection ===
st.markdown('<span style="color:black; font-weight:bold;">🎯 Select Target Company (Primary Audited Entity):</span>', unsafe_allow_html=True)
target_company = st.selectbox("", company_names, key="target_company")

# === Supporting companies selection ===
st.markdown('<span style="color:black; font-weight:bold;">🎯 Select Supporting Companies (Partners, Implementers, etc):</span>', unsafe_allow_html=True)
supporting_companies = st.multiselect(
    "",
    [c for c in company_names if c != target_company],
    key="supporting_companies"
)

all_selected_companies = [target_company] + supporting_companies

# === Add new company ===

st.markdown('<span style="color:black; font-weight:bold;">➕ Add New Company:</span>', unsafe_allow_html=True)
new_company_name = st.text_input("", key="new_company_input")

if st.button("**Add Company**") and new_company_name:
    if new_company_name not in st.session_state.companies:
        st.session_state.companies[new_company_name] = []
        save_companies(st.session_state.companies)
        st.success(f"✅ Company '{new_company_name}' added.")
        st.rerun()
    else:
        st.warning("⚠️ Company already exists.")

# === Select company for contributor addition ===
st.markdown('<span style="color:black; font-weight:bold;">🏢 Select Company to Add Contributor To:</span>', unsafe_allow_html=True)
company_for_contributor = st.selectbox("", [target_company] + supporting_companies, key="company_contrib_add")


st.markdown('<span style="color:black; font-weight:bold;">➕ Contributor Name:</span>', unsafe_allow_html=True)
new_contributor_name = st.text_input("", key="contributor_name_input")

if st.button("**Add Contributor**"):
    if new_contributor_name:
        if company_for_contributor not in st.session_state.companies:
            st.session_state.companies[company_for_contributor] = []

        if new_contributor_name not in st.session_state.companies[company_for_contributor]:
            st.session_state.companies[company_for_contributor].append(new_contributor_name)
            save_companies(st.session_state.companies)
            st.success(f"✅ Added contributor '{new_contributor_name}' to {company_for_contributor}")
            st.rerun()
        else:
            st.info(f"ℹ️ Contributor '{new_contributor_name}' already in {company_for_contributor}")

# === Show contributors per selected company ===
def display_contributors(company):
    contribs = st.session_state.companies.get(company, [])
    st.markdown(f"**👥 {company} Contributors:** {', '.join(contribs) if contribs else 'None'}")

display_contributors(target_company)
for comp in supporting_companies:
    display_contributors(comp)

# === Contributor deletion ===
st.markdown("<h4 style='color: #000000;'>🗑️ Manage Contributors</h4>", unsafe_allow_html=True)

st.markdown('<span style="color:black; font-weight:bold;">🏢 Select Company to Manage Contributors:</span>', unsafe_allow_html=True)
company_to_remove_contrib = st.selectbox(
    "",
    [target_company] + supporting_companies,
    key="company_remove_contrib"
)


contributors_for_removal = st.session_state.companies.get(company_to_remove_contrib, [])
if contributors_for_removal:
    st.markdown('<span style="color:black; font-weight:bold;">👤 Select Contributor to Delete:</span>', unsafe_allow_html=True)
    contrib_to_delete = st.selectbox("", contributors_for_removal, key="contributor_to_delete")

    if st.button("**🗑️ Delete Contributor**"):
        delete_contributor(st.session_state.companies, company_to_remove_contrib, contrib_to_delete)
        save_companies(st.session_state.companies)
        st.success(f"✅ Deleted '{contrib_to_delete}' from {company_to_remove_contrib}")
        st.rerun()

# === Company Deletion ===
st.markdown("<h4 style='color: #000000;'>❌ Delete Company</h4>", unsafe_allow_html=True)

st.markdown('<span style="color:black; font-weight:bold;">🏢 Select Company to Delete:</span>', unsafe_allow_html=True)
company_to_delete = st.selectbox("", company_names, key="company_to_delete")

if st.button("**Delete Company**"):
    delete_company(st.session_state.companies, company_to_delete)
    save_companies(st.session_state.companies)
    st.success(f"✅ Deleted company '{company_to_delete}'")
    st.rerun()


# --- Analyze Button Logic ---
policy_files = st.session_state.get("temp_policy_paths", [])
evidence_files = st.session_state.get("temp_evidence_paths", [])

can_analyze = (
    policy_files
    and evidence_files
    and target_company
    and st.session_state.companies.get(target_company, [])
)



if not can_analyze:
    st.warning("Please upload both policy and evidence files, and select company and contributors.")

# --- Analyze Button ---
if st.button("🚀 Analyze", type="primary", disabled=not can_analyze):
    st.session_state.analysis_done = False
    st.session_state.show_output_container = False  # ⛔ Hide output container immediately
    st.session_state.analysis_done = False
    shutil.rmtree(output_folder, ignore_errors=True)
    os.makedirs(output_folder, exist_ok=True)
            
    status_box = st.empty()
    with st.spinner("**📄 Extracting documents and analyzing...**"):
        status_box.markdown("**📄 Step 1/4: Extracting Policy and Evidence Text...**")

        policy_text = read_files_by_path(policy_files)
        evidence_text = read_files_by_path(evidence_files)


        if sys.platform == "win32":
            asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

        try:
            status_box.markdown("**🧠 Step 2/4: Analyzing Policies...**")
            final_results = asyncio.run(run_all_clauses(policy_text, llm, clauses))
        except RuntimeError:
            loop = asyncio.get_event_loop()
            final_results = loop.run_until_complete(run_all_clauses(policy_text, llm, clauses))

        audit_df = pd.DataFrame(load_json_report(final_results))
        filtered_json = json.dumps(
            audit_df[["Control Id", "Clause", "Control Title", "Policy"]].to_dict(orient="records"), indent=2
        )

        status_box.markdown("**🔍 Step 3/4: Analyzing Evidence...**")
        evidence_result = evidence_chain.run(text=evidence_text, control_json=filtered_json)
        evidence_df = pd.DataFrame(load_json_report(evidence_result))
        merged_df = pd.merge(audit_df, evidence_df, on="Control Id", how="outer")
        merged_df['Evidence'] = merged_df['Evidence'].replace('', pd.NA).fillna('❌')
        merged_df.to_excel(os.path.join(output_folder, "analysis.xlsx"), index=False)

        doc = Document("./data/ISO 27001 - Valecta - Template - Report.docx")
        docx_text = "\n".join([para.text for para in doc.paragraphs if para.text.strip() != ""])
        # Get contributors for each selected company
        metadata_json = [
            {"company": c, "contributors": st.session_state.companies.get(c, [])}
            for c in all_selected_companies
        ]

        # Create a readable metadata string (for optional saving in .html)
        metadata = "Companies & Contributors:\n" + "\n".join(
            [f"- {c}: {', '.join(st.session_state.companies.get(c, []))}" for c in all_selected_companies]
        )



        status_box.markdown("**📄 Step 4/4: Generating Final Report...**")
        target_company = all_selected_companies[0]  # First one selected is treated as main
        supporting_companies = all_selected_companies[1:]

        summary_html = summary_chain.run(
            report=docx_text,
            assessment=merged_df.to_json(orient="records", indent=2),
            target_company={
                "company": target_company,
                "contributors": st.session_state.companies.get(target_company, [])
            },
            supporting_companies=[
                {"company": comp, "contributors": st.session_state.companies.get(comp, [])}
                for comp in supporting_companies
            ],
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



        # # Convert HTML to PDF and save
        # convert_html_to_pdf(html_content, "./outputs/summary.pdf")


        soup = BeautifulSoup(summary_html, 'html.parser')
        img_tag = soup.new_tag("img", src=f"file://{os.path.abspath('./data/Vlectra_logo.jpg')}", style="width:150px;")
        soup.body.insert(0, img_tag)
        HTML(string=str(soup)).write_pdf("./outputs/summary.pdf")
        


        with open(os.path.join(output_folder, "summary.html"), "w", encoding="utf-8") as f:
            f.write(metadata + summary_html)

        st.success("✅ Analysis Complete!")
        st.session_state.analysis_done = True  # enable download buttons
        st.session_state.show_output_container = True  # ✅ Show output container again


    # --- Download Section ---
    # st.markdown("<h3 style='color: #000000;'>📁 Download Output Files</h3>", unsafe_allow_html=True)

# === OUTPUT FILES CONTAINER ===
with st.container():
    if st.session_state.show_output_container:
        st.markdown("<h3 style='color: #000000;'>📁 Download Output Files</h3>", unsafe_allow_html=True)
        output_files = sorted(os.listdir(output_folder))

        if not output_files:
            st.info("No output files available yet.")
        else:
            for fname in output_files:
                fpath = os.path.join(output_folder, fname)
                with open(fpath, "rb") as f:
                    st.download_button(
                        label=f"📄 Download {fname}",
                        data=f,
                        file_name=fname,
                        mime="application/octet-stream"
                    )