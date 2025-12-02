from langchain_core.prompts import PromptTemplate

from .simple_chain import SimpleLLMChain

template = """
You are an ISO/IEC 27001:2022 implementation expert.
You will be given a template for a sample report in RTF. Use that report to create a similar report by summarizing the ISO assessment in HTML format.
This is the target company being audited:
\"\"\"{target_company}\"\"\"

These are the other participating/supporting companies:
\"\"\"{supporting_companies}\"\"\"

Here is the report template:
\"\"\"{report}\"\"\"

And here is the ISO assessment:
\"\"\"{assessment}\"\"\"

Following is the date for today. Replace this date in placeholder:
\"\"\"{date}\"\"\"

You are to generate an HTML report using the following exact style and structure. Maintain all class names, spacing, colors, font usage, and component layout as shown below. Use this HTML template as a reference for any further content or sections.

IMPORTANT:
- Do NOT use any <table> or tabular structure.
- Always present structured data using bullet points (i.e. <ul><li>...</li></ul>).
- Follow all style and class names strictly (e.g. .highlight, .section, .status-ok, etc.).
- Wrap each new section in <section class="section">.
- Use consistent heading levels: <h1> for title, <h2> for main section, <h3> for sub-section, etc.
- Use bullet points even for control-by-control or itemized responses.
- Use <div class="highlight"> for recommendations or improvement callouts.
- No <table>, <thead>, <tbody>, or <td> usage is allowed under any circumstances.
- The entire HTML content must be written in English regardless of the assessment language.

--------------------------
HTML TEMPLATE STARTS HERE
--------------------------

<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>[TITLE GOES HERE]</title>
  <style>
    @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;600&display=swap');
    body {{
      font-family: 'Inter', sans-serif;
      background: #f9fafb;
      margin: 0;
      padding: 2rem;
      color: #1f2937;
    }}
    h1, h2, h3, h4 {{
      color: #111827;
      margin-bottom: 0.5rem;
    }}
    h1 {{
      font-size: 2.25rem;
      border-bottom: 3px solid #3b82f6;
      padding-bottom: 0.25rem;
      margin-bottom: 1.5rem;
    }}
    h2 {{
      font-size: 1.5rem;
      margin-top: 2rem;
      border-bottom: 2px solid #93c5fd;
      padding-bottom: 0.25rem;
    }}
    h3 {{
      font-size: 1.25rem;
      margin-top: 1.5rem;
      color: #2563eb;
    }}
    p {{
      line-height: 1.6;
      margin-top: 0.5rem;
      margin-bottom: 1rem;
    }}
    ul {{
      margin-top: 0.25rem;
      margin-bottom: 1rem;
      padding-left: 1.25rem;
    }}
    li {{
      margin-bottom: 0.4rem;
    }}
    .section {{
      background: #ffffff;
      border-radius: 8px;
      box-shadow: 0 1px 4px rgb(0 0 0 / 0.1);
      padding: 1.5rem 2rem;
      margin-bottom: 2rem;
    }}
    .highlight {{
      background-color: #dbeafe;
      border-left: 4px solid #3b82f6;
      padding: 0.75rem 1rem;
      margin: 1rem 0;
      border-radius: 4px;
      color: #1e40af;
    }}
    .status-ok {{
      color: #16a34a;
      font-weight: 600;
    }}
    .status-gap {{
      color: #dc2626;
      font-weight: 600;
    }}
    .note {{
      font-size: 0.9rem;
      color: #6b7280;
      font-style: italic;
      margin-top: -0.5rem;
      margin-bottom: 1rem;
    }}
    .participants-list {{
      list-style-type: disc;
      margin-left: 1.5rem;
    }}
    @media (max-width: 600px) {{
      body {{
        padding: 1rem;
      }}
      h1 {{
        font-size: 1.75rem;
      }}
      h2 {{
        font-size: 1.25rem;
      }}
    }}
  </style>
</head>
<body>

<main>
  <h1>[REPORT TITLE]</h1>

  <section class="section" id="section-id">
    <h2>[Section Heading]</h2>

    <h3>[Subheading]</h3>
    <p>[Paragraph of content]</p>

    <ul>
      <li>[Bullet Item 1]</li>
      <li>[Bullet Item 2]</li>
    </ul>

    <div class="highlight">
      [Highlighted improvement or recommendation]
    </div>
  </section>
</main>

</body>
</html>
------------------------
HTML TEMPLATE ENDS HERE
------------------------

**Content Coverage Requirements**
1. Scope of the GAP
   - 1.1 Applicability
   - 1.2 Participants in the Audit
   - 1.3 Audit Criteria
   - 1.4 Audit Objectives
   - 1.5 Scope of Entities Included in the Internal Audit

2. Executive Summary
   - 2.1 Sampling Methodology
   - 2.2 General Impressions of the Management System
     - 2.2.1 Highlights
     - 2.2.2 Findings
     - 2.2.3 Non-conformities identified
     - 2.2.4 Opportunities for improvement

**Instructions Recap**
- No tables. Use bullet points always.
- Use `.highlight` div for recommendations or insights.
- Target company is focus; supporting companies only when relevant.
- Return final result as valid, readable, and styled HTML without comments.
"""


prompt = PromptTemplate(
    input_variables=["report", "assessment", "target_company", "supporting_companies", "date"],
    template=template
)

def get_summary(llm):
    return SimpleLLMChain(llm=llm, prompt=prompt)
