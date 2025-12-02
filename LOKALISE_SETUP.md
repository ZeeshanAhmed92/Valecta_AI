# Lokalise Integration Setup Guide

This guide explains how to set up Lokalise for internationalization (i18n) of the Valecta AI Auditor application.

## Overview

The application uses Lokalise to manage translations for multiple languages (English, Dutch, German, French, Spanish, etc.). Translations are fetched from Lokalise API and cached locally for performance.

## Prerequisites

1. A Lokalise account (sign up at https://lokalise.com/)
2. A Lokalise project created for this application
3. Your Lokalise API token

## Setup Steps

### 1. Create a Lokalise Project

1. Log in to your Lokalise account
2. Create a new project (e.g., "Valecta AI Auditor")
3. Add the languages you want to support:
   - English (en) - base language
   - Dutch (nl)
   - German (de)
   - French (fr)
   - Spanish (es)
   - Add more as needed

### 2. Get Your API Token

1. Go to your Lokalise account settings
2. Navigate to "API tokens"
3. Create a new token with read permissions
4. Copy the token (you'll need it for the `.env` file)

### 3. Get Your Project ID

1. In your Lokalise project, go to Settings
2. Find your "Project ID" (it's a long alphanumeric string)
3. Copy the Project ID

### 4. Configure Environment Variables

Add the following to your `.env` file:

```env
# Lokalise Configuration
LOKALISE_API_TOKEN=your_api_token_here
LOKALISE_PROJECT_ID=your_project_id_here
LOKALISE_BASE_URL=https://api.lokalise.com/api2/projects
DEFAULT_LANGUAGE=en
SUPPORTED_LANGUAGES=en,nl,de,fr,es
```

### 5. Upload Translation Keys to Lokalise

The application uses translation keys in the format `category.key`. Here are the main translation keys used:

#### Navigation
- `nav.dashboard` - "Project Dashboard"
- `nav.workflow` - "Audit Workflow"
- `nav.files` - "Project Files"

#### Sidebar
- `sidebar.navigation.title` - "🧭 Navigation"
- `sidebar.language.select` - "Select Language"

#### Wizard Steps
- `wizard.step1` - "Company Setup"
- `wizard.step2` - "Contributors"
- `wizard.step3` - "Manage Files"
- `wizard.step4` - "Run Analysis"
- `wizard.step5` - "Download Results"

#### Sections
- `section.company_setup` - "Company Setup"
- `section.contributors` - "Contributors"
- `section.manage_files` - "Manage Project Files"
- `section.download_results` - "Step 5: Download Results"

#### Labels
- `label.target_company` - "Target Company"
- `label.target_company_desc` - "Primary audited entity"
- `label.policy_files` - "Policy Files"
- `label.action_required` - "Action required"

#### Buttons
- `button.add` - "➕ Add"
- `button.select_all` - "✅ Select All"
- `button.deselect_all` - "❌ Deselect All"
- `button.previous` - "◀️ Previous"
- `button.next` - "Next ▶️"
- `button.start_analysis` - "🚀 Start Analysis"
- `button.reevaluate` - "🔄 Reevaluate"
- `button.view_results` - "📥 View Results"

#### Messages
- `welcome.title` - "Welcome! Get Started"
- `welcome.message` - "Add your first company to begin the audit process."
- `message.company_added` - "✅ Company '{name}' added successfully!"
- `message.configure_database` - "Configure database connection in your .env file with DB_HOST, DB_NAME, DB_USER, and DB_PASSWORD."

#### Inputs
- `input.company_name` - "Company name"
- `placeholder.company_name` - "Enter company name..."

#### Help Text
- `help.target_company` - "The main company being audited for ISO 27001 compliance"
- `help.select_all` - "Select all files for analysis"
- `help.deselect_all` - "Deselect all files"
- `help.start_analysis` - "Begin ISO 27001 compliance analysis with selected files"
- `help.reevaluate` - "Run analysis again with current file selection"
- `help.view_results` - "View existing analysis results"

#### Warnings
- `warning.database_not_connected` - "Database Not Connected"

#### Selects
- `select.target_company` - "Select target company"

#### Descriptions
- `section.manage_files_desc` - "Select files to include in your analysis or delete files you no longer need."

### 6. Upload Keys to Lokalise

You can upload translation keys to Lokalise in several ways:

#### Option A: Manual Upload via Lokalise Web UI

1. Go to your Lokalise project
2. Click "Upload" button
3. Create a JSON file with your keys and English translations:

```json
{
  "nav.dashboard": "Project Dashboard",
  "nav.workflow": "Audit Workflow",
  "nav.files": "Project Files",
  "sidebar.navigation.title": "🧭 Navigation",
  "wizard.step1": "Company Setup",
  "wizard.step2": "Contributors",
  "wizard.step3": "Manage Files",
  "wizard.step4": "Run Analysis",
  "wizard.step5": "Download Results"
}
```

4. Upload the JSON file
5. Set the language to English (en)

#### Option B: Use Lokalise CLI (Optional)

The Lokalise CLI is available as a standalone binary. The npm package `lokalise-cli` is not available in the npm registry.

**Installation:**
1. Download the CLI binary from [Lokalise CLI Releases](https://github.com/lokalise/lokalise-cli2/releases)
2. Extract and add to your PATH, or
3. Use via Docker: `docker run --rm -v $(pwd):/app lokalise/cli2 <command>`

**Usage:**
1. Initialize: `lokalise init`
2. Upload keys: `lokalise upload`

**Note:** For most users, the manual upload method (Option A) or API method (Option C) is simpler and doesn't require CLI installation.

#### Option C: Use Lokalise API (Recommended for Automation)

Use the provided Python script to automatically extract and upload translation keys:

```bash
python scripts/upload_translations_to_lokalise.py
```

**What the script does:**
1. Scans your codebase for all `t("key", default="value")` calls
2. Extracts translation keys and their default English values
3. Creates a JSON file with all translations
4. Uploads the JSON file to Lokalise via API

**Prerequisites:**
- `LOKALISE_API_TOKEN` and `LOKALISE_PROJECT_ID` must be set in your `.env` file
- Your API token needs write permissions in Lokalise

**Output:**
- Creates `data/translations/translations_en.json` with all extracted keys
- Uploads directly to Lokalise project

**Re-running:**
- Run the script again anytime to update or add new keys
- The script will replace existing translations in Lokalise

**Manual API Usage:**
If you prefer to use the API directly, see [Lokalise API Documentation](https://developers.lokalise.com/reference/upload-a-file).

### 7. Translate Keys

1. In Lokalise, go to your project
2. For each key, add translations for all supported languages
3. You can use Lokalise's AI translation feature for initial translations
4. Review and refine translations as needed

### 8. Test the Integration

1. Start your Streamlit app: `streamlit run app.py`
2. Use the language selector in the sidebar to switch languages
3. Verify that UI elements are translated correctly
4. Check the `.translations/` directory for cached translations

## How It Works

1. **Translation Fetching**: When a language is selected, the app fetches translations from Lokalise API
2. **Caching**: Translations are cached locally in `.translations/{language}.json` for 1 hour
3. **Fallback**: If a translation key is not found, the default English text is used
4. **Performance**: Translations are loaded into memory after first fetch for fast access

## Troubleshooting

### Translations Not Loading

- Check that `LOKALISE_API_TOKEN` and `LOKALISE_PROJECT_ID` are set correctly in `.env`
- Verify your API token has read permissions
- Check the application logs for API errors
- Ensure the project ID matches your Lokalise project

### Missing Translations

- Verify that all keys exist in Lokalise for the selected language
- Check that keys are published/exported in Lokalise
- Clear the translation cache: Delete files in `.translations/` directory

### Cache Issues

- Translations are cached for 1 hour by default
- To force refresh translations:
  1. **Use the UI button**: Click "🔄 Refresh Translations" in the sidebar
  2. **Use the script**: Run `python scripts/clear_translation_cache.py [language_code]`
  3. **Manually delete**: Delete the cache file: `.translations/{language}.json`
  4. **Disable caching**: Set `LOKALISE_CACHE_EXPIRY=0` in `.env` to always fetch from Lokalise
- After clearing cache, restart the Streamlit app or click the refresh button

## Adding New Translation Keys

1. Add the translation key to your code using `t("new.key", default="Default text")`
2. Upload the new key to Lokalise (manually or via API)
3. Translate the key in all supported languages
4. The app will automatically fetch the new translation on next language switch

## Best Practices

1. **Use descriptive key names**: Use a hierarchical structure like `section.button.add` instead of `btn1`
2. **Provide defaults**: Always provide a default English text in the `t()` function
3. **Keep keys consistent**: Use the same key structure throughout the application
4. **Test all languages**: Verify translations in all supported languages
5. **Update Lokalise regularly**: Keep Lokalise in sync with code changes

## Additional Resources

- [Lokalise Documentation](https://docs.lokalise.com/)
- [Lokalise API Reference](https://developers.lokalise.com/reference)
- [Lokalise Translation Management](https://lokalise.com/features)

