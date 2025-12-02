"""
Streamlit entrypoint for the Valecta AI Auditor.

The script is intentionally structured into small, documented helpers to keep UI
logic, file handling, and model orchestration easy to maintain.
"""

from __future__ import annotations

import asyncio
import base64
import io
import json
import logging
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Iterable, List, Dict, Optional, Any

import nest_asyncio
import pandas as pd
import streamlit as st
from bs4 import BeautifulSoup
from weasyprint import HTML
from docx import Document

from chains.evidence_chain import analyze_evidence
from chains.summary_report_chain import get_summary
from src.config import PATHS, SETTINGS
from utils.company_utils import (
    delete_company,
    delete_contributor,
    load_companies,
    save_companies,
)
from utils.file_utils import get_controls, read_files_by_path, read_files_from_s3_with_cache
from sentry_sdk import capture_exception

from utils.auth import require_google_login
from utils.llm_utils import run_all_clauses
from utils.monitoring import init_observability
from utils.report_utils import load_json_report
from utils.security import sanitize_filename
from utils.s3_utils import (
    delete_project_keys,
    download_key_to_tempfile,
    generate_download_url,
    list_project_files,
    s3_enabled,
    upload_project_fileobj,
)
from utils.translation import translate_to_english
from utils.llm_factory import create_llm
from utils.i18n import t, set_language, get_language, refresh_translations, clear_cache

ALLOWED_EXTENSIONS = {".pdf", ".docx"}


nest_asyncio.apply()
st.set_page_config(page_title="Valecta AI Auditor", layout="wide")

LOGGER = logging.getLogger(__name__)


def configure_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )


def load_controls_dataframe() -> pd.DataFrame:
    """Read the ISO controls list as a DataFrame."""
    return pd.read_json(PATHS.controls_file)


def ensure_directories() -> None:
    """Create all required directories if they do not already exist."""
    PATHS.output_dir.mkdir(parents=True, exist_ok=True)




def initialize_session_state() -> None:
    defaults = {
        "analysis_done": False,
        "analysis_running": False,  # Track if analysis is currently running
        "show_output_container": True,
        "companies": load_companies(),
        "policy_uploaded_names": set(),
        "evidence_uploaded_names": set(),
        "selected_policy_files": set(),  # S3 keys of selected policy files
        "selected_evidence_files": set(),  # S3 keys of selected evidence files
        "wizard_step": 1,  # Current wizard step (1-5)
    }
    for key, value in defaults.items():
        st.session_state.setdefault(key, value)


def to_base64_image(path: Path) -> str:
    """Base64 encode an image for inline CSS usage."""
    with path.open("rb") as img_file:
        return base64.b64encode(img_file.read()).decode()


