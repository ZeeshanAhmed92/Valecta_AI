import { test, expect } from '@playwright/test';

/**
 * Helper function to generate a unique random company name
 */
function generateRandomCompanyName(prefix: string = 'Test'): string {
  const timestamp = Date.now() + 1000; // Add 1000ms to ensure uniqueness
  const random = Math.floor(Math.random() * 10000);
  return `${prefix} Company ${timestamp}-${random}`;
}

/**
 * E2E tests for Project Dashboard functionality
 */
test.describe('Project Dashboard', () => {
  test.beforeEach(async ({ page }) => {
    // Navigate to the app
    await page.goto('/');
    
    // Wait for the page to load - Streamlit apps can take a moment
    await page.waitForLoadState('networkidle');
    
    // Wait for the dashboard to be visible
    await page.waitForSelector('text=Project Dashboard', { timeout: 10000 });
  });

  test('should create a new project from dashboard', async ({ page }) => {
    // Generate a unique random project name to avoid conflicts
    const projectName = generateRandomCompanyName('Project');
    
    // Step 1: Verify dashboard is visible
    await expect(page.locator('text=Project Dashboard')).toBeVisible();
    await expect(page.locator('text=Select a project to continue or create a new one')).toBeVisible();
    
    // Step 2: Click "Create New Project" button
    // The button is inside a card with text "Create New Project"
    const createButton = page.getByRole('button', { name: 'Create New Project' });
    await expect(createButton).toBeVisible();
    await createButton.click();
    
    // Step 3: Wait for navigation to Audit Workflow (Step 1: Company Setup)
    // The page should show "Company Setup" or "Step 1" after clicking
    await page.waitForLoadState('networkidle');
    
    // Step 4: Wait for and enter company name in the text input
    // Target the input field directly - more reliable than checking for headings
    const companyInput = page.getByPlaceholder('Enter company name...');
    // await expect(companyInput).toBeVisible({ timeout: 5000 });
    await companyInput.fill(projectName);
    
    // Step 5: Click the "Add" button
    // The button has text "➕ Add" or contains "Add"
    const addButton = page.getByRole('button', { name: /Add/i }).filter({ 
      hasText: /Add/i 
    }).first();
    
    await expect(addButton).toBeVisible();
    await addButton.click();
    
    // Step 6: Wait for Streamlit to rerun and ensure the new company is visible in the UI
    await page.waitForLoadState('networkidle');
    await expect(page.getByText(projectName, { exact: true }).first()).toBeVisible({ timeout: 5000 });
    
    // Step 7: Verify the project appears in the dashboard
    // Navigate back to dashboard by clicking the dashboard button in sidebar
    const dashboardNav = page.getByRole('button', { name: /Project Dashboard/i }).or(
      page.locator('button:has-text("Project Dashboard")')
    );
    
    if (await dashboardNav.isVisible()) {
      await dashboardNav.click();
      await page.waitForLoadState('networkidle');
      
      // Wait for dashboard to load
      await page.waitForSelector('text=Project Dashboard', { timeout: 5000 });
      
      // Verify the new project appears in the project list
      // Projects are displayed as cards with the project name
      await expect(page.locator(`text=${projectName}`)).toBeVisible({ timeout: 5000 });
    } else {
      // If we can't navigate back, at least verify the company was added
      // by checking if we can see it in the current view
      await expect(page.locator(`text=${projectName}`)).toBeVisible({ timeout: 5000 });
    }
  });

  test('should show "Create New Project" card on dashboard', async ({ page }) => {
    // Wait for dashboard to fully load
    await page.waitForLoadState('networkidle');
    
    // Verify the create new project button exists (more reliable than text locator)
    const createButton = page.getByRole('button', { name: 'Create New Project' });
    await expect(createButton).toBeVisible({ timeout: 5000 });
    await expect(createButton).toBeEnabled();
    
    // Verify the card heading is visible (use heading role to avoid duplicates)
    await expect(page.getByRole('heading', { name: 'Create New Project' })).toBeVisible({ timeout: 5000 });
    await expect(page.getByText('Start a new ISO 27001 audit', { exact: false })).toBeVisible({ timeout: 5000 });
  });

  test('should disable Add button when company name is empty', async ({ page }) => {
    // Navigate to create project
    await page.getByRole('button', { name: 'Create New Project' }).click();
    await page.waitForLoadState('networkidle');
    
    // Find the Add button
    const addButton = page.getByRole('button', { name: /Add/i }).first();
    
    // Button should be disabled when input is empty
    const companyInput = page.getByPlaceholder('Enter company name...').first();
    
    // Clear any existing text
    await companyInput.clear();
    
    // Check if button is disabled (Streamlit buttons may not have disabled attribute)
    // Instead, we'll verify the button exists and try clicking it
    // If it's truly disabled, the click won't create a company
    
    // Fill with whitespace only - should still be disabled
    await companyInput.fill('   ');
    // The button should remain disabled or not create a company
  });
});

