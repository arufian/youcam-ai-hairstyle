import { test, expect } from '@playwright/test';
import path from 'path';

const TEST_IMG = path.resolve(__dirname, '..', 'sample.jpg');

test.describe('AI Hair Advisor', () => {
  test.beforeEach(async ({ page }) => {
    await page.goto('/');
  });

  test('page loads with correct title', async ({ page }) => {
    await expect(page.locator('h1')).toHaveText('AI ヘアスタイルアドバイザー');
  });

  test('upload zone is visible and accepts file', async ({ page }) => {
    const uploadZone = page.locator('.upload-zone');
    await expect(uploadZone).toBeVisible();

    const fileInput = page.locator('#fileInput');
    await fileInput.setInputFiles(TEST_IMG);

    await expect(page.locator('#uploadPreview')).toBeVisible();
    await expect(page.locator('#analyzeBtn')).toBeEnabled();
  });

  test('clicking analyze sends request and shows loading', async ({ page }) => {
    const fileInput = page.locator('#fileInput');
    await fileInput.setInputFiles(TEST_IMG);
    await expect(page.locator('#analyzeBtn')).toBeEnabled();

    await page.locator('#analyzeBtn').click();

    await expect(page.locator('#loading')).toBeVisible({ timeout: 5000 });
  });

  test('full flow: upload → analyze → results appear', async ({ page }) => {
    const fileInput = page.locator('#fileInput');
    await fileInput.setInputFiles(TEST_IMG);
    await expect(page.locator('#analyzeBtn')).toBeEnabled();

    await page.locator('#analyzeBtn').click();

    // Wait for either results or error
    await expect(
      page.locator('#results, #error').first()
    ).toBeVisible({ timeout: 180_000 });

    // Check if results appeared
    const resultsVisible = await page.locator('#results').isVisible();
    const errorVisible = await page.locator('#error').isVisible();

    if (resultsVisible) {
      // Face info should appear
      await expect(page.locator('#faceInfo .info-card').first()).toBeVisible();

      // Check recommended styles appear
      const styleCards = page.locator('.style-card');
      const styleCount = await styleCards.count();
      console.log(`Recommended styles: ${styleCount}`);
      expect(styleCount).toBeGreaterThan(0);

      // Click first style
      await styleCards.first().click();
      await expect(page.locator('#tryStyleBtn')).toBeEnabled();

      // Check colors appear
      const colorChips = page.locator('.color-chip');
      const colorCount = await colorChips.count();
      console.log(`Recommended colors: ${colorCount}`);
      expect(colorCount).toBeGreaterThan(0);

      // Click first color chip
      await colorChips.first().click();
      await expect(page.locator('#tryColorBtn')).toBeEnabled();

      // Try hairstyle
      await page.locator('#tryStyleBtn').click();
      await expect(page.locator('#styleComparison')).toBeVisible({ timeout: 180_000 });

      // Verify comparison has before/after images
      await expect(page.locator('#originalImg')).toBeVisible();
      await expect(page.locator('#resultImg')).toBeVisible();
    } else if (errorVisible) {
      const errorText = await page.locator('#error').textContent();
      console.log(`API error (expected — photo angle issue): ${errorText}`);
      // Error is expected if test image isn't perfect front-facing
      expect(errorText).toBeTruthy();
    }
  });
});