def render_wizard_progress(current_step: int) -> None:
    """Render wizard progress indicator with steps."""
    steps = [
        {"num": 1, "icon": "🏢", "label": t("wizard.step1", default="Company Setup")},
        {"num": 2, "icon": "👥", "label": t("wizard.step2", default="Contributors")},
        {"num": 3, "icon": "📁", "label": t("wizard.step3", default="Manage Files")},
        {"num": 4, "icon": "🚀", "label": t("wizard.step4", default="Run Analysis")},
        {"num": 5, "icon": "📥", "label": t("wizard.step5", default="Download Results")},
    ]
    
    st.markdown(
        """
        <style>
        .wizard-container {
            background: white;
            padding: 1.5rem;
            border-radius: 12px;
            margin-bottom: 2rem;
            box-shadow: 0 2px 4px rgba(0, 0, 0, 0.1);
        }
        .wizard-steps {
            display: flex;
            justify-content: space-between;
            align-items: center;
            position: relative;
        }
        .wizard-step {
            flex: 1;
            text-align: center;
            position: relative;
            z-index: 2;
        }
        .step-circle {
            width: 50px;
            height: 50px;
            border-radius: 50%;
            display: flex;
            align-items: center;
            justify-content: center;
            margin: 0 auto 0.5rem;
            font-size: 1.5rem;
            font-weight: 600;
            transition: all 0.3s ease;
        }
        .step-active .step-circle {
            background: #3b82f6;
            color: white;
            box-shadow: 0 4px 8px rgba(59, 130, 246, 0.3);
        }
        .step-completed .step-circle {
            background: #10b981;
            color: white;
        }
        .step-pending .step-circle {
            background: #e5e7eb;
            color: #9ca3af;
        }
        .step-label {
            font-size: 0.875rem;
            font-weight: 500;
            color: #6b7280;
        }
        .step-active .step-label {
            color: #1f2937;
            font-weight: 600;
        }
        .wizard-connector {
            position: absolute;
            top: 25px;
            left: 0;
            right: 0;
            height: 2px;
            background: #e5e7eb;
            z-index: 1;
        }
        .wizard-progress {
            position: absolute;
            top: 25px;
            left: 0;
            height: 2px;
            background: #10b981;
            z-index: 1;
            transition: width 0.3s ease;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )
    
    progress_width = ((current_step - 1) / (len(steps) - 1)) * 100 if len(steps) > 1 else 0
    
    steps_html_parts = []
    for step in steps:
        if step['num'] == current_step:
            step_class = "step-active"
        elif step['num'] < current_step:
            step_class = "step-completed"
        else:
            step_class = "step-pending"
        
        steps_html_parts.append(
            f'<div class="wizard-step {step_class}">'
            f'<div class="step-circle">{step["icon"]}</div>'
            f'<div class="step-label">{step["label"]}</div>'
            f'</div>'
        )
    
    steps_html = "".join(steps_html_parts)
    
    st.markdown(
        f'<div class="wizard-container">'
        f'<div class="wizard-steps">'
        f'<div class="wizard-connector"></div>'
        f'<div class="wizard-progress" style="width: {progress_width}%;"></div>'
        f'{steps_html}'
        f'</div>'
        f'</div>',
        unsafe_allow_html=True,
    )


def render_loading_overlay() -> None:
    """Render a loading overlay that blocks interactions during analysis."""
    if st.session_state.get("analysis_running", False):
        st.markdown("""
        <style>
        .loading-overlay {
            position: fixed;
            top: 0;
            left: 0;
            right: 0;
            bottom: 0;
            background: rgba(0, 0, 0, 0.7);
            z-index: 9999;
            display: flex;
            align-items: center;
            justify-content: center;
            backdrop-filter: blur(4px);
        }
        .loading-content {
            background: white;
            padding: 3rem;
            border-radius: 16px;
            text-align: center;
            box-shadow: 0 20px 60px rgba(0, 0, 0, 0.3);
            max-width: 500px;
            animation: slideIn 0.3s ease-out;
        }
        @keyframes slideIn {
            from { transform: translateY(-20px); opacity: 0; }
            to { transform: translateY(0); opacity: 1; }
        }
        .loading-spinner {
            width: 60px;
            height: 60px;
            border: 5px solid #e5e7eb;
            border-top-color: #3b82f6;
            border-radius: 50%;
            animation: spin 1s linear infinite;
            margin: 0 auto 1.5rem;
        }
        @keyframes spin {
            to { transform: rotate(360deg); }
        }
        .loading-text {
            font-size: 1.25rem;
            font-weight: 600;
            color: #1f2937;
            margin-bottom: 0.5rem;
        }
        .loading-subtext {
            color: #6b7280;
            font-size: 0.875rem;
        }
        </style>
        <div class="loading-overlay">
            <div class="loading-content">
                <div class="loading-spinner"></div>
                <div class="loading-text">🔄 Analysis in Progress</div>
                <div class="loading-subtext">Please wait while we analyze your documents...</div>
            </div>
        </div>
        """, unsafe_allow_html=True)


def render_background() -> None:
    """Render modern, user-friendly styling and layout."""
    img_base64 = to_base64_image(PATHS.branding_image)
    st.markdown(
        f"""
        <style>
        /* Fixed top scrollbar */
        .fixed-top-scrollbar {{
            position: fixed;
            top: 0;
            left: 0;
            right: 0;
            width: 100%;
            max-height: 200px;
            background: rgba(255, 255, 255, 0.98);
            border-bottom: 2px solid #e5e7eb;
            box-shadow: 0 2px 8px rgba(0, 0, 0, 0.1);
            z-index: 1000;
            overflow-y: auto;
            overflow-x: hidden;
            padding: 1rem 1.5rem;
            display: flex;
            flex-direction: row;
            align-items: center;
            justify-content: flex-end;
            gap: 1rem;
        }}
        .fixed-top-scrollbar::-webkit-scrollbar {{
            height: 8px;
        }}
        .fixed-top-scrollbar::-webkit-scrollbar-track {{
            background: #f1f1f1;
            border-radius: 4px;
        }}
        .fixed-top-scrollbar::-webkit-scrollbar-thumb {{
            background: #888;
            border-radius: 4px;
        }}
        .fixed-top-scrollbar::-webkit-scrollbar-thumb:hover {{
            background: #555;
        }}
        .language-switcher-container {{
            display: flex;
            align-items: center;
            gap: 0.75rem;
            width: 100%;
            justify-content: flex-end;
        }}
        .language-switcher-container h3 {{
            color: #1f2937;
            font-size: 0.875rem;
            font-weight: 600;
            margin: 0;
        }}
        /* Position Streamlit selectbox in the fixed top container */
        .fixed-top-scrollbar + * [data-testid="stSelectbox"],
        .fixed-top-scrollbar ~ * [data-testid="stSelectbox"] {{
            position: fixed !important;
            top: 20px !important;
            right: 20px !important;
            z-index: 1001 !important;
            width: 200px !important;
            background: white !important;
            padding: 0.5rem !important;
            border-radius: 6px !important;
            box-shadow: 0 2px 8px rgba(0, 0, 0, 0.1) !important;
        }}
        /* Adjust main content to account for fixed top scrollbar */
        main .block-container {{
            padding-top: 80px !important;
        }}
        </style>
        """,
        unsafe_allow_html=True,
    )
    st.markdown(
        f"""
        <style>
        /* Main App Styling */
        .stApp {{
            background: #f8fafc;
        }}
        
        /* Header Styling */
        .main-header {{
            background: rgba(255, 255, 255, 0.95);
            padding: 1.5rem 2rem;
            border-radius: 12px;
            margin-bottom: 2rem;
            box-shadow: 0 4px 6px rgba(0, 0, 0, 0.1);
            text-align: center;
        }}
        
        .main-header h1 {{
            color: #1f2937;
            font-size: 2.5rem;
            font-weight: 700;
            margin: 0;
        }}
        
        .main-header p {{
            color: #6b7280;
            font-size: 1.1rem;
            margin: 0.5rem 0 0 0;
        }}
        
        /* Card Styling */
        .info-card {{
            background: rgba(255, 255, 255, 0.95);
            padding: 1.5rem;
            border-radius: 12px;
            margin: 1rem 0;
            box-shadow: 0 2px 4px rgba(0, 0, 0, 0.1);
            border-left: 4px solid #3b82f6;
        }}
        
        .success-card {{
            background: rgba(255, 255, 255, 0.95);
            padding: 1.5rem;
            border-radius: 12px;
            margin: 1rem 0;
            box-shadow: 0 2px 4px rgba(0, 0, 0, 0.1);
            border-left: 4px solid #10b981;
        }}
        
        .warning-card {{
            background: rgba(255, 255, 255, 0.95);
            padding: 1.5rem;
            border-radius: 12px;
            margin: 1rem 0;
            box-shadow: 0 2px 4px rgba(0, 0, 0, 0.1);
            border-left: 4px solid #f59e0b;
        }}
        
        /* Section Headers */
        .section-header {{
            color: #1f2937;
            font-size: 1.5rem;
            font-weight: 600;
            margin: 1.5rem 0 1rem 0;
            padding-bottom: 0.5rem;
            border-bottom: 2px solid #e5e7eb;
        }}
        
        /* Button Improvements */
        .stButton > button {{
            border-radius: 8px;
            font-weight: 600;
            transition: all 0.3s ease;
        }}
        
        .stButton > button:hover {{
            transform: translateY(-2px);
            box-shadow: 0 4px 8px rgba(0, 0, 0, 0.2);
        }}
        
        /* Sidebar Improvements */
        .css-1d391kg {{
            background: rgba(255, 255, 255, 0.98);
        }}
        
        /* File Item Styling */
        .file-item {{
            background: #f9fafb;
            padding: 1rem;
            border-radius: 8px;
            margin: 0.5rem 0;
            border: 1px solid #e5e7eb;
            transition: all 0.2s ease;
        }}
        
        .file-item:hover {{
            background: #f3f4f6;
            border-color: #3b82f6;
        }}
        
        /* Progress Bar Styling */
        .stProgress > div > div > div {{
            background: #3b82f6;
        }}
        
        /* Metric Cards */
        .metric-card {{
            background: white;
            padding: 1rem;
            border-radius: 8px;
            text-align: center;
            box-shadow: 0 2px 4px rgba(0, 0, 0, 0.1);
        }}
        
        /* Better spacing */
        .main-container {{
            max-width: 1200px;
            margin: 0 auto;
            padding: 1rem;
        }}
        
        /* Status badges */
        .status-badge {{
            display: inline-block;
            padding: 0.25rem 0.75rem;
            border-radius: 12px;
            font-size: 0.875rem;
            font-weight: 600;
        }}
        
        .status-success {{
            background: #d1fae5;
            color: #065f46;
        }}
        
        .status-warning {{
            background: #fef3c7;
            color: #92400e;
        }}
        
        .status-info {{
            background: #dbeafe;
            color: #1e40af;
        }}
        </style>
        """,
        unsafe_allow_html=True,
    )


def delete_project_storage(project: str) -> None:
    if not s3_enabled():
        return
    files = list_project_files(project)
    keys = [f.key for f in files]
    delete_project_keys(keys)
    reset_upload_flags(project)


def reset_upload_flags(project: str) -> None:
    prefix = f"{project}:"
    st.session_state["policy_uploaded_names"] = {
        name for name in st.session_state["policy_uploaded_names"] if not name.startswith(prefix)
    }
    st.session_state["evidence_uploaded_names"] = {
        name for name in st.session_state["evidence_uploaded_names"] if not name.startswith(prefix)
    }


def fetch_project_file_keys(project: str) -> tuple[List[str], List[str]]:
    """Fetch all file keys for a project."""
    files = list_project_files(project) if s3_enabled() else []
    policy_keys = [f.key for f in files if f.category == "policy"]
    evidence_keys = [f.key for f in files if f.category == "evidence"]
    return policy_keys, evidence_keys


def get_selected_file_keys(project: str) -> tuple[List[str], List[str]]:
    """Get selected file keys for analysis, or all files if none selected."""
    all_policy_keys, all_evidence_keys = fetch_project_file_keys(project)
    
    # Get selected files from session state
    selected_policy = st.session_state.get("selected_policy_files", set())
    selected_evidence = st.session_state.get("selected_evidence_files", set())
    
    # Filter to only selected files, or use all if none selected
    policy_keys = [k for k in all_policy_keys if k in selected_policy] if selected_policy else all_policy_keys
    evidence_keys = [k for k in all_evidence_keys if k in selected_evidence] if selected_evidence else all_evidence_keys
    
    return policy_keys, evidence_keys


def render_file_management(project: str) -> None:
    """Render file management UI with selection checkboxes and delete buttons."""
    if not s3_enabled():
        st.markdown(
            '<div class="warning-card">'
            '<strong>⚠️ S3 Not Configured</strong><br>'
            '<span style="color: #6b7280;">File management requires S3 to be configured. Please set up your AWS credentials.</span>'
            '</div>',
            unsafe_allow_html=True,
        )
        return
    
    files = list_project_files(project)
    if not files:
        st.markdown(
            '<div class="info-card">'
            '<h4 style="margin-top: 0; color: #1f2937;">📁 No Files Yet</h4>'
            '<p style="color: #6b7280; margin: 0;">Upload policy and evidence files using the sidebar to get started.</p>'
            '</div>',
            unsafe_allow_html=True,
        )
        return
    
    st.markdown(f'<div class="section-header">📁 {t("section.manage_files", default="Manage Project Files")}</div>', unsafe_allow_html=True)
    st.markdown(
        f'<p style="color: #6b7280; margin-bottom: 1.5rem;">{t("section.manage_files_desc", default="Select files to include in your analysis or delete files you no longer need.")}</p>',
        unsafe_allow_html=True,
    )
    
    # Initialize selected files if not set
    if "selected_policy_files" not in st.session_state:
        st.session_state.selected_policy_files = set()
    if "selected_evidence_files" not in st.session_state:
        st.session_state.selected_evidence_files = set()
    
    # Separate files by category
    policy_files = [f for f in files if f.category == "policy"]
    evidence_files = [f for f in files if f.category == "evidence"]
    
    # Policy files section
    if policy_files:
        st.markdown(
            f'<div style="margin: 1rem 0;"><strong style="color: #1f2937; font-size: 1.1rem;">📄 {t("label.policy_files", default="Policy Files")} ({len(policy_files)})</strong></div>',
            unsafe_allow_html=True,
        )
        for file in policy_files:
            with st.container():
                col1, col2, col3, col4 = st.columns([4, 1, 1, 1])
                is_selected = file.key in st.session_state.selected_policy_files
                checkbox_key = f"policy_select_{file.key}"
                
                with col1:
                    # Create checkbox - Streamlit will use session state value if exists, otherwise use is_selected
                    selected = st.checkbox(
                        f"**{file.filename}**",
                        value=is_selected,
                        key=checkbox_key,
                    )
                    # Sync selected files sets with checkbox state
                    if selected and file.key not in st.session_state.selected_policy_files:
                        st.session_state.selected_policy_files.add(file.key)
                    elif not selected and file.key in st.session_state.selected_policy_files:
                        st.session_state.selected_policy_files.discard(file.key)
                    st.caption(f"📊 {file.size / 1024:.1f} KB • 📅 {file.last_modified}")
                
                with col2:
                    download_url = generate_download_url(file.key)
                    if download_url:
                        st.markdown(
                            f'<a href="{download_url}" target="_blank" style="text-decoration: none; color: #3b82f6;">⬇️</a>',
                            unsafe_allow_html=True,
                        )
                
                with col3:
                    if st.button("🗑️", key=f"delete_policy_{file.key}", use_container_width=True, help=t("help.delete_file", default="Delete this file")):
                        delete_project_keys([file.key])
                        st.session_state.selected_policy_files.discard(file.key)
                        st.success(t("message.file_deleted", default="✅ Deleted {filename}", filename=file.filename))
                        st.rerun()
                
                with col4:
                    if is_selected:
                        st.markdown('<span class="status-badge status-success">Selected</span>', unsafe_allow_html=True)
                st.divider()
    
    # Evidence files section
    if evidence_files:
        st.markdown(
            f'<div style="margin: 1.5rem 0 1rem 0;"><strong style="color: #1f2937; font-size: 1.1rem;">📋 Evidence Files ({len(evidence_files)})</strong></div>',
            unsafe_allow_html=True,
        )
        for file in evidence_files:
            with st.container():
                col1, col2, col3, col4 = st.columns([4, 1, 1, 1])
                is_selected = file.key in st.session_state.selected_evidence_files
                checkbox_key = f"evidence_select_{file.key}"
                
                with col1:
                    # Create checkbox - Streamlit will use session state value if exists, otherwise use is_selected
                    selected = st.checkbox(
                        f"**{file.filename}**",
                        value=is_selected,
                        key=checkbox_key,
                    )
                    # Sync selected files sets with checkbox state
                    if selected and file.key not in st.session_state.selected_evidence_files:
                        st.session_state.selected_evidence_files.add(file.key)
                    elif not selected and file.key in st.session_state.selected_evidence_files:
                        st.session_state.selected_evidence_files.discard(file.key)
                    st.caption(f"📊 {file.size / 1024:.1f} KB • 📅 {file.last_modified}")
                
                with col2:
                    download_url = generate_download_url(file.key)
                    if download_url:
                        st.markdown(
                            f'<a href="{download_url}" target="_blank" style="text-decoration: none; color: #3b82f6;">⬇️</a>',
                            unsafe_allow_html=True,
                        )
                
                with col3:
                    if st.button("🗑️", key=f"delete_evidence_{file.key}", use_container_width=True, help=t("help.delete_file", default="Delete this file")):
                        delete_project_keys([file.key])
                        st.session_state.selected_evidence_files.discard(file.key)
                        st.success(t("message.file_deleted", default="✅ Deleted {filename}", filename=file.filename))
                        st.rerun()
                
                with col4:
                    if is_selected:
                        st.markdown('<span class="status-badge status-success">Selected</span>', unsafe_allow_html=True)
                st.divider()
    
    # Select all / Deselect all buttons
    if policy_files or evidence_files:
        col1, col2, col3 = st.columns([2, 2, 4])
        with col1:
            if st.button(t("button.select_all", default="✅ Select All"), use_container_width=True, help=t("help.select_all", default="Select all files for analysis"), key="select_all_files_btn"):
                # Update policy files
                for file in policy_files:
                    st.session_state.selected_policy_files.add(file.key)
                # Update evidence files
                for file in evidence_files:
                    st.session_state.selected_evidence_files.add(file.key)
                # Clear checkbox widget states to force them to re-read from selected files sets
                for file in policy_files:
                    checkbox_key = f"policy_select_{file.key}"
                    if checkbox_key in st.session_state:
                        del st.session_state[checkbox_key]
                for file in evidence_files:
                    checkbox_key = f"evidence_select_{file.key}"
                    if checkbox_key in st.session_state:
                        del st.session_state[checkbox_key]
                st.rerun()
        with col2:
            if st.button(t("button.deselect_all", default="❌ Deselect All"), use_container_width=True, help=t("help.deselect_all", default="Deselect all files"), key="deselect_all_files_btn"):
                # Clear policy files
                st.session_state.selected_policy_files.clear()
                # Clear evidence files
                st.session_state.selected_evidence_files.clear()
                # Clear checkbox widget states to force them to re-read from selected files sets
                for file in policy_files:
                    checkbox_key = f"policy_select_{file.key}"
                    if checkbox_key in st.session_state:
                        del st.session_state[checkbox_key]
                for file in evidence_files:
                    checkbox_key = f"evidence_select_{file.key}"
                    if checkbox_key in st.session_state:
                        del st.session_state[checkbox_key]
                st.rerun()
        
        # Show summary with better styling
        selected_policy_count = len([k for k in fetch_project_file_keys(project)[0] if k in st.session_state.selected_policy_files])
        selected_evidence_count = len([k for k in fetch_project_file_keys(project)[1] if k in st.session_state.selected_evidence_files])
        
        if selected_policy_count > 0 or selected_evidence_count > 0:
            st.markdown(
                f'<div class="success-card">'
                f'<strong style="color: #1f2937;">📊 Selection Summary</strong><br>'
                f'<span style="color: #6b7280;">✅ {selected_policy_count} policy file(s) • ✅ {selected_evidence_count} evidence file(s) ready for analysis</span>'
                f'</div>',
                unsafe_allow_html=True,
            )
        else:
            st.markdown(
                '<div class="warning-card">'
                '<strong>⚠️ No Files Selected</strong><br>'
                '<span style="color: #6b7280;">Please select at least one policy file and one evidence file to run analysis.</span>'
                '</div>',
                unsafe_allow_html=True,
            )


def download_keys_to_temp(keys: List[str]) -> List[str]:
    paths = []
    for key in keys:
        path = download_key_to_tempfile(key)
        if path:
            paths.append(path)
    return paths


def cleanup_temp_files(paths: List[str]) -> None:
    for path in paths:
        try:
            Path(path).unlink(missing_ok=True)
        except OSError:
            continue


def handle_uploads(active_project: Optional[str]) -> None:
    """Allow users to upload policy/evidence files and persist their locations."""
    st.sidebar.markdown("### 📁 Upload Documents")
    st.sidebar.markdown(
        '<p style="font-size: 0.875rem; color: #6b7280; margin-bottom: 1rem;">Upload your policy and evidence documents (PDF or DOCX)</p>',
        unsafe_allow_html=True,
    )
    
    if not s3_enabled():
        st.sidebar.error("⚠️ S3 not configured. Please configure AWS credentials to enable uploads.")
        return
    if not active_project:
        st.sidebar.info("ℹ️ Select a company on the main page before uploading files.")
        return

    st.sidebar.markdown("**📄 Policy Files**")
    st.sidebar.caption("Upload policy documents, procedures, and guidelines")
    uploaded_policy_files = st.sidebar.file_uploader(
        "Upload policy files",
        type=["pdf", "docx"],
        accept_multiple_files=True,
        key="upload_policy_files",
        label_visibility="collapsed",
        help="Select one or more PDF or DOCX files containing your policies",
    )
    
    st.sidebar.markdown("**📋 Evidence Files**")
    st.sidebar.caption("Upload evidence documents, screenshots, and proof of implementation")
    uploaded_evidence_files = st.sidebar.file_uploader(
        "Upload evidence files",
        type=["pdf", "docx"],
        accept_multiple_files=True,
        key="upload_evidence_files",
        label_visibility="collapsed",
        help="Select one or more PDF or DOCX files containing evidence of compliance",
    )

    def _save_uploads(files, prefix, name_key):
        saved_count = 0
        for file in files or []:
            if file.size and file.size > SETTINGS.max_upload_bytes:
                mb_limit = SETTINGS.max_upload_bytes / (1024 * 1024)
                st.sidebar.warning(f"{file.name} exceeds the {mb_limit:.0f} MB upload limit.")
                continue
            if file.type and file.type not in SETTINGS.allowed_mime_types:
                st.sidebar.warning(f"{file.name} has unsupported MIME type '{file.type}'.")
                continue
            ext = Path(file.name).suffix.lower()
            if ext not in ALLOWED_EXTENSIONS:
                st.sidebar.warning(f"{file.name} must be a PDF or DOCX.")
                continue
            filename = sanitize_filename(file.name, prefix)
            unique_name = f"{active_project}:{filename}" if active_project else filename
            if unique_name in st.session_state[name_key]:
                continue
            if not active_project:
                st.sidebar.warning("No project selected; upload skipped.")
                continue
            if not s3_enabled():
                st.sidebar.error("S3 is not configured; unable to store uploads.")
                break
            buffer = io.BytesIO(file.getbuffer())
            buffer.seek(0)
            key = upload_project_fileobj(active_project, prefix, buffer, filename)
            buffer.close()
            if not key:
                st.sidebar.error(f"Failed to upload {file.name} to S3.")
                continue
            st.session_state[name_key].add(unique_name)
            # Automatically select newly uploaded files
            if prefix == "policy":
                st.session_state.selected_policy_files.add(key)
            elif prefix == "evidence":
                st.session_state.selected_evidence_files.add(key)
            saved_count += 1
        if saved_count:
            st.session_state.analysis_done = False
            st.sidebar.success(f"{saved_count} {prefix} files uploaded.")

    _save_uploads(uploaded_policy_files, "policy", "policy_uploaded_names")
    _save_uploads(uploaded_evidence_files, "evidence", "evidence_uploaded_names")

    if (
        s3_enabled()
        and active_project
        and st.sidebar.button("**🧹 Delete All Uploaded Files for Project**")
    ):
        delete_project_storage(active_project)
        st.sidebar.success(f"All files for {active_project} deleted from S3.")


def render_company_section(step: Optional[int] = None):
    """Render CRUD controls for companies and contributors with improved UI.
    
    Args:
        step: Current wizard step. If None, shows all sections.
            1: Show company setup only
            2: Show contributors only (but still need company selection)
            3+: Just get company info, don't show UI
    """
    companies = st.session_state.companies
    
    # For steps 3+, just return company info without showing UI
    if step and step >= 3:
        target_company = st.session_state.get("target_company")
        if not target_company and companies:
            target_company = list(companies.keys())[0]
        supporting_companies = st.session_state.get("supporting_companies", [])
        return target_company, supporting_companies
    
    # Step 1: Company Setup - show full setup
    # Step 2: Contributors - show company selection but not full setup
    if step == 1 or step is None:
        st.markdown(f'<div class="section-header">🏢 {t("section.company_setup", default="Company Setup")}</div>', unsafe_allow_html=True)
    elif step == 2:
        # In step 2, just show company selection without the header
        pass

    if not companies:
        st.markdown(
            f'<div class="info-card">'
            f'<h4 style="margin-top: 0; color: #1f2937;">👋 {t("welcome.title", default="Welcome! Get Started")}</h4>'
            f'<p style="color: #6b7280; margin-bottom: 1rem;">{t("welcome.message", default="Add your first company to begin the audit process.")}</p>'
            f'</div>',
            unsafe_allow_html=True,
        )
        col1, col2 = st.columns([3, 1])
        with col1:
            new_company = st.text_input(
                t("input.company_name", default="Company name"),
                key="new_company_input",
                placeholder=t("placeholder.company_name", default="Enter company name..."),
                label_visibility="visible",
            )
        with col2:
            st.write("")  # Spacing
            st.write("")  # Spacing
            if st.button(t("button.add", default="**➕ Add**"), disabled=not new_company.strip(), use_container_width=True, type="primary", key="add_first_company_btn"):
                companies[new_company.strip()] = []
                save_companies(companies)
                st.success(t("message.company_added", default="✅ Company '{name}' added successfully!").format(name=new_company))
                st.rerun()
        return None, []

    company_names = list(companies.keys())

    # Target Company Selection (show in steps 1 and 2 only)
    if step is None or step <= 2:
        st.markdown(
            f'<div style="margin: 1rem 0;"><strong style="color: #1f2937; font-size: 1rem;">🎯 {t("label.target_company", default="Target Company")}</strong>'
            f'<p style="color: #6b7280; font-size: 0.875rem; margin: 0.25rem 0;">{t("label.target_company_desc", default="Primary audited entity")}</p></div>',
            unsafe_allow_html=True,
        )
        target_company = st.selectbox(
            t("select.target_company", default="Select target company"),
            company_names,
            key="target_company",
            label_visibility="collapsed",
            help=t("help.target_company", default="The main company being audited for ISO 27001 compliance"),
        )

        # Supporting Companies Selection
        st.markdown(
            '<div style="margin: 1rem 0;"><strong style="color: #1f2937; font-size: 1rem;">🤝 Supporting Companies</strong>'
            '<p style="color: #6b7280; font-size: 0.875rem; margin: 0.25rem 0;">Partners, implementers, or related entities (optional)</p></div>',
            unsafe_allow_html=True,
        )
        supporting_companies = st.multiselect(
            "Select supporting companies",
            [c for c in company_names if c != target_company],
            key="supporting_companies",
            label_visibility="collapsed",
            help="Select any supporting companies that contribute to the audit",
        )
        # Note: target_company and supporting_companies are already in session state via widget keys
    else:
        # For steps 3+, get from session state
        target_company = st.session_state.get("target_company")
        if not target_company and company_names:
            # If not in session state, use first company but don't modify session state
            # (to avoid widget key conflicts)
            target_company = company_names[0]
        supporting_companies = st.session_state.get("supporting_companies", [])

    # Add new company (only in step 1)
    if step == 1 or step is None:
        st.markdown(
            '<div style="margin: 1.5rem 0 0.5rem 0;"><strong style="color: #1f2937; font-size: 1rem;">➕ Add New Company</strong></div>',
            unsafe_allow_html=True,
        )
        col1, col2 = st.columns([3, 1])
        with col1:
            new_company_name = st.text_input(
                "Company name",
                key="new_company_input_step1",
                placeholder="Enter company name...",
                label_visibility="visible",
            )
        with col2:
            st.write("")  # Spacing
            st.write("")  # Spacing
            if st.button("**➕ Add**", disabled=not new_company_name.strip(), use_container_width=True, type="primary", key="add_company_btn"):
                name = new_company_name.strip()
                if name not in companies:
                    companies[name] = []
                    save_companies(companies)
                    st.success(f"✅ Company '{name}' added.")
                    st.rerun()
                else:
                    st.warning("⚠️ Company already exists.")

    # Contributors section (only in step 2 or when step is None)
    if step == 2 or (step is None and step != 1):
        st.markdown(f'<div class="section-header">👥 {t("section.contributors", default="Contributors")}</div>', unsafe_allow_html=True)
    
    # Display current contributors
    def display_contributors(company: str):
        contribs = companies.get(company, [])
        if contribs:
            st.markdown(
                f'<div class="info-card">'
                f'<strong style="color: #1f2937;">{company}</strong><br>'
                f'<span style="color: #6b7280;">👥 {", ".join(contribs)}</span>'
                f'</div>',
                unsafe_allow_html=True,
            )
        else:
            st.markdown(
                f'<div class="warning-card">'
                f'<strong style="color: #1f2937;">{company}</strong><br>'
                f'<span style="color: #6b7280;">⚠️ No contributors added yet</span>'
                f'</div>',
                unsafe_allow_html=True,
            )

    # Show contributors section only in step 2
    if step == 2 or (step is None and step != 1):
        display_contributors(target_company)
        for comp in supporting_companies:
            display_contributors(comp)
        
        # Add contributor section
        st.markdown(
            '<div style="margin: 1.5rem 0 0.5rem 0;"><strong style="color: #1f2937; font-size: 1rem;">➕ Add Contributor</strong></div>',
            unsafe_allow_html=True,
        )
        col1, col2 = st.columns([2, 1])
        with col1:
            company_for_contributor = st.selectbox(
                "Select company",
                [target_company] + supporting_companies,
                key="company_contrib_add",
                label_visibility="visible",
                help="Select the company to add a contributor to",
            )
        with col2:
            st.write("")  # Spacing
            st.write("")  # Spacing
        
        col1, col2 = st.columns([3, 1])
        with col1:
            new_contributor_name = st.text_input(
                "Contributor name",
                key="contributor_name_input",
                placeholder="Enter contributor name...",
                label_visibility="visible",
            )
        with col2:
            st.write("")  # Spacing
            st.write("")  # Spacing
            if st.button("**➕ Add**", disabled=not new_contributor_name.strip(), use_container_width=True, type="primary", key="add_contributor_btn"):
                contributor = new_contributor_name.strip()
                companies.setdefault(company_for_contributor, [])
                if contributor not in companies[company_for_contributor]:
                    companies[company_for_contributor].append(contributor)
                    save_companies(companies)
                    st.success(f"✅ Added contributor '{contributor}' to {company_for_contributor}")
                    st.rerun()
                else:
                    st.info(f"ℹ️ Contributor '{contributor}' already in {company_for_contributor}")

        # Manage/Delete contributors section
        st.markdown(
            '<div style="margin: 1.5rem 0 0.5rem 0;"><strong style="color: #1f2937; font-size: 1rem;">🗑️ Remove Contributor</strong></div>',
            unsafe_allow_html=True,
        )
        company_to_remove_contrib = st.selectbox(
            "Select company",
            [target_company] + supporting_companies,
            key="company_remove_contrib",
            label_visibility="visible",
            help="Select the company to remove a contributor from",
        )
        contributors_for_removal = companies.get(company_to_remove_contrib, [])
        if contributors_for_removal:
            col1, col2 = st.columns([3, 1])
            with col1:
                contrib_to_delete = st.selectbox(
                    "Select contributor to remove",
                    contributors_for_removal,
                    key="contributor_to_delete",
                    label_visibility="visible",
                )
            with col2:
                st.write("")  # Spacing
                st.write("")  # Spacing
                if st.button("**🗑️ Remove**", use_container_width=True, type="secondary", key="remove_contributor_btn"):
                    delete_contributor(companies, company_to_remove_contrib, contrib_to_delete)
                    save_companies(companies)
                    st.success(f"✅ Removed '{contrib_to_delete}' from {company_to_remove_contrib}")
                    st.rerun()
        else:
            st.info(f"No contributors to remove for {company_to_remove_contrib}")

    # Delete Company section (only in step 1)
    if step == 1 or step is None:
        st.markdown(
            '<div style="margin: 1.5rem 0 0.5rem 0;"><strong style="color: #1f2937; font-size: 1rem;">❌ Delete Company</strong></div>',
            unsafe_allow_html=True,
        )
        st.markdown(
            '<p style="color: #6b7280; font-size: 0.875rem; margin-bottom: 0.5rem;">⚠️ This will permanently delete the company, all associated data (database records, S3 files, and local data).</p>',
            unsafe_allow_html=True,
        )
        col1, col2 = st.columns([3, 1])
        with col1:
            company_to_delete = st.selectbox(
                "Select company to delete",
                company_names,
                key="company_to_delete",
                label_visibility="visible",
            )
        with col2:
            st.write("")  # Spacing
            st.write("")  # Spacing
        if st.button("**Delete Company**", key="delete_company_btn"):
            # Delete S3 data first
            if s3_enabled():
                delete_project_storage(company_to_delete)
            
            # Delete from database (cascades to projects, controls, policies, evidence, analysis_runs)
            db_connected, _ = check_database_status()
            if db_connected:
                try:
                    from utils.db_utils import DatabaseManager, delete_company_by_name
                    db = DatabaseManager()
                    delete_company_by_name(db, company_to_delete)
                except Exception as e:
                    # Log error but continue with JSON deletion
                    st.warning(f"⚠️ Database deletion failed: {str(e)}. Company removed from local data only.")
            
            # Then delete the company from JSON
            delete_company(companies, company_to_delete)
            save_companies(companies)
            st.success(t("message.company_deleted", default="✅ Deleted company '{name}' and all associated data (S3, database, local)", name=company_to_delete))
            st.rerun()

    return target_company, supporting_companies


def _run_policy_analysis(policy_text: str, llm, clauses):
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    try:
        return asyncio.run(run_all_clauses(policy_text, llm, clauses))
    except RuntimeError:
        loop = asyncio.get_event_loop()
        return loop.run_until_complete(run_all_clauses(policy_text, llm, clauses))


def generate_reports(
    merged_df: pd.DataFrame, 
    all_companies: List[str], 
    summary_html: str,
    project: str,
    version: str,
) -> None:
    """
    Build Excel + HTML/PDF outputs and upload to S3 in versioned directory.
    
    Args:
        merged_df: Combined audit and evidence dataframe
        all_companies: List of company names
        summary_html: HTML summary report
        project: Project/company name for S3 storage
        version: Semantic version (e.g., "0.0.0")
    """
    if "Evidence" not in merged_df.columns:
        merged_df["Evidence"] = "❌"
    merged_df["Evidence"] = merged_df["Evidence"].replace("", pd.NA).fillna("❌")
    
    # Generate reports locally first with version numbers in filenames
    excel_filename = f"analysis_v{version}.xlsx"
    pdf_filename = f"summary_v{version}.pdf"
    html_filename = f"summary_v{version}.html"
    
    excel_path = PATHS.output_dir / excel_filename
    pdf_path = PATHS.output_dir / pdf_filename
    html_path = PATHS.output_dir / html_filename
    
    merged_df.to_excel(excel_path, index=False)

    target_company = all_companies[0]
    supporting_companies = all_companies[1:]

    soup = BeautifulSoup(summary_html, "html.parser")
    img_tag = soup.new_tag("img", src=f"file://{PATHS.logo_image.resolve()}", style="width:150px;")
    soup.body.insert(0, img_tag)
    HTML(string=str(soup)).write_pdf(pdf_path)

    metadata = "Companies & Contributors:\n" + "\n".join(
        [f"- {c}: {', '.join(st.session_state.companies.get(c, []))}" for c in all_companies]
    )
    with html_path.open("w", encoding="utf-8") as fh:
        fh.write(metadata + summary_html)

    # Persist control summary for later display
    summary_data = build_control_summary(project, version, merged_df)
    controls_summary_filename = f"controls_summary_v{version}.json"
    controls_summary_path = PATHS.output_dir / controls_summary_filename
    with controls_summary_path.open("w", encoding="utf-8") as fh:
        json.dump(summary_data, fh, indent=2)
    
    # Upload to S3 in versioned directory with versioned filenames
    if s3_enabled():
        from utils.s3_utils import upload_report_file
        upload_report_file(project, version, str(excel_path), excel_filename)
        upload_report_file(project, version, str(pdf_path), pdf_filename)
        upload_report_file(project, version, str(html_path), html_filename)
        upload_report_file(project, version, str(controls_summary_path), controls_summary_filename)
        st.session_state[f"report_version_{project}"] = version


def run_analysis(
    policy_keys: List[str],
    evidence_keys: List[str],
    clauses,
    target_company: str,
    supporting_companies: List[str],
    model_sequence: List[str],
):
    """Attempt analysis with the primary model, falling back to alternates on failure."""
    if not policy_keys or not evidence_keys:
        st.error(t("error.no_files_available", default="No policy or evidence files available for the selected project."))
        return
    
    # Set analysis running state
    st.session_state.analysis_running = True
    st.session_state.show_output_container = False
    for file in PATHS.output_dir.glob("*"):
        file.unlink()

    # Get or create version for this project
    from utils.s3_utils import list_report_versions
    from utils.version_utils import get_next_version
    
    existing_versions = list_report_versions(target_company) if s3_enabled() else []
    current_version = get_next_version(existing_versions, version_type="patch")
    st.session_state[f"current_analysis_version_{target_company}"] = current_version
    
    last_error = None
    try:
        for idx, model_name in enumerate(model_sequence):
            try:
                llm = create_llm(model_name)
                _execute_analysis_with_llm(
                    policy_keys,
                    evidence_keys,
                    clauses,
                    target_company,
                    supporting_companies,
                    llm,
                    current_version,
                )
                st.sidebar.success(f"Model used: {model_name}")
                return
            except ValueError as exc:
                st.error(str(exc))
                st.stop()
            except Exception as exc:  # noqa: BLE001
                last_error = exc
                capture_exception(exc)
                if idx < len(model_sequence) - 1:
                    st.warning(t("warning.model_failed", default="{model} failed. Trying fallback model...", model=model_name))
                else:
                    st.error(t("error.all_models_failed", default="All configured language models failed. Please try again later."))
                    if last_error:
                        st.exception(last_error)
    finally:
        # Always clear analysis_running state, even if analysis fails
        st.session_state.analysis_running = False


class ProgressTracker:
    """Tracks execution progress with timing and console-style logging."""

    def __init__(self, total_steps: int = 4, console_container=None):
        self.total_steps = total_steps
        self.current_step = 0
        self.start_time = time.time()
        self.step_times: List[float] = []
        self.logs: List[Dict[str, str]] = []
        
        # Enhanced visual progress indicator
        self.progress_container = st.container()
        with self.progress_container:
            st.markdown("""
            <style>
            @keyframes pulse {
                0%, 100% { opacity: 1; }
                50% { opacity: 0.5; }
            }
            @keyframes spin {
                0% { transform: rotate(0deg); }
                100% { transform: rotate(360deg); }
            }
            @keyframes slideIn {
                from { transform: translateX(-100%); opacity: 0; }
                to { transform: translateX(0); opacity: 1; }
            }
            .analysis-header {
                background: linear-gradient(135deg, #3b82f6 0%, #2563eb 100%);
                color: white;
                padding: 1.5rem;
                border-radius: 12px;
                margin-bottom: 1rem;
                box-shadow: 0 4px 6px rgba(0, 0, 0, 0.1);
                animation: slideIn 0.5s ease-out;
            }
            .spinner {
                display: inline-block;
                width: 20px;
                height: 20px;
                border: 3px solid rgba(255, 255, 255, 0.3);
                border-radius: 50%;
                border-top-color: white;
                animation: spin 1s linear infinite;
                margin-right: 10px;
                vertical-align: middle;
            }
            .progress-bar-container {
                background: rgba(255, 255, 255, 0.2);
                border-radius: 10px;
                height: 30px;
                margin: 1rem 0;
                overflow: hidden;
                position: relative;
            }
            .progress-bar-fill {
                background: linear-gradient(90deg, #10b981 0%, #34d399 100%);
                height: 100%;
                border-radius: 10px;
                transition: width 0.3s ease;
                box-shadow: 0 2px 4px rgba(16, 185, 129, 0.3);
                position: relative;
                overflow: hidden;
            }
            .progress-bar-fill::after {
                content: '';
                position: absolute;
                top: 0;
                left: 0;
                bottom: 0;
                right: 0;
                background: linear-gradient(
                    90deg,
                    transparent,
                    rgba(255, 255, 255, 0.3),
                    transparent
                );
                animation: shimmer 2s infinite;
            }
            @keyframes shimmer {
                0% { transform: translateX(-100%); }
                100% { transform: translateX(100%); }
            }
            </style>
            """, unsafe_allow_html=True)
            
            self.header_placeholder = st.empty()
            self.progress_bar = st.progress(0)
        
        # Use provided container or create new one
        if console_container is None:
            self.console_expander = st.expander("📊 Execution Console", expanded=True)
            with self.console_expander:
                self.console_placeholder = st.empty()
        else:
            # Use the provided container (created at bottom of page)
            self.console_expander = console_container
            with self.console_expander:
                self.console_placeholder = st.empty()
        self.status_text = st.empty()

    def log(self, message: str, level: str = "INFO") -> None:
        """Add a log entry to the console."""
        elapsed = time.time() - self.start_time
        timestamp = f"{elapsed:.2f}s"
        self.logs.append({"time": timestamp, "level": level, "message": message})
        self._render_console()

    def start_step(self, step_num: int, step_name: str, description: str) -> None:
        """Start a new step and log it."""
        self.current_step = step_num
        step_start = time.time()
        if step_num > 1:
            prev_time = self.step_times[-1] if self.step_times else 0
            self.log(f"✅ Step {step_num - 1} completed in {prev_time:.2f}s", "SUCCESS")
        
        self.log(f"🔄 Step {step_num}/{self.total_steps}: {step_name}", "INFO")
        self.log(f"   {description}", "INFO")
        
        # Enhanced visual header
        progress = step_num / self.total_steps
        progress_percent = int(progress * 100)
        
        icons = ["📥", "🔍", "🔎", "📊"]
        step_icon = icons[min(step_num - 1, len(icons) - 1)]
        
        self.header_placeholder.markdown(
            f"""
            <div class="analysis-header">
                <div style="display: flex; align-items: center; margin-bottom: 0.5rem;">
                    <span class="spinner"></span>
                    <h2 style="margin: 0; font-size: 1.5rem; font-weight: 700;">
                        {step_icon} Step {step_num}/{self.total_steps}: {step_name}
                    </h2>
                </div>
                <p style="margin: 0.5rem 0; opacity: 0.9; font-size: 1rem;">{description}</p>
                <div style="margin-top: 1rem;">
                    <div style="display: flex; justify-content: space-between; margin-bottom: 0.5rem;">
                        <span style="font-size: 0.875rem; opacity: 0.9;">Progress</span>
                        <span style="font-size: 0.875rem; font-weight: 600;">{progress_percent}%</span>
                    </div>
                    <div class="progress-bar-container">
                        <div class="progress-bar-fill" style="width: {progress_percent}%;"></div>
                    </div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        
        self.status_text.markdown(f"**🔄 Step {step_num}/{self.total_steps}: {step_name}**")
        self.progress_bar.progress(progress)
        
        self.step_start_time = step_start

    def end_step(self) -> None:
        """End the current step and record its duration."""
        step_duration = time.time() - self.step_start_time
        self.step_times.append(step_duration)
        estimated_total = sum(self.step_times) * (self.total_steps / len(self.step_times)) if self.step_times else 0
        remaining = max(0, estimated_total - (time.time() - self.start_time))
        self.log(f"   ⏱️  Duration: {step_duration:.2f}s | Est. remaining: {remaining:.1f}s", "INFO")

    def complete(self) -> None:
        """Mark analysis as complete."""
        total_time = time.time() - self.start_time
        self.progress_bar.progress(1.0)
        self.log(f"✅ Analysis completed in {total_time:.2f}s", "SUCCESS")
        self.log(f"📊 Total steps: {self.total_steps} | Avg step time: {total_time/self.total_steps:.2f}s", "INFO")
        
        # Enhanced completion header
        self.header_placeholder.markdown(
            f"""
            <div class="analysis-header" style="background: linear-gradient(135deg, #10b981 0%, #059669 100%);">
                <div style="display: flex; align-items: center; margin-bottom: 0.5rem;">
                    <h2 style="margin: 0; font-size: 1.5rem; font-weight: 700;">
                        ✅ Analysis Complete!
                    </h2>
                </div>
                <p style="margin: 0.5rem 0; opacity: 0.9; font-size: 1rem;">
                    Total time: {total_time:.2f}s • Average step time: {total_time/self.total_steps:.2f}s
                </p>
                <div style="margin-top: 1rem;">
                    <div class="progress-bar-container">
                        <div class="progress-bar-fill" style="width: 100%;"></div>
                    </div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        
        self.status_text.markdown(f"**✅ Analysis Complete!** (Total time: {total_time:.2f}s)")

    def _render_console(self) -> None:
        """Render the console log in the expander."""
        # Deduplicate logs - only show unique entries
        seen_logs = set()
        unique_logs = []
        for log_entry in self.logs:
            log_key = (log_entry["time"], log_entry["level"], log_entry["message"])
            if log_key not in seen_logs:
                seen_logs.add(log_key)
                unique_logs.append(log_entry)
        
        # Show last 50 entries (increased from 20)
        recent_logs = unique_logs[-50:] if len(unique_logs) > 50 else unique_logs
        
        console_html = '''
        <div style="
            font-family: 'Courier New', monospace;
            font-size: 0.85em;
            background: #1e1e1e;
            color: #d4d4d4;
            padding: 15px;
            border-radius: 5px;
            max-height: 500px;
            overflow-y: auto;
            overflow-x: hidden;
            line-height: 1.6;
        ">
        '''
        
        for log_entry in recent_logs:
            time_str = log_entry["time"]
            level = log_entry["level"]
            message = log_entry["message"]
            
            # Color coding by level
            if level == "SUCCESS":
                color = "#4caf50"
            elif level == "ERROR":
                color = "#f44336"
            elif level == "WARNING":
                color = "#ff9800"
            else:
                color = "#2196f3"
            
            # Escape HTML in message to prevent rendering issues
            message_escaped = message.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            
            console_html += f'<div style="margin: 2px 0; white-space: pre-wrap; word-wrap: break-word;"><span style="color: #888;">[{time_str}]</span> <span style="color: {color};">[{level}]</span> {message_escaped}</div>'
        
        console_html += "</div>"
        
        # Update the placeholder instead of adding new markdown
        self.console_placeholder.markdown(console_html, unsafe_allow_html=True)


def _execute_analysis_with_llm(
    policy_keys: List[str],
    evidence_keys: List[str],
    clauses,
    target_company: str,
    supporting_companies: List[str],
    llm,
    version: str,
):
    # Use console container from session state (created at bottom of page)
    console_container = st.session_state.get("console_container", None)
    tracker = ProgressTracker(total_steps=4, console_container=console_container)
    
    try:
        # Step 1: Extract and translate documents
        tracker.start_step(1, "Extracting & Translating Documents", 
                          f"Processing {len(policy_keys)} policy files and {len(evidence_keys)} evidence files")
        tracker.log(f"📥 Downloading {len(policy_keys)} policy files from S3...", "INFO")
        policy_markdown = read_files_from_s3_with_cache(policy_keys, project=target_company)
        tracker.log(f"📥 Downloading {len(evidence_keys)} evidence files from S3...", "INFO")
        evidence_markdown = read_files_from_s3_with_cache(evidence_keys, project=target_company)
        tracker.log("🌐 Detecting language and translating policy documents (if needed)...", "INFO")
        policy_text = translate_to_english(policy_markdown, project=target_company)
        tracker.log("🌐 Detecting language and translating evidence documents (if needed)...", "INFO")
        evidence_text = translate_to_english(evidence_markdown, project=target_company)
        tracker.end_step()

        # Step 2: Analyze policies
        tracker.start_step(2, "Analyzing Policies", 
                          f"Analyzing {len(clauses)} ISO 27001 controls against policy documents")
        tracker.log("🤖 Running LLM analysis on policy documents...", "INFO")
        policy_results = _run_policy_analysis(policy_text, llm, clauses)
        tracker.log("📊 Processing policy analysis results...", "INFO")
        audit_df = pd.DataFrame(load_json_report(policy_results))
        filtered_json = json.dumps(
            audit_df[["Control Id", "Clause", "Control Title", "Policy"]].to_dict(orient="records"),
            indent=2,
        )
        tracker.log(f"✅ Found {len(audit_df)} control assessments", "SUCCESS")
        tracker.end_step()

        # Step 3: Analyze evidence
        tracker.start_step(3, "Analyzing Evidence", 
                          f"Matching evidence against {len(audit_df)} controls")
        tracker.log("🤖 Running LLM analysis on evidence documents...", "INFO")
        evidence_chain = analyze_evidence(llm)
        evidence_result = evidence_chain.run(text=evidence_text, control_json=filtered_json)
        tracker.log("📊 Processing evidence analysis results...", "INFO")
        evidence_df = pd.DataFrame(load_json_report(evidence_result))
        merged_df = pd.merge(audit_df, evidence_df, on="Control Id", how="outer")
        tracker.log(f"✅ Matched evidence for {len(evidence_df)} controls", "SUCCESS")
        tracker.end_step()

        # Step 4: Generate final report
        tracker.start_step(4, "Generating Final Report", 
                          "Creating HTML, PDF, and Excel reports")
        tracker.log("📄 Loading report template...", "INFO")
        doc = Document(str(PATHS.summary_template))
        docx_text = "\n".join([para.text for para in doc.paragraphs if para.text.strip()])
        tracker.log("🤖 Generating summary report with LLM...", "INFO")
        summary_chain = get_summary(llm)
        assessment_payload = merged_df.to_json(orient="records", indent=2)
        summary_html = summary_chain.run(
            report=docx_text,
            assessment=assessment_payload,
            target_company={
                "company": target_company,
                "contributors": st.session_state.companies.get(target_company, []),
            },
            supporting_companies=[
                {"company": comp, "contributors": st.session_state.companies.get(comp, [])}
                for comp in supporting_companies
            ],
            date=datetime.today().strftime("%Y-%m-%d"),
        )
        tracker.log(f"📊 Generating output files (Excel, HTML, PDF) for version {version}...", "INFO")
        all_companies = [target_company] + supporting_companies
        generate_reports(merged_df, all_companies, summary_html, target_company, version)
        tracker.log(f"✅ All reports generated successfully and uploaded to S3 (v{version})", "SUCCESS")
        tracker.end_step()

        tracker.complete()
        st.success(t("message.analysis_complete", default="✅ Analysis Complete!"))
        st.session_state.analysis_done = True
        st.session_state.show_output_container = True
        
    except Exception as exc:
        tracker.log(f"❌ Error: {str(exc)}", "ERROR")
        raise



def has_existing_results() -> bool:
    """Check if analysis results already exist (output files present)."""
    output_files = list(PATHS.output_dir.glob("*"))
    return len(output_files) > 0


def _determine_control_status(compliance: str, evidence: str) -> str:
    """Map control compliance/evidence icons to a normalized status."""
    compliance = compliance or "❌"
    evidence = evidence or "❌"

    if compliance == "✅" and evidence == "✅":
        return "fully"
    if compliance in {"✅", "🟡"} or evidence == "🟡":
        return "partial"
    return "not"


def build_control_summary(project: str, version: str, merged_df: pd.DataFrame) -> Dict[str, Any]:
    """Create a structured summary of Annex A control coverage."""
    controls_df = load_controls_dataframe().rename(
        columns={"Control ID": "Control Id", "Control Title": "Control Title"}
    )
    base_cols = ["Control Id", "Control Title", "Section"]
    summary_df = controls_df[base_cols].copy()

    merged_subset = merged_df.copy()
    if "Control ID" in merged_subset.columns and "Control Id" not in merged_subset.columns:
        merged_subset = merged_subset.rename(columns={"Control ID": "Control Id"})

    needed_cols = [
        "Control Id",
        "Compliance",
        "Evidence",
        "Gaps Identified",
        "Recommended Action",
        "Evidence Recommendation",
    ]
    missing_cols = [col for col in needed_cols if col not in merged_subset.columns]
    for col in missing_cols:
        merged_subset[col] = "❌"

    summary_df = summary_df.merge(
        merged_subset[
            [
                "Control Id",
                "Compliance",
                "Evidence",
                "Gaps Identified",
                "Recommended Action",
                "Evidence Recommendation",
            ]
        ],
        on="Control Id",
        how="left",
        suffixes=("", "_y"),
    )
    summary_df["Compliance"] = summary_df["Compliance"].fillna("❌")
    summary_df["Evidence"] = summary_df["Evidence"].fillna("❌")

    summary_df["status"] = summary_df.apply(
        lambda row: _determine_control_status(row["Compliance"], row["Evidence"]),
        axis=1,
    )

    controls_by_status: Dict[str, List[Dict[str, Any]]] = {}
    def _clean_reason(value: Any) -> str:
        if isinstance(value, str):
            return value.strip()
        if value is None:
            return ""
        if isinstance(value, float) and pd.isna(value):
            return ""
        return str(value).strip()

    for status in ("fully", "partial", "not"):
        entries: List[Dict[str, Any]] = []
        subset = summary_df[summary_df["status"] == status]
        for _, row in subset.iterrows():
            reason = _clean_reason(row.get("Gaps Identified")) or _clean_reason(
                row.get("Recommended Action")
            ) or _clean_reason(row.get("Evidence Recommendation"))
            entries.append(
                {
                    "id": row["Control Id"],
                    "title": row["Control Title"],
                    "section": row["Section"],
                    "reason": reason.strip(),
                }
            )
        controls_by_status[status] = entries

    total_controls = len(summary_df)
    counts = {status: len(items) for status, items in controls_by_status.items()}
    counts["total"] = total_controls

    def pct(count: int) -> float:
        return round((count / total_controls) * 100, 1) if total_controls else 0.0

    percentages = {
        status: pct(counts[status]) for status in ("fully", "partial", "not")
    }

    summary_payload = {
        "project": project,
        "version": version,
        "generated_at": datetime.utcnow().isoformat(),
        "counts": counts,
        "percentages": percentages,
        "controls": controls_by_status,
    }
    return summary_payload


def load_control_summary(project: str, version: str) -> Optional[Dict[str, Any]]:
    """Load persisted control summary for a specific version."""
    summary_filename = f"controls_summary_v{version}.json"
    local_path = PATHS.output_dir / summary_filename
    if local_path.exists():
        with local_path.open("r", encoding="utf-8") as fh:
            return json.load(fh)

    if not s3_enabled():
        return None

    key = f"{project}/reports/v{version}/{summary_filename}"
    tmp_path = download_key_to_tempfile(key)
    if not tmp_path:
        return None
    try:
        with open(tmp_path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    finally:
        Path(tmp_path).unlink(missing_ok=True)


def render_control_summary(summary: Dict[str, Any]) -> None:
    """Render the control coverage summary for a report version."""
    counts = summary.get("counts", {})
    percentages = summary.get("percentages", {})
    controls = summary.get("controls", {})

    def fmt(status_key: str) -> str:
        percent_value = percentages.get(status_key, 0)
        return f"~{percent_value:.0f}%"

    st.markdown("### 📊 ISO 27001 Control Coverage")
    st.markdown(
        f"""
**Controls assessed:** {counts.get("total", 0)} (Annex A)  
**Fully compliant:** {counts.get("fully", 0)} ({fmt("fully")})  
**Partially implemented:** {counts.get("partial", 0)} ({fmt("partial")})  
**Not implemented:** {counts.get("not", 0)} ({fmt("not")})
""".strip()
    )

    status_sections = [
        ("fully", "✅ Fully compliant controls"),
        ("partial", "🟡 Partially implemented controls"),
        ("not", "❌ Not implemented controls"),
    ]

    for status_key, label in status_sections:
        rows = controls.get(status_key, [])
        with st.expander(f"{label} ({len(rows)})", expanded=False):
            if not rows:
                st.write("—")
                continue
            for row in rows:
                st.markdown(
                    f"- **{row['id']}** — {row['title']} ({row.get('section', 'Annex A')})"
                )
                if status_key == "partial":
                    reason = row.get("reason")
                    if reason:
                        st.caption(f"Reason: {reason}")


def get_project_stats(project: str) -> Dict[str, Any]:
    """Get statistics for a project."""
    from utils.s3_utils import list_report_versions
    
    stats = {
        "name": project,
        "contributors": len(st.session_state.companies.get(project, [])),
        "policy_files": 0,
        "evidence_files": 0,
        "total_files": 0,
        "has_results": False,
        "last_modified": None,
        "latest_version": None,
        "version_count": 0,
    }
    
    if s3_enabled():
        files = list_project_files(project)
        policy_files = [f for f in files if f.category == "policy"]
        evidence_files = [f for f in files if f.category == "evidence"]
        stats["policy_files"] = len(policy_files)
        stats["evidence_files"] = len(evidence_files)
        stats["total_files"] = len(files)
        
        # Get report versions
        versions = list_report_versions(project)
        stats["version_count"] = len(versions)
        stats["latest_version"] = versions[0] if versions else None
        stats["has_results"] = len(versions) > 0
        
        # Get last modified date from files
        if files:
            # Get most recent file modification
            stats["last_modified"] = max(f.last_modified for f in files) if files else None
    
    return stats


def render_delete_confirmation(project_name: str) -> bool:
    """Render inline delete confirmation buttons. Returns True if confirmed."""
    # Initialize delete state
    delete_key = f"delete_confirming_{project_name}"
    
    if delete_key not in st.session_state:
        st.session_state[delete_key] = False
    
    # Show confirmation buttons if delete was clicked
    if st.session_state[delete_key]:
        st.warning(f"⚠️ Are you sure you want to delete **{project_name}**? This will permanently delete all S3 files, database records, and local data.")
        
        col1, col2 = st.columns([1, 1])
        with col1:
            if st.button(
                "Cancel",
                key=f"delete_cancel_{project_name}",
                use_container_width=True,
            ):
                st.session_state[delete_key] = False
                st.rerun()
                return False
        
        with col2:
            if st.button(
                "🗑️ Delete Project",
                key=f"delete_confirm_{project_name}",
                type="primary",
                use_container_width=True,
            ):
                st.session_state[delete_key] = False
                return True
        
        return False
    
    return False


def render_project_dashboard() -> Optional[str]:
    """Render a card-based project dashboard and return selected project."""
    st.markdown('<div class="section-header">📊 Project Dashboard</div>', unsafe_allow_html=True)
    st.markdown(
        '<p style="color: #6b7280; margin-bottom: 2rem;">Select a project to continue or create a new one.</p>',
        unsafe_allow_html=True,
    )
    
    companies = st.session_state.companies
    projects = sorted(companies.keys())
    
    # Create New Project Card
    col1, col2, col3 = st.columns([1, 1, 1])
    with col1:
        st.markdown(
            """
            <div style="
                background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
                padding: 2rem;
                border-radius: 12px;
                text-align: center;
                cursor: pointer;
                transition: transform 0.2s;
                box-shadow: 0 4px 6px rgba(0, 0, 0, 0.1);
                margin-bottom: 1.5rem;
                min-height: 200px;
                display: flex;
                flex-direction: column;
                justify-content: center;
            " onmouseover="this.style.transform='scale(1.02)'" onmouseout="this.style.transform='scale(1)'">
                <div style="font-size: 3rem; margin-bottom: 1rem;">➕</div>
                <h3 style="color: white; margin: 0; font-size: 1.5rem;">Create New Project</h3>
                <p style="color: rgba(255, 255, 255, 0.9); margin-top: 0.5rem; font-size: 0.9rem;">Start a new ISO 27001 audit</p>
            </div>
            """,
            unsafe_allow_html=True,
        )
        if st.button("Create New Project", key="create_new_project_btn", use_container_width=True):
            # Set wizard step to 1 to show company setup
            st.session_state.wizard_step = 1
            # Switch to Audit Workflow view
            st.session_state.current_view = "Audit Workflow"
            st.rerun()
    
    # Render project cards
    if projects:
        # Calculate number of columns based on number of projects
        num_projects = len(projects)
        cols_per_row = 3
        num_rows = (num_projects + cols_per_row - 1) // cols_per_row
        
        for row in range(num_rows):
            cols = st.columns(cols_per_row)
            for col_idx in range(cols_per_row):
                project_idx = row * cols_per_row + col_idx
                if project_idx < num_projects:
                    project = projects[project_idx]
                    stats = get_project_stats(project)
                    
                    with cols[col_idx]:
                        # Determine status color
                        if stats["has_results"]:
                            status_color = "#10b981"  # Green
                            status_text = f"✅ v{stats['latest_version']}" if stats["latest_version"] else "✅ Complete"
                        elif stats["total_files"] > 0:
                            status_color = "#f59e0b"  # Amber
                            status_text = "📁 Files Ready"
                        else:
                            status_color = "#6b7280"  # Gray
                            status_text = "🆕 New Project"
                        
                        # Build card HTML - construct version line separately
                        version_line = ""
                        if stats["version_count"] > 0 and stats["latest_version"]:
                            version_line = f'<div style="margin-bottom: 0.25rem;">📦 {stats["version_count"]} Report Version(s) - Latest: v{stats["latest_version"]}</div>'
                        
                        # Build complete card HTML
                        card_html_parts = [
                            '<div style="background: white; padding: 1.5rem; border-radius: 12px; border: 2px solid ' + status_color + '; box-shadow: 0 2px 4px rgba(0, 0, 0, 0.1); margin-bottom: 1.5rem; transition: transform 0.2s, box-shadow 0.2s; cursor: pointer;" onmouseover="this.style.transform=\'translateY(-4px)\'; this.style.boxShadow=\'0 4px 8px rgba(0, 0, 0, 0.15)\'" onmouseout="this.style.transform=\'translateY(0)\'; this.style.boxShadow=\'0 2px 4px rgba(0, 0, 0, 0.1)\'">',
                            '<div style="display: flex; justify-content: space-between; align-items: start; margin-bottom: 1rem;">',
                            '<h3 style="color: #1f2937; margin: 0; font-size: 1.25rem; font-weight: 600;">' + stats["name"] + '</h3>',
                            '<span style="background: ' + status_color + '; color: white; padding: 0.25rem 0.75rem; border-radius: 12px; font-size: 0.75rem; font-weight: 600;">' + status_text + '</span>',
                            '</div>',
                            '<div style="color: #6b7280; font-size: 0.875rem; margin-bottom: 0.5rem;">',
                            '<div style="margin-bottom: 0.25rem;">👥 ' + str(stats["contributors"]) + ' Contributor(s)</div>',
                            '<div style="margin-bottom: 0.25rem;">📄 ' + str(stats["policy_files"]) + ' Policy File(s)</div>',
                            '<div style="margin-bottom: 0.25rem;">📋 ' + str(stats["evidence_files"]) + ' Evidence File(s)</div>',
                            '<div style="margin-bottom: 0.25rem;">📊 ' + str(stats["total_files"]) + ' Total File(s)</div>',
                        ]
                        
                        if version_line:
                            card_html_parts.append(version_line)
                        
                        card_html_parts.extend([
                            '</div>',
                            '</div>'
                        ])
                        
                        card_html = ''.join(card_html_parts)
                        st.markdown(card_html, unsafe_allow_html=True)
                        
                        # Action buttons
                        col_select, col_delete = st.columns([2, 1])
                        
                        with col_select:
                            # Select button
                            is_selected = project == st.session_state.get("target_company")
                            button_text = "✓ Selected" if is_selected else "Select Project"
                            if st.button(
                                button_text,
                                key=f"select_project_{project}",
                                use_container_width=True,
                                type="primary" if is_selected else "secondary",
                                disabled=is_selected,
                            ):
                                st.session_state.target_company = project
                                st.session_state.wizard_step = 1
                                # Switch to Audit Workflow view
                                st.session_state.current_view = "Audit Workflow"
                                st.rerun()
                        
                        with col_delete:
                            # Delete button
                            if st.button(
                                "🗑️ Delete",
                                key=f"delete_project_btn_{project}",
                                use_container_width=True,
                                type="secondary",
                            ):
                                st.session_state[f"delete_confirming_{project}"] = True
                                st.rerun()
                        
                        # Show delete confirmation buttons if delete was clicked
                        if render_delete_confirmation(project):
                            # Delete S3 data first
                            if s3_enabled():
                                delete_project_storage(project)
                            
                            # Delete from database (cascades to projects, controls, policies, evidence, analysis_runs)
                            db_connected, _ = check_database_status()
                            if db_connected:
                                try:
                                    from utils.db_utils import DatabaseManager, delete_company_by_name
                                    db = DatabaseManager()
                                    delete_company_by_name(db, project)
                                except Exception as e:
                                    # Log error but continue with JSON deletion
                                    st.warning(f"⚠️ Database deletion failed: {str(e)}. Project removed from local data only.")
                            
                            # Then delete the company from JSON
                            delete_company(companies, project)
                            save_companies(companies)
                            
                            # Clear delete confirmation state
                            if f"delete_confirming_{project}" in st.session_state:
                                del st.session_state[f"delete_confirming_{project}"]
                            
                            # Clear target company if it was the deleted one
                            if st.session_state.get("target_company") == project:
                                st.session_state.target_company = None
                            
                            st.success(t("message.company_deleted", default="✅ Deleted project '{name}' and all associated data (S3, database, local)", name=project))
                            st.rerun()
    else:
        st.info(t("info.no_projects_yet", default="No projects yet. Create your first project to get started!"))
    
    return st.session_state.get("target_company")


def render_downloads() -> None:
    """Expose generated artifacts for download, organized by version."""
    with st.container():
        if not st.session_state.show_output_container:
            return
        
        # Get current project
        current_project = _get_target_company()
        if not current_project:
            st.warning(t("warning.select_project_first", default="Please select a project first."))
            return
        
        # Get available versions from S3
        from utils.s3_utils import list_report_versions, list_report_files, generate_download_url
        
        if s3_enabled():
            versions = list_report_versions(current_project)
            
            if not versions:
                st.markdown(
                    f'<div class="info-card">'
                    f'<strong>📁 {t("message.no_reports_yet", default="No Reports Yet")}</strong><br>'
                    f'<span style="color: #6b7280;">{t("message.complete_analysis_step4", default="Complete the analysis in Step 4 to generate downloadable reports.")}</span>'
                    f'</div>',
                    unsafe_allow_html=True,
                )
                return
            
            # Version selector
            st.markdown(
                f'<div style="margin: 1.5rem 0;"><strong style="color: #1f2937; font-size: 1.1rem;">📥 {t("label.download_reports", default="Download Reports")}</strong></div>',
                unsafe_allow_html=True,
            )
            
            # Show latest version by default
            selected_version = st.selectbox(
                t("select.report_version", default="Select Report Version"),
                options=versions,
                index=0,  # Latest version (first in sorted list)
                format_func=lambda v: f"v{v} {t('label.latest', default='(Latest)') if v == versions[0] else ''}",
                key="report_version_selector",
            )
            
            # List files for selected version
            report_files = list_report_files(current_project, selected_version)
            
            if not report_files:
                st.info(t("message.no_files_for_version", default="No files found for version v{version}", version=selected_version))
                return
            
            st.markdown(
                f'<div class="success-card">'
                f'<strong>✅ {t("label.version", default="Version")} v{selected_version}</strong><br>'
                f'<span style="color: #6b7280;">{len(report_files)} {t("label.report_files_available", default="report file(s) available")}</span>'
                f'</div>',
                unsafe_allow_html=True,
            )

            control_summary = load_control_summary(current_project, selected_version)
            if control_summary:
                render_control_summary(control_summary)
            else:
                st.info(t("info.no_control_summary", default="Control breakdown is not available for this version yet."))
            
            for file_info in report_files:
                with st.container():
                    col1, col2 = st.columns([3, 1])
                    with col1:
                        file_icon = "📊" if file_info.filename.endswith(".xlsx") else "📄" if file_info.filename.endswith(".pdf") else "🌐"
                        st.markdown(f"**{file_icon} {file_info.filename}**")
                        file_size = file_info.size / 1024
                        st.caption(f"Size: {file_size:.1f} KB • Modified: {file_info.last_modified}")
                    with col2:
                        download_url = generate_download_url(file_info.key)
                        if download_url:
                            st.markdown(
                                f'<a href="{download_url}" target="_blank" style="text-decoration: none;">'
                                f'<button style="background: #3b82f6; color: white; border: none; padding: 0.5rem 1rem; border-radius: 6px; cursor: pointer; width: 100%;">'
                                f'⬇️ {t("button.download", default="Download")}</button></a>',
                                unsafe_allow_html=True,
                            )
                        else:
                            st.error(t("error.download_unavailable", default="Download unavailable"))
                    st.divider()
        else:
            # Fallback to local files if S3 not enabled
            output_files = sorted(PATHS.output_dir.glob("*"))
            if not output_files:
                st.markdown(
                    f'<div class="info-card">'
                    f'<strong>📁 {t("message.no_output_files_yet", default="No Output Files Yet")}</strong><br>'
                    f'<span style="color: #6b7280;">{t("message.complete_analysis_step4", default="Complete the analysis in Step 4 to generate downloadable reports.")}</span>'
                    f'</div>',
                    unsafe_allow_html=True,
                )
            else:
                st.markdown(
                    f'<div class="success-card">'
                    f'<strong>✅ {t("message.analysis_complete", default="Analysis Complete!")}</strong><br>'
                    f'<span style="color: #6b7280;">{len(output_files)} {t("label.report_files_ready", default="report file(s) ready for download")}</span>'
                    '</div>',
                    unsafe_allow_html=True,
                )
                
                for file_path in output_files:
                    with st.container():
                        col1, col2 = st.columns([3, 1])
                        with col1:
                            file_icon = "📊" if file_path.suffix == ".xlsx" else "📄" if file_path.suffix == ".pdf" else "🌐"
                            st.markdown(f"**{file_icon} {file_path.name}**")
                            file_size = file_path.stat().st_size / 1024
                            st.caption(f"Size: {file_size:.1f} KB")
                        with col2:
                            with file_path.open("rb") as fh:
                                st.download_button(
                                    label="⬇️ Download",
                                    data=fh,
                                    file_name=file_path.name,
                                    mime="application/octet-stream",
                                    use_container_width=True,
                                    key=f"download_{file_path.name}",
                                )
                        st.divider()


def render_project_files(active_project: Optional[str]) -> None:
    """Render a clean view of all S3 files for a project."""
    st.markdown('<div class="section-header">📂 Project Files (S3)</div>', unsafe_allow_html=True)
    
    if not s3_enabled():
        st.info(t("info.s3_not_configured", default="S3 is not configured. Set S3_BUCKET and AWS credentials to enable this view."))
        return

    projects = sorted(st.session_state.companies.keys())
    if not projects:
        st.info(t("info.add_project_to_start", default="Add a project (company) to start uploading files."))
        return

    # Project selector
    default_index = 0
    if active_project and active_project in projects:
        default_index = projects.index(active_project)
    elif "selected_project_files" in st.session_state:
        selected_project = st.session_state.get("selected_project_files")
        if selected_project in projects:
            default_index = projects.index(selected_project)
    
    project = st.selectbox(
        t("select.project", default="Select Project"),
        options=projects,
        index=default_index,
        key="project_files_selector"
    )
    
    # Store selected project in session state
    st.session_state.selected_project_files = project

    # Get all files for the selected project
    files = list_project_files(project)
    
    if not files:
        st.markdown(
            f'<div class="info-card">'
            f'<strong>📁 {t("message.no_files", default="No Files Found")}</strong><br>'
            f'<span style="color: #6b7280;">{t("message.no_files_for_project", default="No files found for this project.")}</span>'
            f'</div>',
            unsafe_allow_html=True,
        )
        return

    # Display file count
    st.markdown(
        f'<div class="success-card">'
        f'<strong>✅ {len(files)} {t("label.files_found", default="file(s) found")}</strong><br>'
        f'<span style="color: #6b7280;">{t("message.project_files_listed", default="All files uploaded to S3 for this project are listed below.")}</span>'
        f'</div>',
        unsafe_allow_html=True,
    )

    # Group files by category
    files_by_category = {}
    for entry in files:
        category = entry.category or "other"
        if category not in files_by_category:
            files_by_category[category] = []
        files_by_category[category].append(entry)

    # Display files grouped by category
    for category, category_files in sorted(files_by_category.items()):
        st.markdown(f"### {category.upper()} Files ({len(category_files)})")
        
        # Create a table-like display
        for entry in category_files:
            download_url = generate_download_url(entry.key)
            file_size_mb = entry.size / (1024 * 1024)
            file_size_display = f"{file_size_mb:.2f} MB" if file_size_mb >= 1 else f"{entry.size / 1024:.2f} KB"
            
            col1, col2, col3 = st.columns([3, 2, 1])
            with col1:
                file_icon = "📄" if entry.filename.endswith(".pdf") else "📝" if entry.filename.endswith((".doc", ".docx")) else "📊" if entry.filename.endswith(".xlsx") else "🌐" if entry.filename.endswith(".html") else "📁"
                st.markdown(f"**{file_icon} {entry.filename}**")
            with col2:
                st.caption(f"Size: {file_size_display} • Modified: {entry.last_modified}")
            with col3:
                if download_url:
                    st.markdown(
                        f'<a href="{download_url}" target="_blank" style="text-decoration: none;">'
                        f'<button style="background: #3b82f6; color: white; border: none; padding: 0.5rem 1rem; border-radius: 6px; cursor: pointer; width: 100%; font-size: 0.875rem;">'
                        f'⬇️ {t("button.download", default="Download")}</button></a>',
                        unsafe_allow_html=True,
                    )
                else:
                    st.error(t("error.download_unavailable", default="Unavailable"))
            st.divider()

    # Delete all files button
    st.markdown("<br>", unsafe_allow_html=True)
    col1, col2, col3 = st.columns([1, 1, 1])
    with col2:
        if st.button(
            f"🗑️ {t('button.delete_all_files', default='Delete All Files for This Project')}",
            key="delete_all_files_btn",
            use_container_width=True,
            type="secondary"
        ):
            delete_project_storage(project)
            st.success(t("message.all_files_deleted", default="All S3 files for this project have been deleted."))
            st.rerun()


def render_dev_tools() -> None:
    """Render the Dev Tools page with developer utilities."""
    st.markdown('<div class="section-header">🛠️ Dev Tools</div>', unsafe_allow_html=True)
    st.markdown(
        '<p style="color: #6b7280; margin-bottom: 2rem;">Developer utilities and tools for managing the application.</p>',
        unsafe_allow_html=True,
    )
    
    # Refresh Translations Section
    st.markdown("### 🌐 Translation Management")
    st.markdown(
        '<p style="color: #6b7280; margin-bottom: 1rem;">Clear the translation cache and reload translations from Lokalise.</p>',
        unsafe_allow_html=True,
    )
    
    current_lang = get_language()
    col1, col2 = st.columns([2, 1])
    with col1:
        st.info(f"Current language: {current_lang.upper()}")
    with col2:
        if st.button("🔄 Refresh Translations", use_container_width=True, help="Clear cache and reload translations from Lokalise", key="dev_refresh_translations"):
            refresh_translations(current_lang)
            st.success("Translations refreshed! The page will reload.")
            st.rerun()
    
    st.divider()
    
    # Additional dev tools can be added here in the future
    st.markdown("### 📋 Additional Tools")
    st.info("More developer tools will be added here in the future.")


def check_database_status() -> tuple[bool, Optional[str]]:
    """Check database connection status and return (is_connected, error_message)."""
    try:
        from utils.db_utils import check_database_connection
        return check_database_connection()
    except Exception as e:
        return False, str(e)


def main():
    init_observability()
    configure_logging()
    ensure_directories()
    initialize_session_state()
    user_info = require_google_login()
    render_background()
    
    # Show loading overlay if analysis is running
    render_loading_overlay()
    
    # Language selector for fixed right-side scrollbar
    current_lang = get_language()
    language_options = {
        "🇬🇧 English": "en",
        "🇳🇱 Nederlands": "nl",
        "🇩🇪 Deutsch": "de",
        "🇫🇷 Français": "fr",
        "🇪🇸 Español": "es",
    }
    
    # Filter to only show supported languages
    available_languages = {
        k: v for k, v in language_options.items()
        if v in SETTINGS.supported_languages
    }
    
    selected_lang_display = next(
        (k for k, v in available_languages.items() if v == current_lang),
        list(available_languages.keys())[0] if available_languages else "🇬🇧 English"
    )
    
    # Create fixed top scrollbar container
    st.markdown(
        f"""
        <div class="fixed-top-scrollbar">
            <div class="language-switcher-container">
                <h3>🌐 {t("sidebar.language.select", default="Language")}</h3>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    
    # Use Streamlit's native selectbox - position it in the fixed top container using CSS
    new_lang_display = st.selectbox(
        t("sidebar.language.select", default="Select Language"),
        options=list(available_languages.keys()),
        index=list(available_languages.keys()).index(selected_lang_display) if selected_lang_display in available_languages else 0,
        key="top_language_select",
        label_visibility="collapsed",
    )
    
    # Add CSS to position the selectbox in the fixed top container
    st.markdown(
        """
        <style>
        [data-testid="stSelectbox"][data-baseweb="select"] {
            position: fixed !important;
            top: 20px !important;
            right: 20px !important;
            z-index: 1001 !important;
            width: 200px !important;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )
    
    # Handle language change
    new_lang = available_languages.get(new_lang_display, "en")
    if new_lang != current_lang:
        set_language(new_lang)
        st.rerun()
    
    # Display Valecta logo above user info
    try:
        if PATHS.logo_image.exists():
            logo_base64 = to_base64_image(PATHS.logo_image)
            st.sidebar.markdown(
                f"""
                <div style="text-align: center; margin-bottom: 1rem;">
                    <img src="data:image/jpeg;base64,{logo_base64}" 
                         alt="Valecta Logo" 
                         style="max-width: 75px; height: auto; border-radius: 8px;" />
                </div>
                """,
                unsafe_allow_html=True,
            )
    except Exception:
        # If logo can't be loaded, continue without it
        pass
    
    st.sidebar.info(f"Signed in as {user_info.get('email', 'unknown user')}")
    
    st.sidebar.markdown("<br>", unsafe_allow_html=True)
    
    # Check database connection status (only show in main area, not sidebar)
    db_connected, db_error = check_database_status()
    if not db_connected:
        # Show prominent warning in main area only
        st.markdown(
            f"""
            <div style="
                background: #fef3c7;
                padding: 1rem;
                border-radius: 8px;
                margin-bottom: 1.5rem;
                border-left: 4px solid #f59e0b;
            ">
                <div style="color: #92400e; font-weight: 600; margin-bottom: 0.5rem;">
                    ⚠️ {t("warning.database_not_connected", default="Database Not Connected")}
                </div>
                <div style="color: #78350f; font-size: 0.875rem;">
                    {db_error}<br>
                    <strong>{t("label.action_required", default="Action required")}:</strong> {t("message.configure_database", default="Configure database connection in your .env file with DB_HOST, DB_NAME, DB_USER, and DB_PASSWORD.")}
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    
    # Sidebar navigation with card-style buttons
    st.sidebar.markdown(f"### {t('sidebar.navigation.title', default='🧭 Navigation')}")
    
    # Initialize current_view if not set
    if "current_view" not in st.session_state:
        st.session_state.current_view = "Project Dashboard"
    
    # Navigation options with icons
    nav_options = [
        {"name": t("nav.dashboard", default="Project Dashboard"), "icon": "📊", "key": "nav_dashboard", "view": "Project Dashboard"},
        {"name": t("nav.files", default="Project Files"), "icon": "📁", "key": "nav_files", "view": "Project Files"},
        {"name": "Dev Tools", "icon": "🛠️", "key": "nav_dev_tools", "view": "Dev Tools"},
    ]
    
    # Add custom CSS for card-style navigation buttons
    st.sidebar.markdown(
        """
        <style>
        div[data-testid="stSidebar"] button[kind="secondary"] {
            background: #f3f4f6;
            color: #1f2937;
            border: 2px solid #e5e7eb;
            border-radius: 8px;
            padding: 0.75rem 1rem;
            font-weight: 500;
            text-align: left;
            transition: all 0.2s;
            margin-bottom: 0.5rem;
        }
        div[data-testid="stSidebar"] button[kind="secondary"]:hover {
            background: #e5e7eb;
            transform: translateX(4px);
            box-shadow: 0 2px 4px rgba(0, 0, 0, 0.1);
        }
        div[data-testid="stSidebar"] button[kind="primary"] {
            background: #3b82f6;
            color: white;
            border: 2px solid #2563eb;
            border-radius: 8px;
            padding: 0.75rem 1rem;
            font-weight: 600;
            text-align: left;
            transition: all 0.2s;
            margin-bottom: 0.5rem;
            box-shadow: 0 2px 4px rgba(0, 0, 0, 0.1);
        }
        div[data-testid="stSidebar"] button[kind="primary"]:hover {
            background: #2563eb;
            box-shadow: 0 2px 6px rgba(0, 0, 0, 0.15);
        }
        </style>
        """,
        unsafe_allow_html=True,
    )
    
    # Render navigation cards
    for option in nav_options:
        is_active = st.session_state.current_view == option["view"]
        button_label = f"{option['icon']} {option['name']}"
        
        if st.sidebar.button(
            button_label,
            key=option["key"],
            use_container_width=True,
            type="primary" if is_active else "secondary",
        ):
            st.session_state.current_view = option["view"]
            st.rerun()
    
    view = st.session_state.current_view
    
    if view == "Project Dashboard":
        selected_project = render_project_dashboard()
        return
    
    if view == "Project Files":
        render_project_files(None)  # Pass None to let user select project
        return
    
    if view == "Dev Tools":
        render_dev_tools()
        return

    # Get current project
    current_project = _get_target_company()
    
    # Render current project indicator
    if current_project:
        # Get project statistics
        stats = get_project_stats(current_project)
        
        st.markdown(
            f"""
            <div style="
                background: linear-gradient(135deg, #3b82f6 0%, #2563eb 100%);
                padding: 1.5rem;
                border-radius: 12px;
                margin-bottom: 1.5rem;
                box-shadow: 0 4px 6px rgba(0, 0, 0, 0.1);
            ">
                <div style="display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 1rem;">
                    <div>
                        <div style="color: rgba(255, 255, 255, 0.9); font-size: 0.875rem; margin-bottom: 0.5rem; font-weight: 500;">
                            Current Project
                        </div>
                        <div style="color: white; font-size: 1.5rem; font-weight: 700; margin-bottom: 0.5rem;">
                            🏢 {current_project}
                        </div>
                        <div style="display: flex; gap: 1.5rem; margin-top: 0.75rem;">
                            <div>
                                <div style="color: rgba(255, 255, 255, 0.8); font-size: 0.75rem;">Contributors</div>
                                <div style="color: white; font-size: 1.1rem; font-weight: 600;">{stats["contributors"]}</div>
                            </div>
                            <div>
                                <div style="color: rgba(255, 255, 255, 0.8); font-size: 0.75rem;">Policy Files</div>
                                <div style="color: white; font-size: 1.1rem; font-weight: 600;">{stats["policy_files"]}</div>
                            </div>
                            <div>
                                <div style="color: rgba(255, 255, 255, 0.8); font-size: 0.75rem;">Evidence Files</div>
                                <div style="color: white; font-size: 1.1rem; font-weight: 600;">{stats["evidence_files"]}</div>
                            </div>
                            <div>
                                <div style="color: rgba(255, 255, 255, 0.8); font-size: 0.75rem;">Status</div>
                                <div style="color: white; font-size: 1.1rem; font-weight: 600;">
                                    {'✅ Complete' if stats["has_results"] else '📁 Ready' if stats["total_files"] > 0 else '🆕 New'}
                                </div>
                            </div>
                        </div>
                    </div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    else:
        st.markdown(
            """
            <div style="
                background: #fef3c7;
                padding: 1rem;
                border-radius: 8px;
                margin-bottom: 1.5rem;
                border-left: 4px solid #f59e0b;
            ">
                <div style="color: #92400e; font-weight: 600;">
                    ⚠️ No project selected. Please select a project from the dashboard or create a new one.
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    
    # Render wizard progress indicator
    render_wizard_progress(st.session_state.wizard_step)
    
    # Navigation buttons - disabled during analysis
    analysis_running = st.session_state.get("analysis_running", False)
    col1, col2, col3, col4 = st.columns([1, 1, 1, 1])
    with col1:
        if st.button(t("button.previous", default="◀️ Previous"), disabled=st.session_state.wizard_step == 1 or analysis_running, use_container_width=True, key="wizard_prev_btn"):
            st.session_state.wizard_step = max(1, st.session_state.wizard_step - 1)
            st.rerun()
    with col4:
        if st.button(t("button.next", default="Next ▶️"), disabled=st.session_state.wizard_step == 5 or analysis_running, use_container_width=True, key="wizard_next_btn"):
            # Validate current step before advancing
            if _validate_step(st.session_state.wizard_step):
                st.session_state.wizard_step = min(5, st.session_state.wizard_step + 1)
                st.rerun()
    
    st.divider()
    
    # Step 1: Company Setup
    if st.session_state.wizard_step == 1:
        st.markdown('<div class="section-header">🏢 Step 1: Company Setup</div>', unsafe_allow_html=True)
        target_company, supporting_companies = render_company_section(step=1)
        handle_uploads(target_company)
        if target_company is None:
            st.stop()
    
    # Step 2: Contributors
    elif st.session_state.wizard_step == 2:
        st.markdown('<div class="section-header">👥 Step 2: Contributors</div>', unsafe_allow_html=True)
        target_company, supporting_companies = render_company_section(step=2)
        if target_company is None:
            st.warning(t("warning.complete_step1_first", default="Please complete Step 1: Company Setup first."))
            st.session_state.wizard_step = 1
            st.rerun()
        handle_uploads(target_company)
    
    # Step 3: Manage Project Files
    elif st.session_state.wizard_step == 3:
        st.markdown('<div class="section-header">📁 Step 3: Manage Project Files</div>', unsafe_allow_html=True)
        target_company, supporting_companies = render_company_section(step=3)
        if target_company is None:
            st.warning(t("warning.complete_step1_first", default="Please complete Step 1: Company Setup first."))
            st.session_state.wizard_step = 1
            st.rerun()
        handle_uploads(target_company)
        
        # Filter selected files to only include files that still exist
        if s3_enabled():
            all_policy_keys, all_evidence_keys = fetch_project_file_keys(target_company)
            # Remove any selected files that no longer exist
            st.session_state.selected_policy_files = {
                k for k in st.session_state.selected_policy_files if k in all_policy_keys
            }
            st.session_state.selected_evidence_files = {
                k for k in st.session_state.selected_evidence_files if k in all_evidence_keys
            }
        
        render_file_management(target_company)
        
        # Show validation status for step 3
        policy_keys, evidence_keys = get_selected_file_keys(target_company)
        if policy_keys and evidence_keys:
            st.markdown(
                f'<div class="success-card">'
                f'<strong>✅ Ready for Step 4</strong><br>'
                f'<span style="color: #6b7280;">{len(policy_keys)} policy file(s) and {len(evidence_keys)} evidence file(s) selected</span>'
                f'</div>',
                unsafe_allow_html=True,
            )
        else:
            missing = []
            if not policy_keys:
                missing.append("policy files")
            if not evidence_keys:
                missing.append("evidence files")
            st.markdown(
                f'<div class="warning-card">'
                f'<strong>⚠️ Files Required</strong><br>'
                f'<span style="color: #6b7280;">Please select at least one {", ".join(missing)} to proceed to Step 4</span>'
                f'</div>',
                unsafe_allow_html=True,
            )
    
    # Step 4: Run Analysis
    elif st.session_state.wizard_step == 4:
        st.markdown('<div class="section-header">🚀 Step 4: Run Analysis</div>', unsafe_allow_html=True)
        target_company, supporting_companies = render_company_section(step=4)
        if target_company is None:
            st.warning(t("warning.complete_step1_first", default="Please complete Step 1: Company Setup first."))
            st.session_state.wizard_step = 1
            st.rerun()
        
        # Auto-select all files if none are selected (first time on this step)
        if s3_enabled():
            all_policy_keys, all_evidence_keys = fetch_project_file_keys(target_company)
            # Only auto-select if user hasn't made any selections yet
            if not st.session_state.selected_policy_files and not st.session_state.selected_evidence_files:
                st.session_state.selected_policy_files = set(all_policy_keys)
                st.session_state.selected_evidence_files = set(all_evidence_keys)
            else:
                # Filter selected files to only include files that still exist
                st.session_state.selected_policy_files = {
                    k for k in st.session_state.selected_policy_files if k in all_policy_keys
                }
                st.session_state.selected_evidence_files = {
                    k for k in st.session_state.selected_evidence_files if k in all_evidence_keys
                }
        
        controls = load_controls_dataframe()
        clauses = get_controls(controls)
        model_sequence = [SETTINGS.openrouter_primary_model]
        fallback = SETTINGS.openrouter_fallback_model
        if fallback and fallback != SETTINGS.openrouter_primary_model:
            model_sequence.append(fallback)

        policy_keys, evidence_keys = get_selected_file_keys(target_company)
        # Contributors are optional - they're just used for display in reports
        has_contributors = bool(st.session_state.companies.get(target_company))
        can_analyze = (
            bool(policy_keys)
            and bool(evidence_keys)
            and bool(target_company)
        )
        
        # Check if results already exist
        has_results = has_existing_results()
        
        # Show indicator if results exist
        if has_results:
            st.markdown(
                f'<div class="info-card">'
                f'<strong>📊 Previous Results Found</strong><br>'
                f'<span style="color: #6b7280;">Analysis results are available. You can view them or run a new analysis.</span>'
                f'</div>',
                unsafe_allow_html=True,
            )
        
        if not can_analyze:
            missing_items = []
            if not target_company:
                missing_items.append("a target company")
            if not policy_keys:
                missing_items.append("at least one policy file")
            if not evidence_keys:
                missing_items.append("at least one evidence file")
            
            st.markdown(
                f'<div class="warning-card">'
                f'<strong>⚠️ Ready to Analyze?</strong><br>'
                f'<span style="color: #6b7280;">Please ensure you have: {", ".join(missing_items)}</span>'
                f'</div>',
                unsafe_allow_html=True,
            )
        elif not has_contributors:
            st.info(t("info.tip_add_contributors", default="💡 Tip: Add contributors in Step 2 to include them in the report."))
        else:
            st.markdown(
                f'<div class="success-card">'
                f'<strong>✅ Ready to Analyze</strong><br>'
                f'<span style="color: #6b7280;">{len(policy_keys)} policy file(s) • {len(evidence_keys)} evidence file(s) • Target: {target_company}</span>'
                f'</div>',
                unsafe_allow_html=True,
            )
            # Show selected files
            with st.expander("📋 View Selected Files", expanded=False):
                if policy_keys:
                    st.markdown("**Policy Files:**")
                    for key in policy_keys:
                        st.markdown(f"- {Path(key).name}")
                if evidence_keys:
                    st.markdown("**Evidence Files:**")
                    for key in evidence_keys:
                        st.markdown(f"- {Path(key).name}")
                st.info("💡 To change file selection, go back to Step 3: Manage Project Files")
        
        # Show buttons based on whether results exist
        analysis_running = st.session_state.get("analysis_running", False)
        if has_results:
            # If results exist, show both "Reevaluate" and "View Results" buttons
            col1, col2, col3, col4 = st.columns([1, 1.5, 1.5, 1])
            with col2:
                analyze_button = st.button(
                    t("button.reevaluate", default="🔄 Reevaluate"),
                    type="primary",
                    disabled=not can_analyze or analysis_running,
                    use_container_width=True,
                    help=t("help.reevaluate", default="Run analysis again with current file selection"),
                    key="reevaluate_analysis_btn",
                )
            with col3:
                view_results_button = st.button(
                    t("button.view_results", default="📥 View Results"),
                    type="secondary",
                    disabled=analysis_running,
                    use_container_width=True,
                    help=t("help.view_results", default="View existing analysis results"),
                    key="view_results_btn",
                )
            if view_results_button:
                st.session_state.analysis_done = True
                st.session_state.wizard_step = 5
                st.rerun()
        else:
            # If no results, show only "Start Analysis" button
            col1, col2, col3 = st.columns([1, 2, 1])
            with col2:
                analyze_button = st.button(
                    t("button.start_analysis", default="🚀 Start Analysis"),
                    type="primary",
                    disabled=not can_analyze or analysis_running,
                    use_container_width=True,
                    help=t("help.start_analysis", default="Begin ISO 27001 compliance analysis with selected files"),
                    key="start_analysis_btn",
                )
        
        if analyze_button:
            run_analysis(
                policy_keys,
                evidence_keys,
                clauses,
                target_company,
                supporting_companies,
                model_sequence,
            )
            # Auto-advance to download step after analysis completes
            if st.session_state.analysis_done:
                st.session_state.wizard_step = 5
                st.rerun()
        
        # Console at the bottom of Step 4 (Run Analysis) only
        st.markdown("<br><br>", unsafe_allow_html=True)  # Spacing
        st.divider()
        console_expander = st.expander("📊 Execution Console", expanded=True)
        # Store console container in session state so ProgressTracker can use it
        st.session_state.console_container = console_expander
    
    # Step 5: Download Results
    elif st.session_state.wizard_step == 5:
        st.markdown(f'<div class="section-header">📥 {t("section.download_results", default="Step 5: Download Results")}</div>', unsafe_allow_html=True)
        # Allow access if analysis is done OR if results exist
        if not st.session_state.analysis_done and not has_existing_results():
            st.info("Please complete the analysis in Step 4 first.")
            st.session_state.wizard_step = 4
            st.rerun()
        # Set analysis_done to True if results exist (for consistency)
        if has_existing_results() and not st.session_state.analysis_done:
            st.session_state.analysis_done = True
        render_downloads()


def _get_target_company() -> Optional[str]:
    """Safely get target company from session state, with fallback to first company."""
    target = st.session_state.get("target_company")
    if target:
        return target
    # Fallback: use first company if available (for validation purposes)
    companies = st.session_state.get("companies", {})
    if companies:
        return list(companies.keys())[0]
    return None


def _validate_step(step: int) -> bool:
    """Validate that the current step requirements are met."""
    if step == 1:
        # Step 1: Need at least one company
        return len(st.session_state.companies) > 0
    elif step == 2:
        # Step 2: Need target company with at least one contributor
        target = _get_target_company()
        if not target:
            st.warning("Please select a target company in Step 1.")
            return False
        contributors = st.session_state.companies.get(target, [])
        if not contributors:
            st.warning("Please add at least one contributor to the target company.")
            return False
        return True
    elif step == 3:
        # Step 3: Need at least one policy and one evidence file (selected or available)
        target = _get_target_company()
        if not target:
            st.warning("Please select a target company in Step 1.")
            return False
        
        # Check if files exist for this project
        all_policy_keys, all_evidence_keys = fetch_project_file_keys(target)
        if not all_policy_keys and not all_evidence_keys:
            st.warning("Please upload at least one policy file and one evidence file.")
            return False
        
        # Get selected files (or all files if none selected)
        policy_keys, evidence_keys = get_selected_file_keys(target)
        
        if not policy_keys:
            if all_policy_keys:
                st.warning("Please select at least one policy file for analysis.")
            else:
                st.warning("Please upload at least one policy file.")
            return False
        
        if not evidence_keys:
            if all_evidence_keys:
                st.warning("Please select at least one evidence file for analysis.")
            else:
                st.warning("Please upload at least one evidence file.")
            return False
        
        return True
    elif step == 4:
        # Step 4: Can proceed to step 5 if analysis is done OR if results exist
        if st.session_state.analysis_done or has_existing_results():
            return True
        # Otherwise, same validation as step 3 (need files to analyze)
        return _validate_step(3)
    return True


if __name__ == "__main__":
    main()
